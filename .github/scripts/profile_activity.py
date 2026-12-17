"""Render two self-contained, theme-aware SVG cards from public GitHub feeds."""

import json
import math
import re
import os
import subprocess
import time
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, localcontext
from html import escape
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import infinite_number
import wakatime_archive


STYLE = """
text { font: 15px -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; fill: #1f2328 }
.heading { font-size: 21px; font-weight: 650 }
.name { font-size: 17px; font-weight: 600 }
.meta { font-size: 14px; fill: #59636e }
.capped { font-size: 14px; font-weight: 500; fill: #59636e }
.tight { font-size: 13.5px } .xtight { font-size: 11.5px }
.surface { fill: #f6f8fa } .track { fill: #dce4ed }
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
@media (prefers-color-scheme: dark) {
  text { fill: #f0f6fc } .meta, .capped { fill: #b2becb }
  .surface { fill: #161b22 } .track { fill: #303b48 }
  .bar-track { fill: #303b48; stroke: #6e7b8b }
  .divider { stroke: #30363d }
  .stat-strip { fill: #1d242e; stroke: #30363d }
  .stat-label, .stat-unit { fill: #b2becb } .stat-value { fill: #f0f6fc }
  .comparison { fill: #fbbfd6 } .gauge { stroke: #303b48 }
  .grade { fill: #b2becb }
}
"""


def label(x, y, value, style="", anchor="start", max_width=None):
    fit = f' textLength="{max_width}" lengthAdjust="spacingAndGlyphs"' if max_width else ""
    return (f'<text x="{x}" y="{y}" class="{style}" text-anchor="{anchor}"{fit}>'
            f'{escape(str(value))}</text>')


def save(filename, title, body, height, gradient=("#153f78", "#55328b")):
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="480" height="{height}" '
           f'viewBox="0 0 480 {height}" role="img"><title>{escape(str(title))}</title>',
           f'<style>{STYLE}</style>',
           '<defs><linearGradient id="ink" x2="1" y2="1" gradientUnits="objectBoundingBox">'
           f'<stop stop-color="{gradient[0]}"/><stop offset="1" stop-color="{gradient[1]}"/></linearGradient></defs>',
           f'<rect class="surface" width="480" height="{height}" rx="14"/>', *body, '</svg>']
    Path("images", filename).write_bytes(("\n".join(svg) + "\n").encode())


def shown_top(score, target):
    """Top-% to one decimal, rounded away from the next grade's target so 25.002 never reads as "25.0" at 25%."""
    return round(score, 1) if target is None or round(score, 1) > target else math.ceil(score * 10) / 10


def _finite_number(value, default=0):
    """Return value if it is a finite int/float/Decimal, else default."""
    if isinstance(value, bool) or value is None:
        return default
    if isinstance(value, float):
        return value if math.isfinite(value) else default
    if isinstance(value, Decimal):
        return value if value.is_finite() else default
    return value if isinstance(value, int) else default


def _safe_sum(values):
    """Sum numeric values without Decimal Emax/Emin overflow on Tier-2 magnitudes."""
    with localcontext() as ctx:
        max_exp = max((abs(v.adjusted()) for v in values if isinstance(v, Decimal) and v.is_finite()), default=0)
        if max_exp + 100 > ctx.Emax:
            ctx.Emax = max_exp + 100
            ctx.Emin = -(max_exp + 100)
        return sum(values)


_NARROW = frozenset("ilI1|.,;:'! ()/\\-tfjr")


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


def clipped(value, limit):
    return value if len(value) <= limit else value[:limit - 1] + "…"


def compact_number(value, threshold=100_000_000_000):  # full digits up to 100B, then full -illion names
    return infinite_number.format_readable(value, threshold=threshold)


def profile_rank(owner):
    query = """query($login:String!) { user(login:$login) {
      createdAt followers { totalCount } pullRequests { totalCount } issues { totalCount }
      contributionsCollection { totalPullRequestReviewContributions }
    } }"""
    user = graphql_user(owner, query)
    commits = commit_count(owner)
    repos = gh("--paginate", "--slurp", f"users/{owner}/repos?type=owner&per_page=100")
    stars = sum(repo["stargazers_count"] for page in repos for repo in page if not repo["private"])
    counts = (commits, user["pullRequests"]["totalCount"], user["issues"]["totalCount"],
              user["contributionsCollection"]["totalPullRequestReviewContributions"], stars, user["followers"]["totalCount"])
    return date.fromisoformat(user["createdAt"][:10]), readme_rank(*counts), counts


def commit_count(owner, attempts=3):
    """Commit search times out now and then and undercounts; retry, then settle for the best partial count."""
    best = 0
    for attempt in range(attempts):
        result = gh(f"search/commits?q=author:{owner}&per_page=1")
        if not result.get("incomplete_results"):
            return result["total_count"]
        best = max(best, result["total_count"])
        if attempt + 1 < attempts:
            time.sleep(5)
    print(f"::warning::GitHub commit search stayed incomplete; rank uses at least {best:,} commits.")
    return best


def gh(*args, attempts=3):
    """Run `gh api`; GitHub's API times out now and then (HTTP 502/504), so retry before failing the render."""
    for attempt in range(attempts):
        try:
            return json.loads(subprocess.check_output(["gh", "api", *args]))
        except subprocess.CalledProcessError:
            if attempt + 1 == attempts:
                raise
            print(f"::warning::gh api failed (attempt {attempt + 1}/{attempts}); retrying.")
            time.sleep(10)


def graphql_user(owner, query, *variables):
    fields = [arg for variable in variables for arg in ("-f", variable)]
    return gh("graphql", "-f", f"query={query}", "-f", f"login={owner}", *fields)["data"]["user"]


RANK_LEVELS = [(1, "S"), (12.5, "A+"), (25, "A"), (37.5, "A-"), (50, "B+"),
               (62.5, "B"), (75, "B-"), (87.5, "C+"), (100, "C")]
# All six inputs weighted in github-readme-stats' calculateRank.js (ordered by weight for tie-breaking).
RANK_LEVERS = (
    ("star", "stars", 4),
    ("PR", "PRs", 1),
    ("commit", "commits", 0),
    ("issue", "issues", 2),
    ("review", "reviews", 3),
    ("follower", "followers", 5),
)


def rank_score(commits, prs, issues, reviews, stars, followers):
    """github-readme-stats/src/calculateRank.js percentile with include_all_commits; lower is better."""
    commits, prs, issues, reviews, stars, followers = (
        max(0, v) for v in (commits, prs, issues, reviews, stars, followers)
    )
    # 2^-1024 underflows to 0.0 in IEEE-754 float64; short-circuit avoids int->float OverflowError past 10^308.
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
    # Start high >= |counts[index]| so doubling always grows count+high by >= 1.5x instead of stalling under 1 ULP.
    low, high = 0, max(1, abs(counts[index]) + 1)
    while score_with(high) > target:
        # Each stat's points level off at its weight; once doubling stops moving the score, no amount is enough.
        if score_with(2 * high) == score_with(high):
            return None
        high *= 2
    while low < high:
        middle = (low + high) // 2
        low, high = (low, middle) if score_with(middle) <= target else (middle + 1, high)
    return low


