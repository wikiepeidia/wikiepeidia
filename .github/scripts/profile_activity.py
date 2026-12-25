"""Core GitHub rank math, shared SVG primitives, and entrypoint for the profile metrics cards.

Card rendering lives in sibling modules (re-exported here for callers and tests):
  - rank_card.py     — README Rank & Contribution Streak card + streak-copy.json
  - wakatime_card.py — CI-only WakaTime card (not bundled into the browser preview)
"""

import json
import math
import os
import re
import subprocess
import time
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, localcontext
from email.utils import parsedate_to_datetime
from html import escape
from pathlib import Path
from urllib.request import urlopen

import infinite_number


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
.bar-shine { animation-name: bar-glint; animation-duration: 3.2s; animation-timing-function: ease-in-out; animation-iteration-count: infinite }
.streak-flow { animation-name: streak-scroll; animation-duration: 4.5s; animation-timing-function: linear; animation-iteration-count: infinite }
.flame-glow { animation-name: flame-pulse; animation-duration: 2.6s; animation-timing-function: ease-in-out; animation-iteration-count: infinite }
@keyframes bar-glint { 0% { transform: translateX(-80px) } 70%, 100% { transform: translateX(340px) } }
@keyframes streak-scroll { from { transform: translateX(0) } to { transform: translateX(-245px) } }
@keyframes flame-pulse { 50% { opacity: .65 } }
@media (prefers-reduced-motion: reduce) { .bar-shine, .streak-flow, .flame-glow { animation-name: none } }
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
           f'<rect class="surface" x="0.5" y="0.5" width="479" height="{height - 1}" rx="14"/>', *body, '</svg>']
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


_SVG_NUM = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+)(?!\.\d|\w)")
_SWAP_SEP = str.maketrans({",": ".", ".": ","})


def localize_svg_numbers(svg):
    """Format visible numbers in a published README SVG with '.' thousands and ',' decimals
    (e.g. 44.755.200, ×2.801, ×1,2, ×9,72) without touching coordinates, CSS, dates, semver, or @handles."""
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


def compact_number(value, threshold=100_000_000_000):  # full digits up to 100B, then full -illion names
    return infinite_number.format_readable(value, threshold=threshold)


def profile_rank(owner):
    query = """query($login:String!) { user(login:$login) {
      createdAt followers { totalCount } pullRequests { totalCount } issues { totalCount }
      contributionsCollection { totalPullRequestReviewContributions }
    } }"""
    user = graphql_user(owner, query)
    if not user:
        raise RuntimeError(f"GitHub user {owner!r} not found.")
    commits = commit_count(owner)
    repos = gh("--paginate", "--slurp", f"users/{owner}/repos?type=owner&per_page=100")
    stars = sum(repo["stargazers_count"] for page in repos for repo in page if isinstance(repo, dict) and not repo["private"])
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


_GH_HTTP_STATUS = re.compile(r"\bHTTP\s+(\d{3})\b", re.IGNORECASE)
_GH_STATUS_LINE = re.compile(r"^HTTP/\S+\s+(\d{3})\b", re.IGNORECASE | re.MULTILINE)
_GH_HEADER_RETRY_AFTER = re.compile(r"^retry-after\s*:\s*(.+)$", re.IGNORECASE | re.MULTILINE)
_GH_RETRY_AFTER = re.compile(
    r"\bretry[- ]after[:\s]+(\d+)(?:\s*s(?:ec(?:ond)?s?)?)?\b(?!\s*(?:min|hour|hr|day))",
    re.IGNORECASE,
)
_GH_NO_RETRY_STATUSES = frozenset({400, 401, 403, 404, 405, 410, 422})


def _decode_bytes(raw):
    if not raw:
        return ""
    return raw.decode("utf8", "replace") if isinstance(raw, bytes) else str(raw)


def _split_http_headers(text, pos):
    """If text[pos:] starts with HTTP response headers, return (headers_text, body_start), else (None, pos)."""
    headers = []
    while text.startswith("HTTP/", pos):
        sep = text.find("\r\n\r\n", pos)
        sep_len = 4
        lf = text.find("\n\n", pos)
        if lf != -1 and (sep == -1 or lf < sep):
            sep, sep_len = lf, 2
        if sep == -1:
            return "\n".join([*headers, text[pos:]]), len(text)
        headers.append(text[pos:sep])
        pos = sep + sep_len
    return ("\n\n".join(headers) if headers else None), pos


