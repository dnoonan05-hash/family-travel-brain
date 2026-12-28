"""Family Travel Brain - FastAPI app."""

from __future__ import annotations

import logging
import os
import tempfile
import zipfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

load_dotenv()

from fastapi import Body, FastAPI, File, HTTPException, UploadFile  # noqa: E402
from fastapi.responses import FileResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from pydantic import BaseModel  # noqa: E402
from starlette.background import BackgroundTask  # noqa: E402

import db  # noqa: E402
from services import geocoder, importer, recommender, taste_profile  # noqa: E402

STATIC_DIR = Path(__file__).resolve().parent / "static"
MAX_UPLOAD = 25 * 1024 * 1024
MAX_ZIP_UPLOAD = 2 * 1024 * 1024 * 1024
TMP_DIR = db.DB_PATH.parent / "tmp"  # on the data disk, not RAM-backed /tmp
log = logging.getLogger("travel_brain")


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_db()
    if TMP_DIR.exists():  # clear leftovers from any crashed upload
        for f in TMP_DIR.glob('*'):
            f.unlink(missing_ok=True)
    yield


app = FastAPI(title="Family Travel Brain", lifespan=lifespan)


# ---------- models ----------
class TripIn(BaseModel):
    title: str
    destination: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    status: str = "past"
    budget_aud: float | None = None
    target_days: int | None = None
    notes: str | None = None
    trip_type_chips: list[str] = []


class ItemIn(BaseModel):
    name: str
    category: str = "activity"
    rating: int | None = None
    notes: str | None = None
    do_differently_notes: str | None = None
    lat: float | None = None
    lng: float | None = None
    visit_date: str | None = None
    is_favorite: bool = False


class TagIn(BaseModel):
    name: str
    polarity: str = "liked"


class PreferenceIn(BaseModel):
    choice: str | None = None  # avoid | nice | must_have | None (reset)


class SettingsIn(BaseModel):
    kids_birthdates: list[dict[str, str]] | None = None
    gemini_model: str | None = None
    fx_rates: dict[str, float] | None = None


class CandidateStatusIn(BaseModel):
    status: str


# ---------- helpers ----------
def _check_rating(v: Any) -> None:
    if v is not None and not (isinstance(v, int) and 1 <= v <= 5):
        raise HTTPException(400, "Rating must be 1 to 5")


# ---------- routes ----------
@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/pins")
def pins():
    with db.db_session() as c:
        return db.get_map_pins(c)


@app.get("/api/trips")
def trips(status: str | None = None):
    with db.db_session() as c:
        return db.list_trips(c, status)


@app.post("/api/trips")
def add_trip(t: TripIn):
    if not t.title.strip():
        raise HTTPException(400, "Please give the trip a name")
    with db.db_session() as c:
        return db.create_trip(c, t.model_dump())


@app.get("/api/trips/planning")
def planning_trip():
    with db.db_session() as c:
        row = c.execute(
            """
            SELECT id FROM trips
            WHERE status IN ('planning', 'booked')
            ORDER BY CASE status WHEN 'booked' THEN 0 ELSE 1 END, id DESC
            LIMIT 1
            """
        ).fetchone()
        if row is None:
            return None
        return db.get_trip(c, int(row["id"]))


@app.get("/api/trips/{trip_id}")
def get_trip_by_id(trip_id: int):
    with db.db_session() as c:
        t = db.get_trip(c, trip_id)
        if t is None:
            raise HTTPException(404, "Trip not found")
        return t


@app.patch("/api/trips/{trip_id}")
def patch_trip(trip_id: int, body: dict[str, Any]):
    if "status" in body and body["status"] not in ("past", "planning", "booked"):
        raise HTTPException(400, "Invalid trip status")
    with db.db_session() as c:
        t = db.update_trip(c, trip_id, body)
        if t is None:
            raise HTTPException(404, "Trip not found")
        return t


@app.post("/api/trips/{trip_id}/suggest")
async def suggest_trips(trip_id: int, body: dict[str, Any] = Body(default={})):
    if body:
        with db.db_session() as c:
            if db.get_trip(c, trip_id) is None:
                raise HTTPException(404, "Trip not found")
            allowed = {
                k: v for k, v in body.items()
                if k in ("budget_min_aud", "budget_aud", "target_days", "start_date", "end_date", "trip_type_chips", "notes")
            }
            if allowed:
                db.update_trip(c, trip_id, allowed)
    try:
        return await recommender.generate_suggestions(trip_id)
    except ValueError:
        raise HTTPException(404, "Trip not found")


