// Keeps the latest copy of the pages, so they open without internet: the detailed stats only need a saved line.
// The network goes first, so nobody gets an old page unless it takes over 8 seconds to answer.
const KEPT = "rank-preview";
const FILES = [
  "./", "details.html", "leaderboard/", "style.css", "app.js", "wasm-engine.js", "brand.js", "details.js", "i18n.js", "i18n-boot.js", "counter.js", "ignition.js", "leaderboard.js", "translations.json",
  "wasm/rank_engine.wasm",
  "data/card-themes.json", "data/streak-copy.json", "data/pet-stages.json", "data/pet-countries.json",
  "fonts/archivo-latin.woff2", "fonts/archivo-latin-ext.woff2", "fonts/archivo-vietnamese.woff2",
  "fonts/be-vietnam-pro-400-latin.woff2", "fonts/be-vietnam-pro-400-latin-ext.woff2", "fonts/be-vietnam-pro-400-vietnamese.woff2",
  "fonts/be-vietnam-pro-500-latin.woff2", "fonts/be-vietnam-pro-500-latin-ext.woff2", "fonts/be-vietnam-pro-500-vietnamese.woff2",
  "fonts/be-vietnam-pro-600-latin.woff2", "fonts/be-vietnam-pro-600-latin-ext.woff2", "fonts/be-vietnam-pro-600-vietnamese.woff2",
  "fonts/be-vietnam-pro-700-latin.woff2", "fonts/be-vietnam-pro-700-latin-ext.woff2", "fonts/be-vietnam-pro-700-vietnamese.woff2",
  "fonts/jetbrains-mono-latin.woff2", "fonts/jetbrains-mono-latin-ext.woff2", "fonts/jetbrains-mono-vietnamese.woff2",
];

addEventListener("install", (event) => event.waitUntil(caches.open(KEPT).then((kept) => kept.addAll(FILES))));

addEventListener("fetch", (event) => {
  const address = event.request.url.split(/[?#]/)[0];  // without ?user=, which is nobody's business
  if (!FILES.some((file) => new URL(file, registration.scope).href === address)) return;
  const online = fetch(event.request);
  event.waitUntil(online.then(async (response) => {
    const copy = response.clone(), kept = await caches.open(KEPT);
    if (response.ok) await kept.put(address, copy);
    else if (response.status === 404) await kept.delete(address);  // the page was taken down
  }).catch(() => {}));  // offline, or no room to keep it: the answer itself still counts
  event.respondWith((async () => {
    // Self-hosted fonts are immutable assets: serve from cache immediately so flaky networks never stall font loading
    if (address.endsWith(".woff2")) {
      const cached = await caches.open(KEPT).then((kept) => kept.match(address)).catch(() => {});
      if (cached) return cached;
    }
    // A phone with one bar is "online" but may wait forever: give navigations 6s and sub-resources 2.5s before falling back
    const wait = event.request.mode === "navigate" ? 6000 : 2500;
    const answer = await Promise.race([online.catch(() => {}), new Promise((late) => { setTimeout(late, wait); })]);
    return answer ?? await caches.open(KEPT).then((kept) => kept.match(address)).catch(() => {}) ?? online;
  })());
});
