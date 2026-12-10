"""Canonical infinite-number readable formatter ported from chuchoagaran.github.io.

Supports Tier 1 (Thousand through Nongentinonagintanonillion, 10^3..10^3000) and
Tier 2 (Millillion through Noningentinonagintanonimilli..., 10^3003..10^2999999)
without IEEE-754 float overflow or Python int-to-str digit limits.
"""

from __future__ import annotations

import math
from decimal import Context, Decimal, ROUND_HALF_UP

BASICS = (
    "", "Thousand", "Million", "Billion", "Trillion", "Quadrillion",
    "Quintillion", "Sextillion", "Septillion", "Octillion", "Nonillion",
)

UNITS = ("", "Un", "Duo", "Tre", "Quattuor", "Quin", "Sex", "Septen", "Octo", "Novem")
TENS = ("", "Deci", "Viginti", "Triginta", "Quadraginta", "Quinquaginta",
        "Sexaginta", "Septuaginta", "Octoginta", "Nonaginta")
HUNDREDS = ("", "Centi", "Ducenti", "Trecenti", "Quadringenti", "Quingenti",
            "Sescenti", "Septingenti", "Octingenti", "Nongenti")
MILLI_ONES = ("", "un", "du", "tri", "quadri", "quin", "sex", "septi", "octi", "noni")

# Maximum exponent covered by Tier 1 + Tier 2 naming (suffix_index = 999,998).
MAX_NAMED_EXPONENT = 2_999_999


