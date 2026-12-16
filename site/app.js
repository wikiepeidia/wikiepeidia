// Reads public GitHub data without a login, then hands it to the README's own Python (py/) to draw the cards.
import { countLookup } from "./counter.js";
import { tr, translate, translateCard } from "./i18n.js";
import { ignite } from "./ignition.js";

const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/";
// SHA-256 of its files in the npm package, so nothing else can ever run here, even if the CDN gets hacked
const DRAWER = {
  "pyodide.mjs": "G7jMFPlAWqp81OAMEu3QqFOd6cwCZhjW7lqWY/Nn3HA=",
  "pyodide.asm.mjs": "IlFLi+aYDiigLIsdY4fOjf5mb8Tt+NVHz/Xc4p/02XI=",
  "pyodide.asm.wasm": "4U1JzsqbSg4nTqkY86iY3i04gLblVzps/hoiZ+zHAyk=",
  "python_stdlib.zip": "K9M5ShRb+75bvJ2darkTaru5hsb+9sFCs6KWIieqXCg=",
  "pyodide-lock.json": "XcL8EZEIvBSMdFfchudnW1yH4cr9QgucNMHq73s2wBA=",
};
const UNPACKED = 12262519;  // bytes of the last three, for the progress bar
const MODULES = ["infinite_number", "wakatime_archive", "profile_activity", "pet", "preview"];
const API = "https://api.github.com";
const DAYS_API = "https://github-contributions-api.jogruber.de/v4/";  // GitHub itself only gives daily counts to logged-in apps
const PUBLISHED = "https://raw.githubusercontent.com/wikiepeidia/wikiepeidia";  // what the README itself shows
const PET_STATE = `${PUBLISHED}/pet-output/images/pet.json`;
const REPO_PAGES = 10;
const KEEP = 10 * 60 * 1000;  // reuse an answer this long instead of spending another lookup
// What GitHub gives each IP address without a login, and what one lookup takes (more than 100 repositories: one more
// core request per extra 100). GitHub counts commit searches apart from the others: 12 in a minute went through.
const LIMITS = { core: { limit: 60, cost: 2 }, commits: { limit: 10, cost: 1 }, issues: { limit: 10, cost: 3 } };

const $ = (id) => document.getElementById(id);

class Problem extends Error {}
const offline = () => new Problem("You're offline. The detailed stats at the bottom still work if you saved the line from your computer.");

function load(store, key) {
  try { return JSON.parse(store().getItem(key)); } catch { return null; }  // storage blocked or garbled
}

function save(store, key, value) {
  try { store().setItem(key, JSON.stringify(value)); } catch { /* storage full or blocked */ }
}

const local = () => localStorage;
const session = () => sessionStorage;

// GitHub's own counts, from the headers of its answers (its /rate_limit page leaves searches out).
// Kept in localStorage so a refresh or another tab still knows them; nothing about the visitor is stored.
let spent = load(local, "quota") ?? {};

function count(path, response) {
  const bucket = path.startsWith("search/commits") ? "commits" : path.startsWith("search/") ? "issues" : "core";
  const header = (name) => Number(response.headers.get(name));
  let left = header("x-ratelimit-remaining");
  const reset = header("x-ratelimit-reset") * 1000, blocked = response.status === 403 || response.status === 429;
  if (blocked && (header("retry-after") || left || !reset)) {  // a block that isn't about the count
    // Kept apart from the counts, so a parallel request that did get through can't end the pause early
    spent.pause = Math.max(spent.pause ?? 0, Date.now() + (header("retry-after") || 60) * 1000);
    save(local, "quota", spent);
  }
  if (!reset) return;
  const known = spent[bucket];
  // Answers to parallel requests arrive out of order, so within one window the lowest count is the latest
  if (known && Math.abs(known.reset - reset) < 5000) left = Math.min(left, known.left);
  spent[bucket] = { left, reset };
  save(local, "quota", spent);
}

function left(name) {
  const known = spent[name];
  return known?.reset > Date.now() ? known : { left: LIMITS[name].limit, reset: 0 };
}

function quota() {
  const buckets = Object.entries(LIMITS).map(([name, { cost }]) => {
    const known = left(name);
    return { lookups: Math.floor(known.left / cost), wait: Math.max(0, known.reset - Date.now()) };
  });
  const lookups = Math.min(...buckets.map((bucket) => bucket.lookups));
  const wait = Math.max(...buckets.filter((bucket) => bucket.lookups === lookups).map((bucket) => bucket.wait));
  const pause = (spent.pause ?? 0) - Date.now();
  return pause > 0 ? { lookups: 0, wait: Math.max(pause, lookups ? 0 : wait) } : { lookups, wait };
}

