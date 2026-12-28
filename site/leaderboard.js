// Dedicated pet leaderboard page: Latest 1,000 visits (with Latest 3 visitors spotlight) and Top 1,000 Highest XP visits (Hall of Fame).
// Fetches only pet-leaderboard.json (zero GitHub API calls and zero Pyodide download).
import { readSavedBrand, restoreBrand, syncBrand } from "./brand.js";
import { finishTranslate, mountLanguageSwitcher, onLanguageChange, tr, translate } from "./i18n.js";

const PUBLISHED = "https://raw.githubusercontent.com/wikiepeidia/wikiepeidia";
const PET_LEADERBOARD = `${PUBLISHED}/pet-output/images/pet-leaderboard.json`;
const PAGE_SIZE = 50;
const RANK_ORDER = ["S", "A+", "A", "A-", "B+", "B", "B-", "C+", "C"];
const VALID_RANKS = new Set(RANK_ORDER);
const SVG_NS = "http://www.w3.org/2000/svg";
// Feeding your code (`pet: code`) is classified as Fed alongside `pet: feed` (its 🍝 treat still marks it as code).
const ACTION_LABELS = { feed: "Fed", play: "Played", code: "Fed" };
const CRIT_META = [
  [240905, "ultra", "🌌", "Secret Ultra Lucky"],
  [1000,   "mythic", "🌈", "Mythic Jackpot"],
  [50,     "mega", "💥", "Mega Crit"],
  [5,      "lucky", "⚡", "Lucky Crit"],
];

function critInfo(mult) {
  const value = Number(mult);
  if (!Number.isFinite(value) || value < 5) return null;
  for (const [minMult, tier, icon, label] of CRIT_META) {
    if (value >= minMult) return { tier, icon, label, mult: Math.floor(value) };
  }
  return null;
}

function makeCritBadge(crit) {
  const info = critInfo(crit);
  if (!info) return null;
  const tag = document.createElement("span");
  tag.className = `lb-crit-tag lb-crit-${info.tier}`;
  tag.title = tr(info.label);
  tag.textContent = `${info.icon} ${tr(`×${info.mult.toLocaleString("en-US")}`)}`;
  return tag;
}

const $ = (id) => document.getElementById(id);

let recentVisits = [];
let topVisits = [];
let view = "recent";
let sortBy = "recent";
let rankFilter = "";
let page = 1;
let lastUpdated = null;
let lastEmpty = null;
let query = "";
let activeLogin = "";
let renderedRanksKey = null;

function parseBig(text) {
  const raw = String(text ?? "0").trim();
  if (!raw || raw === "0") return { e: -1n, m: 0, exact: 0n };
  const sci = /^([1-9](?:\.[0-9]+)?)[eE]\+?([0-9]+)$/.exec(raw);
  if (sci) {
    try { return { e: BigInt(sci[2]), m: Number(sci[1]), exact: null }; } catch { return { e: -1n, m: 0, exact: 0n }; }
  }
  try {
    const exact = BigInt(raw);
    if (exact <= 0n) return { e: -1n, m: 0, exact: 0n };
    return { e: BigInt(raw.length - 1), m: Number(`${raw[0]}.${raw.slice(1, 16)}`), exact };
  } catch {
    return { e: -1n, m: 0, exact: 0n };
  }
}

function formatDate(ts) {
  if (typeof ts !== "number" || !Number.isFinite(ts) || ts < 946_684_800 || ts > 253_402_300_799) return "–";
  const d = new Date(ts * 1000);
  if (Number.isNaN(d.getTime())) return "–";
  const dd = String(d.getUTCDate()).padStart(2, "0");
  const mm = String(d.getUTCMonth() + 1).padStart(2, "0");
  return `${dd}/${mm}/${d.getUTCFullYear()}`;
}

function formatIsoDate(iso) {
  if (!iso || typeof iso !== "string") return "–";
  const ms = Date.parse(iso);
  return Number.isNaN(ms) ? "–" : formatDate(Math.floor(ms / 1000));
}

function gradeClass(rank) {
  return VALID_RANKS.has(rank) ? `rank-${rank.replace("+", "p").replace("-", "m")}` : "";
}

