"""Pet XP economy (delegated to single-source Rust `rank_engine`), decay/streak state, and command rules."""

import calendar
import math
import random
import re
import sys
import time
import unicodedata
from decimal import Decimal
from difflib import get_close_matches

from metrics import _rust, rank_card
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
EVO_STEP = 100
BONUS_ONE = 10**8
SURGE_KNEE_NUM, SURGE_KNEE_DEN = 60, 1000
RESONANCE_K = Decimal("0.0078")
RESONANCE_BOOST_ALPHA = Decimal("0.16")
RESONANCE_START_DIGITS = Decimal(12)
RESONANCE_PIVOT_DIGITS = Decimal(15_000)
RESONANCE_TAPER_EXP = Decimal("0.19")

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


def _clean_streak(value):
    if isinstance(value, bool):
        return 0
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError, OverflowError):
        return 0


def _clean_day(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _clean_day_bonus(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        return max(0, min(MAX_CONTRIB_BOOST_BONUS, int(value)))
    except (TypeError, ValueError, OverflowError):
        return None


def _clean_count(value):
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
        return max(1, int(value or 1))
    except (TypeError, ValueError, OverflowError):
        return 1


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
            clamped = min(100, tier)
            out[slug] = max(out.get(slug, 0), clamped)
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


def _badges_list(badges):
    return [[slug, tier] for slug, tier in _clean_badges(badges).items()]


def _mult_str(mult):
    if isinstance(mult, Decimal):
        return "0" if not mult.is_finite() or mult <= 0 else str(mult)
    if isinstance(mult, float):
        return "0" if not math.isfinite(mult) or mult <= 0 else repr(mult)
    return str(mult)


def _pad_counts(counts):
    cleaned = clean(counts)
    padded = (cleaned + [0] * 6)[:6]
    return [str(min(c, 10**36)) for c in padded]


def rank_multiplier(score):
    return Decimal(_rust.call("pet_rank_multiplier", score=float(score)))


def stats_multiplier(counts):
    cleaned = clean(counts)
    units = sum(c * xp for c, xp in zip(cleaned, ACTIVITY_XP))
    if units.bit_length() > 118:  # > u128::MAX (synthetic giant-int stress input)
        return Decimal(units.bit_length()) * Decimal(2).log10()
    return Decimal(str(_rust.call("pet_stats_multiplier", counts=_pad_counts(cleaned))))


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
    return _rust.call("pet_crit_style", mult=_clean_crit(mult))


def badges_bonus_num(badges):
    return int(_rust.call("pet_badges_bonus_num", badges=_badges_list(badges)))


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
    return stages._from_raw(_rust.call("pet_level_bonus", lv=stages._num_str(lv)))


def bonus_text(lv):
    return _rust.call("pet_bonus_text", lv=stages._num_str(lv))


def times(mult):
    return _rust.call("pet_times", mult=_mult_str(mult))


def streak_days_text(days):
    return _rust.call("pet_streak_days_text", days=_clean_streak(days))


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


def decay_multiplier_pair(decay_pct):
    n, d = _rust.call("pet_decay_pair", decay=_clean_decay(decay_pct))
    return int(n), int(d)


def decay_text(decay_pct):
    return _rust.call("pet_decay_text", decay=_clean_decay(decay_pct))


def contrib_boost_bonus(metrics):
    if not isinstance(metrics, dict):
        return 0
    return int(_rust.call("pet_contrib_boost_bonus", metrics={
        "current": _clean_count(metrics.get("current")),
        "longest": _clean_count(metrics.get("longest")),
        "prev_longest": _clean_count(metrics.get("prev_longest")),
        "record": bool(metrics.get("record")),
        "active_30": _clean_count(metrics.get("active_30")),
        "sum_30": str(_clean_count(metrics.get("sum_30"))),
        "heat_darkness_30": _clean_count(metrics.get("heat_darkness_30")),
        "heat_type": str(metrics.get("heat_type") or ""),
        "avg_365": float(metrics.get("avg_365") or 0.0) if math.isfinite(float(metrics.get("avg_365") or 0.0)) else 0.0,
    }))


def record_activity(state, now, *, boost_bonus=0):
    """Apply real GitHub activity on UTC day `now`. Returns `(decay_before, decay_after)`."""
    before = current_decay(state, now)
    bonus = max(0, min(MAX_CONTRIB_BOOST_BONUS, int(boost_bonus or 0))) if not isinstance(boost_bonus, bool) else 0
    if now is None:
        return before, before
    try:
        today = utc_day(now)
    except (TypeError, ValueError, OverflowError):
        return before, before
    last = _clean_day(state.get("active_day"))
    if last is not None and today <= last:
        if today == last and before < 0 and "day_bonus" in state:
            applied = _clean_day_bonus(state.get("day_bonus"))
            if applied is not None:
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
        streak_now = current_streak(state, now)
        if streak_now >= 1 and last == today - 1:
            after, new_streak, applied = before - (STREAK_STEP + bonus), streak_now + 1, bonus
        else:
            after, new_streak, applied = before - (BOOST_STEP + bonus // 2), 1, bonus // 2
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
    added, removed = _clean_lines(lines)
    return int(_rust.call("pet_lines_bonus_num", lines=[str(min(added, 10**36)), str(min(removed, 10**36))]))


def lines_bonus_text(lines):
    return _fixed_bonus_text(lines_bonus_num(lines), LINES_ONE)


def _gain_rpc(base, mult, lv, decay_pct=0, lines=None, badges=None, *, scale_div=1):
    added, removed = _clean_lines(lines)
    return _rust.call_raw(
        "pet_gain_parts",
        base=str(max(0, int(base))),
        mult=_mult_str(mult),
        lv=stages._num_str(lv),
        decay=_clean_decay(decay_pct),
        lines=[str(min(added, 10**36)), str(min(removed, 10**36))],
        badges=_badges_list(badges),
        scale_div=max(1, int(scale_div or 1)),
    )


def raw_gain_parts(base, mult, lv, decay_pct=0, lines=None, badges=None, *, scale_div=1):
    """Return `(raw_before_damp, raw_without_level_bonus)` via single-source Rust engine."""
    if _clean_decay(decay_pct) == DECAY_MAX or base <= 0:
        return 0, 0
    res = _gain_rpc(base, mult, lv, decay_pct, lines, badges, scale_div=scale_div)
    return stages._from_raw(res["raw"]), stages._from_raw(res["raw_no_lv"])


def gain(base, mult, lv, decay_pct=0, lines=None, badges=None, *, scale_div=1):
    if _clean_decay(decay_pct) == DECAY_MAX or base <= 0:
        return 0
    return stages._from_raw(_gain_rpc(base, mult, lv, decay_pct, lines, badges, scale_div=scale_div)["gain"])


def pure_gain(base, mult, decay_pct=0):
    if _clean_decay(decay_pct) == DECAY_MAX or base <= 0:
        return 0
    return stages._from_raw(_rust.call(
        "pet_pure_gain",
        base=str(max(0, int(base))),
        mult=_mult_str(mult),
        decay=_clean_decay(decay_pct),
    ))


def total_multiplier_text(score, counts, lv, decay_pct=0, lines=None, badges=None):
    added, removed = _clean_lines(lines)
    return _rust.call(
        "pet_total_multiplier_text",
        score=float(score),
        counts=_pad_counts(counts),
        lv=stages._num_str(lv),
        decay=_clean_decay(decay_pct),
        lines=[str(min(added, 10**36)), str(min(removed, 10**36))],
        badges=_badges_list(badges),
    )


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
            != gain(base, mult, lv, decay_pct, clean_lines, clean_badges)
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
