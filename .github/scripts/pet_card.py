"""SVG card rendering for the README pet (shared between CI and the Pyodide browser preview)."""

import base64
import json
import math
import sys
import time
from contextvars import ContextVar
from functools import wraps
from html import escape
from pathlib import Path

import infinite_number
import profile_activity as pa


class _Proxy:
    def __init__(self, mapping):
        self._m = mapping

    def __getattr__(self, name):
        return self._m[name]


_CURRENT = ContextVar("_pet_card_pet", default=None)


def _pet():
    ns = _CURRENT.get()
    if ns is not None:
        return ns
    mod = sys.modules.get("pet")
    if mod is not None:
        return mod
    import pet
    return pet


def _bind_fn(fn, proxy):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        token = _CURRENT.set(proxy)
        try:
            return fn(*args, **kwargs)
        finally:
            _CURRENT.reset(token)
    return wrapped


def bind_exports(namespace, names):
    proxy = _Proxy(namespace)
    g = globals()
    for name in names:
        val = g[name]
        namespace[name] = _bind_fn(val, proxy) if callable(val) else val


# The higher the pet's level, the fancier its XP bar: the level each effect unlocks at
BAR_FX = {"gradient": 3, "gloss": 10, "shimmer": 100, "glow": 10**4, "pulse": 10**7, "rainbow": 10**11}
RAINBOW = ("#ef4444", "#f59e0b", "#eab308", "#22c55e", "#06b6d4", "#6366f1", "#d946ef", "#ef4444")


def grade_class(grade):
    """CSS class for a README grade: "B+" -> "rank-Bp". None (unknown) gets no colour."""
    return "rank-" + grade.replace("+", "p").replace("-", "m") if grade in pa.RANK_THEMES else ""


# Logins take their own rank's colour, the same shades the README rank card uses for text (contrast-tested there):
# the light-theme badge colour on white, the dark-theme accent on the dark card. B is Emerald, so B is green.
RANK_CSS = ("".join(f".{grade_class(g)} {{ fill: {theme[2]}; font-weight: 600 }} " for g, theme in pa.RANK_THEMES.items()) +
            "@media (prefers-color-scheme: dark) { " +
            "".join(f".{grade_class(g)} {{ fill: {theme[1]} }} " for g, theme in pa.RANK_THEMES.items()) + "}")