function rankProfileUrl(login) {
  return `../?user=${encodeURIComponent(login)}`;
}

function actionLabel(action) {
  return tr(ACTION_LABELS[action] ?? "Fed");
}

function isPositiveBig(v) {
  return v !== null && v.e >= 0n;
}

function compareBigDesc(a, b) {
  if (a.e !== b.e) return a.e > b.e ? -1 : 1;
  if (a.exact !== null && b.exact !== null) return a.exact === b.exact ? 0 : a.exact > b.exact ? -1 : 1;
  return a.m === b.m ? 0 : a.m > b.m ? -1 : 1;
}

function comparePureDesc(a, b) {
  if (a === null && b === null) return 0;
  if (a === null) return 1;
  if (b === null) return -1;
  return compareBigDesc(a, b);
}

function normalizeVisit(item, idx) {
  const action = typeof item.action === "string" && item.action in ACTION_LABELS ? item.action : "feed";
  const when = typeof item.when === "number" && Number.isFinite(item.when) ? item.when : 0;
  const crit = Number.isInteger(item.crit) && item.crit > 1 ? item.crit : 1;
  const xp = parseBig(item.xp);
  const xpText = String(item.xp_text ?? item.xp ?? "0");
  const hasPure = item.pure_xp !== undefined && item.pure_xp !== null && String(item.pure_xp).trim() !== "";
  const pureXp = hasPure ? parseBig(item.pure_xp) : null;
  const pureText = hasPure ? String(item.pure_xp_text ?? item.pure_xp) : null;
  return {
    place: idx + 1,
    login: item.login.trim(),
    action,
    when,
    rank: typeof item.rank === "string" && VALID_RANKS.has(item.rank) ? item.rank : null,
    xp,
    xp_text: xpText,
    pure_xp: pureXp,
    pure_xp_text: pureText,
    treat: typeof item.treat === "string" ? item.treat : "",
    crit,
  };
}

// Geometric SVG emblems for Hall of Fame medals (#1 crown, #2 diamond, #3 chevron) and Latest clock icon
function makeMedalIcon(place) {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("width", "14");
  svg.setAttribute("height", "14");
  svg.setAttribute("viewBox", "0 0 14 14");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("class", `medal-${place}`);
  const path = document.createElementNS(SVG_NS, "path");
  path.setAttribute("fill", "none");
  path.setAttribute("stroke", "currentColor");
  path.setAttribute("stroke-width", "1.75");
  path.setAttribute("stroke-linejoin", "miter");
  if (place === 1) {
    path.setAttribute("d", "M1.5 11.5h11v-7l-3 2.5L7 2.5 4.5 7l-3-2.5z");
    path.setAttribute("fill", "currentColor");
    path.setAttribute("fill-opacity", ".2");
  } else if (place === 2) {
    path.setAttribute("d", "M7 1.5l5.5 5.5L7 12.5 1.5 7z");
  } else {
    path.setAttribute("d", "M2 10.5L7 3l5 7.5z");
  }
  svg.append(path);
  return svg;
}

function makeClockIcon() {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("width", "14");
  svg.setAttribute("height", "14");
  svg.setAttribute("viewBox", "0 0 16 16");
  svg.setAttribute("fill", "none");
  svg.setAttribute("stroke", "currentColor");
  svg.setAttribute("stroke-width", "1.75");
  svg.setAttribute("stroke-linecap", "square");
  svg.setAttribute("aria-hidden", "true");
  const circle = document.createElementNS(SVG_NS, "circle");
  circle.setAttribute("cx", "8");
  circle.setAttribute("cy", "8");
  circle.setAttribute("r", "6");
  const hands = document.createElementNS(SVG_NS, "path");
  hands.setAttribute("d", "M8 4.8V8l2.5 1.6");
  svg.append(circle, hands);
  return svg;
}

function currentSource() {
  return view === "top" ? topVisits : recentVisits;
}

function defaultSortFor(tab) {
  return tab === "top" ? "pure" : "recent";
}

