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
RANK_PRISM_FACETS = ("#ff2bd6", "#ffb300", "#faff5c", "#2bffb1", "#00d9ff", "#a45cff")
RANK_TIER_LEVEL = {"C": 1, "C+": 1, "B-": 2, "B": 2, "B+": 2, "A-": 3, "A": 3, "A+": 4, "S": 5}
CREST_CX, CREST_CY, CREST_R = 406.0, 43.0, 33.0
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


def _sparkle(x, y, size, wait, col="#fff", cls="rb-twinkle"):
    return (f'<path class="{cls}" style="animation-delay:-{wait:.1f}s" fill="{col}" '
            f'd="M{x:.1f} {y - size:.1f}Q{x:.1f} {y:.1f} {x + size:.1f} {y:.1f}'
            f'Q{x:.1f} {y:.1f} {x:.1f} {y + size:.1f}Q{x:.1f} {y:.1f} {x - size:.1f} {y:.1f}Z"/>')


def rank_stat_ratios(counts, summit=False):
    """Normalize (commits, prs, issues, reviews, stars, followers) into [0..1] mastery values using calculateRank curves."""
    if summit:
        return [1.0] * 6
    if not counts or len(counts) < 6:
        return [None] * 6
    out = []
    for idx, raw in enumerate(counts[:6]):
        if raw is None or isinstance(raw, bool):
            out.append(None)
            continue
        val = core._clean_day_count(raw)
        if idx < 4:
            median = (1000, 50, 25, 2)[idx]
            out.append(1.0 if val >= 1024 * median else 1.0 - 2.0 ** (-val / median))
        else:
            median = 50 if idx == 4 else 10
            out.append(1.0 if val >= 10**18 else val / (val + median))
    return out


def _hex_points(cx, cy, radii):
    """6 hex vertices starting from top (-90 deg) moving clockwise."""
    pts = []
    for i, r in enumerate(radii):
        a = math.radians(-90 + i * 60)
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def summit_peaks():
    """Conqueror S★ royal crown emblem & radiant cosmic starburst centerpiece at the heart of the crest."""
    cx, cy = CREST_CX, CREST_CY
    return (
        '<g class="fx" aria-hidden="true">'
        f'<ellipse cx="{cx:.0f}" cy="{cy:.0f}" rx="98" ry="54" fill="url(#glow-b)"/>'
        f'<ellipse cx="{cx - 46:.0f}" cy="{cy + 24:.0f}" rx="74" ry="34" fill="url(#glow-a)" opacity=".75"/>'
        # Royal outer golden halo ring + dual crossed cosmic prism orbits
        f'<circle class="rb-halo" cx="{cx:.0f}" cy="{cy:.0f}" r="42" pathLength="252" fill="none" stroke="#ffe45e" stroke-opacity=".55" stroke-width="1.2" stroke-dasharray="3 4"/>'
        f'<ellipse cx="{cx:.0f}" cy="{cy:.0f}" rx="58" ry="17" fill="none" stroke="url(#prism)" stroke-width="1.8" '
        f'transform="rotate(-19 {cx:.0f} {cy:.0f})" class="lit" opacity=".9"/>'
        f'<ellipse cx="{cx:.0f}" cy="{cy:.0f}" rx="58" ry="17" fill="none" stroke="url(#prism)" stroke-width="1.8" '
        f'transform="rotate(19 {cx:.0f} {cy:.0f})" class="lit" opacity=".9"/>'
        # Sculpted golden crown floating cleanly above the crystal core
        f'<path d="M{cx - 9:.1f} {cy + 4:.1f} L{cx - 11:.1f} {cy - 6:.1f} L{cx - 4.5:.1f} {cy - 1:.1f} '
        f'L{cx:.1f} {cy - 9:.1f} L{cx + 4.5:.1f} {cy - 1:.1f} L{cx + 11:.1f} {cy - 6:.1f} '
        f'L{cx + 9:.1f} {cy + 4:.1f} Z" fill="#ffe45e" stroke="#fff" stroke-width=".9" stroke-linejoin="round" class="lit"/>'
        f'<rect x="{cx - 9:.1f}" y="{cy + 5.2:.1f}" width="18" height="2.4" rx="1.2" fill="#ffe45e" class="lit"/>'
        # Constellation starfield flanking the royal mandala
        + _sparkle(cx, cy - 35.5, 5.4, 0.2, "#ffe45e", "twinkle")
        + _sparkle(cx - 56, cy - 22, 5.2, 0.0, "#fff", "twinkle")
        + _sparkle(cx + 56, cy - 20, 5.0, 1.1, "#67e8f9", "twinkle")
        + _sparkle(cx - 42, cy + 26, 3.8, 1.6, "#ffe45e", "twinkle")
        + _sparkle(cx + 48, cy + 24, 4.0, 0.7, "#fff", "twinkle")
        + _sparkle(cx - 84, cy - 8, 3.4, 1.3, "#67e8f9", "twinkle")
        + '</g>'
    )