# Past S the card's only goal is to read "Top 0.00%". A score of exactly 0 would take infinite stats; this doesn't.
TOP_ZERO = math.nextafter(0.005, 0)
MOST_OF_ANYTHING = 1_000_000  # about the most stars or followers anybody has; asking for more isn't a goal


def rank_mix(counts, target):
    """Increases that reach the target together: the stats furthest from perfect all close in to the same distance."""
    perfect = 10**30
    alone = [[count if i == j else perfect for j in range(6)] for i, count in enumerate(counts)]
    gaps = [rank_score(*one) for one in alone]
    left = target * (1 - 1e-9)  # so rounding errors in the sum can't push it over
    for i, gap in enumerate(sorted(gaps)):
        share = left / (6 - i)
        if gap > share:
            break
        left -= gap  # close enough already: the others may use what it leaves over
    more = [rank_needs(one, i, share) or 0 for i, one in enumerate(alone)]
    # Whole steps overshoot (one review is worth a lot), so each stat gives back what the others made unnecessary
    for i in sorted(filter(more.__getitem__, range(6)), key=lambda i: -more[i]):
        more[i] = rank_needs([count + (i != j and more[j]) for j, count in enumerate(counts)], i, target)
    for i, amount in enumerate(more):
        if amount >= 1_000_000:  # shown as "1.4 Million", so round up: doing what the card says has to be enough
            step = 10 ** ((len(str(amount)) - 1) // 3 * 3 - 1)
            more[i] = -(-amount // step) * step
    return [amount or None for amount in more]


def side_quest(counts, target, alone):
    """A second way to the target, from the stats that can't reach it alone (or only with millions): how much of each to do
    together, as {index: amount}. Empty if every stat can do it alone, or if the ones that can't wouldn't help either."""
    score = lambda more: rank_score(*(count + more.get(i, 0) for i, count in enumerate(counts)))
    missing = score({}) - target
    room = [score({}) - score({i: 10**30}) for i in range(6)]  # the most that each could still bring
    easy = [i for i, amount in enumerate(alone) if amount is not None and amount <= MOST_OF_ANYTHING]
    stuck = [i for i in range(6) if i not in easy and room[i] >= .05 * missing]  # less than that is only busywork
    if not stuck or missing <= 0:
        return {}
    best = {}
    # One of the others always helps, and more do while it would take over 3/4 of everyone's room. The best helper has a lot
    # of room and small steps. If one step of it is already enough, nothing is left for the stuck ones, so then try another.
    for order in (lambda i: (alone[i] < 10, -room[i]), lambda i: -alone[i]):
        team, helpers = list(stuck), sorted((i for i in easy if alone[i] > 1), key=order)
        while helpers and (team == stuck or missing > .75 * sum(room[i] for i in team)):
            team.append(helpers.pop(0))
        share = missing / sum(room[i] for i in team)
        # Everyone covers the same share of their room: halving it takes one median (as in rank_score) of commits, PRs, issues
        # or reviews, or doubles stars or followers. In whole steps the stuck ones can drop out, so then those do more.
        for push in (0, 1, 2):
            if best.keys() >= set(stuck) or share >= .99:
                break
            more = {}
            for i in team:
                halvings = max(-math.log2(1 - share), push if i in stuck else 0)
                more[i] = max(1, round(halvings * (1000, 50, 25, 2)[i] if i < 4 else (counts[i] + (50, 10)[i - 4]) * (2 ** halvings - 1)))
            # Now exactly enough, and nothing that the others make unnecessary: helpers first, then from big steps to small ones
            for i in sorted(team, key=lambda i: (i in stuck, -rank_worth(i, counts[i], True))):
                needed = rank_needs([count + (i != j and more.get(j, 0)) for j, count in enumerate(counts)], i, target)
                more[i] = more[i] if needed is None else needed
            quest = {i: amount for i, amount in more.items() if amount}
            # A helper that does nearly all of it wouldn't make this another way
            if len(quest) > 1 and max(quest.values()) <= MOST_OF_ANYTHING and all(quest.get(i, 0) <= .95 * alone[i] for i in easy):
                best = max(best, quest, key=lambda option: len(option.keys() & set(stuck)))  # the first one, if they're equal
    return best


def rank_worth(index, count, whole=False):
    """log10 of the points one more brings: at the current rate, or (whole) what the next one really adds, a bit less."""
    if index < 4:
        median, weight = ((1000, 2), (50, 3), (25, 1), (2, 1))[index]  # as in rank_score
        step = 1 - 2 ** (-1 / median) if whole else math.log(2) / median
        return math.log10(weight * step) - min(count, 10**300) / median * math.log10(2)
    median, weight = ((50, 4), (10, 1))[index - 4]
    return math.log10(weight * median) - math.log10(count + median) - math.log10(count + median + whole)


def rank_rate(counts, index, asked):
    """What a stat that is close to its limit still counts for, next to the most useful of the stats asked for:
    "1 issue beats 96 Billion PRs". Every extra one is worth less than the last, so it really does beat them.
    Returns the number's size (as a power of 10) to sort by, and the text."""
    names = {i: (singular, plural) for singular, plural, i in RANK_LEVERS}
    one, many = max(asked, key=lambda i: rank_worth(i, counts[i])), index
    if rank_worth(one, counts[one], True) < rank_worth(many, counts[many], True):
        one, many = many, one
    rate = max(0, rank_worth(one, counts[one], True) - rank_worth(many, counts[many]))
    # Always rounded down, or the one wouldn't quite beat them
    if rate >= 6:
        thousands = int(rate) // 3 * 3
        amount = infinite_number.format_readable_sci(math.floor(10 ** (rate - thousands) * 10) / 10, thousands)
    else:
        amount = f"{math.floor(10 ** rate * 10) / 10:g}" if rate < 1 else f"{math.floor(10 ** rate):,}"
    return rate, f"1 {names[one][0]} beats {amount} {names[many][amount != '1']}"


def daily_history(owner, joined, today):
    query = """query($login:String!, $from:DateTime!, $to:DateTime!) {
      user(login:$login) { contributionsCollection(from:$from, to:$to) {
        commits:commitContributionsByRepository(maxRepositories:100){repository{id name visibility}}
        issues:issueContributionsByRepository(maxRepositories:100){repository{id name visibility}}
        prs:pullRequestContributionsByRepository(maxRepositories:100){repository{id name visibility}}
        reviews:pullRequestReviewContributionsByRepository(maxRepositories:100){repository{id name visibility}}
        created:repositoryContributions(first:100){nodes{repository{id name visibility}} pageInfo{hasNextPage}}
        contributionCalendar { weeks { contributionDays { date contributionCount } } }
      } }
    }"""
    history = {}
    repositories = {}
    capped = False
    for year in range(joined.year, today.year + 1):
        start = max(joined, date(year, 1, 1))
        end = min(today, date(year, 12, 31))
        user = graphql_user(owner, query, f"from={start}T00:00:00Z", f"to={end}T23:59:59Z")
        collection = user["contributionsCollection"]
        groups = [collection[key] for key in ("commits", "issues", "prs", "reviews")]
        capped |= any(len(group) == 100 for group in groups) or collection["created"]["pageInfo"]["hasNextPage"]
        for group in [*groups, collection["created"]["nodes"]]:
            repositories.update((item["repository"]["id"], item["repository"]["name"]) for item in group
                                if item["repository"] and item["repository"]["visibility"] == "PUBLIC")
        for week in collection["contributionCalendar"]["weeks"]:
            for day in week["contributionDays"]:
                when = date.fromisoformat(day["date"])
                if start <= when <= end:
                    history[when] = day["contributionCount"]
    public_names = {name.casefold() for name in repositories.values()}
    return history, f"{len(repositories)}{'+' if capped else ''}", public_names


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
# "+999 ..." for a stat that can't reach the next grade however much of it there is: sillier with every grade, and
# Femtillion only for a Conqueror, who has that much. A stat that can get there never needs more than about 10^17
# (past that its points stop moving), so even C's 999 Quintillion stays above every real number on the card.
# From A- on, "1 issue beats ..." lines get silly too: up to 10^12,044 for a bot with 40 million commits. Still less.
NEVER = {"C": "Quintillion", "C+": "Decillion", "B-": "Vigintillion", "B": "Centillion", "B+": "Quingentillion",
         "A-": "Centimillillion", "A": "Micrillion", "A+": "Nanillion", "S": "Picillion", CONQUEROR: "Femtillion"}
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
    return bool(counts) and rank == "S" and rank_score(*counts) <= TOP_ZERO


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
    print("::notice::README rank S: top 0.00% reached")
    bar_x, bar_y, bar_w = 112, y + 21, 164
    body.extend([label(18, y + 4, "Top 0.00% reached", "summit"), label(17, y + 39, "100%", "score"),
                 f'<defs><clipPath id="rank-bar-clip"><rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="12" rx="6"/></clipPath></defs>',
                 f'<rect class="bar-track" x="{bar_x}" y="{bar_y}" width="{bar_w}" height="12" rx="6"/>',
                 f'<g class="bar-fill" clip-path="url(#rank-bar-clip)"><rect class="flow" x="{bar_x}" y="{bar_y}" '
                 f'width="{bar_w + 172}" height="12" fill="url(#prism)"/></g>',
                 *grade_dial(376, y + 112, "S", 1, conquered=True),
                 label(376, y + 134, "Top 0.00%", "meta", "middle")])
    for i, (_, plural, _) in enumerate(RANK_LEVERS):
        text, line = f"999 {NEVER[CONQUEROR]} {plural}", y + 64 + 19 * i
        # The rank page makes each of these dance through even sillier numbers (ignition.js)
        body.append(f'<g class="dance"><path class="t{i}" transform="translate(18,{line - 11})" aria-hidden="true" '
                    'd="M6 0l1.8 4.1 4.2.4-3.2 2.9 1 4.3L6 9.4 2.2 11.7l1-4.3L0 4.5l4.2-.4z"/>')
        body.append(label(37, line, text, f"comparison t{i}", max_width=_fit_width(text, 15, 245)) + '</g>')
    body.append(label(18, y + 180, "Nothing left to climb. Go touch grass", "meta"))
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


BEYOND = ("#7c3aed", "#a78bfa")  # "+999 Picillion" on an S card, light and dark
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
            parts.append(label(f"{cx + 37*cos:.1f}", f"{cy - 37*sin + 4:.1f}", labels[step], "meta", "middle"))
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
    grades = [grade for _, grade in RANK_LEVELS]
    index = grades.index(rank)
    score = rank_score(*counts)
    upper, (target, upcoming) = RANK_LEVELS[index][0], RANK_LEVELS[index - 1] if index else (TOP_ZERO, None)
    if conquered(rank, counts):
        return summit_panel(body, y)
    within = min(max((upper - score) / (upper - target), 0), 1)
    progress = min(99, math.floor(100 * within + 0.5))  # rounds .5 up, but never claims 100% before it flips
    goal = upcoming or "top 0.00%"
    # Check all six rank inputs and sort dynamically: lowest finite requirement first, capped (+999 of a name) last.
    amounts = {i: rank_needs(counts, i, target) for _, _, i in RANK_LEVERS}
    # Once the other stats are maxed out, no single one is enough, or only with more than anybody on GitHub has.
    # Then the card says how much of each gets there together, so there's always something within reach.
    mixed = min(filter(None, amounts.values()), default=math.inf) > MOST_OF_ANYTHING
    if mixed:
        amounts = dict(enumerate(rank_mix(counts, target)))
        quest = {i: amount for i, amount in amounts.items() if amount}
        mixed = len(quest) > 1
        quest = quest if mixed else {}
    else:  # The stats that can't do it alone make a quest of their own, next to the ones that can
        quest = side_quest(counts, target, [amounts[i] for i in range(6)])
    wanted = lambda i, amount: (f"+{f'999 {NEVER[rank]}' if amount is None else compact_number(amount, threshold=1_000_000)} "
                                f"{next(names[amount != 1] for *names, index in RANK_LEVERS if index == i)}")
    by_size = lambda group: [(i, wanted(i, amount)) for i, amount in sorted(group.items(), key=lambda item: item[1] or 0)]
    # Each stat is in at least one: enough alone, part of the quest, or no use at all (+999 of a name)
    singles = [] if mixed else by_size({i: amount for i, amount in amounts.items() if amount is not None and
                                        (amount <= MOST_OF_ANYTHING or i not in quest)})
    cooked = by_size({i: None for i, amount in amounts.items() if amount is None and i not in quest})
    tasks = " and ".join(text for _, text in by_size(quest))
    # Shows in the Actions run summary, so each 6-hourly refresh can be checked.
    print(f"::notice::README rank {rank}: {progress}% of the way to {goal} (top {score:.2f}%); "
          f"needs {tasks if mixed else ' or '.join([*(text for _, text in singles), *([f'({tasks})'] if quest else []), *(text for _, text in cooked)])}")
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
        f'<clipPath id="rank-bar-clip"><rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="12" rx="6"/></clipPath></defs>'
        f'<style>.pb0 {{ stop-color: {start_light} }} .pb1 {{ stop-color: {end_light} }} '
        f'@media (prefers-color-scheme: dark) {{ .pb0 {{ stop-color: {start_dark} }} .pb1 {{ stop-color: {end_dark} }} }}</style>'
    )
    dial_cy = y + 112
    if not upcoming:  # a mythic card has no grey: what can't help is violet
        tint += themed("beyond", *BEYOND)
    body.extend([tint, bar_defs, label(18, y+4, f"Progress to {goal}", "meta"),
                 label(17, y+39, f"{progress}%", "score progress"),
                 f'<rect class="bar-track" x="{bar_x}" y="{bar_y}" width="{bar_w}" height="12" rx="6"/>',
                 f'<rect class="bar-fill" x="{bar_x}" y="{bar_y}" width="{fill_w:.1f}" height="12" rx="6" '
                 f'fill="url(#rank-bar)" clip-path="url(#rank-bar-clip)"/>',
                 *grade_dial(376, dial_cy, rank, within),
                 label(376, dial_cy + 22, f"Top {score:.2f}%" if not upcoming else
                       f"Top {shown_top(score, target):.1f}%  ·  {upcoming} at {target:g}%", "meta", "middle")])
    # One per line, sorted low -> high; what helps stays coloured, what can't steps back.
    line = y + 45
    def add(text, style, font_px):
        nonlocal line
        line += 19
        # The grey lines always fit beside the dial, and have more room below it
        body.append(label(18, line, text, style, max_width=_fit_width(text, font_px, 264 if line < y + 152 else 444)))
    grey = "capped" if upcoming else "capped beyond"
    reached = f"This alone reaches {goal}" if len(singles) == 1 else f"Any one of these reaches {goal}"
    for _, text in singles:
        size, font_px = (" xtight", 11.5) if len(text) > 36 else (" tight", 13.5) if len(text) > 28 else ("", 15.0)
        add(text, "comparison progress" + size, font_px)
    if singles:
        line += 21
        body.append(label(18, line, reached, "meta"))
    if quest:
        line = quest_box(body, line + 13 if singles else y + 51, counts, quest, by_size(quest),
                         f"Or a quest: do all {len(quest)}" if singles else f"Quest: do all {len(quest)} to reach {goal}")
    for text in quest_rates(rank, counts, quest) if mixed else [text for _, text in cooked]:
        add(text, grey, 14.0)
    return line + 13, f", {progress}% of the way to {goal}"


def quest_box(body, top, counts, quest, tasks, title):
    """What it takes together, boxed, each with how much of it is done already. Returns where the box ends."""
    height = 30 + 19 * len(quest)
    body += [f'<rect x="18" y="{top}" width="264" height="{height}" rx="10" fill="none" class="progress-line" stroke-width="1.5"/>',
             label(30, top + 19, title, "meta", max_width=_fit_width(title, 13, 240))]
    for i, (index, text) in enumerate(tasks):
        line = top + 39 + 19 * i
        body += [label(30, line, text, "comparison progress", max_width=_fit_width(text, 15, 158)),
                 f'<rect class="bar-track" x="198" y="{line - 9}" width="72" height="8" rx="4"/>',
                 f'<rect class="bar-fill progress" x="198" y="{line - 9}" width="{max(3, 72 * counts[index] / (counts[index] + quest[index])):.1f}" height="8" rx="4"/>']
    return top + height


def quest_rates(rank, counts, quest):
    """For the stats that a quest doesn't need because they're close to their limit: how little they still count."""
    # Smallest number first, by its real size: a Sextillion belongs below a Million, however short its line is
    rates = sorted(rank_rate(counts, i, quest) for i in range(6) if i not in quest)
    unreadable = lambda text: len(text) > 80 or re.search(r"\de\d", text)  # even the number's name is too long, or it has none
    return ([text for _, text in rates if not unreadable(text)] +
            [f"+999 {NEVER[rank]} {text.split()[-1]}" for _, text in rates if unreadable(text)])


def unknown_panel(body, y, counts):
    """GitHub didn't give every count. One that's missing isn't 0, so no rank is claimed: only what did arrive."""
    body.append(label(18, y + 4, "What GitHub answered", "heading"))
    names = ("Commits", "Pull requests", "Issues", "Reviews", "Stars", "Followers")
    for i, (name, count) in enumerate(zip(names, counts)):
        text = "–" if count is None else compact_number(count)
        body += [label(18, y + 35 + 22 * i, name, "meta" if count is None else ""),
                 label(268, y + 35 + 22 * i, text, "capped" if count is None else "number", "end", max_width=_fit_width(text, 15, 150))]
    body += [*grade_dial(376, y + 112, None, 0), label(376, y + 134, "Rank unknown", "meta", "middle"),
             label(18, y + 174, "Without the rest, any rank would be a guess", "meta")]
    return y + 186, ""


def grade_dial(cx, cy, rank, within, conquered=False):
    """Every grade from C to S as an equal slice in its vivid colour; the needle sits inside the current slice.
    Without a rank the dial is off: grey, with the needle at rest."""
    ladder = [grade for _, grade in reversed(RANK_LEVELS)]
    slices, radius, gap = len(ladder), 80, 0.012
    angle = lambda fraction: math.pi * (1 - fraction)
    point = lambda r, a: f"{cx + r*math.cos(a):.1f} {cy - r*math.sin(a):.1f}"
    parts = []
    for i, grade in enumerate(ladder):
        start, end = angle(i / slices) - gap, angle((i + 1) / slices) + gap
        parts.append(f'<path d="M{point(radius, start)} A{radius} {radius} 0 0 1 {point(radius, end)}" fill="none" '
                     f'stroke="{RANK_THEMES[grade][3] if rank else OFF}" stroke-width="{12 if grade == rank or conquered else 7}"{' class="lit"' if conquered else ""}/>')
        middle = angle((i + 0.5) / slices)
        parts.append(label(f"{cx + 60*math.cos(middle):.1f}", f"{cy - 60*math.sin(middle) + 4:.1f}", grade,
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


# The 30-day heatmap's palette follows how many of those days had any activity: a rare month is dull ash,
# a steady one glows ember, and 26+ active days burn inferno red. Within a palette the four levels run quiet to
# hottest: darker in light mode, brighter (white-hot) in dark mode.
HEAT_PALETTES = [  # (fewest active days, legend word, light levels, dark levels)
    (0, "meh", ("#d6cbb8", "#b5a184", "#8a7356", "#5e4b36"), ("#4a3f33", "#665441", "#86704f", "#a88c66")),
    (10, "on fire", ("#fdba74", "#f97316", "#dc2626", "#9f1239"), ("#7c2d12", "#c2410c", "#f97316", "#fbbf24")),
    (26, "INFERNO", ("#fca5a5", "#ef4444", "#b91c1c", "#7f1d1d"), ("#7f1d1d", "#b91c1c", "#ef4444", "#fecaca")),
]


def heat_palette(active_days):
    return [palette for palette in HEAT_PALETTES if palette[0] <= active_days][-1]


def heat_style(light, dark):
    levels = lambda colours: " ".join(f".e{i} {{ fill: {c} }}" for i, c in enumerate(colours))
    return f"<style>{levels(light)} @media (prefers-color-scheme: dark) {{ {levels(dark)} }}</style>"


# What the pill next to "Contribution streak" says. It has room for 29 characters, and site/translations.json needs
# every line too. A milestone shows on that day only; the rest are (from where on, line), and the last that fits wins.
MILESTONES = {
    7: "1 week straight. Cute!", 30: "30 days! Officially a habit", 50: "50 days! Halfway to 100",
    60: "60 days! Send coffee", 69: "69 days. Nice", 90: "90 days! A whole season", 100: "100 days! Triple digits!",
    200: "200 days! Is this a job?", 300: "300 days! This is Sparta", 365: "365 days! One full orbit",
    404: "404 days. Grass not found", 500: "500 days! Server on fire", 666: "666 days. Devilish",
    730: "2 years straight! Blink twice", 777: "777 days! Jackpot", 1000: "1,000 days! Touch grass",
    1024: "1,024 days! A full kilobyte", 1337: "1,337 days. So leet", 2000: "2,000 days! Still human?",
    3650: "10 years straight! Legend",
}
RECORD_RUN = [(1, "Day 1. It begins"), (2, "New record!"), (30, "New record! Who are you?"), (100, "New record! Unstoppable"),
              (365, "New record! Are you a bot?"), (1000, "New record! Final boss")]
CHASE = [(0, "{n} days to a new record"), (.25, "Warming up. {n} days to go"), (.5, "Over halfway! {n} to go"),
         (.75, "{n} to go. Record sweating")]  # by share of the record
LAST_DAYS = {3: "3 days left. Record is scared", 2: "2 days left. Don't sleep!", 1: "Tied! 1 more day beats it"}
QUIET = [(0, "On ice. Commit something"), (7, "{n} days off. Touching grass?"), (30, "{n} days cold. git who?"),
         (90, "{n} days. Cobwebs on the repo"), (180, "{n} days. The repo misses you"), (365, "1 year off. Send a postcard"),
         (2 * 365, "{n} years. Forgot the password?"), (5 * 365, "{n} years. Repo in a museum"), (10 * 365, "{n} years. Certified fossil"),
         (25 * 365, "{n} years. Passed to the kids"), (50 * 365, "{n} years. Retired with git"), (100 * 365, "{n} years. Git is a myth")]


def streak_status(current, longest, record, quiet):
    """`record`: this run set the longest streak. `quiet`: days since the last contribution, None if there never was one."""
    def pick(lines, at):
        return [line for start, line in lines if start <= at][-1]
    if not current:
        if quiet is None:
            return "First commit loading..."
        return pick(QUIET, quiet).format(n=f"{quiet if quiet < 365 else quiet // 365:,}")
    if current in MILESTONES:
        return MILESTONES[current]
    if record:
        return pick(RECORD_RUN, current)
    left = longest - current + 1
    if current == 1 and longest >= 30:
        return f"Day 1 again. {left:,} to go"
    if left in LAST_DAYS and 2 * current >= longest:
        return LAST_DAYS[left]
    return pick(CHASE, current / longest).format(n=f"{left:,}")


def render_rank_streak(history, joined, today, rank, counts=None):
    loaded, history = history is not None, history or {}
    total = run = current = longest = 0
    best_end = last = None
    for offset in range((today - joined).days + 1):
        day = joined + timedelta(days=offset)
        count = history.get(day, 0)
        total += count
        run = run + 1 if count else 0
        last = day if count else last
        if run > longest:
            longest, best_end = run, day
        if day == today - timedelta(days=1) or (day == today and count):
            current = run
    gradient, accent, badge, longest_color = RANK_THEMES.get(rank, RANK_THEMES["B-"]) if rank else UNKNOWN
    summit = conquered(rank, counts)
    body = banner(f"{CONQUEROR.upper()}  ·  EVERY STAT MAXED" if summit else
                  f"GITHUB README RANK  ·  {tier(rank).upper()}", f"Grade {rank}" if rank else "Rank can't be calculated", accent)
    if summit:
        body[1] = summit_peaks()
        body[3] = body[3].replace("</text>", '<tspan class="crown"> ★</tspan></text>')
    total_str = f"{total:,}" if total < 10**15 else compact_number(total, threshold=10**15)
    headline = f"{total_str} contributions since {joined.day} {joined:%b %Y}" if loaded else f"On GitHub since {joined.day} {joined:%b %Y}"
    body.append(label(18, 116, headline, "name" if loaded else "name date", max_width=_fit_width(headline, 17, 444)))
    for index, grade in enumerate(("C", "C+", "B-", "B", "B+", "A-", "A", "A+", "S")):
        x = 18 + index * 50
        active = grade == rank or summit
        fill = f'fill="{RANK_THEMES[grade][2] if summit else badge}"' if active else 'class="track"'
        body.append(f'<rect x="{x}" y="133" width="42" height="30" rx="8" {fill}/>')
        body.append(label(x+21, 154, grade, "kicker" if active else "number" if rank else "meta", "middle"))
    # The next-grade gauge sits right under the grade row it explains; the streak section moves down.
    panel_end, progress_note = (196, "") if not counts else rank_panel(body, 196, rank, counts) if rank else unknown_panel(body, 196, counts)
    if panel_end > 196:
        top = panel_end + 40
        body.append(f'<line x1="18" y1="{top - 34}" x2="462" y2="{top - 34}" class="divider"/>')
    else:
        top = 200
    if not loaded:  # the rank doesn't need the daily history, so it still gets its card
        body += [label(18, top, "Contribution streak", "heading"), label(462, top - 2, "Didn't load. Try again", "meta", "end"),
                 *(f'<rect x="{18 + i * 14.8:.1f}" y="{top + 18}" width="12" height="12" rx="3" class="track"/>' for i in range(30))]
        return finish_rank_card(body, top + 48, rank, counts, gradient, progress_note)
    # A record in progress (current = longest) turns both bars rainbow. Otherwise the record keeps the tier
    # colour and the current bar warms from slate toward it as it closes in.
    if current and current >= longest:
        body.append('<defs><linearGradient id="rainbow">' + "".join(
            f'<stop offset="{i / 5:g}" stop-color="{c}"/>' for i, c in enumerate(RAINBOW_BAR)) +
            '</linearGradient></defs>')
        current_color = longest_color = "url(#rainbow)"
    else:
        current_color = mix("#8995a6", longest_color, current / max(longest, 1))
    for y, caption, days, color in ((top+33, "Current", current, current_color),
                                    (top+66, "Longest", longest, longest_color)):
        body.append(label(18, y, caption))
        body.append(f'<rect class="track" x="109" y="{y-11}" width="245" height="9" rx="4"/>')
        width = 245 * days / max(longest, 1)
        body.append(f'<rect fill="{color}" x="109" y="{y-11}" width="{width:.1f}" height="9" rx="4"/>')
        body.append(label(462, y, f"{days:,} day" if days == 1 else f"{days:,} days", "number", "end"))
    # The flame wears the current streak's colour: slate when cold, the tier colour near the record, rainbow on it.
    # best_end only moves when a run beats the record, so a tie leaves it on the older run.
    status = streak_status(current, longest, bool(best_end) and current >= longest and best_end >= today - timedelta(days=1),
                           (today - last).days if last else None)
    chip_w = len(status) * 6.6 + 24
    body.extend([
        themed("strip-accent", badge, accent),
        f'<path transform="translate(14,{top - 22}) scale(.95)" fill="{current_color}" aria-hidden="true" '
        'd="M12 23c-4.4 0-8-3.1-8-7.7 0-3.2 1.9-5.7 3.6-7.6.4 1.6 1.4 2.9 2.6 3.4C10 7.5 11.5 3.6 15 1c-.6 3 '
        '.5 5.4 2.1 7.4C18.8 10.4 20 12.6 20 15.3 20 19.9 16.4 23 12 23z"/>',
        label(42, top, "Contribution streak", "heading"),
        f'<rect class="stat-strip" x="{462 - chip_w:.1f}" y="{top - 20}" width="{chip_w:.1f}" height="24" rx="12"/>',
        label(462 - chip_w / 2, top - 4, status, "stat-label", "middle"),
    ])
    # Last 30 days in our own palette (never GitHub green): busier days burn hotter, today is outlined.
    heat_y = top + 92
    window = [today - timedelta(days=29 - i) for i in range(30)]
    counts_30 = [history.get(day, 0) for day in window]
    peak = max(counts_30) or 1
    active = sum(count > 0 for count in counts_30)
    _, heat_word, heat_light, heat_dark = heat_palette(active)
    body.extend([heat_style(heat_light, heat_dark), label(18, heat_y, "Last 30 days", "stat-label"),
                 label(166, heat_y, "quiet", "stat-label", "end"),
                 # Grey first, the colour of a day with no contributions, then the four levels
                 *(f'<rect x="{172 + 14 * i}" y="{heat_y - 9}" width="10" height="10" rx="2" class="{level}"/>'
                   for i, level in enumerate(("track", "e0", "e1", "e2", "e3"))),
                 label(244, heat_y, heat_word, "stat-label"),
                 label(462, heat_y, f"{active} of 30 days active", "stat-label", "end")])
    for i, count in enumerate(counts_30):
        level = f"e{min(3, (4 * count - 1) // peak)}" if count > 0 else "track"
        body.append(f'<rect x="{18 + i * 14.8:.1f}" y="{heat_y + 8}" width="12" height="12" rx="3" class="{level}"/>')
    body.append(f'<rect x="{18 + 29 * 14.8 - 1.5:.1f}" y="{heat_y + 6.5}" width="15" height="15" rx="4" fill="none" '
                'class="strip-accent-line" stroke-width="1.5"/>')
    # Recessed summary strip for the best-streak date window and rolling daily pace.
    since = max(joined, today - timedelta(days=364))
    span = max((today - since).days + 1, 1)
    span_sum = sum(history.get(since + timedelta(days=i), 0) for i in range(span))
    if span_sum < 10**300:
        average = span_sum / span
        avg_num = f"{average:.2f}" if average < 10_000 else compact_number(average, threshold=10_000)
        avg_title = f"{average:.2f}"
    else:
        with localcontext() as ctx:
            ctx.Emax = max(ctx.Emax, span_sum.bit_length() + 100)
            avg_dec = Decimal(span_sum) / Decimal(span)
        avg_num = compact_number(avg_dec, threshold=10_000)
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
            label(50, strip_y + 21, "Best streak", "stat-label"),
            label(32, strip_y + 42, f"{best_start:%d %b %Y} – {best_end:%d %b %Y}", "stat-value"),
            f'<line x1="272" y1="{strip_y + 11}" x2="272" y2="{strip_y + 45}" class="divider"/>',
        ])
        avg_x = 288
    else:
        avg_x = 32
    span_label = f"Last {span} day{'s' if span > 1 else ''} · avg"
    avg_limit = _fit_width(f"{avg_num} / day", 14, 162 if best_end else 416)
    avg_fit = f' textLength="{avg_limit}" lengthAdjust="spacingAndGlyphs"' if avg_limit else ""
    body.extend([
        f'<g transform="translate({avg_x},{strip_y + 10})" fill="none" class="strip-accent-line" '
        'stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        '<polyline points="1,7 3.5,7 5.2,2.5 7.8,11 9.5,7 12,7"/></g>',
        label(avg_x + 18, strip_y + 21, span_label, "stat-label"),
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
    save("metrics-activity.svg", f"README rank {rank or '?'} ({tier(rank, counts)}){notes}", body, card_height, gradient)


def waka_data(endpoint, token):
    request = Request(f"https://wakatime.com/api/v1/users/current/{endpoint}",
                      headers={"Authorization": f"Bearer {token}"})
    with urlopen(request, timeout=15) as response:
        return json.load(response)["data"]


def duration(seconds):
    val = _finite_number(seconds, 0)
    total = max(0, int(val))
    minutes = total // 60
    if minutes >= 60:
        hours = minutes // 60
        if hours >= 1_000_000_000:
            return f"{compact_number(hours, threshold=1_000_000_000)} hrs"
        return f"{hours:,}h {minutes % 60}m"
    return f"{minutes} min" if minutes else f"{total} sec"


def waka_optional(endpoint, token, default, status=None):
    name = endpoint.split("?")[0]
    try:
        result = waka_data(endpoint, token)
    except HTTPError as error:
        if status is not None and error.code in (401, 403):
            status["auth_error"] = error.code
        hint = " — token may be expired" if error.code in (401, 403) else ""
        print(f"::warning::WakaTime {name} unavailable (HTTP {error.code}{hint}).")
        return default
    except (URLError, TimeoutError, ValueError, KeyError, TypeError) as error:
        print(f"::warning::WakaTime {name} unavailable ({type(error).__name__}).")
        return default
    if not isinstance(result, type(default)):
        print(f"::warning::WakaTime {name} returned unexpected payload type ({type(result).__name__}).")
        return default
    return result


def cached_tokens(totals):
    if totals.get("ai_cached_input_tokens") is not None:
        return totals["ai_cached_input_tokens"]
    models = totals.get("ai_model_breakdown")
    if models and all(model.get("cached_input_tokens") is not None for model in models):
        return sum(model["cached_input_tokens"] for model in models)
    return None


def summary_stats(days):
    """Combine daily totals and weight chart percentages by tracked seconds."""
    stats = {}
    models = Counter()
    sections = defaultdict(Counter)
    active = []
    cache_reported = False
    cache_complete = True
    cache_total = 0
    for day in days:
        totals = day["grand_total"]
        seconds = _finite_number(totals.get("total_seconds"), 0)
        if seconds > 0:
            active.append((seconds, day["range"]["date"]))
        for key in ("ai_additions", "ai_deletions", "human_additions", "human_deletions",
                    "ai_sessions", "ai_prompt_events_total", "ai_input_tokens",
                    "ai_output_tokens", "ai_model_total_cost"):
            if totals.get(key) is not None:
                stats[key] = stats.get(key, 0) + totals[key]
        cached = cached_tokens(totals)
        if cached is not None:
            cache_reported = True
            cache_total += cached
        elif totals.get("ai_input_tokens") or totals.get("ai_sessions") or totals.get("ai_model_breakdown"):
            cache_complete = False
        models.update(totals.get("ai_model_line_changes") or {})
        for section in ("languages", "editors", "projects", "categories", "operating_systems"):
            for row in day.get(section) or []:
                sections[section][row["name"]] += row["total_seconds"]
    if cache_reported and cache_complete:
        stats["ai_cached_input_tokens"] = cache_total
    stats["ai_model_line_changes"] = models
    for key, counts in sections.items():
        total = sum(counts.values())
        if total:
            stats[key] = [{"name": name, "percent": seconds * 100 / total}
                          for name, seconds in counts.most_common()]
    if active:
        seconds, date = max(active)
        stats["best_day"] = {"date": date, "text": duration(seconds), "total_seconds": seconds}
    return stats


def render_wakatime(public_repos=frozenset()):
    title = "WakaTime · all time"
    body = banner("WAKATIME", "All-time coding")
    token = (os.environ.get("WAKATIME_TOKEN") or "").strip()
    y = 118
    if not token:
        body.append(label(16, y, "Waiting for WakaTime access.", "meta"))
    else:
        api_status = {}
        lifetime = waka_optional("all_time_since_today", token, {}, api_status)
        stats = waka_optional("stats/all_time", token, {}, api_status)
        now = datetime.now(timezone(timedelta(hours=7)))
        today = now.date()
        start = today - timedelta(days=6)
        days = waka_optional(f"summaries?start={start}&end={today}&timezone=Asia%2FHo_Chi_Minh", token, [], api_status)
        days = [day for day in days if isinstance(day, dict) and isinstance(day.get("grand_total"), dict)]
        observed = sum((day["grand_total"].get("total_seconds") or 0) for day in days)
        # Archive everything in Neon (when DATABASE_URL is set); a half-calculated all-time falls back to the last good one.
        lifetime, stats = wakatime_archive.remember(lifetime, stats, days, observed)
        archive_history(token, today)
        aggregate = stats.get("total_seconds_including_other_language") or stats.get("total_seconds") or 0
        lifetime_seconds = max(lifetime.get("total_seconds") or 0, aggregate)
        # WakaTime recalculates all-time stats in the background; log its state so a drop can be explained.
        print(f"::notice::WakaTime all-time: since_today {duration(lifetime.get('total_seconds') or 0)} "
              f"(up to date: {lifetime.get('is_up_to_date')}), stats {duration(aggregate)} "
              f"(status: {stats.get('status')}, up to date: {stats.get('is_up_to_date')}, "
              f"calculated: {stats.get('percent_calculated')}%, range: {stats.get('range')}), "
              f"last 7 days {duration(observed)}")
        if lifetime_seconds or observed:
            lagging = observed > lifetime_seconds
            caption = " or more tracked" if lagging else " tracked"
            body = banner("WAKATIME  ·  ALL TIME", duration(max(lifetime_seconds, observed)) + caption)
        recent_tokens = None
        if observed and (aggregate < observed or not stats.get("languages")):
            stats = summary_stats(days)
        elif aggregate:
            # Today's summary can beat a record before WakaTime refreshes its lifetime cache.
            recent = summary_stats(days)
            recent_best = recent.get("best_day")
            if cached_tokens(stats) is None and cached_tokens(recent) is not None:
                recent_tokens = recent
            cached_best = stats.get("best_day") or {}
            # A cached best day without a finite total is no record, so any recorded recent day replaces it.
            if recent_best and recent_best["total_seconds"] > _finite_number(cached_best.get("total_seconds")):
                stats["best_day"] = recent_best
        else:
            stats = {}
            if not lifetime_seconds:  # the banner already shows tracked time otherwise
                message = ("WakaTime access expired or unauthorized."
                           if api_status.get("auth_error") else "Waiting for recorded coding activity.")
                body.append(label(16, y, message, "meta"))
                y += 24
        y = waka_today_gauge(body, y, days, today, now)
        y = waka_breakdown(body, y, stats, recent_tokens, public_repos)
    save("metrics-wakatime.svg", title, body, y+20)


def archive_history(token, today):
    """Copy older days into the archive while the API still returns them, a few months per run."""
    for start, end in wakatime_archive.missing_ranges(today - timedelta(days=365), today - timedelta(days=7)):
        days = waka_optional(f"summaries?start={start}&end={end}&timezone=Asia%2FHo_Chi_Minh", token, [])
        wakatime_archive.store_days([day for day in days if isinstance(day, dict)], start, end)


def public_projects(projects, public_repos):
    """Name up to five projects that match a public repo; private repos and local folders stay anonymous."""
    shown = [row for row in projects if str(row["name"]).casefold() in public_repos][:5]
    other = sum(row["percent"] for row in projects) - sum(row["percent"] for row in shown)
    return shown + ([{"name": "Other projects", "percent": other}] if other >= 1 else [])


def spend_vnd(usd):
    if isinstance(usd, float) and not math.isfinite(usd):
        return "0 VND"
    if isinstance(usd, Decimal):
        if not usd.is_finite() or usd.is_zero():
            return "0 VND"
    elif usd == 0:
        return "0 VND"
    for base in ("https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest",
                 "https://latest.currency-api.pages.dev"):
        try:
            with urlopen(f"{base}/v1/currencies/usd.min.json", timeout=8) as response:
                rate = json.load(response)["usd"]["vnd"]
            if rate > 0:
                with localcontext() as ctx:
                    usd_dec = (usd if isinstance(usd, Decimal)
                               else (Decimal(usd) if isinstance(usd, int) else Decimal(str(usd))))
                    exp_need = abs(usd_dec.adjusted()) + 100
                    if exp_need > ctx.Emax:
                        ctx.Emax = exp_need
                        ctx.Emin = -exp_need
                    vnd = usd_dec * Decimal(str(rate))
                return f"{compact_number(vnd, threshold=1_000_000_000_000)} VND"
        except (URLError, TimeoutError, KeyError, ValueError, TypeError, InvalidOperation, ArithmeticError):
            continue
    print("::warning::USD/VND rate unavailable.")
    return "Unavailable"


def waka_today_gauge(body, y, days, today, as_of=None):
    """Mirror the WakaTime dashboard's Today widget for the last 7 days."""
    seconds_by_date = {day.get("range", {}).get("date"): _finite_number(day["grand_total"].get("total_seconds"), None)
                       for day in days}
    seconds = seconds_by_date.get(today.isoformat())
    if seconds is None:
        return y
    prior = [seconds_by_date.get((today - timedelta(days=i)).isoformat()) for i in range(1, 7)]
    active = [value for value in prior if value is not None and value > 0]
    # GitHub's cron scheduler can skip runs, so show both date and time of the snapshot.
    caption = f"{as_of:%d/%m/%Y}  ·  as of {as_of:%H:%M}" if as_of else "Today so far"
    dur_text = duration(seconds)
    body.extend([label(18, y+4, caption, "meta"),
                 label(17, y+39, dur_text, "score", max_width=_fit_width(dur_text, 32, 258))])
    if not active:  # nothing to compare with yet, so no dial
        return y + 60
    # Same numbers as the dashboard: the percentage compares today with the prior active days,
    # while "Daily average" also counts today when it has activity.
    ratio = seconds / (sum(active) / len(active))
    percent = round(100 * ratio)
    delta = percent - 100
    pct_str = str(percent) if percent < 1_000_000 else compact_number(percent, threshold=1_000_000)
    delta_str = str(abs(delta)) if abs(delta) < 1_000_000 else compact_number(abs(delta), threshold=1_000_000)
    change = (f"{'↑' if delta > 0 else '↓'} {delta_str}% {'increase' if delta > 0 else 'decrease'}"
              if delta else "At your daily average")
    week = active + ([seconds] if seconds > 0 else [])
    # The dial reads the same percentage: 0-200% of the daily average, 100% straight up, green from 100%
    # (beating the average is good) and red from 150% (the redline).
    # The needle and the text are red until the average is reached, then green, blue from 150% and a rainbow from 200%.
    # Past 200% the needle stays pinned and the text says so.
    status = f"OVERLOAD  ·  {pct_str}% of average" if ratio > 2 else f"{pct_str}% of your daily average"
    colour = (rainbow("heat", 360, y+58, 412, y+58) if percent >= 200
              else themed("heat", *max(pace for pace in PACE if pace[0] <= percent)[1:]))
    body.extend([colour,
                 *dial(360, y+58, min(ratio, 2) / 2, {step: step * 5 for step in range(0, 41, 10)},
                       ((20, ABOVE_AVERAGE), (30, REDLINE)), needle="heat-line"),
                 label(360, y+84, status, "comparison heat", "middle", max_width=_fit_width(status, 15, 216)),
                 label(18, y+66, change, "comparison heat", max_width=_fit_width(change, 15, 212)),
                 label(18, y+88, f"Daily average {duration(sum(week) / len(week))}", "meta")])
    return y + 112


def waka_breakdown(body, y, stats, recent_tokens=None, public_repos=frozenset()):
    metrics = []
    best = stats.get("best_day") or {}
    if best.get("date"):
        try:
            best_date = date.fromisoformat(str(best["date"])[:10])
        except ValueError:
            best_date = None
        if best_date:
            metrics.append(("Best day", f"{best_date:%d/%m/%Y}", best.get("text")))
    # The daily average lives in the today panel, as on the WakaTime dashboard.
    # Spend sits beside Best day so both two-line tiles share a row.
    for key, caption in (("ai_model_total_cost", "Estimated AI spend"), ("ai_sessions", "AI sessions"),
                         ("ai_prompt_events_total", "AI prompts")):
        value = stats.get(key)
        if value is None:
            continue
        if key == "ai_model_total_cost":
            # WakaTime reports USD; the VND line uses the day's live rate.
            # Whole dollars, rounding .5 up (Python's round() would send 2.5 to 2).
            if (isinstance(value, int) or (isinstance(value, float) and math.isfinite(value))) and abs(value) < 100_000_000_000:
                usd_display = f"${math.floor(value + 0.5):,}"
            else:
                usd_display = f"${compact_number(value)}"
            metrics.append((caption, spend_vnd(value), usd_display))
        else:
            metrics.append((caption, compact_number(value) if isinstance(value, (int, float, Decimal)) else value, None))
    tokens = recent_tokens if recent_tokens is not None else stats
    parts = (tokens.get("ai_input_tokens"), cached_tokens(tokens), tokens.get("ai_output_tokens"))
    suffix = " · 7 days" if recent_tokens is not None else ""
    if all(value is not None for value in parts):
        metrics.append(("Total tokens" + suffix, compact_number(_safe_sum(parts)), None))
    output_tokens = tokens.get("ai_output_tokens")
    if output_tokens is not None:
        metrics.append(("Output tokens" + suffix, compact_number(output_tokens), None))
    for index in range(0, len(metrics), 2):
        row = metrics[index:index+2]
        height = 54 if any(detail for _, _, detail in row) else 35
        for col, (caption, value, detail) in enumerate(row):
            x = 18 + col * 226
            val_text = str(value)
            val_class = "name number" + (" xtight" if len(val_text) > 26 else (" tight" if len(val_text) > 19 else ""))
            val_px = 11.5 if "xtight" in val_class else (13.5 if "tight" in val_class else 17.0)
            body.extend([f'<rect x="{x}" y="{y-12}" width="3" height="{height}" rx="1.5" fill="#8175d6"/>',
                         label(x+12, y, caption, "meta"),
                         label(x+12, y+23, val_text, val_class, max_width=_fit_width(val_text, val_px, 208))])
            if detail:
                detail_text = str(detail)
                detail_class = "meta xtight" if len(detail_text) > 28 else "meta"
                detail_px = 11.5 if "xtight" in detail_class else 14.0
                body.append(label(x+12, y+42, detail_text, detail_class,
                                  max_width=_fit_width(detail_text, detail_px, 208)))
        y += height + 22

    sections = []
    if all(stats.get(k) is not None for k in ("ai_additions","ai_deletions","human_additions","human_deletions")):
        changes = {"AI": _safe_sum((stats["ai_additions"], stats["ai_deletions"])),
                   "Human": _safe_sum((stats["human_additions"], stats["human_deletions"]))}
        sections.append(("Line changes", changes))
    sections.append(("AI model line changes", stats.get("ai_model_line_changes") or {}))
    for heading, values in sections:
        if not values:
            continue
        with localcontext() as ctx:
            max_exp = max((abs(v.adjusted()) for v in values.values() if isinstance(v, Decimal) and v.is_finite()), default=0)
            if max_exp + 100 > ctx.Emax:
                ctx.Emax = max_exp + 100
                ctx.Emin = -(max_exp + 100)
            total = sum(values.values())
            if total:
                rows = [(name, float(value * 100 / total), compact_number(value, threshold=1_000_000)) for name, value in
                        sorted(values.items(), key=lambda item: -item[1])[:5]]
                y = waka_bars(body, y, heading, rows)
    for key in ("languages", "editors", "projects", "categories", "operating_systems"):
        entries = stats.get(key) or []
        # Top five named rows, with WakaTime's catch-all "Other" always last, like "Other projects".
        entries = (public_projects(entries, public_repos) if key == "projects" else
                   [row for row in entries if row["name"] != "Other"][:5] +
                   [row for row in entries if row["name"] == "Other"])
        rows = [(row["name"], pct, f"{pct:.0f}%")
                for row in entries for pct in (float(_finite_number(row.get("percent"), 0.0)),)]
        if rows:
            y = waka_bars(body, y, key.replace("_", " ").capitalize(), rows)
    return y


def waka_bars(body, y, heading, rows):
    y += 12
    body.append(label(16, y, heading, "name"))
    palette = {"Languages": "#287fc1", "Editors": "#895cc7", "Projects": "#188576",
               "Categories": "#bc6941", "Operating systems": "#5270ba",
               "Line changes": "#a85492", "AI model line changes": "#765bc7"}
    color = palette.get(heading, "#8175d6")
    max_display = max((len(str(display)) for _, _, display in rows), default=0)
    if max_display <= 9:
        bar_x, bar_max, name_limit, val_style = 240, 145, 24, "meta"
    elif max_display <= 20:
        bar_x, bar_max, name_limit, val_style = 240, max(56, 224 - int(max_display * 7.8 + 12)), 24, "meta"
    else:
        bar_x, bar_max, name_limit, val_style = 152, 60, 16, "meta xtight"
    label_space = 464 - (bar_x + bar_max + 12)
    for name, percent, display in rows:
        y += 22
        safe_pct = float(_finite_number(percent, 0.0))
        width = max(0, min(100, safe_pct)) * bar_max / 100
        disp_text = str(display)
        fit = _fit_width(disp_text, 11.5, label_space) if val_style == "meta xtight" else None
        body.extend([label(16, y, clipped(name, name_limit)),
                     f'<rect class="track" x="{bar_x}" y="{y-10}" width="{bar_max}" height="8" rx="4"/>',
                     f'<rect fill="{color}" x="{bar_x}" y="{y-10}" width="{width:.1f}" height="8" rx="4"/>',
                     label(464, y, disp_text, val_style, "end", max_width=fit)])
    return y+24


def main():
    owner = os.environ.get("GITHUB_REPOSITORY_OWNER", "wikiepeidia")
    joined, rank, counts = profile_rank(owner)
    today = datetime.now(timezone(timedelta(hours=7))).date()
    history, repo_count, public_repos = daily_history(owner, joined, today)
    render_rank_streak(history, joined, today, rank, counts)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf8") as output:
            print(f"repo_count={repo_count}", file=output)
            print(f"joined_date={joined:%d/%m/%Y}", file=output)
    render_wakatime(public_repos)


if __name__ == "__main__":
    main()