function visibleRows() {
  const source = currentSource();
  const needle = query.trim().replace(/^@/, "").toLowerCase();
  let rows = source;
  if (rankFilter) rows = rows.filter((row) => row.rank === rankFilter);
  if (needle) rows = rows.filter((row) => row.login.toLowerCase().includes(needle));
  if (sortBy === defaultSortFor(view)) return rows;
  return [...rows].sort((a, b) => {
    if (sortBy === "pure") {
      return comparePureDesc(a.pure_xp, b.pure_xp) || compareBigDesc(a.xp, b.xp) || (a.when - b.when) || a.place - b.place;
    }
    if (sortBy === "xp") {
      return compareBigDesc(a.xp, b.xp) || comparePureDesc(a.pure_xp, b.pure_xp) || (a.when - b.when) || a.place - b.place;
    }
    if (sortBy === "oldest") {
      return (a.when - b.when) || comparePureDesc(a.pure_xp, b.pure_xp) || a.place - b.place;
    }
    return (b.when - a.when) || comparePureDesc(a.pure_xp, b.pure_xp) || a.place - b.place;
  });
}

function latestDistinct(rows, count) {
  const seen = new Set();
  const out = [];
  for (const row of rows) {
    const key = row.login.toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    out.push(row);
    if (out.length === count) break;
  }
  return out;
}

function renderSpotlight() {
  const host = $("lb-podium");
  if (!host) return;
  const source = currentSource();
  const isDefaultOrder = sortBy === defaultSortFor(view);
  const show = !query.trim() && !rankFilter && isDefaultOrder && source.length > 0;
  host.hidden = !show;
  if (!show) return;

  const isTop = view === "top";
  const featured = isTop ? source.slice(0, 3) : latestDistinct(source, 3);

  const head = document.createElement("div");
  head.className = "lb-spotlight-head";
  const title = document.createElement("span");
  title.className = "lb-spotlight-title";
  title.append(isTop ? makeMedalIcon(1) : makeClockIcon(), document.createTextNode(tr(isTop ? "Hall of Fame · Top 3" : "Latest 3 visitors")));
  const note = document.createElement("span");
  note.className = "lb-spotlight-note";
  note.textContent = tr(isTop ? "Ranked by Pure XP" : "Newest first");
  head.append(title, note);

  const grid = document.createElement("div");
  grid.className = "lb-podium";
  featured.forEach((row, idx) => {
    const place = idx + 1;
    const card = document.createElement("article");
    const cInfo = critInfo(row.crit);
    card.className = `lb-pod lb-pod-${place}${cInfo ? ` lb-pod-crit lb-crit-${cInfo.tier}` : ""}`;
    if (activeLogin && row.login.toLowerCase() === activeLogin) card.classList.add("lb-you");

    const top = document.createElement("div");
    top.className = "lb-pod-top";
    const slot = document.createElement("span");
    slot.className = "lb-pod-medal";
    if (isTop) {
      slot.append(makeMedalIcon(place), document.createTextNode(`#0${place}`));
    } else if (place === 1) {
      const tag = document.createElement("span");
      tag.className = "lb-latest-tag";
      tag.textContent = tr("Latest");
      slot.append(tag, document.createTextNode("#01"));
    } else {
      slot.textContent = `#0${place}`;
    }
    top.append(slot);
    if (row.rank) {
      const badge = document.createElement("span");
      badge.className = `lb-badge ${gradeClass(row.rank)}`;
      badge.textContent = row.rank;
      top.append(badge);
    }

    const who = document.createElement("div");
    who.className = "lb-pod-who";
    const avatarWrap = document.createElement("span");
    avatarWrap.className = `lb-avatar ${gradeClass(row.rank)}`;
    avatarWrap.setAttribute("aria-hidden", "true");
    const fallback = document.createElement("span");
    fallback.className = "lb-avatar-fallback";
    fallback.textContent = row.login[0].toUpperCase();
    const img = document.createElement("img");
    img.src = `https://github.com/${encodeURIComponent(row.login)}.png?size=96`;
    img.alt = "";
    img.width = 36;
    img.height = 36;
    img.loading = "lazy";
    img.decoding = "async";
    img.addEventListener("error", () => { img.remove(); });
    avatarWrap.append(fallback, img);

    const link = document.createElement("a");
    link.href = rankProfileUrl(row.login);
    link.textContent = `@${row.login}`;
    link.title = `@${row.login}`;
    link.className = row.rank ? `lb-pod-name lb-user-link ${gradeClass(row.rank)}` : "lb-pod-name";
    who.append(avatarWrap, link);

    const xp = document.createElement("p");
    xp.className = cInfo ? `lb-pod-xp lb-crit-${cInfo.tier}` : "lb-pod-xp";
    const prefix = row.treat ? `${row.treat} ` : "";
    const podPrimary = row.pure_xp_text ?? row.xp_text;
    xp.append(document.createTextNode(`${prefix}${tr(`+${podPrimary} XP`)}`));
    const critBadge = makeCritBadge(row.crit);
    if (critBadge) xp.append(document.createTextNode(" "), critBadge);

    const meta = document.createElement("p");
    meta.className = "lb-pod-meta small";
    const boostedNote = row.pure_xp === null
      ? ` · ${tr("Legacy Pet XP")}`
      : (compareBigDesc(row.xp, row.pure_xp) !== 0 ? ` · ${tr(`Pet got +${row.xp_text} XP`)}` : "");
    meta.textContent = `${actionLabel(row.action)} · ${formatDate(row.when)}${boostedNote}`;

    card.append(top, who, xp, meta);
    grid.append(card);
  });
  host.replaceChildren(head, grid);
}

