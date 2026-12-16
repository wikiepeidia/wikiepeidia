// More stats for whoever wants them, private work included, without this page ever holding a token: they run GitHub's
// own tool themselves and paste the one line it prints. That line is read here, and never sent or saved (the page's
// content policy wouldn't let it).
import { tr, translate } from "./i18n.js";
import { ignite } from "./ignition.js";

const $ = (id) => document.getElementById(id);
const KINDS = ["commits", "pulls", "reviews", "issues"];
const TOKEN = /gh[a-z]_\w{16}|github_pat_\w{16}/;

function say(text, failed = false) {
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

function show(stats) {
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
  $("more-hidden").parentElement.hidden = !stats.hidden;
  $("more-scope").hidden = anyPrivate;
  $("more-capped").hidden = !stats.capped;
  $("more-result").hidden = false;
  const cells = Object.keys(texts).filter((id) => id !== "login" && id !== "best").map((id) => $(`more-${id}`));  // a date doesn't roll
  ignite($("more-result"), null, { cells, ladders: {} });
}

translate(document.documentElement);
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
  } else {
    $("more-result").hidden = true;
    say("That isn't what the command prints. Copy its whole last line and paste it again.", true);
    $("more-line").focus();
  }
});

$("more-copy").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText($("more-command").textContent);
    $("more-copy").textContent = tr("Copied");
    setTimeout(() => { $("more-copy").textContent = tr("Copy"); }, 2000);
  } catch {
    getSelection().selectAllChildren($("more-command"));  // copying is blocked: Ctrl+C does it
  }
});
