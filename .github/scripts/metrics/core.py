"""Browser-safe core rank math, contribution metrics, number formatting, and shared SVG primitives."""

import json
import math
import re
from datetime import timedelta
from decimal import Decimal, localcontext
from html import escape
from pathlib import Path

from metrics import infinite_number

DATA_DIR = Path(__file__).resolve().parents[1] / "data"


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
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="480" height="{height}" '
           f'viewBox="0 0 480 {height}" role="img"><title>{escape(str(title))}</title>',
           f'<style>{STYLE}</style>',
           '<defs><linearGradient id="ink" x2="1" y2="1" gradientUnits="objectBoundingBox">'
           f'<stop stop-color="{gradient[0]}"/><stop offset="1" stop-color="{gradient[1]}"/></linearGradient></defs>',
           f'<rect class="surface" x="0.5" y="0.5" width="479" height="{height - 1}" rx="14"/>', *body, '</svg>']
    Path("images", filename).write_bytes(("\n".join(svg) + "\n").encode())


def shown_top(score, target):
    """Top-% to one decimal, rounded away from the next grade's target so 25.002 never reads as '25.0' at 25%."""
    return round(score, 1) if target is None or round(score, 1) > target else math.ceil(score * 10) / 10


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
            elif re.match(r"^</(?:text|title)\b", part):
                in_text = max(0, in_text - 1)
            out.append(part)
        elif in_text and not part.lstrip().startswith("@"):
            out.append(_SVG_NUM.sub(lambda m: m.group(1).translate(_SWAP_SEP), part))
        else:
            out.append(part)
    return "".join(out)


def clipped(value, limit):
    return value if len(value) <= limit else value[:limit - 1] + "…"


def compact_number(value, threshold=100_000_000_000):
    return infinite_number.format_readable(value, threshold=threshold)


def rank_score(commits, prs, issues, reviews, stars, followers):
    """github-readme-stats/src/calculateRank.js percentile with include_all_commits; lower is better."""
    commits, prs, issues, reviews, stars, followers = (
        max(0, v) for v in (commits, prs, issues, reviews, stars, followers)
    )
    exp_cdf = lambda count, median: 1.0 if count >= 1024 * median else 1 - 2 ** (-count / median)
    weighted = sum(weight * exp_cdf(count, median) for count, median, weight in
                   [(commits, 1000, 2), (prs, 50, 3), (issues, 25, 1), (reviews, 2, 1)])
    weighted += 4 * stars / (stars + 50) + followers / (followers + 10)
    return 100 * (1 - weighted / 12)


def readme_rank(*counts):
    score = rank_score(*counts)
    return next((grade for limit, grade in RANK_LEVELS if score <= limit), "C")


def rank_needs(counts, index, target):
    """Smallest increase of counts[index] alone that brings the score to target, or None if it never can."""
    def score_with(extra):
        return rank_score(*(count + extra if i == index else count for i, count in enumerate(counts)))
    low, high = 0, max(1, abs(counts[index]) + 1)
    while score_with(high) > target:
        if score_with(2 * high) == score_with(high):
            return None
        high *= 2
    while low < high:
        middle = (low + high) // 2
        low, high = (low, middle) if score_with(middle) <= target else (middle + 1, high)
    return low