function renderRankPills() {
  const host = $("lb-ranks");
  if (!host) return;
  const source = currentSource();
  const present = RANK_ORDER.filter((rank) => source.some((row) => row.rank === rank));
  if (rankFilter && !present.includes(rankFilter)) rankFilter = "";
  // Show the rank filter whenever at least one named grade can isolate a subset (including one named grade + unranked visits).
  const show = present.length > 0 && source.some((row) => row.rank !== present[0]);
  host.hidden = !show;
  if (!show) return;

  const key = present.join(",");
  if (key !== renderedRanksKey) {
    renderedRanksKey = key;
    const frag = document.createDocumentFragment();
    const makePill = (label, value, extraCls = "") => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `lb-pill ${extraCls}`.trim();
      btn.dataset.rank = value;
      btn.setAttribute("aria-pressed", String(rankFilter === value));
      btn.textContent = label;
      btn.addEventListener("click", () => {
        rankFilter = rankFilter === value ? "" : value;
        page = 1;
        renderAll();
      });
      return btn;
    };
    frag.append(makePill(tr("All ranks"), ""));
    for (const rank of present) {
      frag.append(makePill(rank, rank, gradeClass(rank)));
    }
    host.replaceChildren(frag);
  } else {
    // Keep existing buttons mounted so keyboard focus never drops when toggling a filter with Space/Enter.
    for (const btn of host.querySelectorAll("button.lb-pill")) {
      btn.setAttribute("aria-pressed", String(rankFilter === (btn.dataset.rank ?? "")));
    }
  }
}

function makePlaceCell(place, showMedals) {
  const posTd = document.createElement("td");
  posTd.className = "lb-pos";
  const wrap = document.createElement("span");
  wrap.className = "lb-pos-inner";
  if (showMedals && place <= 3) wrap.append(makeMedalIcon(place));
  const num = document.createElement("span");
  num.textContent = place <= 9 ? `#0${place}` : `#${place}`;
  wrap.append(num);
  posTd.append(wrap);
  return posTd;
}

function makeUserCell(login, rank) {
  const userTh = document.createElement("th");
  userTh.scope = "row";
  userTh.className = "lb-user";
  const link = document.createElement("a");
  link.href = rankProfileUrl(login);
  link.textContent = `@${login}`;
  link.title = `@${login}`;
  if (rank) link.className = `lb-user-link ${gradeClass(rank)}`;
  userTh.append(link);
  return userTh;
}

