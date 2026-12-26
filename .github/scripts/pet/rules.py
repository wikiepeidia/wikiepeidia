"""Browser-safe pet XP, multiplier, decay/boost/streak, crit, badges, code-lines, and command rules."""

import calendar
import math
import random
import re
import sys
import time
import unicodedata
from decimal import Decimal, localcontext
from difflib import get_close_matches
from functools import lru_cache

from metrics import infinite_number, rank_card
from pet import stages

if hasattr(sys, "set_int_max_str_digits"):
    sys.set_int_max_str_digits(0)

VISIT_ROLL = {"feed": (5, 15), "play": (1, 9)}
ACTIVITY_ROLL = ((1, 2), (2, 8), (2, 5), (2, 5), (5, 15), (10, 30))
VISIT_XP = {action: (lo + hi) // 2 for action, (lo, hi) in VISIT_ROLL.items()}
ACTIVITY_XP = tuple((lo + hi) // 2 for lo, hi in ACTIVITY_ROLL)
BOT = "github-actions"
ACTIONS = (*VISIT_ROLL, "code")
CODE_ROLL = (1, 3)
ACTION_RUN_ROLL = (1, 4)
EXTRA_ACTIVITY_ROLLS = {
    "commit_comments": (1, 5), "issue_comments": (1, 5), "gist_comments": (1, 5),
    "discussion_comments": (2, 6), "gists": (3, 9), "discussions": (3, 10),
    "watchers": (4, 12), "tags": (4, 12), "forks": (5, 16),
    "milestones": (6, 18), "projects_v2": (6, 18), "merged_prs": (6, 20),
    "merged_others_prs": (8, 24), "contributed_repos": (8, 24),
    "deployments": (10, 30), "packages": (12, 36), "releases": (15, 45),
}
EXTRA_ACTIVITY_ROLL = (3, 10)
CRIT_TIERS = (
    (0.0001, "🌌 Secret Ultra Lucky!", 240905),
    (0.001,  "🌈 Mythic Jackpot!", 1000),
    (0.01,   "💥 Mega Crit!", 50),
    (0.10,   "⚡ Lucky Crit!", 5),
)
CRIT_STYLES = ((240905, "ultra"), (1000, "mythic"), (50, "mega"), (5, "lucky"))
BADGE_ONE = 100
BADGE_WEIGHTS = {
    "quickdraw": (25,), "yolo": (25,),
    "heart-on-your-sleeve": (300,), "open-sourcerer": (300,),
    "pair-extraordinaire": (100, 300, 700, 1500),
    "galaxy-brain": (200, 600, 1500, 4000),
    "pull-shark": (100, 400, 1600, 6400),
    "starstruck": (300, 1500, 5000, 20000),
    "public-sponsor": (250,),
    "arctic-code-vault-contributor": (2500,),
    "mars-2020-contributor": (10000,),
}
BADGE_UNKNOWN_STEP = 100
ROLLS = 1000
REVIEWS = 3
STAMP = "%Y-%m-%dT%H:%M:%SZ"
RECENT = 10
LINES_ONE = 1_000_000
DAY = 86400
COOLDOWNS = {"feed": 3600, "play": 3600, "code": DAY}
DECAY_MAX = 10
BOOST_BASE = Decimal("1.10")
BOOST_STEP = 2
STREAK_STEP = 5
MAX_CONTRIB_BOOST_BONUS = 200
BOOST_SCALE = 10**6
MAX_BOOST_XP_EXP = 15_003
EVO_NUM, EVO_DEN = 21, 20
BONUS_ONE = 10**10

SOUNDS = {
    "feed": ["🍖 Nom nom", "🍕 Chomp", "🍪 Crunch", "🍜 Slurp", "🧁 Gulp"],
    "play": ["🎾 Boing", "🪀 Wheee", "🧶 Pounce", "🛝 Zoom", "🫧 Bloop"],
    "code": ["🍝 Slurp", "💾 Byte byte", "🤖 Beep boop", "📜 Munch", "🧑\u200d💻 Crunch"],
}
FOODS = ["🍖", "🍕", "🍪", "🍜", "🧁", "🍗", "🥩", "🍔", "🍎", "🍩", "🍣", "🥐", "🧀", "🍉", "🍓", "🥞", "🍙", "🌮"]
SPORTS = ["⚽", "🏀", "🏈", "⚾", "🎾", "🏐", "🏉", "🥏", "🎱", "🏓", "🏸", "🏒", "🪀", "🪁", "🛹", "🎳", "🥊", "🧶"]
COMMAND = re.compile(r"(?i)^\s*pet\s*[:：]\s*(.*)")
EMOJI_ACTIONS = {sound.split()[0]: action for action, sounds in SOUNDS.items() for sound in sounds}
EMOJI_ACTIONS |= dict.fromkeys([*FOODS, "🦴", "🥕"], "feed") | dict.fromkeys([*SPORTS, "🎮"], "play") | {"💻": "code"}
ALIASES = {
    "food": "feed", "eat": "feed", "snack": "feed", "treat": "feed", "nom": "feed",
    "fetch": "play", "ball": "play", "toy": "play", "choi": "play",
    "codes": "code", "codelines": "code", "lines": "code", "loc": "code", "commits": "code",
}
NEGATIONS = {"no", "not", "dont", "don", "never", "stop", "nope", "cannot", "cant", "wont", "doesnt", "didnt", "isnt",
             "shouldnt", "wouldnt", "couldnt"}
FEED_VI = r"\bcho (?:\w+ ){0,2}an\b"
NEGATED = re.compile(r"n t\b|\b(?:khong|đung)\b.*(?:" + FEED_VI + r"|\b(?:" + "|".join([*ACTIONS, *ALIASES]) + r")\b)")
WORD = r"[^\W_\u02bc\u115f\u1160\u3164\uffa0]+"
CONFUSED = (
    "🤔 The pet tilts its head.",
    "🙃 The pet sniffs your issue, sneezes, and waits.",
    "😹 The pet laughed so hard it forgot what it was doing.",
    "🦗 *cricket noises*",
)
STREAK_TIERS = (
    (1_000_000, "streak-9", ("rainbow", "gloss", "shimmer", "glow", "pulse")),
    (1_000,     "streak-8", ("rainbow", "gloss", "shimmer", "glow")),
    (365,       "streak-7", ("gradient", "gloss", "shimmer", "glow")),
    (100,       "streak-6", ("gradient", "gloss", "shimmer", "glow")),
    (69,        "streak-5", ("gradient", "gloss", "shimmer", "glow")),
    (30,        "streak-4", ("gradient", "gloss", "shimmer")),
    (10,        "streak-3", ("gradient", "gloss", "shimmer")),
    (5,         "streak-2", ("gradient", "gloss")),
    (2,         "streak-1", ("gradient", "gloss")),
)
NEW_PET = {"xp": 0, "feeds": 0, "plays": 0, "last_fed": None, "recent": [], "top": [],
           "decay": 0, "streak": 0, "active_day": None, "lines": [0, 0]}

with localcontext() as _ctx:
    _ctx.prec = 60
    _LOG10_BOOST = BOOST_BASE.ln() / Decimal(10).ln()


@lru_cache(maxsize=512)
def _evo_ratio(s):
    return EVO_NUM ** s, EVO_DEN ** s


def clean(counts):
    out = []
    for count in counts:
        try:
            out.append(max(0, int(count or 0)))
        except (TypeError, ValueError, OverflowError):
            out.append(0)
    return out


def stamp_time(iso):
    try:
        return calendar.timegm(time.strptime(iso, STAMP))
    except (TypeError, ValueError):
        return -math.inf


def utc_day(now):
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


def _clean_crit(value):
    if isinstance(value, bool):
        return 1
    try:
        parsed = int(value or 1)
    except (TypeError, ValueError, OverflowError):
        return 1
    return parsed if parsed > 1 else 1


def _clean_count(value):
    if isinstance(value, bool):
        return 0
    if isinstance(value, (int, float)):
        return max(0, int(value)) if math.isfinite(value) else 0
    try:
        return max(0, int(value))
    except (TypeError, ValueError, OverflowError):
        return 0


def _clean_xp(value, *, allow_zero=False):
    if isinstance(value, bool):
        return None
    try:
        parsed = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return parsed if (parsed >= 0 if allow_zero else parsed > 0) else None


def _clean_badges(value):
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


def _clean_lines(value):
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


def rank_multiplier(score):
    top = min(max(Decimal(str(score)), Decimal("1e-300")), Decimal(100))
    return (Decimal(100) / top) ** 8


def stats_multiplier(counts):
    units = sum(count * xp for count, xp in zip(clean(counts), ACTIVITY_XP))
    if units.bit_length() > 3000:
        return Decimal(units.bit_length()) * Decimal(2).log10()
    return (Decimal(10) + units).log10()


def multiplier(score, counts=()):
    return rank_multiplier(score) * stats_multiplier(counts)


def roll(lo, hi, n=1):
    rolled = min(n, ROLLS)
    return sum(random.randint(lo, hi) for _ in range(rolled)) + (n - rolled) * (lo + hi) // 2


def roll_crit():
    r, cutoff = random.random(), 0.0
    for chance, label, mult in CRIT_TIERS:
        cutoff += chance
        if r < cutoff:
            return label, mult
    return None, 1


def crit_style(mult):
    val = _clean_crit(mult)
    for threshold, style in CRIT_STYLES:
        if val >= threshold:
            return style
    return ""


def badges_bonus_num(badges):
    clean_map = _clean_badges(badges)
    if not clean_map:
        return BADGE_ONE
    bonus = 0
    for slug, tier in clean_map.items():
        weights = BADGE_WEIGHTS.get(slug)
        if weights:
            bonus += weights[tier - 1] if tier <= len(weights) else weights[-1] + (tier - len(weights)) * weights[-1]
        else:
            bonus += BADGE_UNKNOWN_STEP * tier
    return BADGE_ONE + bonus


def _fixed_bonus_text(num, one):
    if num >= 1_000_000 * one:
        return f"×{stages.number(num // one)}"
    places = 2 if num < 1_000 * one else 0
    scale = 10 ** places
    whole, part = divmod((num * scale + one // 2) // one, scale)
    if whole >= 1_000_000:
        return f"×{stages.number(whole)}"
    if whole >= 1_000 and places == 2:
        return f"×{whole:,}"
    return f"×{whole:,}" + (f".{part:0{places}d}" if places else "")


def badges_bonus_text(badges):
    return _fixed_bonus_text(badges_bonus_num(badges), BADGE_ONE)


def level_bonus(lv):
    num, den = _evo_ratio(min(stages.stage_index(lv), stages.EVO_MAX_STAGES))
    return (BONUS_ONE + 10**7 * lv + lv * lv) * num // den


def bonus_text(lv):
    bonus = level_bonus(lv)
    if bonus >= 10**12 * BONUS_ONE:
        return f"×{stages.number(bonus // BONUS_ONE)}"
    num, den = _evo_ratio(min(stages.stage_index(lv), stages.EVO_MAX_STAGES))
    step = (10**7 + 2 * lv + 1) * num // den
    places = 0
    while places < 3 and step * 10**places < BONUS_ONE:
        places += 1
    whole, part = divmod((bonus * 10**places + BONUS_ONE // 2) // BONUS_ONE, 10**places)
    return f"×{whole:,}" + (f".{part:0{places}d}" if places else "")


def times(mult):
    return f"×{mult:.1f}" if mult < Decimal("999.95") else f"×{stages.number(max(mult, 1000))}"


def streak_days_text(days):
    n = _clean_streak(days)
    return f"{n:,}d" if n < 1_000_000 else f"{stages.number(n)}-d"


def current_decay(state, now=None):
    base, last = _clean_decay(state.get("decay")), _clean_day(state.get("active_day"))
    if last is None or now is None:
        return base
    try:
        today = utc_day(now)
    except (TypeError, ValueError, OverflowError):
        return base
    return min(DECAY_MAX, base + max(0, today - last - 1))


def current_streak(state, now=None):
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


def _boost_sci(power):
    if power <= 500:
        with localcontext() as ctx:
            ctx.prec = 50
            val = BOOST_BASE ** power
            exp10 = val.adjusted()
            return val.scaleb(-exp10), exp10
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
    with localcontext() as ctx:
        ctx.prec = 60
        return Decimal(1), int(Decimal(power) * _LOG10_BOOST)


def decay_multiplier_pair(decay_pct):
    dec = _clean_decay(decay_pct)
    if dec >= 0:
        return DECAY_MAX - dec, DECAY_MAX
    power = -dec
    if power <= 500:
        with localcontext() as ctx:
            ctx.prec = 50
            return int((BOOST_BASE ** power * BOOST_SCALE).to_integral_value()), BOOST_SCALE
    mantissa, exp10 = _boost_sci(power)
    m_scaled = int((mantissa * BOOST_SCALE).to_integral_value())
    return m_scaled * (10 ** min(exp10, MAX_BOOST_XP_EXP)), BOOST_SCALE


def decay_text(decay_pct):
    dec = _clean_decay(decay_pct)
    if dec >= 0:
        whole, frac = divmod(DECAY_MAX - dec, DECAY_MAX)
        return f"×{whole}.{frac}"
    mantissa, exp10 = _boost_sci(-dec)
    if exp10 < 6:
        val = mantissa.scaleb(exp10)
        if exp10 < 2:
            rounded = val.quantize(Decimal("0.01"))
            return f"×{rounded:.2f}" if rounded < 100 else f"×{int(rounded):,}"
        whole = int(val.quantize(Decimal("1")))
        return f"×{stages.number(whole)}" if whole >= 1_000_000 else f"×{whole:,}"
    if exp10 > infinite_number.MAX_NAMED_EXPONENT:
        return f"×1e{infinite_number.format_readable(exp10, threshold=1_000_000)}"
    named = infinite_number.format_readable_sci(mantissa, exp10)
    if len(named) > 36:
        m_round = mantissa.quantize(Decimal("0.1"))
        if m_round >= 10:
            m_round, exp10 = Decimal(1), exp10 + 1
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
    if not isinstance(metrics, dict):
        return 0
    current = _clean_nonneg_int(metrics.get("current"))
    longest = max(current, _clean_nonneg_int(metrics.get("longest")))
    prev_longest = _clean_nonneg_int(metrics.get("prev_longest"))
    record = bool(metrics.get("record")) and current >= longest and current >= 2
    active_30 = min(30, _clean_nonneg_int(metrics.get("active_30")))
    sum_30 = _clean_nonneg_int(metrics.get("sum_30"))

    streak_part = 0 if current <= 0 else (1 if current == 1 else min(60, math.isqrt(current * 4)))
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
    avg_part = _avg_log2_bonus(metrics.get("avg_365"), 20)
    heat_type = str(metrics.get("heat_type") or "").strip().lower()
    palette_part = (7 if active_30 >= 30 else 5 if (active_30 >= 26 or heat_type == "inferno")
                    else 3 if active_30 >= 18 else 2 if (active_30 >= 10 or heat_type == "on fire") else 0)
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
    before = current_decay(state, now)
    if now is None:
        return before, before
    try:
        today = utc_day(now)
    except (TypeError, ValueError, OverflowError):
        return before, before
    last, bonus = _clean_day(state.get("active_day")), _clean_boost_bonus(boost_bonus)
    if last is not None and today <= last:
        raw_applied = state.get("day_bonus")
        if today == last and before < 0 and isinstance(raw_applied, int) and not isinstance(raw_applied, bool):
            applied = _clean_boost_bonus(raw_applied)
            target = bonus if current_streak(state, now) >= 2 else bonus // 2
            if target > applied:
                after = before - (target - applied)
                state["decay"], state["day_bonus"] = after, target
                return before, after
        return before, before
    if last is None and before == 0:
        after, new_streak, applied = 0, 0, None
    elif before > 0:
        after, new_streak, applied = before - 1, 0, None
    else:
        cur_streak = current_streak(state, now)
        if cur_streak >= 1 and last is not None and today == last + 1:
            new_streak, applied = cur_streak + 1, bonus
            after = before - (STREAK_STEP + applied)
        else:
            new_streak, applied = 1, bonus // 2
            after = before - (BOOST_STEP + applied)
    state["decay"], state["streak"], state["active_day"] = after, new_streak, today
    if applied is None:
        state.pop("day_bonus", None)
    else:
        state["day_bonus"] = applied
    return before, after


def lines_total(lines):
    added, removed = _clean_lines(lines)
    return added + removed


def lines_bonus_num(lines):
    total = lines_total(lines)
    return LINES_ONE + math.isqrt(total ** 3) // 1000


def lines_bonus_text(lines):
    return _fixed_bonus_text(lines_bonus_num(lines), LINES_ONE)


def gain(base, mult, lv, decay_pct=0, lines=None, badges=None):
    decay_num, decay_den = decay_multiplier_pair(decay_pct)
    if decay_num == 0 or base <= 0:
        return 0
    return max(1, int(base * mult) * level_bonus(lv) * decay_num * lines_bonus_num(lines) * badges_bonus_num(badges)
               // (BONUS_ONE * decay_den * LINES_ONE * BADGE_ONE))


def pure_gain(base, mult, decay_pct=0):
    if _clean_decay(decay_pct) == DECAY_MAX or base <= 0:
        return 0
    return max(1, int(base * mult))


def total_multiplier_text(score, counts, lv, decay_pct=0, lines=None, badges=None):
    decay_num, decay_den = decay_multiplier_pair(decay_pct)
    if decay_num == 0:
        return "×0.0"
    mult = multiplier(score, counts)
    total_num = int(mult * 1000) * level_bonus(lv) * decay_num * lines_bonus_num(lines) * badges_bonus_num(badges)
    total_den = 1000 * BONUS_ONE * decay_den * LINES_ONE * BADGE_ONE
    tenths = (total_num * 10 + total_den // 2) // total_den
    if tenths < 10_000:
        return f"×{tenths // 10}.{tenths % 10}"
    return f"×{stages.number(max(1000, (total_num + total_den // 2) // total_den))}"


def board(rank, score, counts, xp, decay_pct=0, lines=None, *, owner_visit=False, badges=None):
    mult, lv, decay_pct = multiplier(score, counts), stages.level(xp), _clean_decay(decay_pct)
    clean_lines, clean_badges = _clean_lines(lines), _clean_badges(badges)
    if owner_visit:
        dormant = decay_pct == DECAY_MAX
        pays = {action: "+0 to +0 XP" if dormant else " to ".join(f"+{stages.number(base)}" for base in rolls) + " XP"
                for action, rolls in VISIT_ROLL.items()}
        pays["code"] = f"Up to +{stages.number(0 if dormant else 1000 * CODE_ROLL[1])} XP / 1K lines"
    else:
        pays = {action: " to ".join(f"+{stages.number(gain(base, mult, lv, decay_pct, clean_lines, clean_badges))}" for base in rolls) + " XP"
                for action, rolls in VISIT_ROLL.items()}
        code_max = gain(1000 * CODE_ROLL[1], mult, lv, decay_pct, clean_lines, clean_badges)
        pays["code"] = f"Up to +{stages.number(code_max)} XP / 1K lines{' (before crits)' if code_max > 0 else ''}"
    return {
        "rank": rank, "tier": rank_card.tier(rank, counts),
        "multiplier": times(mult),
        "total_multiplier": total_multiplier_text(score, counts, lv, decay_pct, clean_lines, clean_badges),
        "rank_part": times(rank_multiplier(score)),
        "stats_part": times(stats_multiplier(counts)),
        "level_bonus": bonus_text(lv), "decay": decay_text(decay_pct),
        "lines_bonus": lines_bonus_text(clean_lines),
        "badges_bonus": badges_bonus_text(clean_badges),
        "counts": [f"{count:,}" for count in counts],
        **pays,
    }


def cooldowns(state, now):
    saved = state.get("cooldowns")
    state["cooldowns"] = {login: left for login, times in (saved.items() if isinstance(saved, dict) else ())
                          if isinstance(times, dict) and (left := {action: at for action, at in times.items() if action in COOLDOWNS
                                                                   and type(at) is int and now - COOLDOWNS[action] < at})}
    return state["cooldowns"]


def wait_text(seconds):
    hours, minutes = divmod(max(1, math.ceil(seconds / 60)), 60)
    return " ".join(f"{n} {unit}{'s' * (n != 1)}" for n, unit in ((hours, "hour"), (minutes, "minute")) if n)


def read_command(text):
    text = text[:80]
    shown = re.findall(WORD, unicodedata.normalize("NFKC", text).casefold())[:5]
    plain = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).casefold()
    words = re.findall(WORD, plain)[:5]
    quoted = " ".join(shown)[:30].strip()
    if NEGATIONS & set(shown) or NEGATED.search(" ".join(words)):
        return None, quoted
    named = [ALIASES.get(word, word) for word in words if ALIASES.get(word, word) in ACTIONS]
    if "code" in named:
        return "code", ""
    if re.search(FEED_VI, " ".join(words)):
        return "feed", ""
    exact = next(iter(named), None)
    if exact:
        return exact, ""
    found = [(text.find(sign), action) for sign, action in EMOJI_ACTIONS.items() if sign in text]
    if found:
        return min(found)[1], ""
    if words:
        squeezed = re.sub(r"(.)\1{2,}", r"\1\1", words[0]).translate(str.maketrans("0134", "olea"))
        close = get_close_matches(squeezed, [action for action in ACTIONS if action[0] == squeezed[0]], n=1, cutoff=0.7)
        if close:
            return close[0], words[0][:20]
    return None, quoted


def grow(state, counts, score, new_reviews=None, now=None, *, boost_bonus=0):
    seen = state.get("seen") or [0] * len(ACTIVITY_XP)
    deltas = [max(0, current - best) for current, best in zip(counts, seen)]
    if new_reviews is not None and state.get("seen"):
        deltas[REVIEWS] = max(0, new_reviews)
    units = sum(roll(lo, hi, delta) for delta, (lo, hi) in zip(deltas, ACTIVITY_ROLL))
    state["seen"] = [max(current, best) for current, best in zip(counts, seen)]
    if units == 0:
        return 0
    decay_before, _ = record_activity(state, now, boost_bonus=boost_bonus)
    gained = gain(units, multiplier(score, state["seen"]), stages.level(state["xp"]), decay_before,
                  state.get("lines"), state.get("badges"))
    if gained > 0:
        _, crit_mult = roll_crit()
        gained *= crit_mult
    state["xp"] += gained
    return gained


def grow_actions(state, run_count, score, now=None):
    runs = max(0, int(run_count or 0))
    if runs == 0:
        return 0, None, 1
    units = roll(*ACTION_RUN_ROLL, runs)
    if units <= 0:
        return 0, None, 1
    gained = gain(units, multiplier(score, state.get("seen") or ()), stages.level(state["xp"]),
                  current_decay(state, now), state.get("lines"), state.get("badges"))
    if gained <= 0:
        return 0, None, 1
    crit_label, crit_mult = roll_crit()
    gained *= crit_mult
    state["xp"] += gained
    return gained, crit_label, crit_mult


def _cache_extras_count(cache):
    if not isinstance(cache, dict):
        return None
    if "extras_count" in cache:
        return _clean_count(cache.get("extras_count"))
    if isinstance(cache.get("extras"), dict):
        return sum(_clean_count(v) for v in cache["extras"].values())
    return None


def grow_extras(state, count, score, now=None):
    if isinstance(count, dict):
        units = sum(roll(*EXTRA_ACTIVITY_ROLLS.get(k, EXTRA_ACTIVITY_ROLL), n)
                    for k, raw in count.items() if (n := _clean_count(raw)) > 0)
    else:
        n = _clean_count(count)
        units = roll(*EXTRA_ACTIVITY_ROLL, n) if n else 0
    if units <= 0:
        return 0
    gained = gain(units, multiplier(score, state.get("seen") or ()), stages.level(state["xp"]),
                  current_decay(state, now), state.get("lines"), state.get("badges"))
    if gained <= 0:
        return 0
    _, crit_mult = roll_crit()
    gained *= crit_mult
    state["xp"] += gained
    return gained
