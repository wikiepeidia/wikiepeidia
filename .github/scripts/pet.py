"""README pet: it grows from the owner's GitHub activity, and visitors feed or play with it by opening an issue
titled "pet: feed" or "pet: play". Every XP grant is scaled by the giver's github-readme-stats rank."""

import base64
import calendar
import concurrent.futures
import hashlib
import json
import math
import os
import random
import re
import subprocess
import sys
import time
import unicodedata
from decimal import Decimal
from difflib import get_close_matches
from html import escape
from pathlib import Path

import infinite_number
import profile_activity as pa

# XP past ~10^4300 is a 4,300-digit int, which Python refuses to turn into text (json.dumps) by default
if hasattr(sys, "set_int_max_str_digits"):
    sys.set_int_max_str_digits(0)

OUTPUT_REF = "refs/remotes/origin/pet-output"
STATE_PATH = Path("images/pet.json")
LINES_CACHE_PATH = Path("images/pet-lines-cache.json")
SVG_PATH = Path("images/pet.svg")
ISSUES_PATH = Path("pet-issues.json")
ISSUE_LIMIT = 100  # pet.yml lists at most this many open issues
REPLIES_PATH = Path("pet-replies.json")
# Base XP is rolled like a simulator game: each visit and each unit of activity pays a random amount in a range.
# Every roll is at least 1 and the ranges sit on the old fixed amounts (the *_XP values, used for the stats
# multiplier), so levels grow at about the old pace; a commit (1-2) pays a little more than its old 1.
VISIT_ROLL = {"feed": (5, 15), "play": (1, 9)}
# Per unit of each rank input, in profile_activity's counts order (commits, PRs, issues, reviews, stars, followers)
ACTIVITY_ROLL = ((1, 2), (1, 9), (1, 5), (1, 5), (1, 19), (1, 39))
VISIT_XP = {action: (lo + hi) // 2 for action, (lo, hi) in VISIT_ROLL.items()}
ACTIVITY_XP = tuple((lo + hi) // 2 for lo, hi in ACTIVITY_ROLL)
ROLLS = 1000  # dice rolled per input per check; units past that pay the average
# A bug grows into a feature, then legacy code, then something cosmology has opinions about. Stages sit close
# together up to ~10^21, the range real people reach: an estimate of top accounts' own activity puts torvalds
# near level 2 Million, antfu near 8 Billion and the top S ranks in the Trillions, and a famous visitor's feed
# can add a few more digits. Past that it's cosmology.
_STAGES = json.loads(Path(__file__).with_name("pet-stages.json").read_text(encoding="utf8"))["stages"]
STAGES = [(int(Decimal(s["level"])), s["emoji"], s["name"]) for s in _STAGES]
LOOKS = {s["name"]: (s["colour"], tuple(s["moods"])) for s in _STAGES}  # bar colour, then full, content, hungry, starving
ICONS = {s["name"]: s["icon"] for s in _STAGES if "icon" in s}
# Hours since the last feed: under 6 is full, under 24 content, under 72 hungry, after that starving
HUNGER = [6, 24, 72, math.inf]
# Rotated so a run of visits doesn't read like a form letter
SOUNDS = {"feed": ["🍖 Nom nom", "🍕 Chomp", "🍪 Crunch", "🍜 Slurp", "🧁 Gulp"],
          "play": ["🎾 Boing", "🪀 Wheee", "🧶 Pounce", "🛝 Zoom", "🫧 Bloop"]}
RECENT = 10
# Anything after "pet:" gets an answer (the workflow labels every such issue); read_command works out what it meant
COMMAND = re.compile(r"(?i)^\s*pet\s*[:：]\s*(.*)")  # "：" is what CJK keyboards type
# The emoji the replies use for each action and a few more, so "pet: 🍕" feeds and "pet: ⚽" plays
EMOJI_ACTIONS = {sound.split()[0]: action for action, sounds in SOUNDS.items() for sound in sounds}
EMOJI_ACTIONS |= dict.fromkeys("🍗🥩🍔🦴🥕🍎", "feed") | dict.fromkeys("⚽🏀🥏🪁🎮", "play")
ALIASES = {"food": "feed", "eat": "feed", "snack": "feed", "treat": "feed", "nom": "feed",
           "fetch": "play", "ball": "play", "toy": "play", "choi": "play"}  # chơi: play in Vietnamese
NEGATIONS = {"no", "not", "dont", "don", "never", "stop", "nope", "cannot", "cant", "wont", "doesnt", "didnt", "isnt",
             "shouldnt", "wouldnt", "couldnt"}
# can't splits into "can t"; không/đừng (not/don't) negate before the verb, but "chơi không?" only asks
FEED_VI = r"\bcho (?:\w+ ){0,2}an\b"  # cho ăn, cho nó ăn, cho con mèo ăn: feed in Vietnamese ("an" alone is English)
NEGATED = re.compile(r"n t\b|\b(?:khong|đung)\b.*(?:" + FEED_VI + r"|\b(?:" + "|".join([*VISIT_XP, *ALIASES]) + r")\b)")
WORD = r"[^\W_\u02bc\u115f\u1160\u3164\uffa0]+"  # letters and digits, minus ʼ (a letter to Unicode) and the invisible Hangul fillers
CONFUSED = ("🤔 The pet tilts its head.", "🙃 The pet sniffs your issue, sneezes, and waits.",
            "😹 The pet laughed so hard it forgot what it was doing.", "🦗 *cricket noises*")
FULL_BUDGET, QUICK_BUDGET = 120, 240  # seconds of visitor lookups per run; the job allows 10 minutes
LINES_BUDGET = 90  # seconds of GraphQL all-repo/all-branch code-line scanning per run
LINES_STOP_AFTER = 20  # consecutive known commits before stopping incremental branch history walk
PUSH_PERMISSIONS = frozenset({"ADMIN", "MAINTAIN", "WRITE"})
LINES_ONE = 1_000_000  # +1× XP multiplier per 1,000,000 lines changed (additions + deletions), uncapped
DAY = 86400
DECAY_MAX = 10  # -0.1 off the XP multiplier per idle UTC day (×1.0 down to ×0.0), +0.1 per active UTC day (×1.1+ boost, uncapped)
BOOST_MILESTONES = (
    (10**7 - DECAY_MAX, "boost-6"),  # ×1 Million+ (Quadrillion, Centillion, Millillion, ∞)
    (990, "boost-5"),                # ×100.0 – ×999,999.9
    (90, "boost-4"),                 # ×10.0 – ×99.9
    (40, "boost-3"),                 # ×5.0 – ×9.9
    (10, "boost-2"),                 # ×2.0 – ×4.9
    (1, "boost-1"),                  # ×1.1 – ×1.9
)
NEW_PET = {"xp": 0, "feeds": 0, "plays": 0, "last_fed": None, "recent": [], "decay": 0, "active_day": None, "lines": [0, 0]}
# The higher the pet's level, the fancier its XP bar: the level each effect unlocks at
BAR_FX = {"gradient": 3, "gloss": 10, "shimmer": 100, "glow": 10**4, "pulse": 10**7, "rainbow": 10**12}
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
.head { font-weight: 700; font-size: 14px }
.muted { fill: #59636e; font-size: 13px }
.owner { fill: #0969da; font-weight: 600 }
.who { font-size: 12px }
.pet { font-size: 64px }
.pet-grade { font-size: 28px }
.pet-star { font-size: 18px; fill: #f59e0b }
.track { fill: #d1d9e0 }
.decay-strip, .lines-strip, .tile { fill: #f6f8fa; stroke: #d1d9e0 }
.decay-ok { fill: #1a7f37 }
.decay-warn { fill: #8a5700 }
.decay-bad { fill: #cf222e }
.boost-1 { fill: #0550ae }
.boost-2 { fill: #6639ba }
.boost-3 { fill: #a40e68 }
.boost-4 { fill: #9a3412 }
.boost-5 { fill: #0f766e }
.boost-6 { fill: #4338ca }
.decay-status, .lines-status { font-weight: 600; font-size: 14px; font-variant-numeric: tabular-nums }
.lines-accent { fill: #0f766e }
.lines-diff, .lines-total { font-size: 12px; font-variant-numeric: tabular-nums }
.diff-add { fill: #1a7f37 }
.diff-del { fill: #cf222e }
.key { fill: #59636e; font-size: 11px }
.value { font-weight: 600; font-size: 16px }
.spark { font-size: 12px }
.move { animation: 3s linear infinite }
.rain { animation-name: rain; animation-duration: 6s }
.shine { animation-name: sweep; animation-timing-function: ease-in-out }
.spark { animation-name: twinkle; animation-duration: 1.6s }
.pulse { animation-name: twinkle; animation-duration: 2.4s; animation-timing-function: ease-in-out }
@keyframes rain { to { transform: translateX(-300px) } }
@keyframes sweep { 70%, 100% { transform: translateX(420px) } }
@keyframes twinkle { 50% { opacity: .15 } }
@media (prefers-reduced-motion: reduce) { .move { animation: none } }
@media (prefers-color-scheme: dark) {
  text { fill: #e6edf3 }
  .surface { fill: #0d1117; stroke: #30363d }
  .muted { fill: #9198a1 }
  .owner { fill: #4493f8 }
  .track { fill: #30363d }
  .decay-strip, .lines-strip, .tile { fill: #161b22; stroke: #30363d }
  .decay-ok { fill: #3fb950 }
  .decay-warn { fill: #e3b341 }
  .decay-bad { fill: #ff7b72 }
  .boost-1 { fill: #58a6ff }
  .boost-2 { fill: #bc8cff }
  .boost-3 { fill: #ff7eb6 }
  .boost-4 { fill: #fbbf24 }
  .boost-5 { fill: #2dd4bf }
  .boost-6 { fill: #67e8f9 }
  .lines-accent { fill: #2dd4bf }
  .diff-add { fill: #3fb950 }
  .diff-del { fill: #ff7b72 }
  .key { fill: #9198a1 }
}
"""


def number(value):
    return infinite_number.format_readable(value, threshold=1_000_000)


def clean(counts):
    """Counts as non-negative ints; anything missing or odd from the API counts as 0."""
    out = []
    for count in counts:
        try:
            out.append(max(0, int(count or 0)))
        except (TypeError, ValueError, OverflowError):  # OverflowError: Infinity
            out.append(0)
    return out


def rank_multiplier(score):
    """(100 / top%)^8: 1x at C, ~10x at B-, 256x at B+, 65,536x at A, 10^16x at S. Harder ranks pay far more."""
    top = min(max(Decimal(str(score)), Decimal("1e-300")), Decimal(100))
    return (Decimal(100) / top) ** 8


def stats_multiplier(counts):
    """log10(10 + XP-weighted stats): 1 with no activity, +1 for every 10x more. The rank formula flattens out
    (10,000 and 100,000 commits score almost the same), so this keeps two people of one rank apart."""
    units = sum(count * xp for count, xp in zip(clean(counts), ACTIVITY_XP))
    if units.bit_length() > 3000:  # past ~10^900 Decimal would overflow (at 10^999,999) or crawl; ~log is plenty
        return Decimal(units.bit_length()) * Decimal(2).log10()
    return (Decimal(10) + units).log10()


def multiplier(score, counts=()):
    return rank_multiplier(score) * stats_multiplier(counts)


def roll(lo, hi, n=1):
    """XP for n units, each a random int in lo..hi (like math.random(lo, hi)).
    shortcut: past ROLLS units the rest pay the average, which a sum of that many rolls is anyway; fine unless
    someone wants the exact distribution of a first check over 10^6 commits."""
    rolled = min(n, ROLLS)
    return sum(random.randint(lo, hi) for _ in range(rolled)) + (n - rolled) * (lo + hi) // 2


BONUS_ONE = 10**10


def level_bonus(lv):
    """The level's XP bonus, in 1/10^10ths: 1 + lv/1,000 + lv²/10^10. ×1.429 at level 429, ×2 at 1,000,
    ×1,101 at a million, ×101 Million at a billion, so XP keeps pace with ever-wider levels. Ints, so it stays
    exact at astronomic levels where Decimal would overflow."""
    return BONUS_ONE + 10**7 * lv + lv * lv


def bonus_text(lv):
    """The bonus with just enough decimals that one more level always shows a bigger number (it grows by at
    least 0.001 a level). Past ×10^12 it takes a readable name, like the level itself does."""
    bonus = level_bonus(lv)
    if bonus >= 10**12 * BONUS_ONE:
        return f"×{number(bonus // BONUS_ONE)}"
    step, places = level_bonus(lv + 1) - bonus, 0
    while places < 3 and step * 10**places < BONUS_ONE:  # a level adds at least 0.001, so 3 is always enough
        places += 1
    whole, part = divmod((bonus * 10**places + BONUS_ONE // 2) // BONUS_ONE, 10**places)
    return f"×{whole:,}" + (f".{part:0{places}d}" if places else "")


def times(mult):
    # 999.95 and up would print as "1000.0": switch at the rounding point, so it reads "×1,000" like 1,000 does
    return f"×{mult:.1f}" if mult < Decimal("999.95") else f"×{number(max(mult, 1000))}"


def level(xp):
    return math.isqrt(xp // 10)  # 10 XP is level 1, 40 is 2, 90 is 3...


def stage(lv):
    return [s for s in STAGES if s[0] <= lv][-1][1:]


def hunger(state, now):
    """0 full, 1 content, 2 hungry, 3 starving; None if it has never been fed."""
    if state["last_fed"] is None:
        return None
    hours = (now - state["last_fed"]) / 3600
    return next(i for i, limit in enumerate(HUNGER) if hours < limit)


def mood(state, now):
    tier = hunger(state, now)
    return "Waiting for its first snack" if tier is None else LOOKS[stage(level(state["xp"]))[1]][1][tier]


def utc_day(now):
    """UTC day index (epoch days) for a timestamp; handles negative and float timestamps safely."""
    return int(math.floor(now)) // DAY


def _clean_decay(value):
    if isinstance(value, bool):
        return 0
    try:
        return min(DECAY_MAX, int(value or 0))
    except (TypeError, ValueError, OverflowError):
        return 0


def _clean_day(value):
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return None


def current_decay(state, now=None):
    """Activity offset in tenths of a multiplier: 10 is dormant (×0.0), 0 is full XP (×1.0), negative is Pet Boost (×1.1+).
    Every completed UTC day after `active_day` with no activity adds 1 step (-0.1)."""
    base = _clean_decay(state.get("decay"))
    last = _clean_day(state.get("active_day"))
    if last is None or now is None:
        return base
    try:
        today = utc_day(now)
    except (TypeError, ValueError, OverflowError):
        return base
    return min(DECAY_MAX, base + max(0, today - last - 1))


def decay_text(decay_pct):
    """Exact activity multiplier text: ×0.0..×1.0 (decay) and ×1.1+ (boost), stepping by 0.1 per UTC day."""
    factor = DECAY_MAX - _clean_decay(decay_pct)
    whole, frac = divmod(factor, DECAY_MAX)
    if whole >= 1_000_000:
        return f"×{number(whole)}"
    return f"×{whole:,}.{frac}"


def record_activity(state, now):
    """Settle completed idle days up to `now`, then step +0.1 (recovering decay and continuing into Pet Boost ×1.1+,
    at most once per UTC day). A brand-new pet's first active day establishes the ×1.0 baseline.
    Returns (decay_before, decay_after)."""
    before = current_decay(state, now)
    if now is None:
        return before, before
    try:
        today = utc_day(now)
    except (TypeError, ValueError, OverflowError):
        return before, before
    last = _clean_day(state.get("active_day"))
    if last is not None and today <= last:
        return before, before
    after = 0 if last is None and before == 0 else before - 1
    state["decay"] = after
    state["active_day"] = today
    return before, after


def _clean_lines(value):
    """Sanitize [added, removed] line counts as non-negative arbitrary-precision ints."""
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return [0, 0]
    out = []
    for part in value:
        if isinstance(part, bool):
            out.append(0)
            continue
        try:
            out.append(max(0, int(part or 0)))
        except (TypeError, ValueError, OverflowError):
            out.append(0)
    return out


def lines_total(lines):
    """Total lines changed (additions + deletions)."""
    added, removed = _clean_lines(lines)
    return added + removed


def lines_bonus_num(lines):
    """Code-lines multiplier numerator in 1/LINES_ONE units: 1 + (added + removed) / 1,000,000.
    Exact integer arithmetic so quadrillion/Millillion line totals never overflow."""
    return LINES_ONE + lines_total(lines)


def lines_bonus_text(lines):
    """Exact code-lines bonus text: ×1.000 at 0 lines, ×2.000 at 1M, ×9.700 at 8.7M, readable names past ×1M."""
    num = lines_bonus_num(lines)
    if num >= 1_000_000 * LINES_ONE:
        return f"×{number(num // LINES_ONE)}"
    places = 3 if num < 10 * LINES_ONE else 2 if num < 1_000 * LINES_ONE else 0
    scale = 10 ** places
    whole, part = divmod((num * scale + LINES_ONE // 2) // LINES_ONE, scale)
    if whole >= 1_000_000:
        return f"×{number(whole)}"
    if whole >= 10 and places == 3:
        return f"×{whole:,}.00"
    if whole >= 1_000 and places == 2:
        return f"×{whole:,}"
    return f"×{whole:,}" + (f".{part:0{places}d}" if places else "")


def _cache_hash(text):
    """80-bit privacy-safe digest so private repo/branch names and commit SHAs never leak into pet-output."""
    return hashlib.sha256(text.encode("utf8")).hexdigest()[:20]


VIEWER_REPOS_QUERY = """query($cursor:String) { viewer {
  login id
  repositories(first:100, after:$cursor, affiliations:[OWNER, COLLABORATOR, ORGANIZATION_MEMBER]) {
    pageInfo { hasNextPage endCursor }
    nodes {
      nameWithOwner viewerPermission stargazerCount
      refs(refPrefix:"refs/heads/", first:100) {
        pageInfo { hasNextPage endCursor }
        nodes { name target { ... on Commit { oid } } }
      }
    }
  }
} }"""

VIEWER_ORGS_QUERY = """query($cursor:String) { viewer {
  organizations(first:20, after:$cursor) {
    pageInfo { hasNextPage endCursor }
    nodes {
      repositories(first:50) {
        nodes {
          nameWithOwner viewerPermission stargazerCount
          refs(refPrefix:"refs/heads/", first:100) {
            pageInfo { hasNextPage endCursor }
            nodes { name target { ... on Commit { oid } } }
          }
        }
      }
    }
  }
} }"""

REPO_REFS_QUERY = """query($owner:String!, $name:String!, $after:String) {
  repository(owner:$owner, name:$name) {
    refs(refPrefix:"refs/heads/", first:100, after:$after) {
      pageInfo { hasNextPage endCursor }
      nodes { name target { ... on Commit { oid } } }
    }
  }
}"""

BRANCH_HISTORY_QUERY = """query($owner:String!, $name:String!, $oid:GitObjectID!, $author:ID!, $after:String) {
  repository(owner:$owner, name:$name) {
    object(oid:$oid) {
      ... on Commit {
        history(first:100, after:$after, author:{id:$author}) {
          pageInfo { hasNextPage endCursor }
          nodes { oid additions deletions }
        }
      }
    }
  }
}"""


def fetch_code_lines(login, cache=None, *, graphql=None, clock=time.monotonic, budget=LINES_BUDGET):
    """Count total lines added & removed by `login` across every push-accessible repo (public, private, collaborator,
    org) and every branch, deduplicating commits by OID and caching privacy-safe SHA-256 hashes incrementally.
    Returns ([added, removed], updated_cache), or None if the token cannot read `login`'s viewer inventory."""
    started = clock()
    run_gql = graphql or (lambda query, *variables: pa.gh(
        "graphql", "-f", f"query={query}", *(arg for var in variables for arg in ("-f", var)), attempts=2
    )["data"])
    try:
        repos_by_name = {}
        vid, after, cursors = None, None, set()
        while True:
            data = run_gql(VIEWER_REPOS_QUERY, *([f"cursor={after}"] if after else []))
            viewer = (data or {}).get("viewer") or {}
            v_login = viewer.get("login") or ""
            if v_login.lower() != login.lower() or not viewer.get("id"):
                print(f"::warning::Skipping all-repo code-lines scan: token viewer '{v_login}' != '{login}'.")
                return None
            vid = viewer["id"]
            conn = viewer.get("repositories") or {}
            for repo in conn.get("nodes") or ():
                if repo and repo.get("viewerPermission") in PUSH_PERMISSIONS:
                    repos_by_name.setdefault(repo["nameWithOwner"], repo)
            page_info = conn.get("pageInfo") or {}
            if not page_info.get("hasNextPage"):
                break
            after = page_info.get("endCursor")
            if not after or after in cursors or clock() - started >= budget:
                break
            cursors.add(after)
        # Also sweep organization repositories separately to stay well below GitHub's 500k GraphQL node cap.
        org_after, org_cursors = None, set()
        while clock() - started < budget:
            org_data = run_gql(VIEWER_ORGS_QUERY, *([f"cursor={org_after}"] if org_after else []))
            org_conn = ((org_data or {}).get("viewer") or {}).get("organizations") or {}
            for org in org_conn.get("nodes") or ():
                for repo in ((org or {}).get("repositories") or {}).get("nodes") or ():
                    if repo and repo.get("viewerPermission") in PUSH_PERMISSIONS:
                        repos_by_name.setdefault(repo["nameWithOwner"], repo)
            org_info = org_conn.get("pageInfo") or {}
            if not org_info.get("hasNextPage"):
                break
            org_after = org_info.get("endCursor")
            if not org_after or org_after in org_cursors:
                break
            org_cursors.add(org_after)
    except Exception as error:
        print(f"::warning::Couldn't list @{login}'s repositories for code lines ({type(error).__name__}).")
        return None

    fresh = isinstance(cache, dict) and cache.get("version") == 1 and (cache.get("owner") or "").lower() == login.lower()
    added, removed = _clean_lines([cache.get("added", 0), cache.get("removed", 0)]) if fresh else [0, 0]
    known_tips = dict(cache.get("tips") or {}) if fresh else {}
    seen_hashes = set(cache.get("oids") or ()) if fresh else set()

    def scan_repo(repo):
        if clock() - started >= budget:
            return {}, {}
        full_name = repo["nameWithOwner"]
        r_owner, r_name = full_name.split("/", 1)
        refs_conn = repo.get("refs") or {}
        branches = list(refs_conn.get("nodes") or ())
        ref_info = refs_conn.get("pageInfo") or {}
        ref_after, ref_cursors = ref_info.get("endCursor") if ref_info.get("hasNextPage") else None, set()
        while ref_after and ref_after not in ref_cursors and clock() - started < budget:
            ref_cursors.add(ref_after)
            try:
                more = (run_gql(REPO_REFS_QUERY, f"owner={r_owner}", f"name={r_name}", f"after={ref_after}")
                        .get("repository") or {}).get("refs") or {}
            except Exception as error:
                print(f"::warning::Couldn't list extra branches for a repository ({type(error).__name__}).")
                break
            branches.extend(more.get("nodes") or ())
            more_info = more.get("pageInfo") or {}
            ref_after = more_info.get("endCursor") if more_info.get("hasNextPage") else None

        # Group changed branches by tip OID so identical tips are scanned once.
        by_tip = {}
        for ref in branches:
            if not ref:
                continue
            tip_oid = (ref.get("target") or {}).get("oid")
            if not tip_oid:
                continue
            branch_key = _cache_hash(f"{login.lower()}:{full_name}:{ref.get('name', '')}")
            tip_hash = _cache_hash(tip_oid)
            if known_tips.get(branch_key) == tip_hash:
                continue
            by_tip.setdefault(tip_oid, []).append((branch_key, tip_hash))

        found_oids, completed_tips = {}, {}
        for tip_oid, branch_entries in by_tip.items():
            if clock() - started >= budget:
                break
            after_c, c_cursors, consecutive, finished = None, set(), 0, True
            while True:
                if clock() - started >= budget:
                    finished = False
                    break
                vars_c = [f"owner={r_owner}", f"name={r_name}", f"oid={tip_oid}", f"author={vid}"]
                if after_c:
                    vars_c.append(f"after={after_c}")
                try:
                    obj = (run_gql(BRANCH_HISTORY_QUERY, *vars_c).get("repository") or {}).get("object") or {}
                except Exception as error:
                    print(f"::warning::Couldn't read commit history for a branch ({type(error).__name__}).")
                    finished = False
                    break
                hist = obj.get("history")
                if not hist:
                    break
                for commit in hist.get("nodes") or ():
                    if not commit or not commit.get("oid"):
                        continue
                    oid_h = _cache_hash(commit["oid"])
                    if oid_h in seen_hashes or oid_h in found_oids:
                        consecutive += 1
                        if consecutive >= LINES_STOP_AFTER:
                            break
                        continue
                    consecutive = 0
                    c_add, c_del = _clean_lines([commit.get("additions", 0), commit.get("deletions", 0)])
                    found_oids[oid_h] = (c_add, c_del)
                if consecutive >= LINES_STOP_AFTER:
                    break
                p_info = hist.get("pageInfo") or {}
                if not p_info.get("hasNextPage"):
                    break
                after_c = p_info.get("endCursor")
                if not after_c or after_c in c_cursors:
                    finished = False
                    break
                c_cursors.add(after_c)
            if finished:
                for branch_key, tip_hash in branch_entries:
                    completed_tips[branch_key] = tip_hash
        return found_oids, completed_tips

    repos = list(repos_by_name.values())
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, max(1, len(repos)))) as pool:
        for found_oids, completed_tips in pool.map(scan_repo, repos):
            for oid_h, (c_add, c_del) in found_oids.items():
                if oid_h not in seen_hashes:
                    seen_hashes.add(oid_h)
                    added += c_add
                    removed += c_del
            known_tips.update(completed_tips)

    total_stars = sum(max(0, int(r.get("stargazerCount") or 0)) for r in repos)
    updated = {
        "version": 1,
        "owner": login.lower(),
        "added": added,
        "removed": removed,
        "stars": total_stars,
        "tips": known_tips,
        "oids": sorted(seen_hashes),
    }
    return [added, removed], updated


# One GraphQL call: commits and reviews from the last year only, stars from the top 100 repos. An estimate.
QUICK_QUERY = """query($login:String!) { user(login:$login) {
  followers { totalCount } pullRequests { totalCount } issues { totalCount }
  contributionsCollection { totalCommitContributions totalPullRequestReviewContributions }
  repositories(ownerAffiliations: OWNER, privacy: PUBLIC, first: 100, orderBy: {field: STARGAZERS, direction: DESC}) {
    nodes { stargazerCount } } } }"""


# The rank formula's commit median is 1000 for all-time commits and 250 for one year's (github-stats-extended
# without include_all_commits), so a year of commits counts 4x in the all-time formula.
YEAR_COMMITS_SCALE = 4


def quick_counts(login):
    user = pa.graphql_user(login, QUICK_QUERY)
    year = user["contributionsCollection"]
    return (year["totalCommitContributions"], user["pullRequests"]["totalCount"], user["issues"]["totalCount"],
            year["totalPullRequestReviewContributions"],
            sum(repo["stargazerCount"] for repo in user["repositories"]["nodes"]), user["followers"]["totalCount"])


def fetch_stats(login, full=True):
    """(rank, top %, counts, how) the way the README rank card works them out. Falls back to a one-call estimate,
    then to None (base XP): a missing user, a rate limit or an outage must not lose anyone's feed.
    The counts stay as measured (they're activity for XP); only the grade scales an estimate's year of commits."""
    reads = (("full", lambda: pa.profile_rank(login)[2], 1), ("estimate", lambda: quick_counts(login), YEAR_COMMITS_SCALE))
    for how, read, scale in reads if full else reads[1:]:
        try:
            counts = clean(read())
        except Exception as error:
            print(f"::warning::Couldn't read @{login}'s GitHub stats ({how}: {type(error).__name__}).")
            continue
        graded = (scale * counts[0], *counts[1:])
        return pa.readme_rank(*graded), pa.rank_score(*graded), counts, how
    return None


REVIEWS = 3  # index of reviews in the counts: GitHub only reports the past year's, a rolling window
SINCE_QUERY = """query($login:String!, $from:DateTime!, $to:DateTime!, $after:String) { user(login:$login) {
  contributionsCollection(from: $from, to: $to) {
    contributionCalendar { weeks { contributionDays { date contributionCount } } }
    pullRequestReviewContributions(first: 100, after: $after) {
      pageInfo { hasNextPage endCursor }
      nodes { occurredAt }
    }
  } } }"""


STAMP = "%Y-%m-%dT%H:%M:%SZ"


def stamp_time(iso):
    """Seconds since the epoch for a saved checkpoint; a garbled one counts as ancient."""
    try:
        return calendar.timegm(time.strptime(iso, STAMP))
    except (TypeError, ValueError):
        return -math.inf


def _calendar_days(calendar_data, start_day, end_day):
    out = set()
    for week in (calendar_data or {}).get("weeks") or ():
        for entry in week.get("contributionDays") or ():
            if (entry.get("contributionCount") or 0) > 0:
                try:
                    day = calendar.timegm(time.strptime(entry["date"], "%Y-%m-%d")) // DAY
                except (KeyError, TypeError, ValueError):
                    continue
                if start_day <= day <= end_day:
                    out.add(day)
    return out


def reviews_since(login, iso, until, *, by_day=None, active_days=None):
    """Reviews strictly inside the half-open (iso, until] window, or None if GitHub won't say.
    GitHub's contributionsCollection ignores time-of-day and expands both endpoints to whole UTC days,
    so filtering each node's exact occurredAt prevents frequent runs from double-counting the same day's
    reviews or leaking yesterday's reviews across midnight into Pet Decay. When `active_days` is given,
    also records UTC days in [iso, until] that had calendar contributions so pre-midnight commits are
    credited to their real UTC day."""
    start, end = stamp_time(iso), stamp_time(until)
    if start == -math.inf or end == -math.inf:
        return None
    if end <= start:
        return 0
    try:
        days, cal_days, cursors, after = {}, set(), set(), None
        while True:
            variables = [f"from={iso}", f"to={until}"] + ([f"after={after}"] if after else [])
            coll = pa.graphql_user(login, SINCE_QUERY, *variables)["contributionsCollection"]
            if after is None and active_days is not None:
                cal_days = _calendar_days(coll.get("contributionCalendar"), utc_day(start), utc_day(end))
            conn = coll["pullRequestReviewContributions"]
            for node in conn["nodes"]:
                stamp = stamp_time(node.get("occurredAt")) if node else -math.inf
                if start < stamp <= end:
                    day = utc_day(stamp)
                    days[day] = days.get(day, 0) + 1
            page_info = conn["pageInfo"]
            if page_info["hasNextPage"] is False:
                if by_day is not None:
                    by_day.update(days)  # only publish a complete window
                if active_days is not None:
                    active_days.update(cal_days)
                return sum(days.values())
            after = page_info.get("endCursor")
            if not after or after in cursors:
                return None
            cursors.add(after)
    except Exception as error:
        print(f"::warning::Couldn't count @{login}'s new reviews ({type(error).__name__}).")
        return None


def grow(state, counts, score, new_reviews=None, now=None):
    """XP for the owner's activity since the last check. Only counts above their best so far pay, so
    unstarring and restarring a repo farms nothing. The first check pays for all past activity.
    Reviews are a rolling year, so new ones can replace old ones without the total moving: when the caller
    knows how many were made since the last check (new_reviews), those pay instead."""
    seen = state.get("seen") or [0] * len(ACTIVITY_XP)
    deltas = [max(0, current - best) for current, best in zip(counts, seen)]
    if new_reviews is not None and state.get("seen"):
        deltas[REVIEWS] = max(0, new_reviews)
    units = sum(roll(lo, hi, delta) for delta, (lo, hi) in zip(deltas, ACTIVITY_ROLL))
    state["seen"] = [max(current, best) for current, best in zip(counts, seen)]
    if units == 0:
        return 0
    decay_before, _ = record_activity(state, now)
    gained = gain(units, multiplier(score, state["seen"]), level(state["xp"]), decay_before, state.get("lines"))
    state["xp"] += gained
    return gained


def read_command(text):
    """What a visitor meant after "pet:", as (action, words). action is "feed", "play" or None (a no, with no XP).
    words is the typo it was read from ("fed" for feed), or for a no, the words to quote back: letters and digits
    only, so nothing from a title can ping anyone or break the reply's Markdown."""
    text = text[:80]
    shown = re.findall(WORD, unicodedata.normalize("NFKC", text).casefold())[:5]
    plain = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).casefold()
    words = re.findall(WORD, plain)[:5]
    quoted = " ".join(shown)[:30].strip()
    # "pet: don't feed": take them at their word. The accents stay on for this check, so nó (it) is not "no"
    if NEGATIONS & set(shown) or NEGATED.search(" ".join(words)):
        return None, quoted
    if re.search(FEED_VI, " ".join(words)):
        return "feed", ""
    exact = next((ALIASES.get(word, word) for word in words if ALIASES.get(word, word) in VISIT_XP), None)
    if exact:
        return exact, ""
    found = [(text.find(sign), action) for sign, action in EMOJI_ACTIONS.items() if sign in text]
    if found:
        return min(found)[1], ""  # the first emoji in the title, like the first word
    if words:
        # A typo of the first word, starting with the right letter: "fed", "plya", "FEEEEED", "f33d"; not "need"
        squeezed = re.sub(r"(.)\1{2,}", r"\1\1", words[0]).translate(str.maketrans("0134", "olea"))
        close = get_close_matches(squeezed, [action for action in VISIT_XP if action[0] == squeezed[0]], n=1, cutoff=0.7)
        if close:
            return close[0], words[0][:20]
    return None, quoted


def gain(base, mult, lv, decay_pct=0, lines=None):
    """XP one visit pays: roll × visitor multiplier × pet level bonus × decay/boost × code-lines bonus."""
    factor = DECAY_MAX - _clean_decay(decay_pct)
    if factor == 0 or base <= 0:
        return 0
    return max(1, int(base * mult) * level_bonus(lv) * factor * lines_bonus_num(lines)
               // (BONUS_ONE * DECAY_MAX * LINES_ONE))


def board(rank, score, counts, xp, decay_pct=0, lines=None):
    """What the rank page lists next to the cards, as text: for anyone it looks up, and for the owner from pet.json,
    so the page opens filled in without spending one of the visitor's lookups."""
    mult, lv, decay_pct, clean_lines = multiplier(score, counts), level(xp), _clean_decay(decay_pct), _clean_lines(lines)
    pays = {action: " to ".join(f"+{number(gain(base, mult, lv, decay_pct, clean_lines))}" for base in rolls) + " XP"
            for action, rolls in VISIT_ROLL.items()}
    return {"rank": rank, "tier": pa.tier(rank, counts), "multiplier": times(mult), "rank_part": times(rank_multiplier(score)),
            "stats_part": times(stats_multiplier(counts)), "decay": decay_text(decay_pct),
            "lines_bonus": lines_bonus_text(clean_lines),
            "counts": [f"{count:,}" for count in counts], **pays}


def apply(state, user, action, now, stats=None):
    """Update the pet for one issue and return the reply to post on it."""
    if action not in VISIT_XP:
        said = f"not `pet: {action}`" if action else "and your title had nothing it knows after `pet:`"
        return (f"{CONFUSED[sum(map(ord, action)) % len(CONFUSED)]} It only understands `pet: feed` and "
                f"`pet: play`, {said}. No XP this time: open a new issue to try again.")
    mult = multiplier(stats[1], stats[2]) if stats else 1
    lo, hi = VISIT_ROLL[action]
    base = roll(lo, hi)
    before = level(state["xp"])
    decay_before, decay_after = record_activity(state, now)
    gained = gain(base, mult, before, decay_before, state.get("lines"))
    state["xp"] += gained
    state[action + "s"] += 1
    if action == "feed":
        state["last_fed"] = now
    state["recent"] = ([[user, action, now, stats[0] if stats else None]] + state["recent"])[:RECENT]
    lv = level(state["xp"])
    emoji, name = stage(lv)
    sounds = SOUNDS[action]
    luck = " 🎰 Max roll!" if base == hi else " 🥲 Min roll." if base == lo else ""
    reply = (f"{sounds[(state[action + 's'] - 1) % len(sounds)]}! +{number(gained)} XP. "
             f"🎲 You rolled {base} base XP ({lo}–{hi} for a {action}).{luck} ")
    reply += (f"Your GitHub rank {stats[0]} (top {stats[1]:.2f}%) and your contributions give a {times(mult)} "
              f"multiplier: {times(rank_multiplier(stats[1]))} for the rank, {times(stats_multiplier(stats[2]))} "
              f"for the contributions{', estimated from a quick lookup' if stats[3:] == ('estimate',) else ''}."
              if stats else "I couldn't read your GitHub stats, so you gave just the roll (×1.0).")
    reply += f" The pet's level {number(before)} bonus adds {bonus_text(before)} on top."
    if decay_before == DECAY_MAX:
        reply += (f" 💤 The pet was dormant after {DECAY_MAX} idle days ({decay_text(decay_before)} decay), "
                  f"so this visit paid 0 XP — but you reopened it at {decay_text(decay_after)} (+0.1 per active day back to ×1.0)!")
    elif decay_before > 0 and decay_after < decay_before:
        reply += f" ⏳ Activity decay scaled this to {decay_text(decay_before)}, and your visit restored +0.1 to {decay_text(decay_after)}."
    elif decay_before > 0:
        reply += f" ⏳ Activity decay scaled this to {decay_text(decay_before)} (already recovered +0.1 today)."
    elif decay_before == 0 and decay_after < 0:
        reply += f" ⚡ Daily streak boost activated! Next active day starts at {decay_text(decay_after)} (+0.1 per active day)."
    elif decay_before < 0 and decay_after < decay_before:
        reply += f" ⚡ Pet boost scaled this to {decay_text(decay_before)}, and your visit raised it +0.1 to {decay_text(decay_after)}!"
    elif decay_before < 0:
        reply += f" ⚡ Pet boost scaled this to {decay_text(decay_before)} (already boosted +0.1 today)."
    total_lines = lines_total(state.get("lines"))
    if total_lines > 0:
        reply += f" 📝 Code lines ({number(total_lines)} changed) add {lines_bonus_text(state.get('lines'))} on top."
    reply += f" The pet is now level {number(lv)} {emoji} {name}."
    if lv > before:
        reply += " ⬆️ LEVEL UP!"
    if stage(before) != (emoji, name):
        reply += f" New evolution: {name}!"
    return reply + " The card on the profile updates in a minute."


def line(x, y, text, cls="", width=490, px=13, lead="", lead_cls=""):
    """One line of text, squeezed only if it won't fit; `lead` goes in front in the highlight colour."""
    fit = pa._fit_width(lead + text, px, width)
    fit = f' textLength="{fit}" lengthAdjust="spacingAndGlyphs"' if fit else ""
    lead = f'<tspan class="{" ".join(filter(None, ("owner", lead_cls)))}">{escape(lead)}</tspan>' if lead else ""
    return f'<text class="{cls}" x="{x}" y="{y}"{fit}>{lead}{escape(text)}</text>'


def short(text, px=12, width=84):  # a little under the 100px left in a cell: real glyphs run wider than the estimate
    while pa._fit_width(text, px, width):
        text = text[:-2] + "…"
    return text


def icon(name):
    """A stage's icon as a data: URI, because an SVG inside an <img> can't load other files. None if it has none."""
    here, source = Path(__file__).parent, ICONS.get(name, "rank:")
    if source.startswith(("rank:", "data:")):  # build_site.py already packed them for the rank page, which has no images/
        return source if source.startswith("data:") else None
    try:
        if source.startswith("devicon:"):
            kind, data = "svg+xml", json.loads((here / "devicons.json").read_text(encoding="utf8"))[source[8:]].encode()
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
    if ICONS.get(name, "").startswith("rank:"):
        return rank_ring(ICONS[name][5:])
    if picture := icon(name):
        return [f'<image class="pet" x="{PET_X - 34}" y="{PET_Y - 34}" width="68" height="68" href="{picture}"/>']
    return [f'<text class="pet" x="{PET_X}" y="{PET_Y}" text-anchor="middle" dominant-baseline="central">{emoji}</text>']


def meter(lv, done, glow):
    """The XP bar. A Bug gets a flat bar in its colour; each stage up unlocks a gradient toward the next stage's
    colour, then a gloss, a shimmer, a glow, a pulsing glow, and finally a scrolling rainbow with sparkles. Hunger dims it all."""
    idx = sum(1 for s in STAGES if s[0] <= lv) - 1
    fx = {effect for effect, at in BAR_FX.items() if lv >= at}
    start = LOOKS[STAGES[idx][2]][0]
    end = LOOKS[STAGES[min(idx + 1, len(STAGES) - 1)][2]][0] if "gradient" in fx else start
    colours = RAINBOW if "rainbow" in fx else (start, end)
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


PET_X, PET_Y = 68, 67  # centre of the pet
TILES_X, TILES_Y, TILE_W, TILE_GAP = 26, 126, 111, 8  # five stat tiles across the card, under the pet
DECAY_Y = TILES_Y + 46 + TILE_GAP
DECAY_WIDTH = 5 * TILE_W + 4 * TILE_GAP
LINES_Y = DECAY_Y + 45 + TILE_GAP
LINES_H = 58
GROWS_Y = LINES_Y + LINES_H + 20  # 20px below the code-lines strip
VISITORS_Y = GROWS_Y + 36  # baseline of the "Last N visitors" header; the rows follow 20px below


def decay_meter(decay_pct):
    """Horizontal activity bar showing Pet decay (×0.0..×1.0) and Pet boost (×1.1+ full bar with milestone colours)."""
    dec = _clean_decay(decay_pct)
    left = TILES_X + 10
    track = DECAY_WIDTH - 20
    if dec < 0:
        boost = -dec
        heading = "Pet boost"
        tone = next(cls for milestone, cls in BOOST_MILESTONES if boost >= milestone)
        bar_w = track
        status = f"{decay_text(dec)} · Boost"
    else:
        heading = "Pet decay"
        tone = "decay-ok" if dec == 0 else "decay-warn" if dec <= 3 else "decay-bad"
        bar_w = round(track * (DECAY_MAX - dec) / DECAY_MAX)
        if dec == 0:
            status = "×1.0 · Full XP"
        elif dec == DECAY_MAX:
            status = "×0.0 · Dormant (feed to reopen)"
        elif dec == 1:
            status = f"{decay_text(dec)} · 1 day to ×1.0"
        else:
            status = f"{decay_text(dec)} · {dec} days to ×1.0"
    fit = pa._fit_width(status, 14, track - 150)
    fit_attr = f' textLength="{fit}" lengthAdjust="spacingAndGlyphs"' if fit else ""
    return [
        f'<rect class="decay-strip" x="{TILES_X + .5}" y="{DECAY_Y + .5}" width="{DECAY_WIDTH - 1}" height="45" rx="6"/>',
        line(left, DECAY_Y + 19, heading, "head", px=14),
        f'<text class="decay-status {tone}" x="{left + track}" y="{DECAY_Y + 19}" text-anchor="end"{fit_attr}>{escape(status)}</text>',
        f'<rect class="track" x="{left}" y="{DECAY_Y + 28}" width="{track}" height="8" rx="4"/>',
        f'<rect class="decay-fill {tone}" x="{left}" y="{DECAY_Y + 28}" width="{bar_w}" height="8" rx="4"/>',
    ]


def lines_meter(lines):
    """Horizontal code-lines bonus strip below Pet decay/boost: shows +added, −removed, total lines, bonus, and diff bar."""
    added, removed = _clean_lines(lines)
    total = added + removed
    left = TILES_X + 10
    track = DECAY_WIDTH - 20
    exact = lambda value: infinite_number.format_readable(value, threshold=10**12)  # noqa: E731
    status = f"{lines_bonus_text((added, removed))} · Code bonus"
    status_fit = pa._fit_width(status, 14, track - 170)
    status_attr = f' textLength="{status_fit}" lengthAdjust="spacingAndGlyphs"' if status_fit else ""
    if total == 0:
        diff_el = f'<text class="muted lines-diff" x="{left}" y="{LINES_Y + 35}">No code lines counted yet</text>'
    else:
        add_txt, del_txt = f"+{exact(added)} added", f"−{exact(removed)} removed"
        diff_fit = pa._fit_width(f"{add_txt} · {del_txt}", 12, 360)
        diff_attr = f' textLength="{diff_fit}" lengthAdjust="spacingAndGlyphs"' if diff_fit else ""
        diff_el = (f'<text class="muted lines-diff" x="{left}" y="{LINES_Y + 35}"{diff_attr}>'
                   f'<tspan class="diff-add">{escape(add_txt)}</tspan> · '
                   f'<tspan class="diff-del">{escape(del_txt)}</tspan></text>')
    total_txt = "1 line" if total == 1 else f"{exact(total)} lines"
    tot_fit = pa._fit_width(total_txt, 12, 195)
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
        bar_parts.append(f'<g class="lines-bar" clip-path="url(#lines-clip)">{"".join(segs)}</g>')
    return [
        f'<rect class="lines-strip" x="{TILES_X + .5}" y="{LINES_Y + .5}" width="{DECAY_WIDTH - 1}" height="{LINES_H - 1}" rx="6"/>',
        line(left, LINES_Y + 19, "Code lines", "head", width=160, px=14),
        f'<text class="lines-status lines-accent" x="{left + track}" y="{LINES_Y + 19}" text-anchor="end"{status_attr}>{escape(status)}</text>',
        diff_el,
        f'<text class="muted lines-total" x="{left + track}" y="{LINES_Y + 35}" text-anchor="end"{tot_attr}>{escape(total_txt)}</text>',
        *bar_parts,
    ]


def render(state, now, *, payout_decay=None):
    lv = level(state["xp"])
    emoji, name = stage(lv)
    low, high = 10 * lv * lv, 10 * (lv + 1) ** 2
    done = (state["xp"] - low) / (high - low)
    feeling = mood(state, now)
    tier = hunger(state, now)
    # The rank preview shows the rate that paid for this feed, alongside the resulting XP.
    dec = current_decay(state, now) if payout_decay is None else payout_decay
    glow = (1, .85, .6, .4)[tier] if tier is not None else .6
    owner = state.get("owner")
    # The multiplier moves with every stat, not just the grade, so the card shows the number, not the rank
    mult = times(multiplier(state["score"], state.get("seen", ()))) if owner else "×1.0"
    grows = ("'s GitHub activity sets the multiplier; visitors bring their own rank" if owner
             else "Grows when it's fed; visitors' rank and contributions multiply their XP")
    # Last visitors in a 5-wide grid of 120px cells: emoji, then the login in its rank's colour, cut short with
    # "…" if it won't fit. Visits saved before ranks were kept have none, except the owner's, whose rank we know.
    def visitor(i, entry):
        user, action, grade = entry[0], entry[1], entry[3] if len(entry) > 3 else None
        grade = grade or (state.get("rank") if user == owner else None)
        tint = f' class="{grade_class(grade)}"' if grade_class(grade) else ""
        return (f'<text class="muted who" x="{26 + 120 * (i % 5)}" y="{VISITORS_Y + 20 + 22 * (i // 5)}">'
                f'{"🍖" if action == "feed" else "🎾"}<tspan x="{46 + 120 * (i % 5)}"{tint}>'
                f'{escape(short("@" + user))}</tspan></text>')
    visitors = [visitor(i, entry) for i, entry in enumerate(state["recent"][:RECENT])]
    # Total XP (everything ever farmed) and level XP (progress inside this level, which is what the bar shows)
    # are kept apart, so 1,846,901 / 1,849,000 can't read as "almost there" next to a 75% bar.
    exact = lambda value: infinite_number.format_readable(value, threshold=10**12)  # noqa: E731
    # Past a million, level+1 reads the same as the level ("999 Centillion"), so just say "the next level"
    target = "level " + number(lv + 1) if number(lv + 1) != number(lv) else "the next level"
    stats = (("Total XP farmed", exact(state["xp"])), ("🍖 Fed", number(state["feeds"])),
             ("🎾 Played", number(state["plays"])), ("XP multiplier", mult), ("Level bonus", bonus_text(lv)))
    tiles = []
    for i, (key, value) in enumerate(stats):
        x = TILES_X + i * (TILE_W + TILE_GAP)
        tiles += [f'<rect class="tile" x="{x + .5}" y="{TILES_Y + .5}" width="{TILE_W - 1}" height="45" rx="6"/>',
                  line(x + 10, TILES_Y + 17, key, "key", width=TILE_W - 20, px=11),
                  line(x + 10, TILES_Y + 37, value, "value", width=TILE_W - 20, px=16)]
    # The card ends just under its last line: no visitor row, one row or two, never a blank strip
    height = (VISITORS_Y + 20 + 22 * ((len(visitors) - 1) // 5) if visitors else VISITORS_Y) + 20
    decay_note = f" Activity multiplier {decay_text(dec)}." if dec else ""
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="640" height="{height}" viewBox="0 0 640 {height}" role="img">',
        f"<title>README pet: {name}, level {escape(number(lv))}. {escape(feeling)}{decay_note}</title>",
        f"<style>{STYLE}{RANK_CSS}</style>",
        f'<rect class="surface" x="0.5" y="0.5" width="639" height="{height - 1}" rx="10"/>',
        # Centred on the title-to-progress block (y 24-110) and the 26-110 left column, whatever the glyph's width
        *portrait(emoji, name),
        line(128, 38, f"{name} · level {number(lv)}", "name", px=18),
        line(128, 62, feeling, px=15),
        *meter(lv, done, glow),
        line(440, 86, f"{exact(high - state['xp'])} XP to {target}", "muted", width=174),
        line(128, 106, f"Level {number(lv)} progress: {exact(state['xp'] - low)} / {exact(high - low)} XP", "muted", px=12),
        *tiles,
        *decay_meter(dec),
        *lines_meter(state.get("lines")),
        line(26, GROWS_Y, grows, "muted", width=588, lead=f"@{owner}" if owner else "", lead_cls=grade_class(state.get("rank"))),
        f'<rect class="track" x="26" y="{VISITORS_Y - 20}" width="588" height="1"/>',
        line(26, VISITORS_Y, f"Last {len(visitors)} visitor{'s' * (len(visitors) > 1)} (🍖 fed · 🎾 played)" if visitors
             else "Nobody has visited yet. Open an issue titled pet: feed", "head", width=588, px=14),
        *visitors,
        "</svg>",
    ]) + "\n"


def main(stats=fetch_stats, clock=time.monotonic, since=None, now=None, lines=None):
    now, started = int(time.time()) if now is None else int(now), clock()
    blob = subprocess.run(["git", "show", f"{OUTPUT_REF}:{STATE_PATH.as_posix()}"], capture_output=True)
    state = json.loads(json.dumps(NEW_PET))
    if blob.returncode == 0:
        state.update(json.loads(blob.stdout))
    state["lines"] = _clean_lines(state.get("lines"))
    # Smooth migration for a live pet saved before decay tracking existed: start healthy today.
    has_activity = any(state.get("seen") or ()) or state["last_fed"] is not None or state["plays"] or state["feeds"]
    if has_activity and _clean_day(state.get("active_day")) is None and not _clean_decay(state.get("decay")):
        state["active_day"] = utc_day(now)
    owner = os.environ.get("GITHUB_REPOSITORY_OWNER", "wikiepeidia")
    lines_cache, lines_grew = None, False
    lines_reader = lines if lines is not None else (fetch_code_lines if stats is fetch_stats else None)
    if lines_reader is not None:
        cache_blob = subprocess.run(["git", "show", f"{OUTPUT_REF}:{LINES_CACHE_PATH.as_posix()}"], capture_output=True)
        prev_cache = None
        if cache_blob.returncode == 0:
            try:
                prev_cache = json.loads(cache_blob.stdout)
            except ValueError:
                prev_cache = None
        scanned = lines_reader(owner, prev_cache)
        if scanned is not None:
            new_lines, lines_cache = scanned
            new_add, new_del = _clean_lines(new_lines)
            old_add, old_del = state["lines"]
            # Keep line totals monotonic even if a branch or repository is deleted later.
            state["lines"] = [max(old_add, new_add), max(old_del, new_del)]
            lines_grew = (old_add + old_del > 0) and (state["lines"][0] > old_add or state["lines"][1] > old_del)
        elif prev_cache is not None:
            lines_cache = prev_cache  # never wipe the cache on pet-output after a transient API hiccup
    mine = stats(owner)
    if mine and isinstance(lines_cache, dict):
        # The Pet counts every push-accessible repo (public, private, collaborator, org) and every branch,
        # while profile_activity.py stays strictly synced with upstream github-stats-extended for the README card.
        owner_counts = list(mine[2])
        all_commits = len(lines_cache.get("oids") or ())
        all_stars = _clean_lines([lines_cache.get("stars", 0), 0])[0]
        if all_commits > owner_counts[0] or all_stars > owner_counts[4]:
            owner_counts[0] = max(owner_counts[0], all_commits)
            owner_counts[4] = max(owner_counts[4], all_stars)
            mine = (pa.readme_rank(*owner_counts), pa.rank_score(*owner_counts), owner_counts, *mine[3:])
    grown = 0
    today = utc_day(now)
    reviews, owner_days = {}, set()
    owner_day = today
    if mine:
        checked = state.get("checked")
        stamp = time.strftime(STAMP, time.gmtime(now))
        new_reviews = None
        if checked and state.get("seen"):
            new_reviews = since(owner, checked, stamp) if since else reviews_since(owner, checked, stamp, by_day=reviews, active_days=owner_days)
        # The lookup failed but could work next time: pay no reviews now and retry from the same checkpoint.
        # Past a year GitHub can't answer for that window any more, so fall back to the totals and move on.
        if checked and state.get("seen") and new_reviews is None and now - stamp_time(checked) < 360 * 86400:
            new_reviews, stamp = 0, checked
        elif checked and stamp_time(checked) > now:
            stamp = checked  # minor clock skew must never rewind the review checkpoint
        state.update(owner=owner, rank=mine[0], score=mine[1], checked=stamp)
        # Use contributionCalendar UTC dates for commit/PR/issue growth so a pre-midnight commit
        # stays on its own UTC day instead of collapsing into or falsely boosting the next UTC day.
        seen = state.get("seen") or [0] * len(ACTIVITY_XP)
        cal_grew = any(mine[2][i] > seen[i] for i in (0, 1, 2))
        social_grew = any(mine[2][i] > seen[i] for i in (4, 5))
        last_active = _clean_day(state.get("active_day"))
        cal_days = sorted(d for d in owner_days if d <= today)
        new_cal_days = [d for d in cal_days if last_active is None or d > last_active]
        if cal_grew and new_cal_days:
            owner_day = new_cal_days[0]
            for extra_day in new_cal_days[1:]:
                reviews.setdefault(extra_day, 0)
        elif cal_grew and not social_grew and cal_days:
            owner_day = cal_days[-1]
        if social_grew and owner_day != today:
            reviews.setdefault(today, 0)
        reviews[owner_day] = reviews.get(owner_day, 0) if reviews else new_reviews
    issues = json.loads(ISSUES_PATH.read_text(encoding="utf8")) if ISSUES_PATH.exists() else []
    replies, visitors, answered = [], {}, state.get("answered", [])
    # Merge delayed visits and owner/review days in chronological UTC day order.
    events = [(day, 0, None) for day in reviews]
    for issue in issues:
        created = stamp_time(issue.get("createdAt"))
        visited = min(created, now) if math.isfinite(created) else now
        events.append((utc_day(visited), issue["number"], (issue, visited)))
    for day, _, visit in sorted(events):
        if visit is None:
            counts = mine[2] if day == owner_day else state.get("seen") or mine[2]
            if day == owner_day or reviews[day]:
                grown += grow(state, counts, mine[1], reviews[day], now=day * DAY)
            else:
                record_activity(state, day * DAY)
            continue
        issue, visited = visit
        command = COMMAND.match(issue["title"])
        if command and issue["number"] in answered:  # paid on a run whose close step failed: reply, don't pay again
            replies.append([issue["number"], "This visit was already counted. Thanks for stopping by!"])
        elif command:
            login, (action, word) = issue["author"]["login"], read_command(command[1])
            if not action and login == owner and len(word.split()) > 2:
                continue  # the owner's own note about the pet ("pet: card overflows"): leave it open
            # Each lookup costs several API calls, so only valid commands get one, once per visitor
            if action in VISIT_XP and login not in visitors:
                spent = clock() - started
                # A big sweep must finish inside the job timeout: full lookups first, then one-call estimates,
                # then base XP. Anyone skipped still gets fed and told why.
                if spent < QUICK_BUDGET:
                    visitors[login] = stats(login, full=spent < FULL_BUDGET)
                else:
                    print(f"::warning::Out of lookup time ({spent:.0f}s); @{login} gets base XP.")
                    visitors[login] = None
            reply = apply(state, login, action or word, visited, visitors.get(login))
            # A close typo still counts: say how it was read, so nobody wonders why "fed" fed the pet
            replies.append([issue["number"], f"🤭 Reading `pet: {word}` as `pet: {action}`. {reply}" if action and word else reply])
            if action:  # only a paid visit must never be paid twice; a no is simply said again
                answered.append(issue["number"])
    if lines_grew:
        # Pushing new lines to a private repo or non-default branch also keeps the activity streak alive.
        record_activity(state, today * DAY)
    # Forget a paid visit only once its issue is closed: one left open (reply or close failed) is never paid twice.
    # A full list may leave older open issues out, so then forget nothing.
    still_open = {issue["number"] for issue in issues} if len(issues) < ISSUE_LIMIT else set(answered)
    state["answered"] = [n for n in answered[:-200] if n in still_open] + answered[-200:]
    if state.get("seen"):
        state["board"] = board(state["rank"], state["score"], state["seen"], state["xp"],
                               current_decay(state, now), state.get("lines"))
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state) + "\n", encoding="utf8")
    if lines_cache is not None:
        LINES_CACHE_PATH.write_text(json.dumps(lines_cache, separators=(",", ":")) + "\n", encoding="utf8")
    SVG_PATH.write_text(render(state, now), encoding="utf8")
    REPLIES_PATH.write_text(json.dumps(replies, ensure_ascii=False) + "\n", encoding="utf8")
    print(f"::notice::Pet: +{number(grown)} XP from activity, {len(replies)} visit(s), "
          f"level {number(level(state['xp']))}, {mood(state, now)}, decay {decay_text(current_decay(state, now))}, "
          f"lines {lines_bonus_text(state.get('lines'))}.")


if __name__ == "__main__":
    main()
