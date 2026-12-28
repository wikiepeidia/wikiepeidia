"""Core rank math (delegated to single-source Rust `rank_engine`) and shared SVG primitives."""

import json
import math
import re
from datetime import timedelta
from decimal import Decimal, localcontext
from html import escape
from pathlib import Path

from metrics import _rust, infinite_number

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
_MAX_U128_COUNT = 10**30
_MAX_U64_DAY = (1 << 63) - 1


def load_data(name):
    return json.loads((DATA_DIR / name).read_text(encoding="utf8"))


STYLE = """
text { font: 15px -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; fill: #1f2328 }
.heading { font-size: 21px; font-weight: 650 }
.name { font-size: 17px; font-weight: 600 }
.meta { font-size: 14px; fill: #59636e }
.capped { font-size: 14px; font-weight: 500; fill: #59636e }
.tight { font-size: 13.5px } .xtight { font-size: 11.5px }
.surface { fill: #f6f8fa; stroke: #d0d7de; stroke-width: 1 } .track { fill: #dce4ed }
.bar-track { fill: #dce4ed; stroke: #7b8794; stroke-width: 1 }
.divider { stroke: #d0d7de; stroke-width: 1 }
.stat-strip { fill: #eef2f6; stroke: #d0d7de; stroke-width: 1 }
.stat-label { font-size: 12px; font-weight: 550; fill: #505a66 }
.stat-value { font-size: 14px; font-weight: 650; fill: #1f2328; font-variant-numeric: tabular-nums }
.stat-unit { font-size: 13px; font-weight: 500; fill: #505a66 }
.hero { fill: white; font-size: 28px; font-weight: 700 }
.kicker { fill: #e3eeff; font-weight: 600; letter-spacing: .7px }
.number { font-weight: 700; font-variant-numeric: tabular-nums }
.score { font-size: 32px; font-weight: 750; font-variant-numeric: tabular-nums }
.comparison { font-weight: 650; fill: #a13068 }
.gauge { stroke: #dce4ed }
.grade { font-size: 12px; font-weight: 650; fill: #59636e }
.bar-gloss { fill: #fff; opacity: .34 }
.rank-scan { animation: rank-laser 3s cubic-bezier(.4, 0, .2, 1) infinite }
.rank-tip { animation: tip-breathe 2.2s ease-in-out infinite }
.quest-ping { animation: quest-cascade 3.4s ease-in-out infinite }
.streak-wave { animation: wave-flow 2.6s linear infinite }
.streak-flow { animation-name: streak-scroll; animation-duration: 4.5s; animation-timing-function: linear; animation-iteration-count: infinite }
.flame-glow { animation-name: flame-pulse; animation-duration: 2.6s; animation-timing-function: ease-in-out; animation-iteration-count: infinite }
@keyframes rank-laser { 0% { transform: translateX(0) } 68%, 100% { transform: translateX(280px) } }
@keyframes tip-breathe { 0%, 100% { opacity: .32 } 50% { opacity: .95 } }
@keyframes quest-cascade { 0% { transform: translateX(0) } 48%, 100% { transform: translateX(104px) } }
@keyframes wave-flow { from { transform: translateX(0) } to { transform: translateX(122.5px) } }
@keyframes streak-scroll { from { transform: translateX(0) } to { transform: translateX(-245px) } }
@keyframes flame-pulse { 50% { opacity: .65 } }
@media (prefers-reduced-motion: reduce) {
  .rank-scan, .rank-tip, .quest-ping, .streak-wave, .streak-flow, .flame-glow { animation: none }
  .rank-scan, .quest-ping, .streak-wave { opacity: 0 }
}
@media (prefers-color-scheme: dark) {
  text { fill: #f0f6fc } .meta, .capped { fill: #b2becb }
  .surface { fill: #161b22; stroke: #30363d } .track { fill: #303b48 }
  .bar-track { fill: #303b48; stroke: #6e7b8b }
  .divider { stroke: #30363d }
  .stat-strip { fill: #1d242e; stroke: #30363d }
  .stat-label, .stat-unit { fill: #b2becb } .stat-value { fill: #f0f6fc }
  .comparison { fill: #fbbfd6 } .gauge { stroke: #303b48 }
  .grade { fill: #b2becb }
}
"""

