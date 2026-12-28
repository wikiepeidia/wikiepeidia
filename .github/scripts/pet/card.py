"""README Virtual Pet SVG renderer (delegates directly to single-source Rust `rank_engine`)."""

import json
import math

from metrics import _rust, core
from pet import bignum, rules

TILE_W = 290
VISITORS_Y = 405
RAINBOW = ("#ef4444", "#f97316", "#eab308", "#22c55e", "#06b6d4", "#3b82f6", "#a855f7", "#ef4444")
STYLE = _rust.call("pet_style")


def _encode_state(obj):
    if isinstance(obj, bignum.SciNum):
        return str(obj)
    if isinstance(obj, bool) or obj is None or isinstance(obj, (str, float)):
        return obj
    if isinstance(obj, int):
        return str(bignum.compact(obj)) if abs(obj).bit_length() > 3320 else obj
    if isinstance(obj, dict):
        return {k: _encode_state(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_encode_state(v) for v in obj]
    return obj


def short(text, px=12, width=84):
    if not core._fit_width(text, px, width):
        return text
    while len(text) > 1 and core._fit_width(text + "…", px, width):
        text = text[:-1]
    return text + "…"


def _legacy_top(state):
    from pet import store
    rows = [
        list(r) for r in (state.get("recent") or ())
        if isinstance(r, (list, tuple)) and len(r) >= 5 and rules._clean_xp(r[4]) is not None
        and not store._is_fallback_snack(r[1], r[5] if len(r) > 5 else "")
    ]
    rows.sort(key=lambda r: (bignum.desc_key(rules._clean_xp(r[4])), store._valid_when(r[2])))
    return rows[:rules.RECENT]


def icon(name):
    return _rust.call("pet_icon", name=str(name))


def portrait(emoji, name):
    return _rust.call("pet_portrait", name=str(name))


def visit_date(when):
    if when is None or isinstance(when, bool):
        return ""
    try:
        val = float(when)
    except (TypeError, ValueError, OverflowError):
        return ""
    if not math.isfinite(val):
        return ""
    return _rust.call("pet_visit_date", when=val)


def lines_ratio_class(added, removed):
    a, r = rules._clean_lines((added, removed))
    return _rust.call("pet_lines_ratio_class", lines=[str(min(a, 10**36)), str(min(r, 10**36))])


def _hex_rgb(code):
    return int(code[1:3], 16), int(code[3:5], 16), int(code[5:7], 16)


def _wcag_contrast(a, b):
    return float(_rust.call("pet_wcag_contrast", a=list(a), b=list(b)))


def _bar_pct_ink(samples, glow, track_hex):
    ink, halo = _rust.call("pet_bar_pct_ink", samples=[list(s) for s in samples], glow=float(glow), track=track_hex)
    return ink, halo


def render(state, now, *, payout_decay=None, payout_streak=None):
    """Render `pet.svg` via the single-source Rust `rank_engine` (identical to browser WASM)."""
    state_json = json.dumps(_encode_state(state), ensure_ascii=False, separators=(",", ":"))
    return _rust.call(
        "render_pet_card",
        state_json=state_json,
        now=float(now),
        payout_decay=None if payout_decay is None else int(payout_decay),
        payout_streak=None if payout_streak is None else int(payout_streak),
    )
