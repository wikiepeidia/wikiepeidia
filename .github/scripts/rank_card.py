"""SVG rendering for the README Rank & Contribution Streak card (and shared dial/theme helpers)."""

import json
import math
import sys
from contextvars import ContextVar
from datetime import timedelta
from decimal import Decimal, localcontext
from functools import wraps
from html import escape
from pathlib import Path


class _Proxy:
    def __init__(self, mapping):
        self._m = mapping

    def __getattr__(self, name):
        return self._m[name]


_CURRENT = ContextVar("_rank_card_pa", default=None)


def _pa():
    ns = _CURRENT.get()
    if ns is not None:
        return ns
    mod = sys.modules.get("profile_activity")
    if mod is not None:
        return mod
    import profile_activity
    return profile_activity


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


# Game-style tiers, Bronze at C up to a neon Mythic at S: nine bright hues in colour-wheel order, so every tier is
# distinct and the dial still reads as one gradient. Every colour pair clears its contrast target (tested).
RANK_THEMES = {
    # grade: (banner gradient, accent for dark mode, badge for light mode, vivid colour for the dial and streak bar)
    "C":  (("#431407", "#c2410c"), "#fdba74", "#9a3412", "#a0522d"),  # dark bronze: S is bright
    "C+": (("#422006", "#a16207"), "#fde047", "#854d0e", "#ca8a04"),
    "B-": (("#1a2e05", "#4d7c0f"), "#bef264", "#3f6212", "#84cc16"),
    "B":  (("#052e16", "#15803d"), "#86efac", "#166534", "#22c55e"),
    "B+": (("#083344", "#0e7490"), "#67e8f9", "#155e75", "#06b6d4"),
    "A-": (("#172554", "#1d4ed8"), "#93c5fd", "#1e40af", "#3b82f6"),
    "A":  (("#2e1065", "#6d28d9"), "#c4b5fd", "#5b21b6", "#8b5cf6"),
    "A+": (("#4a044e", "#a21caf"), "#f0abfc", "#86198f", "#d946ef"),
    "S":  (("#2a0533", "#be185d"), "#f9a8d4", "#9d174d", "#ff006e"),
}
TIERS = {"C": "Bronze", "C+": "Gold", "B-": "Jade", "B": "Emerald", "B+": "Platinum",
         "A-": "Diamond", "A": "Master", "A+": "Grandmaster", "S": "Mythic"}
CONQUEROR = "Conqueror"
UNKNOWN = ("#1f2937", "#475569"), "#cbd5e1", "#475569", "#64748b"  # the same four colours for a card without a rank
RAINBOW_BAR = ("#e5484d", "#f59e0b", "#eab308", "#22c55e", "#3b82f6", "#a855f7")


def mythic(height):
    """S only: a neon border and a light sweep across the card, still for anyone who prefers reduced motion."""
    stops = lambda colours: "".join(f'<stop offset="{i / (len(colours) - 1):g}" stop-color="{c}"/>'
                                    for i, c in enumerate(colours))
    return ['<defs><linearGradient id="neon" x2="1" y2="1">' + stops(("#ff006e", "#7a0bc0", "#00e5ff")) +
            '</linearGradient><linearGradient id="sweep">' +
            stops(("#ffffff00", "#ffffff66", "#ffffff00")) + '</linearGradient>'
            f'<clipPath id="card"><rect width="480" height="{height}" rx="14"/></clipPath></defs>',
            '<style>.hero { filter: drop-shadow(0 0 6px #ff006e) drop-shadow(0 0 10px #00e5ff) } '
            '.sweep { animation: sweep 4s ease-in-out infinite } '
            '@keyframes sweep { from { transform: translateX(-200px) } to { transform: translateX(560px) } } '
            '@media (prefers-reduced-motion: reduce) { .sweep { animation: none; opacity: 0 } }</style>',
            f'<g clip-path="url(#card)"><rect class="sweep" x="0" y="0" width="140" height="{height}" '
            f'fill="url(#sweep)" transform="skewX(-20)"/></g>',
            f'<rect x="1" y="1" width="478" height="{height - 2}" rx="13" fill="none" stroke="url(#neon)" '
            'stroke-width="2"/>']


def mix(start, end, t):
    """Blend two #rrggbb colours; t runs from 0 (start) to 1 (end)."""
    channels = (round(int(start[i:i+2], 16) * (1 - t) + int(end[i:i+2], 16) * t) for i in (1, 3, 5))
    return "#" + "".join(f"{channel:02x}" for channel in channels)


def themed(name, light, dark):
    """CSS for a colour that follows the viewer's theme: .name tints text, .name-line tints strokes."""
    return (f'<style>.{name} {{ fill: {light} }} .{name}-line {{ stroke: {light} }} '
            f'@media (prefers-color-scheme: dark) {{ .{name} {{ fill: {dark} }} .{name}-line {{ stroke: {dark} }} }}'
            '</style>')


# The WakaTime needle and its text: from how many percent of the daily average, in light and dark mode. All shades are
# -700s and -400s, which stay above 4.5:1 contrast on the card (tested).
PACE = ((0, "#b91c1c", "#f87171"), (100, "#15803d", "#4ade80"), (150, "#1d4ed8", "#60a5fa"))
# From 200% they go rainbow
RAINBOW = {"light": ("#b91c1c", "#c2410c", "#b45309", "#15803d", "#1d4ed8", "#7e22ce"),
           "dark": ("#f87171", "#fb923c", "#fbbf24", "#4ade80", "#60a5fa", "#c084fc")}


