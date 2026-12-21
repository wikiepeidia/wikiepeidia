// A new rank lands like a car starting up: the needle sweeps the whole dial and drops back to the real grade, while
// the numbers roll up like an odometer, giant ones climbing through the names (Million, Billion, ... Centillion), and
// the bars fill. The cards are <img>s, which nothing can reach into, so a live copy plays on top of each one and is
// gone when the show ends. Only the hidden card's copy stays, because its numbers keep dancing.
import { lang } from "./i18n.js";

const LENGTH = 1800;
const DANCE = 2400, ROOM = 236;  // one round of the endless dance, and how wide its lines may get before they hit the dial
// A count and maybe its name. A date that comes first (Chinese) or a "1K" unit label is not a count
const NUMBER = /(\d(?:[\d.,\u00a0\u202f]*\d)?)(?!K\b|[\d年月日])(?: ([A-Z][a-z]+llion))?/;
const NUMBERS = new RegExp(NUMBER, "g");

// Every digit keeps its place ("0,413" on the way to "2,752"), so this works in every language and nothing shifts
// start 0 counts up from nothing, start 1 counts a percentage down from 99.9 (never above 100.0)
export function roll(number, start, t) {
  const digits = number.replace(/\D/g, ""), from = start * Math.min(1000, 10 ** digits.length - 1);
  const now = String(Math.round(from + (digits - from) * t)).padStart(digits.length, "0");
  let i = 0;
  return number.replace(/\d/g, () => now[i++]);
}

function sweep(needle) {
  const [x1, y1, x2, y2] = ["x1", "y1", "x2", "y2"].map((name) => Number(needle.getAttribute(name)));
  const turned = 180 - Math.atan2(y1 - y2, x2 - x1) * 180 / Math.PI;  // degrees past the zero on the left
  const at = (degrees) => `rotate(${degrees - turned}deg)`;
  needle.style.transformOrigin = `${x1}px ${y1}px`;
  return needle.animate([
    { transform: at(0), easing: "cubic-bezier(.5, 0, .3, 1)" },
    { transform: at(180), offset: .42, easing: "cubic-bezier(.5, 0, .3, 1)" },
    { transform: at(Math.max(0, turned - 5)), offset: .8, easing: "ease-in-out" },  // a real needle swings past
    { transform: at(turned) },
  ], { duration: LENGTH, fill: "forwards" });
}

// "1.3 Centillion" passes 9.9 Million, 9.9 Billion and so on first. preview.py picks the names on the way; each one
// is about as short as the last, so it fits. Other languages only use the English names above Quadrillion.
export function climb(number, names, t) {
  const steps = lang === "en" ? names : names.filter((name) => !/^(M|B|Tr|Quadr)illion$/.test(name));
  const step = Math.min(Math.floor(t * steps.length), steps.length - 1);
  const top = step === steps.length - 1 ? number : number.replace(/\d/g, "9");
  return `${roll(top, 0, t * steps.length - step)} ${steps[step]}`;
}

// A name on the way may still be wider than the last one, so it gets squeezed into the same room
function keepRoom(text) {
  const room = Number(text.getAttribute("textLength")) || text.getComputedTextLength();
  return () => {
    text.removeAttribute("textLength");
    if (text.getComputedTextLength() <= room) return;
    text.setAttribute("textLength", room);
    text.setAttribute("lengthAdjust", "spacingAndGlyphs");
  };
}

const shows = new Map();
/** Plays the show over `image` (no `svg`: there is no card) and rolls every number in `cells` along with it.
    With `giants` (names of numbers) the hidden card's lines then dance through those forever. */