def rank_crest_backdrop(tier_level, accent, vivid, aura, summit=False):
    """Full-width left-to-right faded esports telemetry speedlines & crystalline light shafts (zero squares)."""
    cx, cy = CREST_CX, CREST_CY
    parts = ['<g class="fx" mask="url(#rb-fade-mask)" aria-hidden="true">']
    # Subtle esports horizontal precision rails & stepped speed-streaks sweeping toward the crest
    for y, op in ((19, ".12"), (43, ".16"), (67, ".12")):
        parts.append(f'<line x1="18" y1="{y}" x2="{cx - 44:.0f}" y2="{y}" stroke="{accent}" stroke-opacity="{op}" stroke-width="1"/>')
    # Radiating speed chevrons leading the eye smoothly from left title to the right crest
    animated = tier_level >= 1 or summit
    for i, x in enumerate((154, 186, 218, 250, 282, 314)):
        op = (0.12 + i * 0.045) if animated else (0.08 + i * 0.035)
        h = 14 + (i % 2) * 8
        cls_attr = f' class="rb-chev" style="animation-delay:-{3.6 - i * 0.25:.2f}s"' if animated else ""
        parts.append(f'<path{cls_attr} d="M{x - 7} {cy - h:.0f} L{x} {cy:.0f} L{x - 7} {cy + h:.0f}" '
                     f'fill="none" stroke="{accent}" stroke-opacity="{op:.2f}" stroke-width="1.3" stroke-linecap="round"/>')
    # Subtle converging radial energy lines into the crest
    for deg in (-155, -130, 130, 155, -25, 25):
        a = math.radians(deg)
        x1, y1 = cx + 48 * math.cos(a), cy + 48 * math.sin(a)
        x2, y2 = cx + 190 * math.cos(a), cy + 190 * math.sin(a)
        parts.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
                     f'stroke="{aura}" stroke-opacity=".11" stroke-width="1"/>')
    if tier_level >= 2 or summit:
        # Metallic diagonal glass facet slicing cleanly across the right half
        parts.append(f'<polygon points="274,0 342,0 302,86 234,86" fill="{aura}" opacity=".07"/>')
    if tier_level >= 3 or summit:
        # Diamond / Master+ crystalline diagonal prism shafts & specular gleam edges
        parts.append('<polygon points="348,0 412,0 374,86 310,86" fill="#fff" opacity=".07"/>')
        parts.append(f'<polygon points="424,0 478,0 442,86 388,86" fill="{aura}" opacity=".09"/>')
        parts.append('<line x1="274" y1="0" x2="234" y2="86" stroke="#fff" stroke-opacity=".14" stroke-width="1"/>')
        parts.append('<line x1="348" y1="0" x2="310" y2="86" stroke="#fff" stroke-opacity=".16" stroke-width="1"/>')
    parts.append("</g>")
    return "".join(parts)