STYLE = """
text { font: 15px -apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans', sans-serif, 'Segoe UI Emoji', 'Apple Color Emoji', 'Noto Color Emoji'; fill: #1f2328 }
.surface { fill: #ffffff; stroke: #d1d9e0 }
.name { font-weight: 700; font-size: 18px }
.cycle-pill { stroke-width: 1.1 }
.cycle-txt { font-size: 11px; font-weight: 700; font-variant-numeric: tabular-nums }
.cycle-1-bg { fill: #fef3c7; stroke: #d97706 } .cycle-1-txt { fill: #92400e }
.cycle-2-bg { fill: #ede9fe; stroke: #7c3aed } .cycle-2-txt { fill: #5b21b6 }
.cycle-3-bg { fill: #ffe4e6; stroke: #e11d48 } .cycle-3-txt { fill: #9f1239 }
.cycle-4-bg { fill: #ecfeff; stroke: url(#cycle-prism); stroke-width: 1.5 } .cycle-4-txt { fill: #0e7490 }
.head { font-weight: 700; font-size: 14px }
.muted { fill: #59636e; font-size: 13px }
.owner { fill: #0969da; font-weight: 600 }
.who { font-size: 12px }
.rank-num { font-size: 10px; font-weight: 600; font-variant-numeric: tabular-nums }
.gave { font-weight: 600; font-size: 12px; font-variant-numeric: tabular-nums }
.date-box { fill: #ffffff; fill-opacity: .78; stroke: #d1d9e0; stroke-width: .75 }
.visit-day { font-size: 8.5px; font-weight: 600; font-variant-numeric: tabular-nums }
.visit-year { font-size: 7.5px; font-variant-numeric: tabular-nums }
.board-hint { display: none; font-size: 11px }
.board-dot { fill: #d1d9e0 }
.board-dot-on { fill: #0969da }
.board-recent { animation: board-a 12s ease-in-out infinite }
.board-top { opacity: 0; animation: board-b 12s ease-in-out infinite }
@keyframes board-a { 0%, 45% { opacity: 1 } 50%, 95% { opacity: 0 } 100% { opacity: 1 } }
@keyframes board-b { 0%, 45% { opacity: 0 } 50%, 95% { opacity: 1 } 100% { opacity: 0 } }
.pet { font-size: 64px }
.pet-grade { font-size: 28px }
.pet-star { font-size: 18px; fill: #f59e0b }
.track { fill: #d1d9e0 }
.decay-strip, .lines-strip, .tile { fill: #f6f8fa; stroke: #d1d9e0 }
.crit-lucky { fill: #9a6700 }
.crit-mega { fill: #c2410c }
.crit-mythic { fill: #a21caf }
.crit-ultra { fill: #0369a1; font-weight: 700 }
.tile-lucky { stroke: #d97706 }
.tile-mega { stroke: #ea580c }
.tile-mythic { stroke: #c026d3 }
.tile-ultra { fill: url(#ultra-bg); stroke: url(#ultra-stroke); stroke-width: 1.6 }
.ultra-bg-a { stop-color: #e0f2fe } .ultra-bg-b { stop-color: #f3e8ff } .ultra-bg-c { stop-color: #fef3c7 }
.ultra-star { fill: #0284c7; opacity: .75 }
.ultra-shine { animation-name: ultra-sweep; animation-duration: 3.8s; animation-timing-function: ease-in-out }
@keyframes ultra-sweep { 62%, 100% { transform: translateX(360px) } }
.decay-0 { fill: #15803d }
.decay-1 { fill: #367a14 }
.decay-2 { fill: #556b08 }
.decay-3 { fill: #745d00 }
.decay-4 { fill: #8a5300 }
.decay-5 { fill: #9e4600 }
.decay-6 { fill: #b03800 }
.decay-7 { fill: #bd2b0e }
.decay-8 { fill: #c61f26 }
.decay-9 { fill: #b3141e }
.decay-10 { fill: #8e0e18 }
.boost-1 { fill: #0550ae }
.streak-1 { fill: #b45309 }
.streak-2 { fill: #c2410c }
.streak-3 { fill: #be123c }
.streak-4 { fill: #a21caf }
.streak-5 { fill: #6d28d9 }
.streak-6 { fill: #047857 }
.streak-7 { fill: #854d0e }
.streak-8 { fill: #0f766e }
.streak-9 { fill: #9d174d }
.streak-strip-1 { stroke: #d97706 }
.streak-strip-2 { stroke: #ea580c }
.streak-strip-3 { stroke: #e11d48 }
.streak-strip-4 { stroke: #c026d3 }
.streak-strip-5 { stroke: #7c3aed }
.streak-strip-6 { stroke: #059669 }
.streak-strip-7 { stroke: #ca8a04 }
.streak-strip-8, .streak-strip-9 { stroke: url(#boost-rain); stroke-width: 1.4 }
.sg-1a { stop-color: #d97706 } .sg-1b { stop-color: #f59e0b }
.sg-2a { stop-color: #be123c } .sg-2b { stop-color: #ea580c }
.sg-3a { stop-color: #a21caf } .sg-3b { stop-color: #e11d48 }
.sg-4a { stop-color: #6d28d9 } .sg-4b { stop-color: #c026d3 }
.sg-5a { stop-color: #4338ca } .sg-5b { stop-color: #0891b2 }
.sg-6a { stop-color: #047857 } .sg-6b { stop-color: #0d9488 }
.sg-7a { stop-color: #92400e } .sg-7b { stop-color: #eab308 }
.decay-status, .lines-status { font-weight: 600; font-size: 14px; font-variant-numeric: tabular-nums }
.lines-accent, .lines-r0 { fill: #0f766e }
.lines-r1 { fill: #991b1b }
.lines-r2 { fill: #a21caf }
.lines-r3 { fill: #4338ca }
.lines-r4 { fill: #0e7490 }
.lines-r5 { fill: #047857 }
.lines-diff, .lines-total { font-size: 12px; font-variant-numeric: tabular-nums }
.diff-add, .lines-r4 .diff-add { fill: #1a7f37 }
.diff-del, .lines-r4 .diff-del { fill: #cf222e }
.lines-r5 .diff-add { fill: #047857 } .lines-r5 .diff-del { fill: #0369a1 }
.lines-r3 .diff-add { fill: #6d28d9 } .lines-r3 .diff-del { fill: #9a5700 }
.lines-r2 .diff-add { fill: #b44300 } .lines-r2 .diff-del { fill: #be123c }
.lines-r1 .diff-add { fill: #92400e } .lines-r1 .diff-del { fill: #b91c1c }
.key { fill: #59636e; font-size: 11px }
.value { font-weight: 600; font-size: 16px }
.spark { font-size: 12px }
.move { animation: 3s linear infinite }
.rain { animation-name: rain; animation-duration: 6s }
.shine { animation-name: sweep; animation-timing-function: ease-in-out }
.boost-shine { animation-name: boost-sweep; animation-duration: 3.2s; animation-timing-function: ease-in-out }
.spark { animation-name: twinkle; animation-duration: 1.6s }
.pulse { animation-name: twinkle; animation-duration: 2.4s; animation-timing-function: ease-in-out }
@keyframes rain { to { transform: translateX(-300px) } }
@keyframes sweep { 70%, 100% { transform: translateX(420px) } }
@keyframes boost-sweep { 70%, 100% { transform: translateX(700px) } }
@keyframes twinkle { 50% { opacity: .15 } }
@media (prefers-reduced-motion: reduce) { .move { animation: none } }
@media (prefers-reduced-motion: reduce) {
  .board-recent, .board-top { animation: none }
  .board-recent { opacity: 1 }
  .board-top, .board-dots { display: none }
  .board-hint { display: inline }
}
@media (prefers-color-scheme: dark) {
  text { fill: #e6edf3 }
  .surface { fill: #0d1117; stroke: #30363d }
  .muted { fill: #9198a1 }
  .owner { fill: #4493f8 }
  .board-dot { fill: #30363d }
  .board-dot-on { fill: #4493f8 }
  .track { fill: #30363d }
  .decay-strip, .lines-strip, .tile { fill: #161b22; stroke: #30363d }
  .date-box { fill: #0d1117; fill-opacity: .68; stroke: #30363d; stroke-width: .75 }
  .crit-lucky { fill: #facc15 }
  .crit-mega { fill: #fb923c }
  .crit-mythic { fill: #f0abfc }
  .crit-ultra { fill: #67e8f9 }
  .tile-lucky { stroke: #ca8a04 }
  .tile-mega { stroke: #ea580c }
  .tile-mythic { stroke: #d946ef }
  .tile-ultra { fill: url(#ultra-bg); stroke: url(#ultra-stroke); stroke-width: 1.6 }
  .ultra-bg-a { stop-color: #0b2239 } .ultra-bg-b { stop-color: #21133b } .ultra-bg-c { stop-color: #2b1d0c }
  .ultra-star { fill: #67e8f9; opacity: .9 }
  .decay-0 { fill: #3fb950 }
  .decay-1 { fill: #6bd443 }
  .decay-2 { fill: #9be236 }
  .decay-3 { fill: #d4dd2c }
  .decay-4 { fill: #f0c419 }
  .decay-5 { fill: #f7a524 }
  .decay-6 { fill: #fb8528 }
  .decay-7 { fill: #ff6838 }
  .decay-8 { fill: #ff5e4d }
  .decay-9 { fill: #ff4a3d }
  .decay-10 { fill: #ff3b30 }
  .boost-1 { fill: #58a6ff }
  .streak-1 { fill: #fbbf24 }
  .streak-2 { fill: #fb923c }
  .streak-3 { fill: #fb7185 }
  .streak-4 { fill: #e879f9 }
  .streak-5 { fill: #c084fc }
  .streak-6 { fill: #34d399 }
  .streak-7 { fill: #facc15 }
  .streak-8 { fill: #2dd4bf }
  .streak-9 { fill: #67e8f9 }
  .streak-strip-1 { stroke: #f59e0b }
  .streak-strip-2 { stroke: #fb923c }
  .streak-strip-3 { stroke: #fb7185 }
  .streak-strip-4 { stroke: #e879f9 }
  .streak-strip-5 { stroke: #a78bfa }
  .streak-strip-6 { stroke: #34d399 }
  .streak-strip-7 { stroke: #facc15 }
  .streak-strip-8, .streak-strip-9 { stroke: url(#boost-rain); stroke-width: 1.4 }
  .sg-1a { stop-color: #f59e0b } .sg-1b { stop-color: #fde047 }
  .sg-2a { stop-color: #fb7185 } .sg-2b { stop-color: #fb923c }
  .sg-3a { stop-color: #e879f9 } .sg-3b { stop-color: #fb7185 }
  .sg-4a { stop-color: #c084fc } .sg-4b { stop-color: #f472b6 }
  .sg-5a { stop-color: #818cf8 } .sg-5b { stop-color: #22d3ee }
  .sg-6a { stop-color: #34d399 } .sg-6b { stop-color: #2dd4bf }
  .sg-7a { stop-color: #f59e0b } .sg-7b { stop-color: #fde047 }
  .lines-accent, .lines-r0 { fill: #2dd4bf }
  .lines-r1 { fill: #ff4d4d }
  .lines-r2 { fill: #e879f9 }
  .lines-r3 { fill: #818cf8 }
  .lines-r4 { fill: #22d3ee }
  .lines-r5 { fill: #34d399 }
  .diff-add, .lines-r4 .diff-add { fill: #3fb950 }
  .diff-del, .lines-r4 .diff-del { fill: #ff7b72 }
  .lines-r5 .diff-add { fill: #34d399 } .lines-r5 .diff-del { fill: #38bdf8 }
  .lines-r3 .diff-add { fill: #c084fc } .lines-r3 .diff-del { fill: #fbbf24 }
  .lines-r2 .diff-add { fill: #fb923c } .lines-r2 .diff-del { fill: #fb7185 }
  .lines-r1 .diff-add { fill: #f59e0b } .lines-r1 .diff-del { fill: #ff3b30 }
  .key { fill: #9198a1 }
  .cycle-1-bg { fill: #2c1d06; stroke: #f59e0b } .cycle-1-txt { fill: #fde68a }
  .cycle-2-bg { fill: #201238; stroke: #a78bfa } .cycle-2-txt { fill: #ddd6fe }
  .cycle-3-bg { fill: #330c18; stroke: #fb7185 } .cycle-3-txt { fill: #fecdd3 }
  .cycle-4-bg { fill: #0b1f2e; stroke: url(#cycle-prism); stroke-width: 1.5 } .cycle-4-txt { fill: #67e8f9 }
}
"""