@app.delete("/api/trips/{trip_id}")
def remove_trip(trip_id: int):
    with db.db_session() as c:
        if not db.delete_trip(c, trip_id):
            raise HTTPException(404, "Not found")
    return {"ok": True}


@app.post("/api/trips/{trip_id}/items")
def add_item(trip_id: int, i: ItemIn):
    _check_rating(i.rating)
    if not i.name.strip():
        raise HTTPException(400, "Please give it a name")
    with db.db_session() as c:
        if db.get_trip(c, trip_id) is None:
            raise HTTPException(404, "Trip not found")
        return db.create_trip_item(c, trip_id, i.model_dump())


@app.patch("/api/items/{item_id}")
def patch_item(item_id: int, body: dict[str, Any]):
    if "rating" in body:
        _check_rating(body["rating"])
    with db.db_session() as c:
        r = db.update_trip_item(c, item_id, body)
        if r is None:
            raise HTTPException(404, "Not found")
        return r


@app.delete("/api/items/{item_id}")
def remove_item(item_id: int):
    with db.db_session() as c:
        if not db.delete_trip_item(c, item_id):
            raise HTTPException(404, "Not found")
    return {"ok": True}


@app.post("/api/items/{item_id}/tags/{tag_id}")
def toggle_tag(item_id: int, tag_id: int):
    with db.db_session() as c:
        r = db.toggle_item_tag(c, item_id, tag_id)
        if r is None:
            raise HTTPException(404, "Not found")
        return r


@app.get("/api/tags")
def tags():
    with db.db_session() as c:
        return db.list_tags(c)


@app.post("/api/tags")
def add_tag(t: TagIn):
    if not t.name.strip():
        raise HTTPException(400, "Tag needs a name")
    with db.db_session() as c:
        return db.upsert_tag(c, t.name, t.polarity)


@app.put("/api/tags/{tag_id}/preference")
def set_pref(tag_id: int, p: PreferenceIn):
    if p.choice is not None and p.choice not in taste_profile.PREFERENCE_TO_WEIGHT:
        raise HTTPException(400, "Unknown choice")
    w = taste_profile.PREFERENCE_TO_WEIGHT.get(p.choice) if p.choice else None
    with db.db_session() as c:
        if db.update_tag_preference(c, tag_id, w) is None:
            raise HTTPException(404, "Not found")
    return {"ok": True}


@app.get("/api/family-loves")
def family_loves():
    with db.db_session() as c:
        return taste_profile.compute_family_loves(c)


@app.get("/api/ideas")
def ideas():
    with db.db_session() as c:
        rows = db.list_candidates(c)
        trips_ = {t["id"]: t for t in db.list_trips(c, None)}
        for r in rows:
            r["trip_title"] = trips_.get(r["trip_id"], {}).get("title")
        return rows


@app.patch("/api/ideas/{cid}")
def patch_idea(cid: int, body: dict[str, Any]):
    if "status" in body and body["status"] not in ("shortlisted", "wishlist", "booked", "ruled_out"):
        raise HTTPException(400, "Bad status")
    for score_key in ("waterpark_score", "kids_club_score"):
        if score_key in body and body[score_key] is not None:
            val = body[score_key]
            if not (isinstance(val, int) and 1 <= val <= 5):
                raise HTTPException(400, "Score must be 1 to 5")
    with db.db_session() as c:
        r = db.update_candidate(c, cid, body)
        if r is None:
            raise HTTPException(404, "Not found")
        return r


def _build_trip_mode(conn: Any, trip_id: int) -> dict[str, Any] | None:
    trip = db.get_trip(conn, trip_id)
    if trip is None:
        return None
    booked_cand = next((c for c in trip["candidates"] if c["status"] == "booked"), None)
    return {
        "trip": trip,
        "booked_candidate": booked_cand,
        "items": trip["items"],
        "packing_items": trip["packing_items"],
        "kids_ages": trip["kids_ages"],
    }