# The hidden card: S with "Top 0.00%". Night in dark mode, a bright morning in light mode.
SUMMIT = {
    "light": {"card": "#fdfbff", "strip": "#f6f0ff", "track": "#e9defa", "line": "#b9a3e3", "dots": "#a45cff", "sign": "#1f2328", "comet": "#4c1d95",
              "ink": ("#5b21b6", "#b5179e"), "lit": "#7b2cff66", "glow": .16,
              "neon": ("#855600", "#0b6b85", "#126b34", "#be185d", "#7e22ce", "#b03608")},
    "dark": {"card": "#0a0618", "strip": "#150c2b", "track": "#2a1d4d", "line": "#4c3a80", "dots": "#ffffff", "sign": "#ffffff", "comet": "#ffffff",
             "ink": ("#1b0638", "#5b1a8f"), "lit": "#ffffff55", "glow": .3,
             "neon": ("#ffe45e", "#5cf2ff", "#7dff9b", "#ff8ad8", "#c9a2ff", "#ffb26b")},
}  # neon: one per stat, in the order of RANK_LEVERS
PRISM = ("#ff2bd6", "#ffb300", "#faff5c", "#2bffb1", "#00d9ff", "#a45cff", "#ff2bd6")


def conquered(rank, counts):
    pa = _pa()
    return bool(counts) and rank == "S" and pa.rank_score(*counts) <= pa.TOP_ZERO


def tier(rank, counts=None):
    return CONQUEROR if conquered(rank, counts) else TIERS.get(rank, "unknown")


def summit_style(theme):
    look = SUMMIT[theme]
    # The big 100% runs through the readable colours; everything else may use the loud ones
    digits = [look["neon"][i] for i in (3, 5, 0, 2, 1, 4, 3)]
    return (f'.surface {{ fill: {look["card"]} }} .stat-strip {{ fill: {look["strip"]}; stroke: {look["line"]} }} '
            f'.track, .bar-track {{ fill: {look["track"]} }} .bar-track, .divider {{ stroke: {look["line"]} }} '
            f'.dot {{ fill: {look["dots"]} }} .summit {{ fill: {look["sign"]} }} .comet {{ stroke: {look["comet"]} }} .glow {{ stop-opacity: {look["glow"]} }} '
            f'.lit {{ filter: drop-shadow(0 0 3px {look["lit"]}) }} '
            f'#ink stop:first-child {{ stop-color: {look["ink"][0]} }} #ink stop:last-child {{ stop-color: {look["ink"][1]} }} ' +
            " ".join(f".d{i} {{ stop-color: {colour} }}" for i, colour in enumerate(digits)) + " " +
            " ".join(f".t{i} {{ fill: {colour} }}" for i, colour in enumerate(look["neon"])))


def summit_back(height):
    """Goes behind everything: the sky, its glow, and the colours and moves the rest of the card uses."""
    prism = lambda name, stop: (f'<linearGradient id="{name}" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="172" y2="0" '
                                'spreadMethod="repeat">' +
                                "".join(f'<stop offset="{i / 6:.3f}" {stop(i)}/>' for i in range(7)) + '</linearGradient>')
    glow = lambda name, colour: (f'<radialGradient id="{name}"><stop class="glow" stop-color="{colour}"/>'
                                 f'<stop offset="1" stop-color="{colour}" stop-opacity="0"/></radialGradient>')
    stars = "".join(f'<circle class="dot" cx="{(i * 137 + 23) % 470 + 5}" cy="{96 + i * 89 % (height - 110)}" '
                    f'r="{.6 + i % 3 * .35:.2f}" opacity="{.25 + i % 4 * .12:.2f}"/>' for i in range(46))
    return ['<defs>' + prism("prism", lambda i: f'stop-color="{PRISM[i]}"') + prism("digits", lambda i: f'class="d{i}"') +
            glow("glow-a", "#ff2bd6") + glow("glow-b", "#00d9ff") + glow("glow-c", "#7b2cff") +
            '<linearGradient id="peak" x2="0" y2="1"><stop stop-color="#fff" stop-opacity=".5"/>'
            '<stop offset=".7" stop-color="#7b2cff" stop-opacity=".12"/></linearGradient></defs>',
            f'<style>{summit_style("light")} .score {{ fill: url(#digits) }} .summit {{ font-weight: 650 }} .sweep {{ opacity: .45 }} '
            f'.crown {{ fill: #ffe45e }} @media (prefers-color-scheme: dark) {{ {summit_style("dark")} }} '
            '@media (prefers-reduced-motion: no-preference) { '
            '.flow { animation: flow 3s linear infinite } @keyframes flow { from { transform: translateX(-172px) } } '
            '.comet { animation: comet 7s linear infinite } @keyframes comet { to { stroke-dashoffset: -100 } } '
            '.twinkle { animation: twinkle 2.4s ease-in-out infinite alternate } @keyframes twinkle { from { opacity: .15 } } }</style>',
            '<g class="fx" aria-hidden="true" clip-path="url(#card)">'
            '<ellipse cx="440" cy="250" rx="230" ry="190" fill="url(#glow-a)"/>'
            '<ellipse cx="20" cy="330" rx="260" ry="200" fill="url(#glow-c)"/>'
            f'<ellipse cx="240" cy="{height - 20}" rx="330" ry="150" fill="url(#glow-b)"/>{stars}</g>']


