"""Idempotent seed script for Family Travel Brain.

Creates default settings, reusable tags, a sample past trip (Fiji Coral Coast 2026),
and the September 2027 Family Holiday planning trip with 8 Asia-Pacific shortlist candidates.
Running this script multiple times will never duplicate seeded records.
"""

from __future__ import annotations

import json

import db

REUSABLE_TAGS: list[tuple[str, str]] = [
    ("great slides", "liked"),
    ("short transfer", "liked"),
    ("loud pool", "disliked"),
    ("repetitive buffet", "disliked"),
    ("great kids' club", "liked"),
    ("wet weather", "disliked"),
    ("would return", "liked"),
    ("calm beach", "liked"),
]

PAST_TRIP_TITLE = "Fiji Coral Coast 2026"
PAST_TRIP_ITEMS = [
    {
        "category": "hotel",
        "name": "Shangri-La Yanuca Island",
        "rating": 5,
        "notes": "Kids spent hours on the lagoon waterpark and slides. Warmest staff who remembered both kids' names by day two.",
        "do_differently_notes": "Ask for a ground-floor Reef or Lagoon room — main pool gets lively around 3pm.",
        "lat": -18.1404,
        "lng": 177.4201,
        "visit_date": "2026-04-10",
        "confirmation_no": "FJ-88412",
        "is_favorite": 1,
        "tags": ["great slides", "great kids' club", "would return", "loud pool"],
    },
    {
        "category": "activity",
        "name": "Sigatoka River Safari",
        "rating": 5,
        "notes": "Jet boat spins were a massive hit with Lachlan and Maddie loved the village lunch and singing.",
        "do_differently_notes": "Pack dry bags and lightweight microfiber towels for the ride back.",
        "lat": -18.1419,
        "lng": 177.5082,
        "visit_date": "2026-04-12",
        "confirmation_no": "SRS-2091",
        "is_favorite": 1,
        "tags": ["would return"],
    },
    {
        "category": "restaurant",
        "name": "Lagoon Terrace Buffet",
        "rating": 3,
        "notes": "Super convenient with tired kids on night one, though the dinner spread felt similar after night three.",
        "do_differently_notes": "Book the beachfront grill or Golden Cowrie for nights 3 and 4 instead.",
        "lat": -18.1398,
        "lng": 177.4215,
        "visit_date": "2026-04-11",
        "confirmation_no": None,
        "is_favorite": 0,
        "tags": ["repetitive buffet", "loud pool"],
    },
    {
        "category": "activity",
        "name": "Kula Wild Adventure Park",
        "rating": 4,
        "notes": "Jungle waterslide and splash pad were brilliant even with a brief afternoon shower.",
        "do_differently_notes": "Arrive right at 10am opening before midday heat and afternoon rain clouds roll in.",
        "lat": -18.1462,
        "lng": 177.5236,
        "visit_date": "2026-04-14",
        "confirmation_no": None,
        "is_favorite": 0,
        "tags": ["great slides", "wet weather"],
    },
    {
        "category": "transfer",
        "name": "Nadi Airport Private Transfer",
        "rating": 3,
        "notes": "Friendly driver with clean booster seats ready, though 70 minutes felt long right after a morning flight.",
        "do_differently_notes": "Ask to stop at the supermarket near Nadi for fruit, snacks, and bottled water.",
        "lat": -17.7554,
        "lng": 177.4431,
        "visit_date": "2026-04-10",
        "confirmation_no": "TRF-551",
        "is_favorite": 0,
        "tags": [],
    },
    {
        "category": "restaurant",
        "name": "Lulu Bar at Port Denarau",
        "rating": 4,
        "notes": "Easy 20-minute hop from Nadi airport with relaxed fish and chips right by the boats.",
        "do_differently_notes": "Perfect relaxed lunch stop before heading back to the airport.",
        "lat": -17.7711,
        "lng": 177.3812,
        "visit_date": "2026-04-18",
        "confirmation_no": None,
        "is_favorite": 0,
        "tags": ["short transfer", "would return", "calm beach"],
    },
]

