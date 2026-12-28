"""README Rank & Contribution Streak SVG renderer (delegates to single-source Rust `rank_engine`).

Shared dial/theme helpers (`dial`, `rainbow`, `themed`) stay here for CI-only `wakatime_card.py`.
"""

import math
from datetime import timedelta
from pathlib import Path

from metrics import _rust, core

_THEMES = core.load_data("card-themes.json")
RANK_THEMES = {
    g: (tuple(v["gradient"]), v["dark_accent"], v["light_badge"], v["vivid"])
    for g, v in _THEMES["rank_themes"].items()
}
RANK_BANNER = {
    g: (tuple(v["levels"]), v["aura"])
    for g, v in _THEMES["rank_themes"].items()
}
TIERS = dict(_THEMES["tiers"])
CONQUEROR = _THEMES["conqueror"]
_U = _THEMES["unknown"]
UNKNOWN = (tuple(_U["gradient"]), _U["dark_accent"], _U["light_badge"], _U["vivid"])
UNKNOWN_BANNER = (tuple(_U["levels"]), _U["aura"])
RAINBOW_BAR = tuple(_THEMES["rainbow_bar"])
PACE = tuple(tuple(p) for p in _THEMES["pace"])
RAINBOW = {k: tuple(v) for k, v in _THEMES["rainbow"].items()}
SUMMIT = {
    mode: {k: tuple(v) if isinstance(v, list) else v for k, v in cfg.items()}
    for mode, cfg in _THEMES["summit"].items()
}
PRISM = tuple(_THEMES["prism"])
ABOVE_AVERAGE = _THEMES["above_average"]
REDLINE = _THEMES["redline"]
NEEDLE = {k: tuple(v) for k, v in _THEMES["needle"].items()}
NEON = {k: tuple(v) for k, v in _THEMES["neon"].items()}
OFF = _THEMES["off"]

_STREAK_COPY = core._STREAK_COPY
HEAT_PALETTES = core.HEAT_PALETTES
MILESTONES = {int(k): v for k, v in _STREAK_COPY["milestones"].items()}
RECORD_RUN = [(start, line) for start, line in _STREAK_COPY["record_run"]]
CHASE = [(start, line) for start, line in _STREAK_COPY["chase"]]
LAST_DAYS = {int(k): v for k, v in _STREAK_COPY["last_days"].items()}
QUIET = [(start, line) for start, line in _STREAK_COPY["quiet"]]
FIRST_COMMIT = _STREAK_COPY["first_commit"]
DAY_ONE_AGAIN = _STREAK_COPY["day_one_again"]
heat_palette = core.heat_palette


def themed(name, light, dark):
    return (f'<style>.{name} {{ fill: {light} }} .{name}-line {{ stroke: {light} }} '
            f'@media (prefers-color-scheme: dark) {{ .{name} {{ fill: {dark} }} .{name}-line {{ stroke: {dark} }} }}'
            '</style>')


def conquered(rank, counts):
    return _rust.call("conquered", grade=rank, counts=core._clean_opt_counts(counts))


def tier(rank, counts=None):
    return CONQUEROR if conquered(rank, counts) else TIERS.get(rank, "unknown")


def rainbow(name, x1, y1, x2, y2, colours=RAINBOW):
    stops = "".join(f'<stop offset="{i / (len(colours["light"]) - 1):g}" class="rb{i}"/>' for i in range(len(colours["light"])))
    shades = lambda theme: " ".join(f".rb{i} {{ stop-color: {c} }}" for i, c in enumerate(colours[theme]))
    return (f'<defs><linearGradient id="{name}-text">{stops}</linearGradient>'
            f'<linearGradient id="{name}-needle" gradientUnits="userSpaceOnUse" x1="{x1}" y1="{y1}" '
            f'x2="{x2}" y2="{y2}">{stops}</linearGradient></defs>'
            f'<style>{shades("light")} .{name} {{ fill: url(#{name}-text) }} .{name}-line {{ stroke: url(#{name}-needle) }} '
            f'@media (prefers-color-scheme: dark) {{ {shades("dark")} }}</style>')


def dial(cx, cy, fraction, labels, zones, needle):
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
            parts.append(core.label(f"{cx + 37*cos:.1f}", f"{cy - 37*sin + 4:.1f}", labels[step], "meta", "middle"))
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


def rank_stat_ratios(counts, summit=False):
    return _rust.call("rank_stat_ratios", counts=core._clean_opt_counts(counts), summit=bool(summit))


def rank_stat_crystal(counts, levels, accent, vivid, aura, tier_level, summit=False):
    return _rust.call(
        "rank_stat_crystal",
        counts=core._clean_opt_counts(counts),
        levels=list(levels),
        aura=str(aura),
        tier_level=int(tier_level),
        summit=bool(summit),
    )


def streak_status(current, longest, record, quiet):
    return _rust.call(
        "streak_status",
        current=int(current),
        longest=int(longest),
        record=bool(record),
        quiet=None if quiet is None else int(quiet),
    )


def rank_panel(body, y, rank, counts):
    res = _rust.call("rank_panel", y=int(y), grade=rank, counts=core._clean_rank_counts(counts))
    body.extend(res["body"])
    return res["y"], res["note"]


def render_rank_streak(history, joined, today, rank, counts=None):
    """Render `images/metrics-activity.svg` via the single-source Rust `rank_engine`."""
    start = min(joined, today)
    dense = None
    if history is not None:
        length = max(1, (today - start).days + 1)
        dense = [min(core._clean_day_count(history.get(start + timedelta(days=i), 0)), core._MAX_U64_DAY)
                 for i in range(length)]
    svg = _rust.call(
        "render_rank_streak",
        days=dense,
        joined=start.isoformat(),
        today=today.isoformat(),
        grade=rank,
        counts=core._clean_opt_counts(counts),
    )
    Path("images").mkdir(exist_ok=True)
    Path("images", "metrics-activity.svg").write_bytes(svg.encode("utf8"))
    return svg
