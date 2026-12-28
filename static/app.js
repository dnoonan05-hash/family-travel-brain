(() => {
"use strict";
const $ = (s, r = document) => r.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const TITLES = { map: "Map", trips: "Past Trips", ideas: "Ideas", more: "More" };
const CATS = { hotel: "Stay", restaurant: "Food", activity: "Activity", flight: "Flight", transfer: "Transfer" };
const STYLE_CHIPS = ["Snow", "Sun", "Beach", "Drop & Flop", "Active", "Mix"];
const PACK_CATS = ["Swim & Sun", "Clothes", "Documents", "Flight Comfort", "Health & Extras", "Essentials"];

const state = {
  tab: "map",
  ideasMode: null,
  tags: [],
  map: null,
  layer: null,
  pins: [],
  mapReady: false,
  fitted: false,
  kids: [],
  offline: !navigator.onLine,
  tripMode: null,
  planningTrip: null,
  allTrips: []
};

/* ---------------- offline badge & helper cache ---------------- */
function setOffline(flag) {
  state.offline = flag;
  const pill = $("#offline-pill");
  if (pill) pill.hidden = !flag;
}
window.addEventListener("offline", () => setOffline(true));
window.addEventListener("online", () => { setOffline(false); toast("Back online!"); });
setOffline(!navigator.onLine);

function cacheKey(path) { return "ftb_cache_" + path; }
function writeCache(path, data) {
  try { localStorage.setItem(cacheKey(path), JSON.stringify(data)); } catch {}
}
function readCache(path) {
  try {
    const raw = localStorage.getItem(cacheKey(path));
    return raw ? JSON.parse(raw) : undefined;
  } catch { return undefined; }
}

async function api(path, opts = {}) {
  const o = { ...opts };
  const isGet = !o.method || o.method.toUpperCase() === "GET";
  if (o.body && !(o.body instanceof FormData)) {
    o.headers = { "Content-Type": "application/json" };
    o.body = JSON.stringify(o.body);
  }
  let r;
  try {
    r = await fetch("/api" + path, o);
    if (navigator.onLine) setOffline(false);
  } catch {
    setOffline(true);
    if (isGet) {
      const cached = readCache(path);
      if (cached !== undefined) return cached;
    }
    throw new Error("You're offline right now. Changes need a connection.");
  }
  if (!r.ok) {
    let m = "Something went wrong. Please try again.";
    try { const j = await r.json(); if (typeof j.detail === "string") m = j.detail; } catch {}
    throw new Error(m);
  }
  const data = await r.json();
  if (isGet) writeCache(path, data);
  return data;
}

let toastTimer;
function toast(msg = "Saved!", bad = false) {
  const t = $("#toast");
  t.textContent = (bad ? "" : "✓ ") + msg;
  t.classList.toggle("bad", bad);
  t.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove("show"), bad ? 3400 : 1500);
}
const guard = (fn) => async (...a) => { try { await fn(...a); } catch (e) { toast(e.message, true); } };

function fmtDate(d) {
  if (!d) return "";
  const dt = new Date(d + "T00:00:00");
  return isNaN(dt) ? d : dt.toLocaleDateString("en-AU", { day: "numeric", month: "short", year: "numeric" });
}
function fmtDayHeading(d) {
  if (!d) return "Anytime / To confirm";
  const dt = new Date(d + "T00:00:00");
  return isNaN(dt) ? d : dt.toLocaleDateString("en-AU", { weekday: "short", day: "numeric", month: "short" });
}
const money = (n) => (n == null || n === "" ? "–" : "$" + Math.round(Number(n)).toLocaleString("en-AU"));
const starsHtml = (n) => "★".repeat(n || 0) + "☆".repeat(5 - (n || 0));

function calcAgeOn(birthdateStr, refStr) {
  if (!birthdateStr) return null;
  const b = new Date(birthdateStr.slice(0, 10) + "T00:00:00");
  const ref = refStr ? new Date(refStr.slice(0, 10) + "T00:00:00") : new Date();
  if (isNaN(b) || isNaN(ref)) return null;
  let years = ref.getFullYear() - b.getFullYear();
  if (ref.getMonth() < b.getMonth() || (ref.getMonth() === b.getMonth() && ref.getDate() < b.getDate())) years -= 1;
  return Math.max(0, years);
}
function kidsAgesLabel(kids, refDateStr) {
  const list = (kids || []).filter((k) => k && k.name);
  if (!list.length) return "";
  return list
    .map((k) => {
      const age = k.age != null ? k.age : calcAgeOn(k.birthdate, refDateStr);
      return age != null ? `${esc(k.name)} ${age}` : esc(k.name);
    })
    .join(" · ");
}

async function copyText(text) {
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text);
    } else {
      throw new Error("fallback");
    }
  } catch {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.focus();
    ta.select();
    document.execCommand("copy");
    ta.remove();
  }
  toast("Copied!");
}

/* ---------------- navigation ---------------- */
function showTab(t) {
  state.tab = t;
  document.querySelectorAll(".tab").forEach((e) => e.classList.toggle("active", e.id === "tab-" + t));
  document.querySelectorAll(".bottomnav button").forEach((b) => b.classList.toggle("on", b.dataset.tab === t));
  $("#page-title").textContent = TITLES[t];
  if (t === "map") { initMap(); setTimeout(() => state.map && state.map.invalidateSize(), 60); loadPins(); }
  if (t === "trips") loadTrips();
  if (t === "ideas") loadIdeas();
  if (t === "more") loadMore();
}
document.querySelectorAll(".bottomnav button").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));

