// A new rank lands like a car starting up: the needle sweeps the whole dial and drops back to the real grade, while
// the numbers roll up like an odometer and the bars fill. The card is an <img>, which nothing can reach into, so a
// live copy plays on top of it and is gone when the show ends.
const LENGTH = 1800;
const NUMBER = /\d(?:[\d.,  ]*\d)?(?![\d年月日])/;  // a date that comes first (Chinese) is not a count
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
  needle.animate([
    { transform: at(0), easing: "cubic-bezier(.5, 0, .3, 1)" },
    { transform: at(180), offset: .42, easing: "cubic-bezier(.5, 0, .3, 1)" },
    { transform: at(Math.max(0, turned - 5)), offset: .8, easing: "ease-in-out" },  // a real needle swings past
    { transform: at(turned) },
  ], LENGTH);
}

let frame, stage;
/** Plays the show over `image` (hidden: there is no card) and rolls every number in `cells`. */
export function ignite(image, svg, cells) {
  cancelAnimationFrame(frame);
  stage?.remove();
  image.style.opacity = "";
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;

  const rolls = cells.map((cell) => [cell.firstChild, NUMBERS, 0]);
  if (!image.hidden) {
    const card = new DOMParser().parseFromString(svg, "image/svg+xml").documentElement;
    card.style.cssText = "display: block; width: 100%; height: auto";
    stage = document.createElement("div");
    stage.ariaHidden = "true";  // the image underneath keeps its description
    stage.attachShadow({ mode: "open" }).append(card);  // keeps the card's styles off the page
    image.after(stage);
    image.style.opacity = "0";
    for (const text of card.querySelectorAll(".score, .comparison, .name, .number")) rolls.push([text.firstChild, NUMBER, 0]);
    const top = card.querySelector('.meta[text-anchor="middle"]');
    if (top) rolls.push([top.firstChild, NUMBER, 1]);  // "Top 49.5%" runs down, because lower is better
    const needle = card.querySelector(".pointer");
    if (needle) sweep(needle);
    for (const bar of card.querySelectorAll('.bar-fill, .track + rect[fill]:not([fill="none"])')) {
      bar.style.cssText = "transform-box: fill-box; transform-origin: left";
      bar.animate({ transform: ["scaleX(0)", "none"] }, { duration: LENGTH, easing: "cubic-bezier(.2, .8, .2, 1)" });
    }
  }
  const final = rolls.map(([node]) => node.data);
  const start = performance.now();
  const draw = (now) => {
    const t = Math.min(1, Math.max(0, now - start) / LENGTH), eased = 1 - (1 - t) ** 3;
    rolls.forEach(([node, numbers, from], i) => {
      node.data = t < 1 ? final[i].replace(numbers, (number) => roll(number, from, eased)) : final[i];
    });
    if (t < 1) frame = requestAnimationFrame(draw);
    else {
      image.style.opacity = "";
      stage?.remove();
    }
  };
  draw(start);
}