@app.post("/api/ideas/{cid}/book")
def book_idea(cid: int, body: dict[str, Any] = Body(default={})):
    with db.db_session() as c:
        cand = db.get_candidate(c, cid)
        if cand is None:
            raise HTTPException(404, "Idea not found")
        trip_id = int(cand["trip_id"])
        trip = db.get_trip(c, trip_id)
        if trip is None:
            raise HTTPException(404, "Trip not found")

        # Mark only this candidate as booked on the trip
        c.execute(
            "UPDATE shortlist_candidates SET status = 'shortlisted' WHERE trip_id = ? AND status = 'booked' AND id != ?",
            (trip_id, cid),
        )
        db.update_candidate(c, cid, {"status": "booked"})
        db.update_trip(c, trip_id, {"status": "booked", "destination": cand.get("region") or cand.get("country") or trip.get("destination")})

        # Add a friendly stay entry to the timeline if not already there
        existing = c.execute(
            "SELECT id FROM trip_items WHERE trip_id = ? AND LOWER(name) = ?",
            (trip_id, cand["name"].strip().lower()),
        ).fetchone()
        conf_no = str((body or {}).get("confirmation_no") or "").strip()
        if not existing:
            note_parts = []
            if cand.get("quote_notes"):
                note_parts.append(cand["quote_notes"])
            if cand.get("est_total_aud") is not None:
                note_parts.append(f"Est. total ${cand['est_total_aud']:,.0f} AUD")
            db.create_trip_item(
                c,
                trip_id,
                {
                    "name": cand["name"],
                    "category": "hotel",
                    "visit_date": trip.get("start_date"),
                    "confirmation_no": conf_no or "ADD-CONF",
                    "notes": " · ".join(note_parts) or None,
                    "lat": cand.get("lat"),
                    "lng": cand.get("lng"),
                },
            )
        elif conf_no:
            db.update_trip_item(c, int(existing["id"]), {"confirmation_no": conf_no})

        # Also add a helpful placeholder transfer if timeline only has the hotel
        count_items = c.execute("SELECT COUNT(*) AS n FROM trip_items WHERE trip_id = ?", (trip_id,)).fetchone()["n"]
        if count_items == 1 and trip.get("start_date"):
            db.create_trip_item(
                c,
                trip_id,
                {
                    "name": f"Flights to {cand.get('region') or cand.get('country') or 'holiday'}",
                    "category": "flight",
                    "visit_date": trip.get("start_date"),
                    "confirmation_no": "ADD-FLIGHT",
                    "notes": f"Estimated flights ${cand['flights_aud']:,.0f} AUD" if cand.get("flights_aud") else "Add flight confirmation number when booked.",
                },
            )
            if trip.get("end_date"):
                db.create_trip_item(
                    c,
                    trip_id,
                    {
                        "name": "Check-out & flight home",
                        "category": "flight",
                        "visit_date": trip.get("end_date"),
                        "confirmation_no": "ADD-RETURN",
                        "notes": "Confirm late check-out or airport transfer timing.",
                    },
                )

        # Ensure packing list has friendly starters if empty
        if not db.list_packing_items(c, trip_id):
            for cat, label in [
                ("Swim & Sun", "Reef shoes & rashies"),
                ("Swim & Sun", "Kid-safe SPF 50+ sunscreen"),
                ("Documents", "Passports & travel insurance"),
                ("Flight Comfort", "Kids' headphones & snacks"),
                ("Health & Extras", "Small first-aid pouch & kids' Panadol"),
            ]:
                db.create_packing_item(c, trip_id, label, cat)

        return _build_trip_mode(c, trip_id)


@app.get("/api/trip-mode")
def trip_mode():
    with db.db_session() as c:
        row = c.execute(
            "SELECT id FROM trips WHERE status = 'booked' ORDER BY COALESCE(start_date, created_at) ASC, id DESC LIMIT 1"
        ).fetchone()
        if row is None:
            return None
        return _build_trip_mode(c, int(row["id"]))


@app.post("/api/trips/{trip_id}/packing")
def add_packing(trip_id: int, p: PackingIn):
    if not p.label.strip():
        raise HTTPException(400, "Please type what to pack")
    with db.db_session() as c:
        if db.get_trip(c, trip_id) is None:
            raise HTTPException(404, "Trip not found")
        return db.create_packing_item(c, trip_id, p.label, p.category)


