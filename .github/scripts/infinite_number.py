"""Canonical infinite-number readable formatter ported from chuchoagaran.github.io.

Uses the unified Roblox / idle-game naming system from chuchoagaran.github.io:
- Tier 1 (10^3..10^3000): standard dictionary short-scale names with Latin
  liaisons (Sexdecillion, Novemdecillion, Tresvigintillion, Trescentillion,
  Trecentillion).
- Tier 2+ (10^3003..10^9,007,199,254,740,991): Roblox EternityNum /
  Bowers-Munafo SI-style prefixes (Millillion, Micrillion, Nanillion,
  Picillion, Femtillion) without IEEE-754 float overflow or Python int-to-str
  digit limits.
"""

from __future__ import annotations

import math
from decimal import Context, Decimal, ROUND_HALF_UP

BASICS = (
    "", "Thousand", "Million", "Billion", "Trillion", "Quadrillion",
    "Quintillion", "Sextillion", "Septillion", "Octillion", "Nonillion",
)

TIER1_UNITS = ("", "un", "duo", "tre", "quattuor", "quin", "se", "septe", "octo", "nove")
TIER1_TENS = (
    "", "deci", "viginti", "triginta", "quadraginta", "quinquaginta",
    "sexaginta", "septuaginta", "octoginta", "nonaginta",
)
TIER1_TENS_FLAGS = ("", "N", "MS", "NS", "NS", "NS", "N", "N", "MX", "")
TIER1_HUNDREDS = (
    "", "centi", "ducenti", "trecenti", "quadringenti", "quingenti",
    "sescenti", "septingenti", "octingenti", "nongenti",
)
TIER1_HUNDREDS_FLAGS = ("", "NX", "N", "NS", "NS", "NS", "N", "N", "MX", "")

MILLI_ONES = ("", "un", "du", "tri", "quadri", "quin", "sex", "septi", "octi", "noni")
TIER_PREFIXES = ("", "milli", "micro", "nano", "pico", "femto")

# Maximum exponent covered by upstream chuchoagaran.github.io (JS MAX_SAFE_INTEGER, inside Femtillion).
MAX_NAMED_EXPONENT = 2**53 - 1


def _get_liaison(unit_digit: int, next_flags: str) -> str:
    if not next_flags:
        return ""
    if unit_digit == 3:
        return "s" if ("S" in next_flags or "X" in next_flags) else ""
    if unit_digit == 6:
        if "S" in next_flags:
            return "s"
        if "X" in next_flags:
            return "x"
        return ""
    if unit_digit in (7, 9):
        if "M" in next_flags:
            return "m"
        if "N" in next_flags:
            return "n"
        return ""
    return ""


# Roblox / dictionary spelling for -deci- with 6 or 9 in front, at every hundred (Sexdecicentillion), not Conway's
# Sedeci-/Novendeci-
DECI_UNITS = {6: "sex", 9: "novem"}


def get_tier1_root(number: int) -> str:
    """Return lowercase Latin root for 10..999 with dictionary Sexdeci-/Novemdeci- overrides."""
    units = number % 10
    tens = (number // 10) % 10
    hundreds = (number // 100) % 10
    if tens == 1 and units in DECI_UNITS:
        return DECI_UNITS[units] + TIER1_TENS[1] + TIER1_HUNDREDS[hundreds]

    next_flags = TIER1_TENS_FLAGS[tens] if tens > 0 else TIER1_HUNDREDS_FLAGS[hundreds]
    liaison = _get_liaison(units, next_flags) if units > 0 else ""
    return TIER1_UNITS[units] + liaison + TIER1_TENS[tens] + TIER1_HUNDREDS[hundreds]


def get_tier1_name(index: int) -> str:
    """Return canonical Tier 1 English -illion name for 1-based group index (1..1000)."""
    if index <= 0:
        return ""
    if index <= 10:
        return BASICS[index]

    stem = get_tier1_root(index - 1)
    if stem and stem[-1] in "ai":
        stem = stem[:-1]
    return stem[:1].upper() + stem[1:] + "illion"


def get_tier_multiplier(chunk: int) -> str:
    """Return Roblox/Bowers-Munafo multiplier prefix for an upper-tier chunk (1..999)."""
    if chunk <= 1:
        return ""
    if chunk < 10:
        return MILLI_ONES[chunk]
    return get_tier1_root(chunk)


def get_full_name_from_exponent(exponent: int) -> str:
    """Return the canonical English scale name for 10**exponent (matches chuchoagaran.github.io)."""
    if exponent < 3:
        return "Under a Thousand"
    if exponent > MAX_NAMED_EXPONENT:
        return f"10^{exponent:,}"

    suffix_index = exponent // 3 - 1
    if suffix_index < 1000:
        return get_tier1_name(suffix_index + 1)

    upper, low = divmod(suffix_index, 1000)
    parts: list[str] = []
    tier = 1
    while upper:
        upper, chunk = divmod(upper, 1000)
        if chunk:
            parts.append(get_tier_multiplier(chunk) + TIER_PREFIXES[tier])
        tier += 1

    name = "".join(reversed(parts))
    if low:
        name += get_tier1_name(low + 1).lower()
    else:
        name = name[:-1] + "illion"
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
            text = f"{value:,.0f}" if isinstance(value, float) else f"{value:,}"
            return "0" if text == "-0" else text
        if isinstance(value, Decimal) and group_exp <= _int_log10(threshold) and value.copy_abs() < threshold:
            text = f"{value:,.0f}"
            return "0" if text == "-0" else text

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