const keyOf = (name) => `lookup:${name.toLowerCase()}`;
function answered(name) {
  const saved = load(session, keyOf(name));
  return saved && Date.now() - saved.at < KEEP ? saved : null;
}
const typed = () => $("user").value.trim().replace(/^@/, "");

let busy = false;
function showQuota() {
  const { lookups, wait } = quota();
  const seconds = Math.ceil(wait / 1000);
  const clock = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
  const some = `${lookups} lookup${lookups === 1 ? "" : "s"}`;
  $("quota").textContent = tr(!lookups ? `You've used GitHub's free lookups for now. More in ${clock}.`
    : wait ? `${some} left. More in ${clock}.` : `${some} left. GitHub limits how many you get per minute.`);
  $("paws").hidden = !busy;
  const ready = lookups || answered(typed());  // a saved answer costs nothing
  $("go").disabled = busy || !ready;
  $("go").textContent = tr(ready ? "Show my rank" : `Wait ${clock}`);
}

const OUT = "GitHub only allows a few lookups at a time without a login. Try again when the timer runs out.";

async function github(path, { hiddenOk = false } = {}) {
  const lost = () => { throw navigator.onLine ? new Problem("Couldn't reach GitHub. Check your connection and try again.") : offline(); };
  const ask = () => fetch(`${API}/${path}`, { headers: { Accept: "application/vnd.github+json" }, signal: AbortSignal.timeout(30_000) });
  const response = await ask().catch(ask).catch(lost);  // on a bad connection, a fresh request often gets through
  count(path, response);
  if (response.ok) return response.json().catch(lost);
  if (response.status === 404) throw new Problem("No GitHub user has that name. Check the spelling.");
  if (response.status === 422 && hiddenOk) return null;  // accounts GitHub keeps out of search
  if (response.status === 403 || response.status === 429) {
    throw new Problem(OUT);
  }
  throw new Problem(`GitHub answered with an error (${response.status}). Try again in a minute.`);
}

async function optional(url, kind = "json") {
  try {
    const response = await fetch(url, { signal: AbortSignal.timeout(30_000) });
    return response.ok ? await response[kind]() : null;
  } catch {
    return null;
  }
}

async function stars(login, pages) {
  const lists = await Promise.all(Array.from({ length: pages }, (_, i) =>
    github(`users/${login}/repos?type=owner&per_page=100&page=${i + 1}`)));
  return lists.flat().reduce((sum, repo) => sum + repo.stargazers_count, 0);
}

async function lookup(name) {
  const saved = answered(name);
  if (saved) return saved.data;
  if (!quota().lookups) throw new Problem(OUT);

  const user = await github(`users/${name}`);
  if (user.type === "Organization") throw new Problem("That's an organization. Ranks are for personal accounts.");
  const { login } = user;
  const pages = Math.min(REPO_PAGES, Math.ceil(user.public_repos / 100));
  const core = left("core");
  if (core.left < pages) {  // stop before spending searches on an answer that can't be finished
    const minutes = Math.ceil((core.reset - Date.now()) / 60_000);
    throw new Problem(`@${login} has too many repositories for the GitHub requests you have left. Try again in ${minutes} min, or try a smaller account.`);
  }
  const yearAgo = new Date(Date.now() - 365 * 86_400_000).toISOString().slice(0, 10);
  const search = (query, kind = "issues") => github(`search/${kind}?q=${query}&per_page=1`, { hiddenOk: true });
  const [commits, prs, issues, reviews, starCount, calendar] = await Promise.all([
    search(`author:${login}`, "commits"),
    search(`author:${login}+type:pr`),
    search(`author:${login}+type:issue`),
    search(`reviewed-by:${login}+type:pr+updated:>=${yearAgo}`),  // the README counts the past year's reviews
    stars(login, pages),
    optional(DAYS_API + login),
  ]);
  const found = [commits, prs, issues, reviews];
  const data = {
    login,
    created_at: user.created_at,
    today: new Date().toISOString().slice(0, 10),
    counts: [...found.map((result) => result?.total_count ?? 0), starCount, user.followers],
    commits_partial: Boolean(commits?.incomplete_results),
    others_partial: [prs, issues, reviews].some((result) => result?.incomplete_results),
    hidden: found.includes(null),
    repos_capped: user.public_repos > REPO_PAGES * 100,
    days: calendar?.contributions?.map((day) => [day.date, day.count]) ?? null,
  };
  if (data.days) save(session, keyOf(name), { at: Date.now(), data });  // don't keep an answer with a hole in it
  return data;
}