/* ---------------- map ---------------- */
const PIN_COLOR = { loved: "green", mixed: "amber", wishlist: "blue", surprise: "purple" };
function initMap() {
  if (state.mapReady) return;
  state.mapReady = true;
  if (typeof L === "undefined") {
    $("#map").innerHTML = '<div class="empty">The map needs internet to load. Please check your connection.</div>';
    return;
  }
  state.map = L.map("map", { zoomControl: false }).setView([-5, 125], 3);
  L.control.zoom({ position: "topright" }).addTo(state.map);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 18, attribution: "© OpenStreetMap" }).addTo(state.map);
  state.layer = L.layerGroup().addTo(state.map);
  state.map.on("click", () => ($("#pin-card").hidden = true));
}
const loadPins = guard(async () => {
  state.pins = await api("/pins");
  if (!state.map) return;
  state.layer.clearLayers();
  const pts = [];
  state.pins.forEach((p) => {
    const icon = L.divIcon({ className: "", html: `<div class="pin ${PIN_COLOR[p.pin_type]}"></div>`, iconSize: [26, 26], iconAnchor: [13, 26] });
    L.marker([p.lat, p.lng], { icon, title: p.name }).addTo(state.layer).on("click", (e) => { L.DomEvent.stop(e); openPin(p); });
    pts.push([p.lat, p.lng]);
  });
  if (pts.length && !state.fitted) { state.fitted = true; state.map.fitBounds(pts, { padding: [50, 80], maxZoom: 8 }); }
});
function openPin(p) {
  const c = $("#pin-card");
  const col = PIN_COLOR[p.pin_type];
  let body = "";
  if (p.kind === "trip_item") {
    body = `<div class="row"><span class="badge ${col}">${esc(p.pin_label)}</span><span class="muted small">${esc(p.trip_title)}</span></div>
      <div style="font-size:24px;color:var(--amber)">${starsHtml(p.rating)}</div>
      ${p.tags.length ? `<div class="chips">${p.tags.map((t) => `<span class="chip plain">${esc(t.name)}</span>`).join("")}</div>` : ""}
      ${p.address ? `<p class="muted small">📍 ${esc(p.address)}</p>` : ""}
      ${p.google_maps_uri ? `<a class="link small" href="${esc(p.google_maps_uri)}" target="_blank" rel="noopener">Open in Maps ↗</a>` : ""}
      ${p.notes ? `<p>${esc(p.notes)}</p>` : ""}
      ${p.do_differently_notes ? `<div class="lovebox" style="background:#fff6e0"><b>Next time:</b> ${esc(p.do_differently_notes)}</div>` : ""}`;
  } else {
    body = `<div class="row"><span class="badge ${col}">${esc(p.pin_label)}</span><span class="muted small">${esc(p.subtitle)}</span></div>
      <p><b>${money(p.est_total_aud)}</b> estimated total</p>
      ${p.weather_risk ? `<p class="muted">☔ ${esc(p.weather_risk)}</p>` : ""}
      ${p.notes ? `<p>${esc(p.notes)}</p>` : ""}`;
  }
  c.innerHTML = `<div class="grab"></div><div class="row between"><h2 style="font-size:20px;min-width:0">${esc(p.name)}</h2><button class="link" id="pin-x">Close</button></div>${body}`;
  c.hidden = false;
  $("#pin-x").onclick = () => (c.hidden = true);
  state.map.panTo([p.lat, p.lng]);
}

/* ---------------- past trips ---------------- */
$("#seg-trips").onclick = () => setSeg("trips");
$("#seg-loves").onclick = () => setSeg("loves");
function setSeg(w) {
  $("#seg-trips").classList.toggle("on", w === "trips");
  $("#seg-loves").classList.toggle("on", w === "loves");
  $("#trips-view").hidden = w !== "trips";
  $("#loves-view").hidden = w !== "loves";
  if (w === "loves") loadLoves(); else loadTrips();
}

const loadTrips = guard(async () => {
  const [trips, tags] = await Promise.all([api("/trips?status=past"), api("/tags")]);
  state.tags = tags;
  const v = $("#trips-view");
  v.innerHTML = `<div class="page" style="padding:0">
    ${trips.map(tripCard).join("") || '<div class="empty">No trips yet. Add your first one below.</div>'}
    <button class="btn block" id="add-trip">＋ Add a past trip</button></div>`;
  $("#add-trip").onclick = addTripModal;
  trips.forEach((t) => wireTrip(t));
});

function tripCard(t) {
  const dates = t.start_date ? `${fmtDate(t.start_date)}${t.end_date ? " – " + fmtDate(t.end_date) : ""}` : "";
  const ages = kidsAgesLabel(t.kids_ages, t.start_date);
  return `<article class="card" id="trip-${t.id}">
    <div><h2>${esc(t.title)}</h2><p class="muted">${esc(dates)}${ages ? " · " + ages : ""}</p></div>
    ${t.notes ? `<p class="muted">${esc(t.notes)}</p>` : ""}
    <div id="items-${t.id}">${t.items.map(itemHtml).join("") || '<p class="muted">Nothing added yet.</p>'}</div>
    <button class="btn ghost block" data-add-item="${t.id}">＋ Add a place or activity</button>
  </article>`;
}

function itemHtml(it) {
  const on = new Set(it.tags.map((t) => t.id));
  return `<div class="item" data-item="${it.id}">
    <div class="row between"><div style="min-width:0"><h3>${esc(it.name)}</h3><span class="cat">${CATS[it.category] || "Activity"}</span></div>
      <button class="heart ${it.is_favorite ? "on" : ""}" data-fav aria-label="Favourite">♥</button></div>
    <div class="stars" role="group" aria-label="Rating">${[1, 2, 3, 4, 5].map((n) => `<button data-star="${n}" class="${it.rating >= n ? "on" : ""}" aria-label="${n} star${n > 1 ? "s" : ""}">★</button>`).join("")}</div>
    <div class="chips">${state.tags.map((t) => `<button class="chip ${t.polarity === "disliked" ? "disliked" : "liked"} ${on.has(t.id) ? "on" : ""}" data-tag="${t.id}">${esc(t.name)}</button>`).join("")}</div>
    <label class="field">Our notes<textarea data-f="notes" placeholder="e.g., Loved the slides, pool got loud at 3pm">${esc(it.notes)}</textarea></label>
    <label class="field">Do differently next time<textarea data-f="do_differently_notes" placeholder="e.g., Ask for a quieter room away from the pool">${esc(it.do_differently_notes)}</textarea></label>
    <div><button class="link danger" data-del>Remove this</button></div>
  </div>`;
}

function wireTrip(t) {
  const root = $("#trip-" + t.id);
  root.querySelector("[data-add-item]").onclick = () => addItemModal(t.id, loadTrips);
  root.querySelectorAll(".item").forEach(wireItem);
}