def summit_peaks():
    """The banner's mountains, climbed: lit by neon, with a flag on top."""
    sparkle = lambda x, y, size, wait: (
        f'<path class="twinkle" style="animation-delay: -{wait}s" fill="#fff" d="M{x} {y - size}Q{x} {y} {x + size} {y}'
        f'Q{x} {y} {x} {y + size}Q{x} {y} {x - size} {y}Q{x} {y} {x} {y - size}z"/>')
    return ('<g class="fx" aria-hidden="true"><ellipse cx="400" cy="46" rx="90" ry="52" fill="url(#glow-b)"/>'
            '<path d="M376 85 L443 33 L480 62 V86 H376z" fill="url(#peak)" opacity=".6"/>'
            '<path d="M326 86 L400 27 L474 86z" fill="url(#peak)"/>'
            '<path d="M326 86 L400 27 L474 86 M424 46 L443 33 L480 62" fill="none" stroke="url(#prism)" stroke-width="2.5" '
            'stroke-linejoin="round" class="lit"/>'
            '<path d="M400 27V7" stroke="#fff" stroke-width="2" stroke-linecap="round"/>'
            '<path d="M401 7L420 12.5L401 18z" fill="#ffe45e" class="lit"/>' +
            sparkle(352, 30, 7, 0) + sparkle(452, 17, 6, 1.1) + sparkle(374, 14, 4, 1.7) + sparkle(466, 42, 4, .6) + '</g>')


def summit_panel(body, y):
    """In place of rank_panel: nothing left to reach, so it just shows off."""
    pa = _pa()
    print("::notice::README rank S: top 0.00% reached")
    bar_x, bar_y, bar_w = 112, y + 21, 164
    body.extend([pa.label(18, y + 4, "Top 0.00% reached", "summit"), pa.label(17, y + 39, "100%", "score"),
                 f'<defs><clipPath id="rank-bar-clip"><rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="12" rx="6"/></clipPath></defs>',
                 f'<rect class="bar-track" x="{bar_x}" y="{bar_y}" width="{bar_w}" height="12" rx="6"/>',
                 f'<g class="bar-fill" clip-path="url(#rank-bar-clip)"><rect class="flow" x="{bar_x}" y="{bar_y}" '
                 f'width="{bar_w + 172}" height="12" fill="url(#prism)"/></g>',
                 *grade_dial(376, y + 112, "S", 1, conquered=True),
                 pa.label(376, y + 134, "Top 0.00%", "meta", "middle")])
    for i, (_, plural, _) in enumerate(pa.RANK_LEVERS):
        text, line = f"999 Femtillion {plural}", y + 64 + 19 * i
        # The rank page makes each of these dance through even sillier numbers (ignition.js)
        body.append(f'<g class="dance"><path class="t{i}" transform="translate(18,{line - 11})" aria-hidden="true" '
                    'd="M6 0l1.8 4.1 4.2.4-3.2 2.9 1 4.3L6 9.4 2.2 11.7l1-4.3L0 4.5l4.2-.4z"/>')
        body.append(pa.label(37, line, text, f"comparison t{i}", max_width=pa._fit_width(text, 15, 245)) + '</g>')
    body.append(pa.label(18, y + 180, "Nothing left to climb. Go touch grass", "meta"))
    return y + 192, ", top 0.00% reached"


def rainbow(name, x1, y1, x2, y2, colours=RAINBOW):
    """Like themed(), but a rainbow: .name for fills, and .name-line for a needle from (x1, y1) to (x2, y2)."""
    stops = "".join(f'<stop offset="{i / (len(colours["light"]) - 1):g}" class="rb{i}"/>' for i in range(len(colours["light"])))
    shades = lambda theme: " ".join(f".rb{i} {{ stop-color: {c} }}" for i, c in enumerate(colours[theme]))
    # A needle can be horizontal, so its gradient needs absolute coordinates (a flat box has no height).
    return (f'<defs><linearGradient id="{name}-text">{stops}</linearGradient>'
            f'<linearGradient id="{name}-needle" gradientUnits="userSpaceOnUse" x1="{x1}" y1="{y1}" '
            f'x2="{x2}" y2="{y2}">{stops}</linearGradient></defs>'
            f'<style>{shades("light")} .{name} {{ fill: url(#{name}-text) }} .{name}-line {{ stroke: url(#{name}-needle) }} '
            f'@media (prefers-color-scheme: dark) {{ {shades("dark")} }}</style>')


ABOVE_AVERAGE = "#2da44e"  # GitHub's success green: 100-150% of the daily average on the WakaTime dial
REDLINE = "#e5484d"  # 150-200%: the red redline
# The rank needle in light and dark mode, from red at C to violet at A+, and a rainbow at S. It always differs from its
# grade's own colour, which is the slice it points at.
NEEDLE = {"C": ("#e11d48", "#fb7185"), "C+": ("#ea580c", "#fb923c"), "B-": ("#b45309", "#fbbf24"), "B": ("#4d7c0f", "#a3e635"),
          "B+": ("#15803d", "#4ade80"), "A-": ("#0f766e", "#2dd4bf"), "A": ("#0369a1", "#38bdf8"), "A+": ("#6d28d9", "#a78bfa")}
NEON = {"light": ("#ff006e", "#a100ff", "#0084ff"), "dark": ("#ff2e93", "#b14cff", "#00e5ff")}  # the S ★ needle, hub to tip
OFF = "#8995a6"  # a dial that has nothing to show