const plainFetch = window.fetch.bind(window);

// Downloads one of Pyodide's own files, because its own way can neither show progress nor check what it got.
// `arrived` is called with the size of every piece.
async function download(address, arrived) {
  const response = await plainFetch(address);
  if (!response.ok) throw new Error(`${address}: ${response.status}`);
  const chunks = [], reader = response.body.getReader();
  for (let next = await reader.read(); !next.done; next = await reader.read()) {
    chunks.push(next.value);
    arrived(next.value.length);
  }
  const file = await new Blob(chunks).arrayBuffer();
  const hash = btoa(String.fromCharCode(...new Uint8Array(await crypto.subtle.digest("SHA-256", file))));
  if (hash !== DRAWER[address.slice(PYODIDE.length)]) throw new Error(`${address} isn't the file this page was tested with`);
  return new Response(file, { headers: { "content-type": response.headers.get("content-type") } });
}

// The same check for the files that get imported: the browser does it, and later imports reuse what it let through
const preload = (name) => new Promise((resolve, reject) => {
  const link = Object.assign(document.createElement("link"), { rel: "modulepreload", href: PYODIDE + name, integrity: `sha256-${DRAWER[name]}`,
    crossOrigin: "anonymous", onload: resolve, onerror: () => reject(new Error(`${name} didn't load, or isn't the file this page was tested with`)) });
  document.head.append(link);
});

let python;
function startPython() {
  if (python) return python;
  // However slow the connection, it may take its time as long as something keeps arriving
  let timer, giveUp;
  const stuck = new Promise((_, reject) => { giveUp = reject; });
  const alive = () => {
    clearTimeout(timer);
    timer = setTimeout(giveUp, 60_000, new Error("Nothing of the card drawer arrived for a minute"));
  };
  alive();
  python = Promise.race([stuck, (async () => {
    const [, , ...sources] = await Promise.all([
      ...["pyodide.mjs", "pyodide.asm.mjs"].map((name) => preload(name).then(alive)),
      ...MODULES.map(async (name) => {
        const response = await fetch(`py/${name}.py`);
        if (!response.ok) throw new Error(`${name}.py: ${response.status}`);
        return response.text();
      }),
    ]);
    const { loadPyodide } = await import(`${PYODIDE}pyodide.mjs`);
    let got = 0;
    const arrived = (size) => { alive(); $("load").value = (got += size) / UNPACKED; };
    window.fetch = (url, options) => !String(url).startsWith(PYODIDE) ? plainFetch(url, options)
      : download(String(url), arrived).catch((error) => { giveUp(error); throw error; });  // Pyodide itself may stay silent about it
    const pyodide = await loadPyodide({ indexURL: PYODIDE, stdout: () => {} });
    MODULES.forEach((name, i) => pyodide.FS.writeFile(`${name}.py`, sources[i]));
    return pyodide.pyimport("preview");
  })()]);
  python.catch((error) => { console.error(error); python = undefined; })  // let the next try start over
    .finally(() => { clearTimeout(timer); window.fetch = plainFetch; $("load").hidden = true; });
  return python;
}

function showImage(id, svg, alt) {
  // An <img> can't run scripts, and follows the light or dark theme the way it does in the README
  const image = $(id), translated = translateCard(svg);
  URL.revokeObjectURL(image.src);
  image.src = URL.createObjectURL(new Blob([translated], { type: "image/svg+xml" }));
  image.alt = tr(alt);
  return translated;
}

let example = false;  // whether the board shows the README's owner, not somebody who was looked up
function show(result, isExample = false) {
  example = isExample;
  const who = `@${result.login}`;
  const texts = {
    who: example ? `For example, ${who} right now` : who, grade: result.rank && `Rank ${result.rank}, ${result.tier}`,
    "rank-part": result.rank_part, "stats-part": result.stats_part, multiplier: result.multiplier, feed: result.feed, play: result.play,
  };
  ["commits", "prs", "issues", "reviews", "stars", "followers"].forEach((id, i) => { texts[`n-${id}`] = result.counts?.[i]; });
  for (const [id, text] of Object.entries(texts)) $(id).textContent = tr(text ?? "–");
  $("card").hidden = !result.card;
  const card = result.card && showImage("card", result.card, example ? `${who}'s README rank card` : `${who}'s README rank card: grade ${result.rank}, ${result.tier}`);
  const petCard = showImage("pet", result.pet, example ? `${who}'s README pet` : `The README pet after a feed from ${who}: ${result.feed}`);
  $("notes").replaceChildren(...result.notes.map((note) => Object.assign(document.createElement("li"), { textContent: tr(note) })));
  $("result").hidden = false;
  const { ladders, giants } = result;
  ignite($("card"), card, { giants, cells: ["rank-part", "stats-part", "multiplier", "feed", "play"].map($), ladders });
  ignite($("pet"), petCard, { ladders, delay: 600 });  // once its card has faded in
}