PET_X, PET_Y = 68, 67  # centre of the pet
TILES_X, TILES_Y, TILE_W, TILE_GAP = 26, 126, 111, 8  # five stat tiles across the card, under the pet
DECAY_Y = TILES_Y + 46 + TILE_GAP
DECAY_WIDTH = 5 * TILE_W + 4 * TILE_GAP
LINES_Y = DECAY_Y + 45 + TILE_GAP
LINES_H = 58
GROWS_Y = LINES_Y + LINES_H + 20  # 20px below the code-lines strip
VISITORS_Y = GROWS_Y + 36  # baseline of the "Last N visitors" header; the board starts 10px below
BOARD_W, BOARD_ROW, GAVE_W, DATE_W = (DECAY_WIDTH - TILE_GAP) // 2, 30, 100, 32  # two tiles/row: login + XP + stacked DD/MM / YYYY box
VISIT_ICONS = {"feed": "🍖", "play": "🎾", "code": "🍝"}
MEDALS = ("🥇", "🥈", "🥉")


def visit_date(when):
    """Format a visit's UTC Unix timestamp as DD/MM/YYYY, or '' for missing/invalid/pre-2000 values."""
    if isinstance(when, bool) or not isinstance(when, (int, float)) or not math.isfinite(when):
        return ""
    if when < 946_684_800 or when > 253_402_300_799:
        return ""
    try:
        t = time.gmtime(when)
    except (OverflowError, OSError, ValueError):
        return ""
    return f"{t.tm_mday:02d}/{t.tm_mon:02d}/{t.tm_year:04d}"


def line(x, y, text, cls="", width=490, px=13, lead="", lead_cls="", no_translate=False):
    """One line of text, squeezed only if it won't fit; `lead` goes in front in the highlight colour."""
    fit = pa._fit_width(lead + text, px, width)
    fit = f' textLength="{fit}" lengthAdjust="spacingAndGlyphs"' if fit else ""
    lead = f'<tspan class="{" ".join(filter(None, ("owner", lead_cls)))}">{escape(lead)}</tspan>' if lead else ""
    tr_attr = ' translate="no"' if no_translate else ""
    return f'<text class="{cls}" x="{x}" y="{y}"{tr_attr}{fit}>{lead}{escape(text)}</text>'


def short(text, px=12, width=84):  # a little under the 100px left in a cell: real glyphs run wider than the estimate
    while pa._fit_width(text, px, width):
        text = text[:-2] + "…"
    return text


_FLAGS = None


def _flags(here):
    global _FLAGS
    if _FLAGS is None:
        _FLAGS = json.loads((here / "flags.json").read_text(encoding="utf8"))["flags"]
    return _FLAGS


def icon(name):
    """A stage's icon as a data: URI, because an SVG inside an <img> can't load other files. None if it has none."""
    p = _pet()
    here, source = Path(__file__).parent, p.ICONS.get(name, "rank:")
    if source.startswith(("rank:", "data:")):  # build_site.py already packed them for the rank page, which has no images/
        return source if source.startswith("data:") else None
    try:
        if source.startswith("devicon:"):
            kind, data = "svg+xml", json.loads((here / "devicons.json").read_text(encoding="utf8"))[source[8:]].encode()
        elif source.startswith("flag:"):
            kind, data = "svg+xml", _flags(here)[source[5:]].encode()
        else:
            kind, data = "png" if source.endswith(".png") else "svg+xml", (here.parents[1] / "images" / source).read_bytes()
    except (OSError, KeyError):
        return None  # the emoji will do
    return f"data:image/{kind};base64,{base64.b64encode(data).decode()}"