function wireItem(el) {
  const id = el.dataset.item;
  el.querySelectorAll("[data-star]").forEach((b) => (b.onclick = guard(async () => {
    const n = +b.dataset.star;
    await api("/items/" + id, { method: "PATCH", body: { rating: n } });
    el.querySelectorAll("[data-star]").forEach((s) => s.classList.toggle("on", +s.dataset.star <= n));
    toast("Saved!");
  })));
  el.querySelector("[data-fav]").onclick = guard(async (e) => {
    const b = e.currentTarget, v = !b.classList.contains("on");
    await api("/items/" + id, { method: "PATCH", body: { is_favorite: v } });
    b.classList.toggle("on", v);
    toast("Saved!");
  });
  el.querySelectorAll("[data-tag]").forEach((b) => (b.onclick = guard(async () => {
    await api(`/items/${id}/tags/${b.dataset.tag}`, { method: "POST" });
    b.classList.toggle("on");
    toast("Saved!");
  })));
  el.querySelectorAll("textarea").forEach((ta) => {
    let last = ta.value;
    const save = guard(async () => {
      if (ta.value === last) return;
      await api("/items/" + id, { method: "PATCH", body: { [ta.dataset.f]: ta.value.trim() || null } });
      last = ta.value;
      toast("Saved!");
    });
    ta.addEventListener("blur", save);
  });
  el.querySelector("[data-del]").onclick = guard(async () => {
    if (!confirm("Remove this from the trip?")) return;
    await api("/items/" + id, { method: "DELETE" });
    el.remove();
    toast("Removed");
  });
}

/* ---------------- modals ---------------- */
function modal(html) {
  const m = $("#modal");
  m.innerHTML = `<div class="panel">${html}</div>`;
  m.hidden = false;
  m.onclick = (e) => { if (e.target === m) closeModal(); };
  return m;
}
function closeModal() { $("#modal").hidden = true; $("#modal").innerHTML = ""; }

function addTripModal() {
  modal(`<h2>Add a past trip</h2>
    <label class="field">Trip name<input type="text" id="m-title" placeholder="e.g., Fiji Coral Coast 2026"></label>
    <label class="field">Where did you go?<input type="text" id="m-dest" placeholder="e.g., Fiji"></label>
    <div class="kidrow"><label class="field">Start<input type="date" id="m-start"></label><label class="field">End<input type="date" id="m-end"></label></div>
    <button class="btn block" id="m-ok">Save trip</button><button class="link" id="m-no">Cancel</button>`);
  $("#m-no").onclick = closeModal;
  $("#m-ok").onclick = guard(async () => {
    await api("/trips", { method: "POST", body: { title: $("#m-title").value, destination: $("#m-dest").value, start_date: $("#m-start").value || null, end_date: $("#m-end").value || null, status: "past" } });
    closeModal(); toast("Saved!"); loadTrips();
  });
}

function addItemModal(tripId, onDone, showBookingFields = false) {
  modal(`<h2>Add a place or activity</h2>
    <label class="field">Name<input type="text" id="m-name" placeholder="e.g., Sigatoka River Safari"></label>
    <label class="field">What kind?<select id="m-cat"><option value="hotel">Stay</option><option value="restaurant">Food</option><option value="activity" selected>Activity</option><option value="transfer">Transfer</option><option value="flight">Flight</option></select></label>
    ${showBookingFields ? `<label class="field">Date<input type="date" id="m-date"></label>
      <label class="field">Confirmation number (optional)<input type="text" id="m-conf" placeholder="e.g., FJ920AB"></label>
      <label class="field">Short note (optional)<input type="text" id="m-note" placeholder="e.g., Meet driver near arrivals"></label>`
      : `<label class="field">Find it on the map (optional)<input type="text" id="m-place" placeholder="e.g., Port Denarau, Fiji"></label>`}
    <button class="btn block" id="m-ok">Add</button><button class="link" id="m-no">Cancel</button>`);
  $("#m-no").onclick = closeModal;
  $("#m-ok").onclick = guard(async () => {
    const body = { name: $("#m-name").value, category: $("#m-cat").value };
    if (showBookingFields) {
      body.visit_date = $("#m-date").value || null;
      body.confirmation_no = $("#m-conf").value.trim() || null;
      body.notes = $("#m-note").value.trim() || null;
    } else {
      const q = $("#m-place").value.trim();
      if (q) {
        try { const r = await api("/lookup?q=" + encodeURIComponent(q)); body.lat = r.lat; body.lng = r.lng; }
        catch { toast("Couldn't find that spot on the map, but we saved it anyway.", true); }
      }
    }
    await api(`/trips/${tripId}/items`, { method: "POST", body });
    closeModal(); toast("Saved!"); if (onDone) onDone(); state.fitted = false;
  });
}

/* ---------------- what our family loves ---------------- */
const loadLoves = guard(async () => {
  const d = await api("/family-loves");
  const s = d.summary;
  const list = (a) => (a.length ? a.map(esc).join(", ") : "nothing yet");
  const v = $("#loves-view");
  v.innerHTML = `<div class="page" style="padding:0">
    <div class="card"><h2>What Our Family Loves</h2>
      <div class="lovebox"><p><b>Must haves:</b> ${list(s.must_haves)}</p><p><b>Nice to have:</b> ${list(s.nice_to_haves)}</p><p><b>We avoid:</b> ${list(s.avoids)}</p></div>
      <p class="muted">Worked out from your star ratings and tags. Tap a button to tell us how much each thing matters.</p></div>
    ${d.tags.map((t) => `<div class="card" data-tag="${t.id}">
      <div><h3>${esc(t.name)}</h3><p class="muted small">${esc(t.evidence)}</p></div>
      <p class="small" style="font-weight:600">How much this matters to us</p>
      <div class="pref">${[["avoid", "Avoid"], ["nice", "Nice"], ["must_have", "Must have"]].map(([k, l]) => `<button data-c="${k}" class="${(t.manual_choice || t.effective_level) === k ? "on" : ""}">${l}</button>`).join("")}</div>
      ${t.is_custom ? `<div><button class="link" data-reset>Reset</button></div>` : ""}</div>`).join("")}
  </div>`;
  v.querySelectorAll("[data-tag]").forEach((card) => {
    const id = card.dataset.tag;
    const set = guard(async (choice) => { await api(`/tags/${id}/preference`, { method: "PUT", body: { choice } }); toast("Saved!"); loadLoves(); });
    card.querySelectorAll(".pref button").forEach((b) => (b.onclick = () => set(b.dataset.c)));
    const resetBtn = card.querySelector("[data-reset]");
    if (resetBtn) resetBtn.onclick = () => set(null);
  });
});

