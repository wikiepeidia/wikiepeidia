// Dynamically syncs the browser tab favicon and the navbar brand gauge SVG to the active user's README rank & needle.
// Matches rank_card.py's exact 9-slice colour wheel (C -> S) and percentile needle angle.
const SVG_NS = "http://www.w3.org/2000/svg";
export const BRAND_KEY = "wikiepeidia-rank-brand";

const TOP_ZERO = 0.005;
const LEVELS = [
  [1, "S"], [12.5, "A+"], [25, "A"], [37.5, "A-"], [50, "B+"],
  [62.5, "B"], [75, "B-"], [87.5, "C+"], [100, "C"],
];
const LADDER = [...LEVELS].reverse().map(([, grade]) => grade);  // C .. S
const COLORS = {
  C: "#a0522d", "C+": "#ca8a04", "B-": "#84cc16", B: "#22c55e", "B+": "#06b6d4",
  "A-": "#3b82f6", A: "#8b5cf6", "A+": "#d946ef", S: "#ff006e",
};
const OFF = "#94a3b8";

function clamp(v, lo, hi) {
  return Math.min(hi, Math.max(lo, v));
}

function withinGrade(rank, score, conquered) {
  if (conquered) return 1;
  const idx = LEVELS.findIndex(([, g]) => g === rank);
  if (idx < 0) return 0.5;
  if (typeof score !== "number" || !Number.isFinite(score)) return 0.55;
  const upper = LEVELS[idx][0];
  const target = idx > 0 ? LEVELS[idx - 1][0] : TOP_ZERO;
  if (upper <= target) return 1;
  return clamp((upper - score) / (upper - target), 0, 1);
}

function polar(cx, cy, r, angle) {
  return [+(cx + r * Math.cos(angle)).toFixed(2), +(cy - r * Math.sin(angle)).toFixed(2)];
}

/** Build the 32x32 synced rank-gauge SVG markup (used for both <link rel="icon"> and navbar .brand-mark). */
export function buildGaugeSvg({ rank = null, score = null, conquered = false } = {}, { favicon = false } = {}) {
  const valid = typeof rank === "string" && rank in COLORS ? rank : null;
  const isConquered = Boolean(conquered && valid === "S");
  const activeIdx = valid ? LADDER.indexOf(valid) : -1;
  const within = valid ? withinGrade(valid, score, isConquered) : 0;

  const cx = 16, cy = 22, r = 12.2, gap = 0.045;
  const slices = LADDER.length;
  const angle = (frac) => Math.PI * (1 - frac);

  const defs = [];
  if (valid === "S") {
    defs.push(
      '<linearGradient id="bg-prism" gradientUnits="userSpaceOnUse" x1="4" y1="26" x2="28" y2="10">'
      + '<stop offset="0" stop-color="#ff006e"/>'
      + '<stop offset=".5" stop-color="#a855f7"/>'
      + '<stop offset="1" stop-color="#06b6d4"/>'
      + "</linearGradient>",
    );
  }

  const parts = [];
  if (defs.length) parts.push(`<defs>${defs.join("")}</defs>`);

  // 9-slice rank arc matching rank_card.py's grade_dial
  for (let i = 0; i < slices; i++) {
    const grade = LADDER[i];
    const start = angle(i / slices) - gap;
    const end = angle((i + 1) / slices) + gap;
    const [x1, y1] = polar(cx, cy, r, start);
    const [x2, y2] = polar(cx, cy, r, end);
    const isActive = valid !== null && (i === activeIdx || isConquered);
    const above = valid !== null && !isConquered && i > activeIdx;
    const stroke = valid ? COLORS[grade] : OFF;
    const sw = isActive ? (favicon ? 4.4 : 4.0) : (favicon ? 3.0 : 2.7);
    const op = !valid ? ' opacity=".55"' : above ? ' opacity=".24"' : "";
    parts.push(`<path d="M${x1} ${y1}A${r} ${r} 0 0 1 ${x2} ${y2}" fill="none" stroke="${stroke}" stroke-width="${sw}" stroke-linecap="butt"${op}/>`);
  }

  // Live needle pointing to exact (rank, within) position
  const tipAngle = valid ? angle((activeIdx + within) / slices) : Math.PI;
  const [nx, ny] = polar(cx, cy, valid ? 8.8 : 7.8, tipAngle);
  const needleStroke = !valid ? OFF : valid === "S" ? "url(#bg-prism)" : COLORS[valid];
  const hubFill = !valid ? OFF : isConquered ? "#fbbf24" : COLORS[valid];
  parts.push(
    `<line x1="${cx}" y1="${cy}" x2="${nx}" y2="${ny}" stroke="${needleStroke}" stroke-width="${favicon ? 3.2 : 2.8}" stroke-linecap="round"/>`,
    `<circle cx="${cx}" cy="${cy}" r="${favicon ? 3.0 : 2.6}" fill="${hubFill}"/>`,
    `<circle cx="${cx}" cy="${cy}" r="${favicon ? 1.15 : 1.0}" fill="#ffffff"/>`,
  );

  // Crown sparkle on Mythic S / Conqueror S★
  if (valid === "S") {
    const starColor = isConquered ? "#fde047" : "#f59e0b";
    parts.push(`<path d="M26.5 3l1 2.2 2.2 1-2.2 1-1 2.2-1-2.2-2.2-1 2.2-1z" fill="${starColor}"/>`);
  }

  return `<svg xmlns="${SVG_NS}" viewBox="0 0 32 32">${parts.join("")}</svg>`;
}