@app.patch("/api/packing/{packing_id}")
def patch_packing(packing_id: int, body: dict[str, Any]):
    with db.db_session() as c:
        r = db.toggle_packing_item(c, packing_id, bool(body.get("checked")))
        if r is None:
            raise HTTPException(404, "Item not found")
        return r


@app.delete("/api/packing/{packing_id}")
def remove_packing(packing_id: int):
    with db.db_session() as c:
        if not db.delete_packing_item(c, packing_id):
            raise HTTPException(404, "Item not found")
    return {"ok": True}


@app.get("/api/settings")
def get_settings():
    with db.db_session() as c:
        return db.get_all_settings(c)


@app.put("/api/settings")
def put_settings(s: SettingsIn):
    with db.db_session() as c:
        if s.kids_birthdates is not None:
            clean = []
            for k in s.kids_birthdates:
                name = (k.get("name") or "").strip()
                bd = (k.get("birthdate") or "").strip()
                if not name:
                    continue
                if bd and db.parse_iso_date(bd) is None:
                    raise HTTPException(400, f"{name}'s birthday doesn't look right")
                clean.append({"name": name, "birthdate": bd})
            db.set_setting(c, "kids_birthdates", clean)
        if s.gemini_model is not None:
            db.set_setting(c, "gemini_model", s.gemini_model.strip())
        if s.fx_rates is not None:
            for k, v in s.fx_rates.items():
                if v <= 0:
                    raise HTTPException(400, f"Rate for {k} must be above zero")
            db.set_setting(c, "fx_rates", {k.upper(): v for k, v in s.fx_rates.items()})
        return db.get_all_settings(c)


@app.get("/api/ages")
def ages(date: str | None = None):
    with db.db_session() as c:
        return db.calculate_kids_ages(db.get_kids_birthdates(c), date)


@app.get("/api/backup")
def backup():
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(suffix=".db", dir=TMP_DIR)
    os.close(fd)
    tmp = Path(name)
    db.create_clean_backup(tmp)
    return FileResponse(
        tmp,
        media_type="application/octet-stream",
        filename="travel_brain.db",
        background=BackgroundTask(lambda: tmp.unlink(missing_ok=True)),
    )


@app.get("/api/lookup")
async def lookup(q: str):
    r = await geocoder.search_place(q)
    if not r:
        raise HTTPException(404, "Couldn't find that place")
    return r


# ----- uploads / quick review -----
async def _stream_to_temp(file: UploadFile, limit: int) -> Path:
    """Copy the upload to a temp file on disk in 1MB chunks (never the whole file in RAM)."""
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(suffix=".upload", dir=TMP_DIR)
    path = Path(name)
    size = 0
    try:
        with os.fdopen(fd, "wb") as out:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, f"That file is too big (max {limit // (1024 * 1024)}MB)")
                out.write(chunk)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return path


@app.post("/api/upload/{kind}")
async def upload(kind: str, file: UploadFile = File(...)):
    if kind not in ("photos", "booking"):
        raise HTTPException(404, "Unknown upload")
    name = file.filename or "upload"
    ext = Path(name).suffix.lower()
    if kind == "photos" and ext != ".zip":
        raise HTTPException(400, "Please choose a .zip file of photos")
    if kind == "booking" and ext not in (".pdf", ".xlsx", ".csv"):
        raise HTTPException(400, "Please choose a PDF, Excel or CSV file")

    tmp = await _stream_to_temp(file, MAX_ZIP_UPLOAD if kind == "photos" else MAX_UPLOAD)
    used_ai, warning = False, None
    try:
        if kind == "photos":
            if not zipfile.is_zipfile(tmp):
                raise HTTPException(400, "That doesn't look like a zip file")
            src, items = "takeout", await importer.parse_photo_zip(tmp, name)
        else:
            src = ext[1:]
            with db.db_session() as c:
                fx = db.get_fx_rates(c)
                model = db.get_all_settings(c)["gemini_model"]
            items, used_ai, warning = await importer.parse_booking(tmp, name, src, fx, model)
    except HTTPException:
        raise
    except Exception:
        log.exception("Could not read upload %s", name)
        raise HTTPException(400, "Sorry, we couldn't read that file")
    finally:
        tmp.unlink(missing_ok=True)  # the uploaded file is never kept

    with db.db_session() as c:
        rec = db.create_staging_import(c, src, name, items)
    rec["used_ai"] = used_ai
    rec["warning"] = warning
    return rec