def dial(cx, cy, fraction, labels, zones, needle):
    """Semicircle tachometer, radius 62: needle at fraction (0-1). zones: (from_step, colour) pairs in step
    order (of 40); each colours its ticks and arc up to the next zone's start, the last one up to the end."""
    pa = _pa()
    ends = [start for start, _ in zones[1:]] + [41]
    zone_of = lambda step: next((colour for (start, colour), end in zip(zones, ends) if start <= step < end), "#8995a6")
    point = lambda step: (f"{cx + radius*math.cos(math.pi * (1 - step/40)):.1f} "
                          f"{cy - radius*math.sin(math.pi * (1 - step/40)):.1f}")
    radius = 62
    parts = [f'<path d="M{cx - radius} {cy}A{radius} {radius} 0 0 1 {cx + radius} {cy}" '
             'fill="none" class="gauge" stroke-width="2.5"/>']
    for step in range(41):
        theta = math.pi * (1 - step / 40)
        cos, sin = math.cos(theta), math.sin(theta)
        inner = radius - (11 if step % 5 == 0 else 6)
        stroke = zone_of(step)
        parts.append(f'<line x1="{cx + inner*cos:.1f}" y1="{cy - inner*sin:.1f}" '
                     f'x2="{cx + radius*cos:.1f}" y2="{cy - radius*sin:.1f}" stroke="{stroke}" '
                     f'stroke-width="{2.5 if step % 5 == 0 else 1.2}" stroke-linecap="round"/>')
        if step in labels:
            parts.append(pa.label(f"{cx + 37*cos:.1f}", f"{cy - 37*sin + 4:.1f}", labels[step], "meta", "middle"))
    tip = math.pi * (1 - min(max(fraction, 0), 1))
    parts.extend(f'<path d="M{point(start)} A{radius} {radius} 0 0 1 {point(min(end, 40))}" fill="none" '
                 f'stroke="{colour}" stroke-width="3" stroke-linecap="round"/>' for (start, colour), end in zip(zones, ends))
    parts.extend([
        f'<line x1="{cx}" y1="{cy}" x2="{cx + 52*math.cos(tip):.1f}" '
        f'y2="{cy - 52*math.sin(tip):.1f}" class="{needle}" stroke-width="4" stroke-linecap="round"/>',
        f'<circle cx="{cx}" cy="{cy}" r="7" class="{needle.removesuffix("-line")}"/>',
        f'<circle cx="{cx}" cy="{cy}" r="2.5" class="surface"/>',
    ])
    return parts


def rank_panel(body, y, rank, counts):
    """How far through the current grade the score is, and what alone would reach the next one."""
    pa = _pa()
    grades = [grade for _, grade in pa.RANK_LEVELS]
    index = grades.index(rank)
    score = pa.rank_score(*counts)
    upper, (target, upcoming) = pa.RANK_LEVELS[index][0], pa.RANK_LEVELS[index - 1] if index else (pa.TOP_ZERO, None)
    if conquered(rank, counts):
        return summit_panel(body, y)
    within = min(max((upper - score) / (upper - target), 0), 1)
    progress = min(99, math.floor(100 * within + 0.5))  # rounds .5 up, but never claims 100% before it flips
    goal = upcoming or "top 0.00%"
    amounts = {i: pa.rank_needs(counts, i, target) for _, _, i in pa.RANK_LEVERS}
    # Once the other stats are maxed out, no single one is enough, or only with more than anybody on GitHub has.
    # Then the card says how much of each gets there together, so there's always something within reach.
    mixed = min(filter(None, amounts.values()), default=math.inf) > pa.MOST_OF_ANYTHING
    if mixed:
        amounts = dict(enumerate(pa.rank_mix(counts, target)))
        quest = {i: amount for i, amount in amounts.items() if amount}
        mixed = len(quest) > 1
        quest = quest if mixed else {}
    else:  # The stats that can't do it alone make a quest of their own, next to the ones that can
        quest = pa.side_quest(counts, target, [amounts[i] for i in range(6)])
    wanted = lambda i, amount: (f"+{pa.compact_number(amount, threshold=1_000_000)} "
                                f"{next(names[amount != 1] for *names, index in pa.RANK_LEVERS if index == i)}")
    by_size = lambda group: [(i, wanted(i, amount)) for i, amount in sorted(group.items(), key=lambda item: item[1])]
    singles = [] if mixed else by_size({i: amount for i, amount in amounts.items() if amount is not None and
                                        (amount <= pa.MOST_OF_ANYTHING or i not in quest)})
    tasks = " and ".join(text for _, text in by_size(quest))
    # Shows in the Actions run summary, so each 6-hourly refresh can be checked.
    print(f"::notice::README rank {rank}: {progress}% of the way to {goal} (top {score:.2f}%); "
          f"needs {tasks if mixed else ' or '.join([*(text for _, text in singles), *([f'({tasks})'] if quest else [])])}")
    # The progress text and bar shift from this grade's WCAG-safe colour to the next grade's as it closes in.
    next_grade = upcoming or rank
    start_light, end_light = RANK_THEMES[rank][2], RANK_THEMES[next_grade][2]
    start_dark, end_dark = RANK_THEMES[rank][1], RANK_THEMES[next_grade][1]
    tint = themed("progress", mix(start_light, end_light, within), mix(start_dark, end_dark, within))
    bar_x = 84 if progress < 10 else 104
    bar_w = 276 - bar_x
    bar_y = y + 21
    fill_w = 0.0 if progress == 0 else max(6.0, bar_w * within)
    bar_defs = (
        f'<defs><linearGradient id="rank-bar" x1="0" y1="0" x2="1" y2="0">'
        f'<stop offset="0" class="pb0"/><stop offset="1" class="pb1"/></linearGradient>'
        f'<linearGradient id="bar-shine"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
        f'<stop offset=".5" stop-color="#fff" stop-opacity=".55"/>'
        f'<stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>'
        f'<clipPath id="rank-bar-clip"><rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="12" rx="6"/></clipPath>'
        f'<clipPath id="rank-fill-clip"><rect x="{bar_x}" y="{bar_y}" width="{fill_w:.1f}" height="12" rx="6"/></clipPath></defs>'
        f'<style>.pb0 {{ stop-color: {start_light} }} .pb1 {{ stop-color: {end_light} }} '
        f'@media (prefers-color-scheme: dark) {{ .pb0 {{ stop-color: {start_dark} }} .pb1 {{ stop-color: {end_dark} }} }}</style>'
    )
    dial_cy = y + 112
    bar_fx = ([
        f'<g class="fx" clip-path="url(#rank-fill-clip)">'
        f'<rect class="bar-gloss" x="{bar_x}" y="{bar_y + 1}" width="{fill_w:.1f}" height="3.5" rx="1.75"/>'
        f'<rect class="bar-shine" x="{bar_x}" y="{bar_y}" width="64" height="12" fill="url(#bar-shine)"/></g>'
    ] if fill_w > 0 else [])
    body.extend([tint, bar_defs, pa.label(18, y+4, f"Progress to {goal}", "meta"),
                 pa.label(17, y+39, f"{progress}%", "score progress"),
                 f'<rect class="bar-track" x="{bar_x}" y="{bar_y}" width="{bar_w}" height="12" rx="6"/>',
                 f'<rect class="bar-fill" x="{bar_x}" y="{bar_y}" width="{fill_w:.1f}" height="12" rx="6" '
                 f'fill="url(#rank-bar)" clip-path="url(#rank-bar-clip)"/>',
                 *bar_fx,
                 *grade_dial(376, dial_cy, rank, within),
                 pa.label(376, dial_cy + 22, f"Top {score:.2f}%" if not upcoming else
                          f"Top {pa.shown_top(score, target):.1f}%  ·  {upcoming} at {target:g}%", "meta", "middle")])
    line = y + 45
    reached = f"This alone reaches {goal}" if len(singles) == 1 else f"Any one of these reaches {goal}"
    for _, text in singles:
        line += 19
        size, font_px = (" xtight", 11.5) if len(text) > 36 else (" tight", 13.5) if len(text) > 28 else ("", 15.0)
        body.append(pa.label(18, line, text, "comparison progress" + size, max_width=pa._fit_width(text, font_px, 264)))
    if singles:
        line += 21
        body.append(pa.label(18, line, reached, "meta"))
    if quest:
        line = quest_box(body, line + 13 if singles else y + 51, counts, quest, by_size(quest),
                         f"Or a quest: do all {len(quest)}" if singles else f"Quest: do all {len(quest)} to reach {goal}")
    return max(line + 13, y + 146), f", {progress}% of the way to {goal}"  # a short list still ends below the dial