/* ---------------- ideas & trip mode ---------------- */
function parseReasoning(text) {
  const raw = String(text || "").trim();
  if (!raw) return { like: "", watch: "" };
  let like = "", watch = "";
  raw.split(/\n+/).forEach((line) => {
    const clean = line.trim();
    if (/^why we'?d like it:/i.test(clean)) like = clean.replace(/^why we'?d like it:\s*/i, "");
    else if (/^watch out for:/i.test(clean)) watch = clean.replace(/^watch out for:\s*/i, "");
    else if (!like) like = clean;
    else if (!watch) watch = clean;
  });
  return { like, watch };
}

function matchBadgeHtml(c) {
  if (c.ai_score == null) return "";
  const pct = c.ai_score <= 10 ? Math.round(c.ai_score * 10) : Math.round(c.ai_score);
  const cls = pct >= 82 ? "" : pct >= 70 ? "mid" : "low";
  const label = c.match_headline ? `${pct}% Match — ${esc(c.match_headline)}` : `${pct}% Match`;
  return `<div class="match-badge ${cls}">★ ${label}</div>`;
}

const loadIdeas = guard(async () => {
  const [trip, tripMode, settings] = await Promise.all([
    api("/trips/planning"),
    api("/trip-mode"),
    api("/settings")
  ]);
  state.planningTrip = trip;
  state.tripMode = tripMode;
  state.kids = settings.kids_birthdates || [];

  const view = $("#ideas-view");
  const hasBooked = !!(tripMode && tripMode.trip);
  if (hasBooked && state.ideasMode !== "shortlist" && state.ideasMode !== "tripmode") {
    state.ideasMode = "tripmode";
  }
  if (!hasBooked) state.ideasMode = "shortlist";

  const switcher = hasBooked
    ? `<div class="seg" role="tablist">
        <button id="seg-shortlist" class="${state.ideasMode === "shortlist" ? "on" : ""}">Shortlist</button>
        <button id="seg-tripmode" class="${state.ideasMode === "tripmode" ? "on" : ""}">Trip Mode ✓</button>
      </div>`
    : "";

  if (hasBooked && state.ideasMode === "tripmode") {
    view.innerHTML = switcher + renderTripModeHtml(tripMode);
    wireIdeasSwitcher();
    wireTripMode(tripMode);
    return;
  }

  if (!trip) {
    view.innerHTML = `${switcher}<div class="card"><h2>No holiday planned yet</h2><p class="muted">We couldn't find an upcoming trip shortlist yet.</p></div>`;
    wireIdeasSwitcher();
    return;
  }

  const allCands = trip.candidates || [];
  const main = allCands.filter((c) => !c.is_wildcard && c.status !== "ruled_out");
  const wild = allCands.filter((c) => c.is_wildcard && c.status !== "ruled_out");
  const ruled = allCands.filter((c) => c.status === "ruled_out");

  const startMonth = (trip.start_date || "2027-09-01").slice(0, 7);
  const agesText = kidsAgesLabel(trip.kids_ages || state.kids, trip.start_date || `${startMonth}-15`);
  const activeChips = new Set(trip.trip_type_chips || []);

  view.innerHTML = `
    ${switcher}
    <div class="card" id="builder-card">
      <div>
        <h2>${esc(trip.title)}</h2>
        <p class="muted">Tweak your wish list and we'll rank the best fits and suggest Surprise Ideas.</p>
      </div>
      <div class="builder-grid">
        <label class="field">Min budget (AUD)<input type="number" id="b-min" min="0" step="100" value="${trip.budget_min_aud ?? 6700}"></label>
        <label class="field">Max budget (AUD)<input type="number" id="b-max" min="0" step="100" value="${trip.budget_aud ?? 10000}"></label>
        <label class="field">Target days<input type="number" id="b-days" min="3" max="28" value="${trip.target_days ?? 9}"></label>
        <label class="field">Travel month<input type="month" id="b-month" value="${startMonth}"></label>
      </div>
      <div class="ages-pill" id="b-ages">Kids' ages for that trip: ${agesText || "add birthdays in More"}</div>
      <div class="chips" id="b-chips">
        ${STYLE_CHIPS.map((ch) => `<button type="button" class="chip style-chip ${activeChips.has(ch) ? "on" : ""}" data-style="${esc(ch)}">${esc(ch)}</button>`).join("")}
      </div>
      <button class="btn block" id="btn-suggest">Find Great Trips for Us</button>
    </div>

    ${trip.ideal_days_ai ? `<div class="ideal-box">
      <b>Ideal trip length: ${trip.ideal_days_ai} days</b>
      <span class="small">${esc(trip.ideal_days_note || `Compared with your ${trip.target_days || 9}-day target.`)}</span>
    </div>` : ""}

    <div class="section-title">Our shortlist (${main.length})</div>
    <div class="ideas-grid">
      ${main.map(ideaCard).join("") || '<div class="empty">No resorts shortlisted yet.</div>'}
    </div>

    <div class="section-title">Surprise Ideas (${wild.length})</div>
    <div class="ideas-grid">
      ${wild.map(ideaCard).join("") || '<div class="empty">Tap "Find Great Trips for Us" for fresh surprise ideas.</div>'}
    </div>

    ${ruled.length ? `<details class="card"><summary>Ruled out (${ruled.length})</summary>
      <div class="ideas-grid" style="margin-top:8px">${ruled.map(ideaCard).join("")}</div></details>` : ""}
  `;

  wireIdeasSwitcher();
  wireBuilder(trip);
  view.querySelectorAll("[data-idea]").forEach(wireIdeaCard);
});

function wireIdeasSwitcher() {
  const s = $("#seg-shortlist"), m = $("#seg-tripmode");
  if (s) s.onclick = () => { state.ideasMode = "shortlist"; loadIdeas(); };
  if (m) m.onclick = () => { state.ideasMode = "tripmode"; loadIdeas(); };
}

