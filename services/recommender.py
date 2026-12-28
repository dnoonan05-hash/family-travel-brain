"""Family trip recommendation engine using Gemini (with a thoughtful local fallback).

Sends:
  * Trip builder inputs (budget min/max, target days, travel month, kids' ages, style chips)
  * 'What Our Family Loves' tag weights (including Avoid / Nice / Must have choices)
  * Past trip ratings, notes, and 'do differently next time' notes
  * Current shortlist candidates

Returns structured recommendations:
  * ideal_days_ai + short plain-English comparison to target_days
  * 0-100 match scores, short match_headline, and formatted 'Why we'd like it' / 'Watch out for' reasoning
  * 2-3 unexpected 'Surprise Ideas' (is_wildcard=1) with approximate lat/lng & AUD estimates
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sqlite3
from typing import Any

from pydantic import BaseModel, Field

import db
from services import taste_profile

log = logging.getLogger("travel_brain.recommender")


class _CandidateScore(BaseModel):
    candidate_id: int
    score: int = Field(ge=0, le=100)
    match_headline: str
    why_like: str
    watch_out: str


class _SurpriseIdea(BaseModel):
    name: str
    country: str
    region: str
    est_total_aud: float
    flights_aud: float
    accom_food_aud: float
    waterpark_score: int = Field(ge=1, le=5)
    kids_club_score: int = Field(ge=1, le=5)
    weather_risk: str
    quote_notes: str
    match_headline: str
    why_like: str
    watch_out: str
    score: int = Field(ge=0, le=100)
    lat: float
    lng: float


class _RecommendationResponse(BaseModel):
    ideal_days_ai: int = Field(ge=3, le=28)
    ideal_days_note: str
    candidate_scores: list[_CandidateScore]
    surprise_ideas: list[_SurpriseIdea]


def _format_reasoning(why_like: str, watch_out: str) -> str:
    why = (why_like or "").strip()
    watch = (watch_out or "").strip()
    parts: list[str] = []
    if why:
        parts.append(f"Why we'd like it: {why}")
    if watch:
        parts.append(f"Watch out for: {watch}")
    return "\n".join(parts)


def _gather_context(conn: sqlite3.Connection, trip: dict[str, Any]) -> dict[str, Any]:
    loves = taste_profile.compute_family_loves(conn)
    past_items = conn.execute(
        """
        SELECT t.title AS trip_title, ti.category, ti.name, ti.rating, ti.is_favorite,
               ti.notes, ti.do_differently_notes
        FROM trip_items ti
        JOIN trips t ON t.id = ti.trip_id
        WHERE t.status = 'past'
        ORDER BY ti.id ASC
        LIMIT 30
        """
    ).fetchall()

    candidates = [
        c for c in db.list_candidates(conn, trip["id"])
        if not c["is_wildcard"] and c["status"] != "ruled_out"
    ]
    existing_wildcards = [
        c["name"] for c in db.list_candidates(conn, trip["id"]) if c["is_wildcard"]
    ]
    return {
        "trip": trip,
        "loves": loves,
        "past_items": [dict(r) for r in past_items],
        "candidates": candidates,
        "existing_wildcards": existing_wildcards,
    }


def _build_prompt(ctx: dict[str, Any]) -> str:
    trip = ctx["trip"]
    budget_min = trip.get("budget_min_aud") or 6700
    budget_max = trip.get("budget_aud") or 10000
    target_days = trip.get("target_days") or 9
    chips = trip.get("trip_type_chips") or []
    kids = ", ".join(
        f"{k['name']} (age {k['age']})" for k in trip.get("kids_ages") or [] if k.get("age") is not None
    ) or "not specified"

    tag_lines = []
    for t in ctx["loves"]["tags"]:
        source = "family explicitly set" if t["is_custom"] else "learned from past ratings"
        tag_lines.append(f"- {t['name']}: {t['effective_level'].replace('_', ' ')} (weight {t['effective_score']}, {source})")

    past_lines = []
    for it in ctx["past_items"]:
        line = f"- [{it['category']}] {it['name']} (rating {it['rating']}/5)"
        if it["notes"]:
            line += f" | Note: {it['notes']}"
        if it["do_differently_notes"]:
            line += f" | Do differently: {it['do_differently_notes']}"
        past_lines.append(line)

    cand_lines = []
    for c in ctx["candidates"]:
        cand_lines.append(
            json.dumps(
                {
                    "candidate_id": c["id"],
                    "name": c["name"],
                    "location": f"{c.get('region') or ''}, {c.get('country') or ''}".strip(", "),
                    "est_total_aud": c.get("est_total_aud"),
                    "flights_aud": c.get("flights_aud"),
                    "waterpark_score": c.get("waterpark_score"),
                    "kids_club_score": c.get("kids_club_score"),
                    "weather_risk": c.get("weather_risk"),
                    "quote_notes": c.get("quote_notes"),
                }
            )
        )

    existing_wc = ", ".join(ctx["existing_wildcards"]) or "none"

    return (
        "You are a warm, practical Australian family travel adviser helping parents choose a family holiday.\n"
        "Write in plain, friendly English. Avoid jargon.\n\n"
        f"TRIP BRIEF:\n"
        f"- Title: {trip.get('title')}\n"
        f"- Travel month/start date: {trip.get('start_date') or 'flexible'}\n"
        f"- Target length: {target_days} days\n"
        f"- Budget (AUD): ${budget_min:,.0f} to ${budget_max:,.0f}\n"
        f"- Holiday style: {', '.join(chips) or 'Family beach holiday'}\n"
        f"- Kids' ages at travel time: {kids}\n\n"
        "WHAT OUR FAMILY LOVES (weights & manual priorities):\n"
        + ("\n".join(tag_lines) or "- No tags yet")
        + "\n\nPAST TRIP NOTES & 'DO DIFFERENTLY' LESSONS:\n"
        + ("\n".join(past_lines) or "- No past trip items yet")
        + "\n\nSHORTLISTED RESORTS TO SCORE:\n"
        + ("\n".join(cand_lines) or "- None")
        + "\n\nTASK:\n"
        "1. Recommend ideal_days_ai (integer) and a short 1-sentence ideal_days_note comparing it to our target_days.\n"
        "2. Score EVERY shortlisted candidate above from 0 to 100.\n"
        "   - match_headline: 3-6 friendly words (e.g., 'Great slides & kids\' club').\n"
        "   - why_like: 1 short sentence tied to our likes & kids' ages.\n"
        "   - watch_out: 1 short sentence tied to our dislikes, weather, transfer, or budget.\n"
        "3. Suggest 2 or 3 unexpected 'Surprise Ideas' (different resorts/regions matching our style & budget). "
        f"Avoid repeating these already-added surprise ideas: {existing_wc}. "
        "Include approximate lat/lng coordinates and realistic AUD price estimates."
    )


def _gemini_suggest_sync(prompt: str, model: str, api_key: str) -> _RecommendationResponse:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=55_000))
    resp = client.models.generate_content(
        model=model,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=_RecommendationResponse,
            temperature=0.35,
        ),
    )
    return _RecommendationResponse.model_validate_json(resp.text or "{}")


def _local_fallback(ctx: dict[str, Any]) -> _RecommendationResponse:
    """Instant, deterministic scorer when GEMINI_API_KEY is unset or unavailable."""
    trip = ctx["trip"]
    budget_min = float(trip.get("budget_min_aud") or 6700)
    budget_max = float(trip.get("budget_aud") or 10000)
    target_days = int(trip.get("target_days") or 9)
    chips = {c.lower() for c in (trip.get("trip_type_chips") or [])}
    kids_ages = [k["age"] for k in (trip.get("kids_ages") or []) if k.get("age") is not None]
    youngest = min(kids_ages) if kids_ages else 5

    tag_levels = {t["name"].lower(): t["effective_level"] for t in ctx["loves"]["tags"]}
    wants_slides = tag_levels.get("great slides") == "must_have"
    wants_kids_club = tag_levels.get("great kids' club") == "must_have"
    wants_short_transfer = tag_levels.get("short transfer") == "must_have"
    avoids_rain = tag_levels.get("wet weather") == "avoid"
    avoids_buffet = tag_levels.get("repetitive buffet") == "avoid"
    avoids_loud = tag_levels.get("loud pool") == "avoid"

    if target_days < 8 and ("drop & flop" in chips or "beach" in chips):
        ideal_days = 9
        ideal_note = f"With flying from Australia and kids (youngest {youngest}), 9 days gives you a calm rhythm instead of feeling rushed in {target_days}."
    elif target_days > 11:
        ideal_days = 10
        ideal_note = f"About 10 days is the sweet spot before kids get tired of resort dining — slightly tighter than your {target_days}-day target."
    else:
        ideal_days = target_days
        ideal_note = f"{target_days} days is a lovely sweet spot for flight time, settling in, and relaxed pool days without rushing."

    scores: list[_CandidateScore] = []
    for c in ctx["candidates"]:
        score = 72
        wp = int(c.get("waterpark_score") or 3)
        kc = int(c.get("kids_club_score") or 3)
        total = float(c.get("est_total_aud") or budget_max)
        weather = (c.get("weather_risk") or "").lower()
        notes = (c.get("quote_notes") or "").lower()
        name_loc = f"{c['name']} {c.get('region') or ''} {c.get('country') or ''}".lower()

        likes: list[str] = []
        watches: list[str] = []

        if wp >= 4:
            score += 9 if wants_slides else 5
            likes.append("great slides & splash fun")
        elif wants_slides:
            score -= 5
            watches.append("smaller slide zone than top waterpark picks")

        if kc >= 5:
            score += 9 if wants_kids_club else 5
            likes.append("standout kids' club")
        elif kc >= 4:
            score += 4
            likes.append("good kids' club")

        if "15-min" in notes or "10-min" in notes or "25-min" in notes or "short" in notes:
            score += 6 if wants_short_transfer else 3
            likes.append("easy airport transfer")
        elif "fiji" in name_loc:
            watches.append("longer Coral Coast drive from Nadi")

        if "high rain" in weather:
            score -= 18 if avoids_rain else 12
            watches.append("wet-weather and rough surf risk in Sept")
        elif "very low rain" in weather or "low rain" in weather or "dry season" in weather:
            score += 6
            likes.append("reliable dry-season sun")
        elif "moderate" in weather:
            watches.append("chance of passing afternoon showers")

        if total <= budget_max and total >= budget_min - 500:
            score += 4
        elif total > budget_max:
            score -= 7
            watches.append(f"about ${total - budget_max:,.0f} above max budget")
        elif total < budget_min:
            score += 5
            likes.append("plenty of budget headroom")

        if "all-inclusive" in notes and avoids_buffet:
            watches.append("mix in à-la-carte nights to avoid buffet fatigue")
        if avoids_loud and "huge" in notes:
            watches.append("ask for a quieter room away from the main pool")
        if "calm" in notes or "nusa dua" in name_loc or "samui" in name_loc:
            likes.append("calm beach water")

        if "snow" in chips and "fiji" in name_loc:
            score -= 15
            watches.append("beach trip, not a snow holiday")

        score = max(35, min(98, round(score)))
        headline_parts = likes[:2] if likes else ["solid family option"]
        headline = " & ".join(p.capitalize() if i == 0 else p for i, p in enumerate(headline_parts))
        if len(headline) > 38:
            headline = likes[0].capitalize() if likes else "Family-friendly stay"

        why = (
            "Brings " + ", ".join(likes[:2]) + (f", ideal for kids aged {', '.join(str(a) for a in sorted(kids_ages))}." if kids_ages else ".")
            if likes
            else "Comfortable resort option that fits the general family brief."
        )
        watch = (watches[0].capitalize() + ".") if watches else "Double-check school holiday flight prices early."

        scores.append(
            _CandidateScore(
                candidate_id=c["id"],
                score=score,
                match_headline=headline,
                why_like=why,
                watch_out=watch,
            )
        )

    # Fresh Surprise Ideas (different from the 8 seeded resorts)
    if "snow" in chips:
        surprises = [
            _SurpriseIdea(
                name="Club Med Tomamu Hokkaido",
                country="Japan",
                region="Hokkaido",
                est_total_aud=9800.0,
                flights_aud=3800.0,
                accom_food_aud=6000.0,
                waterpark_score=4,
                kids_club_score=5,
                weather_risk="Cool & crisp; indoor wave pool keeps kids busy in any weather.",
                quote_notes="Includes indoor Mina-Mina wave pool, ski lessons (in winter), or green-season family adventures.",
                match_headline="Indoor wave pool & club",
                why_like="Unforgettable mix of Japanese family hospitality, huge indoor wave pool, and great kids' club.",
                watch_out="Longer travel day from Australia compared with Fiji or Bali.",
                score=84,
                lat=43.0631,
                lng=142.6264,
            ),
            _SurpriseIdea(
                name="Queenstown Lakeside Family Retreat",
                country="New Zealand",
                region="Otago",
                est_total_aud=7900.0,
                flights_aud=2000.0,
                accom_food_aud=5900.0,
                waterpark_score=2,
                kids_club_score=3,
                weather_risk="Crisp mountain air with snow peaks in early Sept.",
                quote_notes="Short flight across the ditch, gondola & luge rides, plus cosy apartment kitchens.",
                match_headline="Short flight & big views",
                why_like="Easy flight time and heaps of active outdoor fun for curious kids.",
                watch_out="Less of a drop-and-flop resort vibe without a full kids' club.",
                score=81,
                lat=-45.0312,
                lng=168.6626,
            ),
        ]
    else:
        surprises = [
            _SurpriseIdea(
                name="Jean-Michel Cousteau Resort",
                country="Fiji",
                region="Savusavu, Vanua Levu",
                est_total_aud=9600.0,
                flights_aud=3400.0,
                accom_food_aud=6200.0,
                waterpark_score=3,
                kids_club_score=5,
                weather_risk="Low rain risk — calm dry-season sunshine in September.",
                quote_notes="Estimated $9,000–$10,400 AUD. Dedicated buddy per kid, eco-adventures, and calm private bay.",
                match_headline="Dedicated kids' buddy",
                why_like="Ultra-calm, uncrowded paradise with legendary kids' club and personalised dining.",
                watch_out="Requires a short hopper flight from Nadi to Savusavu.",
                score=88,
                lat=-16.8035,
                lng=179.3175,
            ),
            _SurpriseIdea(
                name="Padma Resort Legian",
                country="Indonesia",
                region="Legian, Bali",
                est_total_aud=8100.0,
                flights_aud=2600.0,
                accom_food_aud=5500.0,
                waterpark_score=4,
                kids_club_score=4,
                weather_risk="Very low rain risk — prime dry season in September.",
                quote_notes="Estimated $7,500–$8,700 AUD. Awesome family pool slides, Wolly kids' club, and heaps of dining choice nearby.",
                match_headline="Great slides & dining",
                why_like="Easy stroll to dozens of restaurants (no buffet boredom!) plus great family slides and pools.",
                watch_out="Busier beach strip outside the resort than quiet Nusa Dua.",
                score=87,
                lat=-8.7042,
                lng=115.1645,
            ),
            _SurpriseIdea(
                name="Hyatt Regency Da Nang",
                country="Vietnam",
                region="Da Nang",
                est_total_aud=7600.0,
                flights_aud=3200.0,
                accom_food_aud=4400.0,
                waterpark_score=4,
                kids_club_score=4,
                weather_risk="Moderate rain risk — warm beach mornings with passing Sept showers.",
                quote_notes="Estimated $7,100–$8,200 AUD. Giant sandy kids' pool with waterslide, 20-min airport drive, near Hoi An.",
                match_headline="Short hop & huge pools",
                why_like="Spacious family residences, easy 20-minute transfer, and brilliant value inside budget.",
                watch_out="Early wet season in September can bring afternoon rain clouds.",
                score=83,
                lat=16.0175,
                lng=108.2636,
            ),
        ]

    # Filter out any surprise idea already saved in DB
    existing_lower = {n.lower() for n in ctx["existing_wildcards"]}
    fresh_surprises = [s for s in surprises if s.name.lower() not in existing_lower]
    return _RecommendationResponse(
        ideal_days_ai=ideal_days,
        ideal_days_note=ideal_note,
        candidate_scores=scores,
        surprise_ideas=fresh_surprises,
    )


async def generate_suggestions(trip_id: int) -> dict[str, Any]:
    """Compute recommendations, persist scores & Surprise Ideas, and return updated summary."""
    with db.db_session() as conn:
        trip = db.get_trip(conn, trip_id)
        if trip is None:
            raise ValueError("Trip not found")
        settings = db.get_all_settings(conn)
        ctx = _gather_context(conn, trip)

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    model = settings["gemini_model"]
    used_ai = False
    warning: str | None = None

    if api_key:
        try:
            prompt = _build_prompt(ctx)
            rec = await asyncio.to_thread(_gemini_suggest_sync, prompt, model, api_key)
            used_ai = True
        except Exception as exc:
            log.warning("Gemini suggest failed (%s): %s", type(exc).__name__, exc)
            rec = _local_fallback(ctx)
            warning = "Smart matching wasn't reachable right now, so we scored these using your family rules instead."
    else:
        rec = _local_fallback(ctx)
        warning = "Using your family's rules & past ratings (add a key in settings for live smart ideas)."

    # Save results cleanly to SQLite
    added_surprises = 0
    scored_count = 0
    with db.db_session() as conn:
        db.update_trip(
            conn,
            trip_id,
            {
                "ideal_days_ai": rec.ideal_days_ai,
                "ideal_days_note": rec.ideal_days_note.strip(),
            },
        )
        valid_ids = {c["id"] for c in ctx["candidates"]}
        for cs in rec.candidate_scores:
            if cs.candidate_id not in valid_ids:
                continue
            db.update_candidate(
                conn,
                cs.candidate_id,
                {
                    "ai_score": float(cs.score),
                    "match_headline": cs.match_headline.strip()[:60],
                    "ai_reasoning": _format_reasoning(cs.why_like, cs.watch_out),
                },
            )
            scored_count += 1

        existing_names = {
            r["name"].strip().lower()
            for r in conn.execute(
                "SELECT name FROM shortlist_candidates WHERE trip_id = ?", (trip_id,)
            ).fetchall()
        }
        for s in rec.surprise_ideas[:3]:
            if s.name.strip().lower() in existing_names:
                continue
            db.create_candidate(
                conn,
                trip_id,
                {
                    "name": s.name.strip(),
                    "country": s.country.strip(),
                    "region": s.region.strip(),
                    "est_total_aud": s.est_total_aud,
                    "flights_aud": s.flights_aud,
                    "accom_food_aud": s.accom_food_aud,
                    "waterpark_score": s.waterpark_score,
                    "kids_club_score": s.kids_club_score,
                    "weather_risk": s.weather_risk.strip(),
                    "quote_notes": s.quote_notes.strip(),
                    "ai_score": float(s.score),
                    "match_headline": s.match_headline.strip()[:60],
                    "ai_reasoning": _format_reasoning(s.why_like, s.watch_out),
                    "is_wildcard": True,
                    "status": "wishlist",
                    "lat": s.lat,
                    "lng": s.lng,
                },
            )
            existing_names.add(s.name.strip().lower())
            added_surprises += 1

        updated_trip = db.get_trip(conn, trip_id)

    return {
        "trip": updated_trip,
        "scored_count": scored_count,
        "added_surprises": added_surprises,
        "used_ai": used_ai,
        "warning": warning,
    }
