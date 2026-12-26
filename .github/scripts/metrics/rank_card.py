"""Browser-safe SVG rendering for the README Rank & Contribution Streak card (and shared dial/theme helpers)."""

import math
from datetime import timedelta
from decimal import Decimal, localcontext
from html import escape

from metrics import core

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
RANK_MIN_SCALE_COUNT = 4
RANK_PRISM_CELLS = ("#818cf8", "#a855f7", "#ec4899", "#f59e0b", "#34d399", "#22d3ee")
RANK_TIER_LEVEL = {"C": 1, "C+": 1, "B-": 2, "B": 2, "B+": 2, "A-": 3, "A": 3, "A+": 4, "S": 5}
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
            'fill="url(#sweep)" transform="skewX(-20)"/></g>',
            f'<rect x="1" y="1" width="478" height="{height - 2}" rx="13" fill="none" stroke="url(#neon)" '
            'stroke-width="2"/>']


def mix(start, end, t):
    """Blend two #rrggbb colours; t runs from 0 (start) to 1 (end)."""
    channels = (round(int(start[i:i+2], 16) * (1 - t) + int(end[i:i+2], 16) * t) for i in (1, 3, 5))
    return "#" + "".join(f"{channel:02x}" for channel in channels)


def themed(name, light, dark):
    return (f'<style>.{name} {{ fill: {light} }} .{name}-line {{ stroke: {light} }} '
            f'@media (prefers-color-scheme: dark) {{ .{name} {{ fill: {dark} }} .{name}-line {{ stroke: {dark} }} }}'
            '</style>')


def conquered(rank, counts):
    return bool(counts) and rank == "S" and core.rank_score(*counts) <= core.TOP_ZERO


def tier(rank, counts=None):
    return CONQUEROR if conquered(rank, counts) else TIERS.get(rank, "unknown")


def summit_style(theme):
    look = SUMMIT[theme]
    digits = [look["neon"][i] for i in (3, 5, 0, 2, 1, 4, 3)]
    return (f'.surface {{ fill: {look["card"]} }} .stat-strip {{ fill: {look["strip"]}; stroke: {look["line"]} }} '
            f'.track, .bar-track {{ fill: {look["track"]} }} .bar-track, .divider {{ stroke: {look["line"]} }} '
            f'.dot {{ fill: {look["dots"]} }} .summit {{ fill: {look["sign"]} }} .comet {{ stroke: {look["comet"]} }} .glow {{ stop-opacity: {look["glow"]} }} '
            f'.lit {{ filter: drop-shadow(0 0 3px {look["lit"]}) }} '
            f'#ink stop:first-child {{ stop-color: {look["ink"][0]} }} #ink stop:last-child {{ stop-color: {look["ink"][1]} }} ' +
            " ".join(f".d{i} {{ stop-color: {colour} }}" for i, colour in enumerate(digits)) + " " +
            " ".join(f".t{i} {{ fill: {colour} }}" for i, colour in enumerate(look["neon"])))


def summit_back(height):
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
    sparkle = lambda x, y, size, wait, col="#fff": (
        f'<path class="twinkle" style="animation-delay: -{wait}s" fill="{col}" d="M{x} {y - size}Q{x} {y} {x + size} {y}'
        f'Q{x} {y} {x} {y + size}Q{x} {y} {x - size} {y}Q{x} {y} {x} {y - size}z"/>')
    return (
        '<g class="fx" aria-hidden="true">'
        '<ellipse cx="404" cy="46" rx="112" ry="56" fill="url(#glow-b)"/>'
        '<ellipse cx="350" cy="76" rx="84" ry="38" fill="url(#glow-a)" opacity=".78"/>'
        '<path d="M308 66 A98 52 0 0 1 476 50" fill="none" stroke="url(#prism)" stroke-width="1.3" '
        'stroke-dasharray="3 5" opacity=".60"/>'
        # Back crystalline shoulder peaks (left & right)
        '<path d="M294 86 L342 49 L382 86z" fill="url(#peak)" opacity=".44"/>'
        '<path d="M372 86 L444 32 L482 65 V86 H372z" fill="url(#peak)" opacity=".58"/>'
        # Main faceted crystal summit (lit left face + deeper shadow right face)
        '<path d="M324 86 L400 24 L400 86z" fill="url(#peak)" opacity=".92"/>'
        '<path d="M400 24 L476 86 L400 86z" fill="#1b0638" opacity=".38"/>'
        '<path d="M400 24 L434 53 L400 45z" fill="#fff" opacity=".20"/>'
        # Prismatic glowing ridge edges
        '<path d="M294 86 L342 49 L361 65 M324 86 L400 24 L476 86 M424 46 L444 32 L482 65" '
        'fill="none" stroke="url(#prism)" stroke-width="2.3" stroke-linejoin="round" class="lit"/>'
        # Crown flagpole + fluttering golden pennant + peak star (with clean top breathing room)
        '<path d="M400 24V8" stroke="#fff" stroke-width="1.9" stroke-linecap="round"/>'
        '<path d="M401 8 Q411 10.5 422 13 Q411 15.5 401 18z" fill="#ffe45e" class="lit"/>'
        + sparkle(400, 24, 5.5, 0.3, "#ffe45e")
        + sparkle(344, 25, 6.5, 0)
        + sparkle(454, 18, 6, 1.1)
        + sparkle(372, 15, 4.4, 1.7, "#ffe45e")
        + sparkle(468, 42, 4.2, 0.6)
        + sparkle(318, 39, 3.8, 1.3)
        + '</g>'
    )


