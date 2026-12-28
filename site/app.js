// Reads public GitHub data without a login, then hands it to the README's own Python (py/) to draw the cards.
import { restoreBrand, syncBrand } from "./brand.js";
import { countLookup } from "./counter.js";
import { finishTranslate, mountLanguageSwitcher, onLanguageChange, tr, translate, translateCard } from "./i18n.js";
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
const MODULES = [
  "metrics/__init__.py", "metrics/infinite_number.py", "metrics/core.py", "metrics/rank_card.py",
  "pet/__init__.py", "pet/bignum.py", "pet/stages.py", "pet/rules.py", "pet/store.py", "pet/card.py",
  "data/streak-copy.json", "data/card-themes.json", "data/pet-stages.json", "data/pet-countries.json",
  "preview.py",
];
const API = "https://api.github.com";
const DAYS_API = "https://github-contributions-api.jogruber.de/v4/";  // GitHub itself only gives daily counts to logged-in apps
const PUBLISHED = "https://raw.githubusercontent.com/wikiepeidia/wikiepeidia";  // what the README itself shows
const PET_STATE = `${PUBLISHED}/pet-output/images/pet.json`;
const REPO_PAGES = 10;
const KEEP = 10 * 60 * 1000;  // reuse an answer this long instead of spending another lookup
const HISTORY_WAIT = 60_000;  // how long to keep asking for the years of a very busy account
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

function mergeQuota(a, b) {
  const out = {};
  const pause = Math.max(Number.isFinite(a?.pause) ? a.pause : 0, Number.isFinite(b?.pause) ? b.pause : 0);
  if (pause) out.pause = pause;
  const ok = (v) => v && Number.isFinite(v.left) && Number.isFinite(v.reset);
  for (const name of Object.keys(LIMITS)) {
    const x = ok(a?.[name]) ? a[name] : null, y = ok(b?.[name]) ? b[name] : null;
    if (!x) { if (y) out[name] = y; continue; }
    if (!y) { out[name] = x; continue; }
    // Within one window the lowest remaining count is the latest; across windows keep the newer reset.
    if (Math.abs(x.reset - y.reset) < 5000) {
      out[name] = { left: Math.min(x.left, y.left), reset: Math.max(x.reset, y.reset) };
    } else {
      out[name] = x.reset >= y.reset ? x : y;
    }
  }
  return out;
}