RANK_LEVELS = [(1, "S"), (12.5, "A+"), (25, "A"), (37.5, "A-"), (50, "B+"),
               (62.5, "B"), (75, "B-"), (87.5, "C+"), (100, "C")]
RANK_LEVERS = (
    ("star", "stars", 4),
    ("PR", "PRs", 1),
    ("commit", "commits", 0),
    ("issue", "issues", 2),
    ("review", "reviews", 3),
    ("follower", "followers", 5),
)
TOP_ZERO = math.nextafter(0.005, 0)
MOST_OF_ANYTHING = 1_000_000

_NARROW = frozenset("ilI1|.,;:'! ()/\\-tfjr")
_SVG_NUM = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+)(?!\.\d|\w)")
_SWAP_SEP = str.maketrans({",": ".", ".": ","})

_STREAK_COPY = load_data("streak-copy.json")
HEAT_PALETTES = [(p["min_days"], p["word"], tuple(p["light"]), tuple(p["dark"])) for p in _STREAK_COPY["heat_palettes"]]


def heat_palette(active_days):
    return [palette for palette in HEAT_PALETTES if palette[0] <= active_days][-1]


def label(x, y, value, style="", anchor="start", max_width=None):
    fit = f' textLength="{max_width}" lengthAdjust="spacingAndGlyphs"' if max_width else ""
    return f'<text x="{x}" y="{y}" class="{style}" text-anchor="{anchor}"{fit}>{escape(str(value))}</text>'


def save(filename, title, body, height, gradient=("#153f78", "#55328b")):
    Path("images").mkdir(exist_ok=True)
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="480" height="{height}" '
           f'viewBox="0 0 480 {height}" role="img"><title>{escape(str(title))}</title>',
           f'<style>{STYLE}</style>',
           '<defs><linearGradient id="ink" x2="1" y2="1" gradientUnits="objectBoundingBox">'
           f'<stop stop-color="{gradient[0]}"/><stop offset="1" stop-color="{gradient[1]}"/></linearGradient></defs>',
           f'<rect class="surface" x="0.5" y="0.5" width="479" height="{height - 1}" rx="14"/>', *body, '</svg>']
    Path("images", filename).write_bytes(("\n".join(svg) + "\n").encode())


def _clean_rank_counts(counts):
    out = []
    for c in counts:
        val = _finite_number(c, 0)
        try:
            n = int(val)
        except (TypeError, ValueError, OverflowError):
            n = 0
        out.append(str(min(max(0, n), _MAX_U128_COUNT)))
    return out


def _clean_opt_counts(counts):
    if counts is None:
        return None
    out = []
    for c in counts:
        if c is None or isinstance(c, bool):
            out.append(None)
            continue
        val = _finite_number(c, None)
        if val is None:
            out.append(None)
            continue
        try:
            n = int(val)
        except (TypeError, ValueError, OverflowError):
            out.append(None)
            continue
        out.append(str(min(max(0, n), _MAX_U128_COUNT)))
    return out


def shown_top(score, target):
    """Top-% to one decimal, rounded away from the next grade's target so 25.002 never reads as '25.0' at 25%."""
    return _rust.call("shown_top", score=float(score), target=None if target is None else float(target))


def _finite_number(value, default=0):
    if isinstance(value, bool) or value is None:
        return default
    if isinstance(value, float):
        return value if math.isfinite(value) else default
    if isinstance(value, Decimal):
        return value if value.is_finite() else default
    return value if isinstance(value, int) else default


def _safe_sum(values):
    with localcontext() as ctx:
        max_exp = max((abs(v.adjusted()) for v in values if isinstance(v, Decimal) and v.is_finite()), default=0)
        if max_exp + 100 > ctx.Emax:
            ctx.Emax = max_exp + 100
            ctx.Emin = -(max_exp + 100)
        return sum(values)


def _fit_width(text, font_px, max_px):
    """Return max_px only when text's calibrated width genuinely exceeds max_px (shrinks, never stretches)."""
    scale = font_px / 16.0
    est = sum((13.0 if c in "MWmw" else 10.2 if "A" <= c <= "Z" else 4.8 if c in _NARROW else 8.4) * scale
              for c in str(text))
    return max_px if est > max_px + 2 else None