def rank_ring(grade):
    """The README's grade as a pet: its letter inside a ring of all nine, lit up to that one. S★ lights and pulses them all."""
    ladder, r = list(pa.RANK_THEMES), 34
    point = lambda turn: f"{PET_X + r * math.sin(math.tau * turn):.1f} {PET_Y - r * math.cos(math.tau * turn):.1f}"  # noqa: E731
    top = ladder.index(grade[0] if "★" in grade else grade)
    arcs = [f'<path d="M{point(i / 9 + .012)} A{r} {r} 0 0 1 {point((i + 1) / 9 - .012)}" fill="none" stroke="{pa.RANK_THEMES[g][3]}" '
            f'stroke-width="{9 if i == top else 6}"{" opacity=\".2\"" if i > top else ""}/>' for i, g in enumerate(ladder)]
    star = [f'<text class="pet-star" x="{PET_X}" y="{PET_Y + 23}" text-anchor="middle">★</text>'] if "★" in grade else []
    glow = [f'<g class="move pulse" filter="url(#glow)">{"".join(arcs)}</g>'] if star else []
    return [*glow, *arcs, f'<text class="pet-grade {grade_class(ladder[top])}" x="{PET_X}" y="{PET_Y + (5 if star else 10)}" '
            f'text-anchor="middle">{ladder[top]}</text>', *star]


def portrait(emoji, name):
    """What the pet looks like: its rank ring, its icon or its emoji."""
    p = _pet()
    if p.ICONS.get(name, "").startswith("rank:"):
        return rank_ring(p.ICONS[name][5:])
    if picture := icon(name):
        return [f'<image class="pet" x="{PET_X - 34}" y="{PET_Y - 34}" width="68" height="68" href="{picture}"/>']
    return [f'<text class="pet" x="{PET_X}" y="{PET_Y}" text-anchor="middle" dominant-baseline="central">{emoji}</text>']


def cycle_pill(lv):
    """Top-right Ascension/Cycle badge pill for Cycle 2+ (★2..★∞); empty on Cycle 1."""
    p = _pet()
    c = p.cycle_of(lv)
    if c <= 1:
        return [], 0
    badge = p.cycle_badge(lv)
    tier = 4 if c >= 50 else 3 if c >= 10 else 2 if c >= 5 else 1
    est_w = sum((13.0 if ch in "MWmw★" else 10.2 if "A" <= ch <= "Z" else 4.8 if ch in pa._NARROW else 8.4) * (11.0 / 16.0)
                for ch in badge)
    pill_w = max(40, min(116, math.ceil(est_w + 18)))
    pill_w += pill_w % 2  # keep pill center on an exact integer pixel
    px, py, ph = 614 - pill_w, 21, 22
    fit = pa._fit_width(badge, 11, pill_w - 14)
    fit_attr = f' textLength="{fit}" lengthAdjust="spacingAndGlyphs"' if fit else ""
    defs = [
        '<defs><linearGradient id="cycle-prism" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0" stop-color="#06b6d4"/><stop offset=".35" stop-color="#8b5cf6"/>'
        '<stop offset=".7" stop-color="#ec4899"/><stop offset="1" stop-color="#f59e0b"/>'
        '</linearGradient></defs>'
    ] if tier == 4 else []
    parts = [
        *defs,
        f'<rect class="cycle-pill cycle-{tier}-bg" x="{px + .5:.1f}" y="{py + .5:.1f}" width="{pill_w - 1}" height="{ph - 1}" rx="11"/>',
        f'<text class="cycle-txt cycle-{tier}-txt" x="{px + pill_w // 2}" y="{py + 15}" text-anchor="middle"{fit_attr}>{escape(badge)}</text>',
    ]
    return parts, pill_w


def meter(lv, done, glow):
    """The XP bar. A Bug gets a flat bar in its colour; each stage up unlocks a gradient toward the next stage's
    colour, then a gloss, a shimmer, a glow, a pulsing glow, and finally a scrolling rainbow with sparkles. Hunger dims it all."""
    p = _pet()
    _, idx = p.stage_cycle(lv)
    fx = {effect for effect, at in p.BAR_FX.items() if lv >= at}
    start = p.LOOKS[p.STAGES[idx][2]][0]
    nxt_idx = 1 if idx == len(p.STAGES) - 1 else idx + 1
    end = p.LOOKS[p.STAGES[nxt_idx][2]][0] if "gradient" in fx else start
    colours = p.RAINBOW if "rainbow" in fx else (start, end)
    stops = "".join(f'<stop offset="{i / (len(colours) - 1):.3g}" stop-color="{c}"/>' for i, c in enumerate(colours))
    width = round(300 * done)
    bar = f'x="128" y="76" width="{width}" height="10" rx="5"'
    out = [
        "<defs>",
        f'<linearGradient id="grow" gradientUnits="userSpaceOnUse" x1="128" x2="428" y1="0" y2="0" '
        f'spreadMethod="repeat">{stops}</linearGradient>',
        '<linearGradient id="shine"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
        '<stop offset=".5" stop-color="#fff" stop-opacity=".7"/><stop offset="1" stop-color="#fff" stop-opacity="0"/>'
        "</linearGradient>",
        f"<clipPath id=\"fill\"><rect {bar}/></clipPath>",
        '<filter id="glow" x="-20%" y="-150%" width="140%" height="400%"><feGaussianBlur stdDeviation="3"/></filter>',
        "</defs>",
        '<rect class="track" x="128" y="76" width="300" height="10" rx="5"/>',
        f'<g class="meter" opacity="{glow}">',
    ]
    if "glow" in fx:
        out.append(f'<rect{' class="move pulse"' if "pulse" in fx else ""} {bar} fill="url(#grow)" filter="url(#glow)"/>')
    out.append(f'<rect class="bar" {bar} fill="url(#grow)"/>')
    # The moving layers sit in a clipped group: a clip on the moving rect itself would slide along with it
    layers = []
    if "rainbow" in fx:
        layers.append('<rect class="move rain" x="128" y="76" width="600" height="10" fill="url(#grow)"/>')
    if "gloss" in fx:
        layers.append(f'<rect class="gloss" x="128" y="77" width="{width}" height="3" fill="#fff" fill-opacity=".35"/>')
    if "shimmer" in fx:
        layers.append('<rect class="move shine" x="68" y="76" width="60" height="10" fill="url(#shine)"/>')
    if layers:
        out += ['<g clip-path="url(#fill)">', *layers, "</g>"]
    if "rainbow" in fx and width >= 30:
        out += [f'<text class="move spark" x="{128 + round(width * f) - 6}" y="86" style="animation-delay:-{d}s">✨</text>'
                for f, d in ((.2, 0), (.5, .5), (.8, 1.1))]
    return out + ["</g>"]