def rank_crest_rings_and_wings(tier_level, accent, vivid, aura, summit=False):
    """Progressive esports astrolabe rings & rank chevron wings — unlocks richer hardware from C to S★."""
    cx, cy = CREST_CX, CREST_CY
    parts = ['<g class="fx" aria-hidden="true">']
    if tier_level >= 1 or summit:
        parts.append(f'<ellipse class="rb-breathe" cx="{cx:.0f}" cy="{cy + 14:.0f}" rx="120" ry="52" fill="url(#rb-aura)"/>')
    if tier_level >= 3 or summit:
        parts.append(f'<ellipse class="rb-breathe" style="animation-delay:-1.7s" cx="{cx - 48:.0f}" cy="{cy - 22:.0f}" rx="108" ry="44" fill="url(#rb-aura2)"/>')

    # Outer precision bezel ring (r=44, artistically cropped top/bottom by banner rounded clip)
    tick_count = 36 if summit else 24 if tier_level >= 2 else 12
    ring_op = ".34" if tier_level >= 2 or summit else ".20"
    parts.append(f'<circle cx="{cx:.0f}" cy="{cy:.0f}" r="44" fill="none" stroke="{accent}" stroke-opacity="{ring_op}" stroke-width="1.1"/>')
    for i in range(tick_count):
        a = math.radians(-90 + i * (360 / tick_count))
        major = (i % (tick_count // 6) == 0)
        r_in = 39.2 if major else 41.5
        parts.append(
            f'<line x1="{cx + r_in * math.cos(a):.1f}" y1="{cy + r_in * math.sin(a):.1f}" '
            f'x2="{cx + 44.0 * math.cos(a):.1f}" y2="{cy + 44.0 * math.sin(a):.1f}" '
            f'stroke="{"#ffe45e" if (summit and major) else accent}" '
            f'stroke-opacity="{".65" if major else ".26"}" stroke-width="{"1.5" if major else ".9"}"/>'
        )

    # Tier 3+ (Diamond / Master): segmented glowing orbital arcs
    if tier_level >= 3 or summit:
        arc_stroke = "url(#prism)" if summit else "url(#rb-edge)"
        parts.append(f'<circle class="rb-orbit" cx="{cx:.0f}" cy="{cy:.0f}" r="38.5" pathLength="144" fill="none" stroke="{arc_stroke}" '
                     'stroke-width="1.6" stroke-dasharray="28 16 12 16" stroke-linecap="round" stroke-opacity=".82"/>')

    # Tier 4 (Grandmaster): tilted elliptical orbit; Tier 5 (Mythic): dual crossed neon plasma orbits
    if tier_level == 4 and not summit:
        parts.append(f'<ellipse cx="{cx:.0f}" cy="{cy:.0f}" rx="54" ry="15" fill="none" stroke="url(#rb-edge)" '
                     f'stroke-width="1.5" transform="rotate(-17 {cx:.0f} {cy:.0f})" opacity=".72"/>')
    elif tier_level == 5 and not summit:
        parts.append(f'<ellipse cx="{cx:.0f}" cy="{cy:.0f}" rx="56" ry="16" fill="none" stroke="url(#rb-edge)" '
                     f'stroke-width="1.7" transform="rotate(-19 {cx:.0f} {cy:.0f})" filter="url(#rb-glow)" opacity=".88"/>')
        parts.append(f'<ellipse cx="{cx:.0f}" cy="{cy:.0f}" rx="56" ry="16" fill="none" stroke="url(#rb-edge)" '
                     f'stroke-width="1.7" transform="rotate(19 {cx:.0f} {cy:.0f})" filter="url(#rb-glow)" opacity=".88"/>')

    # Flanking Esports Chevron Wings — scale from 1 pair (B) -> 2 blades (A-/A) -> 3 grand wings (A+/S/S★)
    wing_stroke = "url(#prism)" if summit else "url(#rb-edge)"
    if tier_level >= 2 or summit:
        blades = 3 if (tier_level >= 4 or summit) else 2 if tier_level >= 3 else 1
        for side in (-1, 1):
            for b in range(blades):
                dx = 44 + b * 9.5
                span_y = 21.5 - b * 4.5
                tip_x = cx + side * (dx + 8)
                root_x = cx + side * dx
                op = 0.85 - b * 0.18
                w = 2.0 - b * 0.25
                # Filled sleek wing facet on tier 3+
                if tier_level >= 3 or summit:
                    fill_col = "#ffe45e" if (summit and b == 0) else aura
                    parts.append(
                        f'<polygon points="{root_x:.1f},{cy - span_y:.1f} {tip_x:.1f},{cy:.1f} '
                        f'{root_x:.1f},{cy + span_y:.1f} {root_x + side * 4:.1f},{cy:.1f}" '
                        f'fill="{fill_col}" opacity="{0.22 - b * 0.04:.2f}"/>'
                    )
                parts.append(
                    f'<path d="M{root_x:.1f} {cy - span_y:.1f} L{tip_x:.1f} {cy:.1f} L{root_x:.1f} {cy + span_y:.1f}" '
                    f'fill="none" stroke="{wing_stroke}" stroke-width="{w:.2f}" stroke-linecap="round" '
                    f'stroke-linejoin="round" opacity="{op:.2f}"/>'
                )

    # Tier 4+ holographic foil shimmer & twinkling constellation dust
    if tier_level >= 4 or summit:
        parts.append('<rect class="rb-sheen" x="-90" y="0" width="90" height="86" fill="url(#rb-sheen)" transform="skewX(-18)"/>')
        for i, (sx, sy, sr, wait) in enumerate(((266, 17, 1.3, 0.2), (304, 68, 1.2, 1.1), (336, 14, 1.5, 0.6),
                                                (458, 15, 1.4, 1.4), (468, 66, 1.2, 0.9), (322, 34, 1.1, 1.8))):
            sc = "#67e8f9" if (tier_level >= 5 and i % 2 == 0) else "#fff"
            parts.append(f'<circle class="rb-twinkle" style="animation-delay:-{wait}s" cx="{sx}" cy="{sy}" r="{sr}" fill="{sc}"/>')
    parts.append("</g>")
    return "".join(parts)


def rank_stat_crystal(counts, levels, accent, vivid, aura, tier_level, summit=False):
    """Dynamic 6-stat 3D faceted crystal radar (Commits, PRs, Issues, Reviews, Stars, Followers)."""
    cx, cy, r_max = CREST_CX, CREST_CY, CREST_R
    ratios = rank_stat_ratios(counts, summit=summit)
    is_unknown = tier_level == 0 and not summit
    parts = ['<g class="fx" aria-hidden="true">']

    # 3 concentric hexagonal radar guide frames + 6 radial axis spokes
    for frac, op in ((0.42, ".14"), (0.72, ".18"), (1.0, ".28")):
        ring = _hex_points(cx, cy, [r_max * frac] * 6)
        pts_s = " ".join(f"{x:.1f},{y:.1f}" for x, y in ring)
        dash = ' stroke-dasharray="3 3"' if is_unknown and frac == 1.0 else ""
        parts.append(f'<polygon points="{pts_s}" fill="none" stroke="#fff" stroke-opacity="{op}" stroke-width=".9"{dash}/>')
    outer_hex = _hex_points(cx, cy, [r_max] * 6)
    for ox, oy in outer_hex:
        parts.append(f'<line x1="{cx:.1f}" y1="{cy:.1f}" x2="{ox:.1f}" y2="{oy:.1f}" stroke="#fff" stroke-opacity=".16" stroke-width=".8"/>')

    # Map each of the 6 real GitHub stat ratios into crystal vertex radii (floor 0.28*R so crystal stays crisp)
    radii = [r_max * (0.26 if v is None else (0.28 + 0.72 * v)) for v in ratios]
    verts = _hex_points(cx, cy, radii)
    poly_s = " ".join(f"{x:.1f},{y:.1f}" for x, y in verts)

    # 3D cut-gemstone triangular facets (alternating light/mid/deep faces for genuine 3D jewel illusion!)
    facet_ops = (0.48, 0.24, 0.36, 0.52, 0.28, 0.40) if tier_level >= 2 or summit else (0.34, 0.20, 0.28, 0.36, 0.22, 0.30)
    for i in range(6):
        x1, y1 = verts[i]
        x2, y2 = verts[(i + 1) % 6]
        if summit:
            fcol = RANK_PRISM_FACETS[i]
            fop = 0.46 if i % 2 == 0 else 0.30
        elif is_unknown:
            fcol, fop = levels[1], 0.16 if i % 2 == 0 else 0.10
        else:
            fcol = levels[3] if i in (0, 3) else levels[2] if i in (2, 5) else levels[1]
            fop = facet_ops[i]
        parts.append(f'<polygon points="{cx:.1f},{cy:.1f} {x1:.1f},{y1:.1f} {x2:.1f},{y2:.1f}" fill="{fcol}" opacity="{fop:.2f}"/>')

    # Inner specular gemstone crown facet (gives cut-diamond glint on B- and above)
    if tier_level >= 2 or summit:
        inner = _hex_points(cx, cy, [r * 0.48 for r in radii])
        in_s = " ".join(f"{x:.1f},{y:.1f}" for x, y in inner)
        parts.append(f'<polygon class="rb-breathe" style="animation-delay:-1.2s" points="{in_s}" fill="#fff" '
                     f'fill-opacity="{".24" if summit else ".16"}" stroke="#fff" stroke-opacity=".32" stroke-width=".7"/>')

    # Crisp outer crystal bevel edge (glowing neon on A- through S★)
    edge_ref = "url(#prism)" if summit else "url(#rb-edge)"
    edge_w = "2.2" if (tier_level >= 5 or summit) else "1.8" if tier_level >= 2 else "1.4"
    glow_attr = ' filter="url(#rb-glow)"' if (tier_level >= 3 or summit) else ""
    dash_attr = ' stroke-dasharray="4 3"' if is_unknown else ""
    parts.append(f'<polygon points="{poly_s}" fill="none" stroke="{edge_ref}" stroke-width="{edge_w}" '
                 f'stroke-linejoin="round"{glow_attr}{dash_attr}/>')

    # Vertex jewels / 4-point diamond stars at the 6 stat corners
    for i, ((vx, vy), ratio) in enumerate(zip(verts, ratios)):
        if ratio is None:
            continue
        is_peak = ratio >= 0.72
        if (tier_level >= 3 or summit) and is_peak:
            star_col = "#ffe45e" if summit else ("#67e8f9" if tier_level >= 5 else "#fff")
            parts.append(_sparkle(vx, vy, 4.4 if summit else 3.8, i * 0.4, star_col))
        else:
            r_dot = 2.4 if is_peak else 1.7
            parts.append(f'<circle cx="{vx:.1f}" cy="{vy:.1f}" r="{r_dot:.1f}" fill="#fff" opacity="{".95" if is_peak else ".75"}"/>')
            if tier_level >= 2 and is_peak:
                parts.append(f'<circle cx="{vx:.1f}" cy="{vy:.1f}" r="4.8" fill="{aura}" opacity=".28"/>')

    # Center gemstone core flare (for non-summit tiers; summit places the sculpted golden Crown here!)
    if not summit:
        if tier_level >= 3:
            core_col = "#67e8f9" if tier_level >= 5 else "#fff"
            parts.append(_sparkle(cx, cy, 6.2 if tier_level >= 5 else 4.8, 0.0, core_col))
        elif tier_level >= 1:
            parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="2.6" fill="#fff" opacity=".85"/>')

    parts.append("</g>")
    return "".join(parts)


def rank_banner(caption, value, rank, counts=None, summit=False):
    """Dynamic Esports Rank Crest banner: 6-stat 3D faceted hex crystal + progressive astrolabe rings & chevron wings."""
    gradient, accent, badge, vivid = RANK_THEMES.get(rank, RANK_THEMES["B-"]) if rank else UNKNOWN
    levels, aura = RANK_BANNER.get(rank, RANK_BANNER["B-"]) if rank else UNKNOWN_BANNER
    tier_level = 6 if summit else RANK_TIER_LEVEL.get(rank, 0)
    text = str(value)
    backdrop = rank_crest_backdrop(tier_level, accent, vivid, aura, summit=summit)
    rings = rank_crest_rings_and_wings(tier_level, accent, vivid, aura, summit=summit)
    crystal = rank_stat_crystal(counts, levels, accent, vivid, aura, tier_level, summit=summit)
    crown = summit_peaks() if summit else ""
    if tier_level >= 5 and not summit:
        edge_stops = ('<stop offset="0" stop-color="#ff006e"/><stop offset=".5" stop-color="#c026ff"/>'
                      '<stop offset="1" stop-color="#00e5ff"/>')
    else:
        edge_stops = (f'<stop offset="0" stop-color="{accent}"/><stop offset=".55" stop-color="#fff"/>'
                      f'<stop offset="1" stop-color="{aura}"/>')
    scrim_color = "#1b0638" if summit else gradient[0]
    aura_op = ".38" if tier_level >= 4 else ".26" if tier_level >= 2 else ".18"
    style = (
        "<style>"
        f".rb-orb {{ stop-color: {badge}; stop-opacity: .09 }} "
        + (".rb-chev { animation: rb-chev 3.6s ease-in-out infinite } "
           "@keyframes rb-chev { 0%, 55%, 100% { opacity: .42 } 22% { opacity: 1 } } "
           ".rb-breathe { animation: rb-breathe 3.4s ease-in-out infinite } "
           "@keyframes rb-breathe { 50% { opacity: .55 } } " if tier_level >= 1 or summit else "")
        + (".rb-orbit { animation: rb-orbit 14s linear infinite } "
           "@keyframes rb-orbit { to { stroke-dashoffset: -72 } } "
           ".rb-twinkle { animation: rb-twinkle 2.4s ease-in-out infinite alternate } "
           "@keyframes rb-twinkle { from { opacity: .28 } to { opacity: 1 } } " if tier_level >= 3 or summit else "")
        + (".rb-halo { animation: rb-halo 12s linear infinite } "
           "@keyframes rb-halo { to { stroke-dashoffset: 28 } } " if summit else "")
        + (".rb-sheen { animation: rb-sheen 5.2s ease-in-out infinite } "
           "@keyframes rb-sheen { 0% { transform: translateX(-110px) skewX(-18deg) } "
           "55%, 100% { transform: translateX(620px) skewX(-18deg) } } " if tier_level >= 4 or summit else "")
        + "@media (prefers-reduced-motion: reduce) { "
          ".rb-chev, .rb-breathe, .rb-orbit, .rb-halo, .rb-twinkle, .rb-sheen { animation: none } .rb-sheen { opacity: 0 } } "
        f"@media (prefers-color-scheme: dark) {{ .rb-orb {{ stop-color: {accent}; stop-opacity: .14 }} }}"
        "</style>"
    )
    defs = (
        "<defs>"
        '<clipPath id="rb-clip"><rect width="480" height="86" rx="14"/></clipPath>'
        '<linearGradient id="rb-fade" x1="0" y1="0" x2="1" y2="0">'
        '<stop offset="0" stop-color="#fff" stop-opacity=".06"/>'
        '<stop offset=".34" stop-color="#fff" stop-opacity=".28"/>'
        '<stop offset=".68" stop-color="#fff" stop-opacity=".95"/>'
        '<stop offset="1" stop-color="#fff" stop-opacity="1"/></linearGradient>'
        '<mask id="rb-fade-mask"><rect width="480" height="86" fill="url(#rb-fade)"/></mask>'
        '<linearGradient id="rb-scrim" x1="0" y1="0" x2="1" y2="0">'
        f'<stop offset="0" stop-color="{scrim_color}" stop-opacity=".66"/>'
        f'<stop offset=".38" stop-color="{scrim_color}" stop-opacity=".34"/>'
        f'<stop offset=".66" stop-color="{scrim_color}" stop-opacity="0"/></linearGradient>'
        '<radialGradient id="rb-ambient" cx="85%" cy="10%" r="65%">'
        f'<stop offset="0" class="rb-orb"/><stop offset="1" stop-color="{accent}" stop-opacity="0"/></radialGradient>'
        + (f'<radialGradient id="rb-aura"><stop offset="0" stop-color="{aura}" stop-opacity="{aura_op}"/>'
           f'<stop offset="1" stop-color="{aura}" stop-opacity="0"/></radialGradient>' if tier_level >= 1 or summit else "")
        + (f'<radialGradient id="rb-aura2"><stop offset="0" stop-color="{vivid}" stop-opacity=".28"/>'
           f'<stop offset="1" stop-color="{vivid}" stop-opacity="0"/></radialGradient>' if tier_level >= 3 or summit else "")
        + (f'<linearGradient id="rb-edge" x1="0" y1="0" x2="1" y2="1">{edge_stops}</linearGradient>' if not summit else "")
        + ('<linearGradient id="rb-sheen" x1="0" y1="0" x2="1" y2="0">'
           '<stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".24"/>'
           '<stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>' if tier_level >= 4 or summit else "")
        + ('<filter id="rb-glow" x="-25%" y="-25%" width="150%" height="150%"><feGaussianBlur stdDeviation="2.2" result="b"/>'
           '<feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>' if tier_level >= 3 or summit else "")
        + "</defs>"
    )
    hero = core.label(18, 64, text, "hero", max_width=core._fit_width(text, 28, 300))
    if summit:
        hero = hero.replace("</text>", '<tspan class="crown"> ★</tspan></text>')
    return [
        style,
        defs,
        '<rect class="fx" x="1" y="86" width="478" height="44" fill="url(#rb-ambient)" aria-hidden="true"/>',
        '<rect width="480" height="86" rx="14" fill="url(#ink)"/>',
        f'<g clip-path="url(#rb-clip)">{backdrop}{rings}{crystal}{crown}'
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
        f'<linearGradient id="rank-scan-grad"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
        f'<stop offset=".55" stop-color="#fff" stop-opacity=".22"/><stop offset=".8" stop-color="#fff" stop-opacity=".75"/>'
        f'<stop offset=".88" stop-color="#fff" stop-opacity=".18"/><stop offset=".95" stop-color="#fff" stop-opacity=".62"/>'
        f'<stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>'
        f'<radialGradient id="rank-tip-grad"><stop offset="0" stop-color="#fff" stop-opacity=".95"/>'
        f'<stop offset=".55" stop-color="#fff" stop-opacity=".35"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></radialGradient>'
        f'<clipPath id="rank-bar-clip"><rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="12" rx="6"/></clipPath>'
        f'<clipPath id="rank-fill-clip"><rect x="{bar_x}" y="{bar_y}" width="{fill_w:.1f}" height="12" rx="6"/></clipPath></defs>'
        f'<style>.pb0 {{ stop-color: {start_light} }} .pb1 {{ stop-color: {end_light} }} '
        f'@media (prefers-color-scheme: dark) {{ .pb0 {{ stop-color: {start_dark} }} .pb1 {{ stop-color: {end_dark} }} }}</style>'
    )
    dial_cy = y + 112
    scan_x0 = bar_x - 74
    scan_pts = f"{scan_x0},{bar_y + 12} {scan_x0 + 6},{bar_y} {scan_x0 + 70},{bar_y} {scan_x0 + 64},{bar_y + 12}"
    tip_fx = f'<circle class="rank-tip" cx="{bar_x + fill_w - 4:.1f}" cy="{bar_y + 6}" r="7" fill="url(#rank-tip-grad)"/>' if fill_w >= 10 else ""
    bar_fx = ([
        f'<g class="fx" clip-path="url(#rank-fill-clip)">'
        f'<rect class="bar-gloss" x="{bar_x}" y="{bar_y + 1}" width="{fill_w:.1f}" height="3.5" rx="1.75"/>'
        f'<polygon class="rank-scan" points="{scan_pts}" fill="url(#rank-scan-grad)"/>{tip_fx}</g>'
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
    q_defs = [
        '<linearGradient id="quest-ping-grad"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
        '<stop offset=".5" stop-color="#fff" stop-opacity=".65"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>'
    ]
    rows = []
    for i, (index, text) in enumerate(tasks):
        line = top + 39 + 19 * i
        q_w = max(3, 72 * counts[index] / (counts[index] + quest[index]))
        ping_fx = []
        if q_w >= 8:
            q_defs.append(f'<clipPath id="quest-clip-{i}"><rect x="198" y="{line - 9}" width="{q_w:.1f}" height="8" rx="4"/></clipPath>')
            q_pts = f"174,{line - 1} 178,{line - 9} 202,{line - 9} 198,{line - 1}"
            delay = -(1.1 - min(i, 4) * 0.27)
            ping_fx = [f'<g class="fx" clip-path="url(#quest-clip-{i})"><polygon class="quest-ping" style="animation-delay:{delay:.2f}s" points="{q_pts}" fill="url(#quest-ping-grad)"/></g>']
        rows += [core.label(30, line, text, "comparison progress", max_width=core._fit_width(text, 15, 158)),
                 f'<rect class="bar-track" x="198" y="{line - 9}" width="72" height="8" rx="4"/>',
                 f'<rect class="bar-fill progress" x="198" y="{line - 9}" width="{q_w:.1f}" height="8" rx="4"/>',
                 f'<rect class="fx bar-gloss" x="199" y="{line - 8}" width="{max(0, q_w - 2):.1f}" height="2.2" rx="1.1"/>',
                 *ping_fx]
    body += [f'<defs>{"".join(q_defs)}</defs>',
             f'<rect x="18" y="{top}" width="264" height="{height}" rx="10" fill="none" class="progress-line" stroke-width="1.5"/>',
             core.label(30, top + 19, title, "meta", max_width=core._fit_width(title, 13, 240)),
             *rows]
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
    return (
        f"<style>{levels(light)} "
        ".heat-glint { fill: #fff; opacity: 0; animation: heat-glint 4.8s ease-in-out infinite } "
        ".heat-today { animation: heat-breathe 2.6s ease-in-out infinite } "
        "@keyframes heat-glint { 0%, 55%, 100% { opacity: 0 } 24% { opacity: .45 } } "
        "@keyframes heat-breathe { 50% { opacity: .38 } } "
        "@media (prefers-reduced-motion: reduce) { .heat-glint, .heat-today { animation: none } .heat-glint { opacity: 0 } } "
        f"@media (prefers-color-scheme: dark) {{ {levels(dark)} }}</style>"
    )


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
        counts,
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
        '<linearGradient id="streak-wave" gradientUnits="userSpaceOnUse" x1="109" y1="0" x2="231.5" y2="0" spreadMethod="repeat">'
        '<stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".35" stop-color="#fff" stop-opacity=".08"/>'
        '<stop offset=".55" stop-color="#fff" stop-opacity=".38"/><stop offset=".75" stop-color="#fff" stop-opacity=".08"/>'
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
    streak_rows = ((top+33, "Current", current, current_color), (top+66, "Longest", longest, longest_color))
    for idx, (y, _, days, _) in enumerate(streak_rows):
        width = 245 * days / max(longest, 1)
        if width > 0:
            streak_defs.append(f'<clipPath id="streak-bar-{idx}"><rect x="109" y="{y-11}" width="{width:.1f}" height="9" rx="4"/></clipPath>')
    body.append(f'<defs>{"".join(streak_defs)}</defs>')
    for idx, (y, caption, days, color) in enumerate(streak_rows):
        body.append(core.label(18, y, caption))
        body.append(f'<rect class="track" x="109" y="{y-11}" width="245" height="9" rx="4"/>')
        width = 245 * days / max(longest, 1)
        body.append(f'<rect fill="{color}" x="109" y="{y-11}" width="{width:.1f}" height="9" rx="4"/>')
        if width > 0:
            flow = f'<rect class="streak-flow" x="109" y="{y-11}" width="490" height="9" fill="url(#rainbow-flow)"/>' if on_record else ""
            body.append(
                f'<g class="fx" clip-path="url(#streak-bar-{idx})">{flow}'
                f'<rect class="bar-gloss" x="109" y="{y-10}" width="{width:.1f}" height="2.6" rx="1.3"/>'
                f'<rect class="streak-wave" x="-13.5" y="{y-11}" width="367.5" height="9" fill="url(#streak-wave)"'
                f'{" style=\"animation-delay:-1.3s\"" if idx else ""}/></g>'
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
        x = 18 + i * 14.8
        if count > 0:
            level = f"e{min(3, (4 * count - 1) // peak)}"
            delay = -(4.8 - i * 0.14)
            body.append(f'<rect x="{x:.1f}" y="{heat_y + 8}" width="12" height="12" rx="3" class="{level}"/>')
            body.append(f'<rect class="fx heat-glint" x="{x + 2:.1f}" y="{heat_y + 9.2}" width="8" height="1.8" '
                        f'rx="0.9" style="animation-delay:{delay:.2f}s" aria-hidden="true"/>')
        else:
            body.append(f'<rect x="{x:.1f}" y="{heat_y + 8}" width="12" height="12" rx="3" class="track"/>')
    body.append(f'<rect x="{18 + 29 * 14.8 - 1.5:.1f}" y="{heat_y + 6.5}" width="15" height="15" rx="4" fill="none" '
                'class="strip-accent-line heat-today" stroke-width="1.5"/>')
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
