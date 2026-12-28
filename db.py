"""SQLite database initialization, schema, and query helpers for Family Travel Brain."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterator

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = Path(os.environ.get("TRAVEL_BRAIN_DB", str(DATA_DIR / "travel_brain.db")))

DEFAULT_FX_RATES: dict[str, float] = {
    "AUD": 1.0,
    "FJD": 1.48,
    "IDR": 10450.0,
    "THB": 22.4,
    "VND": 16600.0,
    "USD": 0.65,
    "NZD": 1.10,
}

DEFAULT_KIDS: list[dict[str, str]] = [
    {"name": "Lachlan", "birthdate": "2017-01-01"},
    {"name": "Maddie", "birthdate": "2022-01-01"},
]

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS trips (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    destination TEXT,
    start_date TEXT,
    end_date TEXT,
    status TEXT NOT NULL DEFAULT 'planning' CHECK(status IN ('past', 'planning', 'booked')),
    budget_aud REAL,
    target_days INT,
    ideal_days_ai INT,
    trip_type_chips TEXT,
    notes TEXT,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS trip_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trip_id INTEGER NOT NULL REFERENCES trips(id) ON DELETE CASCADE,
    category TEXT NOT NULL CHECK(category IN ('hotel', 'restaurant', 'activity', 'flight', 'transfer')),
    name TEXT NOT NULL,
    rating INT CHECK(rating IS NULL OR (rating >= 1 AND rating <= 5)),
    notes TEXT,
    do_differently_notes TEXT,
    lat REAL,
    lng REAL,
    visit_date TEXT,
    confirmation_no TEXT,
    is_favorite INT NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    polarity TEXT NOT NULL DEFAULT 'neutral' CHECK(polarity IN ('liked', 'disliked', 'neutral')),
    manual_weight_override REAL
);

CREATE TABLE IF NOT EXISTS item_tags (
    trip_item_id INTEGER NOT NULL REFERENCES trip_items(id) ON DELETE CASCADE,
    tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (trip_item_id, tag_id)
);

CREATE TABLE IF NOT EXISTS shortlist_candidates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trip_id INTEGER NOT NULL REFERENCES trips(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    country TEXT,
    region TEXT,
    est_total_aud REAL,
    flights_aud REAL,
    accom_food_aud REAL,
    waterpark_score INT,
    kids_club_score INT,
    weather_risk TEXT,
    quote_notes TEXT,
    promo_blackouts TEXT,
    deposit_cutoff TEXT,
    free_cancel_cutoff TEXT,
    ai_score REAL,
    ai_reasoning TEXT,
    is_wildcard INT NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'shortlisted' CHECK(status IN ('shortlisted', 'wishlist', 'booked', 'ruled_out')),
    lat REAL,
    lng REAL
);

CREATE TABLE IF NOT EXISTS packing_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trip_id INTEGER NOT NULL REFERENCES trips(id) ON DELETE CASCADE,
    category TEXT,
    label TEXT NOT NULL,
    checked INT NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS staging_imports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_type TEXT NOT NULL CHECK(source_type IN ('takeout', 'pdf', 'xlsx', 'csv')),
    raw_filename TEXT,
    parsed_payload TEXT,
    status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending', 'committed', 'discarded')),
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS geocode_cache (
    lat_round REAL NOT NULL,
    lng_round REAL NOT NULL,
    display_name TEXT,
    country TEXT,
    city TEXT,
    PRIMARY KEY (lat_round, lng_round)
);

CREATE TABLE IF NOT EXISTS place_search_cache (
    query_key TEXT PRIMARY KEY,
    lat REAL,
    lng REAL,
    formatted_address TEXT,
    place_id TEXT,
    google_maps_uri TEXT,
    provider TEXT,
    updated_at TEXT
);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def get_connection() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


@contextmanager
def db_session() -> Iterator[sqlite3.Connection]:
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, col_def: str) -> None:
    cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_def}")


def init_db() -> None:
    with db_session() as conn:
        conn.executescript(SCHEMA_SQL)
        _ensure_column(conn, "trips", "budget_min_aud", "REAL")
        _ensure_column(conn, "trips", "ideal_days_note", "TEXT")
        _ensure_column(conn, "shortlist_candidates", "match_headline", "TEXT")
        _ensure_column(conn, "trip_items", "address", "TEXT")
        _ensure_column(conn, "trip_items", "place_id", "TEXT")
        _ensure_column(conn, "trip_items", "google_maps_uri", "TEXT")
        # Normalize legacy 0-10 seed scores to the 0-100 match percentage scale
        conn.execute(
            "UPDATE shortlist_candidates SET ai_score = ROUND(ai_score * 10) "
            "WHERE ai_score IS NOT NULL AND ai_score > 0 AND ai_score <= 10"
        )


def create_clean_backup(destination_path: Path) -> Path:
    """Create a consistent standalone SQLite backup snapshot."""
    destination_path.parent.mkdir(parents=True, exist_ok=True)
    src = get_connection()
    dst = sqlite3.connect(str(destination_path))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return destination_path


# ---------------------------------------------------------------------------
# Settings & Kid Ages
# ---------------------------------------------------------------------------

def get_setting(conn: sqlite3.Connection, key: str, default: Any = None) -> Any:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    if row is None or row["value"] is None:
        return default
    return row["value"]


def set_setting(conn: sqlite3.Connection, key: str, value: Any) -> None:
    serialized = value if isinstance(value, str) else json.dumps(value)
    conn.execute(
        "INSERT INTO settings (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, serialized),
    )


def get_kids_birthdates(conn: sqlite3.Connection) -> list[dict[str, str]]:
    raw = get_setting(conn, "kids_birthdates")
    if not raw:
        return list(DEFAULT_KIDS)
    try:
        data = json.loads(raw)
        if isinstance(data, list):
            return data
    except (ValueError, TypeError):
        pass
    return list(DEFAULT_KIDS)


def get_fx_rates(conn: sqlite3.Connection) -> dict[str, float]:
    raw = get_setting(conn, "fx_rates")
    if not raw:
        return dict(DEFAULT_FX_RATES)
    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            return {str(k).upper(): float(v) for k, v in data.items()}
    except (ValueError, TypeError):
        pass
    return dict(DEFAULT_FX_RATES)


def parse_iso_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def compute_age_on(birthdate_str: str | None, reference_date: date) -> int | None:
    bday = parse_iso_date(birthdate_str)
    if bday is None:
        return None
    years = reference_date.year - bday.year
    if (reference_date.month, reference_date.day) < (bday.month, bday.day):
        years -= 1
    return max(0, years)


def calculate_kids_ages(
    kids: list[dict[str, str]],
    target_date_str: str | None = None,
) -> list[dict[str, Any]]:
    ref_date = parse_iso_date(target_date_str) or date.today()
    result: list[dict[str, Any]] = []
    for kid in kids:
        name = str(kid.get("name", "")).strip()
        bday = str(kid.get("birthdate", "")).strip()
        if not name:
            continue
        result.append(
            {
                "name": name,
                "birthdate": bday,
                "age": compute_age_on(bday, ref_date),
            }
        )
    return result


def get_all_settings(conn: sqlite3.Connection) -> dict[str, Any]:
    base_currency = get_setting(conn, "base_currency", "AUD") or "AUD"
    kids = get_kids_birthdates(conn)
    fx_rates = get_fx_rates(conn)
    default_model = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite") or "gemini-3.5-flash-lite"
    gemini_model = get_setting(conn, "gemini_model", "") or default_model
    return {
        "base_currency": base_currency,
        "kids_birthdates": kids,
        "kids_current_ages": calculate_kids_ages(kids),
        "fx_rates": fx_rates,
        "gemini_model": gemini_model,
        "default_gemini_model": default_model,
        "ai_connected": bool(os.environ.get("GEMINI_API_KEY", "").strip()),
    }


# ---------------------------------------------------------------------------
# Trips & Trip Items
# ---------------------------------------------------------------------------

def _parse_chips(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [str(x) for x in parsed if str(x).strip()]
    except (ValueError, TypeError):
        pass
    return [c.strip() for c in raw.split(",") if c.strip()]


def _serialize_trip_row(row: sqlite3.Row, kids: list[dict[str, str]]) -> dict[str, Any]:
    d = dict(row)
    d["trip_type_chips"] = _parse_chips(d.get("trip_type_chips"))
    d["kids_ages"] = calculate_kids_ages(kids, d.get("start_date"))
    return d


def list_trips(conn: sqlite3.Connection, status: str | None = None) -> list[dict[str, Any]]:
    kids = get_kids_birthdates(conn)
    if status:
        rows = conn.execute(
            "SELECT * FROM trips WHERE status = ? ORDER BY COALESCE(start_date, created_at) DESC, id DESC",
            (status,),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM trips ORDER BY COALESCE(start_date, created_at) DESC, id DESC"
        ).fetchall()

    trips: list[dict[str, Any]] = []
    for row in rows:
        trip = _serialize_trip_row(row, kids)
        trip["items"] = list_trip_items(conn, trip["id"])
        trip["shortlist_count"] = conn.execute(
            "SELECT COUNT(*) AS c FROM shortlist_candidates WHERE trip_id = ?",
            (trip["id"],),
        ).fetchone()["c"]
        trips.append(trip)
    return trips


def get_trip(conn: sqlite3.Connection, trip_id: int) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM trips WHERE id = ?", (trip_id,)).fetchone()
    if row is None:
        return None
    kids = get_kids_birthdates(conn)
    trip = _serialize_trip_row(row, kids)
    trip["items"] = list_trip_items(conn, trip_id)
    trip["candidates"] = list_candidates(conn, trip_id)
    trip["packing_items"] = list_packing_items(conn, trip_id)
    return trip


def create_trip(conn: sqlite3.Connection, payload: dict[str, Any]) -> dict[str, Any]:
    chips = payload.get("trip_type_chips") or []
    cur = conn.execute(
        """
        INSERT INTO trips (
            title, destination, start_date, end_date, status,
            budget_min_aud, budget_aud, target_days, ideal_days_ai, ideal_days_note,
            trip_type_chips, notes, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            payload["title"].strip(),
            (payload.get("destination") or "").strip() or None,
            payload.get("start_date") or None,
            payload.get("end_date") or None,
            payload.get("status") or "past",
            payload.get("budget_min_aud"),
            payload.get("budget_aud"),
            payload.get("target_days"),
            payload.get("ideal_days_ai"),
            payload.get("ideal_days_note") or None,
            json.dumps(chips),
            payload.get("notes") or None,
            now_iso(),
        ),
    )
    return get_trip(conn, int(cur.lastrowid))  # type: ignore[return-value]


