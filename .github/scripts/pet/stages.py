"""Pet evolution stages, Infinite Scaled Cycles, and hunger/mood (delegates to single-source Rust `rank_engine`)."""

import math
from decimal import Decimal

from metrics import _rust, core, infinite_number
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


def _num_str(val):
    if isinstance(val, bignum.SciNum):
        return str(val)
    if isinstance(val, int):
        if val <= 0:
            return "0"
        if val.bit_length() > 3320:
            exp = infinite_number._int_log10(val)
            shift = max(0, exp - 14)
            head = str(val // (10 ** shift))
            return f"{head[0]}.{head[1:]}e+{exp}"
        return str(val)
    return str(val or 0)


def _from_raw(raw):
    parsed = bignum.parse(raw, allow_zero=True)
    return 0 if parsed is None else parsed


def number(value):
    return bignum.format_readable(value, threshold=1_000_000)


def exact_number(value):
    return bignum.format_readable(value, threshold=10**12)


def level_number(value):
    """Format pet levels with full digits up to 1 Billion so birthdate stages (e.g. 30,112,022) stay exact."""
    return bignum.format_readable(value, threshold=1_000_000_000)


def level(xp):
    return _from_raw(_rust.call("pet_level", xp=_num_str(xp)))


def stage_cycle(lv):
    """Return `(cycle, local_idx)` for Expanding Infinite Scaled Cycles via single-source Rust engine."""
    c, idx = _rust.call("pet_stage_cycle", lv=_num_str(lv))
    return int(c), int(idx)


def stage_progress(lv):
    """Smooth `[0.0, 0.9999]` fractional progress within the current stage for giant SciNum levels."""
    return float(_rust.call("pet_stage_progress", lv=_num_str(lv)))


def cycle_of(lv):
    return int(_rust.call("pet_cycle_of", lv=_num_str(lv)))


def cycle_badge(lv):
    return _rust.call("pet_cycle_badge", lv=_num_str(lv))


def stage_index(lv):
    cycle, local_idx = stage_cycle(lv)
    return (cycle - 1) * max(1, len(STAGES) - 1) + local_idx


def stage(lv):
    return STAGES[stage_cycle(lv)[1]][1:]


def hunger(state, now):
    last_fed = state.get("last_fed")
    return _rust.call("pet_hunger", last_fed=None if last_fed is None else float(last_fed), now=float(now))


def mood(state, now):
    tier = hunger(state, now)
    return "Waiting for its first snack" if tier is None else LOOKS[stage(level(state["xp"]))[1]][1][tier]
