// Offline-friendly service worker: caches app shell and read-only trip data so Trip Mode works without signal.
const SHELL_CACHE = "ftb-shell-v4";
const DATA_CACHE = "ftb-data-v4";
const SHELL = ["/", "/static/styles.css", "/static/app.js", "/static/manifest.json", "/static/icon.svg"];
const CACHEABLE_API = [
  "/api/trip-mode",
  "/api/trips",
  "/api/trips/planning",
  "/api/ideas",
  "/api/pins",
  "/api/settings",
  "/api/tags",
  "/api/family-loves",
  "/api/review"
];

self.addEventListener("install", (e) => {
  e.waitUntil(
    caches.open(SHELL_CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys().then((ks) =>
      Promise.all(ks.filter((k) => k !== SHELL_CACHE && k !== DATA_CACHE).map((k) => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (e) => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin) return;

  if (u.pathname.startsWith("/api/")) {
    if (!CACHEABLE_API.some((p) => u.pathname === p)) return;
    e.respondWith(
      fetch(e.request)
        .then((res) => {
          if (res.ok) {
            const copy = res.clone();
            caches.open(DATA_CACHE).then((c) => c.put(e.request, copy));
          }
          return res;
        })
        .catch(() => caches.match(e.request))
    );
    return;
  }

  e.respondWith(
    fetch(e.request)
      .then((res) => {
        if (res.ok) {
          const copy = res.clone();
          caches.open(SHELL_CACHE).then((c) => c.put(e.request, copy));
        }
        return res;
      })
      .catch(() => caches.match(e.request).then((hit) => hit || (e.request.mode === "navigate" ? caches.match("/") : undefined)))
  );
});
