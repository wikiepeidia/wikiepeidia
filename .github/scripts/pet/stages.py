"""Browser-safe pet evolution stages, country stages, Infinite Scaled Cycles, and hunger/mood lookups."""

import bisect
import math
from decimal import Decimal, localcontext
from pathlib import Path

from metrics import core, infinite_number
from pet import bignum

_CORE_STAGES = core.load_data("pet-stages.json")["stages"]
_COUNTRY_STAGES = core.load_data("pet-countries.json")["stages"]
_STAGES = sorted([*_CORE_STAGES, *_COUNTRY_STAGES], key=lambda s: int(Decimal(s["level"])))

STAGES = [(int(Decimal(s["level"])), s["emoji"], s["name"]) for s in _STAGES]
LOOKS = {s["name"]: (s["colour"], tuple(s["moods"])) for s in _STAGES}
ICONS = {s["name"]: s["icon"] for s in _STAGES if "icon" in s}
NATIVE_STAGES = frozenset(s["name"] for s in _STAGES if s.get("native"))
HUNGER = [6, 24, 72, math.inf]
CYCLE_SPAN = 10**12
CYCLE_STAGES = max(1, len(STAGES) - 1)
EVO_MAX_STAGES = CYCLE_STAGES

_STAGE_CACHE = (None, 0, ())
with localcontext() as _c2:
    _c2.prec = 60
    _LN10 = Decimal(10).ln()
    _LOG10_2 = Decimal(2).ln() / _LN10


def number(value):
    return bignum.format_readable(value, threshold=1_000_000)


def exact_number(value):
    return bignum.format_readable(value, threshold=10**12)


def level_number(value):
    """Format pet levels with full digits up to 1 Billion so birthdate stages (e.g. 30,112,022) stay exact."""
    return bignum.format_readable(value, threshold=1_000_000_000)


def level(xp):
    if isinstance(xp, bignum.SciNum):
        return bignum.isqrt(xp // 10)
    return math.isqrt(xp // 10)


def _stage_levels():
    global _STAGE_CACHE
    if _STAGE_CACHE[0] is not STAGES or _STAGE_CACHE[1] != len(STAGES):
        _STAGE_CACHE = (STAGES, len(STAGES), tuple(s[0] for s in STAGES))
    return _STAGE_CACHE[2]


def _cycle_log10(lv):
    if isinstance(lv, bignum.SciNum):
        return lv.log10(), lv.e
    bits = lv.bit_length()
    if bits <= 40_000:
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
        return log10_lv, exp10
    shift = bits - 128
    top = lv >> shift
    with localcontext() as ctx:
        ctx.prec = 60
        log10_lv = Decimal(top).ln() / _LN10 + Decimal(shift) * _LOG10_2
    exp10 = int(log10_lv)
    frac10 = log10_lv - exp10
    if frac10 < Decimal("1e-20") or frac10 > 1 - Decimal("1e-20"):
        near = exp10 + (1 if frac10 > Decimal("0.5") else 0)
        exp10 = near if lv >= 10 ** near else near - 1
        if log10_lv < exp10:
            log10_lv = Decimal(exp10)
    return log10_lv, exp10


def stage_cycle(lv):
    """Return (cycle, local_idx) for Expanding Infinite Scaled Cycles (zero XP reset, strictly monotonic).
    Cycle 1 (0..10^12-1) uses exact thresholds; Cycle c >= 2 spans W_c = 12 * 2^(c-1) digits in log10-space."""
    levels = _stage_levels()
    if lv <= 0 or len(levels) <= 1:
        return 1, 0
    if not isinstance(lv, bignum.SciNum) and lv < CYCLE_SPAN:
        return 1, max(0, bisect.bisect_right(levels, lv) - 1)
    log10_lv, exp10 = _cycle_log10(lv)
    if exp10 < 12:
        return 1, max(0, bisect.bisect_right(levels, int(lv)) - 1)
    cycle = (exp10 // 12 + 1).bit_length()
    start = 12 * ((1 << (cycle - 1)) - 1)
    width = 12 << (cycle - 1)
    with localcontext() as ctx:
        ctx.prec = max(40, len(str(exp10)) + 24)
        frac = max(Decimal(0), (log10_lv - Decimal(start)) / Decimal(width))
        per_cycle = max(1, len(levels) - 1)
        local_idx = 1 + min(per_cycle - 1, int(frac * per_cycle))
    return cycle, local_idx


def stage_progress(lv):
    """Smooth [0.0, 0.9999] fractional progress within the current evolution stage for giant SciNum levels."""
    levels = _stage_levels()
    if lv <= 0 or len(levels) <= 1:
        return 0.0
    log10_lv, exp10 = _cycle_log10(lv)
    if exp10 < 12:
        return 0.0
    cycle = (exp10 // 12 + 1).bit_length()
    start = 12 * ((1 << (cycle - 1)) - 1)
    width = 12 << (cycle - 1)
    per_cycle = max(1, len(levels) - 1)
    with localcontext() as ctx:
        ctx.prec = max(40, len(str(exp10)) + 24)
        pos = max(Decimal(0), (log10_lv - Decimal(start)) / Decimal(width)) * Decimal(per_cycle)
        frac = float(pos - int(pos))
    return min(0.9999, max(0.0, frac))


def cycle_of(lv):
    return stage_cycle(lv)[0]


def cycle_badge(lv):
    c = cycle_of(lv)
    if c <= 1:
        return ""
    return f"★{c:,}" if c < 1_000_000 else f"★{number(c)}"


def stage_index(lv):
    cycle, local_idx = stage_cycle(lv)
    return (cycle - 1) * max(1, len(STAGES) - 1) + local_idx


def stage(lv):
    return STAGES[stage_cycle(lv)[1]][1:]


def hunger(state, now):
    if state["last_fed"] is None:
        return None
    hours = (now - state["last_fed"]) / 3600
    return next(i for i, limit in enumerate(HUNGER) if hours < limit)


def mood(state, now):
    tier = hunger(state, now)
    return "Waiting for its first snack" if tier is None else LOOKS[stage(level(state["xp"]))[1]][1][tier]