def quest_box(body, top, counts, quest, tasks, title):
    """What it takes together, boxed, each with how much of it is done already. Returns where the box ends."""
    pa = _pa()
    height = 30 + 19 * len(quest)
    body += [f'<rect x="18" y="{top}" width="264" height="{height}" rx="10" fill="none" class="progress-line" stroke-width="1.5"/>',
             pa.label(30, top + 19, title, "meta", max_width=pa._fit_width(title, 13, 240))]
    for i, (index, text) in enumerate(tasks):
        line = top + 39 + 19 * i
        q_w = max(3, 72 * counts[index] / (counts[index] + quest[index]))
        body += [pa.label(30, line, text, "comparison progress", max_width=pa._fit_width(text, 15, 158)),
                 f'<rect class="bar-track" x="198" y="{line - 9}" width="72" height="8" rx="4"/>',
                 f'<rect class="bar-fill progress" x="198" y="{line - 9}" width="{q_w:.1f}" height="8" rx="4"/>',
                 f'<rect class="fx bar-gloss" x="199" y="{line - 8}" width="{max(0, q_w - 2):.1f}" height="2.2" rx="1.1"/>']
    return top + height


def unknown_panel(body, y, counts):
    """GitHub didn't give every count. One that's missing isn't 0, so no rank is claimed: only what did arrive."""
    pa = _pa()
    body.append(pa.label(18, y + 4, "What GitHub answered", "heading"))
    names = ("Commits", "Pull requests", "Issues", "Reviews", "Stars", "Followers")
    for i, (name, count) in enumerate(zip(names, counts)):
        text = "–" if count is None else pa.compact_number(count)
        body += [pa.label(18, y + 35 + 22 * i, name, "meta" if count is None else ""),
                 pa.label(268, y + 35 + 22 * i, text, "capped" if count is None else "number", "end", max_width=pa._fit_width(text, 15, 150))]
    body += [*grade_dial(376, y + 112, None, 0), pa.label(376, y + 134, "Rank unknown", "meta", "middle"),
             pa.label(18, y + 174, "Without the rest, any rank would be a guess", "meta")]
    return y + 186, ""