def decay_meter(decay_pct, streak=0):
    """Horizontal activity bar showing Pet decay (×1.0 green → ×0.0 blood red across 11 steps),
    1-day/post-AFK Pet boost (crisp blue full bar), and 2d+ consecutive Pet streak (special fiery/prismatic tiers)."""
    p = _pet()
    dec = p._clean_decay(decay_pct)
    st = p._clean_streak(streak) if dec < 0 else 0
    left = TILES_X + 10
    track = DECAY_WIDTH - 20
    bar_y = DECAY_Y + 28
    fx = ()
    strip_cls = "decay-strip"
    if dec < 0 and st >= 2:
        heading = "🔥 Pet streak"
        _, tone, fx = next(row for row in p.STREAK_TIERS if st >= row[0])
        tier_num = tone.split("-")[1]
        strip_cls = f"decay-strip streak-strip-{tier_num}"
        bar_w = track
        status = f"{p.decay_text(dec)} · {p.streak_days_text(st)} Pet Streak"
    elif dec < 0:
        heading = "Pet boost"
        tone = "boost-1"
        bar_w = track
        status = f"{p.decay_text(dec)} · Boost"
    else:
        heading = "Pet decay"
        tone = f"decay-{dec}"
        bar_w = round(track * (p.DECAY_MAX - dec) / p.DECAY_MAX)
        if dec == 0:
            status = "×1.0 · Full XP"
        elif dec == p.DECAY_MAX:
            status = "×0.0 · Dormant (feed to reopen)"
        elif dec == 1:
            status = f"{p.decay_text(dec)} · 1 day to ×1.0"
        else:
            status = f"{p.decay_text(dec)} · {dec} days to ×1.0"
    fit = pa._fit_width(status, 14, track - 150)
    fit_attr = f' textLength="{fit}" lengthAdjust="spacingAndGlyphs"' if fit else ""
    if not fx:
        return [
            f'<rect class="{strip_cls}" x="{TILES_X + .5}" y="{DECAY_Y + .5}" width="{DECAY_WIDTH - 1}" height="45" rx="6"/>',
            line(left, DECAY_Y + 19, heading, "head", px=14),
            f'<text class="decay-status {tone}" x="{left + track}" y="{DECAY_Y + 19}" text-anchor="end"{fit_attr}>{escape(status)}</text>',
            f'<rect class="track" x="{left}" y="{bar_y}" width="{track}" height="8" rx="4"/>',
            f'<rect class="decay-fill {tone}" x="{left}" y="{bar_y}" width="{bar_w}" height="8" rx="4"/>',
        ]
    defs = [f'<clipPath id="boost-clip"><rect x="{left}" y="{bar_y}" width="{bar_w}" height="8" rx="4"/></clipPath>']
    fill_url = None
    if "rainbow" in fx:
        stops = "".join(f'<stop offset="{i / (len(p.RAINBOW) - 1):.3g}" stop-color="{c}"/>'
                        for i, c in enumerate(p.RAINBOW))
        defs.append(f'<linearGradient id="boost-rain" gradientUnits="userSpaceOnUse" x1="{left}" x2="{left + 300}" '
                    f'y1="0" y2="0" spreadMethod="repeat">{stops}</linearGradient>')
        fill_url = "url(#boost-rain)"
    elif "gradient" in fx:
        tier_num = tone.split("-")[1]
        defs.append(f'<linearGradient id="boost-grad" x1="0" y1="0" x2="1" y2="0">'
                    f'<stop offset="0" class="sg-{tier_num}a"/><stop offset="1" class="sg-{tier_num}b"/></linearGradient>')
        fill_url = "url(#boost-grad)"
    if "shimmer" in fx:
        defs.append('<linearGradient id="boost-shine"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
                    '<stop offset=".5" stop-color="#fff" stop-opacity=".65"/>'
                    '<stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>')
    if "glow" in fx:
        defs.append('<filter id="boost-glow" x="-10%" y="-150%" width="120%" height="400%">'
                    '<feGaussianBlur stdDeviation="2.5"/></filter>')
    bar_fill_attr = f' fill="{fill_url}"' if fill_url else ""
    parts = [
        f'<defs>{"".join(defs)}</defs>',
        f'<rect class="{strip_cls}" x="{TILES_X + .5}" y="{DECAY_Y + .5}" width="{DECAY_WIDTH - 1}" height="45" rx="6"/>',
        line(left, DECAY_Y + 19, heading, "head", px=14),
        f'<text class="decay-status {tone}" x="{left + track}" y="{DECAY_Y + 19}" text-anchor="end"{fit_attr}>{escape(status)}</text>',
        f'<rect class="track" x="{left}" y="{bar_y}" width="{track}" height="8" rx="4"/>',
    ]
    if "glow" in fx:
        pulse_cls = ' class="fx move pulse"' if "pulse" in fx else ' class="fx"'
        parts.append(f'<rect{pulse_cls} x="{left}" y="{bar_y}" width="{bar_w}" height="8" rx="4"{bar_fill_attr} filter="url(#boost-glow)"/>')
    parts.append(f'<rect class="decay-fill {tone}" x="{left}" y="{bar_y}" width="{bar_w}" height="8" rx="4"{bar_fill_attr}/>')
    layers = []
    if "rainbow" in fx:
        layers.append(f'<rect class="move rain" x="{left}" y="{bar_y}" width="900" height="8" fill="url(#boost-rain)"/>')
    if "gloss" in fx:
        layers.append(f'<rect class="gloss" x="{left}" y="{bar_y + 1}" width="{bar_w}" height="2.5" fill="#fff" fill-opacity=".32"/>')
    if "shimmer" in fx:
        layers.append(f'<rect class="move boost-shine" x="{left - 80}" y="{bar_y}" width="80" height="8" fill="url(#boost-shine)"/>')
    if layers:
        parts.append(f'<g class="fx" clip-path="url(#boost-clip)">{"".join(layers)}</g>')
    return parts


