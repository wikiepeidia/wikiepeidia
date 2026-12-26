"""README pet: it grows from the owner's GitHub activity, and visitors feed or play with it by opening an issue
titled "pet: feed" or "pet: play". Every XP grant is scaled by the giver's github-readme-stats rank.

Rendering and CI-only GraphQL scanning live in sibling modules (re-exported here for callers and tests):
  - pet_card.py  — SVG rendering (shared with the Pyodide browser preview)
  - pet_lines.py — CI-only all-repo, all-branch code-lines scanner (not bundled into the browser preview)
"""

import bisect
import calendar
import json
import math
import os
import random
import re
import subprocess
import sys
import time
import unicodedata
from datetime import date, datetime, timezone
from decimal import Decimal, localcontext
from difflib import get_close_matches
from functools import lru_cache
from pathlib import Path

import infinite_number
import profile_activity as pa

# XP past ~10^4300 is a 4,300-digit int, which Python refuses to turn into text (json.dumps) by default
if hasattr(sys, "set_int_max_str_digits"):
    sys.set_int_max_str_digits(0)

OUTPUT_REF = "refs/remotes/origin/pet-output"
STATE_PATH = Path("images/pet.json")
LEADERBOARD_PATH = Path("images/pet-leaderboard.json")
LEADERBOARD_ALL_PATH = Path("images/pet-leaderboard-all.json")
LEADERBOARD_LIMIT = 1000
ARCHIVE_QUEUE_UNCONFIGURED_LIMIT = 200
LINES_CACHE_PATH = Path("images/pet-lines-cache.json")
BASELINES_PATH = Path("pet-baselines.json")  # runner-only private per-type baselines flushed to Neon after publish
MERGED_STATE_PATH = Path("pet-merged-state.json")  # runner-only private merged-PR cursors/hashes flushed to Neon only
SVG_PATH = Path("images/pet.svg")
ISSUES_PATH = Path("pet-issues.json")
ISSUE_LIMIT = 100  # pet.yml lists at most this many open issues
REPLIES_PATH = Path("pet-replies.json")
# Base XP is rolled like a simulator game: each visit and each unit of activity pays a random amount in a range.
# Every roll is at least 1 and the ranges sit on the old fixed amounts (the *_XP values, used for the stats
# multiplier), so levels grow at about the old pace; a commit (1-2) pays a little more than its old 1.
VISIT_ROLL = {"feed": (5, 15), "play": (1, 9)}
# Per unit of each rank input, in profile_activity's counts order (commits, PRs, issues, reviews, stars, followers).
# Ranges are calibrated to real effort while keeping ACTIVITY_XP = (1, 5, 3, 3, 10, 20) unchanged:
# easy commits roll 1-2, PRs 2-8, issues/reviews 2-5, stars 5-15, followers 10-30.
ACTIVITY_ROLL = ((1, 2), (2, 8), (2, 5), (2, 5), (5, 15), (10, 30))
VISIT_XP = {action: (lo + hi) // 2 for action, (lo, hi) in VISIT_ROLL.items()}
BOT = "github-actions"  # who posts the pet's replies (pet.yml's GITHUB_TOKEN)
ACTIONS = (*VISIT_ROLL, "code")  # "pet: code" feeds the pet the visitor's lines of code, each line rolling CODE_ROLL XP
CODE_ROLL = (1, 3)
ACTION_RUN_ROLL = (1, 4)  # passive XP rolled per green GitHub Actions workflow run (including pet.yml)
# Per-activity random XP ranges for the 16 extra GitHub activities, weighted by real effort:
# quick comments roll 1-5, tags/forks/discussions 3-16, merged PRs/milestones/projects 6-24,
# and painful production ships (deployments 10-30, packages 12-36, releases 15-45) pay big!
EXTRA_ACTIVITY_ROLLS = {
    "commit_comments":     (1, 5),
    "issue_comments":      (1, 5),
    "gist_comments":       (1, 5),
    "discussion_comments": (2, 6),
    "gists":               (3, 9),
    "discussions":         (3, 10),
    "watchers":            (4, 12),
    "tags":                (4, 12),
    "forks":               (5, 16),
    "milestones":          (6, 18),
    "projects_v2":         (6, 18),
    "merged_prs":          (6, 20),
    "merged_others_prs":   (8, 24),
    "contributed_repos":   (8, 24),
    "deployments":         (10, 30),
    "packages":            (12, 36),
    "releases":            (15, 45),
}
# Aggregate fallback range when per-type Neon baselines aren't available (private per-type counts never leave Neon).
EXTRA_ACTIVITY_ROLL = (3, 10)
# Lucky crit tiers rolled per sweep / visitor feed: (chance, label, multiplier)
CRIT_TIERS = (
    (0.0001, "🌌 Secret Ultra Lucky!", 240905),
    (0.001,  "🌈 Mythic Jackpot!", 1000),
    (0.01,   "💥 Mega Crit!", 50),
    (0.10,   "⚡ Lucky Crit!", 5),
)
CRIT_STYLES = ((240905, "ultra"), (1000, "mythic"), (50, "mega"), (5, "lucky"))
BADGE_ONE = 100  # fixed-point 1/100ths (100 = ×1.00)
# Difficulty-calibrated additive boost per GitHub achievement in 1/100ths by tier (default x1, Bronze x2, Silver x3, Gold x4):
# - Trivial 1-minute badges (Quickdraw, YOLO): +0.25x
# - Pair Extraordinaire (1 / 10 / 24 / 48 co-authored PRs): +1x / +3x / +7x / +15x
# - Galaxy Brain (2 / 8 / 16 / 32 accepted Q&A answers): +2x / +6x / +15x / +40x
# - Pull Shark (2 / 16 / 128 / 1,024 merged PRs — 8x jump/tier): +1x / +4x / +16x / +64x
# - Starstruck (16 / 128 / 512 / 4,096 stars on 1 repo — ultra-rare Gold): +3x / +15x / +50x / +200x
# - Retired/paid/historic legends: Beta badges +3x, Public Sponsor +2.5x (30d), Arctic Vault +25x, Mars 2020 +100x
BADGE_WEIGHTS = {
    "quickdraw": (25,),
    "yolo": (25,),
    "heart-on-your-sleeve": (300,),
    "open-sourcerer": (300,),
    "pair-extraordinaire": (100, 300, 700, 1500),
    "galaxy-brain": (200, 600, 1500, 4000),
    "pull-shark": (100, 400, 1600, 6400),
    "starstruck": (300, 1500, 5000, 20000),
    "public-sponsor": (250,),  # active sponsorship only (one-time expires after ~30 days)
    "arctic-code-vault-contributor": (2500,),
    "mars-2020-contributor": (10000,),
}
BADGE_UNKNOWN_STEP = 100  # forward-compatible +1.00x per tier for newly added GitHub achievements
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
NATIVE_STAGES = frozenset(s["name"] for s in _STAGES if s.get("native"))
# Hours since the last feed: under 6 is full, under 24 content, under 72 hungry, after that starving
HUNGER = [6, 24, 72, math.inf]
# Rotated so a run of visits doesn't read like a form letter
SOUNDS = {"feed": ["🍖 Nom nom", "🍕 Chomp", "🍪 Crunch", "🍜 Slurp", "🧁 Gulp"],
          "play": ["🎾 Boing", "🪀 Wheee", "🧶 Pounce", "🛝 Zoom", "🫧 Bloop"],
          "code": ["🍝 Slurp", "💾 Byte byte", "🤖 Beep boop", "📜 Munch", "🧑\u200d💻 Crunch"]}
# What a feed hands the pet and what a play throws it, picked at random each visit
FOODS = ["🍖", "🍕", "🍪", "🍜", "🧁", "🍗", "🥩", "🍔", "🍎", "🍩", "🍣", "🥐", "🧀", "🍉", "🍓", "🥞", "🍙", "🌮"]
SPORTS = ["⚽", "🏀", "🏈", "⚾", "🎾", "🏐", "🏉", "🥏", "🎱", "🏓", "🏸", "🏒", "🪀", "🪁", "🛹", "🎳", "🥊", "🧶"]
RECENT = 10
# Anything after "pet:" gets an answer (the workflow labels every such issue); read_command works out what it meant
COMMAND = re.compile(r"(?i)^\s*pet\s*[:：]\s*(.*)")  # "：" is what CJK keyboards type
# The emoji the replies use for each action and a few more, so "pet: 🍕" feeds and "pet: ⚽" plays
EMOJI_ACTIONS = {sound.split()[0]: action for action, sounds in SOUNDS.items() for sound in sounds}
EMOJI_ACTIONS |= dict.fromkeys([*FOODS, "🦴", "🥕"], "feed") | dict.fromkeys([*SPORTS, "🎮"], "play") | {"💻": "code"}
ALIASES = {"food": "feed", "eat": "feed", "snack": "feed", "treat": "feed", "nom": "feed",
           "fetch": "play", "ball": "play", "toy": "play", "choi": "play",  # chơi: play in Vietnamese
           "codes": "code", "codelines": "code", "lines": "code", "loc": "code", "commits": "code"}
NEGATIONS = {"no", "not", "dont", "don", "never", "stop", "nope", "cannot", "cant", "wont", "doesnt", "didnt", "isnt",
             "shouldnt", "wouldnt", "couldnt"}
# can't splits into "can t"; không/đừng (not/don't) negate before the verb, but "chơi không?" only asks
FEED_VI = r"\bcho (?:\w+ ){0,2}an\b"  # cho ăn, cho nó ăn, cho con mèo ăn: feed in Vietnamese ("an" alone is English)
NEGATED = re.compile(r"n t\b|\b(?:khong|đung)\b.*(?:" + FEED_VI + r"|\b(?:" + "|".join([*ACTIONS, *ALIASES]) + r")\b)")
WORD = r"[^\W_\u02bc\u115f\u1160\u3164\uffa0]+"  # letters and digits, minus ʼ (a letter to Unicode) and the invisible Hangul fillers
CONFUSED = ("🤔 The pet tilts its head.", "🙃 The pet sniffs your issue, sneezes, and waits.",
            "😹 The pet laughed so hard it forgot what it was doing.", "🦗 *cricket noises*")
FULL_BUDGET, QUICK_BUDGET = 120, 240  # seconds of visitor lookups per run; the job allows 10 minutes
LINES_ONE = 1_000_000  # +1× XP multiplier per 1,000,000 lines changed (additions + deletions), uncapped
DAY = 86400
COOLDOWNS = {"feed": 3600, "play": 3600, "code": DAY}  # each visitor feeds and plays once an hour, and feeds code once a day
DECAY_MAX = 10  # -0.1 off the XP multiplier per idle UTC day (×1.0 down to ×0.0)
BOOST_BASE = Decimal("1.10")  # ×1.10 per boost power unit; each idle day drops -1 power (/1.10) toward ×1.0, then -0.1/day decay
BOOST_STEP = 2   # +2 base boost power (×1.21) on a 1-day Boost (first boost day or returning after AFK)
STREAK_STEP = 5  # +5 base boost power (×1.61/day) on every consecutive Pet Streak day (2d+ Pet Streak!)
MAX_CONTRIB_BOOST_BONUS = 200  # safety cap on background contribution-momentum bonus power per active day
BOOST_SCALE = 10**6  # fixed-point precision for compounding Pet Boost / Pet Streak
MAX_BOOST_XP_EXP = 15_003  # exact XP scaling up to Femtillion; text formats any exponent in O(1)
EVO_NUM, EVO_DEN = 21, 20  # Evolution Mastery: ×1.05 compounding bonus per unlocked evolution stage
CYCLE_SPAN = 10**12  # 1 Trillion levels per Infinite Scaled Cycle (0..<1T = Cycle 1, 1T..<1Sp = Cycle 2, ...)
CYCLE_STAGES = max(1, len(STAGES) - 1)  # active stages per cycle (Bug..Heat Death, excluding Unhatched Ticket)
EVO_MAX_STAGES = CYCLE_STAGES  # cap Evolution Mastery at 1 full cycle (×1.05^304 ≈ ×2.77M) so Cycles never explode XP digits
# Special Pet Streak color & FX tiers by consecutive active boost days (2d+):
# (min consecutive streak days, CSS class, bar effects)
STREAK_TIERS = (
    (1_000_000, "streak-9", ("rainbow", "gloss", "shimmer", "glow", "pulse")),  # 1M+ d Cosmic Infinity
    (1_000,     "streak-8", ("rainbow", "gloss", "shimmer", "glow")),           # 1,000d+ Prismatic Rainbow
    (365,       "streak-7", ("gradient", "gloss", "shimmer", "glow")),          # 365d+ Solar Gold
    (100,       "streak-6", ("gradient", "gloss", "shimmer", "glow")),          # 100d+ Jade Lightning
    (69,        "streak-5", ("gradient", "gloss", "shimmer", "glow")),          # 69d+ Royal Violet
    (30,        "streak-4", ("gradient", "gloss", "shimmer")),                  # 30d+ Supernova Fuchsia
    (10,        "streak-3", ("gradient", "gloss", "shimmer")),                  # 10d+ Plasma Rose
    (5,         "streak-2", ("gradient", "gloss")),                             # 5d+ Crimson Blaze
    (2,         "streak-1", ("gradient", "gloss")),                             # 2d+ Ember Spark
)
NEW_PET = {"xp": 0, "feeds": 0, "plays": 0, "last_fed": None, "recent": [], "top": [], "decay": 0, "streak": 0, "active_day": None, "lines": [0, 0]}


def number(value):
    return infinite_number.format_readable(value, threshold=1_000_000)


def level_number(value):
    """Format pet levels with full digits up to 1 Billion so birthdate stages (e.g. 30,112,022) stay exact."""
    return infinite_number.format_readable(value, threshold=1_000_000_000)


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


def roll_crit():
    """Roll for a lucky crit/jackpot multiplier: 0.01% Ultra (×240,905), 0.1% Mythic (×1,000), 1% Mega (×50), 10% Crit (×5)."""
    r = random.random()
    cutoff = 0.0
    for chance, label, mult in CRIT_TIERS:
        cutoff += chance
        if r < cutoff:
            return label, mult
    return None, 1


def _clean_crit(value):
    if isinstance(value, bool):
        return 1
    try:
        parsed = int(value or 1)
    except (TypeError, ValueError, OverflowError):
        return 1
    return parsed if parsed > 1 else 1


def crit_style(mult):
    """Map a crit multiplier to its visual style class ('ultra', 'mythic', 'mega', 'lucky', or '')."""
    val = _clean_crit(mult)
    for threshold, style in CRIT_STYLES:
        if val >= threshold:
            return style
    return ""


def _clean_badges(value):
    """Sanitize {slug: tier} GitHub achievements mapping (lowercase slug -> tier 1..100)."""
    if not isinstance(value, dict):
        return {}
    out = {}
    for raw_slug, raw_tier in value.items():
        if not isinstance(raw_slug, str) or isinstance(raw_tier, bool):
            continue
        slug = raw_slug.strip().lower()
        if not slug:
            continue
        try:
            tier = int(raw_tier)
        except (TypeError, ValueError, OverflowError):
            continue
        if tier >= 1:
            out[slug] = min(100, tier)
    return out


def badges_bonus_num(badges):
    """GitHub achievements multiplier numerator in 1/BADGE_ONE units (100 = ×1.00)."""
    clean_map = _clean_badges(badges)
    if not clean_map:
        return BADGE_ONE
    bonus = 0
    for slug, tier in clean_map.items():
        weights = BADGE_WEIGHTS.get(slug)
        if weights:
            if tier <= len(weights):
                bonus += weights[tier - 1]
            else:
                bonus += weights[-1] + (tier - len(weights)) * weights[-1]
        else:
            bonus += BADGE_UNKNOWN_STEP * tier
    return BADGE_ONE + bonus


def badges_bonus_text(badges):
    """Format GitHub achievements boost as ×1.00, ×2.15, ×12.50, or compact readable names."""
    num = badges_bonus_num(badges)
    if num >= 1_000_000 * BADGE_ONE:
        return f"×{number(num // BADGE_ONE)}"
    places = 2 if num < 1_000 * BADGE_ONE else 0
    scale = 10 ** places
    whole, part = divmod((num * scale + BADGE_ONE // 2) // BADGE_ONE, scale)
    if whole >= 1_000_000:
        return f"×{number(whole)}"
    if whole >= 1_000 and places == 2:
        return f"×{whole:,}"
    return f"×{whole:,}" + (f".{part:0{places}d}" if places else "")


BONUS_ONE = 10**10
_STAGE_CACHE = (None, 0, ())
with localcontext() as _c2:
    _c2.prec = 60
    _LN10 = Decimal(10).ln()
    _LOG10_2 = Decimal(2).ln() / _LN10


@lru_cache(maxsize=512)
def _evo_ratio(s):
    return EVO_NUM ** s, EVO_DEN ** s


def _stage_levels():
    global _STAGE_CACHE
    if _STAGE_CACHE[0] is not STAGES or _STAGE_CACHE[1] != len(STAGES):
        _STAGE_CACHE = (STAGES, len(STAGES), tuple(s[0] for s in STAGES))
    return _STAGE_CACHE[2]


def stage_cycle(lv):
    """Return (cycle, local_idx) for Expanding Infinite Scaled Cycles (zero XP reset, strictly monotonic).
    - Cycle 1 (0..10^12-1): exact pet-stages.json thresholds (preserving every early stage & birthdate).
    - Cycle c >= 2: expanding digit width W_c = 12 * 2^(c-1) starting at E_c = 12 * (2^(c-1) - 1):
        Cycle 2 = 10^12..10^36 (24 digits), Cycle 3 = 10^36..10^84 (48 digits), Cycle 4 = 10^84..10^180 (96 digits)...
      Mapped smoothly in log10-space across all active stages (1..N-1, Bug..Heat Death) so accelerating multipliers
      never blow past entire cycles in a single push."""
    levels = _stage_levels()
    if lv <= 0 or len(levels) <= 1:
        return 1, 0
    if lv < CYCLE_SPAN:
        return 1, max(0, bisect.bisect_right(levels, lv) - 1)
    bits = lv.bit_length()
    if bits <= 40_000:
        # Exact integer exp10 = floor(log10(lv)) + 18-digit exact mantissa (zero boundary drift at 10^36-1 vs 10^36)
        exp10 = max(12, (bits - 1) * 3010299956639812 // 10**16)
        p10 = 10 ** exp10
        while p10 > lv:
            exp10 -= 1
            p10 //= 10
        while p10 * 10 <= lv:
            exp10 += 1
            p10 *= 10
        shift10 = max(0, exp10 - 18)
        top_scaled = lv // (10 ** shift10) if shift10 else lv
        with localcontext() as ctx:
            ctx.prec = 40
            mant = Decimal(top_scaled).scaleb(-(exp10 - shift10))
            log10_lv = Decimal(exp10) + mant.ln() / _LN10
    else:
        shift = bits - 128
        top = lv >> shift
        with localcontext() as ctx:
            ctx.prec = 60
            log10_lv = Decimal(top).ln() / _LN10 + Decimal(shift) * _LOG10_2
        exp10 = int(log10_lv)
        frac10 = log10_lv - exp10
        if frac10 < Decimal("1e-20") or frac10 > 1 - Decimal("1e-20"):
            # The 128-bit prefix can land a hair under/over an exact power of ten (10**12276 read as 12275.99...):
            # settle the exponent with one exact integer comparison, only ever at those razor-thin boundaries.
            near = exp10 + (1 if frac10 > Decimal("0.5") else 0)
            exp10 = near if lv >= 10 ** near else near - 1
            if log10_lv < exp10:
                log10_lv = Decimal(exp10)
    # Closed-form cycle c >= 2: exp10 in [12*(2^(c-1)-1), 12*(2^c-1)) <=> c = (exp10 // 12 + 1).bit_length()
    cycle = (exp10 // 12 + 1).bit_length()
    start = 12 * ((1 << (cycle - 1)) - 1)
    width = 12 << (cycle - 1)
    with localcontext() as ctx:
        ctx.prec = 40
        frac = max(Decimal(0), (log10_lv - Decimal(start)) / Decimal(width))
        per_cycle = max(1, len(levels) - 1)
        local_idx = 1 + min(per_cycle - 1, int(frac * per_cycle))
    return cycle, local_idx


def cycle_of(lv):
    """1-based Infinite Cycle number (1 for <1T, 2 for 1T..<1Sp, 3 for 1Sp..<1Ud, ...)."""
    return stage_cycle(lv)[0]


def cycle_badge(lv):
    """Compact cycle badge: '' on Cycle 1, else '★2', '★251', '★1,234', or '★1.5 Million'."""
    c = cycle_of(lv)
    if c <= 1:
        return ""
    return f"★{c:,}" if c < 1_000_000 else f"★{number(c)}"


def stage_index(lv):
    """Strictly monotonic 0-based count of unlocked evolutions across all cycles (0..304 in Cycle 1, 305..608 in Cycle 2, ...)."""
    cycle, local_idx = stage_cycle(lv)
    per_cycle = max(1, len(STAGES) - 1)
    return (cycle - 1) * per_cycle + local_idx


def level_bonus(lv):
    """Level + Evolution Mastery XP bonus in 1/10^10ths: (1 + lv/1,000 + lv²/10^10) × 1.05^min(stage_index(lv), EVO_MAX_STAGES).
    Each unlocked evolution across Cycle 1 adds a permanent +5% compounding mastery multiplier (up to ×2.77M),
    staying fast exact integer arithmetic even at astronomic levels."""
    num, den = _evo_ratio(min(stage_index(lv), EVO_MAX_STAGES))
    base = BONUS_ONE + 10**7 * lv + lv * lv
    return base * num // den


def bonus_text(lv):
    """The bonus with just enough decimals that one more level always shows a bigger number (at least 0.001/level).
    Past ×10^12 it takes a readable name, like the level itself does."""
    bonus = level_bonus(lv)
    if bonus >= 10**12 * BONUS_ONE:
        return f"×{number(bonus // BONUS_ONE)}"
    num, den = _evo_ratio(min(stage_index(lv), EVO_MAX_STAGES))
    # Use the intra-stage step so places transitions monotonically (3->2->1->0) and never drops at a stage boundary.
    step = (10**7 + 2 * lv + 1) * num // den
    places = 0
    while places < 3 and step * 10**places < BONUS_ONE:
        places += 1
    whole, part = divmod((bonus * 10**places + BONUS_ONE // 2) // BONUS_ONE, 10**places)
    return f"×{whole:,}" + (f".{part:0{places}d}" if places else "")


def times(mult):
    # 999.95 and up would print as "1000.0": switch at the rounding point, so it reads "×1,000" like 1,000 does
    return f"×{mult:.1f}" if mult < Decimal("999.95") else f"×{number(max(mult, 1000))}"


def level(xp):
    return math.isqrt(xp // 10)  # 10 XP is level 1, 40 is 2, 90 is 3...


def stage(lv):
    return STAGES[stage_cycle(lv)[1]][1:]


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


def _clean_streak(value):
    if isinstance(value, bool):
        return 0
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError, OverflowError):
        return 0


def streak_days_text(days):
    """Format consecutive Pet Streak day count: '2d', '100d', '10,000d', or '100 Trillion-d' past 1M."""
    n = _clean_streak(days)
    return f"{n:,}d" if n < 1_000_000 else f"{number(n)}-d"


def current_decay(state, now=None):
    """Activity offset: 10 is dormant (×0.0), 0 is full XP (×1.0), negative -P is boost power (×1.10^P).
    Every completed idle UTC day after `active_day` adds +1 (dropping -1 boost power or -0.1 decay)."""
    base = _clean_decay(state.get("decay"))
    last = _clean_day(state.get("active_day"))
    if last is None or now is None:
        return base
    try:
        today = utc_day(now)
    except (TypeError, ValueError, OverflowError):
        return base
    return min(DECAY_MAX, base + max(0, today - last - 1))


def current_streak(state, now=None):
    """Current unbroken consecutive boost streak in UTC days (0 if decayed, brand-new, or any full UTC day was missed)."""
    if current_decay(state, now) >= 0:
        return 0
    streak = _clean_streak(state.get("streak"))
    if streak <= 0:
        return 0
    last = _clean_day(state.get("active_day"))
    if last is None or now is None:
        return streak
    try:
        today = utc_day(now)
    except (TypeError, ValueError, OverflowError):
        return streak
    return streak if today - last <= 1 else 0


with localcontext() as _ctx:
    _ctx.prec = 60
    _LOG10_BOOST = BOOST_BASE.ln() / Decimal(10).ln()


def _boost_sci(power):
    """Return (mantissa_in_1_to_10, exp10_int) for 1.10**power in O(1) without float or Decimal overflow."""
    if power <= 500:
        with localcontext() as ctx:
            ctx.prec = 50
            val = BOOST_BASE ** power
            exp10 = val.adjusted()
            mantissa = val.scaleb(-exp10)
        return mantissa, exp10
    if power <= 10**18:
        with localcontext() as ctx:
            ctx.prec = 60
            log10_val = Decimal(power) * _LOG10_BOOST
            exp10 = int(log10_val)
            mantissa = Decimal(10) ** (log10_val - exp10)
            if mantissa >= 10:
                mantissa /= 10
                exp10 += 1
        return mantissa, exp10
    # Past 10^18 power the exponent itself exceeds MAX_NAMED_EXPONENT; compute leading exp10 in O(1) microseconds.
    with localcontext() as ctx:
        ctx.prec = 60
        exp10 = int(Decimal(power) * _LOG10_BOOST)
    return Decimal(1), exp10


def decay_multiplier_pair(decay_pct):
    """Return exact integer (numerator, denominator) for Pet Decay (0..10 -> 1.0..0.0) and compounding Pet Boost /
    Pet Streak (<0 -> 1.10**power, capped at 10^15,003 for synthetic cosmic stress inputs)."""
    dec = _clean_decay(decay_pct)
    if dec >= 0:
        return DECAY_MAX - dec, DECAY_MAX
    power = -dec
    if power <= 500:
        with localcontext() as ctx:
            ctx.prec = 50
            scaled = int((BOOST_BASE ** power * BOOST_SCALE).to_integral_value())
        return scaled, BOOST_SCALE
    mantissa, exp10 = _boost_sci(power)
    capped_exp = min(exp10, MAX_BOOST_XP_EXP)
    m_scaled = int((mantissa * BOOST_SCALE).to_integral_value())
    return m_scaled * (10 ** capped_exp), BOOST_SCALE


def decay_text(decay_pct):
    """Exact activity multiplier text: ×1.0 down to ×0.0 (decay), and ×1.10^power boost/streak."""
    dec = _clean_decay(decay_pct)
    if dec >= 0:
        whole, frac = divmod(DECAY_MAX - dec, DECAY_MAX)
        return f"×{whole}.{frac}"
    power = -dec
    mantissa, exp10 = _boost_sci(power)
    if exp10 < 6:
        val = mantissa.scaleb(exp10)
        if exp10 < 2:
            rounded = val.quantize(Decimal("0.01"))
            if rounded < 100:
                return f"×{rounded:.2f}"
            return f"×{int(rounded):,}"
        whole = int(val.quantize(Decimal("1")))
        if whole >= 1_000_000:
            return f"×{number(whole)}"
        return f"×{whole:,}"
    if exp10 > infinite_number.MAX_NAMED_EXPONENT:
        return f"×1e{infinite_number.format_readable(exp10, threshold=1_000_000)}"
    named = infinite_number.format_readable_sci(mantissa, exp10)
    if len(named) > 36:
        m_round = mantissa.quantize(Decimal("0.1"))
        if m_round >= 10:
            m_round = Decimal(1)
            exp10 += 1
        m_txt = f"{m_round}".rstrip("0").rstrip(".")
        return f"×{m_txt}e{infinite_number.format_readable(exp10, threshold=1_000_000)}"
    return f"×{named}"


def _clean_boost_bonus(value):
    if isinstance(value, bool):
        return 0
    try:
        return min(MAX_CONTRIB_BOOST_BONUS, max(0, int(value or 0)))
    except (TypeError, ValueError, OverflowError):
        return 0


def _clean_nonneg_int(value):
    if isinstance(value, bool):
        return 0
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError, OverflowError):
        return 0


def _avg_log2_bonus(value, cap):
    """Return min(cap, floor(log2(1 + value))) for value >= 1 (0 for <1), overflow-safe on huge ints/Decimals."""
    if isinstance(value, bool) or value is None:
        return 0
    try:
        if isinstance(value, Decimal):
            if not value.is_finite() or value < 1:
                return 0
            if value >= Decimal("1e30"):
                return cap
            whole = int(value)
        elif isinstance(value, int):
            if value < 1:
                return 0
            whole = value
        else:
            fval = float(value)
            if not math.isfinite(fval) or fval < 1.0:
                return 0
            whole = int(fval)
    except (TypeError, ValueError, OverflowError):
        return 0
    return min(cap, (1 + whole).bit_length() - 1)


def contrib_boost_bonus(metrics):
    """Background boost-power bonus per active day driven by the owner's GitHub contribution stats:
    - Current contribution streak length (0d -> normal boost; longer streaks scale steadily faster)
    - Record chase (25%/50%/75%), tie (16/16), and high-acceleration beat-and-extend surge (17/17+)
    - Rolling 365-day daily average contributions
    - Last 30-day heatmap type (meh / on fire / INFERNO / 30/30), 5-level square darkness, & intensity
    Returns a bounded non-negative integer power bonus (0 when unavailable)."""
    if not isinstance(metrics, dict):
        return 0
    current = _clean_nonneg_int(metrics.get("current"))
    longest = max(current, _clean_nonneg_int(metrics.get("longest")))
    prev_longest = _clean_nonneg_int(metrics.get("prev_longest"))
    record = bool(metrics.get("record")) and current >= longest and current >= 2
    active_30 = min(30, _clean_nonneg_int(metrics.get("active_30")))
    sum_30 = _clean_nonneg_int(metrics.get("sum_30"))

    # 1. Contribution streak length (0d -> 0, 1d -> +1, 3d -> +3, 10d -> +6, 16d -> +8, 100d -> +20, 365d -> +38)
    if current <= 0:
        streak_part = 0
    elif current == 1:
        streak_part = 1
    else:
        streak_part = min(60, math.isqrt(current * 4))

    # 2. Record chase -> tie (16/16) -> high-speed beat-and-extend surge (17/17+)
    if current < 2:
        record_part = 0
    elif record and prev_longest > 0 and current > prev_longest:
        record_part = 10 + min(45, math.isqrt((current - prev_longest) * 9))
    elif record and prev_longest == 0:
        record_part = (2 + (current - 2)) if current < 7 else (7 + min(35, math.isqrt((current - 6) * 4)))
    elif current >= longest:
        record_part = 8
    elif longest > 0:
        ratio_pct = (current * 100) // longest
        record_part = 5 if ratio_pct >= 75 else 3 if ratio_pct >= 50 else 1 if ratio_pct >= 25 else 0
    else:
        record_part = 0

    # 3. Rolling 365-day daily average (1-2.9/d -> +1, 3-6.9/d -> +2, 7-14.9/d -> +3, 15+/d -> +4...)
    avg_part = _avg_log2_bonus(metrics.get("avg_365"), 20)

    # 4. Last 30-day heatmap: palette tier (meh / on fire / INFERNO), 5-level darkness, and 30d volume intensity
    heat_type = str(metrics.get("heat_type") or "").strip().lower()
    if active_30 >= 30:
        palette_part = 7
    elif active_30 >= 26 or heat_type == "inferno":
        palette_part = 5
    elif active_30 >= 18:
        palette_part = 3
    elif active_30 >= 10 or heat_type == "on fire":
        palette_part = 2
    else:
        palette_part = 0
    raw_darkness = metrics.get("heat_darkness_30")
    if isinstance(raw_darkness, int) and not isinstance(raw_darkness, bool) and raw_darkness >= 0:
        darkness = min(120, raw_darkness)
    elif isinstance(metrics.get("counts_30"), (list, tuple)) and metrics["counts_30"]:
        cleaned_30 = [_clean_nonneg_int(c) for c in metrics["counts_30"][:30]]
        dark_peak = max(max(cleaned_30, default=0), 4)
        darkness = sum(0 if c == 0 else 1 + min(3, (4 * c - 1) // dark_peak) for c in cleaned_30)
    else:
        darkness = 0
    darkness_part = min(10, darkness // 12)
    avg_30_whole = sum_30 // 30
    heat_part = 0 if avg_30_whole < 4 else min(12, avg_30_whole.bit_length() - 2)

    return min(MAX_CONTRIB_BOOST_BONUS, streak_part + record_part + avg_part + palette_part + darkness_part + heat_part)


def record_activity(state, now, *, boost_bonus=0):
    """Settle completed idle days up to `now`, then step 1 active UTC day:
    - Recovering from decay (×0.0..×0.9): +0.1/day toward ×1.0 (streak stays 0).
    - First boost day (or first active day back after AFK): +(BOOST_STEP + boost_bonus // 2), streak = 1 ('Boost').
    - Consecutive boost day (2d+): +(STREAK_STEP + boost_bonus), streak += 1 ('{N}d Pet Streak').
    - Same-day reconciliation: if `active_day` is already today on an active boost/streak day and later
      contributions raise `boost_bonus`, top up only the positive delta without re-applying the base step.
    A brand-new pet's first active day establishes the ×1.0 baseline. Returns (decay_before, decay_after)."""
    before = current_decay(state, now)
    if now is None:
        return before, before
    try:
        today = utc_day(now)
    except (TypeError, ValueError, OverflowError):
        return before, before
    last = _clean_day(state.get("active_day"))
    bonus = _clean_boost_bonus(boost_bonus)
    if last is not None and today <= last:
        raw_applied = state.get("day_bonus")
        if today == last and before < 0 and isinstance(raw_applied, int) and not isinstance(raw_applied, bool):
            applied = _clean_boost_bonus(raw_applied)
            target = bonus if current_streak(state, now) >= 2 else bonus // 2
            if target > applied:
                after = before - (target - applied)
                state["decay"] = after
                state["day_bonus"] = target
                return before, after
        return before, before
    if last is None and before == 0:
        after, new_streak, applied = 0, 0, None
    elif before > 0:
        after, new_streak, applied = before - 1, 0, None
    else:
        cur_streak = current_streak(state, now)
        if cur_streak >= 1 and last is not None and today == last + 1:
            new_streak = cur_streak + 1
            applied = bonus
            after = before - (STREAK_STEP + applied)
        else:
            new_streak = 1
            applied = bonus // 2
            after = before - (BOOST_STEP + applied)
    state["decay"] = after
    state["streak"] = new_streak
    state["active_day"] = today
    if applied is None:
        state.pop("day_bonus", None)
    else:
        state["day_bonus"] = applied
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
    """Super-linear code-lines multiplier numerator in 1/LINES_ONE units: 1 + (total / 1,000,000)^1.5.
    Exact integer math (isqrt(total^3) // 1,000) so quadrillion/Millillion line totals never overflow."""
    total = lines_total(lines)
    return LINES_ONE + math.isqrt(total ** 3) // 1000


def lines_bonus_text(lines):
    """Exact code-lines bonus text: ×1.00 at 0 lines, ×2.00 at 1M, ×18.68 at 6.79M, readable names past ×1M."""
    num = lines_bonus_num(lines)
    if num >= 1_000_000 * LINES_ONE:
        return f"×{number(num // LINES_ONE)}"
    places = 2 if num < 1_000 * LINES_ONE else 0
    scale = 10 ** places
    whole, part = divmod((num * scale + LINES_ONE // 2) // LINES_ONE, scale)
    if whole >= 1_000_000:
        return f"×{number(whole)}"
    if whole >= 1_000 and places == 2:
        return f"×{whole:,}"
    return f"×{whole:,}" + (f".{part:0{places}d}" if places else "")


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


# What the pet eats: lines added and removed in a visitor's last 100 PRs, and in their last 50 commits on each of the
# 10 own repositories they pushed to most recently. GitHub only shares lines of code with a login. Public code only:
# the workflow's token may see private repositories, and the total goes in a public reply.
PR_CODE_QUERY = """query($login:String!) { user(login:$login) { id
  pullRequests(last: 100) { nodes { additions deletions merged mergeCommit { oid }
    commits(last: 1) { nodes { commit { oid } } } repository { isPrivate } } } } }"""
REPO_CODE_QUERY = """query($login:String!, $id:ID!) { user(login:$login) {
  repositories(ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC, first: 10, orderBy: {field: PUSHED_AT, direction: DESC}) {
    nodes { nameWithOwner defaultBranchRef { target { ... on Commit { history(first: 50, author: {id: $id}) {
      nodes { oid additions deletions parents { totalCount } } } } } } } } } }"""


def code_lines(login):
    """Lines a visitor changed, or None if GitHub wouldn't say. One try each: a heavy account's commits can time out,
    and then its PRs still count."""
    def ask(query, *variables):
        fields = [arg for variable in (f"login={login}", *variables) for arg in ("-f", variable)]
        return pa.gh("graphql", "-f", f"query={query}", *fields, attempts=1)["data"]["user"]
    try:
        user = ask(PR_CODE_QUERY)
        prs = user["pullRequests"]["nodes"]
    except Exception as error:
        print(f"::warning::Couldn't read @{login}'s code ({type(error).__name__}).")
        return None
    try:
        repos = [repo for repo in ask(REPO_CODE_QUERY, f"id={user['id']}")["repositories"]["nodes"] if isinstance(repo, dict)]
    except Exception as error:
        print(f"::warning::Only @{login}'s PRs count as code this time ({type(error).__name__}).")
        repos = []
    commits = [node for repo in repos for node in (((repo.get("defaultBranchRef") or {}).get("target") or {}).get("history")
                                                   or {}).get("nodes") or [] if isinstance(node, dict)]
    read = {node.get("oid") for node in commits} - {None}
    prs = [pr for pr in prs or [] if isinstance(pr, dict) and (pr.get("repository") or {}).get("isPrivate") is not True]

    def landed(pr):  # a merged PR whose merge (or squash) or last commit was just read: its lines are in those commits
        heads = (((node or {}).get("commit") or {}).get("oid") for node in (pr.get("commits") or {}).get("nodes") or [])
        return pr.get("merged") is True and not read.isdisjoint({(pr.get("mergeCommit") or {}).get("oid"), *heads})
    # Not a merge commit (its lines are the other branch's, often someone else's PR), and never private: replies are public
    found = [node for node in commits if ((node.get("parents") or {}).get("totalCount") or 0) < 2]
    return sum(lines_total([node.get("additions"), node.get("deletions")]) for node in found + [pr for pr in prs if not landed(pr)])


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


def grow(state, counts, score, new_reviews=None, now=None, *, boost_bonus=0):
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
    decay_before, _ = record_activity(state, now, boost_bonus=boost_bonus)
    gained = gain(units, multiplier(score, state["seen"]), level(state["xp"]), decay_before,
                  state.get("lines"), state.get("badges"))
    if gained > 0:
        _, crit_mult = roll_crit()
        gained *= crit_mult
    state["xp"] += gained
    return gained


def grow_actions(state, run_count, score, now=None):
    """Passive XP from green GitHub Actions workflow runs (including pet.yml).
    Scales with current_decay without calling record_activity, so automated cron runs never prevent Pet Decay.
    Does not persist a public run counter so private repository workflow counts are never exposed."""
    runs = max(0, int(run_count or 0))
    if runs == 0:
        return 0, None, 1
    units = roll(*ACTION_RUN_ROLL, runs)
    if units <= 0:
        return 0, None, 1
    decay_now = current_decay(state, now)
    gained = gain(units, multiplier(score, state.get("seen") or ()), level(state["xp"]), decay_now,
                  state.get("lines"), state.get("badges"))
    if gained <= 0:
        return 0, None, 1
    crit_label, crit_mult = roll_crit()
    gained *= crit_mult
    state["xp"] += gained
    return gained, crit_label, crit_mult


def _clean_count(value):
    """Non-negative integer count for cached/API totals; anything odd counts as 0."""
    if isinstance(value, bool):
        return 0
    if isinstance(value, (int, float)):
        return max(0, int(value)) if math.isfinite(value) else 0
    try:
        return max(0, int(value))
    except (TypeError, ValueError, OverflowError):
        return 0


def _cache_extras_count(cache):
    """Read the aggregate extra-activity counter from a lines cache (or None if not yet present)."""
    if not isinstance(cache, dict):
        return None
    if "extras_count" in cache:
        return _clean_count(cache.get("extras_count"))
    if isinstance(cache.get("extras"), dict):
        return sum(_clean_count(v) for v in cache["extras"].values())
    return None


def grow_extras(state, count, score, now=None):
    """Passive XP from untimestamped extra GitHub activities (releases, deployments, packages, merged PRs,
    discussions, comments, gists, etc.). Accepts either a `{activity_key: delta}` dict (rolling each category's
    effort-weighted range in EXTRA_ACTIVITY_ROLLS) or a single aggregate int count (rolling EXTRA_ACTIVITY_ROLL).
    Scales with current_decay without calling record_activity so pre-midnight events never fake a streak boost."""
    if isinstance(count, dict):
        units = 0
        for key, raw in count.items():
            n = _clean_count(raw)
            if n > 0:
                lo, hi = EXTRA_ACTIVITY_ROLLS.get(key, EXTRA_ACTIVITY_ROLL)
                units += roll(lo, hi, n)
    else:
        n = _clean_count(count)
        if n == 0:
            return 0
        units = roll(*EXTRA_ACTIVITY_ROLL, n)
    if units <= 0:
        return 0
    decay_now = current_decay(state, now)
    gained = gain(units, multiplier(score, state.get("seen") or ()), level(state["xp"]), decay_now,
                  state.get("lines"), state.get("badges"))
    if gained <= 0:
        return 0
    _, crit_mult = roll_crit()
    gained *= crit_mult
    state["xp"] += gained
    return gained


def read_command(text):
    """What a visitor meant after "pet:", as (action, words). action is "feed", "play", "code" or None (a no, no XP).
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
    named = [ALIASES.get(word, word) for word in words if ALIASES.get(word, word) in ACTIONS]
    if "code" in named:  # "pet: feed code", "pet: feed my codelines": code is on the menu
        return "code", ""
    if re.search(FEED_VI, " ".join(words)):
        return "feed", ""
    exact = next(iter(named), None)
    if exact:
        return exact, ""
    found = [(text.find(sign), action) for sign, action in EMOJI_ACTIONS.items() if sign in text]
    if found:
        return min(found)[1], ""  # the first emoji in the title, like the first word
    if words:
        # A typo of the first word, starting with the right letter: "fed", "plya", "FEEEEED", "f33d"; not "need"
        squeezed = re.sub(r"(.)\1{2,}", r"\1\1", words[0]).translate(str.maketrans("0134", "olea"))
        close = get_close_matches(squeezed, [action for action in ACTIONS if action[0] == squeezed[0]], n=1, cutoff=0.7)
        if close:
            return close[0], words[0][:20]
    return None, quoted


def gain(base, mult, lv, decay_pct=0, lines=None, badges=None):
    """XP one visit pays: roll × visitor multiplier × (level + evolution) × decay/boost × code-lines × GitHub badges."""
    decay_num, decay_den = decay_multiplier_pair(decay_pct)
    if decay_num == 0 or base <= 0:
        return 0
    return max(1, int(base * mult) * level_bonus(lv) * decay_num * lines_bonus_num(lines) * badges_bonus_num(badges)
               // (BONUS_ONE * decay_den * LINES_ONE * BADGE_ONE))


def pure_gain(base, mult, decay_pct=0):
    """Fair uninflated visitor-only XP: roll × visitor multiplier (0 when dormant or base <= 0).
    Excludes pet level bonus, pet boost, owner code lines, and owner badges so leaderboard rankings
    reflect each visitor's own GitHub strength rather than when they happened to visit."""
    if _clean_decay(decay_pct) == DECAY_MAX or base <= 0:
        return 0
    return max(1, int(base * mult))


def total_multiplier_text(score, counts, lv, decay_pct=0, lines=None, badges=None):
    """Combined effective multiplier across Rank × Contributions × Level × Decay/Boost × Code lines × GitHub badges."""
    decay_num, decay_den = decay_multiplier_pair(decay_pct)
    if decay_num == 0:
        return "×0.0"
    mult = multiplier(score, counts)
    total_num = int(mult * 1000) * level_bonus(lv) * decay_num * lines_bonus_num(lines) * badges_bonus_num(badges)
    total_den = 1000 * BONUS_ONE * decay_den * LINES_ONE * BADGE_ONE
    tenths = (total_num * 10 + total_den // 2) // total_den
    if tenths < 10_000:
        return f"×{tenths // 10}.{tenths % 10}"
    whole = (total_num + total_den // 2) // total_den
    return f"×{number(max(1000, whole))}"


def board(rank, score, counts, xp, decay_pct=0, lines=None, *, owner_visit=False, badges=None):
    """What the rank page lists in the Multipliers + XP-per-visit tables: for anyone it looks up, and for the owner
    from pet.json, so the page opens filled in without spending one of the visitor's lookups."""
    mult, lv, decay_pct = multiplier(score, counts), level(xp), _clean_decay(decay_pct)
    clean_lines, clean_badges = _clean_lines(lines), _clean_badges(badges)
    if owner_visit:
        dormant = decay_pct == DECAY_MAX
        pays = {action: "+0 to +0 XP" if dormant else " to ".join(f"+{number(base)}" for base in rolls) + " XP"
                for action, rolls in VISIT_ROLL.items()}
        pays["code"] = (f"Up to +{number(0 if dormant else 1000 * CODE_ROLL[1])} XP / 1K lines")
    else:
        pays = {action: " to ".join(f"+{number(gain(base, mult, lv, decay_pct, clean_lines, clean_badges))}" for base in rolls) + " XP"
                for action, rolls in VISIT_ROLL.items()}
        code_max = gain(1000 * CODE_ROLL[1], mult, lv, decay_pct, clean_lines, clean_badges)
        suffix = " (before crits)" if code_max > 0 else ""
        pays["code"] = f"Up to +{number(code_max)} XP / 1K lines{suffix}"
    return {
        "rank": rank,
        "tier": pa.tier(rank, counts),
        "multiplier": times(mult),
        "total_multiplier": total_multiplier_text(score, counts, lv, decay_pct, clean_lines, clean_badges),
        "rank_part": times(rank_multiplier(score)),
        "stats_part": times(stats_multiplier(counts)),
        "level_bonus": bonus_text(lv),
        "decay": decay_text(decay_pct),
        "lines_bonus": lines_bonus_text(clean_lines),
        "badges_bonus": badges_bonus_text(clean_badges),
        "counts": [f"{count:,}" for count in counts],
        **pays,
    }


def cooldowns(state, now):
    """{visitor: {action: when}} for the visits not cooled down by `now`, later ones too (a late, older visit must not
    wipe them); anything odd in pet.json is dropped"""
    saved = state.get("cooldowns")
    state["cooldowns"] = {login: left for login, times in (saved.items() if isinstance(saved, dict) else ())
                          if isinstance(times, dict) and (left := {action: at for action, at in times.items() if action in COOLDOWNS
                                                                   and type(at) is int and now - COOLDOWNS[action] < at})}
    return state["cooldowns"]


def wait_text(seconds):
    """23 hours 12 minutes, 1 hour, 42 minutes: rounded up to the minute"""
    hours, minutes = divmod(max(1, math.ceil(seconds / 60)), 60)
    return " ".join(f"{n} {unit}{'s' * (n != 1)}" for n, unit in ((hours, "hour"), (minutes, "minute")) if n)


def _clean_xp(value, *, allow_zero=False):
    if isinstance(value, bool):
        return None
    try:
        parsed = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return parsed if (parsed >= 0 if allow_zero else parsed > 0) else None


def _is_fallback_snack(action, treat):
    """True when `pet: code` fell back to a random food snack instead of spaghetti (🍝)."""
    return action == "code" and isinstance(treat, str) and bool(treat) and treat != "🍝"


def _is_top_eligible(visit):
    """Only positive-XP non-snack visits with measured Pure XP belong in Highest Pure XP rankings."""
    return (visit["xp"] > 0 and visit.get("pure_xp") is not None and visit["pure_xp"] > 0
            and not _is_fallback_snack(visit["action"], visit["treat"]))


def _valid_when(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return math.inf
    return value


def _entry_pure_xp(entry):
    """Measured uninflated Pure XP for a recent/top list entry (index 7), or None for legacy pre-Pure-XP records."""
    if isinstance(entry, (list, tuple)) and len(entry) >= 8:
        return _clean_xp(entry[7], allow_zero=True)
    return None


def _seed_top(state):
    """Return sanitized top visits list, ranked strictly by measured Pure XP (excluding legacy unmeasured scores)."""
    if "top" in state and isinstance(state["top"], list):
        raw = state["top"]
    else:
        raw = state.get("recent") or []
    valid = [
        list(r) for r in raw
        if isinstance(r, (list, tuple)) and len(r) >= 8 and _clean_xp(r[4]) is not None
        and _entry_pure_xp(r) is not None and _entry_pure_xp(r) > 0
        and not _is_fallback_snack(r[1], r[5] if len(r) > 5 else "")
    ]
    valid.sort(key=lambda r: (-_entry_pure_xp(r), -_clean_xp(r[4]), _valid_when(r[2])))
    return valid[:RECENT]


def record_top(state, entry):
    """Keep the top RECENT highest measured Pure-XP single visits; ties break by pet XP then earlier visit."""
    pure = _entry_pure_xp(entry)
    if (not isinstance(entry, (list, tuple)) or len(entry) < 8 or _clean_xp(entry[4]) is None
            or pure is None or pure <= 0
            or _is_fallback_snack(entry[1], entry[5] if len(entry) > 5 else "")):
        return
    rows = _seed_top(state)
    rows.append(list(entry))
    rows.sort(key=lambda r: (-_entry_pure_xp(r), -_clean_xp(r[4]), _valid_when(r[2])))
    state["top"] = rows[:RECENT]


def load_leaderboard(raw=None, fallback_recent=()):
    """Load {login_lower: stats} from pet-leaderboard.json text, seeding from `fallback_recent` on first run."""
    board_map = {}
    if raw:
        try:
            payload = json.loads(raw)
        except ValueError:
            payload = None
        entries = payload.get("entries") if isinstance(payload, dict) else None
        if isinstance(entries, list):
            for item in entries:
                if not isinstance(item, dict) or not isinstance(item.get("login"), str) or not item["login"].strip():
                    continue
                total_xp = _clean_xp(item.get("total_xp"))
                if total_xp is None:
                    continue
                best_xp = _clean_xp(item.get("best_xp")) or total_xp
                try:
                    visits = max(1, int(item.get("visits") or 1))
                except (TypeError, ValueError, OverflowError):
                    visits = 1
                last_visit = item.get("last_visit")
                last_visit = int(last_visit) if isinstance(last_visit, (int, float)) and not isinstance(last_visit, bool) and math.isfinite(last_visit) else 0
                rank = item.get("rank") if isinstance(item.get("rank"), str) and item["rank"] in pa.RANK_THEMES else None
                key = item["login"].strip().lower()
                board_map[key] = {
                    "login": item["login"].strip(),
                    "total_xp": total_xp,
                    "visits": visits,
                    "best_xp": max(best_xp, 0),
                    "last_visit": last_visit,
                    "rank": rank,
                }
            return board_map
    for entry in reversed(list(fallback_recent or ())):
        if not isinstance(entry, (list, tuple)) or len(entry) < 5 or not isinstance(entry[0], str):
            continue
        xp = _clean_xp(entry[4])
        if xp is None:
            continue
        when = entry[2] if isinstance(entry[2], (int, float)) and not isinstance(entry[2], bool) and math.isfinite(entry[2]) else 0
        rank = entry[3] if isinstance(entry[3], str) and entry[3] in pa.RANK_THEMES else None
        record_leaderboard(board_map, entry[0], xp, when, rank)
    return board_map


def record_leaderboard(board_map, login, gained, when, rank=None):
    """Aggregate one paid visit into the per-visitor leaderboard map."""
    xp = _clean_xp(gained)
    if not isinstance(login, str) or not login.strip() or xp is None:
        return
    clean_login = login.strip()
    key = clean_login.lower()
    ts = int(when) if isinstance(when, (int, float)) and not isinstance(when, bool) and math.isfinite(when) else 0
    valid_rank = rank if isinstance(rank, str) and rank in pa.RANK_THEMES else None
    cur = board_map.get(key)
    if cur is None:
        board_map[key] = {
            "login": clean_login,
            "total_xp": xp,
            "visits": 1,
            "best_xp": xp,
            "last_visit": ts,
            "rank": valid_rank,
        }
    else:
        cur["login"] = clean_login
        cur["total_xp"] += xp
        cur["visits"] += 1
        if xp > cur["best_xp"]:
            cur["best_xp"] = xp
        if ts > cur["last_visit"]:
            cur["last_visit"] = ts
        if valid_rank is not None:
            cur["rank"] = valid_rank


def _clean_visit(entry):
    """Normalize a visit tuple/list or dict into a canonical dict, or None if invalid (allows 0 XP for Latest)."""
    if isinstance(entry, dict):
        login = entry.get("login")
        action = entry.get("action")
        when = entry.get("when")
        rank = entry.get("rank")
        xp = _clean_xp(entry.get("xp"), allow_zero=True)
        pure_raw = _clean_xp(entry.get("pure_xp"), allow_zero=True)
        treat = entry.get("treat")
        issue = entry.get("issue")
        crit = _clean_crit(entry.get("crit"))
    elif isinstance(entry, (list, tuple)) and len(entry) >= 5:
        login, action, when, rank, xp = entry[0], entry[1], entry[2], entry[3], _clean_xp(entry[4], allow_zero=True)
        treat = entry[5] if len(entry) > 5 else ""
        crit = _clean_crit(entry[6]) if len(entry) > 6 else 1
        pure_raw = _clean_xp(entry[7], allow_zero=True) if len(entry) > 7 else None
        issue = None
    else:
        return None
    if not isinstance(login, str) or not login.strip() or xp is None:
        return None
    when = int(when) if isinstance(when, (int, float)) and not isinstance(when, bool) and math.isfinite(when) else 0
    action = action if isinstance(action, str) and action in ACTIONS else "feed"
    rank = rank if isinstance(rank, str) and rank in pa.RANK_THEMES else None
    treat = treat if isinstance(treat, str) else ""
    issue = issue if isinstance(issue, int) and not isinstance(issue, bool) and issue > 0 else None
    return {"login": login.strip(), "action": action, "when": when, "rank": rank, "xp": xp, "pure_xp": pure_raw,
            "treat": treat, "issue": issue, "crit": crit}


def merge_visits(*sources):
    """Merge and deduplicate visit records across git snapshots, state, Neon archive, and new visits."""
    merged = []
    by_issue = {}
    by_sig = {}
    for source in sources:
        for raw in source or ():
            visit = _clean_visit(raw)
            if visit is None:
                continue
            sig = (visit["login"].lower(), visit["action"], visit["when"], visit["xp"])
            existing = None
            if visit["issue"] is not None and visit["issue"] in by_issue:
                existing = by_issue[visit["issue"]]
            elif sig in by_sig and (visit["issue"] is None or by_sig[sig]["issue"] is None):
                existing = by_sig[sig]
            if existing is None:
                merged.append(visit)
                by_sig[sig] = visit
                if visit["issue"] is not None:
                    by_issue[visit["issue"]] = visit
            else:
                if existing["issue"] is None and visit["issue"] is not None:
                    existing["issue"] = visit["issue"]
                    by_issue[visit["issue"]] = existing
                if existing["rank"] is None and visit["rank"] is not None:
                    existing["rank"] = visit["rank"]
                if not existing["treat"] and visit["treat"]:
                    existing["treat"] = visit["treat"]
                if visit["crit"] > existing["crit"]:
                    existing["crit"] = visit["crit"]
                if existing["pure_xp"] is None and visit["pure_xp"] is not None:
                    existing["pure_xp"] = visit["pure_xp"]
                existing["login"] = visit["login"]
    return merged


def sort_recent_visits(visits, limit=LEADERBOARD_LIMIT):
    """Return visits sorted newest-first, capped at `limit` (or all when limit is None)."""
    ordered = sorted(
        merge_visits(visits),
        key=lambda v: (-v["when"], -(v["pure_xp"] if v["pure_xp"] is not None else -1),
                       -v["xp"], -(v["issue"] or 0), v["login"].lower()),
    )
    return ordered if limit is None else ordered[:limit]


def sort_top_visits(visits, limit=LEADERBOARD_LIMIT):
    """Return eligible visits with measured Pure XP sorted highest-Pure-XP-first (ties break by pet XP then earlier)."""
    ordered = sorted(
        (v for v in merge_visits(visits) if _is_top_eligible(v)),
        key=lambda v: (-v["pure_xp"], -v["xp"], v["when"], v["issue"] or 0, v["login"].lower()),
    )
    return ordered if limit is None else ordered[:limit]


def load_visit_lists(raw=None, fallback_recent=(), fallback_top=()):
    """Load (recent_visits, top_visits) from pet-leaderboard*.json text, pooling saved and state fallbacks."""
    saved_recent, saved_top = [], []
    if raw:
        try:
            payload = json.loads(raw)
        except ValueError:
            payload = None
        if isinstance(payload, dict):
            if isinstance(payload.get("recent_visits"), list):
                saved_recent = payload["recent_visits"]
            if isinstance(payload.get("top_visits"), list):
                saved_top = payload["top_visits"]
    pooled = merge_visits(saved_recent, saved_top, fallback_recent, fallback_top)
    recent_list = sort_recent_visits(pooled, limit=None)
    top_list = sort_top_visits(pooled, limit=None)
    return recent_list, top_list


def _serialize_visit(v, include_issue=False):
    pure_xp = v.get("pure_xp")
    row = {
        "login": v["login"],
        "action": v["action"],
        "when": v["when"],
        "rank": v["rank"],
        "xp": str(v["xp"]),
        "xp_text": number(v["xp"]),
        "treat": v["treat"],
    }
    if pure_xp is not None:
        row["pure_xp"] = str(pure_xp)
        row["pure_xp_text"] = number(pure_xp)
    if v.get("crit", 1) > 1:
        row["crit"] = v["crit"]
    if include_issue and v.get("issue") is not None:
        row["issue"] = v["issue"]
    return row


def dump_leaderboard(board_map, now, limit=LEADERBOARD_LIMIT, top_visits=None, recent_visits=None, include_issue=False):
    """Serialize visitors sorted by total XP plus up to `limit` recent_visits and top_visits; limit=None keeps all."""
    ranked = sorted(
        board_map.values(),
        key=lambda r: (-r["total_xp"], -r["best_xp"], r["last_visit"], r["login"].lower()),
    )
    if limit is not None:
        ranked = ranked[:limit]
    entries = [
        {
            "login": r["login"],
            "total_xp": str(r["total_xp"]),
            "total_xp_text": number(r["total_xp"]),
            "visits": r["visits"],
            "best_xp": str(r["best_xp"]),
            "best_xp_text": number(r["best_xp"]),
            "last_visit": r["last_visit"],
            "rank": r["rank"],
        }
        for r in ranked
    ]
    stamp = time.strftime(STAMP, time.gmtime(int(now))) if isinstance(now, (int, float)) and math.isfinite(now) else ""
    out = {"version": 2 if recent_visits is not None else 1, "updated": stamp, "total_visitors": len(entries), "entries": entries}
    if recent_visits is not None:
        recent_clean = sort_recent_visits(recent_visits, limit=limit)
        out["recent_visits"] = [_serialize_visit(v, include_issue=include_issue) for v in recent_clean]
    if top_visits is not None:
        top_clean = sort_top_visits(top_visits, limit=limit)
        out["top_visits"] = [_serialize_visit(v, include_issue=include_issue) for v in top_clean]
    return out


def apply(state, user, action, now, stats=None, code=None, owner=None, *, crit=True, boost_bonus=0):
    """Update the pet for one issue and return the reply to post on it. code is the visitor's lines of code, for
    `pet: code`: 1–3 XP rolled for each line, all of them every time. Normal visitors get every multiplier; the
    owner's own visits pay only the raw roll (no multipliers) so they can't self-farm levels."""
    if action not in ACTIONS:
        said = f"not `pet: {action}`" if action else "and your title had nothing it knows after `pet:`"
        return (f"{CONFUSED[sum(map(ord, action)) % len(CONFUSED)]} It only understands `pet: feed`, `pet: play` "
                f"and `pet: code`, {said}. No XP this time: open a new issue to try again.")
    # Too soon after this visitor's last one of the same kind: a reply saying when, and no XP
    clocks = cooldowns(state, now).get(user.lower(), {})
    last = clocks.get(action)
    if last is not None and last - COOLDOWNS[action] < now < last + COOLDOWNS[action]:  # a late, earlier visit can be too close too
        verb = {"feed": "feed it", "play": "play with it", "code": "feed it your code"}[action]
        return (f"⏳ @{user}, you're on cooldown! You can {verb} again in {wait_text(last + COOLDOWNS[action] - now)}. "
                "No XP this time: open a new issue then.")
    pet_owner = owner if owner is not None else state.get("owner")
    is_owner = bool(pet_owner) and user.lower() == str(pet_owner).lower()
    mult = multiplier(stats[1], stats[2]) if stats else 1
    snack = action == "code" and code is None  # GitHub didn't share the code: the pet has a snack instead
    if action == "code" and not snack:
        loc, (lo, hi), treat = _clean_lines([code, 0])[0], CODE_ROLL, "🍝"  # spaghetti code
        base = roll(lo, hi, loc)
        what = (f"🍝 You fed the pet {number(loc)} lines of code ({lo}–{hi} XP a line)" if loc
                else "🍝 I found no public code of yours for the pet to eat yet")
        rows = [(what, f"{number(base)} XP")]
    else:
        lo, hi = VISIT_ROLL["feed" if snack else action]
        base = roll(lo, hi)
        luck = " 🎰 Max roll!" if base == hi else " 🥲 Min roll." if base == lo else ""
        if action == "play":
            treat = random.choice(SPORTS)
            what = f"🤸 You played {treat} with the pet ({lo}–{hi} XP a play){luck}"
        else:
            treat = random.choice(FOODS)
            what = f"You fed the pet {treat} ({lo}–{hi} XP a feed){luck}"
            what = f"🤷 GitHub didn't share your code this time, so the pet had a snack instead. {what}" if snack else f"🍽️ {what}"
        rows = [(what, f"{base} XP")]
    before = level(state["xp"])
    decay_before, decay_after = record_activity(state, now, boost_bonus=boost_bonus)
    crit_label, crit_mult = None, 1
    if is_owner:
        # Owner's own visits pay the raw roll only (still 0 XP when dormant so dormancy can't be bypassed).
        gained = 0 if decay_before == DECAY_MAX or base <= 0 else int(base)
        pure_xp = gained
    else:
        gained = gain(base, mult, before, decay_before, state.get("lines"), state.get("badges"))
        pure_xp = pure_gain(base, mult, decay_before)
        if gained > 0 and crit:
            crit_label, crit_mult = roll_crit()
            gained *= crit_mult
            pure_xp *= crit_mult
    state["xp"] += gained
    if not snack:  # a snack because GitHub didn't share the code: they can try the code again right away
        state["cooldowns"][user.lower()] = clocks | {action: max(int(now), last or 0)}  # the later visit starts the clock
    state["plays" if action == "play" else "feeds"] += 1  # code is food too
    if action != "play":
        state["last_fed"] = now
    # Seed `top` before adding the new entry to `recent` so an unmigrated state doesn't record `entry` twice.
    if "top" not in state:
        state["top"] = _seed_top(state)
    # Visitor board entry: always persist explicit pure_xp at index 7 so new visits stay distinct from legacy records.
    entry = [user, action, now, stats[0] if stats else None, gained, treat, crit_mult, pure_xp]
    state["recent"] = ([entry] + state["recent"])[:RECENT]
    if not snack:  # fallback snacks when GitHub didn't share code don't enter the Top 10 board
        record_top(state, entry)
    lv = level(state["xp"])
    emoji, name = stage(lv)
    badge = cycle_badge(lv)
    shown_stage = f"{name} {badge}" if badge else name
    sounds = SOUNDS[action]
    # The reply is a receipt: what the visitor gave, one row per thing that multiplied it, and the XP it came to
    streak_after = current_streak(state, now)
    if is_owner:
        rows.append(("🏠 Owner's own visit: raw roll only (no multipliers applied)", "×1.0"))
        if decay_before == DECAY_MAX:
            rows.append((f"💤 Dormant after {DECAY_MAX} idle days, so this visit paid 0 XP, but you reopened it at "
                         f"{decay_text(decay_after)} (+0.1 per active day back to ×1.0)!", decay_text(decay_before)))
        elif decay_before > 0 and decay_after < decay_before:
            rows.append((f"⏳ Activity decay restored +0.1 to {decay_text(decay_after)}", "—"))
        elif decay_after < decay_before and streak_after >= 2:
            rows.append((f"🔥 {streak_days_text(streak_after)} Pet Streak! Boost surged to {decay_text(decay_after)}!", "—"))
        elif decay_before == 0 and decay_after < 0:
            rows.append((f"⚡ Pet boost activated at {decay_text(decay_after)} (chain tomorrow for 2d Pet Streak!)", "—"))
        elif decay_before < 0 and decay_after < decay_before:
            rows.append((f"⚡ Pet boost stepped up to {decay_text(decay_after)} (chain tomorrow for 2d Pet Streak!)", "—"))
    else:
        if stats:
            quick = ", estimated from a quick lookup" if stats[3:4] == ("estimate",) else ""
            rows.append((f"🏅 Your multiplier: rank {stats[0]} (top {stats[1]:.2f}%) {times(rank_multiplier(stats[1]))}, "
                         f"contributions {times(stats_multiplier(stats[2]))}{quick}", times(mult)))
        else:
            rows.append(("🤷 I couldn't read your GitHub stats, so no multiplier this time", "×1.0"))
        rows.append((f"🐾 Pet level {level_number(before)} bonus", bonus_text(before)))
        if decay_before == DECAY_MAX:
            rows.append((f"💤 Dormant after {DECAY_MAX} idle days, so this visit paid 0 XP, but you reopened it at "
                         f"{decay_text(decay_after)} (+0.1 per active day back to ×1.0)!", decay_text(decay_before)))
        elif decay_before > 0:
            rows.append(("⏳ Activity decay" + (f", and your visit restored +0.1 to {decay_text(decay_after)}"
                         if decay_after < decay_before else " (already recovered +0.1 today)"), decay_text(decay_before)))
        elif decay_after < decay_before and streak_after >= 2:
            rows.append((f"🔥 {streak_days_text(streak_after)} Pet Streak! Your visit surged boost to {decay_text(decay_after)}!",
                         decay_text(decay_before)))
        elif decay_before == 0 and decay_after < 0:
            rows.append((f"⚡ Pet boost activated at {decay_text(decay_after)} (chain tomorrow for 2d Pet Streak!)",
                         decay_text(decay_before)))
        elif decay_before < 0:
            rows.append((("🔥 Pet streak" if streak_after >= 2 else "⚡ Pet boost") +
                         (f", stepped up to {decay_text(decay_after)}!" if decay_after < decay_before else " (already boosted today)"),
                         decay_text(decay_before)))
        total_lines = lines_total(state.get("lines"))
        if total_lines > 0:
            rows.append((f"📝 Code lines ({number(total_lines)} changed)", lines_bonus_text(state.get("lines"))))
        clean_badges = _clean_badges(state.get("badges"))
        if badges_bonus_num(clean_badges) > BADGE_ONE:
            rows.append((f"🏆 GitHub badges ({len(clean_badges)} unlocked)", badges_bonus_text(clean_badges)))
        if crit_mult > 1 and crit_label:
            rows.append((f"{crit_label} Lucky roll!", f"×{crit_mult:,}"))
        if pure_xp != gained and gained > 0:
            rows.append(("🏅 Pure XP (leaderboard score, without pet multipliers)", f"+{number(pure_xp)} XP"))
    rows.append(("**Total**", f"**+{number(gained)} XP**"))
    table = "\n".join(["| 🧾 How your visit added up | |", "|:--|--:|", *(f"| {what} | {value} |" for what, value in rows)])
    after = f"The pet is now level {level_number(lv)} {emoji} {shown_stage}. The card on the profile updates in a minute."
    if lv > before:
        gained_lvs = lv - before
        lv_word = "level" if gained_lvs == 1 else "levels"
        callout = [
            "> [!TIP]",
            f"> **⬆️ LEVEL UP!** You leveled the pet by **+{level_number(gained_lvs)} {lv_word}** — current pet level is **{level_number(lv)}** ({emoji} **{shown_stage}**)!",
        ]
        if stage_cycle(before) != stage_cycle(lv):
            c_now = cycle_of(lv)
            if c_now > cycle_of(before):
                c_txt = f"{c_now:,}" if c_now < 1_000_000 else number(c_now)
                callout.append(f"> 🌟 **Ascended to Cycle {c_txt} ({badge})! New evolution: {shown_stage}!** ({emoji})")
            else:
                callout.append(f"> ✨ **New evolution: {shown_stage}!** ({emoji})")
        after += "\n\n" + "\n".join(callout)
    count = state["plays" if action == "play" else "feeds"]
    crit_shout = f" {crit_label}" if crit_mult > 1 and crit_label else ""
    return f"{sounds[(count - 1) % len(sounds)]}!{crit_shout} +{number(gained)} XP.\n\n{table}\n\n{after}"


# Bind sibling modules to this module instance's live dict so mocks, module_from_spec, and __main__ stay isolated.
import pet_card as _pet_card  # noqa: E402
_pet_card.bind_exports(globals(), (
    "BAR_FX", "DECAY_WIDTH", "DECAY_Y", "GROWS_Y", "LINES_H", "LINES_RATIOS", "LINES_Y", "PET_X", "PET_Y",
    "BOARD_ROW", "BOARD_W", "DATE_W", "GAVE_W", "RAINBOW", "RANK_CSS", "STYLE", "TILE_GAP", "TILE_W", "TILES_X", "TILES_Y", "VISITORS_Y",
    "cycle_pill", "decay_meter", "grade_class", "icon", "line", "lines_meter", "lines_ratio_class", "meter", "portrait",
    "rank_ring", "render", "short", "visit_date",
))

try:
    import pet_lines as _pet_lines  # noqa: E402
    _pet_lines.bind_exports(globals(), (
        "ACTIONS_BUDGET", "ACTIONS_CAP_PAGES", "ACTIONS_MAX_PAGES", "ACTIONS_MAX_SLICES", "ACTIONS_REPO_LIMIT",
        "BRANCH_HISTORY_QUERY", "CONTRIB_BUDGET", "CONTRIB_CALENDAR_QUERY", "CONTRIB_YEARS_QUERY", "EXTRA_KEYS",
        "LINES_BUDGET", "LINES_STOP_AFTER", "PUSH_PERMISSIONS", "REPO_MERGED_PRS_QUERY", "REPO_REFS_QUERY",
        "VIEWER_ORGS_QUERY", "VIEWER_PROJECTS_QUERY", "VIEWER_REPOS_QUERY", "_cache_hash", "fetch_action_runs",
        "fetch_badges", "fetch_code_lines", "fetch_contrib_history",
    ))
except ImportError:  # browser preview (Pyodide) doesn't ship CI-only GraphQL/REST scanning
    fetch_code_lines = None
    fetch_action_runs = None
    fetch_badges = None
    fetch_contrib_history = None

try:
    import pet_archive  # noqa: E402
except ImportError:  # browser preview (Pyodide) doesn't ship CI-only Neon archiving
    pet_archive = None


def hydrate_state(loaded):
    """Merge a saved pet.json dict onto NEW_PET, seeding streak=1 for legacy boosted saves (negative decay with
    a valid active_day and no saved `streak` key) so uninterrupted daily activity earns consecutive Pet Streak credit."""
    state = json.loads(json.dumps(NEW_PET))
    if isinstance(loaded, dict):
        state.update(loaded)
        if "streak" not in loaded and _clean_decay(state.get("decay")) < 0 and _clean_day(state.get("active_day")) is not None:
            state["streak"] = 1
    return state


def main(stats=fetch_stats, clock=time.monotonic, since=None, now=None, lines=None, code=None, actions=None, badges=None, contrib=None):
    now, started = int(time.time()) if now is None else int(now), clock()
    blob = subprocess.run(["git", "show", f"{OUTPUT_REF}:{STATE_PATH.as_posix()}"], capture_output=True)
    loaded_state = json.loads(blob.stdout) if blob.returncode == 0 else None
    state = hydrate_state(loaded_state)
    if isinstance(loaded_state, dict) and "top" not in loaded_state:
        state["top"] = _seed_top(loaded_state)
    state["top"] = _seed_top(state)
    state["lines"] = _clean_lines(state.get("lines"))
    if "badges" in state:
        cleaned = _clean_badges(state.get("badges"))
        if cleaned:
            state["badges"] = cleaned
        else:
            state.pop("badges", None)
    # Flush already-committed pending archive entries from the previous pet-output state before rolling new visits.
    # Anything acknowledged by Neon is cleared; if Neon is unavailable, entries stay queued for the next run.
    pending_archive = [v for v in (state.get("archive_queue") or []) if isinstance(v, dict) and v.get("issue") is not None]
    if pending_archive and pet_archive is not None and pet_archive.record_visits(pending_archive):
        pending_archive = []
    # Load full uncapped cumulative totals from pet-leaderboard-all.json so visitors past rank 1,000 never lose history.
    lb_all_blob = subprocess.run(["git", "show", f"{OUTPUT_REF}:{LEADERBOARD_ALL_PATH.as_posix()}"], capture_output=True)
    if lb_all_blob.returncode == 0:
        lb_raw = lb_all_blob.stdout.decode("utf8", "ignore")
    else:
        lb_blob = subprocess.run(["git", "show", f"{OUTPUT_REF}:{LEADERBOARD_PATH.as_posix()}"], capture_output=True)
        lb_raw = lb_blob.stdout.decode("utf8", "ignore") if lb_blob.returncode == 0 else None
    leaderboard = load_leaderboard(lb_raw, fallback_recent=state.get("recent"))
    saved_recent_visits, saved_top_visits = load_visit_lists(lb_raw, fallback_recent=state.get("recent"), fallback_top=state.get("top"))
    neon_recent_visits = pet_archive.load_recent_visits(LEADERBOARD_LIMIT) if pet_archive is not None else None
    neon_top_visits = pet_archive.load_top_visits(LEADERBOARD_LIMIT) if pet_archive is not None else None
    # Smooth migration for a live pet saved before decay tracking existed: start healthy today.
    has_activity = any(state.get("seen") or ()) or state["last_fed"] is not None or state["plays"] or state["feeds"]
    if has_activity and _clean_day(state.get("active_day")) is None and not _clean_decay(state.get("decay")):
        state["active_day"] = utc_day(now)
    owner = os.environ.get("GITHUB_REPOSITORY_OWNER", "wikiepeidia")
    lines_cache, lines_grew, active_repos, prev_extras_count, scanned_extras, merged_other_stamps = None, False, [], None, {}, []
    merged_state = None
    lines_reader = lines if lines is not None else (fetch_code_lines if stats is fetch_stats else None)
    actions_reader = actions if actions is not None else (fetch_action_runs if stats is fetch_stats else None)
    badges_reader = badges if badges is not None else (fetch_badges if stats is fetch_stats else None)
    contrib_reader = contrib if contrib is not None else (fetch_contrib_history if stats is fetch_stats else None)
    eat = code if code is not None else (code_lines if stats is fetch_stats else None)
    if badges_reader is not None:
        live_badges = badges_reader(owner)
        if live_badges is not None:
            cleaned_badges = _clean_badges(live_badges)
            if cleaned_badges:
                state["badges"] = cleaned_badges
            else:
                state.pop("badges", None)
    if lines_reader is not None:
        cache_blob = subprocess.run(["git", "show", f"{OUTPUT_REF}:{LINES_CACHE_PATH.as_posix()}"], capture_output=True)
        prev_cache = None
        if cache_blob.returncode == 0:
            try:
                prev_cache = json.loads(cache_blob.stdout)
            except ValueError:
                prev_cache = None
        prev_extras_count = _cache_extras_count(prev_cache)
        if lines_reader is fetch_code_lines:
            scan_kwargs = {"repo_out": active_repos, "extras_out": scanned_extras}
            raw_fn = getattr(lines_reader, "__wrapped__", lines_reader)
            if "merged_others_out" in raw_fn.__code__.co_varnames:
                scan_kwargs["merged_others_out"] = merged_other_stamps
            if "merged_state" in raw_fn.__code__.co_varnames:
                loaded_ms = pet_archive.load_state("merged_others") if pet_archive is not None else None
                if isinstance(loaded_ms, dict):
                    merged_state = dict(loaded_ms)
                    scan_kwargs["merged_state"] = merged_state
            scanned = lines_reader(owner, prev_cache, **scan_kwargs)
        else:
            scanned = lines_reader(owner, prev_cache)
        if scanned is not None:
            new_lines, lines_cache = scanned
            new_add, new_del = _clean_lines(new_lines)
            old_add, old_del = state["lines"]
            if isinstance(lines_cache, dict) and lines_cache.get("done") and lines_cache.get("version") != state.get("lines_version"):
                # The counting rules changed (version 2 stopped counting merges): a finished recount replaces the
                # old total once, even if it's lower, and from then on it only grows again
                state["lines"], state["lines_version"] = [new_add, new_del], lines_cache["version"]
            else:
                # Keep line totals monotonic even if a branch or repository is deleted later.
                state["lines"] = [max(old_add, new_add), max(old_del, new_del)]
            lines_grew = (old_add + old_del > 0) and (state["lines"][0] > old_add or state["lines"][1] > old_del)
        elif prev_cache is not None:
            lines_cache = prev_cache  # never wipe the cache on pet-output after a transient API hiccup
            merged_state = None
        else:
            merged_state = None
    mine = stats(owner)
    if not mine:
        # Owner stats failed: never stage merged-PR state this sweep, so the next successful scan re-discovers those
        # merges (their hashes aren't acknowledged) and still credits their activity days and streak.
        merged_state, merged_other_stamps = None, []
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
    contrib_data = None
    if contrib_reader is not None:
        try:
            contrib_data = contrib_reader(owner, datetime.fromtimestamp(today * DAY, timezone.utc).date())
        except Exception as error:
            print(f"::warning::Couldn't evaluate contribution momentum for Pet boost ({type(error).__name__}).")
            contrib_data = None
    _bonus_cache = {}

    def bonus_for(day_index):
        if contrib_data is None:
            return 0
        if day_index not in _bonus_cache:
            if isinstance(contrib_data, dict):
                _bonus_cache[day_index] = contrib_boost_bonus(contrib_data)
            elif (isinstance(contrib_data, (tuple, list)) and len(contrib_data) == 2
                  and isinstance(contrib_data[0], dict) and isinstance(contrib_data[1], date)):
                try:
                    as_of = datetime.fromtimestamp(day_index * DAY, timezone.utc).date()
                except (OverflowError, OSError, ValueError):
                    _bonus_cache[day_index] = 0
                else:
                    _bonus_cache[day_index] = contrib_boost_bonus(pa.contribution_metrics(contrib_data[0], contrib_data[1], as_of))
            else:
                _bonus_cache[day_index] = 0
        return _bonus_cache[day_index]

    reviews, owner_days = {}, set()
    owner_day = today
    prev_checked = state.get("checked")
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
    # Merging other people's PRs is real timestamped owner activity on that UTC day.
    # Newly-discovered PR IDs (from incremental `merged_oids` diff) use a 7-day overlap window instead of
    # `prev_checked` so a late/previously-missed merge can never lose streak credit when the review checkpoint moves.
    merged_other_days = set()
    if mine and merged_other_stamps:
        prev_ts = stamp_time(prev_checked) if prev_checked else float("inf")
        for item in merged_other_stamps:
            if isinstance(item, (tuple, list)) and len(item) >= 3:
                iso, is_new = item[1], bool(item[2])
            else:
                iso, is_new = item, False
            ts = stamp_time(iso)
            if not math.isfinite(ts) or ts > now:
                continue
            if (is_new and ts >= now - 7 * DAY) or (math.isfinite(prev_ts) and ts > prev_ts):
                # A late merge older than an already-advanced `active_day` can't rewrite history (record_activity is a
                # no-op for past days); the 7-day overlap covers the normal case where the scan lags the next visit.
                day = utc_day(ts)
                merged_other_days.add(day)
                reviews.setdefault(day, 0)
    issues = json.loads(ISSUES_PATH.read_text(encoding="utf8")) if ISSUES_PATH.exists() else []
    replies, visitors, codes, answered, paid_visits, new_recent_visits, new_top_visits = [], {}, {}, state.get("answered", []), [], [], []
    # Merge delayed visits and owner/review days in chronological UTC day order.
    events = [(day, 0, None) for day in reviews]
    for issue in issues:
        created = stamp_time(issue.get("createdAt"))
        visited = min(created, now) if math.isfinite(created) else now
        events.append((utc_day(visited), issue["number"], (issue, visited)))
    for day, _, visit in sorted(events):
        day_bonus = bonus_for(day)
        if visit is None:
            counts = mine[2] if day == owner_day else state.get("seen") or mine[2]
            if day == owner_day or reviews[day]:
                day_grown = grow(state, counts, mine[1], reviews[day], now=day * DAY, boost_bonus=day_bonus)
                grown += day_grown
                if day_grown == 0 and day in merged_other_days:
                    record_activity(state, day * DAY, boost_bonus=day_bonus)
            else:
                record_activity(state, day * DAY, boost_bonus=day_bonus)
            continue
        issue, visited = visit
        command = COMMAND.match(issue["title"])
        # A closed issue is listed so a visitor who closed theirs before the run still gets paid; nothing else on it
        closed = issue.get("state") == "CLOSED"
        # One the pet already answered was paid then, even if `answered` doesn't have it: runs before it existed
        # didn't keep one, so this week's old visits (#6, #14 on the live pet) would otherwise be paid again
        replied = closed and any(isinstance(comment, dict) and (comment.get("author") or {}).get("login") == BOT
                                 for comment in issue.get("comments") or ())
        if command and replied:
            continue
        if command and issue["number"] in answered:  # paid on a run whose close step failed: reply, don't pay again
            if not closed:
                replies.append([issue["number"], "This visit was already counted. Thanks for stopping by!"])
        elif command:
            login, (action, word) = issue["author"]["login"], read_command(command[1])
            # The owner's own note about the pet ("pet: card overflows", "pet: code bonus looks wrong"): leave it open
            if not action and closed or login == owner and (len(command[1].split()) > 3 or not action and len(word.split()) > 2):
                continue
            # Each lookup costs several API calls, so only valid commands get one, once per visitor.
            # Owner's own visits already have `mine` (and pay raw rolls with no multipliers), so no extra lookup.
            if action in ACTIONS and login not in visitors:
                if login.lower() == owner.lower():
                    visitors[login] = mine
                else:
                    spent = clock() - started
                    # A big sweep must finish inside the job timeout: full lookups first, then one-call estimates,
                    # then base XP. Anyone skipped still gets fed and told why.
                    if spent < QUICK_BUDGET:
                        visitors[login] = stats(login, full=spent < FULL_BUDGET)
                    else:
                        print(f"::warning::Out of lookup time ({spent:.0f}s); @{login} gets base XP.")
                        visitors[login] = None
            # Reading someone's code takes a few more seconds: only for `pet: code`, once per visitor
            if action == "code" and login not in codes:
                codes[login] = eat(login) if eat and clock() - started < QUICK_BUDGET else None
            visits_before = state["feeds"] + state["plays"]
            reply = apply(state, login, action or word, visited, visitors.get(login), codes.get(login), owner=owner,
                          boost_bonus=day_bonus)
            # A close typo still counts: say how it was read, so nobody wonders why "fed" fed the pet
            replies.append([issue["number"], f"🤭 Reading `pet: {word}` as `pet: {action}`. {reply}" if action and word else reply])
            if action:  # only a paid visit must never be paid twice; a no is simply said again
                answered.append(issue["number"])
            if state["feeds"] + state["plays"] > visits_before and state.get("recent"):
                entry = state["recent"][0]
                xp = _clean_xp(entry[4], allow_zero=True) if len(entry) >= 6 else None
                if xp is not None:
                    if xp > 0:
                        record_leaderboard(leaderboard, entry[0], xp, entry[2], entry[3])
                    crit_val = _clean_crit(entry[6]) if len(entry) > 6 else 1
                    pure_val = _entry_pure_xp(entry)
                    visit_rec = {
                        "issue": issue["number"],
                        "login": entry[0],
                        "action": entry[1],
                        "when": int(entry[2]),
                        "rank": entry[3],
                        "xp": xp,
                        "pure_xp": pure_val,
                        "treat": entry[5],
                        "crit": crit_val,
                    }
                    new_recent_visits.append(visit_rec)
                    if _is_top_eligible(visit_rec) and not (action == "code" and codes.get(login) is None):
                        new_top_visits.append(visit_rec)
                    paid_visits.append({
                        "issue": issue["number"],
                        "login": entry[0],
                        "action": entry[1],
                        "xp": str(xp),
                        "pure_xp": "" if pure_val is None else str(pure_val),
                        "treat": entry[5],
                        "rank": entry[3],
                        "visited_at": time.strftime(STAMP, time.gmtime(int(entry[2]))),
                        "crit": crit_val,
                    })
    if lines_grew:
        # Pushing new lines to a private repo or non-default branch also keeps the activity streak alive.
        record_activity(state, today * DAY, boost_bonus=bonus_for(today))
    if _clean_day(state.get("active_day")) == today and contrib_data is not None:
        # Top up today's momentum bonus if later contributions raised it after an earlier same-day sweep.
        record_activity(state, today * DAY, boost_bonus=bonus_for(today))
    # Extra GitHub activity XP (releases, PR/repo deployments, tags, packages, milestones, forks, watchers,
    # merged PRs, commit/issue/PR comments, discussions, gists, projects): paid passively at current_decay.
    # When private Neon Postgres baselines are available, sum independent positive per-category deltas so
    # deleting a release/tag never cancels a new comment or PR deployment. When owner stats fail (`mine is None`),
    # keep the previous settled baseline so unpaid deltas recover once stats return.
    extras_total = 0
    pending_baselines = None
    if isinstance(lines_cache, dict):
        cur_extras_count = _cache_extras_count(lines_cache)
        if mine is not None and cur_extras_count is not None:
            neon_baselines = pet_archive.load_baselines() if (scanned_extras and pet_archive is not None) else None
            if neon_baselines is not None and scanned_extras:
                if neon_baselines:
                    delta_by_type = {
                        k: max(0, _clean_count(cur) - _clean_count(neon_baselines.get(k)))
                        for k, cur in scanned_extras.items()
                    }
                    delta = {k: v for k, v in delta_by_type.items() if v > 0}
                else:
                    delta = max(0, sum(_clean_count(v) for v in scanned_extras.values()) - (prev_extras_count or 0))
                pending_baselines = {
                    k: max(_clean_count(neon_baselines.get(k)), _clean_count(cur))
                    for k, cur in scanned_extras.items()
                }
            else:
                delta = max(0, cur_extras_count - (prev_extras_count or 0))
            if delta:
                extras_total = grow_extras(state, delta, mine[1], now=now)
        elif mine is None:
            lines_cache = dict(lines_cache)
            lines_cache.pop("extras", None)
            if prev_extras_count is not None:
                lines_cache["extras_count"] = prev_extras_count
            else:
                lines_cache.pop("extras_count", None)
    # Multi-workflow passive XP from green GitHub Actions runs (including pet.yml).
    # Runs AFTER owner/visit activity settles so it pays at today's multiplier without ever preventing Pet Decay.
    action_xp, action_crit = 0, None
    if mine and actions_reader is not None:
        now_stamp = time.strftime(STAMP, time.gmtime(now))
        actions_since = state.get("actions_checked") or prev_checked
        if actions_since:
            # Persist the inherited checkpoint immediately so a failed first rollout never skips ahead on retry.
            state["actions_checked"] = actions_since
            since_ts = stamp_time(actions_since)
            if since_ts <= now:
                window_since = time.strftime(STAMP, time.gmtime(now - 7 * DAY)) if now - since_ts > 7 * DAY else actions_since
                if actions_reader is fetch_action_runs:
                    raw_cp = state.get("actions_checkpoints")
                    cp_map = {str(k): str(v) for k, v in raw_cp.items() if isinstance(k, str) and isinstance(v, str)} if isinstance(raw_cp, dict) else {}
                    found_runs = actions_reader(owner, window_since, now_stamp, repos=active_repos or None, checkpoints=cp_map)
                    if found_runs is not None:
                        if cp_map:
                            trimmed = sorted(cp_map.items(), key=lambda kv: stamp_time(kv[1]), reverse=True)[:30]
                            state["actions_checkpoints"] = dict(trimmed)
                        else:
                            state.pop("actions_checkpoints", None)
                else:
                    found_runs = actions_reader(owner, window_since, now_stamp)
                if found_runs is not None:
                    paid = max(0, int(found_runs))
                    if paid > 0:
                        action_xp, action_crit, _ = grow_actions(state, paid, mine[1], now=now)
                    state["actions_checked"] = now_stamp
                elif now - since_ts >= 7 * DAY:
                    state["actions_checked"] = now_stamp
                    state.pop("actions_checkpoints", None)
        else:
            state["actions_checked"] = now_stamp
    # Forget a paid visit only once its issue is closed: one left open (reply or close failed) is never paid twice.
    # A full list may leave older open issues out, so then forget nothing.
    still_open = {issue["number"] for issue in issues} if len(issues) < ISSUE_LIMIT else set(answered)
    state["answered"] = [n for n in answered[:-200] if n in still_open] + answered[-200:]
    if state.get("seen"):
        state["board"] = board(state["rank"], state["score"], state["seen"], state["xp"],
                               current_decay(state, now), state.get("lines"), owner_visit=True,
                               badges=state.get("badges"))
    # Persist newly paid visits into the durable outbox; pet.yml flushes them to Neon AFTER publishing pet-output,
    # so a failed publish never writes stale XP to Neon and a Neon outage retries cleanly on the next run.
    seen_issues = {v["issue"] for v in pending_archive}
    for visit in paid_visits:
        if visit["issue"] not in seen_issues:
            pending_archive.append(visit)
            seen_issues.add(visit["issue"])
    if not os.environ.get("DATABASE_URL") and len(pending_archive) > ARCHIVE_QUEUE_UNCONFIGURED_LIMIT:
        pending_archive = pending_archive[-ARCHIVE_QUEUE_UNCONFIGURED_LIMIT:]
    if pending_archive:
        state["archive_queue"] = pending_archive
    else:
        state.pop("archive_queue", None)
    pooled_visits = merge_visits(
        saved_recent_visits, saved_top_visits,
        neon_recent_visits or (), neon_top_visits or (),
        state.get("recent") or (), state.get("top") or (),
        new_recent_visits, new_top_visits,
    )
    recent_visits = sort_recent_visits(pooled_visits, limit=LEADERBOARD_LIMIT)
    top_visits = sort_top_visits(pooled_visits, limit=LEADERBOARD_LIMIT)
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state) + "\n", encoding="utf8")
    LEADERBOARD_ALL_PATH.write_text(
        json.dumps(dump_leaderboard(leaderboard, now, limit=None, top_visits=top_visits, recent_visits=recent_visits, include_issue=True), separators=(",", ":")) + "\n",
        encoding="utf8",
    )
    LEADERBOARD_PATH.write_text(
        json.dumps(dump_leaderboard(leaderboard, now, limit=LEADERBOARD_LIMIT, top_visits=top_visits, recent_visits=recent_visits), separators=(",", ":")) + "\n",
        encoding="utf8",
    )
    if lines_cache is not None:
        LINES_CACHE_PATH.write_text(json.dumps(lines_cache, separators=(",", ":")) + "\n", encoding="utf8")
    if pending_baselines:
        BASELINES_PATH.write_text(json.dumps(pending_baselines, separators=(",", ":")) + "\n", encoding="utf8")
    elif BASELINES_PATH.exists():
        BASELINES_PATH.unlink()
    if isinstance(merged_state, dict) and merged_state.get("owner"):
        MERGED_STATE_PATH.write_text(json.dumps(merged_state, separators=(",", ":")) + "\n", encoding="utf8")
    elif MERGED_STATE_PATH.exists():
        MERGED_STATE_PATH.unlink()
    SVG_PATH.write_text(pa.localize_svg_numbers(render(state, now)), encoding="utf8")
    REPLIES_PATH.write_text(json.dumps(replies, ensure_ascii=False) + "\n", encoding="utf8")
    crit_note = f" ({action_crit})" if action_crit else ""
    print(f"::notice::Pet: +{number(grown)} XP from activity, +{number(extras_total)} XP from extras, "
          f"+{number(action_xp)} XP from Actions passives{crit_note}, "
          f"{len(replies)} visit(s), level {level_number(level(state['xp']))}, {mood(state, now)}, "
          f"decay {decay_text(current_decay(state, now))}, lines {lines_bonus_text(state.get('lines'))}, "
          f"badges {badges_bonus_text(state.get('badges'))}.")


if __name__ == "__main__":
    main()