def grade_dial(cx, cy, rank, within, conquered=False):
    """Every grade from C to S as an equal slice in its vivid colour; the needle sits inside the current slice.
    Without a rank the dial is off: grey, with the needle at rest."""
    pa = _pa()
    ladder = [grade for _, grade in reversed(pa.RANK_LEVELS)]
    slices, radius, gap = len(ladder), 80, 0.012
    angle = lambda fraction: math.pi * (1 - fraction)
    point = lambda r, a: f"{cx + r*math.cos(a):.1f} {cy - r*math.sin(a):.1f}"
    parts = []
    for i, grade in enumerate(ladder):
        start, end = angle(i / slices) - gap, angle((i + 1) / slices) + gap
        parts.append(f'<path d="M{point(radius, start)} A{radius} {radius} 0 0 1 {point(radius, end)}" fill="none" '
                     f'stroke="{RANK_THEMES[grade][3] if rank else OFF}" stroke-width="{12 if grade == rank or conquered else 7}"{' class="lit"' if conquered else ""}/>')
        middle = angle((i + 0.5) / slices)
        parts.append(pa.label(f"{cx + 60*math.cos(middle):.1f}", f"{cy - 60*math.sin(middle) + 4:.1f}", grade,
                              "grade", "middle"))
    if not rank:
        return [*parts, f'<line x1="{cx}" y1="{cy}" x2="{cx - 44}" y2="{cy}" stroke="{OFF}" stroke-width="3.5" stroke-linecap="round"/>',
                f'<circle cx="{cx}" cy="{cy}" r="6" fill="{OFF}"/>']
    tip = angle((ladder.index(rank) + within) / slices)
    x, y = f"{cx + 44*math.cos(tip):.1f}", f"{cy - 44*math.sin(tip):.1f}"
    parts.extend([themed("aim", *NEEDLE[rank]) if rank in NEEDLE else rainbow("aim", cx, cy, x, y, NEON if conquered else RAINBOW),
                  "<style>.aim, .aim-line { filter: drop-shadow(0 0 3px #c026ff) } .aim-line { stroke-width: 5px }</style>" if conquered else "",
                  f'<line x1="{cx}" y1="{cy}" x2="{x}" y2="{y}" class="pointer aim-line" stroke-width="3.5" stroke-linecap="round"/>',
                  f'<circle cx="{cx}" cy="{cy}" r="6" class="aim"/>',
                  f'<circle cx="{cx}" cy="{cy}" r="2.5" class="surface"/>'])
    return parts


# Contribution streak heatmap palettes and pill copy live in streak-copy.json (room for 29 chars;
# site/translations.json needs every line too).
_STREAK_COPY = json.loads(Path(__file__).with_name("streak-copy.json").read_text(encoding="utf8"))
HEAT_PALETTES = [(p["min_days"], p["word"], tuple(p["light"]), tuple(p["dark"])) for p in _STREAK_COPY["heat_palettes"]]
MILESTONES = {int(k): v for k, v in _STREAK_COPY["milestones"].items()}
RECORD_RUN = [(start, line) for start, line in _STREAK_COPY["record_run"]]
CHASE = [(start, line) for start, line in _STREAK_COPY["chase"]]
LAST_DAYS = {int(k): v for k, v in _STREAK_COPY["last_days"].items()}
QUIET = [(start, line) for start, line in _STREAK_COPY["quiet"]]
FIRST_COMMIT = _STREAK_COPY["first_commit"]
DAY_ONE_AGAIN = _STREAK_COPY["day_one_again"]


def heat_palette(active_days):
    return [palette for palette in HEAT_PALETTES if palette[0] <= active_days][-1]


def heat_style(light, dark):
    levels = lambda colours: " ".join(f".e{i} {{ fill: {c} }}" for i, c in enumerate(colours))
    return f"<style>{levels(light)} @media (prefers-color-scheme: dark) {{ {levels(dark)} }}</style>"


def streak_status(current, longest, record, quiet):
    """`record`: this run set the longest streak. `quiet`: days since the last contribution, None if there never was one."""
    def pick(lines, at):
        return [line for start, line in lines if start <= at][-1]
    if not current:
        if quiet is None:
            return FIRST_COMMIT
        return pick(QUIET, quiet).format(n=f"{quiet if quiet < 365 else quiet // 365:,}")
    if current in MILESTONES:
        return MILESTONES[current]
    if record:
        return pick(RECORD_RUN, current)
    left = longest - current + 1
    if current == 1 and longest >= 30:
        return DAY_ONE_AGAIN.format(n=f"{left:,}")
    if left in LAST_DAYS and 2 * current >= longest:
        return LAST_DAYS[left]
    return pick(CHASE, current / longest).format(n=f"{left:,}")