def update_trip(conn: sqlite3.Connection, trip_id: int, payload: dict[str, Any]) -> dict[str, Any] | None:
    existing = conn.execute("SELECT * FROM trips WHERE id = ?", (trip_id,)).fetchone()
    if existing is None:
        return None
    fields: list[str] = []
    values: list[Any] = []
    allowed = [
        "title",
        "destination",
        "start_date",
        "end_date",
        "status",
        "budget_min_aud",
        "budget_aud",
        "target_days",
        "ideal_days_ai",
        "ideal_days_note",
        "notes",
    ]
    for key in allowed:
        if key in payload:
            fields.append(f"{key} = ?")
            values.append(payload[key])
    if "trip_type_chips" in payload:
        fields.append("trip_type_chips = ?")
        values.append(json.dumps(payload["trip_type_chips"] or []))
    if fields:
        values.append(trip_id)
        conn.execute(f"UPDATE trips SET {', '.join(fields)} WHERE id = ?", values)
    return get_trip(conn, trip_id)


def delete_trip(conn: sqlite3.Connection, trip_id: int) -> bool:
    cur = conn.execute("DELETE FROM trips WHERE id = ?", (trip_id,))
    return cur.rowcount > 0


def list_trip_items(conn: sqlite3.Connection, trip_id: int) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM trip_items WHERE trip_id = ? ORDER BY COALESCE(visit_date, ''), id ASC",
        (trip_id,),
    ).fetchall()
    items: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        item["is_favorite"] = bool(item["is_favorite"])
        tag_rows = conn.execute(
            """
            SELECT t.id, t.name, t.polarity, t.manual_weight_override
            FROM tags t
            JOIN item_tags it ON it.tag_id = t.id
            WHERE it.trip_item_id = ?
            ORDER BY t.name ASC
            """,
            (item["id"],),
        ).fetchall()
        item["tags"] = [dict(tr) for tr in tag_rows]
        items.append(item)
    return items


