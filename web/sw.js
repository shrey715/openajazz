// Offline cache for the app shell, so the installed web app opens without a network.
const CACHE = "openajazz-v10";
const SHELL = ["./", "index.html", "style.css", "app.js", "protocol.js", "effects.js", "data.js",
  "icon.svg", "manifest.webmanifest", "ticker.js", "licenses.txt"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)));
  self.skipWaiting();
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((keys) =>
    Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)))));
  self.clients.claim();
});

// network first so updates show up right away, cache as the fallback
self.addEventListener("fetch", (e) => {
  // only our own files: browser extensions make requests here too, and those can't be cached
  if (e.request.method !== "GET" || new URL(e.request.url).origin !== self.location.origin) return;
  e.respondWith(fetch(e.request).then((res) => {
    if (res.ok) {
      const copy = res.clone();
      e.waitUntil(caches.open(CACHE).then((c) => c.put(e.request, copy)).catch(() => {}));
    }
    return res;
  }).catch(() => caches.match(e.request)));
});