def _parse_gh_output(raw, slurp=False):
    """Parse JSON from `gh api --include` output (single or multi-page) as well as plain JSON mocks."""
    text = _decode_bytes(raw)
    pos, n = 0, len(text)
    while pos < n and text[pos].isspace():
        pos += 1
    if not text.startswith("HTTP/", pos):
        return json.loads(text)
    decoder = json.JSONDecoder()
    pages = []
    while pos < n:
        _, pos = _split_http_headers(text, pos)
        while pos < n and text[pos].isspace():
            pos += 1
        if pos >= n:
            break
        page, pos = decoder.raw_decode(text, pos)
        pages.append(page)
        while pos < n and text[pos].isspace():
            pos += 1
    if slurp:
        return pages
    if not pages:
        raise ValueError("gh api returned no JSON payload.")
    return pages[0] if len(pages) == 1 else pages


def _last_http_response(text):
    """Return (headers_text, body_text) of the final HTTP response in `gh api --include` output, or ('', text)."""
    pos, n = 0, len(text)
    while pos < n and text[pos].isspace():
        pos += 1
    if not text.startswith("HTTP/", pos):
        return "", text
    decoder = json.JSONDecoder()
    last_headers, last_body = "", ""
    while pos < n:
        headers, body_start = _split_http_headers(text, pos)
        if headers is None:
            break
        last_headers = headers
        pos = body_start
        while pos < n and text[pos].isspace():
            pos += 1
        if pos >= n:
            last_body = ""
            break
        try:
            _, next_pos = decoder.raw_decode(text, pos)
        except ValueError:
            last_body = text[pos:]
            break
        last_body = text[pos:next_pos]
        pos = next_pos
        while pos < n and text[pos].isspace():
            pos += 1
    return last_headers, last_body


def _parse_retry_after_value(raw_value):
    """Parse an HTTP Retry-After header value (delta-seconds or HTTP-date) into non-negative whole seconds."""
    val = str(raw_value or "").strip()
    if not val:
        return None
    if val.isdigit():
        return int(val)
    try:
        when = parsedate_to_datetime(val)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return max(0, math.ceil((when - datetime.now(timezone.utc)).total_seconds()))


def _gh_failure_info(error):
    """Classify a `gh api` error from HTTP headers/stderr without logging private repo names or URLs."""
    output_text = _decode_bytes(error.output)
    stderr_text = _decode_bytes(error.stderr)
    last_headers, last_body = _last_http_response(output_text)

    header_statuses = _GH_STATUS_LINE.findall(last_headers)
    stderr_statuses = _GH_HTTP_STATUS.findall(stderr_text)
    status = int(header_statuses[-1]) if header_statuses else (int(stderr_statuses[-1]) if stderr_statuses else None)

    retry_after = None
    header_ra = _GH_HEADER_RETRY_AFTER.findall(last_headers)
    if header_ra:
        retry_after = _parse_retry_after_value(header_ra[-1])
    if retry_after is None:
        stderr_ra = _GH_RETRY_AFTER.search(stderr_text)
        if stderr_ra:
            retry_after = int(stderr_ra.group(1))

    diag_lower = f"{stderr_text}\n{last_body}".lower()
    if error.returncode == 4 or "gh auth login" in diag_lower:
        return status, False, None, False
    rate_limited = (
        status == 429
        or "rate limit" in diag_lower
        or "rate_limited" in diag_lower
        or (status == 403 and retry_after is not None)
    )
    # Check rate limits before generic 4xx so rate-limited 403s with a short Retry-After still wait and retry.
    if rate_limited:
        if retry_after is not None and 0 <= retry_after <= 60:
            return status, True, max(1, retry_after), True
        return status, False, None, True
    if status in _GH_NO_RETRY_STATUSES or (status is not None and 400 <= status < 500 and status != 408):
        return status, False, None, False
    if retry_after is not None:
        if retry_after > 60:
            return status, False, None, False
        return status, True, max(1, retry_after), False
    return status, True, 10, False


def gh(*args, attempts=3):
    """Run `gh api --include`; retry transient timeouts/5xx and short Retry-After delays, fail fast on auth/4xx."""
    attempts = max(1, int(attempts))
    slurp = "--slurp" in args
    # `--include` combined with `--slurp` wraps raw HTTP headers in `[...,...]`, breaking JSON;
    # instead strip `--slurp` and collect each response page cleanly after skipping its headers.
    api_args = [arg for arg in args if arg != "--slurp"]
    if "--include" not in api_args and "-i" not in api_args:
        api_args = ["--include", *api_args]
    for attempt in range(attempts):
        try:
            raw = subprocess.check_output(["gh", "api", *api_args], stderr=subprocess.PIPE)
            return _parse_gh_output(raw, slurp=slurp)
        except subprocess.CalledProcessError as error:
            status, retryable, delay, rate_limited = _gh_failure_info(error)
            reason = " ".join(part for part in (
                f"HTTP {status}" if status is not None and status != 200 else "",
                "rate limit" if rate_limited else "",
            ) if part)
            if not retryable or attempt + 1 == attempts:
                if not retryable and attempts > 1:
                    print(f"::warning::gh api failed ({reason or 'non-retryable error'}, not retrying).")
                raise
            detail = f"{reason}, " if reason else ""
            print(f"::warning::gh api failed ({detail}attempt {attempt + 1}/{attempts}); retrying in {delay}s.")
            time.sleep(delay)


