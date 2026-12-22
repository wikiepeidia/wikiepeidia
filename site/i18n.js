// The English text is the key: tr("2 lookups left. More in 0:25.") finds "{n} lookups left. More in {clock}." in
// translations.json, so the page, the messages and the cards Python draws all go through the same list.
// Defaults to Auto (browser language), with an optional per-app override saved under "wikiepeidia-rank-lang"
// (scoped strictly to this app so it never touches anything on wikiepeidia.github.io).
const LANGS = ["vi", "fr", "zh", "pt"];  // the order of each entry in translations.json
const LOCALES = { en: "en", vi: "vi-VN", fr: "fr-FR", zh: "zh-CN", pt: "pt-PT" };
export const LANG_KEY = "wikiepeidia-rank-lang";

function readSavedChoice() {
  let raw = null;
  try { raw = localStorage.getItem(LANG_KEY) || sessionStorage.getItem(LANG_KEY); } catch { /* storage blocked */ }
  return raw === "en" || LANGS.includes(raw) ? raw : "auto";
}

function browserWanted() {
  const list = navigator.languages?.length ? navigator.languages : [navigator.language || "en"];
  return list.map((tag) => String(tag || "").slice(0, 2).toLowerCase()).find((tag) => tag === "en" || LANGS.includes(tag)) || "en";
}

export let choice = readSavedChoice();
const initialWanted = choice === "auto" ? browserWanted() : choice;

// Names people really use, [per unit, one, many]. Anything bigger keeps its English idle-game name
const NAMES = {
  vi: { Million: [1, "triệu"], Billion: [1, "tỷ"], Trillion: [1, "nghìn tỷ"], Quadrillion: [1, "triệu tỷ"] },
  fr: { Million: [1, "million", "millions"], Billion: [1, "milliard", "milliards"], Trillion: [1, "billion", "billions"],
    Quadrillion: [1, "billiard", "billiards"] },
  zh: { Million: [100, "万"], Billion: [10, "亿"], Trillion: [1, "万亿"], Quadrillion: [1000, "万亿"] },
  pt: { Million: [1, "milhão", "milhões"], Billion: [1, "mil milhões"], Trillion: [1, "bilião", "biliões"],
    Quadrillion: [1, "mil biliões"] },
};

let cachedTable = null;
let words;
const patterns = [];
const listeners = new Set();
const ORIGINAL_TEXT = new WeakMap();
const ORIGINAL_ATTR = new WeakMap();
const ORIGINAL_TITLE = document.title;

async function ensureTable() {
  if (cachedTable) return cachedTable;
  try {
    const response = await fetch(new URL("translations.json", import.meta.url), { signal: AbortSignal.timeout(10_000) });
    if (response.ok) cachedTable = await response.json();
  } catch { /* the page still works in English */ }
  return cachedTable;
}

function applyLanguage(language, table) {
  patterns.length = 0;
  if (!LANGS.includes(language) || !table) {
    words = undefined;
    lang = "en";
    document.documentElement.lang = "en";
    return;
  }
  words = new Map(Object.entries(table).map(([english, others]) => [english, others[LANGS.indexOf(language)]]));
  for (const english of words.keys()) {
    if (!english.includes("{")) continue;
    const escaped = english.replace(/[.*+?^$()|[\]\\]/g, "\\$&");
    // {n}, {n1}, {n2} take a number ("1,234", "1.3 Million", "1e8.6 Millillion"), any other name takes any text
    const source = escaped.replace(/\{(\w+)\}/g, (_, name) =>
      /^n\d?$/.test(name) ? `(?<${name}>[\\d.,]+(?:e[\\d.,]+)?(?: [A-Z][a-z]+)?)` : `(?<${name}>.+)`);
    patterns.push([new RegExp(`^${source}$`), words.get(english)]);
  }
  lang = language;
  document.documentElement.lang = LOCALES[language];
}

export let lang = "en";
if (LANGS.includes(initialWanted)) applyLanguage(initialWanted, await ensureTable());
if (!words) {
  document.documentElement.lang = "en";
  document.documentElement.classList.remove("i18n-loading");
}