def banner(caption, value, accent="#aba9ff"):
    text = str(value)
    return ['<rect width="480" height="86" rx="14" fill="url(#ink)"/>',
            '<path d="M335 85 L403 17 L471 85 M376 85 L443 18 L480 55" '
            f'fill="none" stroke="{accent}" stroke-opacity=".26" stroke-width="3"/>',
            label(18, 28, caption, "kicker"),
            label(18, 64, text, "hero", max_width=_fit_width(text, 28, 444))]


def localize_svg_numbers(svg):
    """Format visible numbers in a published README SVG with '.' thousands and ',' decimals
    without touching coordinates, CSS, dates, semver, or @handles."""
    parts = re.split(r"(<[^>]+>)", svg)
    in_text, out = 0, []
    for part in parts:
        if part.startswith("<"):
            if part.startswith("<svg ") and "data-num-locale=" not in part:
                part = part.replace("<svg ", '<svg data-num-locale="vi" ', 1)
            elif re.match(r"^<(?:text|title)\b", part) and not part.endswith("/>"):
                in_text += 1
            elif re.match(r"^</(?:text|title)>", part) and in_text:
                in_text -= 1
        elif in_text:
            part = _SVG_NUM.sub(lambda m: m.group(1).translate(_SWAP_SEP), part)
        out.append(part)
    return "".join(out)


def clipped(text, limit):
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def compact_number(value, *, threshold=100_000_000_000):
    return infinite_number.format_readable(value, threshold=threshold)


def rank_score(commits, prs, issues, reviews, stars, followers):
    """github-readme-stats' calculateRank.js with include_all_commits (single-source Rust engine)."""
    return _rust.call("rank_score", counts=_clean_rank_counts((commits, prs, issues, reviews, stars, followers)))


def readme_rank(commits, prs, issues, reviews, stars, followers):
    score = rank_score(commits, prs, issues, reviews, stars, followers)
    return next(grade for cutoff, grade in RANK_LEVELS if score <= cutoff)


def rank_needs(counts, stat, target):
    res = _rust.call("rank_needs", counts=_clean_rank_counts(counts), stat=int(stat), target=float(target))
    return None if res is None else int(res)


def rank_worth(stat, count):
    return _rust.call("rank_worth", stat=int(stat), count=str(min(max(0, int(_finite_number(count, 0))), _MAX_U128_COUNT)))


def rank_mix(counts, target):
    res = _rust.call("rank_mix", counts=_clean_rank_counts(counts), target=float(target))
    return [None if v is None else int(v) for v in res]


def side_quest(counts, target, alone):
    res = _rust.call(
        "side_quest",
        counts=_clean_rank_counts(counts),
        target=float(target),
        alone=[None if a is None else str(min(max(0, int(a)), _MAX_U128_COUNT)) for a in alone],
    )
    return {int(k): int(v) for k, v in res.items()}


def _clean_day_count(value):
    if isinstance(value, bool) or value is None:
        return 0
    if isinstance(value, float):
        return max(0, int(value)) if math.isfinite(value) else 0
    try:
        return max(0, int(value))
    except (TypeError, ValueError, OverflowError):
        return 0


def contribution_metrics(history, joined, today):
    """Compute streak, record-run, 30-day heatmap, and rolling 365-day average via Rust engine."""
    start = min(joined, today)
    length = max(1, (today - start).days + 1)
    dense = [min(_clean_day_count(history.get(start + timedelta(days=i), 0)), _MAX_U64_DAY) for i in range(length)]
    res = _rust.call("contribution_metrics", days=dense, start=start.isoformat())
    return {
        "total": res["total"],
        "current": res["current"],
        "longest": res["longest"],
        "prev_longest": res["prev_longest"],
        "best_end": None if res["best_end"] is None else timedelta(days=0) + __import__("datetime").date.fromisoformat(res["best_end"]),
        "last": None if res["last"] is None else __import__("datetime").date.fromisoformat(res["last"]),
        "record": res["record"],
        "counts_30": res["counts_30"],
        "active_30": res["active_30"],
        "sum_30": res["sum_30"],
        "heat_darkness_30": res["heat_darkness_30"],
        "heat_type": res["heat_type"],
        "avg_365": res["avg_365"],
        "span": res["span"],
        "span_sum": res["span_sum"],
    }
