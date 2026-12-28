"""Computes 'What Our Family Loves' from past ratings, favorites, tags, and manual preferences."""

from __future__ import annotations

import sqlite3
from typing import Any

# Simple 3-button preference levels mapped to manual_weight_override values:
#   "avoid"     -> -2.0
#   "nice"      ->  1.0
#   "must_have" ->  2.5
#   None (auto) ->  NULL
PREFERENCE_TO_WEIGHT: dict[str, float] = {
    "avoid": -2.0,
    "nice": 1.0,
    "must_have": 2.5,
}


def weight_to_preference(weight: float | None) -> str | None:
    if weight is None:
        return None
    if weight <= -0.5:
        return "avoid"
    if weight >= 2.0:
        return "must_have"
    return "nice"


def compute_family_loves(conn: sqlite3.Connection) -> dict[str, Any]:
    """Build a plain-English summary and full per-tag preference breakdown."""
    tag_rows = conn.execute(
        """
        SELECT
            t.id,
            t.name,
            t.polarity,
            t.manual_weight_override,
            COUNT(ti.id) AS total_uses,
            SUM(CASE WHEN ti.rating >= 4 OR ti.is_favorite = 1 THEN 1 ELSE 0 END) AS loved_uses,
            SUM(CASE WHEN ti.rating IS NOT NULL AND ti.rating <= 3 AND ti.is_favorite = 0 THEN 1 ELSE 0 END) AS mixed_uses,
            AVG(ti.rating) AS avg_rating
        FROM tags t
        LEFT JOIN item_tags it ON it.tag_id = t.id
        LEFT JOIN trip_items ti ON ti.id = it.trip_item_id
        GROUP BY t.id
        ORDER BY t.name ASC
        """
    ).fetchall()

    tag_entries: list[dict[str, Any]] = []
    must_haves: list[dict[str, Any]] = []
    nice_to_haves: list[dict[str, Any]] = []
    avoids: list[dict[str, Any]] = []

    for row in tag_rows:
        r = dict(row)
        total_uses = int(r["total_uses"] or 0)
        loved_uses = int(r["loved_uses"] or 0)
        mixed_uses = int(r["mixed_uses"] or 0)
        avg_rating = round(float(r["avg_rating"]), 1) if r["avg_rating"] is not None else None
        polarity = r["polarity"]
        manual_weight = r["manual_weight_override"]

        # Automatic score calculation from polarity, star ratings, and tag usage frequency
        if polarity == "disliked":
            auto_score = -1.0 - (0.35 * total_uses)
            if avg_rating is not None and avg_rating <= 3.0:
                auto_score -= 0.4
        elif polarity == "liked":
            auto_score = 0.8 + (0.45 * loved_uses) + (0.15 * total_uses)
            if avg_rating is not None and avg_rating >= 4.5:
                auto_score += 0.5
        else:
            if avg_rating is not None:
                auto_score = (avg_rating - 3.2) * 0.75
            else:
                auto_score = 0.0

        auto_score = round(max(-3.0, min(3.0, auto_score)), 2)

        manual_choice = weight_to_preference(manual_weight)
        effective_score = float(manual_weight) if manual_weight is not None else auto_score

        if effective_score <= -0.5:
            effective_level = "avoid"
        elif effective_score >= 2.0:
            effective_level = "must_have"
        else:
            effective_level = "nice"

        # Friendly plain-English summary note for each tag
        if total_uses == 0:
            evidence = "Not used on a trip yet"
        elif polarity == "disliked":
            evidence = f"Noted on {total_uses} spot" + ("s" if total_uses != 1 else "")
        elif loved_uses > 0:
            evidence = f"Loved in {loved_uses} spot" + ("s" if loved_uses != 1 else "")
            if avg_rating is not None:
                evidence += f" (avg {avg_rating}★)"
        else:
            evidence = f"Mentioned {total_uses} time" + ("s" if total_uses != 1 else "")

        entry = {
            "id": r["id"],
            "name": r["name"],
            "kind": polarity,
            "total_uses": total_uses,
            "loved_uses": loved_uses,
            "mixed_uses": mixed_uses,
            "avg_rating": avg_rating,
            "auto_score": auto_score,
            "effective_score": round(effective_score, 2),
            "manual_choice": manual_choice,
            "effective_level": effective_level,
            "is_custom": manual_choice is not None,
            "evidence": evidence,
        }
        tag_entries.append(entry)

        if effective_level == "must_have":
            must_haves.append(entry)
        elif effective_level == "avoid":
            avoids.append(entry)
        else:
            nice_to_haves.append(entry)

    # Sort tags so highest priority loves and strongest avoids sit neatly in order
    tag_entries.sort(key=lambda x: (-abs(x["effective_score"]), -x["total_uses"], x["name"]))
    must_haves.sort(key=lambda x: (-x["effective_score"], x["name"]))
    nice_to_haves.sort(key=lambda x: (-x["effective_score"], x["name"]))
    avoids.sort(key=lambda x: (x["effective_score"], x["name"]))

    # Aggregate past trip stats for warm headline summary
    stats_row = conn.execute(
        """
        SELECT
            COUNT(*) AS rated_count,
            SUM(CASE WHEN rating >= 4 OR is_favorite = 1 THEN 1 ELSE 0 END) AS loved_count,
            AVG(rating) AS avg_rating
        FROM trip_items
        WHERE rating IS NOT NULL OR is_favorite = 1
        """
    ).fetchone()

    top_places_rows = conn.execute(
        """
        SELECT ti.id, ti.name, ti.category, ti.rating, ti.is_favorite, t.title AS trip_title
        FROM trip_items ti
        JOIN trips t ON t.id = ti.trip_id
        WHERE ti.rating >= 4 OR ti.is_favorite = 1
        ORDER BY ti.is_favorite DESC, COALESCE(ti.rating, 0) DESC, ti.id ASC
        LIMIT 5
        """
    ).fetchall()

    return {
        "summary": {
            "rated_count": int(stats_row["rated_count"] or 0),
            "loved_count": int(stats_row["loved_count"] or 0),
            "avg_rating": round(float(stats_row["avg_rating"]), 1) if stats_row["avg_rating"] is not None else None,
            "must_haves": [t["name"] for t in must_haves[:5]],
            "nice_to_haves": [t["name"] for t in nice_to_haves[:5]],
            "avoids": [t["name"] for t in avoids[:5]],
            "favorite_spots": [dict(r) for r in top_places_rows],
        },
        "tags": tag_entries,
    }