def get_trip_item(conn: sqlite3.Connection, item_id: int) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM trip_items WHERE id = ?", (item_id,)).fetchone()
    if row is None:
        return None
    item = dict(row)
    item["is_favorite"] = bool(item["is_favorite"])
    tag_rows = conn.execute(
        """
        SELECT t.id, t.name, t.polarity, t.manual_weight_override
        FROM tags t
        JOIN item_tags it ON it.tag_id = t.id
        WHERE it.trip_item_id = ?
        ORDER BY t.name ASC
        """,
        (item_id,),
    ).fetchall()
    item["tags"] = [dict(tr) for tr in tag_rows]
    return item


def create_trip_item(conn: sqlite3.Connection, trip_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    cur = conn.execute(
        """
        INSERT INTO trip_items (
            trip_id, category, name, rating, notes, do_differently_notes,
            lat, lng, address, place_id, google_maps_uri, visit_date, confirmation_no, is_favorite
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            trip_id,
            payload.get("category") or "activity",
            payload["name"].strip(),
            payload.get("rating"),
            payload.get("notes") or None,
            payload.get("do_differently_notes") or None,
            payload.get("lat"),
            payload.get("lng"),
            payload.get("address") or payload.get("formatted_address") or None,
            payload.get("place_id") or None,
            payload.get("google_maps_uri") or None,
            payload.get("visit_date") or None,
            payload.get("confirmation_no") or None,
            1 if payload.get("is_favorite") else 0,
        ),
    )
    item_id = int(cur.lastrowid)
    tag_ids = payload.get("tag_ids") or []
    for tid in tag_ids:
        conn.execute(
            "INSERT OR IGNORE INTO item_tags (trip_item_id, tag_id) VALUES (?, ?)",
            (item_id, int(tid)),
        )
    return get_trip_item(conn, item_id)  # type: ignore[return-value]


def update_trip_item(conn: sqlite3.Connection, item_id: int, payload: dict[str, Any]) -> dict[str, Any] | None:
    existing = conn.execute("SELECT * FROM trip_items WHERE id = ?", (item_id,)).fetchone()
    if existing is None:
        return None
    fields: list[str] = []
    values: list[Any] = []
    allowed = [
        "category",
        "name",
        "rating",
        "notes",
        "do_differently_notes",
        "lat",
        "lng",
        "address",
        "place_id",
        "google_maps_uri",
        "visit_date",
        "confirmation_no",
    ]
    for key in allowed:
        if key in payload:
            fields.append(f"{key} = ?")
            values.append(payload[key])
    if "is_favorite" in payload:
        fields.append("is_favorite = ?")
        values.append(1 if payload["is_favorite"] else 0)
    if fields:
        values.append(item_id)
        conn.execute(f"UPDATE trip_items SET {', '.join(fields)} WHERE id = ?", values)
    if "tag_ids" in payload and isinstance(payload["tag_ids"], list):
        conn.execute("DELETE FROM item_tags WHERE trip_item_id = ?", (item_id,))
        for tid in payload["tag_ids"]:
            conn.execute(
                "INSERT OR IGNORE INTO item_tags (trip_item_id, tag_id) VALUES (?, ?)",
                (item_id, int(tid)),
            )
    return get_trip_item(conn, item_id)


def delete_trip_item(conn: sqlite3.Connection, item_id: int) -> bool:
    cur = conn.execute("DELETE FROM trip_items WHERE id = ?", (item_id,))
    return cur.rowcount > 0


# ---------------------------------------------------------------------------
# Tags
# ---------------------------------------------------------------------------

def list_tags(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT t.id, t.name, t.polarity, t.manual_weight_override,
               COUNT(it.trip_item_id) AS usage_count
        FROM tags t
        LEFT JOIN item_tags it ON it.tag_id = t.id
        GROUP BY t.id
        ORDER BY usage_count DESC, t.name ASC
        """
    ).fetchall()
    return [dict(r) for r in rows]


def upsert_tag(conn: sqlite3.Connection, name: str, polarity: str = "liked") -> dict[str, Any]:
    clean_name = name.strip().lower()
    if polarity not in ("liked", "disliked", "neutral"):
        polarity = "neutral"
    existing = conn.execute("SELECT * FROM tags WHERE LOWER(name) = ?", (clean_name,)).fetchone()
    if existing:
        return dict(existing)
    cur = conn.execute(
        "INSERT INTO tags (name, polarity) VALUES (?, ?)",
        (clean_name, polarity),
    )
    row = conn.execute("SELECT * FROM tags WHERE id = ?", (cur.lastrowid,)).fetchone()
    return dict(row)


def update_tag_preference(
    conn: sqlite3.Connection,
    tag_id: int,
    manual_weight_override: float | None,
    polarity: str | None = None,
) -> dict[str, Any] | None:
    existing = conn.execute("SELECT * FROM tags WHERE id = ?", (tag_id,)).fetchone()
    if existing is None:
        return None
    if polarity in ("liked", "disliked", "neutral"):
        conn.execute(
            "UPDATE tags SET manual_weight_override = ?, polarity = ? WHERE id = ?",
            (manual_weight_override, polarity, tag_id),
        )
    else:
        conn.execute(
            "UPDATE tags SET manual_weight_override = ? WHERE id = ?",
            (manual_weight_override, tag_id),
        )
    row = conn.execute("SELECT * FROM tags WHERE id = ?", (tag_id,)).fetchone()
    return dict(row)


def toggle_item_tag(conn: sqlite3.Connection, item_id: int, tag_id: int) -> dict[str, Any] | None:
    existing = conn.execute(
        "SELECT 1 FROM item_tags WHERE trip_item_id = ? AND tag_id = ?",
        (item_id, tag_id),
    ).fetchone()
    if existing:
        conn.execute(
            "DELETE FROM item_tags WHERE trip_item_id = ? AND tag_id = ?",
            (item_id, tag_id),
        )
    else:
        conn.execute(
            "INSERT OR IGNORE INTO item_tags (trip_item_id, tag_id) VALUES (?, ?)",
            (item_id, tag_id),
        )
    return get_trip_item(conn, item_id)


# ---------------------------------------------------------------------------
# Shortlist Candidates & Packing List
# ---------------------------------------------------------------------------

def list_candidates(conn: sqlite3.Connection, trip_id: int | None = None) -> list[dict[str, Any]]:
    if trip_id is not None:
        rows = conn.execute(
            """
            SELECT * FROM shortlist_candidates
            WHERE trip_id = ?
            ORDER BY
                CASE status
                    WHEN 'booked' THEN 0
                    WHEN 'shortlisted' THEN 1
                    WHEN 'wishlist' THEN 2
                    ELSE 3
                END,
                is_wildcard ASC,
                COALESCE(ai_score, -1) DESC,
                COALESCE(est_total_aud, 999999) ASC,
                id ASC
            """,
            (trip_id,),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT * FROM shortlist_candidates
            ORDER BY
                CASE status
                    WHEN 'booked' THEN 0
                    WHEN 'shortlisted' THEN 1
                    WHEN 'wishlist' THEN 2
                    ELSE 3
                END,
                is_wildcard ASC,
                COALESCE(ai_score, -1) DESC,
                id ASC
            """
        ).fetchall()
    result: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        item["is_wildcard"] = bool(item["is_wildcard"])
        result.append(item)
    return result


def get_candidate(conn: sqlite3.Connection, candidate_id: int) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM shortlist_candidates WHERE id = ?", (candidate_id,)).fetchone()
    if row is None:
        return None
    item = dict(row)
    item["is_wildcard"] = bool(item["is_wildcard"])
    return item


def create_candidate(conn: sqlite3.Connection, trip_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    cur = conn.execute(
        """
        INSERT INTO shortlist_candidates (
            trip_id, name, country, region, est_total_aud, flights_aud, accom_food_aud,
            waterpark_score, kids_club_score, weather_risk, quote_notes, promo_blackouts,
            deposit_cutoff, free_cancel_cutoff, ai_score, match_headline, ai_reasoning,
            is_wildcard, status, lat, lng
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            trip_id,
            payload["name"].strip(),
            payload.get("country") or None,
            payload.get("region") or None,
            payload.get("est_total_aud"),
            payload.get("flights_aud"),
            payload.get("accom_food_aud"),
            payload.get("waterpark_score"),
            payload.get("kids_club_score"),
            payload.get("weather_risk") or None,
            payload.get("quote_notes") or None,
            payload.get("promo_blackouts") or None,
            payload.get("deposit_cutoff") or None,
            payload.get("free_cancel_cutoff") or None,
            payload.get("ai_score"),
            payload.get("match_headline") or None,
            payload.get("ai_reasoning") or None,
            1 if payload.get("is_wildcard") else 0,
            payload.get("status") or "shortlisted",
            payload.get("lat"),
            payload.get("lng"),
        ),
    )
    return get_candidate(conn, int(cur.lastrowid))  # type: ignore[return-value]


def update_candidate(
    conn: sqlite3.Connection, candidate_id: int, payload: dict[str, Any]
) -> dict[str, Any] | None:
    existing = conn.execute("SELECT * FROM shortlist_candidates WHERE id = ?", (candidate_id,)).fetchone()
    if existing is None:
        return None
    fields: list[str] = []
    values: list[Any] = []
    allowed = [
        "name",
        "country",
        "region",
        "est_total_aud",
        "flights_aud",
        "accom_food_aud",
        "waterpark_score",
        "kids_club_score",
        "weather_risk",
        "quote_notes",
        "promo_blackouts",
        "deposit_cutoff",
        "free_cancel_cutoff",
        "ai_score",
        "match_headline",
        "ai_reasoning",
        "status",
        "lat",
        "lng",
    ]
    for key in allowed:
        if key in payload:
            fields.append(f"{key} = ?")
            values.append(payload[key])
    if "is_wildcard" in payload:
        fields.append("is_wildcard = ?")
        values.append(1 if payload["is_wildcard"] else 0)
    if fields:
        values.append(candidate_id)
        conn.execute(f"UPDATE shortlist_candidates SET {', '.join(fields)} WHERE id = ?", values)
    return get_candidate(conn, candidate_id)


def delete_candidate(conn: sqlite3.Connection, candidate_id: int) -> bool:
    cur = conn.execute("DELETE FROM shortlist_candidates WHERE id = ?", (candidate_id,))
    return cur.rowcount > 0


def list_packing_items(conn: sqlite3.Connection, trip_id: int) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM packing_items WHERE trip_id = ? ORDER BY checked ASC, category ASC, id ASC",
        (trip_id,),
    ).fetchall()
    result: list[dict[str, Any]] = []
    for row in rows:
        d = dict(row)
        d["checked"] = bool(d["checked"])
        result.append(d)
    return result