function wireBuilder(trip) {
  const saveBuilder = async () => {
    const monthVal = $("#b-month").value || "2027-09";
    const startDay = (trip.start_date || "2027-09-18").slice(8, 10) || "15";
    const startDate = `${monthVal}-${startDay}`;
    const targetDays = parseInt($("#b-days").value, 10) || 9;
    const endDt = new Date(startDate + "T00:00:00");
    endDt.setDate(endDt.getDate() + targetDays);
    const endDate = isNaN(endDt) ? null : endDt.toISOString().slice(0, 10);
    const chips = [...document.querySelectorAll("#b-chips .on")].map((b) => b.dataset.style);
    return {
      budget_min_aud: parseFloat($("#b-min").value) || null,
      budget_aud: parseFloat($("#b-max").value) || null,
      target_days: targetDays,
      start_date: startDate,
      end_date: endDate,
      trip_type_chips: chips
    };
  };

  $("#b-month").onchange = () => {
    const monthVal = $("#b-month").value || "2027-09";
    const text = kidsAgesLabel(state.kids, `${monthVal}-15`);
    $("#b-ages").textContent = `Kids' ages for that trip: ${text || "add birthdays in More"}`;
  };
  document.querySelectorAll("#b-chips [data-style]").forEach((btn) => {
    btn.onclick = guard(async () => {
      btn.classList.toggle("on");
      const payload = await saveBuilder();
      await api(`/trips/${trip.id}`, { method: "PATCH", body: payload });
      toast("Saved!");
    });
  });
  ["#b-min", "#b-max", "#b-days", "#b-month"].forEach((sel) => {
    $(sel).addEventListener("change", guard(async () => {
      const payload = await saveBuilder();
      await api(`/trips/${trip.id}`, { method: "PATCH", body: payload });
      toast("Saved!");
    }));
  });

  $("#btn-suggest").onclick = guard(async () => {
    const btn = $("#btn-suggest");
    btn.disabled = true;
    btn.textContent = "Checking great matches…";
    try {
      const payload = await saveBuilder();
      const res = await api(`/trips/${trip.id}/suggest`, { method: "POST", body: payload });
      state.fitted = false;
      if (res.added_surprises > 0) {
        toast(`Updated matches & added ${res.added_surprises} Surprise Idea${res.added_surprises === 1 ? "" : "s"}!`);
      } else {
        toast(res.warning || "Matches updated!", Boolean(res.warning));
      }
      await loadIdeas();
    } finally {
      btn.disabled = false;
      btn.textContent = "Find Great Trips for Us";
    }
  });
}

function ideaCard(c) {
  const statusBadge = c.status === "booked"
    ? '<span class="badge green">Booked!</span>'
    : c.is_wildcard
      ? '<span class="badge purple">Surprise Idea</span>'
      : c.status === "wishlist"
        ? '<span class="badge amber">Maybe</span>'
        : c.status === "ruled_out"
          ? '<span class="badge" style="background:#eee;color:#666">Ruled out</span>'
          : '<span class="badge blue">Loved</span>';

  const { like, watch } = parseReasoning(c.ai_reasoning);
  const wp = c.waterpark_score || 0;
  const kc = c.kids_club_score || 0;

  return `<article class="card" data-idea="${c.id}">
    <div class="row between">${statusBadge}<span class="muted small">${esc([c.region, c.country].filter(Boolean).join(", "))}</span></div>
    <h2>${esc(c.name)}</h2>
    ${matchBadgeHtml(c)}

    ${(like || watch) ? `<div class="reason-box">
      ${like ? `<p class="reason-like"><b>Why we'd like it:</b> ${esc(like)}</p>` : ""}
      ${watch ? `<p class="reason-watch"><b>Watch out for:</b> ${esc(watch)}</p>` : ""}
    </div>` : ""}

    <div class="idea-meta">
      <div><b>Total estimate</b>${money(c.est_total_aud)}</div>
      <div><b>Flights / Stay</b>${money(c.flights_aud)} / ${money(c.accom_food_aud)}</div>
      <div><b>Water slides</b>${starsHtml(wp)}</div>
      <div><b>Kids' club</b>${starsHtml(kc)}</div>
    </div>

    ${c.weather_risk ? `<p class="muted small">☔ ${esc(c.weather_risk)}</p>` : ""}
    ${c.quote_notes ? `<p class="small">${esc(c.quote_notes)}</p>` : ""}
    ${c.promo_blackouts ? `<p class="muted small"><b>Promo notes:</b> ${esc(c.promo_blackouts)}</p>` : ""}
    ${(c.deposit_cutoff || c.free_cancel_cutoff)
      ? `<p class="muted small">${c.deposit_cutoff ? `Deposit due ${fmtDate(c.deposit_cutoff)}` : ""}${c.deposit_cutoff && c.free_cancel_cutoff ? " · " : ""}${c.free_cancel_cutoff ? `Free cancel until ${fmtDate(c.free_cancel_cutoff)}` : ""}</p>`
      : ""}

    <div class="idea-actions">
      <button class="btn ${c.status === "shortlisted" ? "on" : "good"}" data-status="shortlisted">Love it</button>
      <button class="btn ${c.status === "wishlist" ? "on" : "warn"}" data-status="wishlist">Maybe</button>
      <button class="btn danger-ghost" data-status="ruled_out">Rule out</button>
      <button class="btn ${c.status === "booked" ? "good" : ""}" data-book>${c.status === "booked" ? "Open Trip Mode" : "Mark as Booked"}</button>
    </div>

    <details>
      <summary>Edit details & quote</summary>
      <div class="quote-form">
        <div class="kidrow">
          <label class="field">Total AUD<input type="number" step="50" data-q="est_total_aud" value="${c.est_total_aud ?? ""}"></label>
          <label class="field">Flights AUD<input type="number" step="50" data-q="flights_aud" value="${c.flights_aud ?? ""}"></label>
        </div>
        <label class="field">Stay & food AUD<input type="number" step="50" data-q="accom_food_aud" value="${c.accom_food_aud ?? ""}"></label>
        <div class="field">Water slides (1–5)
          <div class="mini-stars" data-score="waterpark_score">${[1, 2, 3, 4, 5].map((n) => `<button type="button" data-val="${n}" class="${wp >= n ? "on" : ""}">${n}</button>`).join("")}</div>
        </div>
        <div class="field">Kids' club (1–5)
          <div class="mini-stars" data-score="kids_club_score">${[1, 2, 3, 4, 5].map((n) => `<button type="button" data-val="${n}" class="${kc >= n ? "on" : ""}">${n}</button>`).join("")}</div>
        </div>
        <label class="field">Weather note<input type="text" data-q="weather_risk" value="${esc(c.weather_risk)}"></label>
        <label class="field">Quote notes<textarea data-q="quote_notes">${esc(c.quote_notes)}</textarea></label>
        <label class="field">Promo blackouts<input type="text" data-q="promo_blackouts" value="${esc(c.promo_blackouts)}"></label>
        <div class="kidrow">
          <label class="field">Deposit due<input type="date" data-q="deposit_cutoff" value="${esc(c.deposit_cutoff)}"></label>
          <label class="field">Free cancel by<input type="date" data-q="free_cancel_cutoff" value="${esc(c.free_cancel_cutoff)}"></label>
        </div>
        <button class="btn block" type="button" data-save-quote>Save details</button>
      </div>
    </details>
  </article>`;
}