function saveBrand(state) {
  try {
    sessionStorage.setItem(BRAND_KEY, JSON.stringify({
      rank: state.rank ?? null,
      score: typeof state.score === "number" && Number.isFinite(state.score) ? state.score : null,
      conquered: Boolean(state.conquered),
      login: typeof state.login === "string" && state.login ? state.login.toLowerCase() : null,
    }));
  } catch { /* storage blocked */ }
}

export function readSavedBrand() {
  try {
    const raw = sessionStorage.getItem(BRAND_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object") return null;
    const rank = typeof parsed.rank === "string" && parsed.rank in COLORS ? parsed.rank : null;
    const score = typeof parsed.score === "number" && Number.isFinite(parsed.score) ? parsed.score : null;
    const login = typeof parsed.login === "string" && parsed.login ? parsed.login : null;
    return { rank, score, conquered: Boolean(parsed.conquered && rank === "S"), login };
  } catch {
    return null;
  }
}

/** Update both <link rel="icon"> and the navbar .site-brand gauge SVG to match the active rank & needle. */
export function syncBrand(state = {}, { persist = true } = {}) {
  const rank = typeof state?.rank === "string" && state.rank in COLORS ? state.rank : null;
  const score = typeof state?.score === "number" && Number.isFinite(state.score) ? state.score : null;
  const conquered = Boolean(state?.conquered && rank === "S");
  const normalized = { rank, score, conquered };
  if (persist) saveBrand({ ...normalized, login: state?.login });

  const label = !rank ? "?" : conquered ? "S★" : rank;

  // 1. Live browser tab favicon
  const faviconSvg = buildGaugeSvg(normalized, { favicon: true });
  let link = document.querySelector('link[rel="icon"]');
  if (!link) {
    link = document.createElement("link");
    link.rel = "icon";
    document.head.append(link);
  }
  link.type = "image/svg+xml";
  link.href = `data:image/svg+xml,${encodeURIComponent(faviconSvg)}`;

  // 2. Navbar brand gauge SVG
  const mark = document.querySelector(".site-brand svg.brand-mark");
  if (mark) {
    const doc = new DOMParser().parseFromString(buildGaugeSvg(normalized, { favicon: false }), "image/svg+xml");
    const svgEl = doc.documentElement;
    if (svgEl && svgEl.tagName.toLowerCase() === "svg") {
      mark.setAttribute("viewBox", "0 0 32 32");
      mark.setAttribute("data-rank", label);
      mark.replaceChildren(...Array.from(svgEl.childNodes, (node) => document.importNode(node, true)));
    }
  }
  return label;
}

/** Restore the last synced rank gauge from this tab's sessionStorage, returning true if one existed. */
export function restoreBrand() {
  const saved = readSavedBrand();
  if (!saved) return false;
  syncBrand(saved, { persist: false });
  return true;
}