function count(path, response) {
  const bucket = path.startsWith("search/commits") ? "commits" : path.startsWith("search/") ? "issues" : "core";
  const header = (name) => Number(response.headers.get(name));
  const left = header("x-ratelimit-remaining");
  const reset = header("x-ratelimit-reset") * 1000, blocked = response.status === 403 || response.status === 429;
  // Always merge against the latest localStorage snapshot before saving so concurrent tabs never overwrite tighter limits.
  spent = mergeQuota(spent, load(local, "quota"));
  if (blocked && (header("retry-after") || left || !reset)) {  // a block that isn't about the count
    // Kept apart from the counts, so a parallel request that did get through can't end the pause early
    spent.pause = Math.max(spent.pause ?? 0, Date.now() + (header("retry-after") || 60) * 1000);
    save(local, "quota", spent);
  }
  if (!reset) return;
  spent = mergeQuota(spent, { [bucket]: { left, reset } });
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

const rest = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// none: the status that means there's no answer, instead of an error. pauses: how long to wait before each new try, for
// dropped connections and for GitHub timing out on a busy account.
async function github(path, { none, pauses = [500, 2500] } = {}) {
  const lost = () => { throw navigator.onLine ? new Problem("Couldn't reach GitHub. Check your connection and try again.") : offline(); };
  const ask = () => fetch(`${API}/${path}`, { headers: { Accept: "application/vnd.github+json" }, signal: AbortSignal.timeout(30_000) }).catch(() => null);
  const start = Date.now();
  let response = await ask();
  for (const pause of pauses) {
    if (response?.status < 500 || !navigator.onLine || Date.now() - start > 40_000) break;
    await rest(pause);
    response = await ask();
  }
  if (!response) lost();
  count(path, response);
  if (response.ok) return response.json().catch(lost);
  if (response.status === none) return null;
  if (response.status === 404) throw new Problem("No GitHub user has that name. Check the spelling.");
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

// Every day's contributions, or null. The service asks GitHub for each year of the account, and one slow year (the
// busiest accounts have several) fails them all. It remembers the years it did get, so those accounts go year by year.
async function calendar(login, since, slow) {
  const ask = async (query = "") => {
    try {
      const response = await fetch(DAYS_API + login + query, { signal: AbortSignal.timeout(30_000) });
      if (response.ok) return (await response.json()).contributions?.map((day) => [day.date, day.count]) ?? null;
      return response.status >= 500 || response.status === 429 ? "later" : null;
    } catch (error) {
      // Too slow counts as busy, and one year's lost request is worth another; but a service that's blocked never answers
      return navigator.onLine && (query || error.name === "TimeoutError") ? "later" : null;
    }
  };
  const whole = await ask();
  if (whole !== "later") return whole;
  slow();
  const years = [], found = [], deadline = Date.now() + HISTORY_WAIT;
  for (let year = new Date().getUTCFullYear(); year >= since; year--) years.push(year);
  await Promise.all([1, 2, 3].map(async () => {  // three at a time: it allows 10 requests per 10 seconds
    for (let year = years.shift(); year; year = years.shift()) {
      let days = await ask(`?y=${year}`);
      while (days === "later" && Date.now() < deadline) {
        await rest(2000);
        days = await ask(`?y=${year}`);
      }
      found.push(days);
      if (!Array.isArray(days)) years.length = 0;  // it can't be complete any more
    }
  }));
  return found.every(Array.isArray) ? found.flat() : null;  // a missing year would break the streaks
}

// Every repository's stars. The 100 most starred take a single search, so they stand in for lists that didn't load or
// that too few requests are left for, and top up accounts with more repositories than REPO_PAGES lists.
async function stars(login, pages) {
  const list = (path) => github(path).catch(() => null);
  const some = left("core").left < Math.min(pages, REPO_PAGES) ? [null] : await Promise.all(
    Array.from({ length: Math.min(pages, REPO_PAGES) }, (_, i) => list(`users/${login}/repos?type=owner&per_page=100&page=${i + 1}`)));
  const partial = pages > REPO_PAGES || some.includes(null);
  if (partial) {
    const top = await list(`search/repositories?q=user:${login}+fork:true&sort=stars&order=desc&per_page=100`);
    if (!top) return { count: null };  // what's missing could be most of them
    some.push(top.items);
  }
  const each = new Map(some.flatMap((repos) => repos ?? []).map((repo) => [repo.id, repo.stargazers_count]));
  return { count: [...each.values()].reduce((sum, count) => sum + count, 0), partial };
}

// GitHub never says what a renamed account is called now, but it still sends its old repositories' addresses to their
// new home. Two that people often have: the one with their profile README, and their website.
async function newName(old) {
  for (const repo of [old, `${old}.github.io`]) {
    const owner = (await github(`repos/${old}/${repo}`, { none: 404 }))?.owner;
    if (owner?.type === "User" && owner.login.toLowerCase() !== old.toLowerCase()) return owner.login;
  }
  throw new Problem("No GitHub user has that name. Check the spelling.");
}

async function lookup(name, say) {
  const slow = () => busy && say(`@${name} is so busy that GitHub needs a while for all those years. Up to a minute…`);
  const history = async (login, created) => calendar(login, Number(created.slice(0, 4)), slow);
  const saved = answered(name);
  if (saved && !saved.data.days) {  // the counts are still good, so only ask for what was missing
    saved.data.days = await history(saved.data.login, saved.data.created_at);
    save(session, keyOf(name), saved);
  }
  if (saved) return saved.data;
  if (!quota().lookups) throw new Problem(OUT);

  const user = await github(`users/${name}`, { none: 404 }) ?? await github(`users/${await newName(name)}`);
  if (user.type === "Organization") throw new Problem("That's an organization. Ranks are for personal accounts.");
  const { login } = user;
  const yearAgo = new Date(Date.now() - 365 * 86_400_000).toISOString().slice(0, 10);
  const search = (query, kind = "issues", more) => github(`search/${kind}?q=${query}&per_page=1`, { none: 422, ...more });  // 422: GitHub keeps this account out of search
  const failed = (error) => ({ error });  // one search that fails doesn't cost the rest
  const daily = history(login, user.created_at);
  const [commits, prs, issues, reviews, starred] = await Promise.all([
    // GitHub's gateway turns some browsers away from this search only, with an answer the page isn't even allowed to
    // read. Waiting doesn't help, and the commits can be worked out from the daily contributions.
    search(`author:${login}`, "commits", { pauses: [0] }).catch(failed),
    search(`author:${login}+type:pr`).catch(failed),
    search(`author:${login}+type:issue`).catch(failed),
    search(`reviewed-by:${login}+type:pr+updated:>=${yearAgo}`).catch(failed),  // the README counts the past year's reviews
    stars(login, Math.ceil(user.public_repos / 100)),
  ]);
  if ([prs, issues, reviews].every((result) => result?.error)) throw prs.error;
  const days = await daily;
  const found = [commits, prs, issues, reviews];
  const counts = [...found.map((result) => result?.total_count ?? null), starred.count, user.followers];  // null: not 0, but unknown
  if (commits?.incomplete_results && !days) counts[0] = null;  // nonsense, with nothing to check it against
  const data = {
    login,
    created_at: user.created_at,
    today: new Date().toISOString().slice(0, 10),
    counts,
    commits_refused: Boolean(commits?.error && days),
    commits_partial: Boolean(commits?.incomplete_results && days),
    others_partial: [prs, issues, reviews].some((result) => result?.incomplete_results),
    hidden: found.includes(null),
    stars_partial: starred.partial,
    days,
  };
  // Kept, unless asking again could fill a hole: not when GitHub hides the account, or the history stands in for the commits
  const hole = counts.some((count, i) => count === null && found[i] !== null && !(i === 0 && days));
  if (!hole) save(session, keyOf(name), { at: Date.now(), data });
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
        const response = await fetch(`py/${name}`);
        if (!response.ok) throw new Error(`${name}: ${response.status}`);
        return response.text();
      }),
    ]);
    const { loadPyodide } = await import(`${PYODIDE}pyodide.mjs`);
    let got = 0;
    const arrived = (size) => { alive(); $("load").value = (got += size) / UNPACKED; };
    window.fetch = (url, options) => !String(url).startsWith(PYODIDE) ? plainFetch(url, options)
      : download(String(url), arrived).catch((error) => { giveUp(error); throw error; });  // Pyodide itself may stay silent about it
    const pyodide = await loadPyodide({ indexURL: PYODIDE, stdout: () => {} });
    MODULES.forEach((name, i) => {
      const slash = name.lastIndexOf("/");
      if (slash > 0) pyodide.FS.mkdirTree(name.slice(0, slash));
      pyodide.FS.writeFile(name, sources[i]);
    });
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

