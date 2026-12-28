"""Place lookup via OpenStreetMap Nominatim, with a SQLite cache and polite rate limiting.

Rules we follow (Nominatim usage policy):
  * coordinates are rounded to 2 decimals (~1 km) so nearby photos share one lookup
  * the geocode_cache table is always checked before any external request
  * at least 1.1 seconds between external requests (process-wide)
  * a valid identifying User-Agent is sent on every request
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

import httpx

import db

USER_AGENT = "FamilyTravelBrain/1.0"
MIN_INTERVAL_SECONDS = 1.1
COORD_DECIMALS = 2

_lock = asyncio.Lock()
_last_request_at = 0.0  # time.monotonic() of the last external request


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


def cached(lat: float, lng: float) -> dict[str, Any] | None:
    with db.db_session() as conn:
        return db.get_cached_geocode(conn, round_coord(lat), round_coord(lng))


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


async def search_place(query: str) -> dict[str, Any] | None:
    """Find coordinates for a typed place name (used by the 'Find it on the map' box)."""
    q = query.strip()
    if not q:
        return None
    try:
        results = await _external_get(
            "https://nominatim.openstreetmap.org/search",
            {"q": q, "format": "jsonv2", "limit": 1, "addressdetails": 1, "accept-language": "en"},
        )
    except Exception:
        return None
    if not results:
        return None
    top = results[0]
    addr = top.get("address") or {}
    return {
        "lat": float(top["lat"]),
        "lng": float(top["lon"]),
        "display_name": top.get("display_name") or q,
        "country": addr.get("country"),
        "city": addr.get("city") or addr.get("town") or addr.get("village") or addr.get("state"),
    }
