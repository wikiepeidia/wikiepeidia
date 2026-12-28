"""Canonical infinite-number readable formatter ported from chuchoagaran.github.io.

Single source of truth lives in `rust/src/infinite_number.rs` (shared by both the browser WASM
app and CI scripts via `metrics._rust`). Strictly Roblox / idle-game naming (`Sexdecillion`,
`Novemdecillion`, `Tresvigintillion`, `Trescentillion` / `Trecentillion`, `Millillion`–`Femtillion`).
"""

from __future__ import annotations

import math
from decimal import Decimal

from metrics import _rust

# Maximum exponent covered by upstream chuchoagaran.github.io (JS MAX_SAFE_INTEGER, inside Femtillion).
MAX_NAMED_EXPONENT = 2**53 - 1


def _int_log10(abs_int: int) -> int:
    """Exact floor(log10(abs_int)) for positive ints without float overflow or str-digit limits."""
    est = int((abs_int.bit_length() - 1) * 0.3010299956639812)
    while abs_int >= 10 ** (est + 1):
        est += 1
    while est > 0 and abs_int < 10 ** est:
        est -= 1
    return est


def get_tier1_root(number: int) -> str:
    """Return lowercase Latin root for 10..999 (unit + tens + hundreds), spelled the idle-game way."""
    return _rust.call("tier1_root", n=max(0, int(number)))


def get_tier1_name(index: int) -> str:
    """Return canonical Tier 1 English -illion name for 1-based group index (1..1000)."""
    return _rust.call("tier1_name", n=max(0, int(index)))


def get_tier_multiplier(chunk: int) -> str:
    """Return Roblox/Bowers-Munafo multiplier prefix for an upper-tier chunk (1..999)."""
    return _rust.call("tier_multiplier", n=max(0, int(chunk)))


def get_full_name_from_exponent(exponent: int) -> str:
    """Return the canonical English scale name for 10**exponent (matches chuchoagaran.github.io)."""
    exp = int(exponent)
    if exp < 3:
        return "Under a Thousand"
    if exp > MAX_NAMED_EXPONENT:
        return f"10^{exp:,}"
    return _rust.call("full_name_from_exp", exp=exp)


def _dec_to_mantissa_exp(dec: Decimal, extra_exp: int = 0) -> tuple[str, int] | None:
    """Extract lossless `(mantissa_str, exponent)` via `as_tuple()`, bypassing Decimal Emax/Emin."""
    if not dec.is_finite():
        return None
    sign_bit, digits, dec_exp = dec.as_tuple()
    assert isinstance(dec_exp, int)
    if not digits or not any(digits):
        return None
    # Keep up to 24 significant digits so half-up rounding never loses precision while keeping RPC tiny
    lead = digits[:24]
    drop = len(digits) - len(lead)
    sign = "-" if sign_bit else ""
    mant = sign + "".join(str(d) for d in lead)
    return mant, dec_exp + drop + extra_exp


def format_readable_sci(mantissa: int | float | Decimal, exponent: int) -> str:
    """Format mantissa * 10**exponent directly using full readable -illion names (works past 1e2999999)."""
    if isinstance(mantissa, bool):
        mantissa = int(mantissa)
    if isinstance(mantissa, float):
        if not math.isfinite(mantissa):
            return "0"
        dec = Decimal(str(mantissa))
    elif isinstance(mantissa, Decimal):
        dec = mantissa
    else:
        if mantissa == 0:
            return "0"
        neg = mantissa < 0
        mag = -mantissa if neg else mantissa
        exp = _int_log10(mag)
        shift = max(0, exp - 23)
        head = mag // (10 ** shift) if shift else mag
        return _rust.call("format_readable_sci", m=f"{'-' if neg else ''}{head}", e=str(shift + int(exponent)))

    parts = _dec_to_mantissa_exp(dec, extra_exp=int(exponent))
    if parts is None:
        return "0"
    m_str, e_val = parts
    return _rust.call("format_readable_sci", m=m_str, e=str(e_val))


def format_readable(value: int | float | Decimal, threshold: int = 100_000_000_000) -> str:
    """Format a number with commas below `threshold`, or full English -illion names above it."""
    if isinstance(value, bool):
        value = int(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            return "0"
        if value == 0:
            return "0"
        if threshold > 0 and abs(value) < threshold:
            text = f"{value:,.0f}"
            return "0" if text == "-0" else text
        return format_readable_sci(value, 0)
    if isinstance(value, Decimal):
        if not value.is_finite():
            return "0"
        if value == 0:
            return "0"
        if threshold > 0 and value.adjusted() <= _int_log10(threshold) and value.copy_abs() < threshold:
            text = f"{value:,.0f}"
            return "0" if text == "-0" else text
        return format_readable_sci(value, 0)
    if isinstance(value, int):
        if value == 0:
            return "0"
        if threshold > 0 and abs(value) < threshold:
            return f"{value:,}"
        return format_readable_sci(value, 0)
    return "0"