function wireIdeaCard(card) {
  const id = card.dataset.idea;
  card.querySelectorAll("[data-status]").forEach((btn) => {
    btn.onclick = guard(async () => {
      await api("/ideas/" + id, { method: "PATCH", body: { status: btn.dataset.status } });
      toast("Saved!");
      loadIdeas();
    });
  });

  card.querySelector("[data-book]").onclick = () => {
    const isBooked = card.querySelector("[data-book]").textContent.includes("Open Trip Mode");
    if (isBooked) { state.ideasMode = "tripmode"; loadIdeas(); return; }
    const title = card.querySelector("h2").textContent;
    modal(`<h2>Mark as Booked!</h2>
      <p class="muted">We'll switch <b>${esc(title)}</b> into offline-friendly Trip Mode with your timeline and packing list.</p>
      <label class="field">Booking confirmation number (optional)<input type="text" id="m-book-conf" placeholder="e.g., OUT-99142"></label>
      <button class="btn block" id="m-ok">Start Trip Mode</button>
      <button class="link" id="m-no">Not yet</button>`);
    $("#m-no").onclick = closeModal;
    $("#m-ok").onclick = guard(async () => {
      await api(`/ideas/${id}/book`, { method: "POST", body: { confirmation_no: $("#m-book-conf").value.trim() || null } });
      closeModal();
      state.ideasMode = "tripmode";
      toast("Trip Mode ready!");
      loadIdeas();
    });
  };

  card.querySelectorAll("[data-score]").forEach((group) => {
    group.querySelectorAll("button").forEach((b) => {
      b.onclick = () => {
        const val = +b.dataset.val;
        group.dataset.picked = String(val);
        group.querySelectorAll("button").forEach((x) => x.classList.toggle("on", +x.dataset.val <= val));
      };
    });
  });

  card.querySelector("[data-save-quote]").onclick = guard(async () => {
    const body = {};
    card.querySelectorAll("[data-q]").forEach((el) => {
      const k = el.dataset.q;
      if (el.type === "number") body[k] = el.value === "" ? null : parseFloat(el.value);
      else body[k] = el.value.trim() || null;
    });
    card.querySelectorAll("[data-score]").forEach((g) => {
      if (g.dataset.picked) body[g.dataset.score] = parseInt(g.dataset.picked, 10);
    });
    await api("/ideas/" + id, { method: "PATCH", body });
    toast("Saved!");
    loadIdeas();
  });
}

/* ---------------- Trip Mode ---------------- */
function renderTripModeHtml(tm) {
  const t = tm.trip;
  const dates = t.start_date ? `${fmtDate(t.start_date)}${t.end_date ? " – " + fmtDate(t.end_date) : ""}` : "";
  const ages = kidsAgesLabel(tm.kids_ages, t.start_date);
  const items = tm.items || [];
  const packs = tm.packing_items || [];

  // Group items by date
  const dayMap = new Map();
  items.forEach((it) => {
    const key = it.visit_date || "";
    if (!dayMap.has(key)) dayMap.set(key, []);
    dayMap.get(key).push(it);
  });
  const sortedKeys = [...dayMap.keys()].sort((a, b) => (a || "9999").localeCompare(b || "9999"));

  // Group packing items by category
  const packMap = new Map();
  packs.forEach((p) => {
    const cat = p.category || "Essentials";
    if (!packMap.has(cat)) packMap.set(cat, []);
    packMap.get(cat).push(p);
  });
  const doneCount = packs.filter((p) => p.checked).length;

  return `
    <div class="trip-hero">
      <div class="row between"><span class="chip plain">Trip Mode · Saved for offline</span></div>
      <h2>${esc(t.title)}</h2>
      <p class="muted">${esc(t.destination || "")}${dates ? " · " + esc(dates) : ""}${ages ? " · " + ages : ""}</p>
      ${tm.booked_candidate ? `<p class="small" style="color:rgba(255,255,255,.92)">Staying at <b>${esc(tm.booked_candidate.name)}</b></p>` : ""}
    </div>

    <div class="card">
      <div class="row between"><h2>Day-by-day timeline</h2><button class="link" id="tm-add-item">＋ Add item</button></div>
      ${sortedKeys.length ? sortedKeys.map((day) => `
        <div class="day-group">
          <div class="day-heading">${esc(fmtDayHeading(day))}</div>
          ${dayMap.get(day).map((it) => `
            <div class="item" data-tm-item="${it.id}">
              <div class="row between"><div style="min-width:0"><h3>${esc(it.name)}</h3><span class="cat">${CATS[it.category] || "Activity"}</span></div>
                <button class="link" data-edit-conf="${it.id}">Edit ref</button></div>
              ${it.confirmation_no ? `<div class="conf-box">
                <div style="min-width:0"><div class="small muted">Confirmation</div><div class="conf-code">${esc(it.confirmation_no)}</div></div>
                <button class="copy-btn" data-copy="${esc(it.confirmation_no)}">Copy</button>
              </div>` : ""}
              ${it.notes ? `<p class="muted small">${esc(it.notes)}</p>` : ""}
            </div>
          `).join("")}
        </div>
      `).join("") : '<p class="muted">No bookings added yet. Tap "+ Add item" above.</p>'}
    </div>

    <div class="card">
      <div class="row between"><h2>Packing list</h2><span class="muted small">${doneCount} of ${packs.length} packed</span></div>
      ${[...packMap.keys()].sort().map((cat) => `
        <div class="pack-group">
          <div class="pack-cat">${esc(cat)}</div>
          ${packMap.get(cat).map((p) => `
            <label class="pack-row ${p.checked ? "done" : ""}" data-pack="${p.id}">
              <input type="checkbox" ${p.checked ? "checked" : ""} data-pack-cb="${p.id}">
              <span>${esc(p.label)}</span>
              <button type="button" class="pack-del" aria-label="Remove" data-pack-del="${p.id}">×</button>
            </label>
          `).join("")}
        </div>
      `).join("") || '<p class="muted">Your packing list is empty.</p>'}
      <div class="pack-add">
        <div style="display:flex;flex-direction:column;gap:8px;min-width:0">
          <input type="text" id="p-label" placeholder="e.g., Goggles for Maddie">
          <select id="p-cat">${PACK_CATS.map((c) => `<option value="${esc(c)}">${esc(c)}</option>`).join("")}</select>
        </div>
        <button class="btn" id="p-add" style="height:48px">Add</button>
      </div>
    </div>

    <div class="card">
      <p class="muted small">Need to change resort or compare quotes again?</p>
      <button class="btn ghost block" id="tm-unbook">Back to planning</button>
    </div>
  `;
}

