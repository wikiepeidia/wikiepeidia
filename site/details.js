// More stats for whoever wants them, private work included, without this page ever holding a token: they run GitHub's
// own tool themselves and paste the one line it prints. That line is read here, and never sent or saved (the page's
// content policy wouldn't let it).
import { restoreBrand } from "./brand.js";
import { finishTranslate, mountLanguageSwitcher, onLanguageChange, tr, translate } from "./i18n.js";
import { ignite } from "./ignition.js";

const $ = (id) => document.getElementById(id);
const KINDS = ["commits", "pulls", "reviews", "issues"];
const CELLS = [...KINDS, "repos"].flatMap((kind) => [`${kind}-public`, `${kind}-private`]).concat("hidden", "active", "best", "merged");
const TOKEN = /gh[a-z]_\w{16}|github_pat_\w{16}/;

let lastStats = null;
let lastMsg = null;
let lastAskStatus = null;

function say(text, failed = false) {
  lastMsg = { text, failed };
  $("more-status").textContent = tr(text);
  $("more-status").classList.toggle("failed", failed);
}

/** The line the command printed, or null. It may come with the command above it, or broken up by a narrow terminal. */
function read(text) {
  let stats;
  try { stats = JSON.parse(text.replace(/[\r\n]/g, "").match(/\{"[^{}]*\}/)[0]); } catch { return null; }
  const isCount = (n) => Number.isSafeInteger(n) && n >= 0;
  const isPart = (pair) => pair.length === 2 && pair.every(isCount) && pair[0] <= pair[1];
  try {
    const [most, day] = stats.best;
    return KINDS.concat("repos").every((kind) => isPart([...stats[kind]].reverse())) && isPart(stats.merged) && isPart(stats.active)
      && isCount(stats.hidden) && typeof stats.capped === "boolean" && isCount(most) && /^\d{4}-\d\d-\d\d$/.test(day) && !Number.isNaN(Date.parse(day)) && /^[\w-]+$/.test(stats.login ?? "") ? stats : null;
  } catch { return null; }  // something is missing
}

// The table is there from the start, so people see what they'll get and nothing moves when the numbers arrive
function clear() {
  lastStats = null;
  $("more-result").classList.add("empty");
  $("more-login").textContent = tr("Your stats show up here");
  for (const id of CELLS) $(`more-${id}`).textContent = "–";
  for (const id of ["unknown", "scope", "capped"]) $(`more-${id}`).hidden = true;
}

function show(stats) {
  lastStats = stats;
  const locale = document.documentElement.lang, number = (n) => n.toLocaleString(locale);
  const anyPrivate = KINDS.some((kind) => stats[kind][1]);
  const [most, day] = stats.best;
  const texts = {
    login: `@${stats.login}`, hidden: number(stats.hidden),
    "repos-public": number(stats.repos[0] - stats.repos[1]), "repos-private": number(stats.repos[1]),
    merged: stats.merged.map(number).join(" / "), active: stats.active.map(number).join(" / "),
    best: `${number(most)} · ${new Date(day).toLocaleDateString(locale, { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" })}`,
  };
  for (const kind of KINDS) {
    const [all, hidden] = stats[kind];
    texts[`${kind}-public`] = number(all - hidden);
    texts[`${kind}-private`] = anyPrivate ? number(hidden) : "–";  // 0 would claim something gh may not know
  }
  for (const [id, text] of Object.entries(texts)) $(`more-${id}`).textContent = text;
  $("more-unknown").hidden = !stats.hidden;
  $("more-scope").hidden = anyPrivate;
  $("more-capped").hidden = !stats.capped;
  $("more-result").classList.remove("empty");
  const cells = CELLS.filter((id) => id !== "best").map((id) => $(`more-${id}`));  // a date doesn't roll
  ignite($("more-result"), null, { cells, ladders: {} });
}

translate(document.documentElement);
mountLanguageSwitcher();
restoreBrand();
finishTranslate();
clear();
onLanguageChange(() => {
  if (lastStats) show(lastStats);
  else clear();
  if (lastMsg) say(lastMsg.text, lastMsg.failed);
  if (lastAskStatus) $("ask-status").textContent = tr(lastAskStatus);
});
navigator.serviceWorker?.register("sw.js").catch(() => {});  // opens this page offline too

$("more-line").addEventListener("input", ({ target }) => {
  if (!TOKEN.test(target.value)) return;
  target.value = "";
  say("That has a GitHub token in it, so this page threw it away. Never paste a token into a website. Delete that one on GitHub to be safe.", true);
});

$("more-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const stats = read($("more-line").value);
  if (stats) {
    show(stats);
    say("Done. Only you can see these numbers.");
    $("more-login").scrollIntoView({ block: "nearest" });  // on a phone they're below the button
  } else {
    clear();
    say("That isn't what the command prints. Copy its whole last line and paste it again.", true);
    $("more-line").focus();
  }
});

for (const link of document.querySelectorAll("[data-ask]")) {
  link.addEventListener("click", async (event) => {
    event.preventDefault();
    const question = tr("Is this command safe to run? Explain what it reads, whether it can change anything, and whether it sends my data anywhere except GitHub.");
    let copied = "Copied. Paste it into the chat.";
    // Copied first: a page that has lost the focus to a new tab isn't allowed to
    try { await navigator.clipboard.writeText(`${question}\n\n${$("more-command").textContent}`); } catch {
      copied = "Your browser blocked copying. Copy the command below and paste it into the chat.";
    }
    lastAskStatus = copied;
    $("ask-status").textContent = tr(copied);
    open(link.href, "_blank", "noopener");
  });
}

$("more-copy").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText($("more-command").textContent);
    $("more-copy").textContent = tr("Copied");
    setTimeout(() => { $("more-copy").textContent = tr("Copy"); }, 2000);
  } catch {
    getSelection().selectAllChildren($("more-command"));  // copying is blocked: Ctrl+C does it
  }
});

$("more-form").querySelector("button").disabled = false;  // before this, a click would send the form and reload the page