def rank_mix(counts, target):
    """Increases that reach the target together: the stats furthest from perfect all close in to the same distance."""
    perfect = 10**30
    alone = [[count if i == j else perfect for j in range(6)] for i, count in enumerate(counts)]
    gaps = [rank_score(*one) for one in alone]
    left = target * (1 - 1e-9)
    for i, gap in enumerate(sorted(gaps)):
        share = left / (6 - i)
        if gap > share:
            break
        left -= gap
    more = [rank_needs(one, i, share) or 0 for i, one in enumerate(alone)]
    for i in sorted(filter(more.__getitem__, range(6)), key=lambda i: -more[i]):
        more[i] = rank_needs([count + (i != j and more[j]) for j, count in enumerate(counts)], i, target)
    for i, amount in enumerate(more):
        if amount >= 1_000_000:
            step = 10 ** ((len(str(amount)) - 1) // 3 * 3 - 1)
            more[i] = -(-amount // step) * step
    return [amount or None for amount in more]


def rank_worth(index, count):
    """log10 of the points that one more of a stat brings."""
    if index < 4:
        median, weight = ((1000, 2), (50, 3), (25, 1), (2, 1))[index]
        return math.log10(weight * (1 - 2 ** (-1 / median))) - min(count, 10**300) / median * math.log10(2)
    median, weight = ((50, 4), (10, 1))[index - 4]
    return math.log10(weight * median) - math.log10(count + median) - math.log10(count + median + 1)


def side_quest(counts, target, alone):
    """A second way to the target from stats that can't reach it alone (or only with millions), as {index: amount}."""
    score = lambda more: rank_score(*(count + more.get(i, 0) for i, count in enumerate(counts)))
    missing = score({}) - target
    room = [score({}) - score({i: 10**30}) for i in range(6)]
    easy = [i for i, amount in enumerate(alone) if amount is not None and amount <= MOST_OF_ANYTHING]
    stuck = [i for i in range(6) if i not in easy and room[i] >= .05 * missing]
    if not stuck or missing <= 0:
        return {}
    teams, seen_teams = [], set()
    for order in (lambda i: (alone[i] < 10, -room[i]), lambda i: -alone[i]):
        team, helpers = list(stuck), sorted((i for i in easy if alone[i] > 1), key=order)
        while helpers and (team == stuck or missing > .75 * sum(room[i] for i in team)):
            team.append(helpers.pop(0))
        key = tuple(team)
        if key not in seen_teams:
            seen_teams.add(key)
            teams.append((team, missing / sum(room[i] for i in team)))
    best = {}
    for push in (0, 1, 2):
        if best:
            break
        for team, share in teams:
            if share >= .99:
                continue
            base = {}
            for i in team:
                halvings = max(-math.log2(1 - share), push if i in stuck else 0)
                exact = halvings * (1000, 50, 25, 2)[i] if i < 4 else (counts[i] + (50, 10)[i - 4]) * (2 ** halvings - 1)
                base[i] = max(1, math.ceil(exact))
            if push > 0:
                candidates = []
                for trim_seq in (
                    sorted(team, key=lambda i: (i in stuck, -i)),
                    sorted(team, key=lambda i: (i in stuck, -rank_worth(i, counts[i]))),
                ):
                    more = dict(base)
                    for i in trim_seq:
                        needed = rank_needs([count + (i != j and more.get(j, 0)) for j, count in enumerate(counts)], i, target)
                        more[i] = more[i] if needed is None else needed
                    candidates.append(more)
            else:
                more = dict(base)
                for i in sorted(team, key=lambda i: (i in stuck, -i)):
                    without = {k: v for k, v in more.items() if k != i}
                    if len(without) > 1 and score(without) <= target:
                        more.pop(i)
                for i in sorted((k for k in more if k in easy or k >= 4), reverse=True):
                    needed = rank_needs([count + (i != j and more.get(j, 0)) for j, count in enumerate(counts)], i, target)
                    if needed is not None and needed < more[i]:
                        more[i] = needed
                if score(more) > target:
                    for i in sorted(more):
                        needed = rank_needs([count + (i != j and more.get(j, 0)) for j, count in enumerate(counts)], i, target)
                        if needed is not None and needed > more[i]:
                            more[i] = needed
                            break
                candidates = [more]
            for more in candidates:
                quest = {i: amount for i, amount in more.items() if amount}
                if (len(quest) > 1 and max(quest.values()) <= MOST_OF_ANYTHING
                        and all(quest.get(i, 0) <= .95 * alone[i] for i in easy)):
                    best = max(best, quest, key=lambda option: len(option.keys() & set(stuck)))
    return best


def _clean_day_count(value):
    if isinstance(value, bool):
        return 0
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError, OverflowError):
        return 0


def contribution_metrics(history, joined, today):
    """Compute contribution streak, personal-record status, 30-day heatmap stats, and rolling daily average."""
    history = history or {}
    start = min(joined, today)
    total = run = current = longest = prior_longest = 0
    best_end = last = None
    for offset in range((today - start).days + 1):
        day = start + timedelta(days=offset)
        count = _clean_day_count(history.get(day, 0))
        total += count
        if count:
            run += 1
            last = day
            if run > longest:
                longest, best_end = run, day
        else:
            if day < today and run > prior_longest:
                prior_longest = run
            run = 0
        if day == today - timedelta(days=1) or (day == today and count):
            current = run
    record = bool(best_end) and current >= longest and best_end >= today - timedelta(days=1)
    counts_30 = [_clean_day_count(history.get(today - timedelta(days=29 - i), 0)) for i in range(30)]
    active_30 = sum(c > 0 for c in counts_30)
    sum_30 = sum(counts_30)
    peak_30 = max(counts_30) if counts_30 else 0
    heat_levels_30 = [0 if c == 0 else 1 + min(3, (4 * c - 1) // max(peak_30, 1)) for c in counts_30]
    dark_peak = max(peak_30, 4)
    heat_darkness_30 = sum(0 if c == 0 else 1 + min(3, (4 * c - 1) // dark_peak) for c in counts_30)
    heat_type = heat_palette(active_30)[1]
    since = max(start, today - timedelta(days=364))
    span = max((today - since).days + 1, 1)
    span_sum = sum(_clean_day_count(history.get(since + timedelta(days=i), 0)) for i in range(span))
    if span_sum < 10**300:
        avg_365 = span_sum / span
    else:
        with localcontext() as ctx:
            ctx.Emax = max(ctx.Emax, span_sum.bit_length() + 100)
            avg_365 = float(min(Decimal("1e300"), Decimal(span_sum) / Decimal(span)))
    return {
        "total": total, "current": current, "longest": longest, "prev_longest": prior_longest,
        "record": record, "best_end": best_end, "last": last, "counts_30": counts_30,
        "active_30": active_30, "sum_30": sum_30, "heat_levels_30": heat_levels_30,
        "heat_darkness_30": heat_darkness_30, "heat_type": heat_type, "span": span,
        "span_sum": span_sum, "avg_365": avg_365,
    }
