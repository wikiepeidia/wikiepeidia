"""Browser-safe pet XP, multiplier, decay/boost/streak, crit, badges, code-lines, and command rules."""

import calendar
import math
import random
import re
import sys
import time
import unicodedata
from decimal import Decimal, MAX_EMAX, localcontext
from difflib import get_close_matches

from metrics import infinite_number, rank_card
from pet import bignum, stages

if hasattr(sys, "set_int_max_str_digits"):
    sys.set_int_max_str_digits(0)

VISIT_ROLL = {"feed": (5, 15), "play": (1, 9)}
ACTIVITY_ROLL = ((1, 2), (2, 8), (2, 5), (2, 5), (5, 15), (10, 30))
VISIT_XP = {action: (lo + hi) // 2 for action, (lo, hi) in VISIT_ROLL.items()}
ACTIVITY_XP = tuple((lo + hi) // 2 for lo, hi in ACTIVITY_ROLL)
BOT = "github-actions"
ACTIONS = (*VISIT_ROLL, "code")
CODE_ROLL = (1, 3)
ACTION_RUN_ROLL = (1, 2)
ACTION_PASSIVE_DIV = 25
ACTION_CRIT_TIERS = ((0.05, "⚡ Lucky Crit!", 5),)
EXTRA_ACTIVITY_ROLLS = {
    "commit_comments": (1, 3), "issue_comments": (1, 3), "gist_comments": (1, 3),
    "discussion_comments": (1, 4), "pr_comments": (1, 4), "issue_thread_comments": (1, 4),
    "gists": (3, 9), "discussions": (3, 10),
    "watchers": (4, 12), "tags": (4, 12), "forks": (5, 16),
    "milestones": (6, 18), "projects_v2": (6, 18), "merged_prs": (6, 18),
    "merged_others_prs": (8, 24), "contributed_repos": (8, 24),
    "deployments": (10, 30), "packages": (12, 36), "releases": (15, 45),
    "created_repos": (25, 75),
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
BOOST_POLY_DEN = 20
BOOST_STEP = 2
STREAK_STEP = 3
MAX_CONTRIB_BOOST_BONUS = 8
MAX_BOOST_XP_EXP = 15_003
BOOST_MAX_POWER = 10**500
EVO_STEP = 100
BONUS_ONE = 10**8
SURGE_KNEE_NUM, SURGE_KNEE_DEN = 60, 1000
RESONANCE_K = Decimal("0.00095")
RESONANCE_BOOST_ALPHA = Decimal("0.16")
RESONANCE_START_DIGITS = Decimal(24)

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
    _LN10 = Decimal(10).ln()
    _LN2 = Decimal(2).ln()
    _LOG10_2 = _LN2 / _LN10
    _LOG10_BOOST_DEN = Decimal(BOOST_POLY_DEN).ln() / _LN10


def _evo_ratio(s):
    return EVO_STEP + s, EVO_STEP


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
    return bignum.parse(value, allow_zero=allow_zero)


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


def roll_crit(tiers=CRIT_TIERS):
    r, cutoff = random.random(), 0.0
    for chance, label, mult in tiers:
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
    if isinstance(lv, bignum.SciNum):
        return ((lv * lv) * num) // den
    return (BONUS_ONE + (BONUS_ONE // 1000) * lv + lv * lv) * num // den


def bonus_text(lv):
    bonus = level_bonus(lv)
    if isinstance(bonus, bignum.SciNum):
        return f"×{stages.number(bonus // BONUS_ONE)}"
    if bonus >= 10**12 * BONUS_ONE:
        return f"×{stages.number(bonus // BONUS_ONE)}"
    num, den = _evo_ratio(min(stages.stage_index(lv), stages.EVO_MAX_STAGES))
    step = ((BONUS_ONE // 1000) + 2 * lv + 1) * num // den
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
    n = BOOST_POLY_DEN + power
    den_sq = BOOST_POLY_DEN * BOOST_POLY_DEN
    if power <= 10**9:
        with localcontext() as ctx:
            ctx.prec = 50
            val = Decimal(n * n) / Decimal(den_sq)
            exp10 = val.adjusted()
            return val.scaleb(-exp10), exp10
    bits = n.bit_length()
    shift = max(0, bits - 128)
    top = n >> shift
    with localcontext() as ctx:
        ctx.prec = 60
        log10_n = Decimal(top).ln() / _LN10 + Decimal(shift) * _LOG10_2
        log10_val = Decimal(2) * (log10_n - _LOG10_BOOST_DEN)
        exp10 = int(log10_val)
        mantissa = Decimal(10) ** (log10_val - exp10)
        if mantissa >= 10:
            mantissa /= 10
            exp10 += 1
    return mantissa, exp10


def decay_multiplier_pair(decay_pct):
    dec = _clean_decay(decay_pct)
    if dec >= 0:
        return DECAY_MAX - dec, DECAY_MAX
    n = BOOST_POLY_DEN + min(-dec, BOOST_MAX_POWER)
    return n * n, BOOST_POLY_DEN * BOOST_POLY_DEN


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

    streak_part = 0 if current <= 0 else (1 if current < 7 else 2 if current < 21 else 3 if current < 60 else 4)
    if current < 2:
        record_part = 0
    elif (record and prev_longest > 0 and current > prev_longest) or (record and current >= 14):
        record_part = 3
    elif record or current >= longest:
        record_part = 2
    elif longest > 0 and current * 2 >= longest:
        record_part = 1
    else:
        record_part = 0
    avg_part = min(2, _avg_log2_bonus(metrics.get("avg_365"), 6) // 2)
    heat_type = str(metrics.get("heat_type") or "").strip().lower()
    palette_part = 2 if (active_30 >= 26 or heat_type == "inferno") else 1 if (active_30 >= 12 or heat_type == "on fire") else 0
    raw_darkness = metrics.get("heat_darkness_30")
    if isinstance(raw_darkness, int) and not isinstance(raw_darkness, bool) and raw_darkness >= 0:
        darkness = min(120, raw_darkness)
    elif isinstance(metrics.get("counts_30"), (list, tuple)) and metrics["counts_30"]:
        cleaned_30 = [_clean_nonneg_int(c) for c in metrics["counts_30"][:30]]
        dark_peak = max(max(cleaned_30, default=0), 4)
        darkness = sum(0 if c == 0 else 1 + min(3, (4 * c - 1) // dark_peak) for c in cleaned_30)
    else:
        darkness = 0
    darkness_part = 1 if darkness >= 48 else 0
    heat_part = 1 if (sum_30 // 30) >= 6 else 0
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


def raw_gain_parts(base, mult, lv, decay_pct=0, lines=None, badges=None, *, scale_div=1):
    """Return (raw_before_damp, raw_without_level_bonus) before smooth surge damping."""
    decay_num, decay_den = decay_multiplier_pair(decay_pct)
    if decay_num == 0 or base <= 0:
        return 0, 0
    div = max(1, int(scale_div or 1))
    base_mult = bignum.compact(int(base * mult)) if mult < Decimal("1e900") else bignum.SciNum.from_value(Decimal(base) * mult)
    ext_num = base_mult * decay_num * lines_bonus_num(lines) * badges_bonus_num(badges)
    ext_den = decay_den * LINES_ONE * BADGE_ONE * div
    raw_no_lv = bignum.compact(ext_num // ext_den)
    lv_b = level_bonus(lv)
    raw = bignum.compact((ext_num * lv_b) // (ext_den * BONUS_ONE))
    return raw, raw_no_lv


def damp_gain(raw, raw_no_lv, lv, *, scale_div=1, decay_pct=0):
    """Smoothly log-compress late-game surges above 6% of cur_xp, plus Cycle Prestige Resonance on active play."""
    if raw <= 0:
        return 0
    div = max(1, int(scale_div or 1))
    dec = _clean_decay(decay_pct)
    cur_xp = (lv * lv) * 10
    xp_knee = (cur_xp * SURGE_KNEE_NUM) // (SURGE_KNEE_DEN * div)
    if dec > 0:
        xp_knee = (xp_knee * (DECAY_MAX - dec)) // DECAY_MAX
    knee = raw_no_lv if raw_no_lv >= xp_knee else xp_knee
    if knee > 0 and raw > knee:
        use_sci = isinstance(raw, bignum.SciNum) or isinstance(knee, bignum.SciNum) or isinstance(cur_xp, bignum.SciNum)
        log10_raw = bignum.log10(raw)
        log10_knee = bignum.log10(knee)
        log10_xp = bignum.log10(cur_xp) if cur_xp > 0 else Decimal(0)
        with localcontext() as ctx:
            ctx.prec = max(60, len(str(int(log10_xp))) + 32)
            ln_ratio = max(Decimal(0), (log10_raw - log10_knee) * _LN10)
            # Cycle Prestige Resonance: scales digit growth gently with current digit depth D >= 24 (Cycle 2+)
            # on active, non-decaying, non-passive events so steady GitHub activity climbs cleanly to millions/trillions of digits.
            d_res = Decimal(0)
            if div == 1 and dec <= 0 and log10_xp > RESONANCE_START_DIGITS:
                ramp = min(Decimal(1), (log10_xp - RESONANCE_START_DIGITS) / RESONANCE_START_DIGITS)
                boost_fac = Decimal(1) + RESONANCE_BOOST_ALPHA * Decimal(1 + max(0, -dec)).ln() if dec < 0 else Decimal(1)
                d_res = RESONANCE_K * log10_xp * (Decimal(1) + ln_ratio / Decimal(8)).ln() * boost_fac * ramp
            log10_base = log10_knee + (Decimal(1) + ln_ratio).ln() / _LN10
            log10_out = log10_base + d_res
        if use_sci or log10_out >= bignum.COMPACT_EXP:
            return bignum.SciNum.from_log10(log10_out)
        if d_res == 0 and raw.bit_length() <= 6000 and knee.bit_length() <= 6000:
            knee_digits = (knee.bit_length() * 302) // 1000 + 1
            with localcontext() as ctx:
                ctx.prec = min(max(50, knee_digits + 25), 2000)
                ctx.Emax = min(MAX_EMAX, max(ctx.Emax, max(raw.bit_length(), knee.bit_length()) + 100))
                ctx.Emin = -ctx.Emax
                damped = Decimal(knee) * (Decimal(1) + (Decimal(raw) / Decimal(knee)).ln())
                return max(knee, int(damped))
        return bignum.compact(bignum.SciNum.from_log10(log10_out))
    return bignum.compact(raw)


def gain(base, mult, lv, decay_pct=0, lines=None, badges=None, *, scale_div=1):
    raw, raw_no_lv = raw_gain_parts(base, mult, lv, decay_pct, lines, badges, scale_div=scale_div)
    if raw == 0 and (decay_multiplier_pair(decay_pct)[0] == 0 or base <= 0):
        return 0
    out = damp_gain(raw, raw_no_lv, lv, scale_div=scale_div, decay_pct=decay_pct)
    return out if out > 1 else 1


def pure_gain(base, mult, decay_pct=0):
    if _clean_decay(decay_pct) == DECAY_MAX or base <= 0:
        return 0
    return max(1, int(base * mult))


def total_multiplier_text(score, counts, lv, decay_pct=0, lines=None, badges=None):
    decay_num, decay_den = decay_multiplier_pair(decay_pct)
    if decay_num == 0:
        return "×0.0"
    mult = multiplier(score, counts)
    lv_b = level_bonus(lv)
    ext_num = (bignum.compact(int(mult * 1000)) if mult < Decimal("1e900") else bignum.SciNum.from_value(mult * 1000))
    total_num = ext_num * lv_b * decay_num * lines_bonus_num(lines) * badges_bonus_num(badges)
    total_den = 1000 * BONUS_ONE * decay_den * LINES_ONE * BADGE_ONE
    if isinstance(total_num, bignum.SciNum):
        return f"×{stages.number(total_num // total_den)}"
    tenths = (total_num * 10 + total_den // 2) // total_den
    if tenths < 10_000:
        return f"×{tenths // 10}.{tenths % 10}"
    return f"×{stages.number(max(1000, (total_num + total_den // 2) // total_den))}"


def board(rank, score, counts, xp, decay_pct=0, lines=None, *, owner_visit=False, badges=None):
    mult, lv, decay_pct = multiplier(score, counts), stages.level(xp), _clean_decay(decay_pct)
    clean_lines, clean_badges = _clean_lines(lines), _clean_badges(badges)
    if owner_visit:
        dormant = decay_pct == DECAY_MAX
        damped = False
        pays = {action: "+0 to +0 XP" if dormant else " to ".join(f"+{stages.number(base)}" for base in rolls) + " XP"
                for action, rolls in VISIT_ROLL.items()}
        pays["code"] = f"Up to +{stages.number(0 if dormant else 1000 * CODE_ROLL[1])} XP / 1K lines"
    else:
        pays = {action: " to ".join(f"+{stages.number(gain(base, mult, lv, decay_pct, clean_lines, clean_badges))}" for base in rolls) + " XP"
                for action, rolls in VISIT_ROLL.items()}
        code_max = gain(1000 * CODE_ROLL[1], mult, lv, decay_pct, clean_lines, clean_badges)
        pays["code"] = f"Up to +{stages.number(code_max)} XP / 1K lines{' (before crits)' if code_max > 0 else ''}"
        damped = any(
            raw_gain_parts(base, mult, lv, decay_pct, clean_lines, clean_badges)[0]
            > gain(base, mult, lv, decay_pct, clean_lines, clean_badges)
            for base in (*(hi for _, hi in VISIT_ROLL.values()), 1000 * CODE_ROLL[1])
        )
    return {
        "rank": rank, "tier": rank_card.tier(rank, counts),
        "multiplier": times(mult),
        "total_multiplier": total_multiplier_text(score, counts, lv, decay_pct, clean_lines, clean_badges),
        "damped": damped,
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


def grow(state, counts, score, new_reviews=None, now=None, *, boost_bonus=0, lv=None):
    seen = state.get("seen") or [0] * len(ACTIVITY_XP)
    deltas = [max(0, current - best) for current, best in zip(counts, seen)]
    if new_reviews is not None and state.get("seen"):
        deltas[REVIEWS] = max(0, new_reviews)
    units = sum(roll(lo, hi, delta) for delta, (lo, hi) in zip(deltas, ACTIVITY_ROLL))
    state["seen"] = [max(current, best) for current, best in zip(counts, seen)]
    if units == 0:
        return 0
    decay_before, _ = record_activity(state, now, boost_bonus=boost_bonus)
    base_lv = stages.level(state["xp"]) if lv is None else lv
    gained = gain(units, multiplier(score, state["seen"]), base_lv, decay_before,
                  state.get("lines"), state.get("badges"))
    if gained > 0:
        _, crit_mult = roll_crit()
        gained = bignum.compact(gained * crit_mult)
    state["xp"] = bignum.compact(state["xp"] + gained)
    return gained


def grow_actions(state, run_count, score, now=None, *, lv=None):
    runs = max(0, int(run_count or 0))
    if runs == 0:
        return 0, None, 1
    units = roll(*ACTION_RUN_ROLL, runs)
    if units <= 0:
        return 0, None, 1
    base_lv = stages.level(state["xp"]) if lv is None else lv
    gained = gain(units, multiplier(score, state.get("seen") or ()), base_lv,
                  current_decay(state, now), state.get("lines"), state.get("badges"),
                  scale_div=ACTION_PASSIVE_DIV)
    if gained <= 0:
        return 0, None, 1
    crit_label, crit_mult = roll_crit(ACTION_CRIT_TIERS)
    gained = bignum.compact(gained * crit_mult)
    state["xp"] = bignum.compact(state["xp"] + gained)
    return gained, crit_label, crit_mult


def _cache_extras_count(cache):
    if not isinstance(cache, dict):
        return None
    if "extras_count" in cache:
        return _clean_count(cache.get("extras_count"))
    if isinstance(cache.get("extras"), dict):
        return sum(_clean_count(v) for v in cache["extras"].values())
    return None


def grow_extras(state, count, score, now=None, *, lv=None):
    if isinstance(count, dict):
        units = sum(roll(*EXTRA_ACTIVITY_ROLLS.get(k, EXTRA_ACTIVITY_ROLL), n)
                    for k, raw in count.items() if (n := _clean_count(raw)) > 0)
    else:
        n = _clean_count(count)
        units = roll(*EXTRA_ACTIVITY_ROLL, n) if n else 0
    if units <= 0:
        return 0
    base_lv = stages.level(state["xp"]) if lv is None else lv
    gained = gain(units, multiplier(score, state.get("seen") or ()), base_lv,
                  current_decay(state, now), state.get("lines"), state.get("badges"))
    if gained <= 0:
        return 0
    _, crit_mult = roll_crit()
    gained = bignum.compact(gained * crit_mult)
    state["xp"] = bignum.compact(state["xp"] + gained)
    return gained