function makeRankCell(rank) {
  const rankTd = document.createElement("td");
  rankTd.className = "lb-rank";
  if (rank) {
    const badge = document.createElement("span");
    badge.className = `lb-badge ${gradeClass(rank)}`;
    badge.textContent = rank;
    rankTd.append(badge);
  } else {
    rankTd.textContent = "–";
  }
  return rankTd;
}

function renderTable() {
  const xpHead = $("lb-th-xp");
  if (xpHead) xpHead.textContent = tr(sortBy === "xp" ? "Visit XP" : "Pure XP");  // heading follows the metric shown
  const rows = visibleRows();
  const pages = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  if (page > pages) page = pages;
  const start = (page - 1) * PAGE_SIZE;
  const slice = rows.slice(start, start + PAGE_SIZE);

  const summary = $("lb-summary");
  if (rows.length === 0) {
    summary.textContent = tr("No matching visits.");
  } else if (rows.length <= PAGE_SIZE && !query.trim() && !rankFilter) {
    summary.textContent = tr(rows.length === 1 ? "1 visit" : `${rows.length.toLocaleString("en-US")} visits`);
  } else {
    summary.textContent = tr(`Showing ${(start + 1).toLocaleString("en-US")}–${(start + slice.length).toLocaleString("en-US")} of ${rows.length.toLocaleString("en-US")} visits`);
  }

  const tbody = $("lb-body");
  if (!slice.length) {
    const trEl = document.createElement("tr");
    trEl.className = "empty";
    const td = document.createElement("td");
    td.colSpan = 6;
    td.textContent = tr("No matching visits.");
    trEl.append(td);
    tbody.replaceChildren(trEl);
  } else {
    const showMedals = view === "top" && sortBy === "pure";
    const frag = document.createDocumentFragment();
    slice.forEach((row, offset) => {
      const trEl = document.createElement("tr");
      if (activeLogin && row.login.toLowerCase() === activeLogin) trEl.classList.add("lb-you");
      const rowCrit = critInfo(row.crit);
      if (rowCrit?.tier === "ultra") trEl.classList.add("lb-row-ultra");

      const displayPlace = sortBy === defaultSortFor(view) ? row.place : start + offset + 1;
      const posTd = makePlaceCell(displayPlace, showMedals);
      const userTh = makeUserCell(row.login, row.rank);
      const rankTd = makeRankCell(row.rank);

      const xpTd = document.createElement("td");
      xpTd.className = rowCrit ? `lb-xp lb-crit-${rowCrit.tier}` : "lb-xp";
      const prefix = row.treat ? `${row.treat} ` : "";
      const hasPure = row.pure_xp !== null;
      const primaryText = (sortBy === "xp" || !hasPure) ? row.xp_text : row.pure_xp_text;
      xpTd.append(document.createTextNode(`${prefix}${tr(`+${primaryText} XP`)}`));
      const rowCritBadge = makeCritBadge(row.crit);
      if (rowCritBadge) xpTd.append(document.createTextNode(" "), rowCritBadge);
      if (!hasPure) {
        const sub = document.createElement("span");
        sub.className = "lb-xp-sub";
        sub.textContent = tr("Legacy Pet XP");
        xpTd.append(sub);
      } else if (compareBigDesc(row.xp, row.pure_xp) !== 0) {
        const sub = document.createElement("span");
        sub.className = "lb-xp-sub";
        sub.textContent = sortBy === "xp" ? tr(`Pure +${row.pure_xp_text} XP`) : tr(`Pet got +${row.xp_text} XP`);
        xpTd.append(sub);
      }

      const actionTd = document.createElement("td");
      actionTd.className = "lb-action";
      const pill = document.createElement("span");
      pill.className = `lb-act lb-act-${row.action}`;
      pill.textContent = actionLabel(row.action);
      actionTd.append(pill);

      const dateTd = document.createElement("td");
      dateTd.className = "lb-date";
      dateTd.textContent = formatDate(row.when);

      trEl.append(posTd, userTh, rankTd, xpTd, actionTd, dateTd);
      frag.append(trEl);
    });
    tbody.replaceChildren(frag);
  }

  const pager = $("lb-pager");
  pager.hidden = pages <= 1;
  $("lb-page").textContent = tr(`Page ${page} of ${pages}`);
  $("lb-prev").disabled = page <= 1;
  $("lb-next").disabled = page >= pages;
}

