"""Location enrichment (geocoding) with SQLite caching.

Forward lookups (`geocode_place`):
  1. Checks `place_search_cache` in SQLite first (unless `force_refresh=True`).
  2. If `GOOGLE_MAPS_API_KEY` is set in `.env`, calls Google Places Text Search (New) API
     to return `lat`, `lng`, `formatted_address`, `place_id`, and `google_maps_uri`.
  3. Otherwise (or if Google returns nothing / errors), falls back to OpenStreetMap Nominatim
     with `User-Agent: FamilyTravelBrain/1.0` and a polite 1.1s minimum delay between requests.
  4. Stores resolved places in `place_search_cache` so repeated imports are instant.

Reverse lookups (`reverse_lookup`) for photo GPS clusters:
  * coordinates are rounded to 2 decimals (~1 km) so nearby photos share one lookup
  * the geocode_cache table is always checked before any external request
  * at least 1.1 seconds between external requests (process-wide)
  * a valid identifying User-Agent (`FamilyTravelBrain/1.0`) is sent on every request
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Any

import httpx

import db

log = logging.getLogger("travel_brain.geocoder")

USER_AGENT = "FamilyTravelBrain/1.0"
MIN_INTERVAL_SECONDS = 1.1
COORD_DECIMALS = 2
GOOGLE_PLACES_URL = "https://places.googleapis.com/v1/places:searchText"
GOOGLE_FIELD_MASK = "places.id,places.displayName,places.formattedAddress,places.location,places.googleMapsUri"

_lock = asyncio.Lock()
_last_request_at = 0.0  # time.monotonic() of the last Nominatim external request


def round_coord(value: float, decimals: int = COORD_DECIMALS) -> float:
    return round(float(value), decimals)


async def _external_get(url: str, params: dict[str, Any]) -> Any:
    """The ONLY place that talks to Nominatim. Serialised and throttled."""
    global _last_request_at
    async with _lock:
        wait = MIN_INTERVAL_SECONDS - (time.monotonic() - _last_request_at)
        if wait > 0:
            await asyncio.sleep(wait)
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(url, params=params, headers={"User-Agent": USER_AGENT})
                resp.raise_for_status()
                return resp.json()
        finally:
            _last_request_at = time.monotonic()


async def _google_places_search(query: str, api_key: str) -> dict[str, Any] | None:
    """Call Google Places Text Search (New) API for a clean place query."""
    headers = {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": api_key,
        "X-Goog-FieldMask": GOOGLE_FIELD_MASK,
    }
    body = {"textQuery": query, "maxResultCount": 1}
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(GOOGLE_PLACES_URL, json=body, headers=headers)
            resp.raise_for_status()
            data = resp.json()
    except Exception as exc:
        log.warning("Google Places lookup failed for %r (%s): %s", query, type(exc).__name__, exc)
        return None

    places = data.get("places") or []
    if not places:
        return None
    top = places[0]
    loc = top.get("location") or {}
    lat, lng = loc.get("latitude"), loc.get("longitude")
    if lat is None or lng is None:
        return None

    display_obj = top.get("displayName") or {}
    display_name = display_obj.get("text") if isinstance(display_obj, dict) else None
    formatted = top.get("formattedAddress") or display_name or query
    return {
        "lat": float(lat),
        "lng": float(lng),
        "formatted_address": formatted,
        "display_name": display_name or formatted,
        "place_id": top.get("id") or None,
        "google_maps_uri": top.get("googleMapsUri") or None,
        "provider": "google_places",
    }


async def _nominatim_search(query: str) -> dict[str, Any] | None:
    """Fallback forward lookup using OpenStreetMap Nominatim (polite UA + 1.1s delay)."""
    try:
        results = await _external_get(
            "https://nominatim.openstreetmap.org/search",
            {"format": "json", "limit": 1, "q": query, "addressdetails": 1, "accept-language": "en"},
        )
    except Exception as exc:
        log.warning("Nominatim lookup failed for %r (%s): %s", query, type(exc).__name__, exc)
        return None
    if not isinstance(results, list) or not results:
        return None

    top = results[0]
    lat = float(top["lat"])
    lng = float(top["lon"])
    addr = top.get("address") or {}
    formatted = top.get("display_name") or query
    return {
        "lat": lat,
        "lng": lng,
        "formatted_address": formatted,
        "display_name": formatted,
        "place_id": None,
        "google_maps_uri": None,
        "country": addr.get("country"),
        "city": addr.get("city") or addr.get("town") or addr.get("village") or addr.get("state"),
        "provider": "nominatim",
    }


def cached(lat: float, lng: float) -> dict[str, Any] | None:
    with db.db_session() as conn:
        return db.get_cached_geocode(conn, round_coord(lat), round_coord(lng))


def cached_search(query: str) -> dict[str, Any] | None:
    with db.db_session() as conn:
        return db.get_cached_place_search(conn, query)


async def reverse_lookup(lat: float, lng: float) -> dict[str, Any] | None:
    """Cache first, then (throttled) Nominatim. Returns None if unavailable."""
    lat_r, lng_r = round_coord(lat), round_coord(lng)
    hit = cached(lat_r, lng_r)
    if hit:
        return hit

    try:
        data = await _external_get(
            "https://nominatim.openstreetmap.org/reverse",
            {"lat": lat_r, "lon": lng_r, "format": "jsonv2", "zoom": 12, "accept-language": "en"},
        )
    except Exception:
        return None
    if not isinstance(data, dict) or data.get("error"):
        return None

    addr = data.get("address") or {}
    city = addr.get("city") or addr.get("town") or addr.get("village") or addr.get("suburb") or addr.get("state")
    country = addr.get("country")
    display_name = data.get("display_name") or ", ".join(p for p in [city, country] if p) or f"{lat_r}, {lng_r}"
    with db.db_session() as conn:  # short write transaction, never held across a network call
        return db.save_cached_geocode(conn, lat_r, lng_r, display_name, country, city)


async def geocode_place(search_query: str, *, force_refresh: bool = False) -> dict[str, Any] | None:
    """Resolve a clean place search query to coordinates and address (cached in SQLite)."""
    q = (search_query or "").strip()
    if not q:
        return None

    if not force_refresh:
        hit = cached_search(q)
        if hit and hit.get("lat") is not None and hit.get("lng") is not None:
            return {
                "lat": float(hit["lat"]),
                "lng": float(hit["lng"]),
                "formatted_address": hit.get("formatted_address") or q,
                "display_name": hit.get("formatted_address") or q,
                "place_id": hit.get("place_id"),
                "google_maps_uri": hit.get("google_maps_uri"),
                "provider": hit.get("provider") or "cache",
                "from_cache": True,
            }

    api_key = os.environ.get("GOOGLE_MAPS_API_KEY", "").strip()
    result: dict[str, Any] | None = None
    if api_key:
        result = await _google_places_search(q, api_key)
    if result is None:
        result = await _nominatim_search(q)

    if result is None:
        return None

    with db.db_session() as conn:
        db.save_cached_place_search(
            conn,
            q,
            result["lat"],
            result["lng"],
            result["formatted_address"],
            place_id=result.get("place_id"),
            google_maps_uri=result.get("google_maps_uri"),
            provider=result.get("provider") or "nominatim",
        )
    result["from_cache"] = False
    return result


async def search_place(query: str) -> dict[str, Any] | None:
    """Alias used by the 'Find on Map' lookup endpoint."""
    return await geocode_place(query)