def graphql_user(owner, query, *variables):
    fields = [arg for variable in variables for arg in ("-f", variable)]
    payload = gh("graphql", "-f", f"query={query}", "-f", f"login={owner}", *fields)
    return (payload.get("data") or {}).get("user") if isinstance(payload, dict) else None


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
            for i in sorted(team, key=lambda i: (i in stuck, -rank_worth(i, counts[i]))):
                needed = rank_needs([count + (i != j and more.get(j, 0)) for j, count in enumerate(counts)], i, target)
                more[i] = more[i] if needed is None else needed
            quest = {i: amount for i, amount in more.items() if amount}
            # A helper that does nearly all of it wouldn't make this another way
            if len(quest) > 1 and max(quest.values()) <= MOST_OF_ANYTHING and all(quest.get(i, 0) <= .95 * alone[i] for i in easy):
                best = max(best, quest, key=lambda option: len(option.keys() & set(stuck)))  # the first one, if they're equal
    return best


def rank_worth(index, count):
    """log10 of the points that one more of a stat brings."""
    if index < 4:
        median, weight = ((1000, 2), (50, 3), (25, 1), (2, 1))[index]  # as in rank_score
        return math.log10(weight * (1 - 2 ** (-1 / median))) - min(count, 10**300) / median * math.log10(2)
    median, weight = ((50, 4), (10, 1))[index - 4]
    return math.log10(weight * median) - math.log10(count + median) - math.log10(count + median + 1)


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
        collection = user.get("contributionsCollection") if isinstance(user, dict) else None
        if not isinstance(collection, dict):
            raise RuntimeError(f"GitHub user {owner!r} returned no contribution data for {year}.")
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


def _clean_day_count(value):
    if isinstance(value, bool):
        return 0
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError, OverflowError):
        return 0


def contribution_metrics(history, joined, today):
    """Compute contribution streak, personal-record status, 30-day heatmap stats, and rolling daily average.
    Shared by the Contribution Streak card (rank_card.py) and background Pet boost momentum (pet.py)."""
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
    # Exact 5 square levels (0=quiet, 1..4=e0..e3) + anti-cheese darkness score (peak>=4 floor).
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
        "total": total,
        "current": current,
        "longest": longest,
        "prev_longest": prior_longest,
        "record": record,
        "best_end": best_end,
        "last": last,
        "counts_30": counts_30,
        "active_30": active_30,
        "sum_30": sum_30,
        "heat_levels_30": heat_levels_30,
        "heat_darkness_30": heat_darkness_30,
        "heat_type": heat_type,
        "span": span,
        "span_sum": span_sum,
        "avg_365": avg_365,
    }


# Bind sibling renderers to this module instance's live dict so mocks, module_from_spec, and __main__ stay isolated.
import rank_card as _rank_card  # noqa: E402
_rank_card.bind_exports(globals(), (
    "ABOVE_AVERAGE", "CHASE", "CONQUEROR", "DAY_ONE_AGAIN", "FIRST_COMMIT", "HEAT_PALETTES",
    "LAST_DAYS", "MILESTONES", "NEEDLE", "NEON", "OFF", "PACE", "PRISM", "QUIET", "RAINBOW",
    "RAINBOW_BAR", "RANK_THEMES", "RECORD_RUN", "REDLINE", "SUMMIT", "TIERS", "UNKNOWN",
    "conquered", "dial", "finish_rank_card", "grade_dial", "heat_palette", "heat_style",
    "mix", "mythic", "quest_box", "rainbow", "rank_panel", "render_rank_streak",
    "streak_status", "summit_back", "summit_panel", "summit_peaks", "summit_style",
    "themed", "tier", "unknown_panel",
))

try:
    import wakatime_archive  # noqa: E402
except ImportError:  # browser preview (Pyodide) doesn't ship Neon archive code
    wakatime_archive = None

try:
    import wakatime_card as _wakatime_card  # noqa: E402
except ImportError:  # browser preview (Pyodide) doesn't ship WakaTime card rendering
    pass
else:
    _wakatime_card.bind_exports(globals(), (
        "archive_history", "cached_tokens", "duration", "public_projects",
        "render_wakatime", "spend_vnd", "summary_stats", "waka_bars", "waka_breakdown",
        "waka_data", "waka_optional", "waka_today_gauge",
    ))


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
    for card in ("metrics-activity.svg", "metrics-wakatime.svg"):
        path = Path("images", card)
        if path.exists():
            path.write_text(localize_svg_numbers(path.read_text(encoding="utf8")), encoding="utf8")


if __name__ == "__main__":
    main()