function renderAll() {
  if (!recentVisits.length && !topVisits.length) return;
  const isTop = view === "top";
  $("lb-toolbar").hidden = false;
  $("lb-scroll").hidden = false;
  $("lb-empty").hidden = true;
  $("lb-tab-recent").setAttribute("aria-selected", String(!isTop));
  $("lb-tab-top").setAttribute("aria-selected", String(isTop));
  if ($("lb-sort")) $("lb-sort").value = sortBy;

  renderRankPills();
  renderSpotlight();
  renderTable();
}

function jumpToActive() {
  if (!activeLogin || query.trim() || rankFilter) return;
  const rows = visibleRows();
  const idx = rows.findIndex((row) => row.login.toLowerCase() === activeLogin);
  if (idx >= 0) page = Math.floor(idx / PAGE_SIZE) + 1;
}

function showEmpty(message, failed = false) {
  lastEmpty = { message, failed };
  $("lb-summary").textContent = "";
  $("lb-summary").classList.toggle("failed", failed);
  $("lb-empty-text").textContent = tr(message);
  $("lb-empty-text").classList.toggle("failed", failed);
  $("lb-empty").hidden = false;
  $("lb-scroll").hidden = true;
  $("lb-toolbar").hidden = true;
  $("lb-podium").hidden = true;
  $("lb-pager").hidden = true;
}

function switchTab(next) {
  if (view === next) return;
  view = next;
  sortBy = defaultSortFor(next);
  page = 1;
  jumpToActive();
  renderAll();
  $("lb-scroll")?.scrollTo({ top: 0 });
}

