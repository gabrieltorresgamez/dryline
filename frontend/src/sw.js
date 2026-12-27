// Lets the app open without a network (FR46). The build fills in FILES and VERSION.
const APP = `app-${VERSION}`;
const MAP = "map";
const TILES = "map-tiles"; // Filled by the page, when a ride is saved.
const PATIENCE = 4000; // With bad reception, a saved answer now is better than a new one later.

addEventListener("install", (event) => {
  // No skipWaiting: an open page still needs the files of its own version.
  // Past the cache of the browser, or an old page could end up beside new files. Those in /assets/
  // get another name when they change, so the browser's copy is as good.
  const cache = (file) => (file.startsWith("/assets/") ? "default" : "reload");
  const files = ["/", ...FILES].map((file) => new Request(file, { cache: cache(file) }));
  event.waitUntil(caches.open(APP).then((cache) => cache.addAll(files)));
});

addEventListener("activate", (event) => {
  const clean = async () => {
    for (const name of await caches.keys()) {
      if (name.startsWith("app-") && name !== APP) await caches.delete(name);
    }
    await clients.claim();
  };
  event.waitUntil(clean());
});

/** The network first, and what was saved if that fails or takes too long. */
async function fresh(request, key, cacheName, keeps) {
  const cache = await caches.open(cacheName);
  const loading = fetch(request).then((answer) => {
    if (keeps && answer.ok) void cache.put(key, answer.clone());
    return answer;
  });
  const waiting = new Promise((_, reject) => setTimeout(reject, PATIENCE));
  try {
    return await Promise.race([loading, waiting]);
  } catch {
    return (await cache.match(key)) ?? loading;
  }
}

addEventListener("fetch", (event) => {
  const { request } = event;
  const url = new URL(request.url);
  if (request.method !== "GET") return;
  if (url.origin === location.origin) {
    if (url.pathname.startsWith("/api/")) return;
    if (request.mode === "navigate") {
      if (url.pathname === "/") event.respondWith(fresh(request, "/", APP, false));
      return;
    }
    event.respondWith(caches.match(request).then((saved) => saved ?? fetch(request)));
  } else if (/^vectortiles\d?\.geo\.admin\.ch$/.test(url.hostname)) {
    // The same tile comes from five numbered servers.
    const key = request.url.replace(/vectortiles\d/, "vectortiles");
    const isTile = url.pathname.startsWith("/tiles/") && url.pathname.endsWith(".pbf");
    event.respondWith(fresh(request, key, isTile ? TILES : MAP, !isTile));
  }
});
