"""Browser-safe SVG card rendering for the README pet (emojis + brand/stack/game/meme/AI icons + rank rings)."""

import base64
import colorsys
import json
import math
import time
from functools import lru_cache
from html import escape
from pathlib import Path

from metrics import core, infinite_number, rank_card
from pet import rules, stages, store

_DEVICONS = None

BAR_FX = {"gradient": 3, "gloss": 10, "shimmer": 100, "glow": 10**4, "pulse": 10**7, "rainbow": 10**11}
RAINBOW = ("#ef4444", "#f59e0b", "#eab308", "#22c55e", "#06b6d4", "#6366f1", "#d946ef", "#ef4444")


def grade_class(grade):
    return "rank-" + grade.replace("+", "p").replace("-", "m") if grade in rank_card.RANK_THEMES else ""


RANK_CSS = ("".join(f".{grade_class(g)} {{ fill: {theme[2]}; font-weight: 600 }} " for g, theme in rank_card.RANK_THEMES.items()) +
            "@media (prefers-color-scheme: dark) { " +
            "".join(f".{grade_class(g)} {{ fill: {theme[1]} }} " for g, theme in rank_card.RANK_THEMES.items()) + "}")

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
.xp-meta { fill: #59636e; font-size: 12px; font-variant-numeric: tabular-nums }
.xp-pct { fill: #1f2328; font-size: 11px; font-weight: 700; font-variant-numeric: tabular-nums }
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
.decay-0 { fill: #15803d } .decay-1 { fill: #367a14 } .decay-2 { fill: #556b08 } .decay-3 { fill: #745d00 }
.decay-4 { fill: #8a5300 } .decay-5 { fill: #9e4600 } .decay-6 { fill: #b03800 } .decay-7 { fill: #bd2b0e }
.decay-8 { fill: #c61f26 } .decay-9 { fill: #b3141e } .decay-10 { fill: #8e0e18 }
.boost-1 { fill: #0550ae }
.streak-1 { fill: #b45309 } .streak-2 { fill: #c2410c } .streak-3 { fill: #be123c }
.streak-4 { fill: #a21caf } .streak-5 { fill: #6d28d9 } .streak-6 { fill: #047857 }
.streak-7 { fill: #854d0e } .streak-8 { fill: #0f766e } .streak-9 { fill: #9d174d }
.streak-strip-1 { stroke: #d97706 } .streak-strip-2 { stroke: #ea580c } .streak-strip-3 { stroke: #e11d48 }
.streak-strip-4 { stroke: #c026d3 } .streak-strip-5 { stroke: #7c3aed } .streak-strip-6 { stroke: #059669 }
.streak-strip-7 { stroke: #ca8a04 } .streak-strip-8, .streak-strip-9 { stroke: url(#boost-rain); stroke-width: 1.4 }
.sg-1a { stop-color: #d97706 } .sg-1b { stop-color: #f59e0b }
.sg-2a { stop-color: #be123c } .sg-2b { stop-color: #ea580c }
.sg-3a { stop-color: #a21caf } .sg-3b { stop-color: #e11d48 }
.sg-4a { stop-color: #6d28d9 } .sg-4b { stop-color: #c026d3 }
.sg-5a { stop-color: #4338ca } .sg-5b { stop-color: #0891b2 }
.sg-6a { stop-color: #047857 } .sg-6b { stop-color: #0d9488 }
.sg-7a { stop-color: #92400e } .sg-7b { stop-color: #eab308 }
.decay-status, .lines-status { font-weight: 600; font-size: 14px; font-variant-numeric: tabular-nums }
.lines-accent, .lines-r0 { fill: #0f766e }
.lines-r1 { fill: #991b1b } .lines-r2 { fill: #a21caf } .lines-r3 { fill: #4338ca }
.lines-r4 { fill: #0e7490 } .lines-r5 { fill: #047857 }
.lines-diff, .lines-total { font-size: 12px; font-variant-numeric: tabular-nums }
.diff-add, .lines-r4 .diff-add { fill: #1a7f37 } .diff-del, .lines-r4 .diff-del { fill: #cf222e }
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
.boost-chev { animation: chev-fwd 1.2s linear infinite }
.boost-surge { animation: boost-sweep 2.8s cubic-bezier(.4, 0, .2, 1) infinite }
.decay-calm { animation: boost-sweep 4.6s ease-in-out infinite }
.decay-warn { animation: chev-rev 2.2s linear infinite }
.lines-stream { animation: lines-drift 2.8s cubic-bezier(.4, 0, .2, 1) infinite }
.lines-seam { animation: seam-beat 2.8s ease-in-out infinite }
.spark { animation-name: twinkle; animation-duration: 1.6s }
.pulse { animation-name: twinkle; animation-duration: 2.4s; animation-timing-function: ease-in-out }
@keyframes rain { to { transform: translateX(-300px) } }
@keyframes sweep { 70%, 100% { transform: translateX(600px) } }
@keyframes boost-sweep { 70%, 100% { transform: translateX(700px) } }
@keyframes chev-fwd { from { transform: translateX(0) } to { transform: translateX(24px) } }
@keyframes chev-rev { from { transform: translateX(0) } to { transform: translateX(-16px) } }
@keyframes lines-drift { 0% { transform: translateX(0) } 64%, 100% { transform: translateX(var(--dx)) } }
@keyframes seam-beat { 0%, 44%, 100% { opacity: .28 } 60% { opacity: .95 } }
@keyframes twinkle { 50% { opacity: .15 } }
@media (prefers-reduced-motion: reduce) {
  .move, .boost-chev, .boost-surge, .decay-calm, .decay-warn, .lines-stream, .lines-seam, .board-recent, .board-top { animation: none }
  .shine, .boost-shine, .boost-surge, .decay-calm, .lines-stream { opacity: 0 }
  .lines-seam { opacity: .45 }
  .board-recent { opacity: 1 }
  .board-top, .board-dots { display: none }
  .board-hint { display: inline }
}
@media (prefers-color-scheme: dark) {
  text { fill: #e6edf3 }
  .surface { fill: #0d1117; stroke: #30363d }
  .muted, .key, .xp-meta { fill: #9198a1 }
  .xp-pct { fill: #f0f6fc }
  .owner, .board-dot-on { fill: #4493f8 }
  .board-dot, .track { fill: #30363d }
  .decay-strip, .lines-strip, .tile { fill: #161b22; stroke: #30363d }
  .date-box { fill: #0d1117; fill-opacity: .68; stroke: #30363d; stroke-width: .75 }
  .crit-lucky { fill: #facc15 } .crit-mega { fill: #fb923c } .crit-mythic { fill: #f0abfc } .crit-ultra { fill: #67e8f9 }
  .tile-lucky { stroke: #ca8a04 } .tile-mega { stroke: #ea580c } .tile-mythic { stroke: #d946ef }
  .tile-ultra { fill: url(#ultra-bg); stroke: url(#ultra-stroke); stroke-width: 1.6 }
  .ultra-bg-a { stop-color: #0b2239 } .ultra-bg-b { stop-color: #21133b } .ultra-bg-c { stop-color: #2b1d0c }
  .ultra-star { fill: #67e8f9; opacity: .9 }
  .decay-0 { fill: #3fb950 } .decay-1 { fill: #6bd443 } .decay-2 { fill: #9be236 } .decay-3 { fill: #d4dd2c }
  .decay-4 { fill: #f0c419 } .decay-5 { fill: #f7a524 } .decay-6 { fill: #fb8528 } .decay-7 { fill: #ff6838 }
  .decay-8 { fill: #ff5e4d } .decay-9 { fill: #ff4a3d } .decay-10 { fill: #ff3b30 }
  .boost-1 { fill: #58a6ff }
  .streak-1 { fill: #fbbf24 } .streak-2 { fill: #fb923c } .streak-3 { fill: #fb7185 }
  .streak-4 { fill: #e879f9 } .streak-5 { fill: #c084fc } .streak-6 { fill: #34d399 }
  .streak-7 { fill: #facc15 } .streak-8 { fill: #2dd4bf } .streak-9 { fill: #67e8f9 }
  .streak-strip-1 { stroke: #f59e0b } .streak-strip-2 { stroke: #fb923c } .streak-strip-3 { stroke: #fb7185 }
  .streak-strip-4 { stroke: #e879f9 } .streak-strip-5 { stroke: #a78bfa } .streak-strip-6 { stroke: #34d399 }
  .streak-strip-7 { stroke: #facc15 } .streak-strip-8, .streak-strip-9 { stroke: url(#boost-rain); stroke-width: 1.4 }
  .sg-1a { stop-color: #f59e0b } .sg-1b { stop-color: #fde047 }
  .sg-2a { stop-color: #fb7185 } .sg-2b { stop-color: #fb923c }
  .sg-3a { stop-color: #e879f9 } .sg-3b { stop-color: #fb7185 }
  .sg-4a { stop-color: #c084fc } .sg-4b { stop-color: #f472b6 }
  .sg-5a { stop-color: #818cf8 } .sg-5b { stop-color: #22d3ee }
  .sg-6a { stop-color: #34d399 } .sg-6b { stop-color: #2dd4bf }
  .sg-7a { stop-color: #f59e0b } .sg-7b { stop-color: #fde047 }
  .lines-accent, .lines-r0 { fill: #2dd4bf }
  .lines-r1 { fill: #ff4d4d } .lines-r2 { fill: #e879f9 } .lines-r3 { fill: #818cf8 }
  .lines-r4 { fill: #22d3ee } .lines-r5 { fill: #34d399 }
  .diff-add, .lines-r4 .diff-add { fill: #3fb950 } .diff-del, .lines-r4 .diff-del { fill: #ff7b72 }
  .lines-r5 .diff-add { fill: #34d399 } .lines-r5 .diff-del { fill: #38bdf8 }
  .lines-r3 .diff-add { fill: #c084fc } .lines-r3 .diff-del { fill: #fbbf24 }
  .lines-r2 .diff-add { fill: #fb923c } .lines-r2 .diff-del { fill: #fb7185 }
  .lines-r1 .diff-add { fill: #f59e0b } .lines-r1 .diff-del { fill: #ff3b30 }
  .cycle-1-bg { fill: #2c1d06; stroke: #f59e0b } .cycle-1-txt { fill: #fde68a }
  .cycle-2-bg { fill: #201238; stroke: #a78bfa } .cycle-2-txt { fill: #ddd6fe }
  .cycle-3-bg { fill: #330c18; stroke: #fb7185 } .cycle-3-txt { fill: #fecdd3 }
  .cycle-4-bg { fill: #0b1f2e; stroke: url(#cycle-prism); stroke-width: 1.5 } .cycle-4-txt { fill: #67e8f9 }
}
"""

PET_X, PET_Y = 68, 67
TILES_X, TILES_Y, TILE_W, TILE_GAP = 26, 126, 111, 8
DECAY_Y = TILES_Y + 46 + TILE_GAP
DECAY_WIDTH = 5 * TILE_W + 4 * TILE_GAP
LINES_Y = DECAY_Y + 45 + TILE_GAP
LINES_H = 58
GROWS_Y = LINES_Y + LINES_H + 20
VISITORS_Y = GROWS_Y + 36
BOARD_W, BOARD_ROW, GAVE_W, DATE_W = (DECAY_WIDTH - TILE_GAP) // 2, 30, 100, 32
VISIT_ICONS = {"feed": "🍖", "play": "🎾", "code": "🍝"}
MEDALS = ("🥇", "🥈", "🥉")
LINES_RATIOS = ((90, "lines-r5"), (70, "lines-r4"), (45, "lines-r3"), (20, "lines-r2"), (0, "lines-r1"))


def visit_date(when):
    if isinstance(when, bool) or not isinstance(when, (int, float)) or not math.isfinite(when):
        return ""
    if when < 946_684_800 or when > 253_402_300_799:
        return ""
    try:
        t = time.gmtime(when)
    except (OverflowError, OSError, ValueError):
        return ""
    return f"{t.tm_mday:02d}/{t.tm_mon:02d}/{t.tm_year:04d}"


def line(x, y, text, cls="", width=490, px=13, lead="", lead_cls="", no_translate=False, anchor=None):
    fit = core._fit_width(lead + text, px, width)
    fit = f' textLength="{fit}" lengthAdjust="spacingAndGlyphs"' if fit else ""
    lead = f'<tspan class="{" ".join(filter(None, ("owner", lead_cls)))}">{escape(lead)}</tspan>' if lead else ""
    tr_attr = ' translate="no"' if no_translate else ""
    anc_attr = f' text-anchor="{anchor}"' if anchor else ""
    return f'<text class="{cls}" x="{x}" y="{y}"{anc_attr}{tr_attr}{fit}>{lead}{escape(text)}</text>'


def short(text, px=12, width=84):
    while core._fit_width(text, px, width):
        text = text[:-2] + "…"
    return text


def _devicons():
    global _DEVICONS
    if _DEVICONS is None:
        _DEVICONS = json.loads((Path(__file__).resolve().parents[1] / "data" / "devicons.json").read_text(encoding="utf8"))
    return _DEVICONS


def icon(name):
    """A stage's icon as a data: URI (SVG/PNG), or None for emoji/rank stages."""
    source = stages.ICONS.get(name, "rank:")
    if source.startswith(("rank:", "data:")):
        return source if source.startswith("data:") else None
    try:
        if source.startswith("devicon:"):
            kind, data = "svg+xml", _devicons()[source[8:]].encode("utf8")
        else:
            kind = "png" if source.endswith(".png") else "svg+xml"
            data = (Path(__file__).resolve().parents[3] / "images" / source).read_bytes()
    except (OSError, KeyError, IndexError):
        return None
    return f"data:image/{kind};base64,{base64.b64encode(data).decode()}"


def rank_ring(grade):
    ladder, r = list(rank_card.RANK_THEMES), 34
    point = lambda turn: f"{PET_X + r * math.sin(math.tau * turn):.1f} {PET_Y - r * math.cos(math.tau * turn):.1f}"
    top = ladder.index(grade[0] if "★" in grade else grade)
    arcs = [f'<path d="M{point(i / 9 + .012)} A{r} {r} 0 0 1 {point((i + 1) / 9 - .012)}" fill="none" stroke="{rank_card.RANK_THEMES[g][3]}" '
            f'stroke-width="{9 if i == top else 6}"{" opacity=\".2\"" if i > top else ""}/>' for i, g in enumerate(ladder)]
    star = [f'<text class="pet-star" x="{PET_X}" y="{PET_Y + 23}" text-anchor="middle">★</text>'] if "★" in grade else []
    glow = [f'<g class="move pulse" filter="url(#glow)">{"".join(arcs)}</g>'] if star else []
    return [*glow, *arcs, f'<text class="pet-grade {grade_class(ladder[top])}" x="{PET_X}" y="{PET_Y + (5 if star else 10)}" '
            f'text-anchor="middle">{ladder[top]}</text>', *star]


def portrait(emoji, name):
    if stages.ICONS.get(name, "").startswith("rank:"):
        return rank_ring(stages.ICONS[name][5:])
    if picture := icon(name):
        return [f'<image class="pet" x="{PET_X - 34}" y="{PET_Y - 34}" width="68" height="68" href="{picture}"/>']
    return [f'<text class="pet" x="{PET_X}" y="{PET_Y}" text-anchor="middle" dominant-baseline="central">{emoji}</text>']


def cycle_pill(lv):
    c = stages.cycle_of(lv)
    if c <= 1:
        return [], 0
    badge = stages.cycle_badge(lv)
    tier = 4 if c >= 8 else 3 if c >= 6 else 2 if c >= 4 else 1
    est_w = sum((13.0 if ch in "MWmw★" else 10.2 if "A" <= ch <= "Z" else 4.8 if ch in core._NARROW else 8.4) * (11.0 / 16.0)
                for ch in badge)
    pill_w = max(40, min(116, math.ceil(est_w + 18)))
    pill_w += pill_w % 2
    px, py, ph = 614 - pill_w, 21, 22
    fit = core._fit_width(badge, 11, pill_w - 14)
    fit_attr = f' textLength="{fit}" lengthAdjust="spacingAndGlyphs"' if fit else ""
    defs = [
        '<defs><linearGradient id="cycle-prism" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0" stop-color="#06b6d4"/><stop offset=".35" stop-color="#8b5cf6"/>'
        '<stop offset=".7" stop-color="#ec4899"/><stop offset="1" stop-color="#f59e0b"/>'
        '</linearGradient></defs>'
    ] if tier == 4 else []
    return [
        *defs,
        f'<rect class="cycle-pill cycle-{tier}-bg" x="{px + .5:.1f}" y="{py + .5:.1f}" width="{pill_w - 1}" height="{ph - 1}" rx="11"/>',
        f'<text class="cycle-txt cycle-{tier}-txt" x="{px + pill_w // 2}" y="{py + 15}" text-anchor="middle"{fit_attr}>{escape(badge)}</text>',
    ], pill_w


def _hex_rgb(code):
    return tuple(int(code[i:i + 2], 16) for i in (1, 3, 5))


def _rgb_hex(rgb):
    return "#{:02x}{:02x}{:02x}".format(*rgb)


def _lerp_rgb(a, b, t):
    return tuple(round(x * (1.0 - t) + y * t) for x, y in zip(a, b))


def _wcag_contrast(a, b):
    def lum(rgb):
        lin = [v / 255.0 / 12.92 if v / 255.0 <= 0.03928 else ((v / 255.0 + 0.055) / 1.055) ** 2.4 for v in rgb]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    l1, l2 = sorted((lum(a), lum(b)), reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)


def _harmonized_ink(bg_rgb, target_cr=5.0):
    """Pick a vivid hue-harmonized bright or deep ink for bg_rgb, pulling toward pure white/black only as needed to guarantee WCAG AA (>= 4.5:1)."""
    r, g, b = (v / 255.0 for v in bg_rgb)
    h, _, s = colorsys.rgb_to_hls(r, g, b)
    if s > 0.15:
        bright_base = tuple(round(v * 255) for v in colorsys.hls_to_rgb((h + 0.36) % 1.0, 0.88, min(0.95, 0.65 + s * 0.3)))
        deep_base = tuple(round(v * 255) for v in colorsys.hls_to_rgb((h + 0.06) % 1.0, 0.11, min(0.95, 0.65 + s * 0.3)))
    else:
        bright_base, deep_base = (240, 246, 252), (17, 24, 39)
    w_cr = _wcag_contrast((255, 255, 255), bg_rgb)
    b_cr = _wcag_contrast((0, 0, 0), bg_rgb)
    want_bright = w_cr >= b_cr
    base, anchor = (bright_base, (255, 255, 255)) if want_bright else (deep_base, (0, 0, 0))
    best_cr = max(w_cr, b_cr)
    need = max(min(4.54, best_cr), min(target_cr, best_cr - 0.005))
    if _wcag_contrast(base, bg_rgb) >= need:
        return base, want_bright
    lo, hi = 0.0, 1.0
    for _ in range(16):
        mid = (lo + hi) / 2
        if _wcag_contrast(_lerp_rgb(base, anchor, mid), bg_rgb) >= need:
            hi = mid
        else:
            lo = mid
    return _lerp_rgb(base, anchor, hi), want_bright


def _bar_pct_ink(sample_rgbs, glow, track_hex):
    """Auto-pick vivid hue-harmonized ink over composited stage colors; add a crisp halo only if a steep split drops worst-case below 4.5:1."""
    track = _hex_rgb(track_hex)
    comps = [_lerp_rgb(track, rgb, glow) for rgb in sample_rgbs]
    mid_comp = comps[len(comps) // 2]
    ink_rgb, want_bright = _harmonized_ink(mid_comp)
    anchor = (255, 255, 255) if want_bright else (0, 0, 0)
    if min(_wcag_contrast(ink_rgb, c) for c in comps) < 4.5:
        w_min = min(_wcag_contrast((255, 255, 255), c) for c in comps)
        b_min = min(_wcag_contrast((0, 0, 0), c) for c in comps)
        want_bright = w_min >= b_min
        anchor = (255, 255, 255) if want_bright else (0, 0, 0)
        lo, hi = 0.0, 1.0
        for _ in range(14):
            mid = (lo + hi) / 2
            if min(_wcag_contrast(_lerp_rgb(ink_rgb, anchor, mid), c) for c in comps) >= 4.54:
                hi = mid
            else:
                lo = mid
        ink_rgb = _lerp_rgb(ink_rgb, anchor, hi)
    worst = min(_wcag_contrast(ink_rgb, c) for c in comps)
    if worst >= 4.5:
        return _rgb_hex(ink_rgb), ""
    halo_col = "#0d1117" if want_bright else "#ffffff"
    return _rgb_hex(anchor), f"paint-order: stroke fill; stroke: {halo_col}; stroke-opacity: .72; stroke-width: 2.2px; stroke-linejoin: round"


def _sample_rainbow(u):
    rb = tuple(_hex_rgb(c) for c in RAINBOW)
    seg = min(max(u, 0.0), 1.0) * (len(rb) - 1)
    i = min(len(rb) - 2, int(seg))
    return _lerp_rgb(rb[i], rb[i + 1], seg - i)


@lru_cache(maxsize=32)
def _rainbow_ink_stops(glow, track_hex):
    """Build per-pixel synced rainbow-ink gradient stops with zero-width polarity steps so contrast stays >= 4.5:1 across all 300px."""
    trk = _hex_rgb(track_hex)
    n = 28
    pts = []
    for k in range(n + 1):
        u = k / n
        ink, pol = _harmonized_ink(_lerp_rgb(trk, _sample_rainbow(u), glow))
        pts.append((u, ink, pol))
    stops = []
    for k, (u, ink, pol) in enumerate(pts):
        if k > 0 and pol != pts[k - 1][2]:
            lo, hi = pts[k - 1][0], u
            for _ in range(12):
                mid = (lo + hi) / 2
                if _harmonized_ink(_lerp_rgb(trk, _sample_rainbow(mid), glow))[1] == pts[k - 1][2]:
                    lo = mid
                else:
                    hi = mid
            u_flip = round((lo + hi) / 2, 4)
            ink_l, _ = _harmonized_ink(_lerp_rgb(trk, _sample_rainbow(lo), glow))
            ink_r, _ = _harmonized_ink(_lerp_rgb(trk, _sample_rainbow(hi), glow))
            stops.append((u_flip, _rgb_hex(ink_l)))
            stops.append((u_flip, _rgb_hex(ink_r)))
        stops.append((round(u, 4), _rgb_hex(ink)))
    return tuple(stops)


def meter(lv, done, glow, pct=None):
    _, idx = stages.stage_cycle(lv)
    fx = {effect for effect, at in BAR_FX.items() if lv >= at}
    start = stages.LOOKS[stages.STAGES[idx][2]][0]
    nxt_idx = 1 if idx == len(stages.STAGES) - 1 else idx + 1
    end = stages.LOOKS[stages.STAGES[nxt_idx][2]][0] if "gradient" in fx else start
    is_rainbow = "rainbow" in fx
    colours = RAINBOW if is_rainbow else (start, end)
    stops = "".join(f'<stop offset="{i / (len(colours) - 1):.3g}" stop-color="{c}"/>' for i, c in enumerate(colours))
    track_w = 486
    done = min(1.0, max(0.0, done))
    width = round(track_w * done)
    bar = f'x="128" y="71" width="{width}" height="18" rx="9"'
    grad_x2 = 428 if is_rainbow else 128 + track_w
    pct_val = max(0, min(99, round(100 * done) if pct is None else int(pct)))
    label_w = 22 if pct_val < 10 else 28
    min_inside = 34 if pct_val < 10 else 42
    inside = width >= min_inside
    tx = (128 + width - 8) if inside else (128 + width + 8)
    anchor = "end" if inside else "start"
    lbl_left = (tx - label_w) if inside else tx
    lbl_right = tx if inside else (tx + label_w)
    pct_defs, pct_style = [], []
    if inside and is_rainbow:
        l_stops = "".join(f'<stop offset="{u:g}" stop-color="{c}"/>' for u, c in _rainbow_ink_stops(glow, "#d1d9e0"))
        d_stops = "".join(f'<stop offset="{u:g}" stop-color="{c}"/>' for u, c in _rainbow_ink_stops(glow, "#30363d"))
        pct_defs = [
            f'<linearGradient id="pct-ink-light" gradientUnits="userSpaceOnUse" x1="128" x2="428" y1="0" y2="0" spreadMethod="repeat">{l_stops}</linearGradient>',
            f'<linearGradient id="pct-ink-dark" gradientUnits="userSpaceOnUse" x1="128" x2="428" y1="0" y2="0" spreadMethod="repeat">{d_stops}</linearGradient>',
            f'<mask id="pct-mask" maskUnits="userSpaceOnUse" x="128" y="71" width="{track_w}" height="18">'
            f'<text class="xp-pct number" style="fill:#fff" x="{tx}" y="83.8" text-anchor="{anchor}">{pct_val}%</text></mask>',
        ]
        pct_style = ["<style>.xp-pct-rain { fill: url(#pct-ink-light) } @media (prefers-color-scheme: dark) { .xp-pct-rain { fill: url(#pct-ink-dark) } }</style>"]
    elif inside:
        s_rgb, e_rgb = _hex_rgb(start), _hex_rgb(end)
        ts = (max(0.0, min(1.0, (width - label_w - 8) / track_w)),
              max(0.0, min(1.0, (width - label_w / 2 - 8) / track_w)),
              max(0.0, min(1.0, (width - 8) / track_w)))
        samples = [_lerp_rgb(s_rgb, e_rgb, t) for t in ts]
        l_ink, l_halo = _bar_pct_ink(samples, glow, "#d1d9e0")
        d_ink, d_halo = _bar_pct_ink(samples, glow, "#30363d")
        l_rule = f"fill: {l_ink}{f'; {l_halo}' if l_halo else ''}"
        d_rule = f"fill: {d_ink}{f'; {d_halo}' if d_halo else '; stroke: none'}"
        pct_style = [f"<style>.xp-pct {{ {l_rule} }} @media (prefers-color-scheme: dark) {{ .xp-pct {{ {d_rule} }} }}</style>"]
    shine_defs = []
    if "shimmer" in fx and inside:
        fade_end = max(128, lbl_left - 2)
        fade_start = max(128, fade_end - 14)
        shine_defs = [
            f'<linearGradient id="shine-fade" gradientUnits="userSpaceOnUse" x1="{fade_start}" x2="{fade_end}" y1="0" y2="0">'
            '<stop offset="0" stop-color="#fff"/><stop offset="1" stop-color="#000"/></linearGradient>',
            f'<mask id="shine-mask" maskUnits="userSpaceOnUse" x="128" y="71" width="{width}" height="18">'
            f'<rect x="128" y="71" width="{fade_start - 128}" height="18" fill="#fff"/>'
            f'<rect x="{fade_start}" y="71" width="{fade_end - fade_start}" height="18" fill="url(#shine-fade)"/></mask>',
        ]
    out = [
        "<defs>",
        f'<linearGradient id="grow" gradientUnits="userSpaceOnUse" x1="128" x2="{grad_x2}" y1="0" y2="0" spreadMethod="repeat">{stops}</linearGradient>',
        '<linearGradient id="shine"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
        '<stop offset=".5" stop-color="#fff" stop-opacity=".7"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>',
        f'<clipPath id="fill"><rect {bar}/></clipPath>',
        *pct_defs,
        *shine_defs,
        '<filter id="glow" x="-20%" y="-150%" width="140%" height="400%"><feGaussianBlur stdDeviation="3"/></filter>',
        "</defs>",
        *pct_style,
        f'<rect class="track" x="128" y="71" width="{track_w}" height="18" rx="9"/>',
        f'<g class="meter" opacity="{glow}">',
    ]
    if "glow" in fx:
        out.append(f'<rect{" class=\"move pulse\"" if "pulse" in fx else ""} {bar} fill="url(#grow)" filter="url(#glow)"/>')
    out.append(f'<rect class="bar" {bar} fill="url(#grow)"/>')
    layers = []
    if is_rainbow:
        layers.append(f'<rect class="move rain" x="128" y="71" width="{track_w + 300}" height="18" fill="url(#grow)"/>')
    if "gloss" in fx:
        layers.append(f'<rect class="gloss" x="128" y="72" width="{width}" height="3.5" fill="#fff" fill-opacity=".35"/>')
    if "shimmer" in fx:
        shine_rect = '<rect class="move shine" x="68" y="71" width="60" height="18" fill="url(#shine)"/>'
        layers.append(f'<g mask="url(#shine-mask)">{shine_rect}</g>' if inside else shine_rect)
    if layers:
        out += ['<g clip-path="url(#fill)">', *layers, "</g>"]
    if is_rainbow and width >= 30:
        for f, d in ((.2, 0), (.5, .5), (.8, 1.1)):
            sx = 128 + round(width * f) - 6
            scx = sx + 6
            if scx < lbl_left - 10 or scx > lbl_right + 10:
                out.append(f'<text class="move spark" x="{sx}" y="84" style="animation-delay:-{d}s">✨</text>')
    if inside and is_rainbow:
        pct_el = [
            f'<g class="fx" mask="url(#pct-mask)"><rect class="move rain xp-pct-rain" x="128" y="71" width="{track_w + 300}" height="18"/></g>',
            f'<text class="xp-pct number" x="{tx}" y="83.8" text-anchor="{anchor}" fill-opacity="0">{pct_val}%</text>',
        ]
    else:
        pct_el = [f'<text class="xp-pct number" x="{tx}" y="83.8" text-anchor="{anchor}">{pct_val}%</text>']
    return out + ["</g>", *pct_el]


def decay_meter(decay_pct, streak=0):
    dec = rules._clean_decay(decay_pct)
    st = rules._clean_streak(streak) if dec < 0 else 0
    left, track, bar_y, fx, strip_cls = TILES_X + 10, DECAY_WIDTH - 20, DECAY_Y + 28, (), "decay-strip"
    if dec < 0 and st >= 2:
        heading = "🔥 Pet streak"
        _, tone, fx = next(row for row in rules.STREAK_TIERS if st >= row[0])
        strip_cls, bar_w = f"decay-strip streak-strip-{tone.split('-')[1]}", track
        status = f"{rules.decay_text(dec)} · {rules.streak_days_text(st)} Pet Streak"
    elif dec < 0:
        heading, tone, bar_w, status = "Pet boost", "boost-1", track, f"{rules.decay_text(dec)} · Boost"
    else:
        heading, tone = "Pet decay", f"decay-{dec}"
        bar_w = round(track * (rules.DECAY_MAX - dec) / rules.DECAY_MAX)
        status = ("×1.0 · Full XP" if dec == 0 else "×0.0 · Dormant (feed to reopen)" if dec == rules.DECAY_MAX
                  else f"{rules.decay_text(dec)} · {'1 day' if dec == 1 else f'{dec} days'} to ×1.0")
    fit = core._fit_width(status, 14, track - 150)
    fit_attr = f' textLength="{fit}" lengthAdjust="spacingAndGlyphs"' if fit else ""
    if bar_w <= 0:
        return [
            f'<rect class="{strip_cls}" x="{TILES_X + .5}" y="{DECAY_Y + .5}" width="{DECAY_WIDTH - 1}" height="45" rx="6"/>',
            line(left, DECAY_Y + 19, heading, "head", px=14),
            f'<text class="decay-status {tone}" x="{left + track}" y="{DECAY_Y + 19}" text-anchor="end"{fit_attr}>{escape(status)}</text>',
            f'<rect class="track" x="{left}" y="{bar_y}" width="{track}" height="8" rx="4"/>',
            f'<rect class="decay-fill {tone}" x="{left}" y="{bar_y}" width="0" height="8" rx="4"/>',
        ]
    defs = [f'<clipPath id="boost-clip"><rect x="{left}" y="{bar_y}" width="{bar_w}" height="8" rx="4"/></clipPath>']
    fill_url = None
    if "rainbow" in fx:
        stops = "".join(f'<stop offset="{i / (len(RAINBOW) - 1):.3g}" stop-color="{c}"/>' for i, c in enumerate(RAINBOW))
        defs.append(f'<linearGradient id="boost-rain" gradientUnits="userSpaceOnUse" x1="{left}" x2="{left + 300}" y1="0" y2="0" spreadMethod="repeat">{stops}</linearGradient>')
        fill_url = "url(#boost-rain)"
    elif "gradient" in fx:
        tn = tone.split("-")[1]
        defs.append(f'<linearGradient id="boost-grad" x1="0" y1="0" x2="1" y2="0"><stop offset="0" class="sg-{tn}a"/><stop offset="1" class="sg-{tn}b"/></linearGradient>')
        fill_url = "url(#boost-grad)"
    is_boost = dec < 0
    is_decaying = dec > 0
    if is_boost:
        defs.append(
            '<pattern id="boost-chev" width="24" height="8" patternUnits="userSpaceOnUse">'
            '<path d="M0 0 L6 0 L10 4 L6 8 L0 8 L4 4 Z M12 0 L18 0 L22 4 L18 8 L12 8 L16 4 Z" fill="#fff" fill-opacity=".22"/></pattern>'
        )
        defs.append(
            '<linearGradient id="boost-shine"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
            '<stop offset=".5" stop-color="#fff" stop-opacity=".62"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>'
        )
    elif is_decaying:
        defs.append(
            '<pattern id="decay-warn" width="16" height="8" patternUnits="userSpaceOnUse">'
            '<path d="M0 8 L8 0 L12 0 L4 8 Z M8 8 L16 0 L16 4 L12 8 Z M0 0 L4 0 L0 4 Z" fill="#fff" fill-opacity=".18"/></pattern>'
        )
    else:
        defs.append(
            '<linearGradient id="decay-calm-grad"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
            '<stop offset=".5" stop-color="#fff" stop-opacity=".38"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>'
        )
    if "glow" in fx:
        defs.append('<filter id="boost-glow" x="-10%" y="-150%" width="120%" height="400%"><feGaussianBlur stdDeviation="2.5"/></filter>')
    bar_fill_attr = f' fill="{fill_url}"' if fill_url else ""
    parts = [
        f'<defs>{"".join(defs)}</defs>',
        f'<rect class="{strip_cls}" x="{TILES_X + .5}" y="{DECAY_Y + .5}" width="{DECAY_WIDTH - 1}" height="45" rx="6"/>',
        line(left, DECAY_Y + 19, heading, "head", px=14),
        f'<text class="decay-status {tone}" x="{left + track}" y="{DECAY_Y + 19}" text-anchor="end"{fit_attr}>{escape(status)}</text>',
        f'<rect class="track" x="{left}" y="{bar_y}" width="{track}" height="8" rx="4"/>',
    ]
    if "glow" in fx:
        parts.append(f'<rect class="{"fx move pulse" if "pulse" in fx else "fx"}" x="{left}" y="{bar_y}" width="{bar_w}" height="8" rx="4"{bar_fill_attr} filter="url(#boost-glow)"/>')
    parts.append(f'<rect class="decay-fill {tone}" x="{left}" y="{bar_y}" width="{bar_w}" height="8" rx="4"{bar_fill_attr}/>')
    layers = []
    if "rainbow" in fx:
        layers.append(f'<rect class="move rain" x="{left}" y="{bar_y}" width="900" height="8" fill="url(#boost-rain)"/>')
    if is_boost:
        dur = "0.8s" if st >= 1000 else "0.95s" if st >= 10 else "1.15s" if st >= 2 else "1.4s"
        layers.append(f'<rect class="boost-chev" style="animation-duration:{dur}" x="{left - 24}" y="{bar_y}" width="{bar_w + 48}" height="8" fill="url(#boost-chev)"/>')
        layers.append(f'<rect class="gloss" x="{left}" y="{bar_y + 1}" width="{bar_w}" height="2.5" fill="#fff" fill-opacity=".32"/>')
        sweep_cls = "move boost-shine" if "shimmer" in fx else "boost-surge"
        layers.append(f'<rect class="{sweep_cls}" x="{left - 84}" y="{bar_y}" width="84" height="8" fill="url(#boost-shine)"/>')
    elif is_decaying:
        layers.append(f'<rect class="decay-warn" x="{left - 16}" y="{bar_y}" width="{bar_w + 32}" height="8" fill="url(#decay-warn)"/>')
        layers.append(f'<rect class="gloss" x="{left}" y="{bar_y + 1}" width="{bar_w}" height="2.2" fill="#fff" fill-opacity=".22"/>')
    else:
        layers.append(f'<rect class="gloss" x="{left}" y="{bar_y + 1}" width="{bar_w}" height="2.2" fill="#fff" fill-opacity=".24"/>')
        layers.append(f'<rect class="decay-calm" x="{left - 90}" y="{bar_y}" width="90" height="8" fill="url(#decay-calm-grad)"/>')
    parts.append(f'<g class="fx" clip-path="url(#boost-clip)">{"".join(layers)}</g>')
    return parts


def lines_ratio_class(added, removed):
    total = added + removed
    if total <= 0:
        return "lines-r0"
    for pct, cls in LINES_RATIOS:
        if added * 100 >= pct * total:
            return cls
    return "lines-r1"


def lines_meter(lines):
    added, removed = rules._clean_lines(lines)
    total, left, track = added + removed, TILES_X + 10, DECAY_WIDTH - 20
    ratio_cls = lines_ratio_class(added, removed)
    exact = lambda value: infinite_number.format_readable(value, threshold=10**12)
    status = f"{rules.lines_bonus_text((added, removed))} · Code bonus"
    status_fit = core._fit_width(status, 14, track - 170)
    status_attr = f' textLength="{status_fit}" lengthAdjust="spacingAndGlyphs"' if status_fit else ""
    if total == 0:
        diff_el = f'<text class="muted lines-diff {ratio_cls}" x="{left}" y="{LINES_Y + 35}">No code lines counted yet</text>'
    else:
        add_txt, del_txt = f"+{exact(added)} added", f"−{exact(removed)} removed"
        diff_fit = core._fit_width(f"{add_txt} · {del_txt}", 12, 285)
        diff_attr = f' textLength="{diff_fit}" lengthAdjust="spacingAndGlyphs"' if diff_fit else ""
        diff_el = (f'<text class="muted lines-diff {ratio_cls}" x="{left}" y="{LINES_Y + 35}"{diff_attr}>'
                   f'<tspan class="diff-add">{escape(add_txt)}</tspan> · <tspan class="diff-del">{escape(del_txt)}</tspan></text>')
    total_txt = "Total lines modified: 1 line" if total == 1 else f"Total lines modified: {exact(total)} lines"
    tot_fit = core._fit_width(total_txt, 12, 270)
    tot_attr = f' textLength="{tot_fit}" lengthAdjust="spacingAndGlyphs"' if tot_fit else ""
    bar_y = LINES_Y + 43
    defs = [f'<clipPath id="lines-clip"><rect x="{left}" y="{bar_y}" width="{track}" height="8" rx="4"/></clipPath>']
    bar_parts = [f'<rect class="track" x="{left}" y="{bar_y}" width="{track}" height="8" rx="4"/>']
    if total > 0:
        add_w = 0 if added == 0 else (track if removed == 0 else min(track - 2, max(2, (track * added + total // 2) // total)))
        del_w = track - add_w
        segs = ([f'<rect class="diff-add" x="{left}" y="{bar_y}" width="{add_w}" height="8"/>'] if add_w else []) + \
               ([f'<rect class="diff-del" x="{left + add_w}" y="{bar_y}" width="{del_w}" height="8"/>'] if del_w else [])
        fx_layers = [f'<rect class="gloss" x="{left}" y="{bar_y + 1}" width="{track}" height="2.2" fill="#fff" fill-opacity=".26"/>']
        if add_w >= 16:
            w_r = min(84, max(36, add_w // 2))
            defs.append(f'<clipPath id="lines-add-clip"><rect x="{left}" y="{bar_y}" width="{add_w}" height="8"/></clipPath>')
            defs.append(
                '<linearGradient id="lines-pulse-r"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
                '<stop offset=".68" stop-color="#fff" stop-opacity=".46"/><stop offset=".9" stop-color="#fff" stop-opacity=".82"/>'
                '<stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>'
            )
            x0 = left - w_r
            pts_r = f"{x0},{bar_y + 8} {x0 + 4},{bar_y} {x0 + w_r},{bar_y} {x0 + w_r - 4},{bar_y + 8}"
            fx_layers.append(f'<g clip-path="url(#lines-add-clip)"><polygon class="lines-stream" style="--dx:{add_w + w_r}px" points="{pts_r}" fill="url(#lines-pulse-r)"/></g>')
        if del_w >= 16:
            w_l = min(84, max(36, del_w // 2))
            defs.append(f'<clipPath id="lines-del-clip"><rect x="{left + add_w}" y="{bar_y}" width="{del_w}" height="8"/></clipPath>')
            defs.append(
                '<linearGradient id="lines-pulse-l"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
                '<stop offset=".1" stop-color="#fff" stop-opacity=".82"/><stop offset=".32" stop-color="#fff" stop-opacity=".46"/>'
                '<stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>'
            )
            x0 = left + track
            pts_l = f"{x0 + 4},{bar_y + 8} {x0},{bar_y} {x0 + w_l - 4},{bar_y} {x0 + w_l},{bar_y + 8}"
            fx_layers.append(f'<g clip-path="url(#lines-del-clip)"><polygon class="lines-stream" style="--dx:-{del_w + w_l}px" points="{pts_l}" fill="url(#lines-pulse-l)"/></g>')
        if add_w >= 4 and del_w >= 4:
            fx_layers.append(f'<rect class="lines-seam" x="{left + add_w - 1}" y="{bar_y}" width="2" height="8" fill="#fff"/>')
        bar_parts.append(f'<g class="lines-bar {ratio_cls}" clip-path="url(#lines-clip)">{"".join(segs)}<g class="fx">{"".join(fx_layers)}</g></g>')
    bar_parts.insert(0, f'<defs>{"".join(defs)}</defs>')
    return [
        f'<rect class="lines-strip" x="{TILES_X + .5}" y="{LINES_Y + .5}" width="{DECAY_WIDTH - 1}" height="{LINES_H - 1}" rx="6"/>',
        line(left, LINES_Y + 19, "Code lines", "head", width=160, px=14),
        f'<text class="lines-status lines-accent {ratio_cls}" x="{left + track}" y="{LINES_Y + 19}" text-anchor="end"{status_attr}>{escape(status)}</text>',
        diff_el,
        f'<text class="muted lines-total" x="{left + track}" y="{LINES_Y + 35}" text-anchor="end"{tot_attr}>{escape(total_txt)}</text>',
        *bar_parts,
    ]


def render(state, now, *, payout_decay=None, payout_streak=None):
    lv = stages.level(state["xp"])
    emoji, name = stages.stage(lv)
    low, high = 10 * lv * lv, 10 * (lv + 1) ** 2
    span = max(1, high - low)
    cur_xp, need_xp = max(0, state["xp"] - low), max(0, high - state["xp"])
    done = min(1.0, (cur_xp * 10_000 // span) / 10_000)
    pct = 0 if cur_xp <= 0 else min(99, (cur_xp * 200 + span) // (2 * span))
    feeling, tier = stages.mood(state, now), stages.hunger(state, now)
    dec = rules.current_decay(state, now) if payout_decay is None else payout_decay
    st = (rules.current_streak(state, now) if payout_streak is None else rules._clean_streak(payout_streak)) if dec < 0 else 0
    glow = (1, .85, .6, .4)[tier] if tier is not None else .6
    owner = state.get("owner")
    mult = (rules.times(rules.multiplier(state.get("score", 100.0), state.get("seen", ()))
                        * rules.badges_bonus_num(state.get("badges")) / rules.BADGE_ONE) if owner else "×1.0")
    grows = ("'s GitHub activity sets the multiplier; visitors bring their own rank" if owner
             else "Grows when it's fed; visitors' rank and contributions multiply their XP")
    has_ultra = False

    def visitor(i, entry, *, ranked=False):
        nonlocal has_ultra
        user, action = entry[0], entry[1]
        when = entry[2] if len(entry) > 2 else None
        grade = (entry[3] if len(entry) > 3 else None) or (state.get("rank") if user == owner else None)
        tint = f' class="{grade_class(grade)}"' if grade_class(grade) else ""
        given = (store._entry_pure_xp(entry) if ranked else
                 (entry[4] if len(entry) > 4 and type(entry[4]) is int and entry[4] >= 0 else None))
        crit_cls = rules.crit_style(entry[6]) if len(entry) > 6 else ""
        if ranked:
            lead_mark = MEDALS[i] if i < len(MEDALS) else f'<tspan class="rank-num">#{i + 1}</tspan>'
        else:
            lead_mark = entry[5] if len(entry) > 5 and entry[5] in {*rules.FOODS, *rules.SPORTS, *VISIT_ICONS.values()} else VISIT_ICONS.get(action, "🍖")
        gave = "–" if given is None else f"+{stages.number(given)} XP"
        when_txt = visit_date(when)
        x, top = TILES_X + (BOARD_W + TILE_GAP) * (i % 2), VISITORS_Y + 10 + BOARD_ROW * (i // 2)
        date_x = x + BOARD_W - 4 - DATE_W
        xp_x, xp_room = (date_x - 8, GAVE_W) if when_txt else (x + BOARD_W - 10, GAVE_W + 32)
        fit = core._fit_width(gave, 12, xp_room)
        gave_used = xp_room if fit else min(xp_room, sum((13.0 if c in "MWmw" else 10.2 if "A" <= c <= "Z" else 4.8 if c in core._NARROW else 8.4) * (12.0 / 16.0) for c in gave) * 1.08 + 4)
        name_room = max(44, int((xp_x - gave_used - (x + 29) - 8) * 0.82))
        fit = f' textLength="{fit}" lengthAdjust="spacingAndGlyphs"' if fit else ""
        tile_cls = f"tile tile-{crit_cls}" if crit_cls else "tile"
        gave_cls = f"gave crit-{crit_cls}" if crit_cls else "gave diff-add"
        parts = []
        if crit_cls == "ultra":
            has_ultra = True
            cid = f"uclip-{'t' if ranked else 'r'}-{i}"
            s1x, s1y, s2x, s2y = ((date_x - 5) if when_txt else (x + BOARD_W - 9)), top + 5, x + 6, top + 21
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
            f'<text class="muted who" x="{x + 9}" y="{top + 17}">{lead_mark}<tspan x="{x + 29}"{tint}>{escape(short("@" + user, width=name_room))}</tspan></text>',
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

    shown = state["recent"][:rules.RECENT]
    top_shown = store._seed_top(state)[:rules.RECENT]
    has_top = bool(shown and top_shown)
    recent_heading = f"🐾 Last {len(shown)} visitor{'s' * (len(shown) > 1)}" if shown else "Nobody has visited yet. Open an issue titled pet: feed"
    recent_items = [part for i, entry in enumerate(shown) for part in visitor(i, entry, ranked=False)]
    if has_top:
        top_items = [part for i, entry in enumerate(top_shown) for part in visitor(i, entry, ranked=True)]
        dots = lambda on: (f'<g class="board-dots" aria-hidden="true">'
                           f'<circle class="board-dot{"-on" if on == 0 else ""}" cx="602" cy="{VISITORS_Y - 5}" r="2.5"/>'
                           f'<circle class="board-dot{"-on" if on == 1 else ""}" cx="611" cy="{VISITORS_Y - 5}" r="2.5"/></g>')
        board_section = [
            '<g class="board-page board-recent">',
            line(26, VISITORS_Y, recent_heading, "head", width=440, px=14), dots(0),
            f'<text class="muted board-hint" x="614" y="{VISITORS_Y}" text-anchor="end">Top 10 on the website</text>',
            *recent_items, '</g>',
            '<g class="board-page board-top">',
            line(26, VISITORS_Y, f"🏆 Top {len(top_shown)} visit{'s' * (len(top_shown) > 1)}", "head", width=550, px=14), dots(1),
            *top_items, '</g>',
        ]
    else:
        board_section = [line(26, VISITORS_Y, recent_heading, "head", width=588, px=14), *recent_items]
    exact = lambda value: infinite_number.format_readable(value, threshold=10**12)
    lv_txt, next_lv_txt = stages.level_number(lv), stages.level_number(lv + 1)
    xp_left = f"{exact(need_xp)} XP to level {next_lv_txt}" if next_lv_txt != lv_txt else f"{exact(need_xp)} XP left"
    stats = (("Total XP farmed", exact(state["xp"])), ("🍖 Fed", stages.number(state["feeds"])),
             ("🎾 Played", stages.number(state["plays"])), ("XP multiplier", mult), ("Level bonus", rules.bonus_text(lv)))
    tiles = []
    for i, (key, value) in enumerate(stats):
        x = TILES_X + i * (TILE_W + TILE_GAP)
        tiles += [f'<rect class="tile" x="{x + .5}" y="{TILES_Y + .5}" width="{TILE_W - 1}" height="45" rx="6"/>',
                  line(x + 10, TILES_Y + 17, key, "key", width=TILE_W - 20, px=11),
                  line(x + 10, TILES_Y + 37, value, "value", width=TILE_W - 20, px=17)]
    board_rows = max((len(shown) + 1) // 2, (len(top_shown) + 1) // 2 if has_top else 0)
    height = VISITORS_Y + BOARD_ROW * board_rows + 20 if shown else VISITORS_Y + 20
    decay_note = f" Activity multiplier {rules.decay_text(dec)}." if dec else ""
    ultra_defs = [
        '<defs><linearGradient id="ultra-stroke" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0" stop-color="#06b6d4"/><stop offset=".25" stop-color="#8b5cf6"/>'
        '<stop offset=".5" stop-color="#ec4899"/><stop offset=".75" stop-color="#f59e0b"/>'
        '<stop offset="1" stop-color="#10b981"/></linearGradient>'
        '<linearGradient id="ultra-bg" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0" class="ultra-bg-a"/><stop offset=".55" class="ultra-bg-b"/><stop offset="1" class="ultra-bg-c"/></linearGradient>'
        '<linearGradient id="ultra-sheen" x1="0" y1="0" x2="1" y2="0">'
        '<stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".42"/>'
        '<stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>'
        '<filter id="ultra-glow" x="-6%" y="-40%" width="112%" height="180%"><feGaussianBlur stdDeviation="1.6"/></filter></defs>'
    ] if has_ultra else []
    badge = stages.cycle_badge(lv)
    cycle_parts, pill_w = cycle_pill(lv)
    name_w = (486 - pill_w - 10) if pill_w else 490
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="640" height="{height}" viewBox="0 0 640 {height}" role="img">',
        f"<title>README pet: {escape(name)}{f' ({escape(badge)})' if badge else ''}, level {escape(lv_txt)}, {pct}% to next level. {escape(feeling)}{decay_note}</title>",
        f"<style>{STYLE}{RANK_CSS}</style>",
        *ultra_defs,
        f'<rect class="surface" x="0.5" y="0.5" width="639" height="{height - 1}" rx="10"/>',
        *portrait(emoji, name),
        line(128, 38, f"{name} · level {lv_txt}", "name", width=name_w, px=18),
        *cycle_parts,
        line(128, 58, feeling, px=15, no_translate=(name in stages.NATIVE_STAGES and tier is not None)),
        *meter(lv, done, glow, pct),
        line(128, 107, f"{exact(cur_xp)} / {exact(high - low)} XP", "muted xp-meta", width=270, px=12),
        line(614, 107, xp_left, "muted xp-meta", width=202, px=12, anchor="end"),
        *tiles,
        *decay_meter(dec, st),
        *lines_meter(state.get("lines")),
        line(26, GROWS_Y, grows, "muted", width=588, lead=f"@{owner}" if owner else "", lead_cls=grade_class(state.get("rank"))),
        f'<rect class="track" x="26" y="{VISITORS_Y - 20}" width="588" height="1"/>',
        *board_section,
        "</svg>",
    ]) + "\n"
