"""Conway–Wechsler scale names for the profile's compact number display.

Naming reference: chuchoagaran/chuchoagaran.github.io at f58fa4e2e9.
Integers and Decimals are normalized without converting their magnitude to float.
"""

from __future__ import annotations

import math
from decimal import Context, Decimal, ROUND_HALF_UP

# Each group of three digits in the illion index contributes one stem.
SHORT_STEMS = ("nilli", "milli", "billi", "trilli", "quadrilli",
               "quintilli", "sextilli", "septilli", "octilli", "nonilli")
UNITS = ("", "un", "duo", "tre", "quattuor", "quin", "se", "septe", "octo", "nove")
TENS = ("", "deci", "viginti", "triginta", "quadraginta", "quinquaginta",
        "sexaginta", "septuaginta", "octoginta", "nonaginta")
HUNDREDS = ("", "centi", "ducenti", "trecenti", "quadringenti", "quingenti",
            "sescenti", "septingenti", "octingenti", "nongenti")
TENS_FLAGS = ("", "N", "MS", "NS", "NS", "NS", "N", "N", "MX", "")
HUNDREDS_FLAGS = ("", "NX", "N", "NS", "NS", "NS", "N", "N", "MX", "")
MAX_NAMED_EXPONENT = 2**53 - 1


def _chunk_stem(chunk: int) -> str:
    if chunk < 10:
        return SHORT_STEMS[chunk]

    hundreds, remainder = divmod(chunk, 100)
    tens, units = divmod(remainder, 10)
    flags = TENS_FLAGS[tens] if tens else HUNDREDS_FLAGS[hundreds]
    unit = UNITS[units]
    if units == 3 and ("S" in flags or "X" in flags):
        unit += "s"
    elif units == 6:
        unit += "s" if "S" in flags else "x" if "X" in flags else ""
    elif units in (7, 9):
        unit += "m" if "M" in flags else "n" if "N" in flags else ""
    stem = unit + TENS[tens] + HUNDREDS[hundreds]
    return stem[:-1] + "illi"  # Every tens/hundreds stem ends in a vowel.


def get_tier1_name(index: int) -> str:
    """Name a 1-based engineering group (1 is Thousand)."""
    return get_full_name_from_exponent(index * 3) if index > 0 else ""


def get_milli_prefix(t2_index: int) -> str:
    """Leading Conway stem for a nonzero base-1000 chunk (1..999)."""
    return _chunk_stem(t2_index) if t2_index > 0 else ""


def get_full_name_from_exponent(exponent: int) -> str:
    """Name the short-scale group containing 10**exponent."""
    if exponent < 3:
        return "Under a Thousand"
    if exponent > MAX_NAMED_EXPONENT:
        return f"10^{exponent:,}"
    index = exponent // 3 - 1
    if index == 0:
        return "Thousand"
    stems = []
    while index:
        index, chunk = divmod(index, 1000)
        stems.append(_chunk_stem(chunk))
    return "".join(reversed(stems)).capitalize() + "on"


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
CAP_DISPLAY = format_readable_sci(999, 3003)  # "999 Millinillion"