export function finishTranslate() {
  document.documentElement.classList.remove("i18n-loading");
}

export function onLanguageChange(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

export function translateAttrs(root = document) {
  for (const attr of ["aria-label", "placeholder"]) {
    for (const el of root.querySelectorAll(`[${attr}]`)) {
      let saved = ORIGINAL_ATTR.get(el);
      if (!saved) { saved = {}; ORIGINAL_ATTR.set(el, saved); }
      if (!(attr in saved)) saved[attr] = el.getAttribute(attr);
      el.setAttribute(attr, tr(saved[attr]));
    }
  }
}

export async function setLanguage(next, { persist = true } = {}) {
  const clean = next === "en" || LANGS.includes(next) ? next : "auto";
  if (persist) {
    try {
      if (clean === "auto") localStorage.removeItem(LANG_KEY);
      else localStorage.setItem(LANG_KEY, clean);
    } catch {
      try {
        if (clean === "auto") sessionStorage.removeItem(LANG_KEY);
        else sessionStorage.setItem(LANG_KEY, clean);
      } catch { /* storage blocked */ }
    }
  }
  if (clean === choice) return;
  choice = clean;
  const target = clean === "auto" ? browserWanted() : clean;
  applyLanguage(target, LANGS.includes(target) ? await ensureTable() : null);
  // Apply in place without reloading so pasted private stats and leaderboard filters/pages are preserved.
  translate(document.documentElement);
  translateAttrs(document);
  document.title = tr(ORIGINAL_TITLE);
  const select = document.getElementById("lang-select");
  if (select) {
    select.value = choice;
    const autoOpt = select.querySelector('option[value="auto"]');
    if (autoOpt) autoOpt.textContent = tr("Auto");
  }
  for (const fn of listeners) fn(lang, choice);
}

export function mountLanguageSwitcher() {
  const select = document.getElementById("lang-select");
  if (!select) return;
  select.value = choice;
  translateAttrs(document);
  const autoOpt = select.querySelector('option[value="auto"]');
  if (autoOpt) autoOpt.textContent = tr("Auto");
  select.addEventListener("change", () => { setLanguage(select.value); });
  addEventListener("storage", ({ key }) => {
    if (key === LANG_KEY) setLanguage(readSavedChoice(), { persist: false });
  });
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function localNumbers(text) {
  const locale = LOCALES[lang];
  const dated = text.replace(/\b(\d{1,2}) ([A-Z][a-z]{2}) (\d{4})\b/g, (all, day, month, year) =>
    MONTHS.includes(month) ? new Date(Date.UTC(year, MONTHS.indexOf(month), day))
      .toLocaleDateString(locale, { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" }) : all);
  return dated.replace(/(\d+(?:,\d{3})*(?:\.(\d+))?)(?: ([A-Z][a-z]+llion))?/g, (all, digits, decimals, name) => {
    if (!name && !/[,.]/.test(digits)) return all;  // years and small counts
    let value = Number(digits.replaceAll(",", "")), places = decimals?.length ?? 0;
    const [per, one, many = one] = NAMES[lang][name] ?? [1, name];
    value *= per;
    if (per > 1) places = Math.max(0, places - Math.log10(per));
    const shown = value.toLocaleString(locale, { minimumFractionDigits: places, maximumFractionDigits: places });
    if (!name) return shown;
    const unit = new Intl.PluralRules(locale).select(value) === "one" ? one : many;
    return `${shown}${lang === "zh" && NAMES.zh[name] ? "" : " "}${unit}`;
  });
}

export function tr(text) {
  const key = text.replace(/\s+/g, " ").trim();
  if (!words || !key) return text;
  let done = words.get(key);
  if (done === undefined) {
    const title = key[0] + key.slice(1).toLowerCase();
    if (key === key.toUpperCase() && words.has(title)) done = words.get(title).toLocaleUpperCase(LOCALES[lang]);
  }
  if (done === undefined) {
    for (const [pattern, translated] of patterns) {
      const match = key.match(pattern);
      if (!match) continue;
      done = translated.replace(/\{(\w+)\}/g, (_, name) => tr(match.groups[name]));
      // French and Portuguese count millions "of" something: "24,3 millions d'étoiles"
      if (match.groups.what) done = done.replace(/ (millions?|milliards?|billi(?:on|ard)s?|milhão|milhões|bilião|biliões) (?!XP)(.)/,
        (_, unit, next) => ` ${unit} ${lang === "fr" && /[aeiouéê]/i.test(next) ? "d'" : "de "}${next}`);
      break;
    }
  }
  if (done === undefined) return localNumbers(text);
  return text.match(/^\s*/)[0] + done + text.match(/\s*$/)[0];
}

// Translates every piece of text under an element from its original English source; says whether anything changed
export function translate(root) {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  let changed = false;
  while (walker.nextNode()) {
    const node = walker.currentNode;
    if (node.parentElement.closest('style, script, noscript, code, [translate="no"]')) continue;
    if (!ORIGINAL_TEXT.has(node)) ORIGINAL_TEXT.set(node, node.data);
    const text = tr(ORIGINAL_TEXT.get(node));
    if (text !== node.data) { node.data = text; changed = true; }
  }
  return changed;
}

// The cards are laid out for English, so longer text is squeezed into the room it has, as the cards do themselves
const GAP = 8;
function fit(text, was, shapes) {
  let left = -Infinity, right = Infinity;
  const page = text.closest(".board-page");
  for (const shape of shapes) {
    if (page) {
      const other = shape.closest(".board-page");
      if (other && other !== page) continue;
    }
    const box = shape === text ? was : shape.getBoundingClientRect();
    if (shape === text || Math.min(box.bottom, was.bottom) - Math.max(box.top, was.top) < 4) continue;
    if (box.left >= was.right) right = Math.min(right, box.left - GAP);
    else if (box.right <= was.left) left = Math.max(left, box.right + GAP);
    else if (shape.tagName === "rect" && box.left <= was.left && box.right >= was.right) {  // the box it sits in
      left = Math.max(left, box.left + GAP);
      right = Math.min(right, box.right - GAP);
    }
  }
  const middle = (was.left + was.right) / 2;
  const room = { middle: 2 * Math.min(middle - left, right - middle), end: was.right - left }[text.getAttribute("text-anchor")]
    ?? right - was.left;
  if (text.getBoundingClientRect().width <= room) return;
  text.setAttribute("textLength", room.toFixed(1));
  text.setAttribute("lengthAdjust", "spacingAndGlyphs");
}

const VI_NUM = /(?<![\w.])(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+,\d+)(?!,\d|\w)/g;
function toCanonicalNumbers(root) {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode;
    if (node.parentElement.closest("style, script, noscript, code") || node.data.trimStart().startsWith("@")) continue;
    node.data = node.data.replace(VI_NUM, (s) => s.replace(/[.,]/g, (c) => (c === "." ? "," : ".")));
  }
}

export function translateCard(svg) {
  const localized = svg.includes('data-num-locale="vi"');
  if (!words && !localized) return svg;
  const card = new DOMParser().parseFromString(svg, "image/svg+xml").documentElement;
  if (localized) {
    card.removeAttribute("data-num-locale");
    toCanonicalNumbers(card);
  }
  if (!words) return new XMLSerializer().serializeToString(card);
  card.setAttribute("lang", LOCALES[lang]);
  const host = document.createElement("div");  // text can only be measured inside the page
  host.style.cssText = "position: fixed; top: 0; left: 0; visibility: hidden";
  host.attachShadow({ mode: "open" }).append(card);  // keeps the card's styles off the page
  document.body.append(host);
  const shapes = [...card.querySelectorAll("text, rect, path, circle, line, polyline")]
    .filter((shape) => !shape.closest("defs, .sweep, .fx"));
  for (const text of card.querySelectorAll("text")) {
    const was = text.getBoundingClientRect();
    if (!translate(text) || !was.width) continue;
    text.removeAttribute("textLength");
    fit(text, was, shapes);
  }
  host.remove();
  return new XMLSerializer().serializeToString(card);
}