function wireTripMode(tm) {
  const tripId = tm.trip.id;
  document.querySelectorAll("[data-copy]").forEach((btn) => {
    btn.onclick = () => copyText(btn.dataset.copy);
  });
  document.querySelectorAll("[data-edit-conf]").forEach((btn) => {
    btn.onclick = () => {
      const it = (tm.items || []).find((x) => String(x.id) === btn.dataset.editConf);
      if (!it) return;
      modal(`<h2>Update confirmation</h2>
        <p class="muted">${esc(it.name)}</p>
        <label class="field">Confirmation number<input type="text" id="m-cval" value="${esc(it.confirmation_no)}" placeholder="e.g., FJ920AB"></label>
        <label class="field">Date<input type="date" id="m-cdate" value="${esc(it.visit_date)}"></label>
        <button class="btn block" id="m-ok">Save</button><button class="link" id="m-no">Cancel</button>`);
      $("#m-no").onclick = closeModal;
      $("#m-ok").onclick = guard(async () => {
        await api("/items/" + it.id, { method: "PATCH", body: { confirmation_no: $("#m-cval").value.trim() || null, visit_date: $("#m-cdate").value || null } });
        closeModal(); toast("Saved!"); loadIdeas();
      });
    };
  });
  $("#tm-add-item").onclick = () => addItemModal(tripId, loadIdeas, true);

  document.querySelectorAll("[data-pack-cb]").forEach((cb) => {
    cb.onchange = guard(async () => {
      const pid = cb.dataset.packCb;
      await api("/packing/" + pid, { method: "PATCH", body: { checked: cb.checked } });
      cb.closest(".pack-row").classList.toggle("done", cb.checked);
      toast(cb.checked ? "Packed!" : "Unchecked");
      loadIdeas();
    });
  });
  document.querySelectorAll("[data-pack-del]").forEach((b) => {
    b.onclick = guard(async (e) => {
      e.preventDefault();
      e.stopPropagation();
      await api("/packing/" + b.dataset.packDel, { method: "DELETE" });
      toast("Removed");
      loadIdeas();
    });
  });
  $("#p-add").onclick = guard(async () => {
    const label = $("#p-label").value.trim();
    if (!label) return toast("Type what to pack first", true);
    await api(`/trips/${tripId}/packing`, { method: "POST", body: { label, category: $("#p-cat").value } });
    toast("Added!");
    loadIdeas();
  });
  $("#tm-unbook").onclick = guard(async () => {
    if (!confirm("Switch this trip back to planning? Your items and packing list stay safe.")) return;
    await api(`/trips/${tripId}`, { method: "PATCH", body: { status: "planning" } });
    if (tm.booked_candidate) {
      await api(`/ideas/${tm.booked_candidate.id}`, { method: "PATCH", body: { status: "shortlisted" } });
    }
    state.ideasMode = "shortlist";
    toast("Back in planning");
    loadIdeas();
  });
}