PLANNING_TRIP_TITLE = "September 2027 Family Holiday"
SHORTLIST_CANDIDATES = [
    {
        "name": "Outrigger Fiji Beach Resort",
        "country": "Fiji",
        "region": "Coral Coast",
        "est_total_aud": 8200.0,
        "flights_aud": 2800.0,
        "accom_food_aud": 5400.0,
        "waterpark_score": 3,
        "kids_club_score": 5,
        "weather_risk": "Low rain risk — dry season in September with warm 27°C sunny days.",
        "quote_notes": "Estimated $7,600–$8,800 AUD for 9 nights. Famous Meimei nanny service & Little Riggers kids' club.",
        "promo_blackouts": "Watch Australian school holiday surcharge dates mid-Sept.",
        "deposit_cutoff": "2027-03-31",
        "free_cancel_cutoff": "2027-08-15",
        "ai_score": 89,
        "match_headline": "Dry sun & top kids' club",
        "ai_reasoning": "Why we'd like it: Reliable dry-season sunshine, legendary kids' club, and familiar Fiji warmth.\nWatch out for: About a 70-minute Coral Coast drive from Nadi.",
        "is_wildcard": 0,
        "status": "shortlisted",
        "lat": -18.1486,
        "lng": 177.5214,
    },
    {
        "name": "Club Med Bali",
        "country": "Indonesia",
        "region": "Nusa Dua",
        "est_total_aud": 8900.0,
        "flights_aud": 2600.0,
        "accom_food_aud": 6300.0,
        "waterpark_score": 3,
        "kids_club_score": 5,
        "weather_risk": "Very low rain risk — prime dry season in Bali during September.",
        "quote_notes": "Estimated $8,300–$9,600 AUD all-inclusive (meals, drinks, kids' club & trapeze). Short 25-min airport transfer.",
        "promo_blackouts": "Early-bird family promos usually open 9–10 months ahead.",
        "deposit_cutoff": "2027-02-28",
        "free_cancel_cutoff": "2027-07-31",
        "ai_score": 92,
        "match_headline": "Easy transfer & kids' club",
        "ai_reasoning": "Why we'd like it: Effortless drop-and-flop pick with short transfer, calm Nusa Dua beach, and standout clubs for ages 5 and 10.\nWatch out for: Mix in specialty dining nights to avoid buffet fatigue.",
        "is_wildcard": 0,
        "status": "shortlisted",
        "lat": -8.7950,
        "lng": 115.2286,
    },
    {
        "name": "Paradisus by Meliá Bali",
        "country": "Indonesia",
        "region": "Nusa Dua",
        "est_total_aud": 8600.0,
        "flights_aud": 2600.0,
        "accom_food_aud": 6000.0,
        "waterpark_score": 4,
        "kids_club_score": 4,
        "weather_risk": "Very low rain risk — warm, breezy dry season in September.",
        "quote_notes": "Estimated $7,900–$9,200 AUD. Newly refreshed lagoon pools, family concierge suites, and multiple dining options.",
        "promo_blackouts": "Confirm family suite inclusions during September school holidays.",
        "deposit_cutoff": "2027-04-15",
        "free_cancel_cutoff": "2027-08-20",
        "ai_score": 88,
        "match_headline": "Great dining & lagoon pools",
        "ai_reasoning": "Why we'd like it: Plenty of restaurant variety (no buffet boredom), calm beach, and a short Nusa Dua transfer.\nWatch out for: Confirm September family suite promos early.",
        "is_wildcard": 0,
        "status": "shortlisted",
        "lat": -8.8035,
        "lng": 115.2305,
    },
    {
        "name": "Katathani Phuket Beach Resort",
        "country": "Thailand",
        "region": "Kata Noi, Phuket",
        "est_total_aud": 7400.0,
        "flights_aud": 3200.0,
        "accom_food_aud": 4200.0,
        "waterpark_score": 4,
        "kids_club_score": 4,
        "weather_risk": "High rain & surf risk — September is peak southwest monsoon on Phuket's west coast.",
        "quote_notes": "Estimated $6,800–$7,900 AUD. Great value beachfront suites and splash zone, but check weather flexibility.",
        "promo_blackouts": "Low-season rates offer generous free-cancel windows.",
        "deposit_cutoff": "2027-05-01",
        "free_cancel_cutoff": "2027-09-01",
        "ai_score": 68,
        "match_headline": "Great value, rain risk",
        "ai_reasoning": "Why we'd like it: Budget-friendly beachfront suites and fun kids' splash zone.\nWatch out for: Peak September wet weather and rough surf may cut into beach days.",
        "is_wildcard": 0,
        "status": "shortlisted",
        "lat": 7.8056,
        "lng": 98.2994,
    },
    {
        "name": "Meliá Koh Samui",
        "country": "Thailand",
        "region": "Choeng Mon, Koh Samui",
        "est_total_aud": 8500.0,
        "flights_aud": 3700.0,
        "accom_food_aud": 4800.0,
        "waterpark_score": 4,
        "kids_club_score": 4,
        "weather_risk": "Moderate/low rain risk — Gulf of Thailand stays mostly warm in Sept (monsoon starts late Oct/Nov).",
        "quote_notes": "Estimated $7,900–$9,200 AUD. Huge loop pool, boat suites, mini waterpark, and 15-min airport transfer.",
        "promo_blackouts": "Bangkok Airways Samui hops can sell out fast in Sept holidays.",
        "deposit_cutoff": "2027-04-01",
        "free_cancel_cutoff": "2027-08-25",
        "ai_score": 90,
        "match_headline": "Short hop & loop pool",
        "ai_reasoning": "Why we'd like it: Short 15-minute transfer, calm bay, loop pool with slides, and drier than Phuket in Sept.\nWatch out for: Connecting flights to Samui can book out early.",
        "is_wildcard": 0,
        "status": "shortlisted",
        "lat": 9.5698,
        "lng": 100.0815,
    },
    {
        "name": "Kimpton Kitalay Samui",
        "country": "Thailand",
        "region": "Choeng Mon, Koh Samui",
        "est_total_aud": 9800.0,
        "flights_aud": 3700.0,
        "accom_food_aud": 6100.0,
        "waterpark_score": 3,
        "kids_club_score": 5,
        "weather_risk": "Moderate/low rain risk — generally sunny mornings with occasional brief tropical showers in Sept.",
        "quote_notes": "Estimated $9,200–$10,400 AUD. Standout 500sqm Junio kids' club, calm shallow beach, and peaceful pools.",
        "promo_blackouts": "Top end of budget — watch for IHG stay-4-pay-3 or kids-eat-free deals.",
        "deposit_cutoff": "2027-04-15",
        "free_cancel_cutoff": "2027-08-28",
        "ai_score": 87,
        "match_headline": "Calm luxury & kids' club",
        "ai_reasoning": "Why we'd like it: Ultra-calm feel, shallow beach, and huge Junio kids' club close to the airport.\nWatch out for: Sits right at the top of the $10,000 budget.",
        "is_wildcard": 0,
        "status": "wishlist",
        "lat": 9.5665,
        "lng": 100.0842,
    },
    {
        "name": "Alma Resort Cam Ranh",
        "country": "Vietnam",
        "region": "Cam Ranh",
        "est_total_aud": 7200.0,
        "flights_aud": 3300.0,
        "accom_food_aud": 3900.0,
        "waterpark_score": 5,
        "kids_club_score": 4,
        "weather_risk": "Moderate rain risk — September transitions toward central coast wet season; warm mornings with passing afternoon showers.",
        "quote_notes": "Estimated $6,700–$7,800 AUD. Massive Splash Water Park with lazy river, wave pool & big slides; 15 mins from airport.",
        "promo_blackouts": "Check direct or 1-stop flight schedules into Cam Ranh (CXR).",
        "deposit_cutoff": "2027-05-01",
        "free_cancel_cutoff": "2027-09-01",
        "ai_score": 86,
        "match_headline": "Huge waterpark & slides",
        "ai_reasoning": "Why we'd like it: Unbeatable on-site waterpark, roomy family suites, and easy 15-minute transfer inside budget.\nWatch out for: Passing afternoon tropical showers in September.",
        "is_wildcard": 1,
        "status": "shortlisted",
        "lat": 12.0622,
        "lng": 109.2028,
    },
    {
        "name": "Mövenpick Resort Cam Ranh",
        "country": "Vietnam",
        "region": "Cam Ranh",
        "est_total_aud": 6900.0,
        "flights_aud": 3300.0,
        "accom_food_aud": 3600.0,
        "waterpark_score": 5,
        "kids_club_score": 4,
        "weather_risk": "Moderate rain risk — warm early-shoulder weather in Sept with occasional afternoon tropical rain.",
        "quote_notes": "Estimated $6,500–$7,500 AUD. Giant waterpark slides, rope adventure park, daily Chocolate Hour, and 10-min airport hop.",
        "promo_blackouts": "Confirm waterpark maintenance dates before locking flights.",
        "deposit_cutoff": "2027-05-15",
        "free_cancel_cutoff": "2027-09-01",
        "ai_score": 85,
        "match_headline": "Big slides & budget room",
        "ai_reasoning": "Why we'd like it: Giant slides, 10-minute airport hop, Chocolate Hour, and room left in the budget for upgrades.\nWatch out for: Check for passing Sept rain and slide maintenance dates.",
        "is_wildcard": 1,
        "status": "wishlist",
        "lat": 12.0491,
        "lng": 109.2054,
    },
]