def render_rank_streak(history, joined, today, rank, counts=None):
    pa = _pa()
    loaded, history = history is not None, history or {}
    metrics = pa.contribution_metrics(history, joined, today) if loaded else None
    total = metrics["total"] if metrics else 0
    current = metrics["current"] if metrics else 0
    longest = metrics["longest"] if metrics else 0
    best_end = metrics["best_end"] if metrics else None
    last = metrics["last"] if metrics else None
    gradient, accent, badge, longest_color = RANK_THEMES.get(rank, RANK_THEMES["B-"]) if rank else UNKNOWN
    summit = conquered(rank, counts)
    body = pa.banner(f"{CONQUEROR.upper()}  ·  EVERY STAT MAXED" if summit else
                     f"GITHUB README RANK  ·  {tier(rank).upper()}", f"Grade {rank}" if rank else "Rank can't be calculated", accent)
    if summit:
        body[1] = summit_peaks()
        body[3] = body[3].replace("</text>", '<tspan class="crown"> ★</tspan></text>')
    total_str = f"{total:,}" if total < 10**15 else pa.compact_number(total, threshold=10**15)
    headline = f"{total_str} contributions since {joined.day} {joined:%b %Y}" if loaded else f"On GitHub since {joined.day} {joined:%b %Y}"
    body.append(pa.label(18, 116, headline, "name" if loaded else "name date", max_width=pa._fit_width(headline, 17, 444)))
    for index, grade in enumerate(("C", "C+", "B-", "B", "B+", "A-", "A", "A+", "S")):
        x = 18 + index * 50
        active = grade == rank or summit
        fill = f'fill="{RANK_THEMES[grade][2] if summit else badge}"' if active else 'class="track"'
        body.append(f'<rect x="{x}" y="133" width="42" height="30" rx="8" {fill}/>')
        body.append(pa.label(x+21, 154, grade, "kicker" if active else "number" if rank else "meta", "middle"))
    # The next-grade gauge sits right under the grade row it explains; the streak section moves down.
    panel_end, progress_note = (196, "") if not counts else rank_panel(body, 196, rank, counts) if rank else unknown_panel(body, 196, counts)
    if panel_end > 196:
        top = panel_end + 40
        body.append(f'<line x1="18" y1="{top - 34}" x2="462" y2="{top - 34}" class="divider"/>')
    else:
        top = 200
    if not loaded:  # the rank doesn't need the daily history, so it still gets its card
        body += [pa.label(18, top, "Contribution streak", "heading"), pa.label(462, top - 2, "Didn't load. Try again", "meta", "end"),
                 *(f'<rect x="{18 + i * 14.8:.1f}" y="{top + 18}" width="12" height="12" rx="3" class="track"/>' for i in range(30))]
        return finish_rank_card(body, top + 48, rank, counts, gradient, progress_note)
    # A record in progress (current = longest) turns both bars rainbow with smooth flow. Otherwise the record keeps
    # the tier colour and the current bar warms from slate toward it as it closes in, with Pet-style gloss & shimmer.
    on_record = bool(current and current >= longest)
    streak_defs = [
        '<linearGradient id="streak-shine"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
        '<stop offset=".5" stop-color="#fff" stop-opacity=".55"/>'
        '<stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>'
    ]
    if on_record:
        static_stops = "".join(f'<stop offset="{i / (len(RAINBOW_BAR) - 1):.3f}" stop-color="{c}"/>'
                               for i, c in enumerate(RAINBOW_BAR))
        rb_stops = "".join(f'<stop offset="{i / len(RAINBOW_BAR):.3f}" stop-color="{c}"/>'
                           for i, c in enumerate(RAINBOW_BAR)) + f'<stop offset="1" stop-color="{RAINBOW_BAR[0]}"/>'
        streak_defs.append(f'<linearGradient id="rainbow">{static_stops}</linearGradient>')
        streak_defs.append(
            f'<linearGradient id="rainbow-flow" gradientUnits="userSpaceOnUse" x1="109" y1="0" x2="354" y2="0" '
            f'spreadMethod="repeat">{rb_stops}</linearGradient>'
        )
        current_color = longest_color = "url(#rainbow)"
    else:
        current_color = mix("#8995a6", longest_color, current / max(longest, 1))
    body.append(f'<defs>{"".join(streak_defs)}</defs>')
    for idx, (y, caption, days, color) in enumerate(((top+33, "Current", current, current_color),
                                                     (top+66, "Longest", longest, longest_color))):
        body.append(pa.label(18, y, caption))
        body.append(f'<rect class="track" x="109" y="{y-11}" width="245" height="9" rx="4"/>')
        width = 245 * days / max(longest, 1)
        cid = f"streak-bar-{idx}"
        if width > 0:
            body.append(f'<defs><clipPath id="{cid}"><rect x="109" y="{y-11}" width="{width:.1f}" height="9" rx="4"/></clipPath></defs>')
        if on_record and width > 0:
            body.append(f'<rect fill="{color}" x="109" y="{y-11}" width="{width:.1f}" height="9" rx="4"/>')
            body.append(
                f'<g class="fx" clip-path="url(#{cid})">'
                f'<rect class="streak-flow" x="109" y="{y-11}" width="490" height="9" fill="url(#rainbow-flow)"/>'
                f'<rect class="bar-gloss" x="109" y="{y-10}" width="{width:.1f}" height="2.6" rx="1.3"/>'
                f'<rect class="bar-shine" x="109" y="{y-11}" width="56" height="9" fill="url(#streak-shine)"'
                f'{" style=\"animation-delay:-1.2s\"" if idx else ""}/></g>'
            )
        else:
            body.append(f'<rect fill="{color}" x="109" y="{y-11}" width="{width:.1f}" height="9" rx="4"/>')
            if width > 0:
                body.append(
                    f'<g class="fx" clip-path="url(#{cid})">'
                    f'<rect class="bar-gloss" x="109" y="{y-10}" width="{width:.1f}" height="2.6" rx="1.3"/>'
                    f'<rect class="bar-shine" x="109" y="{y-11}" width="56" height="9" fill="url(#streak-shine)"'
                    f'{" style=\"animation-delay:-1.2s\"" if idx else ""}/></g>'
                )
        body.append(pa.label(462, y, f"{days:,} day" if days == 1 else f"{days:,} days", "number", "end"))
    # The flame wears the current streak's colour: slate when cold, the tier colour near the record, rainbow on it.
    # best_end only moves when a run beats the record, so a tie leaves it on the older run.
    status = pa.streak_status(current, longest, metrics["record"], (today - last).days if last else None)
    chip_w = len(status) * 6.6 + 24
    flame_cls = ' class="fx flame-glow"' if on_record else ""
    body.extend([
        themed("strip-accent", badge, accent),
        f'<path transform="translate(14,{top - 22}) scale(.95)" fill="{current_color}" aria-hidden="true"{flame_cls} '
        'd="M12 23c-4.4 0-8-3.1-8-7.7 0-3.2 1.9-5.7 3.6-7.6.4 1.6 1.4 2.9 2.6 3.4C10 7.5 11.5 3.6 15 1c-.6 3 '
        '.5 5.4 2.1 7.4C18.8 10.4 20 12.6 20 15.3 20 19.9 16.4 23 12 23z"/>',
        pa.label(42, top, "Contribution streak", "heading"),
        f'<rect class="stat-strip" x="{462 - chip_w:.1f}" y="{top - 20}" width="{chip_w:.1f}" height="24" rx="12"/>',
        pa.label(462 - chip_w / 2, top - 4, status, "stat-label", "middle"),
    ])
    # Last 30 days in our own palette (never GitHub green): busier days burn hotter, today is outlined.
    heat_y = top + 92
    counts_30 = metrics["counts_30"]
    peak = max(counts_30) or 1
    active = metrics["active_30"]
    _, heat_word, heat_light, heat_dark = heat_palette(active)
    body.extend([heat_style(heat_light, heat_dark), pa.label(18, heat_y, "Last 30 days", "stat-label"),
                 pa.label(166, heat_y, "quiet", "stat-label", "end"),
                 # Grey first, the colour of a day with no contributions, then the four levels
                 *(f'<rect x="{172 + 14 * i}" y="{heat_y - 9}" width="10" height="10" rx="2" class="{level}"/>'
                   for i, level in enumerate(("track", "e0", "e1", "e2", "e3"))),
                 pa.label(244, heat_y, heat_word, "stat-label"),
                 pa.label(462, heat_y, f"{active} of 30 days active", "stat-label", "end")])
    for i, count in enumerate(counts_30):
        level = f"e{min(3, (4 * count - 1) // peak)}" if count > 0 else "track"
        body.append(f'<rect x="{18 + i * 14.8:.1f}" y="{heat_y + 8}" width="12" height="12" rx="3" class="{level}"/>')
    body.append(f'<rect x="{18 + 29 * 14.8 - 1.5:.1f}" y="{heat_y + 6.5}" width="15" height="15" rx="4" fill="none" '
                'class="strip-accent-line" stroke-width="1.5"/>')
    # Recessed summary strip for the best-streak date window and rolling daily pace.
    span, span_sum = metrics["span"], metrics["span_sum"]
    if span_sum < 10**300:
        average = span_sum / span
        avg_num = f"{average:.2f}" if average < 10_000 else pa.compact_number(average, threshold=10_000)
        avg_title = f"{average:.2f}"
    else:
        with localcontext() as ctx:
            ctx.Emax = max(ctx.Emax, span_sum.bit_length() + 100)
            avg_dec = Decimal(span_sum) / Decimal(span)
        avg_num = pa.compact_number(avg_dec, threshold=10_000)
        avg_title = avg_num
    strip_y = heat_y + 36
    body.append(f'<rect class="stat-strip" x="18" y="{strip_y}" width="444" height="56" rx="10"/>')
    if best_end:
        best_start = best_end - timedelta(days=longest - 1)
        body.extend([
            f'<g transform="translate(32,{strip_y + 10})" fill="none" class="strip-accent-line" '
            'stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
            '<rect x="1" y="2.5" width="11" height="9.5" rx="2"/><line x1="1" y1="6" x2="12" y2="6"/>'
            '<line x1="4" y1="1" x2="4" y2="3.5"/><line x1="9" y1="1" x2="9" y2="3.5"/></g>',
            pa.label(50, strip_y + 21, "Best streak", "stat-label"),
            pa.label(32, strip_y + 42, f"{best_start:%d %b %Y} – {best_end:%d %b %Y}", "stat-value"),
            f'<line x1="272" y1="{strip_y + 11}" x2="272" y2="{strip_y + 45}" class="divider"/>',
        ])
        avg_x = 288
    else:
        avg_x = 32
    span_label = f"Last {span} day{'s' if span > 1 else ''} · avg"
    avg_limit = pa._fit_width(f"{avg_num} / day", 14, 162 if best_end else 416)
    avg_fit = f' textLength="{avg_limit}" lengthAdjust="spacingAndGlyphs"' if avg_limit else ""
    body.extend([
        f'<g transform="translate({avg_x},{strip_y + 10})" fill="none" class="strip-accent-line" '
        'stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        '<polyline points="1,7 3.5,7 5.2,2.5 7.8,11 9.5,7 12,7"/></g>',
        pa.label(avg_x + 18, strip_y + 21, span_label, "stat-label"),
        f'<text x="{avg_x}" y="{strip_y + 42}" class="stat-value" text-anchor="start"{avg_fit}>'
        f'<tspan class="number">{escape(avg_num)}</tspan>'
        f'<tspan class="stat-unit"> / day</tspan></text>',
    ])
    finish_rank_card(body, strip_y + 74, rank, counts, gradient, f"{progress_note}, current streak {current} days, "
                     f"best {longest} days, {avg_title} contributions a day")


def finish_rank_card(body, card_height, rank, counts, gradient, notes):
    pa = _pa()
    if rank == "S":
        body.extend(mythic(card_height))
    if conquered(rank, counts):
        body[:0] = summit_back(card_height)
        comet = (f'<rect x="1.5" y="1.5" width="477" height="{card_height - 3}" rx="13" fill="none" stroke-linecap="round" '
                 'pathLength="100" ')
        body.append(f'<g class="fx" aria-hidden="true">{comet}stroke="url(#prism)" stroke-width="3"/>'
                    f'{comet}stroke-width="3" stroke-dasharray="5 45" class="comet lit"/></g>')
    pa.save("metrics-activity.svg", f"README rank {rank or '?'} ({tier(rank, counts)}){notes}", body, card_height, gradient)
