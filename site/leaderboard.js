// Scrollable, searchable, paginated (50/page) pet visitor leaderboard + static Top 10 single visits view.
import { tr } from "./i18n.js";

const PAGE_SIZE = 50;
const MEDALS = ["🥇", "🥈", "🥉"];
const VALID_RANKS = new Set(["C", "C+", "B-", "B", "B+", "A-", "A", "A+", "S"]);

const $ = (id) => document.getElementById(id);

let allRows = [];
let topVisits = [];
let view = "visitors";
let page = 1;
let query = "";
let activeLogin = "";
let selectHandler = null;

function formatDate(ts) {
  if (typeof ts !== "number" || !Number.isFinite(ts) || ts < 946_684_800 || ts > 253_402_300_799) return "–";
  const d = new Date(ts * 1000);
  if (Number.isNaN(d.getTime())) return "–";
  const dd = String(d.getUTCDate()).padStart(2, "0");
  const mm = String(d.getUTCMonth() + 1).padStart(2, "0");
  return `${dd}/${mm}/${d.getUTCFullYear()}`;
}

function gradeClass(rank) {
  return VALID_RANKS.has(rank) ? `rank-${rank.replace("+", "p").replace("-", "m")}` : "";
}

function filteredRows() {
  const needle = query.trim().replace(/^@/, "").toLowerCase();
  return needle ? allRows.filter((row) => row.login.toLowerCase().includes(needle)) : allRows;
}

function makeUserCell(login, rank) {
  const userTh = document.createElement("th");
  userTh.scope = "row";
  userTh.className = "lb-user";
  const link = document.createElement("a");
  link.href = `?user=${encodeURIComponent(login)}`;
  link.textContent = `@${login}`;
  link.title = `@${login}`;
  if (VALID_RANKS.has(rank)) {
    link.className = `lb-user-link ${gradeClass(rank)}`;
  }
  if (selectHandler) {
    link.addEventListener("click", (event) => {
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      selectHandler(login);
    });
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

    const posTd = document.createElement("td");
    posTd.className = "lb-pos";
    posTd.textContent = idx < 3 ? MEDALS[idx] : `#${idx + 1}`;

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
  const rows = filteredRows();
  const pages = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  if (page > pages) page = pages;
  const start = (page - 1) * PAGE_SIZE;
  const slice = rows.slice(start, start + PAGE_SIZE);

  const summary = $("lb-summary");
  if (rows.length === 0) {
    summary.textContent = tr("No matching visitors.");
  } else if (rows.length <= PAGE_SIZE && !query.trim()) {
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
    for (const row of slice) {
      const trEl = document.createElement("tr");
      if (activeLogin && row.login.toLowerCase() === activeLogin) {
        trEl.classList.add("lb-you");
      }

      const posTd = document.createElement("td");
      posTd.className = "lb-pos";
      posTd.textContent = row.place <= 3 ? MEDALS[row.place - 1] : `#${row.place}`;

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
    }
    tbody.replaceChildren(frag);
  }

  const pager = $("lb-pager");
  pager.hidden = pages <= 1;
  $("lb-page").textContent = tr(`Page ${page} of ${pages}`);
  $("lb-prev").disabled = page <= 1;
  $("lb-next").disabled = page >= pages;
}

function renderTable() {
  const section = $("leaderboard");
  if (!section || (!allRows.length && !topVisits.length)) return;
  section.hidden = false;

  const hasTop = topVisits.length > 0;
  const isTop = view === "top" && hasTop;
  if ($("lb-tabs")) $("lb-tabs").hidden = !hasTop;
  if ($("lb-tab-visitors")) $("lb-tab-visitors").setAttribute("aria-selected", String(!isTop));
  if ($("lb-tab-top")) $("lb-tab-top").setAttribute("aria-selected", String(isTop));
  if ($("lb-controls")) $("lb-controls").hidden = isTop;
  if ($("lb-cols-visitors")) $("lb-cols-visitors").hidden = isTop;
  if ($("lb-cols-top")) $("lb-cols-top").hidden = !isTop;

  if (isTop) {
    renderTopVisits();
  } else {
    renderVisitors();
  }
}

export function highlightVisitor(login) {
  activeLogin = (login || "").trim().replace(/^@/, "").toLowerCase();
  if (!allRows.length && !topVisits.length) return;
  if (activeLogin && view === "visitors" && !query.trim()) {
    const idx = allRows.findIndex((row) => row.login.toLowerCase() === activeLogin);
    if (idx >= 0) page = Math.floor(idx / PAGE_SIZE) + 1;
  }
  renderTable();
}

export async function initLeaderboard(url, { onSelect } = {}) {
  selectHandler = onSelect ?? null;
  const search = $("lb-search");
  if (search) {
    search.placeholder = tr(search.placeholder);
    search.addEventListener("input", () => {
      query = search.value;
      page = 1;
      renderTable();
    });
  }
  $("lb-tab-visitors")?.addEventListener("click", () => {
    if (view !== "visitors") {
      view = "visitors";
      renderTable();
      $("lb-scroll")?.scrollTo({ top: 0 });
    }
  });
  $("lb-tab-top")?.addEventListener("click", () => {
    if (view !== "top" && topVisits.length) {
      view = "top";
      renderTable();
      $("lb-scroll")?.scrollTo({ top: 0 });
    }
  });
  $("lb-prev")?.addEventListener("click", () => {
    if (page > 1) {
      page -= 1;
      renderTable();
      $("lb-scroll")?.scrollTo({ top: 0 });
    }
  });
  $("lb-next")?.addEventListener("click", () => {
    const pages = Math.max(1, Math.ceil(filteredRows().length / PAGE_SIZE));
    if (page < pages) {
      page += 1;
      renderTable();
      $("lb-scroll")?.scrollTo({ top: 0 });
    }
  });

  try {
    const response = await fetch(url, { signal: AbortSignal.timeout(30_000) });
    if (!response.ok) return;
    const payload = await response.json();
    const entries = Array.isArray(payload?.entries) ? payload.entries : [];
    allRows = entries
      .filter((item) => item && typeof item.login === "string" && item.login.trim())
      .map((item, idx) => ({
        place: idx + 1,
        login: item.login.trim(),
        total_xp_text: String(item.total_xp_text ?? item.total_xp ?? "0"),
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
    if ($("lb-tab-top") && topVisits.length) {
      $("lb-tab-top").textContent = tr(topVisits.length === 1 ? "🏆 Top 1 visit" : `🏆 Top ${topVisits.length} visits`);
    }
    if (allRows.length || topVisits.length) {
      if (activeLogin && view === "visitors") {
        const idx = allRows.findIndex((row) => row.login.toLowerCase() === activeLogin);
        if (idx >= 0) page = Math.floor(idx / PAGE_SIZE) + 1;
      }
      renderTable();
    }
  } catch {
    /* leaderboard is optional; ignore network failures */
  }
}