# Code-lines bar & status themes by additions:deletions ratio (exact int math, no float overflow):
# (min added %, CSS class)
LINES_RATIOS = (
    (90, "lines-r5"),  # 90:10 – 100:0 (Pure Builder: emerald + sky)
    (70, "lines-r4"),  # 70:30 – 89:11 (Feature Growth: teal accent, green + coral)
    (45, "lines-r3"),  # 45:55 – 69:31 (Balanced Refactor: indigo accent, violet + gold)
    (20, "lines-r2"),  # 20:80 – 44:56 (Heavy Cleanup: fuchsia accent, orange + ruby)
    (0,  "lines-r1"),  #  0:100 – 19:81 (Demolition: crimson accent, amber + blazing red)
)


def lines_ratio_class(added, removed):
    """Pick the code-lines color theme from the added:removed ratio using exact integer arithmetic."""
    total = added + removed
    if total <= 0:
        return "lines-r0"
    for pct, cls in LINES_RATIOS:
        if added * 100 >= pct * total:
            return cls
    return "lines-r1"


def lines_meter(lines):
    """Horizontal code-lines bonus strip below Pet decay/boost: shows +added, −removed, Total lines modified,
    bonus, and ratio-themed diff bar."""
    p = _pet()
    added, removed = p._clean_lines(lines)
    total = added + removed
    left = TILES_X + 10
    track = DECAY_WIDTH - 20
    ratio_cls = lines_ratio_class(added, removed)
    exact = lambda value: infinite_number.format_readable(value, threshold=10**12)  # noqa: E731
    status = f"{p.lines_bonus_text((added, removed))} · Code bonus"
    status_fit = pa._fit_width(status, 14, track - 170)
    status_attr = f' textLength="{status_fit}" lengthAdjust="spacingAndGlyphs"' if status_fit else ""
    if total == 0:
        diff_el = f'<text class="muted lines-diff {ratio_cls}" x="{left}" y="{LINES_Y + 35}">No code lines counted yet</text>'
    else:
        add_txt, del_txt = f"+{exact(added)} added", f"−{exact(removed)} removed"
        diff_fit = pa._fit_width(f"{add_txt} · {del_txt}", 12, 285)
        diff_attr = f' textLength="{diff_fit}" lengthAdjust="spacingAndGlyphs"' if diff_fit else ""
        diff_el = (f'<text class="muted lines-diff {ratio_cls}" x="{left}" y="{LINES_Y + 35}"{diff_attr}>'
                   f'<tspan class="diff-add">{escape(add_txt)}</tspan> · '
                   f'<tspan class="diff-del">{escape(del_txt)}</tspan></text>')
    total_txt = "Total lines modified: 1 line" if total == 1 else f"Total lines modified: {exact(total)} lines"
    tot_fit = pa._fit_width(total_txt, 12, 270)
    tot_attr = f' textLength="{tot_fit}" lengthAdjust="spacingAndGlyphs"' if tot_fit else ""
    bar_y = LINES_Y + 43
    bar_parts = [
        f'<defs><clipPath id="lines-clip"><rect x="{left}" y="{bar_y}" width="{track}" height="8" rx="4"/></clipPath></defs>',
        f'<rect class="track" x="{left}" y="{bar_y}" width="{track}" height="8" rx="4"/>',
    ]
    if total > 0:
        if added == 0:
            add_w, del_w = 0, track
        elif removed == 0:
            add_w, del_w = track, 0
        else:
            # Exact integer math so 10^1000+ line counts never trigger int->float OverflowError.
            add_w = min(track - 2, max(2, (track * added + total // 2) // total))
            del_w = track - add_w
        segs = []
        if add_w:
            segs.append(f'<rect class="diff-add" x="{left}" y="{bar_y}" width="{add_w}" height="8"/>')
        if del_w:
            segs.append(f'<rect class="diff-del" x="{left + add_w}" y="{bar_y}" width="{del_w}" height="8"/>')
        bar_parts.append(f'<g class="lines-bar {ratio_cls}" clip-path="url(#lines-clip)">{"".join(segs)}</g>')
    return [
        f'<rect class="lines-strip" x="{TILES_X + .5}" y="{LINES_Y + .5}" width="{DECAY_WIDTH - 1}" height="{LINES_H - 1}" rx="6"/>',
        line(left, LINES_Y + 19, "Code lines", "head", width=160, px=14),
        f'<text class="lines-status lines-accent {ratio_cls}" x="{left + track}" y="{LINES_Y + 19}" text-anchor="end"{status_attr}>{escape(status)}</text>',
        diff_el,
        f'<text class="muted lines-total" x="{left + track}" y="{LINES_Y + 35}" text-anchor="end"{tot_attr}>{escape(total_txt)}</text>',
        *bar_parts,
    ]


def render(state, now, *, payout_decay=None, payout_streak=None):
    p = _pet()
    lv = p.level(state["xp"])
    emoji, name = p.stage(lv)
    low, high = 10 * lv * lv, 10 * (lv + 1) ** 2
    done = (state["xp"] - low) / (high - low)
    feeling = p.mood(state, now)
    tier = p.hunger(state, now)
    # The rank preview shows the rate that paid for this feed, alongside the resulting XP.
    dec = p.current_decay(state, now) if payout_decay is None else payout_decay
    st = (p.current_streak(state, now) if payout_streak is None else p._clean_streak(payout_streak)) if dec < 0 else 0
    glow = (1, .85, .6, .4)[tier] if tier is not None else .6
    owner = state.get("owner")
    # The multiplier folds GitHub achievements directly into the owner's rank + contributions multiplier (no extra strip)
    mult = (p.times(p.multiplier(state.get("score", 100.0), state.get("seen", ()))
                    * p.badges_bonus_num(state.get("badges")) / p.BADGE_ONE) if owner else "×1.0")
    grows = ("'s GitHub activity sets the multiplier; visitors bring their own rank" if owner
             else "Grows when it's fed; visitors' rank and contributions multiply their XP")
    # Visitor board: two tiles a row. Each tile shows its icon (or rank medal on Top 10), @login in its rank colour,
    # +XP earned (tinted by crit tier when a lucky/mega/mythic/ultra crit lands), and a compact 2-line stacked date
    # mini-box (DD/MM over YYYY) on the right. When paid top visits exist, the same box crossfades between
    # "Last N visitors" and "Top N visits" (zero added card height).
    has_ultra = False

    def visitor(i, entry, *, ranked=False):
        nonlocal has_ultra
        user, action = entry[0], entry[1]
        when = entry[2] if len(entry) > 2 else None
        grade = entry[3] if len(entry) > 3 else None
        grade = grade or (state.get("rank") if user == owner else None)
        tint = f' class="{grade_class(grade)}"' if grade_class(grade) else ""
        given = (p._entry_pure_xp(entry) if ranked else
                 (entry[4] if len(entry) > 4 and type(entry[4]) is int and entry[4] >= 0 else None))
        crit_cls = p.crit_style(entry[6]) if len(entry) > 6 else ""
        # What they gave (saved since the pet started handing out random food and toys); older visits get the default
        if ranked:
            lead_mark = MEDALS[i] if i < len(MEDALS) else f'<tspan class="rank-num">#{i + 1}</tspan>'
        else:
            lead_mark = entry[5] if len(entry) > 5 and entry[5] in {*p.FOODS, *p.SPORTS, *VISIT_ICONS.values()} else VISIT_ICONS.get(action, "🍖")
        gave = "–" if given is None else f"+{p.number(given)} XP"
        when_txt = visit_date(when)
        x, top = TILES_X + (BOARD_W + TILE_GAP) * (i % 2), VISITORS_Y + 10 + BOARD_ROW * (i // 2)
        date_x = x + BOARD_W - 4 - DATE_W
        if when_txt:
            xp_x = date_x - 8
            xp_room = GAVE_W
        else:
            xp_x = x + BOARD_W - 10
            xp_room = GAVE_W + 32
        fit = pa._fit_width(gave, 12, xp_room)
        # Estimate how wide the XP label actually draws (600-weight tabular numerals) so short payouts leave
        # room for longer logins, while bold .rank-* logins keep a 0.82 safety margin and never touch giant XP.
        gave_used = xp_room if fit else min(xp_room, sum((13.0 if c in "MWmw" else 10.2 if "A" <= c <= "Z" else 4.8 if c in pa._NARROW else 8.4) * (12.0 / 16.0) for c in gave) * 1.08 + 4)
        name_room = max(44, int((xp_x - gave_used - (x + 29) - 8) * 0.82))
        fit = f' textLength="{fit}" lengthAdjust="spacingAndGlyphs"' if fit else ""
        tile_cls = f"tile tile-{crit_cls}" if crit_cls else "tile"
        gave_cls = f"gave crit-{crit_cls}" if crit_cls else "gave diff-add"
        parts = []
        if crit_cls == "ultra":
            has_ultra = True
            cid = f"uclip-{'t' if ranked else 'r'}-{i}"
            # Outer celestial halo + prismatic aurora card + clipped holographic sheen sweep & vector starlight glints
            s1x, s1y = (date_x - 5) if when_txt else (x + BOARD_W - 9), top + 5
            s2x, s2y = x + 6, top + 21
            parts += [
                f'<defs><clipPath id="{cid}"><rect x="{x + .5}" y="{top + .5}" width="{BOARD_W - 1}" height="25" rx="6"/></clipPath></defs>',
                f'<rect class="fx" x="{x + .5}" y="{top + .5}" width="{BOARD_W - 1}" height="25" rx="6" fill="none" stroke="url(#ultra-stroke)" stroke-width="2.2" opacity=".45" filter="url(#ultra-glow)"/>',
                f'<rect class="{tile_cls}" x="{x + .5}" y="{top + .5}" width="{BOARD_W - 1}" height="25" rx="6"/>',
                f'<g class="fx" clip-path="url(#{cid})">'
                f'<polygon class="move ultra-shine" points="{x - 52},{top} {x - 16},{top} {x - 32},{top + 26} {x - 68},{top + 26}" fill="url(#ultra-sheen)"/>'
                f'<path class="move spark ultra-star" d="M{s1x},{s1y - 3.5} L{s1x + 1},{s1y - 1} L{s1x + 3.5},{s1y} L{s1x + 1},{s1y + 1} L{s1x},{s1y + 3.5} L{s1x - 1},{s1y + 1} L{s1x - 3.5},{s1y} L{s1x - 1},{s1y - 1} Z"/>'
                f'<path class="move spark ultra-star" style="animation-delay:-.8s" d="M{s2x},{s2y - 2.6} L{s2x + .75},{s2y - .75} L{s2x + 2.6},{s2y} L{s2x + .75},{s2y + .75} L{s2x},{s2y + 2.6} L{s2x - .75},{s2y + .75} L{s2x - 2.6},{s2y} L{s2x - .75},{s2y - .75} Z"/>'
                f'</g>',
            ]
        else:
            parts.append(f'<rect class="{tile_cls}" x="{x + .5}" y="{top + .5}" width="{BOARD_W - 1}" height="25" rx="6"/>')
        parts += [
            f'<text class="muted who" x="{x + 9}" y="{top + 17}">{lead_mark}'
            f'<tspan x="{x + 29}"{tint}>{escape(short("@" + user, width=name_room))}</tspan></text>',
            f'<text class="{gave_cls}" x="{xp_x}" y="{top + 17}" text-anchor="end"{fit}>{escape(gave)}</text>',
        ]
        if when_txt:
            day_mon, year = when_txt.rsplit("/", 1)
            date_cx = date_x + DATE_W // 2
            parts += [
                f'<rect class="date-box" x="{date_x + .5}" y="{top + 3.5}" width="{DATE_W - 1}" height="19" rx="4"/>',
                f'<text class="muted visit-day" x="{date_cx}" y="{top + 11}" text-anchor="middle">{day_mon}</text>',
                f'<text class="muted visit-year" x="{date_cx}" y="{top + 20}" text-anchor="middle">{year}</text>',
            ]
        return parts

    shown = state["recent"][:p.RECENT]
    top_shown = p._seed_top(state)[:p.RECENT]
    has_top = bool(shown and top_shown)
    recent_heading = (f"🐾 Last {len(shown)} visitor{'s' * (len(shown) > 1)}" if shown
                      else "Nobody has visited yet. Open an issue titled pet: feed")
    if has_top:
        recent_items = [part for i, entry in enumerate(shown) for part in visitor(i, entry, ranked=False)]
        top_items = [part for i, entry in enumerate(top_shown) for part in visitor(i, entry, ranked=True)]
        top_heading = f"🏆 Top {len(top_shown)} visit{'s' * (len(top_shown) > 1)}"
        dots_recent = (f'<g class="board-dots" aria-hidden="true">'
                       f'<circle class="board-dot-on" cx="602" cy="{VISITORS_Y - 5}" r="2.5"/>'
                       f'<circle class="board-dot" cx="611" cy="{VISITORS_Y - 5}" r="2.5"/></g>')
        dots_top = (f'<g class="board-dots" aria-hidden="true">'
                    f'<circle class="board-dot" cx="602" cy="{VISITORS_Y - 5}" r="2.5"/>'
                    f'<circle class="board-dot-on" cx="611" cy="{VISITORS_Y - 5}" r="2.5"/></g>')
        hint = f'<text class="muted board-hint" x="614" y="{VISITORS_Y}" text-anchor="end">Top 10 on the website</text>'
        board_section = [
            '<g class="board-page board-recent">',
            line(26, VISITORS_Y, recent_heading, "head", width=440, px=14),
            dots_recent,
            hint,
            *recent_items,
            '</g>',
            '<g class="board-page board-top">',
            line(26, VISITORS_Y, top_heading, "head", width=550, px=14),
            dots_top,
            *top_items,
            '</g>',
        ]
    else:
        recent_items = [part for i, entry in enumerate(shown) for part in visitor(i, entry, ranked=False)]
        board_section = [
            line(26, VISITORS_Y, recent_heading, "head", width=588, px=14),
            *recent_items,
        ]
    # Total XP (everything ever farmed) and level XP (progress inside this level, which is what the bar shows)
    # are kept apart, so 1,846,901 / 1,849,000 can't read as "almost there" next to a 75% bar.
    exact = lambda value: infinite_number.format_readable(value, threshold=10**12)  # noqa: E731
    lv_txt = p.level_number(lv)
    next_lv_txt = p.level_number(lv + 1)
    # Past a billion, level+1 reads the same as the level ("999 Centillion"), so just say "the next level"
    target = "level " + next_lv_txt if next_lv_txt != lv_txt else "the next level"
    stats = (("Total XP farmed", exact(state["xp"])), ("🍖 Fed", p.number(state["feeds"])),
             ("🎾 Played", p.number(state["plays"])), ("XP multiplier", mult), ("Level bonus", p.bonus_text(lv)))
    tiles = []
    for i, (key, value) in enumerate(stats):
        x = TILES_X + i * (TILE_W + TILE_GAP)
        tiles += [f'<rect class="tile" x="{x + .5}" y="{TILES_Y + .5}" width="{TILE_W - 1}" height="45" rx="6"/>',
                  line(x + 10, TILES_Y + 17, key, "key", width=TILE_W - 20, px=11),
                  line(x + 10, TILES_Y + 37, value, "value", width=TILE_W - 20, px=17)]
    # The card ends just under the board's last row, never a blank strip (Top 10 shares the exact same height)
    board_rows = max((len(shown) + 1) // 2, (len(top_shown) + 1) // 2 if has_top else 0)
    height = VISITORS_Y + BOARD_ROW * board_rows + 20 if shown else VISITORS_Y + 20
    decay_note = f" Activity multiplier {p.decay_text(dec)}." if dec else ""
    ultra_defs = [
        '<defs>'
        '<linearGradient id="ultra-stroke" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0" stop-color="#06b6d4"/>'
        '<stop offset=".25" stop-color="#8b5cf6"/>'
        '<stop offset=".5" stop-color="#ec4899"/>'
        '<stop offset=".75" stop-color="#f59e0b"/>'
        '<stop offset="1" stop-color="#10b981"/>'
        '</linearGradient>'
        '<linearGradient id="ultra-bg" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0" class="ultra-bg-a"/>'
        '<stop offset=".55" class="ultra-bg-b"/>'
        '<stop offset="1" class="ultra-bg-c"/>'
        '</linearGradient>'
        '<linearGradient id="ultra-sheen" x1="0" y1="0" x2="1" y2="0">'
        '<stop offset="0" stop-color="#fff" stop-opacity="0"/>'
        '<stop offset=".5" stop-color="#fff" stop-opacity=".42"/>'
        '<stop offset="1" stop-color="#fff" stop-opacity="0"/>'
        '</linearGradient>'
        '<filter id="ultra-glow" x="-6%" y="-40%" width="112%" height="180%">'
        '<feGaussianBlur stdDeviation="1.6"/>'
        '</filter>'
        '</defs>'
    ] if has_ultra else []
    badge = p.cycle_badge(lv)
    cycle_parts, pill_w = cycle_pill(lv)
    name_w = (486 - pill_w - 10) if pill_w else 490
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="640" height="{height}" viewBox="0 0 640 {height}" role="img">',
        f"<title>README pet: {escape(name)}{f' ({escape(badge)})' if badge else ''}, level {escape(lv_txt)}. {escape(feeling)}{decay_note}</title>",
        f"<style>{p.STYLE}{p.RANK_CSS}</style>",
        *ultra_defs,
        f'<rect class="surface" x="0.5" y="0.5" width="639" height="{height - 1}" rx="10"/>',
        # Centred on the title-to-progress block (y 24-110) and the 26-110 left column, whatever the glyph's width
        *portrait(emoji, name),
        line(128, 38, f"{name} · level {lv_txt}", "name", width=name_w, px=18),
        *cycle_parts,
        line(128, 62, feeling, px=15, no_translate=(name in p.NATIVE_STAGES and tier is not None)),
        *meter(lv, done, glow),
        line(440, 86, f"{exact(high - state['xp'])} XP to {target}", "muted", width=174),
        line(128, 106, f"Level {lv_txt} progress: {exact(state['xp'] - low)} / {exact(high - low)} XP", "muted", px=12),
        *tiles,
        *decay_meter(dec, st),
        *lines_meter(state.get("lines")),
        line(26, GROWS_Y, grows, "muted", width=588, lead=f"@{owner}" if owner else "", lead_cls=grade_class(state.get("rank"))),
        f'<rect class="track" x="26" y="{VISITORS_Y - 20}" width="588" height="1"/>',
        *board_section,
        "</svg>",
    ]) + "\n"