/* ---------------- more ---------------- */
const loadMore = guard(async () => {
  const [s, review, trips] = await Promise.all([api("/settings"), api("/review"), api("/trips")]);
  state.allTrips = trips;
  const kids = s.kids_birthdates.length ? s.kids_birthdates : [{ name: "", birthdate: "" }];
  $("#more-view").innerHTML = `
    ${review.map(reviewCard).join("")}
    <div class="card"><h2>Add photos</h2><p class="muted">Upload a zip of holiday photos and we'll suggest places to add.</p>
      <label class="btn ghost block" for="up-photos">Choose photo zip</label><input id="up-photos" type="file" accept=".zip" hidden></div>
    <div class="card"><h2>Add a booking</h2><p class="muted">Upload a booking confirmation (PDF) or a spreadsheet (Excel or CSV).</p>
      <label class="btn ghost block" for="up-booking">Choose booking file</label><input id="up-booking" type="file" accept=".pdf,.xlsx,.csv" hidden></div>
    <div class="card"><h2>The kids</h2><p class="muted">We use birthdays to show how old everyone was on each trip.</p>
      <div id="kids">${kids.map(kidRow).join("")}</div>
      <button class="link" id="add-kid">＋ Add another child</button>
      <button class="btn block" id="save-kids">Save</button></div>
    <div class="card"><h2>Smart suggestions</h2>
      <p class="muted">${s.ai_connected ? "Smart suggestions are switched on." : "Smart suggestions are off until a key is added on the server."}</p>
      <label class="field">Which assistant to use<input type="text" id="model" value="${esc(s.gemini_model)}" placeholder="${esc(s.default_gemini_model)}"></label>
      <button class="btn block" id="save-model">Save</button></div>
    <div class="card"><h2>Exchange rates</h2><p class="muted">How many of each currency you get for 1 Australian dollar.</p>
      ${Object.entries(s.fx_rates).filter(([k]) => k !== "AUD").map(([k, v]) => `<div class="fxrow"><b>${esc(k)}</b><input type="number" step="any" min="0" data-fx="${esc(k)}" value="${v}"></div>`).join("")}
      <button class="btn block" id="save-fx">Save rates</button></div>
    <div class="card"><h2>Backup</h2><p class="muted">Download a copy of everything to keep somewhere safe.</p>
      <a class="btn block" href="/api/backup" download="travel_brain.db">Download backup</a></div>`;

  $("#add-kid").onclick = () => $("#kids").insertAdjacentHTML("beforeend", kidRow({ name: "", birthdate: "" }));
  $("#save-kids").onclick = guard(async () => {
    const rows = [...document.querySelectorAll(".kid")].map((r) => ({ name: r.querySelector("[data-n]").value, birthdate: r.querySelector("[data-b]").value }));
    await api("/settings", { method: "PUT", body: { kids_birthdates: rows } });
    toast("Saved!");
  });
  $("#save-model").onclick = guard(async () => { await api("/settings", { method: "PUT", body: { gemini_model: $("#model").value } }); toast("Saved!"); });
  $("#save-fx").onclick = guard(async () => {
    const fx = { AUD: 1 };
    document.querySelectorAll("[data-fx]").forEach((i) => (fx[i.dataset.fx] = parseFloat(i.value)));
    await api("/settings", { method: "PUT", body: { fx_rates: fx } });
    toast("Saved!");
  });
  const up = (id, kind) => ($(id).onchange = guard(async (e) => {
    const f = e.target.files[0]; if (!f) return;
    toast("Reading your file…");
    const fd = new FormData(); fd.append("file", f);
    const res = await api("/upload/" + kind, { method: "POST", body: fd });
    if (res.warning) toast(res.warning, true);
    else toast("Ready to check!");
    loadMore();
  }));
  up("#up-photos", "photos"); up("#up-booking", "booking");
  document.querySelectorAll("[data-review]").forEach(wireReview);
});
function kidRow(k) {
  return `<div class="kidrow kid" style="margin-bottom:10px"><label class="field">Name<input type="text" data-n value="${esc(k.name)}"></label><label class="field">Birthday<input type="date" data-b value="${esc(k.birthdate)}"></label></div>`;
}
function reviewMeta(it) {
  const parts = [];
  if (it.day) parts.push(it.day);
  parts.push(CATS[it.category] || "Activity");
  const start = it.start_date || it.visit_date;
  if (start && it.end_date && it.end_date !== start) parts.push(`${fmtDate(start)} – ${fmtDate(it.end_date)}`);
  else if (start) parts.push(fmtDate(start));
  if (it.cost_aud != null) parts.push(money(it.cost_aud));
  if (it.confirmation_no) parts.push(`Ref ${it.confirmation_no}`);
  return esc(parts.join(" · "));
}
function reviewMapUrl(it) {
  if (it.google_maps_uri) return it.google_maps_uri;
  if (it.lat != null && it.lng != null) {
    return `https://www.openstreetmap.org/?mlat=${encodeURIComponent(it.lat)}&mlon=${encodeURIComponent(it.lng)}#map=16/${encodeURIComponent(it.lat)}/${encodeURIComponent(it.lng)}`;
  }
  return "";
}
function reviewLocHtml(it, i) {
  const hasPin = it.lat != null && it.lng != null;
  const mapUrl = reviewMapUrl(it);
  const queryVal = it.search_query || it.name || "";
  const addr = it.formatted_address || it.address || "";
  if (hasPin) {
    return `<div class="review-pin-row">
        <span class="badge green">📍 Pin found</span>
        ${mapUrl ? `<a class="link small" style="min-height:auto;padding:2px 0" href="${esc(mapUrl)}" target="_blank" rel="noopener">Open in Maps ↗</a>` : ""}
      </div>
      ${addr ? `<div class="review-addr">${esc(addr)}</div>` : ""}
      <details><summary style="min-height:36px;font-size:14px">Change pin</summary>
        <div class="review-find" style="margin-top:4px">
          <input type="text" data-loc-q="${i}" value="${esc(queryVal)}" placeholder="e.g., GM Boutique Hotel, Hanoi">
          <button type="button" class="btn ghost" data-locate="${i}">Find on Map</button>
        </div>
      </details>`;
  }
  return `<div class="review-pin-row"><span class="badge amber">No pin yet</span></div>
    <div class="review-find">
      <input type="text" data-loc-q="${i}" value="${esc(queryVal)}" placeholder="e.g., GM Boutique Hotel, Hanoi">
      <button type="button" class="btn ghost" data-locate="${i}">Find on Map</button>
    </div>`;
}
function reviewCard(r) {
  const trips = state.allTrips || [];
  return `<div class="card" data-review="${r.id}"><h2>Quick Review (Check before saving)</h2>
    <p class="muted">From ${esc(r.raw_filename)}. Untick anything you don't want.</p>
    ${r.items.map((it, i) => `<div class="review-item">
      <input type="checkbox" checked data-i="${i}" aria-label="Include ${esc(it.name)}">
      <div style="min-width:0;flex:1">
        <b>${esc(it.name)}</b>
        <div class="muted small">${reviewMeta(it)}</div>
        ${it.notes ? `<div class="muted small">${esc(it.notes)}</div>` : ""}
        <div class="review-loc" data-loc-box="${i}">${reviewLocHtml(it, i)}</div>
      </div>
    </div>`).join("")}
    <label class="field">Add to which trip?<select data-trip>${trips.map((t) => `<option value="${t.id}">${esc(t.title)}</option>`).join("")}</select></label>
    <button class="btn block" data-ok>Save selected</button><button class="link danger" data-no>Throw away</button></div>`;
}
function wireReviewLocators(card, r) {
  card.querySelectorAll("[data-locate]").forEach((btn) => {
    btn.onclick = guard(async () => {
      const idx = +btn.dataset.locate;
      const input = card.querySelector(`[data-loc-q="${idx}"]`);
      const q = input ? input.value.trim() : "";
      if (!q) return toast("Type a place name first", true);
      btn.disabled = true;
      const origText = btn.textContent;
      btn.textContent = "Finding…";
      try {
        const res = await api(`/review/${r.id}/items/${idx}/locate`, {
          method: "POST",
          body: { query: q, force_refresh: true }
        });
        r.items[idx] = res.item;
        const box = card.querySelector(`[data-loc-box="${idx}"]`);
        if (box) box.innerHTML = reviewLocHtml(res.item, idx);
        wireReviewLocators(card, r);
        toast("Pin found!");
      } finally {
        if (document.body.contains(btn)) {
          btn.disabled = false;
          btn.textContent = origText;
        }
      }
    });
  });
}
function wireReview(card) {
  const id = card.dataset.review;
  api("/review").then((all) => {
    const r = all.find((x) => String(x.id) === id); if (!r) return;
    wireReviewLocators(card, r);
    card.querySelector("[data-ok]").onclick = guard(async () => {
      const items = [...card.querySelectorAll("[data-i]:checked")].map((c) => r.items[+c.dataset.i]);
      const res = await api(`/review/${id}/save`, { method: "POST", body: { trip_id: +card.querySelector("[data-trip]").value, items } });
      state.fitted = false;
      toast(`Saved ${res.saved} item${res.saved === 1 ? "" : "s"}!`); loadMore();
    });
    card.querySelector("[data-no]").onclick = guard(async () => { await api(`/review/${id}/discard`, { method: "POST" }); loadMore(); });
  });
}

/* ---------------- start ---------------- */
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
showTab("map");
})();