def create_packing_item(conn: sqlite3.Connection, trip_id: int, label: str, category: str = "Essentials") -> dict[str, Any]:
    cur = conn.execute(
        "INSERT INTO packing_items (trip_id, category, label, checked) VALUES (?, ?, ?, 0)",
        (trip_id, category.strip() or "Essentials", label.strip()),
    )
    row = conn.execute("SELECT * FROM packing_items WHERE id = ?", (cur.lastrowid,)).fetchone()
    d = dict(row)
    d["checked"] = bool(d["checked"])
    return d


def toggle_packing_item(conn: sqlite3.Connection, packing_id: int, checked: bool) -> dict[str, Any] | None:
    cur = conn.execute(
        "UPDATE packing_items SET checked = ? WHERE id = ?",
        (1 if checked else 0, packing_id),
    )
    if cur.rowcount == 0:
        return None
    row = conn.execute("SELECT * FROM packing_items WHERE id = ?", (packing_id,)).fetchone()
    d = dict(row)
    d["checked"] = bool(d["checked"])
    return d


def delete_packing_item(conn: sqlite3.Connection, packing_id: int) -> bool:
    cur = conn.execute("DELETE FROM packing_items WHERE id = ?", (packing_id,))
    return cur.rowcount > 0


# ---------------------------------------------------------------------------
# Staging Imports (Quick Review)
# ---------------------------------------------------------------------------

