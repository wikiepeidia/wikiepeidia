// Dedicated pet leaderboard page: ruled Top 3 honor strip, sortable/filterable 1,000-visitor ledger, and static Top 10 visits tab.
// Fetches only pet-leaderboard.json (no GitHub API calls and no Pyodide download).
import { tr, translate } from "./i18n.js";

const PUBLISHED = "https://raw.githubusercontent.com/wikiepeidia/wikiepeidia";
const PET_LEADERBOARD = `${PUBLISHED}/pet-output/images/pet-leaderboard.json`;
const PAGE_SIZE = 50;
const RANK_ORDER = ["S", "A+", "A", "A-", "B+", "B", "B-", "C+", "C"];
const VALID_RANKS = new Set(RANK_ORDER);
const SVG_NS = "http://www.w3.org/2000/svg";

const $ = (id) => document.getElementById(id);

let allRows = [];
let topVisits = [];
let view = "visitors";
let sortBy = "total";
let rankFilter = "";
let page = 1;
let query = "";
let activeLogin = "";
let renderedRanksKey = null;

function parseBig(text) {
  try {
    return BigInt(String(text ?? "0").trim() || "0");
  } catch {
    return 0n;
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

// Consistent geometric SVG emblem for #1 (crown), #2 (diamond), #3 (chevron) — replaces emoji chrome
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

function makePlaceCell(place) {
  const posTd = document.createElement("td");
  posTd.className = "lb-pos";
  const wrap = document.createElement("span");
  wrap.className = "lb-pos-inner";
  if (place <= 3) wrap.append(makeMedalIcon(place));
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
  if (VALID_RANKS.has(rank)) {
    link.className = `lb-user-link ${gradeClass(rank)}`;
  }
  userTh.append(link);
  return userTh;
}

function makeRankCell(rank) {
  const rankTd = document.createElement("td");
  rankTd.className = "lb-rank";
  if (VALID_RANKS.has(rank)) {
    const badge = document.createElement("span");
    badge.className = `lb-badge ${gradeClass(rank)}`;
    badge.textContent = rank;
    rankTd.append(badge);
  } else {
    rankTd.textContent = "–";
  }
  return rankTd;
}

function compareBigDesc(a, b) {
  return a === b ? 0 : a > b ? -1 : 1;
}

function visibleRows() {
  const needle = query.trim().replace(/^@/, "").toLowerCase();
  let rows = allRows;
  if (rankFilter) rows = rows.filter((row) => row.rank === rankFilter);
  if (needle) rows = rows.filter((row) => row.login.toLowerCase().includes(needle));
  if (sortBy === "total") return rows;
  return [...rows].sort((a, b) => {
    if (sortBy === "best") {
      return compareBigDesc(a.best_xp, b.best_xp) || compareBigDesc(a.total_xp, b.total_xp) || a.place - b.place;
    }
    if (sortBy === "visits") {
      return (b.visits - a.visits) || compareBigDesc(a.total_xp, b.total_xp) || a.place - b.place;
    }
    if (sortBy === "recent") {
      return ((b.last_visit ?? 0) - (a.last_visit ?? 0)) || compareBigDesc(a.total_xp, b.total_xp) || a.place - b.place;
    }
    return a.place - b.place;
  });
}

function renderPodium() {
  const host = $("lb-podium");
  if (!host) return;
  const show = view === "visitors" && !query.trim() && !rankFilter && sortBy === "total" && allRows.length > 0;
  host.hidden = !show;
  if (!show) return;

  const frag = document.createDocumentFragment();
  allRows.slice(0, 3).forEach((row, idx) => {
    const place = idx + 1;
    const card = document.createElement("article");
    card.className = `lb-pod lb-pod-${place}`;
    if (activeLogin && row.login.toLowerCase() === activeLogin) card.classList.add("lb-you");

    const top = document.createElement("div");
    top.className = "lb-pod-top";
    const medal = document.createElement("span");
    medal.className = "lb-pod-medal";
    medal.append(makeMedalIcon(place), document.createTextNode(`#0${place}`));
    top.append(medal);
    if (VALID_RANKS.has(row.rank)) {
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
    link.className = VALID_RANKS.has(row.rank) ? `lb-pod-name lb-user-link ${gradeClass(row.rank)}` : "lb-pod-name";
    who.append(avatarWrap, link);

    const xp = document.createElement("p");
    xp.className = "lb-pod-xp";
    xp.textContent = tr(`+${row.total_xp_text} XP`);

    const meta = document.createElement("p");
    meta.className = "lb-pod-meta small";
    const visitWord = tr(row.visits === 1 ? "1 visit" : `${row.visits.toLocaleString("en-US")} visits`);
    meta.textContent = `${tr(`Best: +${row.best_xp_text} XP`)} · ${visitWord}`;

    card.append(top, who, xp, meta);
    frag.append(card);
  });
  host.replaceChildren(frag);
}

function renderRankPills() {
  const host = $("lb-ranks");
  if (!host) return;
  const present = RANK_ORDER.filter((rank) => allRows.some((row) => row.rank === rank));
  // Show the rank filter whenever at least one named grade can isolate a subset (including one named grade + unranked visitors).
  const show = view === "visitors" && present.length > 0 && allRows.some((row) => row.rank !== present[0]);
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

function renderTopVisits() {
  const summary = $("lb-summary");
  summary.textContent = tr(topVisits.length === 1 ? "Top 1 single visit ranked by XP." : `Top ${topVisits.length} single visits ranked by XP.`);

  const tbody = $("lb-body");
  const frag = document.createDocumentFragment();
  topVisits.forEach((visit, idx) => {
    const trEl = document.createElement("tr");
    if (activeLogin && visit.login.toLowerCase() === activeLogin) {
      trEl.classList.add("lb-you");
    }

    const posTd = makePlaceCell(idx + 1);
    const userTh = makeUserCell(visit.login, visit.rank);
    const rankTd = makeRankCell(visit.rank);

    const xpTd = document.createElement("td");
    xpTd.className = "lb-xp";
    const prefix = visit.treat ? `${visit.treat} ` : "";
    xpTd.textContent = `${prefix}${tr(`+${visit.xp_text} XP`)}`;

    const dateTd = document.createElement("td");
    dateTd.className = "lb-date";
    dateTd.textContent = formatDate(visit.when);

    trEl.append(posTd, userTh, rankTd, xpTd, dateTd);
    frag.append(trEl);
  });
  tbody.replaceChildren(frag);
  $("lb-pager").hidden = true;
}

function renderVisitors() {
  const rows = visibleRows();
  const pages = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  if (page > pages) page = pages;
  const start = (page - 1) * PAGE_SIZE;
  const slice = rows.slice(start, start + PAGE_SIZE);

  const summary = $("lb-summary");
  if (rows.length === 0) {
    summary.textContent = tr("No matching visitors.");
  } else if (rows.length <= PAGE_SIZE && !query.trim() && !rankFilter) {
    summary.textContent = tr(rows.length === 1 ? "1 visitor" : `${rows.length.toLocaleString("en-US")} visitors`);
  } else {
    summary.textContent = tr(`Showing ${(start + 1).toLocaleString("en-US")}–${(start + slice.length).toLocaleString("en-US")} of ${rows.length.toLocaleString("en-US")} visitors`);
  }

  const tbody = $("lb-body");
  if (!slice.length) {
    const trEl = document.createElement("tr");
    trEl.className = "empty";
    const td = document.createElement("td");
    td.colSpan = 7;
    td.textContent = tr("No matching visitors.");
    trEl.append(td);
    tbody.replaceChildren(trEl);
  } else {
    const frag = document.createDocumentFragment();
    slice.forEach((row, offset) => {
      const trEl = document.createElement("tr");
      if (activeLogin && row.login.toLowerCase() === activeLogin) {
        trEl.classList.add("lb-you");
      }

      const displayPlace = sortBy === "total" ? row.place : start + offset + 1;
      const posTd = makePlaceCell(displayPlace);
      const userTh = makeUserCell(row.login, row.rank);
      const rankTd = makeRankCell(row.rank);

      const xpTd = document.createElement("td");
      xpTd.className = "lb-xp";
      xpTd.textContent = tr(`+${row.total_xp_text} XP`);

      const bestTd = document.createElement("td");
      bestTd.className = "lb-best";
      bestTd.textContent = tr(`+${row.best_xp_text} XP`);

      const visitsTd = document.createElement("td");
      visitsTd.className = "lb-visits";
      visitsTd.textContent = tr(Number(row.visits || 1).toLocaleString("en-US"));

      const dateTd = document.createElement("td");
      dateTd.className = "lb-date";
      dateTd.textContent = formatDate(row.last_visit);

      trEl.append(posTd, userTh, rankTd, xpTd, bestTd, visitsTd, dateTd);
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
  const hasAny = allRows.length > 0 || topVisits.length > 0;
  if (!hasAny) return;
  const hasTop = topVisits.length > 0;
  const isTop = view === "top" && hasTop;

  $("lb-toolbar").hidden = false;
  $("lb-scroll").hidden = false;
  $("lb-empty").hidden = true;
  $("lb-tabs").hidden = !hasTop;
  $("lb-tab-visitors").setAttribute("aria-selected", String(!isTop));
  $("lb-tab-top").setAttribute("aria-selected", String(isTop));
  $("lb-controls").hidden = isTop;
  $("lb-cols-visitors").hidden = isTop;
  $("lb-cols-top").hidden = !isTop;

  renderPodium();
  renderRankPills();
  if (isTop) {
    renderTopVisits();
  } else {
    renderVisitors();
  }
}

function jumpToActive() {
  if (!activeLogin || query.trim() || rankFilter) return;
  const rows = visibleRows();
  const idx = rows.findIndex((row) => row.login.toLowerCase() === activeLogin);
  if (idx >= 0) page = Math.floor(idx / PAGE_SIZE) + 1;
}

function showEmpty(message, failed = false) {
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

async function boot() {
  translate(document.documentElement);
  document.title = tr(document.title);
  for (const el of document.querySelectorAll("[aria-label]")) {
    el.setAttribute("aria-label", tr(el.getAttribute("aria-label")));
  }
  const search = $("lb-search");
  if (search) {
    search.placeholder = tr(search.placeholder);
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
  $("lb-tab-visitors")?.addEventListener("click", () => {
    if (view !== "visitors") {
      view = "visitors";
      renderAll();
      $("lb-scroll")?.scrollTo({ top: 0 });
    }
  });
  $("lb-tab-top")?.addEventListener("click", () => {
    if (view !== "top" && topVisits.length) {
      view = "top";
      renderAll();
      $("lb-scroll")?.scrollTo({ top: 0 });
    }
  });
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
  }

  try {
    const response = await fetch(PET_LEADERBOARD, { signal: AbortSignal.timeout(30_000) });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const payload = await response.json();
    const entries = Array.isArray(payload?.entries) ? payload.entries : [];
    allRows = entries
      .filter((item) => item && typeof item.login === "string" && item.login.trim())
      .map((item, idx) => ({
        place: idx + 1,
        login: item.login.trim(),
        total_xp: parseBig(item.total_xp),
        total_xp_text: String(item.total_xp_text ?? item.total_xp ?? "0"),
        best_xp: parseBig(item.best_xp),
        best_xp_text: String(item.best_xp_text ?? item.best_xp ?? "0"),
        visits: Number(item.visits) || 1,
        last_visit: typeof item.last_visit === "number" ? item.last_visit : null,
        rank: typeof item.rank === "string" ? item.rank : null,
      }));
    const rawTop = Array.isArray(payload?.top_visits) ? payload.top_visits : [];
    topVisits = rawTop
      .filter((item) => item && typeof item.login === "string" && item.login.trim())
      .map((item) => ({
        login: item.login.trim(),
        action: typeof item.action === "string" ? item.action : "feed",
        when: typeof item.when === "number" ? item.when : null,
        rank: typeof item.rank === "string" ? item.rank : null,
        xp_text: String(item.xp_text ?? item.xp ?? "0"),
        treat: typeof item.treat === "string" ? item.treat : "",
      }));

    if (!allRows.length && !topVisits.length) {
      showEmpty("No visitors yet. Feed the pet on GitHub to claim #1!");
      return;
    }

    if ($("lb-tab-top") && topVisits.length) {
      $("lb-tab-top").textContent = tr(topVisits.length === 1 ? "Top 1 visit" : `Top ${topVisits.length} visits`);
    }
    $("lb-stat-count").textContent = tr(allRows.length.toLocaleString("en-US"));
    $("lb-stat-top").textContent = allRows[0] ? tr(`+${allRows[0].total_xp_text} XP`) : "–";
    $("lb-stat-updated").textContent = formatIsoDate(payload?.updated);
    $("lb-stats").hidden = false;

    jumpToActive();
    renderAll();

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