async function boot() {
  translate(document.documentElement);
  document.title = tr(document.title);
  mountLanguageSwitcher();
  restoreBrand();
  finishTranslate();
  onLanguageChange(() => {
    if (recentVisits.length || topVisits.length) {
      $("lb-stat-count").textContent = tr(recentVisits.length.toLocaleString("en-US"));
      $("lb-stat-top").textContent = topVisits[0]?.pure_xp_text ? tr(`+${topVisits[0].pure_xp_text} XP`) : "–";
      $("lb-stat-updated").textContent = formatIsoDate(lastUpdated);
      renderAll();
    } else if (lastEmpty) {
      showEmpty(lastEmpty.message, lastEmpty.failed);
    }
  });
  const search = $("lb-search");
  if (search) {
    search.addEventListener("input", () => {
      query = search.value;
      page = 1;
      renderAll();
    });
  }
  const sort = $("lb-sort");
  if (sort) {
    sort.addEventListener("change", () => {
      sortBy = sort.value;
      page = 1;
      jumpToActive();
      renderAll();
    });
  }
  $("lb-tab-recent")?.addEventListener("click", () => switchTab("recent"));
  $("lb-tab-top")?.addEventListener("click", () => switchTab("top"));
  $("lb-prev")?.addEventListener("click", () => {
    if (page > 1) {
      page -= 1;
      renderAll();
      $("lb-scroll")?.scrollTo({ top: 0 });
    }
  });
  $("lb-next")?.addEventListener("click", () => {
    const pages = Math.max(1, Math.ceil(visibleRows().length / PAGE_SIZE));
    if (page < pages) {
      page += 1;
      renderAll();
      $("lb-scroll")?.scrollTo({ top: 0 });
    }
  });

  const params = new URLSearchParams(location.search);
  activeLogin = (params.get("user") || "").trim().replace(/^@/, "").toLowerCase();
  if (params.get("view") === "top" || location.hash === "#top-visits") {
    view = "top";
    sortBy = "pure";
  }

  try {
    const response = await fetch(PET_LEADERBOARD, { signal: AbortSignal.timeout(30_000) });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const payload = await response.json();

    const rawRecent = Array.isArray(payload?.recent_visits) ? payload.recent_visits : null;
    const rawTop = Array.isArray(payload?.top_visits) ? payload.top_visits : null;
    const rawEntries = Array.isArray(payload?.entries) ? payload.entries : [];

    const isPureTopEligible = (row) => (
      isPositiveBig(row.xp) && row.pure_xp !== null && isPositiveBig(row.pure_xp) && !(row.action === "code" && row.treat && row.treat !== "🍝")
    );
    const normalizedRawTop = (rawTop ?? [])
      .filter((item) => item && typeof item.login === "string" && item.login.trim())
      .map(normalizeVisit);
    topVisits = normalizedRawTop
      .filter(isPureTopEligible)
      .map((row, idx) => ({ ...row, place: idx + 1 }));

    if (rawRecent !== null) {
      recentVisits = rawRecent
        .filter((item) => item && typeof item.login === "string" && item.login.trim())
        .map(normalizeVisit);
    } else if (rawEntries.length) {
      // Smooth fallback for v1 pet-leaderboard.json snapshots published before recent_visits existed
      recentVisits = rawEntries
        .filter((item) => item && typeof item.login === "string" && item.login.trim())
        .map((item) => ({
          login: item.login,
          action: "feed",
          when: typeof item.last_visit === "number" ? item.last_visit : 0,
          rank: item.rank,
          xp: item.best_xp ?? item.total_xp ?? "0",
          xp_text: item.best_xp_text ?? item.total_xp_text ?? item.total_xp ?? "0",
          treat: "",
        }))
        .sort((a, b) => (b.when - a.when) || compareBigDesc(parseBig(a.xp), parseBig(b.xp)))
        .map(normalizeVisit);
    } else {
      recentVisits = [...normalizedRawTop]
        .sort((a, b) => (b.when - a.when) || compareBigDesc(a.xp, b.xp))
        .map((row, idx) => ({ ...row, place: idx + 1 }));
    }

    // Only synthesize topVisits from recentVisits for v1 payloads that omitted `top_visits`;
    // an explicit `top_visits: []` from the server is authoritative (e.g. only fallback snacks or 0-XP visits so far).
    if (rawTop === null && recentVisits.length) {
      topVisits = recentVisits
        .filter(isPureTopEligible)
        .sort((a, b) => comparePureDesc(a.pure_xp, b.pure_xp) || compareBigDesc(a.xp, b.xp) || (a.when - b.when))
        .map((row, idx) => ({ ...row, place: idx + 1 }));
    }

    if (!recentVisits.length && !topVisits.length) {
      showEmpty("No visits yet. Feed the pet on GitHub to claim #1!");
      return;
    }

    lastEmpty = null;
    lastUpdated = payload?.updated ?? null;
    $("lb-stat-count").textContent = tr(recentVisits.length.toLocaleString("en-US"));
    $("lb-stat-top").textContent = topVisits[0]?.pure_xp_text ? tr(`+${topVisits[0].pure_xp_text} XP`) : "–";
    $("lb-stat-updated").textContent = formatIsoDate(lastUpdated);
    $("lb-stats").hidden = false;

    jumpToActive();
    renderAll();

    // Sync the dynamic logo/favicon to the highlighted ?user= (if ranked), preserving exact needle from index.html.
    const savedBrand = readSavedBrand();
    if (activeLogin) {
      const matched = [...recentVisits, ...topVisits].find((r) => r.login.toLowerCase() === activeLogin && r.rank);
      // A brand saved by this exact user's live lookup keeps its fresh rank & needle; visit history (possibly an older
      // grade) is only a fallback for someone else's or no saved brand.
      if (matched && savedBrand?.login !== activeLogin) syncBrand({ rank: matched.rank }, { persist: false });
    } else if (!savedBrand && topVisits[0]?.rank) {
      syncBrand({ rank: topVisits[0].rank }, { persist: false });
    }

    const hit = $("lb-body")?.querySelector("tr.lb-you");
    if (hit) hit.scrollIntoView({ block: "nearest" });
  } catch {
    showEmpty("Couldn't load the leaderboard right now. Try again in a minute.", true);
  }
}

boot();
if (navigator.serviceWorker && location.protocol === "https:") {
  navigator.serviceWorker.register("../sw.js").catch(() => {});
}