def list_staging_imports(conn: sqlite3.Connection, status: str | None = "pending") -> list[dict[str, Any]]:
    if status:
        rows = conn.execute(
            "SELECT * FROM staging_imports WHERE status = ? ORDER BY id DESC",
            (status,),
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM staging_imports ORDER BY id DESC").fetchall()
    results: list[dict[str, Any]] = []
    for row in rows:
        d = dict(row)
        try:
            d["items"] = json.loads(d.get("parsed_payload") or "[]")
        except (ValueError, TypeError):
            d["items"] = []
        d.pop("parsed_payload", None)
        results.append(d)
    return results


def create_staging_import(
    conn: sqlite3.Connection,
    source_type: str,
    raw_filename: str,
    parsed_items: list[dict[str, Any]],
) -> dict[str, Any]:
    cur = conn.execute(
        """
        INSERT INTO staging_imports (source_type, raw_filename, parsed_payload, status, created_at)
        VALUES (?, ?, ?, 'pending', ?)
        """,
        (source_type, raw_filename, json.dumps(parsed_items), now_iso()),
    )
    row = conn.execute("SELECT * FROM staging_imports WHERE id = ?", (cur.lastrowid,)).fetchone()
    d = dict(row)
    d["items"] = parsed_items
    d.pop("parsed_payload", None)
    return d


def update_staging_status(conn: sqlite3.Connection, import_id: int, status: str) -> bool:
    cur = conn.execute(
        "UPDATE staging_imports SET status = ? WHERE id = ?",
        (status, import_id),
    )
    return cur.rowcount > 0


def get_staging_import(conn: sqlite3.Connection, import_id: int) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM staging_imports WHERE id = ?", (import_id,)).fetchone()
    if row is None:
        return None
    d = dict(row)
    try:
        d["items"] = json.loads(d.get("parsed_payload") or "[]")
    except (ValueError, TypeError):
        d["items"] = []
    d.pop("parsed_payload", None)
    return d


def update_staging_items(conn: sqlite3.Connection, import_id: int, items: list[dict[str, Any]]) -> bool:
    cur = conn.execute(
        "UPDATE staging_imports SET parsed_payload = ? WHERE id = ?",
        (json.dumps(items), import_id),
    )
    return cur.rowcount > 0


# ---------------------------------------------------------------------------
# Map Pins Aggregator
# ---------------------------------------------------------------------------

def get_map_pins(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    kids = get_kids_birthdates(conn)
    pins: list[dict[str, Any]] = []

    item_rows = conn.execute(
        """
        SELECT ti.*, t.title AS trip_title, t.start_date AS trip_start_date, t.status AS trip_status
        FROM trip_items ti
        JOIN trips t ON t.id = ti.trip_id
        WHERE ti.lat IS NOT NULL AND ti.lng IS NOT NULL
        ORDER BY ti.id ASC
        """
    ).fetchall()

    for row in item_rows:
        item = dict(row)
        is_fav = bool(item["is_favorite"])
        rating = item["rating"]
        if is_fav or (rating is not None and rating >= 4):
            pin_type = "loved"
            pin_label = "Loved"
        else:
            pin_type = "mixed"
            pin_label = "Mixed"

        tag_rows = conn.execute(
            """
            SELECT t.id, t.name, t.polarity
            FROM tags t
            JOIN item_tags it ON it.tag_id = t.id
            WHERE it.trip_item_id = ?
            ORDER BY t.name ASC
            """,
            (item["id"],),
        ).fetchall()

        pins.append(
            {
                "pin_id": f"item-{item['id']}",
                "kind": "trip_item",
                "record_id": item["id"],
                "trip_id": item["trip_id"],
                "trip_title": item["trip_title"],
                "trip_start_date": item["trip_start_date"],
                "kids_ages": calculate_kids_ages(kids, item["trip_start_date"]),
                "name": item["name"],
                "subtitle": item["category"].title(),
                "category": item["category"],
                "pin_type": pin_type,
                "pin_label": pin_label,
                "rating": rating,
                "is_favorite": is_fav,
                "notes": item["notes"] or "",
                "do_differently_notes": item["do_differently_notes"] or "",
                "tags": [dict(tr) for tr in tag_rows],
                "lat": float(item["lat"]),
                "lng": float(item["lng"]),
                "address": item.get("address") or "",
                "google_maps_uri": item.get("google_maps_uri") or "",
            }
        )

    cand_rows = conn.execute(
        """
        SELECT sc.*, t.title AS trip_title, t.start_date AS trip_start_date
        FROM shortlist_candidates sc
        JOIN trips t ON t.id = sc.trip_id
        WHERE sc.lat IS NOT NULL AND sc.lng IS NOT NULL AND sc.status != 'ruled_out'
        ORDER BY sc.id ASC
        """
    ).fetchall()

    for row in cand_rows:
        cand = dict(row)
        is_wildcard = bool(cand["is_wildcard"])
        pin_type = "surprise" if is_wildcard else "wishlist"
        pin_label = "Surprise Idea" if is_wildcard else (
            "Booked" if cand["status"] == "booked" else "Shortlisted" if cand["status"] == "shortlisted" else "Wishlist"
        )
        location_parts = [p for p in [cand.get("region"), cand.get("country")] if p]
        pins.append(
            {
                "pin_id": f"idea-{cand['id']}",
                "kind": "candidate",
                "record_id": cand["id"],
                "trip_id": cand["trip_id"],
                "trip_title": cand["trip_title"],
                "trip_start_date": cand["trip_start_date"],
                "kids_ages": calculate_kids_ages(kids, cand["trip_start_date"]),
                "name": cand["name"],
                "subtitle": ", ".join(location_parts) or "Holiday Idea",
                "category": "resort",
                "pin_type": pin_type,
                "pin_label": pin_label,
                "status": cand["status"],
                "is_wildcard": is_wildcard,
                "est_total_aud": cand["est_total_aud"],
                "flights_aud": cand["flights_aud"],
                "accom_food_aud": cand["accom_food_aud"],
                "waterpark_score": cand["waterpark_score"],
                "kids_club_score": cand["kids_club_score"],
                "weather_risk": cand["weather_risk"] or "",
                "notes": cand["quote_notes"] or "",
                "do_differently_notes": "",
                "tags": [],
                "lat": float(cand["lat"]),
                "lng": float(cand["lng"]),
            }
        )

    return pins


# ---------------------------------------------------------------------------
# Geocode Cache
# ---------------------------------------------------------------------------

def get_cached_geocode(conn: sqlite3.Connection, lat_round: float, lng_round: float) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT * FROM geocode_cache WHERE lat_round = ? AND lng_round = ?",
        (lat_round, lng_round),
    ).fetchone()
    return dict(row) if row else None


def save_cached_geocode(
    conn: sqlite3.Connection,
    lat_round: float,
    lng_round: float,
    display_name: str,
    country: str | None,
    city: str | None,
) -> dict[str, Any]:
    conn.execute(
        """
        INSERT INTO geocode_cache (lat_round, lng_round, display_name, country, city)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(lat_round, lng_round) DO UPDATE SET
            display_name = excluded.display_name,
            country = excluded.country,
            city = excluded.city
        """,
        (lat_round, lng_round, display_name, country, city),
    )
    return {
        "lat_round": lat_round,
        "lng_round": lng_round,
        "display_name": display_name,
        "country": country,
        "city": city,
    }


def _norm_query_key(query: str) -> str:
    return " ".join(query.strip().lower().split())


def get_cached_place_search(conn: sqlite3.Connection, query: str) -> dict[str, Any] | None:
    key = _norm_query_key(query)
    if not key:
        return None
    row = conn.execute(
        "SELECT * FROM place_search_cache WHERE query_key = ?",
        (key,),
    ).fetchone()
    return dict(row) if row else None


def save_cached_place_search(
    conn: sqlite3.Connection,
    query: str,
    lat: float | None,
    lng: float | None,
    formatted_address: str | None,
    place_id: str | None = None,
    google_maps_uri: str | None = None,
    provider: str = "nominatim",
) -> dict[str, Any]:
    key = _norm_query_key(query)
    ts = now_iso()
    conn.execute(
        """
        INSERT INTO place_search_cache (
            query_key, lat, lng, formatted_address, place_id, google_maps_uri, provider, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(query_key) DO UPDATE SET
            lat = excluded.lat,
            lng = excluded.lng,
            formatted_address = excluded.formatted_address,
            place_id = excluded.place_id,
            google_maps_uri = excluded.google_maps_uri,
            provider = excluded.provider,
            updated_at = excluded.updated_at
        """,
        (key, lat, lng, formatted_address, place_id, google_maps_uri, provider, ts),
    )
    return {
        "query_key": key,
        "lat": lat,
        "lng": lng,
        "formatted_address": formatted_address,
        "place_id": place_id,
        "google_maps_uri": google_maps_uri,
        "provider": provider,
        "updated_at": ts,
    }