@app.get("/api/review")
def review():
    with db.db_session() as c:
        return db.list_staging_imports(c, "pending")


@app.post("/api/review/{rid}/items/{idx}/locate")
async def review_locate_item(rid: int, idx: int, body: dict[str, Any] = Body(default={})):
    query = str((body or {}).get("query") or "").strip()
    if not query:
        raise HTTPException(400, "Type a place name to search")
    with db.db_session() as c:
        rec = db.get_staging_import(c, rid)
        if rec is None or rec["status"] != "pending":
            raise HTTPException(404, "That review is no longer open")
        if idx < 0 or idx >= len(rec["items"]):
            raise HTTPException(404, "Item not found")

    loc = await geocoder.geocode_place(query, force_refresh=bool((body or {}).get("force_refresh")))
    if not loc:
        raise HTTPException(404, "Couldn't find that spot — try adding the city or country")

    with db.db_session() as c:
        rec = db.get_staging_import(c, rid)
        if rec is None or rec["status"] != "pending" or idx >= len(rec["items"]):
            raise HTTPException(404, "That review is no longer open")
        items = rec["items"]
        item = dict(items[idx])
        item["search_query"] = query
        item["lat"] = loc["lat"]
        item["lng"] = loc["lng"]
        item["formatted_address"] = loc.get("formatted_address")
        if loc.get("place_id"):
            item["place_id"] = loc["place_id"]
        else:
            item.pop("place_id", None)
        if loc.get("google_maps_uri"):
            item["google_maps_uri"] = loc["google_maps_uri"]
        else:
            item.pop("google_maps_uri", None)
        items[idx] = item
        db.update_staging_items(c, rid, items)
        return {"item": item, "provider": loc.get("provider"), "from_cache": loc.get("from_cache", False)}


@app.post("/api/review/{rid}/save")
def review_save(rid: int, body: dict[str, Any]):
    """Save checked items into a trip."""
    items = body.get("items") or []
    trip_id = body.get("trip_id")
    with db.db_session() as c:
        row = c.execute("SELECT status FROM staging_imports WHERE id = ?", (rid,)).fetchone()
        if row is None or row["status"] != "pending":
            raise HTTPException(404, "That review has already been dealt with")
        if not trip_id or db.get_trip(c, int(trip_id)) is None:
            raise HTTPException(400, "Please pick a trip")
        n = 0
        for it in items:
            if not str(it.get("name", "")).strip():
                continue
            cat = it.get("category")
            if cat not in ("hotel", "restaurant", "activity", "flight", "transfer"):
                cat = "activity"
            notes = []
            if it.get("day"):
                notes.append(str(it["day"]).strip())
            if it.get("notes"):
                notes.append(str(it["notes"]).strip())
            if it.get("end_date"):
                notes.append(f"Until {it['end_date']}")
            if it.get("cost_aud") is not None:
                notes.append(f"Cost: ${float(it['cost_aud']):,.0f} AUD")
            db.create_trip_item(
                c,
                int(trip_id),
                {
                    "name": it["name"],
                    "category": cat,
                    "visit_date": it.get("start_date") or it.get("visit_date"),
                    "confirmation_no": it.get("confirmation_no"),
                    "notes": " · ".join(notes) or None,
                    "lat": it.get("lat"),
                    "lng": it.get("lng"),
                    "address": it.get("formatted_address") or it.get("address"),
                    "place_id": it.get("place_id"),
                    "google_maps_uri": it.get("google_maps_uri"),
                },
            )
            n += 1
        db.update_staging_status(c, rid, "committed")
    return {"saved": n}


@app.post("/api/review/{rid}/discard")
def review_discard(rid: int):
    with db.db_session() as c:
        db.update_staging_status(c, rid, "discarded")
    return {"ok": True}


@app.get("/sw.js")
def sw():
    return FileResponse(STATIC_DIR / "sw.js", media_type="application/javascript",
                        headers={"Cache-Control": "no-cache"})


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})