export function ignite(image, svg, { cells = [], ladders, giants = [], delay = 0 }) {
  shows.get(image)?.();
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;

  let frame, stage, sweepAnim = null;
  const end = () => {
    cancelAnimationFrame(frame);
    sweepAnim?.cancel();
    stage?.remove();
    image.style.opacity = "";
    for (const cell of cells) { cell.style.height = ""; cell.style.width = ""; }
  };
  shows.set(image, end);

  for (const cell of cells) {  // room for the final text, which may wrap or widen the column
    const box = cell.getBoundingClientRect();
    cell.style.height = `${box.height}px`;
    cell.style.width = `${box.width}px`;
  }
  const rolls = cells.map((cell) => [cell.firstChild, NUMBERS, 0]);
  if (svg) {
    const card = new DOMParser().parseFromString(svg, "image/svg+xml").documentElement;
    card.style.cssText = "display: block; width: 100%; height: auto";
    stage = document.createElement("div");
    stage.setAttribute("aria-hidden", "true");  // the image underneath keeps its description
    stage.attachShadow({ mode: "open" }).append(card);  // keeps the card's styles off the page
    image.after(stage);
    image.style.opacity = "0";
    for (const text of card.querySelectorAll(".score, .comparison, .name:not(.date), .number, .value")) {
      rolls.push([text.firstChild, NUMBER, 0]);
    }
    for (const text of card.querySelectorAll(".muted:not(.who)")) {  // the pet's XP lines
      if (!text.firstElementChild) rolls.push([text.firstChild, NUMBERS, 0]);  // not the one that starts with a login
    }
    const top = card.querySelector('.meta[text-anchor="middle"]');
    if (top) rolls.push([top.firstChild, NUMBER, 1]);  // "Top 49.5%" runs down, because lower is better
    const needle = card.querySelector(".pointer");
    if (needle) sweepAnim = sweep(needle);
    for (const bar of card.querySelectorAll('.bar-fill, .track + rect[fill]:not([fill="none"]), .meter, .decay-fill, .lines-bar')) {
      // From the bar's own left end: the pet's is a group, and its shimmer reaches further left
      bar.style.transformOrigin = `${(bar.querySelector("rect") ?? bar).getAttribute("x")}px 0`;
      bar.animate({ transform: ["scaleX(0)", "none"] }, { duration: LENGTH, delay, fill: "both", easing: "cubic-bezier(.2, .8, .2, 1)" });
    }
  }
  const final = rolls.map(([node]) => node.data);
  // Table cells can't squeeze, so there a longer name on the way could still wrap and push the pet down
  const path = (node, names) => node.parentElement.closest("text") ? names : names.filter((name) => name.length <= names.at(-1).length);
  const rooms = new Set(rolls.filter(([node]) => /[A-Z][a-z]+llion/.test(node.data))
    .map(([node]) => node.parentElement.closest("text")).filter(Boolean));
  const squeezes = [...rooms].map(keepRoom);
  const start = performance.now() + delay;
  let settled = false;
  const draw = (now) => {
    const t = Math.min(1, Math.max(0, now - start) / LENGTH), eased = 1 - (1 - t) ** 3;
    rolls.forEach(([node, numbers, from], i) => {
      node.data = t === 1 ? final[i] : final[i].replace(numbers, (all, number, name) =>
        ladders[name] ? climb(number, path(node, ladders[name]), eased) : roll(number, from, eased) + (name ? ` ${name}` : ""));
    });
    squeezes.forEach((squeeze) => squeeze());
    // Wait for the needle's Web Animation to settle at 0 deg before removing the overlay (avoids early snap on busy CPUs)
    const needleDone = !sweepAnim || sweepAnim.playState === "finished" || now - start >= LENGTH + 1500;
    if (t === 1 && needleDone) {
      if (giants.length) return party(now);
      if (settled) return end();
      settled = true;  // let one final painted frame land at t === 1 before removing the overlay
    }
    frame = requestAnimationFrame(draw);
  };
  // Every stat maxed: its numbers never calm down. They take turns to jump while absurd numbers flash by, rest on one,
  // and go again. The page's own list keeps the real numbers, and the card stays still for anyone who prefers reduced motion.
  const party = (began) => {
    for (const cell of cells) { cell.style.height = ""; cell.style.width = ""; }
    const any = (names) => `${Math.ceil(Math.random() * 999)} ${names[Math.floor(Math.random() * names.length)]}`;
    const short = giants.filter((name) => name.length <= 30);  // it rests on one you can read
    const dancers = [...stage.shadowRoot.querySelectorAll(".dance")].map((row, i, { length }) => {
      const text = row.querySelector("text");
      text.removeAttribute("textLength");
      row.style.transformOrigin = `90px ${text.getAttribute("y") - 5}px`;
      row.animate([
        { transform: "none", easing: "ease-out" }, { transform: "translateY(-5px) rotate(-3deg) scale(1.08)", offset: .12, easing: "ease-in" },
        { transform: "none", offset: .24, easing: "ease-out" }, { transform: "translateY(-4px) rotate(3deg) scale(1.06)", offset: .36, easing: "ease-in" },
        { transform: "none", offset: .48 }, { transform: "none" },
      ], { duration: DANCE, delay: i * DANCE / length, iterations: Infinity });
      return { text, words: text.textContent, late: i / length };
    });
    const dance = (now) => {
      for (const dancer of dancers) {
        const { text, words, late } = dancer, t = (now - began) / DANCE - late, resting = t % 1 > .48;
        const beat = resting ? Math.floor(t) + .5 : Math.floor(t * DANCE / 80);  // a new number every 80 ms, or one per rest
        if (t < 0 || beat === dancer.beat) continue;
        dancer.beat = beat;
        text.textContent = words.replace(NUMBER, any(resting ? short : giants));
        text.style.fontSize = "";
        const width = text.getComputedTextLength();
        if (width > ROOM) text.style.fontSize = `${15 * ROOM / width}px`;  // the longest names only fit in tiny letters
      }
      frame = requestAnimationFrame(dance);
    };
    dance(began);
  };
  draw(start);
}
