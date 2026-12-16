// Keeps the latest copy of the pages, so they open without internet: the detailed stats only need a saved line.
// The network always goes first, so nobody gets an old page while they're online.
const KEPT = "rank-preview";
const FILES = ["./", "details.html", "style.css", "app.js", "details.js", "i18n.js", "counter.js", "ignition.js", "translations.json"];

addEventListener("install", (event) => event.waitUntil(caches.open(KEPT).then((kept) => kept.addAll(FILES))));

addEventListener("fetch", (event) => {
  const address = event.request.url.split(/[?#]/)[0];  // without ?user=, which is nobody's business
  if (!FILES.some((file) => new URL(file, registration.scope).href === address)) return;
  event.respondWith(fetch(event.request).then((response) => {
    if (response.ok) {
      const copy = response.clone();
      event.waitUntil(caches.open(KEPT).then((kept) => kept.put(address, copy)));
    }
    return response;
  }, async () => await (await caches.open(KEPT)).match(address) ?? Response.error()));
});
