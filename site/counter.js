// How many ranks were checked here, by everyone. Same service and rolling digits as the rickroll counter on
// wikiepeidia.github.io (js/visits.js there), with a number of its own. It is never told who was looked up.
import { tr } from "./i18n.js";

const API = "https://abacus.jasoncameron.dev", KEY = "wikiepeidia-github-io/rank-checks";
const box = document.getElementById("uses"), odo = box.querySelector(".odo");
const STRIP = `<span><i>${[..."01234567890123456789"].join("\n")}</i></span>`;  // twice over, so 9 can roll on to 0
let shown = -1;

function show(value) {
  if (!Number.isSafeInteger(value) || value <= shown) return;  // it only ever goes up; ignore junk
  shown = value;
  const digits = [...String(value).padStart(6, "0")];
  if (odo.children.length !== digits.length) odo.innerHTML = STRIP.repeat(digits.length);
  box.querySelector(".sr").textContent = tr(`Ranks checked here: ${value.toLocaleString("en-US")}`);
  box.hidden = false;
  odo.querySelectorAll("i").forEach((strip, i) => {
    let from = Number(strip.style.getPropertyValue("--n")) % 10;
    const to = Number(digits[i]);
    strip.style.transition = "none";
    strip.style.setProperty("--n", from);
    void strip.offsetWidth;  // take the old position first, so it rolls from there, always forwards
    strip.style.transition = "";
    strip.style.setProperty("--n", to < from ? to + 10 : to);
  });
}

let stream = null, missing = false;
let channel = null;
try {
  if (typeof BroadcastChannel === "function") channel = new BroadcastChannel("wikiepeidia-rank-counter");
} catch { /* cross-tab updates are optional when site storage is blocked */ }
if (channel) {
  channel.onmessage = ({ data }) => {
    if (Number.isSafeInteger(data)) { show(data); subscribe(); }
  };
}

function subscribe() {
  if (stream) return;
  missing = false;
  stream = new EventSource(`${API}/stream/${KEY}`);
  stream.onmessage = (event) => {  // rolls live while other people use the page
    try { show(JSON.parse(event.data).value); } catch { /* junk */ }
  };
}

async function ask(action) {
  try {
    const response = await fetch(`${API}/${action}/${KEY}`, { signal: AbortSignal.timeout(6000), cache: "no-store" });
    if (response.ok) {
      const { value } = await response.json();
      show(value);
      subscribe();
      if (action === "hit" && Number.isSafeInteger(value)) channel?.postMessage(value);
      return 200;
    }
    return response.status;
  } catch {
    return 0;  // counter service down or blocked: the page just has no counter
  }
}

// Only the real page adds to the number; local copies and tests just read it
export const countLookup = () => ask(location.hostname === "wikiepeidia.github.io" ? "hit" : "get").then((status) => status === 200);

ask("get").then((status) => {
  if (status === 404) missing = true;
});
// If the page opened before the first /hit created the key, re-check when the visitor returns to the tab.
// Keep `missing` true across temporary failures; subscribe() clears it once a read succeeds.
document.addEventListener("visibilitychange", () => {
  if (missing && !stream && document.visibilityState === "visible") ask("get");
});