const NO_RANK = "Rank unknown";  // GitHub didn't give every count
let example = false;  // whether the board shows the README's owner, not somebody who was looked up
let lastShown = null;
let lastDoneTitle = null;
let lastStatus = null;
function show(result, isExample = false) {
  example = isExample;
  lastShown = { result, isExample };
  const who = `@${result.login}`;
  const texts = {
    who: example ? `For example, ${who} right now` : who, grade: result.rank ? `Rank ${result.rank}, ${result.tier}` : example ? null : NO_RANK,
    "pet-title": example || result.rank ? "The pet, if you interact with it" : "Estimate from the known stats",
    "rank-part": result.rank_part, "stats-part": result.stats_part, "level-bonus": result.level_bonus,
    "multiplier-label": result.damped ? "Total multiplier (pre-scaling)" : "Total multiplier",
    multiplier: result.total_multiplier ?? result.multiplier,
    "decay-label": (result.streak >= 2 ? "🔥 Pet streak"
      : result.decay && !/^×[01]\.0+$|^×0\./.test(result.decay) ? "Pet boost" : "Pet decay"),
    decay: result.decay, "lines-bonus": result.lines_bonus, "badges-bonus": result.badges_bonus, feed: result.feed, play: result.play, code: result.code,
  };
  ["commits", "prs", "issues", "reviews", "stars", "followers"].forEach((id, i) => { texts[`n-${id}`] = result.counts?.[i]; });
  for (const [id, text] of Object.entries(texts)) {
    const el = $(id) || (id === "multiplier-label" ? $("multiplier")?.previousElementSibling : null);
    if (el) el.textContent = tr(text ?? "–");
  }
  const card = showImage("card", result.card, example ? `${who}'s README rank card` : !result.rank ? `${who}'s README rank card: rank unknown` : `${who}'s README rank card: grade ${result.rank}, ${result.tier}`);
  const petCard = showImage("pet", result.pet, example ? `${who}'s README pet` : !result.rank ? "The README pet right now" : `The README pet after a feed from ${who}: ${result.feed}`);
  $("notes").replaceChildren(...result.notes.map((note) => Object.assign(document.createElement("li"), { textContent: tr(note) })));
  $("result").hidden = false;
  const { ladders, giants } = result;
  // Keep the activity rate in sync with the fixed label on the pet card during the count-up.
  ignite($("card"), card, { giants, cells: ["rank-part", "stats-part", "level-bonus", "badges-bonus", "multiplier", "feed", "play", "code"].map($), ladders });
  ignite($("pet"), petCard, { ladders, delay: 600 });  // once its card has faded in
  const lbHref = example ? "leaderboard/" : `leaderboard/?user=${encodeURIComponent(result.login)}`;
  if ($("more-lb")) $("more-lb").href = lbHref;
  if ($("nav-lb")) $("nav-lb").href = lbHref;
  syncBrand({ rank: result.rank ?? null, score: result.score, conquered: Boolean(result.conquered || result.tier === "Conqueror"), login: example ? null : result.login });
}