def _log1p_count(count):
    n = core._clean_day_count(count)
    if n <= 0:
        return 0.0
    return math.log1p(n) if n < 10**300 else n.bit_length() * math.log(2)


def rank_activity_scale(values, min_scale=RANK_MIN_SCALE_COUNT):
    """Outlier-safe P90 log-scale cap for daily or weekly contribution counts (handles arbitrarily huge ints)."""
    active = sorted(_log1p_count(v) for v in values if core._clean_day_count(v) > 0)
    floor = math.log1p(max(1, min_scale))
    if not active:
        return floor
    p90 = active[int(0.90 * (len(active) - 1))]
    return max(floor, p90)


def rank_activity_level(count, scale_cap):
    """Map a contribution count to intensity 0..4 using outlier-safe log compression."""
    val = _log1p_count(count)
    if val <= 0:
        return 0
    cap = max(scale_cap, math.log1p(1))
    ratio = min(1.0, val / cap)
    return min(4, max(1, math.ceil(ratio * 4)))


def rank_activity_grid(history, today, levels, weeks=50, summit=False, max_alpha=1.0):
    """50-week GitHub contribution grid stretched edge-to-edge with WakaTime's left-to-right fade."""
    if not history or today is None:
        return ""
    today_row = (today.weekday() + 1) % 7
    grid_start = today - timedelta(days=(weeks - 1) * 7 + today_row)
    cleaned = {}
    for col in range(weeks):
        for row in range(7):
            day = grid_start + timedelta(days=col * 7 + row)
            if day <= today:
                cleaned[day] = core._clean_day_count(history.get(day, 0))
    if not any(cleaned.values()):
        return ""
    scale_cap = rank_activity_scale(cleaned.values())
    x0, y0, size, step = 16.0, 12.5, 7.0, 9.0
    span = max(weeks - 1, 1)
    cells = ['<g class="fx" aria-hidden="true">']
    for col in range(weeks):
        x = x0 + col * step
        col_alpha = min(1.0, max_alpha * (0.08 + 0.92 * ((col / span) ** 1.75)))
        cells.append(f'<g opacity="{col_alpha:.2f}">' if col_alpha < 0.995 else "<g>")
        prism_base = RANK_PRISM_CELLS[(col * len(RANK_PRISM_CELLS)) // weeks] if summit else None
        for row in range(7):
            day = grid_start + timedelta(days=col * 7 + row)
            if day > today:
                continue
            y = y0 + row * step
            lvl = rank_activity_level(cleaned.get(day, 0), scale_cap)
            is_today = day == today
            if lvl > 0:
                cls = ' class="rb-today"' if is_today else ""
                if summit:
                    cell_op = (0.38, 0.58, 0.80, 1.0)[lvl - 1]
                    op_attr = f' opacity="{cell_op:.2f}"' if cell_op < 1.0 else ""
                    cells.append(f'<rect{cls} x="{x:.1f}" y="{y:.1f}" width="{size:.0f}" height="{size:.0f}" rx="1.8" fill="{prism_base}"{op_attr}/>')
                else:
                    cells.append(f'<rect{cls} x="{x:.1f}" y="{y:.1f}" width="{size:.0f}" height="{size:.0f}" rx="1.8" fill="{levels[lvl - 1]}"/>')
            else:
                cells.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{size:.0f}" height="{size:.0f}" rx="1.8" fill="#fff" opacity="0.10"/>')
            if is_today:
                cells.append(f'<rect x="{x - 1:.1f}" y="{y - 1:.1f}" width="{size + 2:.0f}" height="{size + 2:.0f}" rx="2.4" fill="none" stroke="#fff" stroke-opacity=".88" stroke-width="1.2"/>')
        cells.append("</g>")
    cells.append("</g>")
    return "".join(cells)


def _smooth_spline(pts):
    """Turn (x, y) control points into a smooth quadratic SVG path."""
    if len(pts) < 2:
        return ""
    d = [f"M{pts[0][0]:.1f} {pts[0][1]:.1f}"]
    for i in range(1, len(pts) - 1):
        mx = (pts[i][0] + pts[i + 1][0]) / 2
        my = (pts[i][1] + pts[i + 1][1]) / 2
        d.append(f"Q{pts[i][0]:.1f} {pts[i][1]:.1f} {mx:.1f} {my:.1f}")
    d.append(f"L{pts[-1][0]:.1f} {pts[-1][1]:.1f}")
    return "".join(d)


def rank_skyline(history, today, accent, vivid, tier_level, weeks=50, summit=False):
    """Data-driven skyline crest sculpted by 50 weekly GitHub totals, masked with WakaTime's left-to-right fade."""
    x0, step = 19.5, 9.0
    base_y, peak_y = 82.0, (17.0 if tier_level >= 5 or summit else 22.0)
    span_y = base_y - peak_y
    weekly = []
    if history and today is not None:
        today_row = (today.weekday() + 1) % 7
        grid_start = today - timedelta(days=(weeks - 1) * 7 + today_row)
        for col in range(weeks):
            week_sum = 0
            for row in range(7):
                day = grid_start + timedelta(days=col * 7 + row)
                if day <= today:
                    week_sum += core._clean_day_count(history.get(day, 0))
            weekly.append(week_sum)
    has_real = any(weekly)
    if has_real:
        cap = rank_activity_scale(weekly, min_scale=12)
        raw = [min(1.0, _log1p_count(w) / cap) if w > 0 else 0.0 for w in weekly]
        # Gentle 3-point blend keeps real busy weeks prominent while avoiding noisy sawtooth spikes
        heights = [
            0.22 * raw[max(0, i - 1)] + 0.56 * raw[i] + 0.22 * raw[min(weeks - 1, i + 1)]
            for i in range(weeks)
        ]
    else:
        # Calm rising horizon fallback when history didn't load or account has 0 contributions
        heights = [
            0.12 + 0.34 * ((i / max(weeks - 1, 1)) ** 1.4) + 0.14 * math.sin(i * 0.38) ** 2
            for i in range(weeks)
        ]
    pts = [(x0 + i * step, base_y - h * span_y) for i, h in enumerate(heights)]
    ridge_d = _smooth_spline(pts)
    area_d = f"{ridge_d}L{pts[-1][0]:.1f} 86L{pts[0][0]:.1f} 86Z"
    parts = ['<g class="fx" mask="url(#rb-fade-mask)" aria-hidden="true">']
    if tier_level >= 2 or summit:
        parts.append(f'<path d="{area_d}" fill="url(#rb-area)"/>')
    if tier_level >= 4 or summit:
        echo_pts = [(x, min(84.0, y + 8.5 - 3.0 * math.sin(i * 0.45))) for i, (x, y) in enumerate(pts)]
        parts.append(f'<path d="{_smooth_spline(echo_pts)}" fill="none" stroke="{accent}" stroke-opacity=".35" stroke-width="1.3"/>')
    stroke_ref = "url(#prism)" if summit else "url(#rb-ridge)"
    stroke_w = "2.4" if (tier_level >= 5 or summit) else "2.0" if tier_level >= 2 else "1.6"
    glow_attr = ' filter="url(#rb-glow)"' if (tier_level >= 3 or summit) else ""
    parts.append(f'<path d="{ridge_d}" fill="none" stroke="{stroke_ref}" stroke-width="{stroke_w}" stroke-linecap="round"{glow_attr}/>')
    if (tier_level >= 2 or summit) and has_real:
        # Highlight up to 3 local peak weeks in the visible right half (col >= 18)
        candidates = [
            (heights[i], pts[i][0], pts[i][1])
            for i in range(18, weeks - 1)
            if heights[i] >= 0.35 and heights[i] >= heights[i - 1] and heights[i] >= heights[i + 1]
        ]
        if not candidates:
            best_i = max(range(18, weeks), key=lambda i: heights[i])
            if heights[best_i] >= 0.25:
                candidates = [(heights[best_i], pts[best_i][0], pts[best_i][1])]
        peaks = sorted(candidates, reverse=True)[:3]
        for idx, (_, px, py) in enumerate(peaks):
            if tier_level >= 3 or summit:
                s = 5.4 if idx == 0 else 4.1
                col = "#ffe45e" if summit else ("#67e8f9" if tier_level >= 5 else "#fff")
                parts.append(
                    f'<path class="rb-twinkle" style="animation-delay:-{idx * 0.7:.1f}s" fill="{col}" '
                    f'd="M{px:.1f} {py - s:.1f}Q{px:.1f} {py:.1f} {px + s:.1f} {py:.1f}'
                    f'Q{px:.1f} {py:.1f} {px:.1f} {py + s:.1f}Q{px:.1f} {py:.1f} {px - s:.1f} {py:.1f}Z"/>'
                )
            else:
                parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="2.3" fill="#fff" opacity=".88"/>')
                parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="4.8" fill="{vivid}" opacity=".28"/>')
    parts.append("</g>")
    return "".join(parts)


def rank_tier_decor(tier_level, accent, vivid, aura, summit=False):
    """Progressive prestige overlays inside the 480x86 banner — grows richer from Bronze (C) to Conqueror (S★)."""
    parts = ['<g class="fx" aria-hidden="true">']
    if tier_level >= 1 or summit:
        parts.append('<ellipse cx="420" cy="76" rx="135" ry="52" fill="url(#rb-aura)"/>')
    if tier_level >= 2 or summit:
        # Subtle metallic diagonal corner facet on the right
        parts.append(f'<polygon points="348,0 416,0 374,86 306,86" fill="{aura}" opacity=".08"/>')
    if tier_level >= 3 or summit:
        # Diamond / Master+ crystalline light beams & crisp facet gleams
        parts.append('<ellipse cx="340" cy="14" rx="126" ry="46" fill="url(#rb-aura2)"/>')
        parts.append(f'<polygon points="416,0 474,0 434,86 376,86" fill="#fff" opacity=".10"/>')
        parts.append('<line x1="348" y1="0" x2="306" y2="86" stroke="#fff" stroke-opacity=".14" stroke-width="1"/>')
        parts.append('<line x1="416" y1="0" x2="376" y2="86" stroke="#fff" stroke-opacity=".16" stroke-width="1"/>')
    if tier_level >= 4 or summit:
        # Grandmaster / Mythic / Conqueror holographic foil shimmer & starlight dust on right half
        parts.append('<rect class="rb-sheen" x="-90" y="0" width="90" height="86" fill="url(#rb-sheen)" transform="skewX(-18)"/>')
        for i, (sx, sy, sr, wait) in enumerate(((292, 16, 1.4, 0.2), (334, 24, 1.2, 1.1), (386, 14, 1.6, 0.6),
                                                (432, 20, 1.3, 1.5), (462, 32, 1.5, 0.9), (446, 62, 1.2, 1.8))):
            star_col = "#67e8f9" if (tier_level >= 5 and i % 2 == 0) else "#fff"
            parts.append(f'<circle class="rb-twinkle" style="animation-delay:-{wait}s" cx="{sx}" cy="{sy}" r="{sr}" fill="{star_col}" opacity=".82"/>')
    if tier_level == 5 and not summit:
        # Mythic S exclusive: neon aurora + subtle crystalline horizon silhouette + constellation stars
        parts.append('<ellipse cx="442" cy="24" rx="95" ry="46" fill="url(#rb-aura)"/>')
        parts.append('<path d="M336 86 L396 34 L444 86 M404 86 L450 44 L482 72" fill="none" '
                     'stroke="url(#rb-ridge)" stroke-opacity=".42" stroke-width="1.6" stroke-linejoin="round"/>')
        for sx, sy, s, wait, col in ((396, 34, 5.2, 0.1, "#67e8f9"), (450, 44, 4.0, 0.9, "#ffe45e"), (362, 19, 3.6, 1.4, "#fff")):
            parts.append(
                f'<path class="rb-twinkle" style="animation-delay:-{wait}s" fill="{col}" '
                f'd="M{sx} {sy - s}Q{sx} {sy} {sx + s} {sy}Q{sx} {sy} {sx} {sy + s}'
                f'Q{sx} {sy} {sx - s} {sy}Q{sx} {sy} {sx} {sy - s}z"/>'
            )
    if summit:
        parts.append(summit_peaks())
    parts.append("</g>")
    return "".join(parts)


def rank_banner(caption, value, rank, history, today, summit=False):
    """Dynamic Hybrid README Rank banner: 50-week contribution grid + data-driven skyline + progressive tier prestige."""
    gradient, accent, badge, vivid = RANK_THEMES.get(rank, RANK_THEMES["B-"]) if rank else UNKNOWN
    levels, aura = RANK_BANNER.get(rank, RANK_BANNER["B-"]) if rank else UNKNOWN_BANNER
    tier_level = 6 if summit else RANK_TIER_LEVEL.get(rank, 0)
    text = str(value)
    grid = rank_activity_grid(history, today, levels, summit=summit, max_alpha=0.82 if tier_level <= 1 else 1.0)
    sky = rank_skyline(history, today, accent, vivid, tier_level, summit=summit)
    decor = rank_tier_decor(tier_level, accent, vivid, aura, summit=summit)
    if tier_level >= 5 and not summit:
        ridge_stops = ('<stop offset="0" stop-color="#ff006e" stop-opacity=".55"/>'
                       '<stop offset=".55" stop-color="#c026ff"/><stop offset="1" stop-color="#00e5ff"/>')
    else:
        ridge_stops = (f'<stop offset="0" stop-color="{accent}" stop-opacity=".45"/>'
                       f'<stop offset=".6" stop-color="{accent}"/><stop offset="1" stop-color="#fff"/>')
    scrim_color = "#1b0638" if summit else gradient[0]
    aura_op = ".34" if tier_level >= 4 else ".24" if tier_level >= 2 else ".16"
    area_op = ".30" if tier_level >= 4 else ".22"
    style = (
        "<style>"
        f".rb-orb {{ stop-color: {badge}; stop-opacity: .09 }} "
        ".rb-today { animation: rb-breathe 2.6s ease-in-out infinite } "
        ".rb-twinkle { animation: rb-twinkle 2.4s ease-in-out infinite alternate } "
        ".rb-sheen { animation: rb-sheen 5.2s ease-in-out infinite } "
        "@keyframes rb-breathe { 50% { opacity: .60 } } "
        "@keyframes rb-twinkle { from { opacity: .20 } to { opacity: .95 } } "
        "@keyframes rb-sheen { 0% { transform: translateX(-110px) skewX(-18deg) } "
        "55%, 100% { transform: translateX(620px) skewX(-18deg) } } "
        "@media (prefers-reduced-motion: reduce) { .rb-today, .rb-twinkle, .rb-sheen { animation: none } .rb-sheen { opacity: 0 } } "
        f"@media (prefers-color-scheme: dark) {{ .rb-orb {{ stop-color: {accent}; stop-opacity: .14 }} }}"
        "</style>"
    )
    defs = (
        "<defs>"
        '<clipPath id="rb-clip"><rect width="480" height="86" rx="14"/></clipPath>'
        '<linearGradient id="rb-fade" x1="0" y1="0" x2="1" y2="0">'
        '<stop offset="0" stop-color="#fff" stop-opacity=".07"/>'
        '<stop offset=".38" stop-color="#fff" stop-opacity=".32"/>'
        '<stop offset=".74" stop-color="#fff" stop-opacity=".95"/>'
        '<stop offset="1" stop-color="#fff" stop-opacity="1"/></linearGradient>'
        '<mask id="rb-fade-mask"><rect width="480" height="86" fill="url(#rb-fade)"/></mask>'
        '<linearGradient id="rb-scrim" x1="0" y1="0" x2="1" y2="0">'
        f'<stop offset="0" stop-color="{scrim_color}" stop-opacity=".62"/>'
        f'<stop offset=".38" stop-color="{scrim_color}" stop-opacity=".34"/>'
        f'<stop offset=".72" stop-color="{scrim_color}" stop-opacity="0"/></linearGradient>'
        '<radialGradient id="rb-ambient" cx="85%" cy="10%" r="65%">'
        f'<stop offset="0" class="rb-orb"/><stop offset="1" stop-color="{accent}" stop-opacity="0"/></radialGradient>'
        + (f'<radialGradient id="rb-aura"><stop offset="0" stop-color="{aura}" stop-opacity="{aura_op}"/>'
           f'<stop offset="1" stop-color="{aura}" stop-opacity="0"/></radialGradient>' if tier_level >= 1 or summit else "")
        + (f'<radialGradient id="rb-aura2"><stop offset="0" stop-color="{vivid}" stop-opacity=".26"/>'
           f'<stop offset="1" stop-color="{vivid}" stop-opacity="0"/></radialGradient>' if tier_level >= 3 or summit else "")
        + (f'<linearGradient id="rb-area" x1="0" y1="0" x2="0" y2="1">'
           f'<stop offset="0" stop-color="{aura}" stop-opacity="{area_op}"/>'
           f'<stop offset="1" stop-color="{aura}" stop-opacity="0"/></linearGradient>' if tier_level >= 2 or summit else "")
        + (f'<linearGradient id="rb-ridge" x1="0" y1="0" x2="1" y2="0">{ridge_stops}</linearGradient>' if not summit else "")
        + ('<linearGradient id="rb-sheen" x1="0" y1="0" x2="1" y2="0">'
           '<stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".22"/>'
           '<stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>' if tier_level >= 4 or summit else "")
        + ('<filter id="rb-glow" x="-10%" y="-40%" width="120%" height="180%"><feGaussianBlur stdDeviation="2.0" result="b"/>'
           '<feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>' if tier_level >= 3 or summit else "")
        + "</defs>"
    )
    hero = core.label(18, 64, text, "hero", max_width=core._fit_width(text, 28, 320 if grid else 444))
    if summit:
        hero = hero.replace("</text>", '<tspan class="crown"> ★</tspan></text>')
    return [
        style,
        defs,
        '<rect class="fx" x="1" y="86" width="478" height="44" fill="url(#rb-ambient)" aria-hidden="true"/>',
        '<rect width="480" height="86" rx="14" fill="url(#ink)"/>',
        f'<g clip-path="url(#rb-clip)">{grid}{sky}{decor}'
        '<rect class="fx" width="480" height="86" fill="url(#rb-scrim)" aria-hidden="true"/></g>',
        core.label(18, 28, caption, "kicker"),
        hero,
    ]


def summit_panel(body, y):
    print("::notice::README rank S: top 0.00% reached")
    bar_x, bar_y, bar_w = 112, y + 21, 164
    body.extend([core.label(18, y + 4, "Top 0.00% reached", "summit"), core.label(17, y + 39, "100%", "score"),
                 f'<defs><clipPath id="rank-bar-clip"><rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="12" rx="6"/></clipPath></defs>',
                 f'<rect class="bar-track" x="{bar_x}" y="{bar_y}" width="{bar_w}" height="12" rx="6"/>',
                 f'<g class="bar-fill" clip-path="url(#rank-bar-clip)"><rect class="flow" x="{bar_x}" y="{bar_y}" '
                 f'width="{bar_w + 172}" height="12" fill="url(#prism)"/></g>',
                 *grade_dial(376, y + 112, "S", 1, conquered=True),
                 core.label(376, y + 134, "Top 0.00%", "meta", "middle")])
    for i, (_, plural, _) in enumerate(core.RANK_LEVERS):
        text, line = f"999 Femtillion {plural}", y + 64 + 19 * i
        body.append(f'<g class="dance"><path class="t{i}" transform="translate(18,{line - 11})" aria-hidden="true" '
                    'd="M6 0l1.8 4.1 4.2.4-3.2 2.9 1 4.3L6 9.4 2.2 11.7l1-4.3L0 4.5l4.2-.4z"/>')
        body.append(core.label(37, line, text, f"comparison t{i}", max_width=core._fit_width(text, 15, 245)) + '</g>')
    body.append(core.label(18, y + 180, "Nothing left to climb. Go touch grass", "meta"))
    return y + 192, ", top 0.00% reached"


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


def rank_panel(body, y, rank, counts):
    grades = [grade for _, grade in core.RANK_LEVELS]
    index = grades.index(rank)
    score = core.rank_score(*counts)
    upper, (target, upcoming) = core.RANK_LEVELS[index][0], core.RANK_LEVELS[index - 1] if index else (core.TOP_ZERO, None)
    if conquered(rank, counts):
        return summit_panel(body, y)
    within = min(max((upper - score) / (upper - target), 0), 1)
    progress = min(99, math.floor(100 * within + 0.5))
    goal = upcoming or "top 0.00%"
    amounts = {i: core.rank_needs(counts, i, target) for _, _, i in core.RANK_LEVERS}
    mixed = min(filter(None, amounts.values()), default=math.inf) > core.MOST_OF_ANYTHING
    if mixed:
        amounts = dict(enumerate(core.rank_mix(counts, target)))
        quest = {i: amount for i, amount in amounts.items() if amount}
        mixed = len(quest) > 1
        quest = quest if mixed else {}
    else:
        quest = core.side_quest(counts, target, [amounts[i] for i in range(6)])
    wanted = lambda i, amount: (f"+{core.compact_number(amount, threshold=1_000_000)} "
                                f"{next(names[amount != 1] for *names, idx in core.RANK_LEVERS if idx == i)}")
    by_size = lambda group: [(i, wanted(i, amount)) for i, amount in sorted(group.items(), key=lambda item: item[1])]
    singles = [] if mixed else by_size({i: amount for i, amount in amounts.items() if amount is not None and
                                        (amount <= core.MOST_OF_ANYTHING or i not in quest)})
    tasks = " and ".join(text for _, text in by_size(quest))
    print(f"::notice::README rank {rank}: {progress}% of the way to {goal} (top {score:.2f}%); "
          f"needs {tasks if mixed else ' or '.join([*(text for _, text in singles), *([f'({tasks})'] if quest else [])])}")
    next_grade = upcoming or rank
    start_light, end_light = RANK_THEMES[rank][2], RANK_THEMES[next_grade][2]
    start_dark, end_dark = RANK_THEMES[rank][1], RANK_THEMES[next_grade][1]
    tint = themed("progress", mix(start_light, end_light, within), mix(start_dark, end_dark, within))
    bar_x = 84 if progress < 10 else 104
    bar_w, bar_y = 276 - bar_x, y + 21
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
    body.extend([tint, bar_defs, core.label(18, y+4, f"Progress to {goal}", "meta"),
                 core.label(17, y+39, f"{progress}%", "score progress"),
                 f'<rect class="bar-track" x="{bar_x}" y="{bar_y}" width="{bar_w}" height="12" rx="6"/>',
                 f'<rect class="bar-fill" x="{bar_x}" y="{bar_y}" width="{fill_w:.1f}" height="12" rx="6" '
                 f'fill="url(#rank-bar)" clip-path="url(#rank-bar-clip)"/>',
                 *bar_fx,
                 *grade_dial(376, dial_cy, rank, within),
                 core.label(376, dial_cy + 22, f"Top {score:.2f}%" if not upcoming else
                            f"Top {core.shown_top(score, target):.1f}%  ·  {upcoming} at {target:g}%", "meta", "middle")])
    line = y + 45
    reached = f"This alone reaches {goal}" if len(singles) == 1 else f"Any one of these reaches {goal}"
    for _, text in singles:
        line += 19
        size, font_px = (" xtight", 11.5) if len(text) > 36 else (" tight", 13.5) if len(text) > 28 else ("", 15.0)
        body.append(core.label(18, line, text, "comparison progress" + size, max_width=core._fit_width(text, font_px, 264)))
    if singles:
        line += 21
        body.append(core.label(18, line, reached, "meta"))
    if quest:
        line = quest_box(body, line + 13 if singles else y + 51, counts, quest, by_size(quest),
                         f"Or a quest: do all {len(quest)}" if singles else f"Quest: do all {len(quest)} to reach {goal}")
    return max(line + 13, y + 146), f", {progress}% of the way to {goal}"


def quest_box(body, top, counts, quest, tasks, title):
    height = 30 + 19 * len(quest)
    body += [f'<rect x="18" y="{top}" width="264" height="{height}" rx="10" fill="none" class="progress-line" stroke-width="1.5"/>',
             core.label(30, top + 19, title, "meta", max_width=core._fit_width(title, 13, 240))]
    for i, (index, text) in enumerate(tasks):
        line = top + 39 + 19 * i
        q_w = max(3, 72 * counts[index] / (counts[index] + quest[index]))
        body += [core.label(30, line, text, "comparison progress", max_width=core._fit_width(text, 15, 158)),
                 f'<rect class="bar-track" x="198" y="{line - 9}" width="72" height="8" rx="4"/>',
                 f'<rect class="bar-fill progress" x="198" y="{line - 9}" width="{q_w:.1f}" height="8" rx="4"/>',
                 f'<rect class="fx bar-gloss" x="199" y="{line - 8}" width="{max(0, q_w - 2):.1f}" height="2.2" rx="1.1"/>']
    return top + height


def unknown_panel(body, y, counts):
    body.append(core.label(18, y + 4, "What GitHub answered", "heading"))
    names = ("Commits", "Pull requests", "Issues", "Reviews", "Stars", "Followers")
    for i, (name, count) in enumerate(zip(names, counts)):
        text = "–" if count is None else core.compact_number(count)
        body += [core.label(18, y + 35 + 22 * i, name, "meta" if count is None else ""),
                 core.label(268, y + 35 + 22 * i, text, "capped" if count is None else "number", "end",
                            max_width=core._fit_width(text, 15, 150))]
    body += [*grade_dial(376, y + 112, None, 0), core.label(376, y + 134, "Rank unknown", "meta", "middle"),
             core.label(18, y + 174, "Without the rest, any rank would be a guess", "meta")]
    return y + 186, ""


def grade_dial(cx, cy, rank, within, conquered=False):
    ladder = [grade for _, grade in reversed(core.RANK_LEVELS)]
    slices, radius, gap = len(ladder), 80, 0.012
    angle = lambda fraction: math.pi * (1 - fraction)
    point = lambda r, a: f"{cx + r*math.cos(a):.1f} {cy - r*math.sin(a):.1f}"
    parts = []
    for i, grade in enumerate(ladder):
        start, end = angle(i / slices) - gap, angle((i + 1) / slices) + gap
        parts.append(f'<path d="M{point(radius, start)} A{radius} {radius} 0 0 1 {point(radius, end)}" fill="none" '
                     f'stroke="{RANK_THEMES[grade][3] if rank else OFF}" stroke-width="{12 if grade == rank or conquered else 7}"{" class=\"lit\"" if conquered else ""}/>')
        middle = angle((i + 0.5) / slices)
        parts.append(core.label(f"{cx + 60*math.cos(middle):.1f}", f"{cy - 60*math.sin(middle) + 4:.1f}", grade,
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


def heat_style(light, dark):
    levels = lambda colours: " ".join(f".e{i} {{ fill: {c} }}" for i, c in enumerate(colours))
    return f"<style>{levels(light)} @media (prefers-color-scheme: dark) {{ {levels(dark)} }}</style>"


def streak_status(current, longest, record, quiet):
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
    loaded, history = history is not None, history or {}
    metrics = core.contribution_metrics(history, joined, today) if loaded else None
    total = metrics["total"] if metrics else 0
    current = metrics["current"] if metrics else 0
    longest = metrics["longest"] if metrics else 0
    best_end = metrics["best_end"] if metrics else None
    last = metrics["last"] if metrics else None
    gradient, accent, badge, longest_color = RANK_THEMES.get(rank, RANK_THEMES["B-"]) if rank else UNKNOWN
    summit = conquered(rank, counts)
    body = rank_banner(
        f"{CONQUEROR.upper()}  ·  EVERY STAT MAXED" if summit else f"GITHUB README RANK  ·  {tier(rank).upper()}",
        f"Grade {rank}" if rank else "Rank can't be calculated",
        rank,
        history if loaded else None,
        today,
        summit=summit,
    )
    total_str = f"{total:,}" if total < 10**15 else core.compact_number(total, threshold=10**15)
    headline = f"{total_str} contributions since {joined.day} {joined:%b %Y}" if loaded else f"On GitHub since {joined.day} {joined:%b %Y}"
    body.append(core.label(18, 116, headline, "name" if loaded else "name date", max_width=core._fit_width(headline, 17, 444)))
    for index, grade in enumerate(("C", "C+", "B-", "B", "B+", "A-", "A", "A+", "S")):
        x = 18 + index * 50
        active = grade == rank or summit
        fill = f'fill="{RANK_THEMES[grade][2] if summit else badge}"' if active else 'class="track"'
        body.append(f'<rect x="{x}" y="133" width="42" height="30" rx="8" {fill}/>')
        body.append(core.label(x+21, 154, grade, "kicker" if active else "number" if rank else "meta", "middle"))
    panel_end, progress_note = (196, "") if not counts else rank_panel(body, 196, rank, counts) if rank else unknown_panel(body, 196, counts)
    if panel_end > 196:
        top = panel_end + 40
        body.append(f'<line x1="18" y1="{top - 34}" x2="462" y2="{top - 34}" class="divider"/>')
    else:
        top = 200
    if not loaded:
        body += [core.label(18, top, "Contribution streak", "heading"), core.label(462, top - 2, "Didn't load. Try again", "meta", "end"),
                 *(f'<rect x="{18 + i * 14.8:.1f}" y="{top + 18}" width="12" height="12" rx="3" class="track"/>' for i in range(30))]
        return finish_rank_card(body, top + 48, rank, counts, gradient, progress_note)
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
        body.append(core.label(18, y, caption))
        body.append(f'<rect class="track" x="109" y="{y-11}" width="245" height="9" rx="4"/>')
        width = 245 * days / max(longest, 1)
        cid = f"streak-bar-{idx}"
        if width > 0:
            body.append(f'<defs><clipPath id="{cid}"><rect x="109" y="{y-11}" width="{width:.1f}" height="9" rx="4"/></clipPath></defs>')
        body.append(f'<rect fill="{color}" x="109" y="{y-11}" width="{width:.1f}" height="9" rx="4"/>')
        if width > 0:
            flow = f'<rect class="streak-flow" x="109" y="{y-11}" width="490" height="9" fill="url(#rainbow-flow)"/>' if on_record else ""
            body.append(
                f'<g class="fx" clip-path="url(#{cid})">{flow}'
                f'<rect class="bar-gloss" x="109" y="{y-10}" width="{width:.1f}" height="2.6" rx="1.3"/>'
                f'<rect class="bar-shine" x="109" y="{y-11}" width="56" height="9" fill="url(#streak-shine)"'
                f'{" style=\"animation-delay:-1.2s\"" if idx else ""}/></g>'
            )
        body.append(core.label(462, y, f"{days:,} day" if days == 1 else f"{days:,} days", "number", "end"))
    status = streak_status(current, longest, metrics["record"], (today - last).days if last else None)
    chip_w = len(status) * 6.6 + 24
    flame_cls = ' class="fx flame-glow"' if on_record else ""
    body.extend([
        themed("strip-accent", badge, accent),
        f'<path transform="translate(14,{top - 22}) scale(.95)" fill="{current_color}" aria-hidden="true"{flame_cls} '
        'd="M12 23c-4.4 0-8-3.1-8-7.7 0-3.2 1.9-5.7 3.6-7.6.4 1.6 1.4 2.9 2.6 3.4C10 7.5 11.5 3.6 15 1c-.6 3 '
        '.5 5.4 2.1 7.4C18.8 10.4 20 12.6 20 15.3 20 19.9 16.4 23 12 23z"/>',
        core.label(42, top, "Contribution streak", "heading"),
        f'<rect class="stat-strip" x="{462 - chip_w:.1f}" y="{top - 20}" width="{chip_w:.1f}" height="24" rx="12"/>',
        core.label(462 - chip_w / 2, top - 4, status, "stat-label", "middle"),
    ])
    heat_y = top + 92
    counts_30 = metrics["counts_30"]
    peak = max(counts_30) or 1
    active = metrics["active_30"]
    _, heat_word, heat_light, heat_dark = heat_palette(active)
    body.extend([heat_style(heat_light, heat_dark), core.label(18, heat_y, "Last 30 days", "stat-label"),
                 core.label(166, heat_y, "quiet", "stat-label", "end"),
                 *(f'<rect x="{172 + 14 * i}" y="{heat_y - 9}" width="10" height="10" rx="2" class="{level}"/>'
                   for i, level in enumerate(("track", "e0", "e1", "e2", "e3"))),
                 core.label(244, heat_y, heat_word, "stat-label"),
                 core.label(462, heat_y, f"{active} of 30 days active", "stat-label", "end")])
    for i, count in enumerate(counts_30):
        level = f"e{min(3, (4 * count - 1) // peak)}" if count > 0 else "track"
        body.append(f'<rect x="{18 + i * 14.8:.1f}" y="{heat_y + 8}" width="12" height="12" rx="3" class="{level}"/>')
    body.append(f'<rect x="{18 + 29 * 14.8 - 1.5:.1f}" y="{heat_y + 6.5}" width="15" height="15" rx="4" fill="none" '
                'class="strip-accent-line" stroke-width="1.5"/>')
    span, span_sum = metrics["span"], metrics["span_sum"]
    if span_sum < 10**300:
        average = span_sum / span
        avg_num = f"{average:.2f}" if average < 10_000 else core.compact_number(average, threshold=10_000)
        avg_title = f"{average:.2f}"
    else:
        with localcontext() as ctx:
            ctx.Emax = max(ctx.Emax, span_sum.bit_length() + 100)
            avg_dec = Decimal(span_sum) / Decimal(span)
        avg_num = core.compact_number(avg_dec, threshold=10_000)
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
            core.label(50, strip_y + 21, "Best streak", "stat-label"),
            core.label(32, strip_y + 42, f"{best_start:%d %b %Y} – {best_end:%d %b %Y}", "stat-value"),
            f'<line x1="272" y1="{strip_y + 11}" x2="272" y2="{strip_y + 45}" class="divider"/>',
        ])
        avg_x = 288
    else:
        avg_x = 32
    span_label = f"Last {span} day{'s' if span > 1 else ''} · avg"
    avg_limit = core._fit_width(f"{avg_num} / day", 14, 162 if best_end else 416)
    avg_fit = f' textLength="{avg_limit}" lengthAdjust="spacingAndGlyphs"' if avg_limit else ""
    body.extend([
        f'<g transform="translate({avg_x},{strip_y + 10})" fill="none" class="strip-accent-line" '
        'stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        '<polyline points="1,7 3.5,7 5.2,2.5 7.8,11 9.5,7 12,7"/></g>',
        core.label(avg_x + 18, strip_y + 21, span_label, "stat-label"),
        f'<text x="{avg_x}" y="{strip_y + 42}" class="stat-value" text-anchor="start"{avg_fit}>'
        f'<tspan class="number">{escape(avg_num)}</tspan>'
        f'<tspan class="stat-unit"> / day</tspan></text>',
    ])
    finish_rank_card(body, strip_y + 74, rank, counts, gradient, f"{progress_note}, current streak {current} days, "
                     f"best {longest} days, {avg_title} contributions a day")


def finish_rank_card(body, card_height, rank, counts, gradient, notes):
    if rank == "S":
        body.extend(mythic(card_height))
    if conquered(rank, counts):
        body[:0] = summit_back(card_height)
        comet = (f'<rect x="1.5" y="1.5" width="477" height="{card_height - 3}" rx="13" fill="none" stroke-linecap="round" '
                 'pathLength="100" ')
        body.append(f'<g class="fx" aria-hidden="true">{comet}stroke="url(#prism)" stroke-width="3"/>'
                    f'{comet}stroke-width="3" stroke-dasharray="5 45" class="comet lit"/></g>')
    core.save("metrics-activity.svg", f"README rank {rank or '?'} ({tier(rank, counts)}){notes}", body, card_height, gradient)