DEFAULT_PACKING_ITEMS = [
    ("Swim & Sun", "Reef shoes for everyone"),
    ("Swim & Sun", "Long-sleeve rashies & sun hats"),
    ("Swim & Sun", "Kid-safe SPF 50+ sunscreen"),
    ("Flight Comfort", "Kids' volume-limited headphones & tablets"),
    ("Health & Extras", "Small first-aid pouch + kids' Panadol"),
]


def seed_all() -> dict[str, int]:
    """Idempotently populate settings, tags, sample past trip, and Sept 2027 shortlist."""
    db.init_db()
    summary = {"settings": 0, "tags": 0, "trips": 0, "trip_items": 0, "candidates": 0, "packing_items": 0}

    with db.db_session() as conn:
        # 1. Seed default settings only if not already present
        defaults = {
            "base_currency": "AUD",
            "kids_birthdates": json.dumps(db.DEFAULT_KIDS),
            "fx_rates": json.dumps(db.DEFAULT_FX_RATES),
        }
        for key, value in defaults.items():
            existing = conn.execute("SELECT 1 FROM settings WHERE key = ?", (key,)).fetchone()
            if not existing:
                conn.execute("INSERT INTO settings (key, value) VALUES (?, ?)", (key, value))
                summary["settings"] += 1

        # 2. Seed reusable tags
        tag_map: dict[str, int] = {}
        for name, polarity in REUSABLE_TAGS:
            row = conn.execute("SELECT id FROM tags WHERE LOWER(name) = ?", (name.lower(),)).fetchone()
            if row:
                tag_map[name] = int(row["id"])
            else:
                cur = conn.execute("INSERT INTO tags (name, polarity) VALUES (?, ?)", (name, polarity))
                tag_map[name] = int(cur.lastrowid)
                summary["tags"] += 1

        # 3. Seed sample past trip (Fiji Coral Coast 2026)
        past_trip = conn.execute(
            "SELECT id FROM trips WHERE title = ?", (PAST_TRIP_TITLE,)
        ).fetchone()
        if past_trip:
            past_trip_id = int(past_trip["id"])
        else:
            cur = conn.execute(
                """
                INSERT INTO trips (
                    title, destination, start_date, end_date, status,
                    budget_aud, target_days, trip_type_chips, notes, created_at
                ) VALUES (?, ?, ?, ?, 'past', ?, ?, ?, ?, ?)
                """,
                (
                    PAST_TRIP_TITLE,
                    "Fiji Coral Coast",
                    "2026-04-10",
                    "2026-04-18",
                    7800.0,
                    8,
                    json.dumps(["Sun", "Beach", "Drop & Flop"]),
                    "First big resort week with both kids swimming confidently. Great benchmark for what works.",
                    db.now_iso(),
                ),
            )
            past_trip_id = int(cur.lastrowid)
            summary["trips"] += 1

        for item in PAST_TRIP_ITEMS:
            existing_item = conn.execute(
                "SELECT id FROM trip_items WHERE trip_id = ? AND name = ?",
                (past_trip_id, item["name"]),
            ).fetchone()
            if existing_item:
                item_id = int(existing_item["id"])
            else:
                cur = conn.execute(
                    """
                    INSERT INTO trip_items (
                        trip_id, category, name, rating, notes, do_differently_notes,
                        lat, lng, visit_date, confirmation_no, is_favorite
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        past_trip_id,
                        item["category"],
                        item["name"],
                        item["rating"],
                        item["notes"],
                        item["do_differently_notes"],
                        item["lat"],
                        item["lng"],
                        item["visit_date"],
                        item["confirmation_no"],
                        item["is_favorite"],
                    ),
                )
                item_id = int(cur.lastrowid)
                summary["trip_items"] += 1

            for tag_name in item["tags"]:
                tid = tag_map.get(tag_name)
                if tid:
                    conn.execute(
                        "INSERT OR IGNORE INTO item_tags (trip_item_id, tag_id) VALUES (?, ?)",
                        (item_id, tid),
                    )

        # 4. Seed planning trip (September 2027 Family Holiday)
        plan_trip = conn.execute(
            "SELECT id FROM trips WHERE title = ?", (PLANNING_TRIP_TITLE,)
        ).fetchone()
        if plan_trip:
            plan_trip_id = int(plan_trip["id"])
        else:
            cur = conn.execute(
                """
                INSERT INTO trips (
                    title, destination, start_date, end_date, status,
                    budget_min_aud, budget_aud, target_days, ideal_days_ai, ideal_days_note,
                    trip_type_chips, notes, created_at
                ) VALUES (?, ?, ?, ?, 'planning', ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    PLANNING_TRIP_TITLE,
                    "Asia-Pacific",
                    "2027-09-18",
                    "2027-09-27",
                    6700.0,
                    10000.0,
                    9,
                    9,
                    "9 days is a lovely sweet spot for flight time, settling in, and relaxed pool days without rushing.",
                    json.dumps(["Sun", "Beach", "Drop & Flop"]),
                    "Target budget $6,700–$10,000 AUD for 8–10 days. Looking for warm sunshine, great kids' pools/slides, and easy airport transfers.",
                    db.now_iso(),
                ),
            )
            plan_trip_id = int(cur.lastrowid)
            summary["trips"] += 1

        for cand in SHORTLIST_CANDIDATES:
            existing_cand = conn.execute(
                "SELECT id FROM shortlist_candidates WHERE trip_id = ? AND name = ?",
                (plan_trip_id, cand["name"]),
            ).fetchone()
            if not existing_cand:
                conn.execute(
                    """
                    INSERT INTO shortlist_candidates (
                        trip_id, name, country, region, est_total_aud, flights_aud, accom_food_aud,
                        waterpark_score, kids_club_score, weather_risk, quote_notes, promo_blackouts,
                        deposit_cutoff, free_cancel_cutoff, ai_score, match_headline, ai_reasoning,
                        is_wildcard, status, lat, lng
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        plan_trip_id,
                        cand["name"],
                        cand["country"],
                        cand["region"],
                        cand["est_total_aud"],
                        cand["flights_aud"],
                        cand["accom_food_aud"],
                        cand["waterpark_score"],
                        cand["kids_club_score"],
                        cand["weather_risk"],
                        cand["quote_notes"],
                        cand["promo_blackouts"],
                        cand["deposit_cutoff"],
                        cand["free_cancel_cutoff"],
                        cand["ai_score"],
                        cand.get("match_headline"),
                        cand["ai_reasoning"],
                        cand["is_wildcard"],
                        cand["status"],
                        cand["lat"],
                        cand["lng"],
                    ),
                )
                summary["candidates"] += 1
            else:
                # Keep seeded match headline / reasoning tidy if still unset
                conn.execute(
                    """
                    UPDATE shortlist_candidates
                    SET match_headline = COALESCE(match_headline, ?),
                        ai_reasoning = CASE WHEN ai_reasoning NOT LIKE 'Why we''d like it:%' THEN ? ELSE ai_reasoning END
                    WHERE id = ?
                    """,
                    (cand.get("match_headline"), cand["ai_reasoning"], existing_cand["id"]),
                )

        # Ensure seeded planning trip has budget_min_aud and ideal_days_note set
        conn.execute(
            """
            UPDATE trips
            SET budget_min_aud = COALESCE(budget_min_aud, 6700.0),
                ideal_days_note = COALESCE(ideal_days_note, '9 days is a lovely sweet spot for flight time, settling in, and relaxed pool days without rushing.')
            WHERE id = ?
            """,
            (plan_trip_id,),
        )

        for category, label in DEFAULT_PACKING_ITEMS:
            existing_pack = conn.execute(
                "SELECT id FROM packing_items WHERE trip_id = ? AND label = ?",
                (plan_trip_id, label),
            ).fetchone()
            if not existing_pack:
                conn.execute(
                    "INSERT INTO packing_items (trip_id, category, label, checked) VALUES (?, ?, ?, 0)",
                    (plan_trip_id, category, label),
                )
                summary["packing_items"] += 1

    return summary


if __name__ == "__main__":
    result = seed_all()
    print(f"Seed complete: {result}")