let latest = 0;

// While nobody is looked up, the board shows the README's owner: what the README's bots already published, so it
// costs none of the visitor's lookups
async function showExample() {
  const turn = latest;
  const [card, pet, state] = await Promise.all([optional(`${PUBLISHED}/metrics-output/images/metrics-activity.svg`, "text"),
    optional(`${PUBLISHED}/pet-output/images/pet.svg`, "text"), optional(PET_STATE)]);
  const notes = state?.board ? ["Owner visits pay the raw roll only (no multipliers), since the owner's GitHub activity already grows the pet."] : [];
  if (card && pet && turn === latest) {
    show({
      ...state?.board,
      rank: state?.board?.rank ?? state?.rank ?? null,
      score: state?.score ?? null,
      conquered: state?.board?.tier === "Conqueror",
      login: "wikiepeidia", card, pet, notes, ladders: {}, giants: [],
    }, true);
  }
}

function setStatus(text, { failed = false, sr = false } = {}) {
  lastStatus = { text, failed, sr };
  $("status").textContent = tr(text);
  $("status").classList.toggle("failed", failed);
  $("status").classList.toggle("sr", sr);
}

async function run(name) {
  const turn = ++latest;
  const say = (text, failed = false) => {
    if (turn !== latest) return;  // a newer lookup has taken over
    setStatus(text, { failed });
  };
  busy = true;
  showQuota();
  $("result").setAttribute("aria-busy", "true");
  say(`Reading @${name}'s public GitHub activity…`);
  try {
    const drawing = startPython().catch(() => {
      throw navigator.onLine ? new Problem("The card drawer didn't load. Check your connection and reload the page.") : offline();
    });
    drawing.catch(() => {});  // reported below; a failed lookup may get there first
    // The pet's state stays text: its XP can outgrow JavaScript's numbers, but not Python's
    const [data, state] = await Promise.all([lookup(name, say), optional(PET_STATE, "text")]);
    say("Drawing the cards. The first time downloads about 6 MB…");
    const slow = setTimeout(() => { $("load").hidden = !busy; }, 2000);  // most people never see the bar
    drawing.catch(() => {}).finally(() => clearTimeout(slow));
    const result = JSON.parse((await drawing).preview(JSON.stringify({ ...data, pet: state })));
    if (turn !== latest) return;
    if (data.login.toLowerCase() !== name.toLowerCase()) result.notes.unshift(`@${name} doesn't exist any more. GitHub sends its old links to @${result.login}.`);
    show(result);
    const saved = answered(name);
    if (!saved?.counted) countLookup();  // once per answer, however often it's shown again
    // Under both names: the address gets the new one, and reloading it shouldn't cost another lookup
    if (saved) for (const key of [name, data.login]) save(session, keyOf(key), { ...saved, counted: true });
    const done = `@${result.login}: ${result.rank ?? NO_RANK} · README rank`;
    lastDoneTitle = done;
    setStatus(done, { sr: true });  // everyone else sees the cards arrive; a screen reader has to be told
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
      $("result").setAttribute("aria-busy", "false");
    }
    showQuota();
  }
}

$("lookup").addEventListener("submit", (event) => {
  event.preventDefault();
  const name = typed();
  if (!/^[a-z\d](?:[a-z\d-]{0,38})$/i.test(name)) {
    setStatus("GitHub usernames use letters, numbers and hyphens, up to 39 characters.", { failed: true });
    $("user").focus();
    return;
  }
  run(name);
});

$("user").addEventListener("input", showQuota);

translate(document.documentElement);
mountLanguageSwitcher();
restoreBrand();
finishTranslate();
onLanguageChange(() => {
  showQuota();
  if (lastShown && !$("result").hidden) show(lastShown.result, lastShown.isExample);
  if (lastDoneTitle && !example) document.title = tr(lastDoneTitle);
  if (lastStatus) setStatus(lastStatus.text, lastStatus);
});
addEventListener("storage", ({ key }) => {  // another tab did a lookup
  if (key === "quota") {
    const stored = load(local, "quota");
    spent = stored ? mergeQuota(spent, stored) : {};
    showQuota();
  }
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