let latest = 0;

// While nobody is looked up, the board shows the README's owner: what the README's bots already published, so it
// costs none of the visitor's lookups
async function showExample() {
  const turn = latest;
  const [card, pet, state] = await Promise.all([optional(`${PUBLISHED}/metrics-output/images/metrics-activity.svg`, "text"),
    optional(`${PUBLISHED}/pet-output/images/pet.svg`, "text"), optional(PET_STATE)]);
  if (card && pet && turn === latest) show({ ...state?.board, login: "wikiepeidia", card, pet, notes: [], ladders: {}, giants: [] }, true);
}

async function run(name) {
  const turn = ++latest;
  const say = (text, failed = false) => {
    if (turn !== latest) return;  // a newer lookup has taken over
    $("status").textContent = tr(text);
    $("status").classList.toggle("failed", failed);
    $("status").classList.remove("sr");
  };
  busy = true;
  showQuota();
  $("result").ariaBusy = "true";
  say(`Reading @${name}'s public GitHub activity…`);
  try {
    const drawing = startPython().catch(() => {
      throw navigator.onLine ? new Problem("The card drawer didn't load. Check your connection and reload the page.") : offline();
    });
    drawing.catch(() => {});  // reported below; a failed lookup may get there first
    // The pet's state stays text: its XP can outgrow JavaScript's numbers, but not Python's
    const [data, state] = await Promise.all([lookup(name), optional(PET_STATE, "text")]);
    say("Drawing the cards. The first time downloads about 6 MB…");
    const slow = setTimeout(() => { $("load").hidden = !busy; }, 2000);  // most people never see the bar
    drawing.catch(() => {}).finally(() => clearTimeout(slow));
    const result = JSON.parse((await drawing).preview(JSON.stringify({ ...data, pet: state })));
    if (turn !== latest) return;
    show(result);
    const saved = answered(name);
    if (!saved?.counted) countLookup();  // once per answer, however often it's shown again
    if (saved) save(session, keyOf(name), { ...saved, counted: true });
    const done = `@${result.login}: ${result.rank} · README rank`;
    say(done);
    $("status").classList.add("sr");  // everyone else sees the cards arrive; a screen reader has to be told
    document.title = tr(done);
    history.replaceState(null, "", `?user=${result.login}`);
  } catch (error) {
    if (!(error instanceof Problem)) console.error(error);
    say(error instanceof Problem ? error.message : "Something broke while drawing the cards. Try again.", true);
    if (turn === latest && !example) {  // somebody else's cards under this message would mislead
      $("result").hidden = true;
      showExample();
    }
  } finally {
    if (turn === latest) {
      busy = false;
      $("result").ariaBusy = "false";
    }
    showQuota();
  }
}

$("lookup").addEventListener("submit", (event) => {
  event.preventDefault();
  const name = typed();
  if (!/^[a-z\d](?:[a-z\d-]{0,38})$/i.test(name)) {
    $("status").textContent = tr("GitHub usernames use letters, numbers and hyphens, up to 39 characters.");
    $("status").classList.add("failed");
    $("status").classList.remove("sr");
    $("user").focus();
    return;
  }
  run(name);
});

$("user").addEventListener("input", showQuota);

translate(document.documentElement);
$("result").ariaLabel = tr($("result").ariaLabel);
addEventListener("storage", ({ key }) => {  // another tab did a lookup
  if (key === "quota") spent = load(local, "quota") ?? {};
});
setInterval(showQuota, 1000);
showQuota();

navigator.serviceWorker?.register("sw.js").catch(() => {});  // without it, only the offline mode is missing

const asked = new URLSearchParams(location.search).get("user");
if (asked) {
  $("user").value = asked;
  $("lookup").requestSubmit();
} else {
  showExample();
}
