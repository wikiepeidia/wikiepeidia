// Keeps the latest copy of the pages, so they open without internet: the detailed stats only need a saved line.
// The network goes first, so nobody gets an old page unless it takes over 8 seconds to answer.
const KEPT = "rank-preview";
const FILES = ["./", "details.html", "leaderboard/", "style.css", "app.js", "details.js", "i18n.js", "counter.js", "ignition.js", "leaderboard.js", "translations.json"];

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
    // A phone with one bar is "online" but may wait forever
    const answer = await Promise.race([online.catch(() => {}), new Promise((late) => { setTimeout(late, 8000); })]);
    return answer ?? await caches.open(KEPT).then((kept) => kept.match(address)).catch(() => {}) ?? online;
  })());
});