def get_tier1_name(index: int) -> str:
    """Return canonical Tier 1 English -illion name for 1-based group index (1..1000)."""
    if index <= 10:
        return BASICS[index] if 0 <= index < len(BASICS) else "Decillion"

    number = index - 1
    units = number % 10
    tens = (number // 10) % 10
    hundreds = (number // 100) % 10

    stem = UNITS[units] + TENS[tens] + HUNDREDS[hundreds]
    stem = stem.replace("ii", "i").replace("aa", "a").replace("oo", "o").replace("ao", "o")
    if stem and stem[-1].lower() in "aeiou":
        stem = stem[:-1]

    name = stem + "illion"
    return name[:1].upper() + name[1:].lower()


def get_milli_prefix(t2_index: int) -> str:
    """Return canonical Tier 2 milli-prefix for t2_index (1..999)."""
    if t2_index <= 0:
        return ""
    if t2_index == 1:
        return "milli"
    if t2_index < 10:
        return MILLI_ONES[t2_index] + "milli"

    ones = t2_index % 10
    tens = (t2_index // 10) % 10
    hundreds = (t2_index // 100) % 10

    prefix = MILLI_ONES[ones] + TENS[tens].lower() + HUNDREDS[hundreds].lower()
    prefix = prefix.replace("ii", "i").replace("aa", "a")
    return prefix + "milli"


def get_full_name_from_exponent(exponent: int) -> str:
    """Return the canonical English scale name for 10**exponent (matches chuchoagaran.github.io)."""
    if exponent < 3:
        return "Under a Thousand"

    suffix_index = exponent // 3 - 1
    if suffix_index < 1000:
        return get_tier1_name(suffix_index + 1)

    t2_index = suffix_index // 1000
    if t2_index >= 1000:
        return f"10^{exponent:,}"

    t1_index = suffix_index % 1000
    prefix = get_milli_prefix(t2_index)
    suffix = "llion" if t1_index == 0 else get_tier1_name(t1_index + 1).lower()

    name = prefix + suffix
    return name[:1].upper() + name[1:]


def _int_log10(abs_int: int) -> int:
    """Exact floor(log10(abs_int)) for positive ints without float overflow or str-digit limits."""
    est = int((abs_int.bit_length() - 1) * 0.3010299956639812)
    while abs_int >= 10 ** (est + 1):
        est += 1
    while est > 0 and abs_int < 10 ** est:
        est -= 1
    return est


def _normalize_decimal(dec: Decimal, extra_exp: int = 0) -> tuple[bool, Decimal, int] | None:
    """Extract (is_negative, scaled_decimal, group_exp) via as_tuple(), bypassing Decimal Emax/Emin."""
    if not dec.is_finite():
        return None
    sign_bit, digits, dec_exp = dec.as_tuple()
    assert isinstance(dec_exp, int)
    first_nz = 0
    while first_nz < len(digits) and digits[first_nz] == 0:
        first_nz += 1
    if first_nz == len(digits):
        return False, Decimal(0), 0
    sig = digits[first_nz:]
    total_exp = dec_exp + extra_exp + len(sig) - 1
    neg = bool(sign_bit)
    if total_exp < 3:
        if total_exp < -10:
            return False, Decimal(0), 0
        head = sig[:12]
        scaled = Decimal((0, head, total_exp - len(head) + 1))
        return neg, scaled, 0
    group_exp = (total_exp // 3) * 3
    head = sig[:10]
    scaled = Decimal((0, head, total_exp - group_exp - len(head) + 1))
    return neg, scaled, group_exp


def _decimal_parts(value: int | float | Decimal) -> tuple[bool, Decimal, int] | None:
    """Extract (is_negative, scaled_1_to_1000_decimal, group_exponent) or None if non-finite."""
    if isinstance(value, bool):
        value = int(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            return None
        return _normalize_decimal(Decimal(str(value)))
    if isinstance(value, Decimal):
        return _normalize_decimal(value)

    # Exact arbitrary-precision Python int
    if value == 0:
        return False, Decimal(0), 0
    neg = value < 0
    mag = -value if neg else value
    exp = _int_log10(mag)
    if exp < 3:
        return neg, Decimal(mag), 0
    group_exp = (exp // 3) * 3
    # Extract 6 significant digits below the group boundary so rounding is exact without str(huge_int)
    shift = max(0, group_exp - 6)
    head = mag // (10 ** shift)
    scaled = Decimal((0, Decimal(head).as_tuple().digits, shift - group_exp))
    return neg, scaled, group_exp


def _format_scaled(neg: bool, scaled: Decimal, group_exp: int) -> str:
    """Format a normalized (neg, scaled, group_exp) tuple with full English -illion names."""
    sign = "-" if neg else ""
    if group_exp < 3:
        rounded = int(scaled.to_integral_value(rounding=ROUND_HALF_UP))
        if rounded == 1000:
            return f"{sign}1 Thousand"
        return "0" if rounded == 0 else f"{sign}{rounded}"

    magnitude = group_exp + scaled.adjusted()
    precision = Context(prec=16, rounding=ROUND_HALF_UP)
    if magnitude > MAX_NAMED_EXPONENT:
        coefficient = scaled.scaleb(-scaled.adjusted(), context=precision)
        rounded = coefficient.quantize(Decimal(".1"), context=precision)
        if rounded == 10:
            rounded = Decimal(1)
            magnitude += 1
        return f"{sign}{rounded.normalize(context=precision):f}e{magnitude:,}"

    rounded = scaled.quantize(Decimal(".1"), context=precision)
    if rounded == 1000:
        rounded = Decimal(1)
        group_exp += 3
    rounded_magnitude = group_exp + rounded.adjusted()
    if rounded_magnitude > MAX_NAMED_EXPONENT:
        return f"{sign}1e{rounded_magnitude:,}"
    return f"{sign}{rounded.normalize(context=precision):f} {get_full_name_from_exponent(group_exp)}"


def format_readable(value: int | float | Decimal, threshold: int = 100_000_000_000) -> str:
    """Format a number with commas below `threshold`, or full English -illion names above it."""
    parts = _decimal_parts(value)
    if parts is None:
        return "0"

    neg, scaled, group_exp = parts
    if scaled == 0 and group_exp == 0:
        return "0"

    # Below threshold: render exact comma-separated integer
    if threshold > 0:
        if isinstance(value, (int, float)) and abs(value) < threshold:
            return f"{value:,.0f}" if isinstance(value, float) else f"{value:,}"
        if isinstance(value, Decimal) and group_exp <= _int_log10(threshold) and value.copy_abs() < threshold:
            return f"{value:,.0f}"

    return _format_scaled(neg, scaled, group_exp)


def format_readable_sci(mantissa: int | float | Decimal, exponent: int) -> str:
    """Format mantissa * 10**exponent directly using full readable -illion names (works past 1e2999999)."""
    if isinstance(mantissa, bool):
        mantissa = int(mantissa)
    if isinstance(mantissa, float):
        if not math.isfinite(mantissa):
            return "0"
        m = Decimal(str(mantissa))
    elif isinstance(mantissa, Decimal):
        m = mantissa
    else:
        m = Decimal(mantissa)

    parts = _normalize_decimal(m, extra_exp=exponent)
    if parts is None:
        return "0"
    neg, scaled, group_exp = parts
    if scaled == 0 and group_exp == 0:
        return "0"
    return _format_scaled(neg, scaled, group_exp)


# Canonical display value replacing "+∞" for mathematically unreachable rank levers (999 Mi).
CAP_DISPLAY = format_readable_sci(999, 3003)  # "999 Millillion"
