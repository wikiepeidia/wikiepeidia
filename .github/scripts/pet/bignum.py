"""Browser-safe compact big-number arithmetic for trillion-digit pet XP without JSON or RAM blowups.

Values below 10^1000 stay exact Python ints (preserving exact early/mid-game boundaries and pet.json
compatibility). At and above 10^1000, values promote seamlessly to SciNum(mantissa, exp) with 30
significant digits and an arbitrary-precision int exponent — keeping pet.json under ~2 KB even at
10^(10^15) (Femtillion) and keeping +, -, *, //, isqrt, log10, and SVG rendering O(1).
"""

from __future__ import annotations

import math
import re
from decimal import Context, Decimal, ROUND_HALF_UP, localcontext

from metrics import infinite_number

COMPACT_EXP = 1000
_COMPACT_LIMIT = 10 ** COMPACT_EXP
_COMPACT_BITS = _COMPACT_LIMIT.bit_length()
PREC = 30
WORK_PREC = 48
_WORK = Context(prec=WORK_PREC)

_INT_RE = re.compile(r"^(?:0|[1-9][0-9]*)$")
_SCI_RE = re.compile(r"^([1-9](?:\.[0-9]{1,60})?)[eE]\+?([0-9]{1,30})$")

with localcontext() as _init_ctx:
    _init_ctx.prec = 60
    _LN10 = Decimal(10).ln()
    _LOG10_2 = Decimal(2).ln() / _LN10
    _QUANT = Decimal(1).scaleb(-(PREC - 1))


def _norm(m: Decimal, e: int) -> tuple[Decimal, int]:
    if not m.is_finite() or m <= 0:
        return Decimal(0), 0
    adj = m.adjusted()
    e += adj
    if e < 0:
        return Decimal(0), 0
    scaled = m.scaleb(-adj, context=_WORK).quantize(_QUANT, rounding=ROUND_HALF_UP, context=_WORK)
    if scaled >= 10:
        scaled = _WORK.divide(scaled, Decimal(10)).quantize(_QUANT, rounding=ROUND_HALF_UP, context=_WORK)
        e += 1
    return scaled, e


class SciNum:
    """Non-negative scientific big number (mantissa in [1, 10) * 10**exp, or 0)."""

    __slots__ = ("m", "e")

    def __init__(self, m: Decimal, e: int = 0):
        nm, ne = _norm(m, int(e))
        object.__setattr__(self, "m", nm)
        object.__setattr__(self, "e", ne)

    def __setattr__(self, name, value):
        raise AttributeError("SciNum is immutable")

    @classmethod
    def from_log10(cls, log10_val: Decimal | float | int) -> SciNum:
        val = log10_val if isinstance(log10_val, Decimal) else Decimal(str(log10_val))
        if not val.is_finite() or val < 0:
            return ZERO
        e = int(val)
        frac = val - e
        return cls(_WORK.exp(_WORK.multiply(frac, _LN10)), e)

    @classmethod
    def from_value(cls, value) -> SciNum:
        if isinstance(value, SciNum):
            return value
        if isinstance(value, bool):
            value = int(value)
        if isinstance(value, int):
            if value <= 0:
                return ZERO
            bits = value.bit_length()
            if bits <= 3600:
                with localcontext() as ctx:
                    ctx.prec = max(WORK_PREC, (bits * 302) // 1000 + 20)
                    return cls(Decimal(value), 0)
            shift = bits - 160
            top = value >> shift
            with localcontext() as ctx:
                ctx.prec = max(60, len(str(bits)) + 40)
                return cls.from_log10(Decimal(top).ln() / _LN10 + Decimal(shift) * _LOG10_2)
        if isinstance(value, Decimal):
            return ZERO if not value.is_finite() or value <= 0 else cls(value, 0)
        if isinstance(value, float):
            if not math.isfinite(value) or value <= 0:
                return ZERO
            return cls(Decimal(str(value)), 0)
        if isinstance(value, str):
            parsed = parse(value, allow_zero=True)
            return ZERO if parsed is None else cls.from_value(parsed)
        raise TypeError(f"Unsupported SciNum value: {type(value).__name__}")

    def __bool__(self) -> bool:
        return self.m != 0

    def to_exact_int(self) -> int:
        if self.m == 0:
            return 0
        if self.e >= COMPACT_EXP:
            raise OverflowError(f"SciNum exponent {self.e} exceeds COMPACT_EXP={COMPACT_EXP}")
        with localcontext() as ctx:
            ctx.prec = COMPACT_EXP + 40
            return int(self.m.scaleb(self.e))

    def __int__(self) -> int:
        return self.to_exact_int()

    def to_sci_str(self) -> str:
        if self.m == 0:
            return "0"
        m_txt = f"{self.m:f}".rstrip("0").rstrip(".")
        return f"{m_txt}e+{self.e}"

    def __repr__(self) -> str:
        return f"SciNum({self.to_sci_str()})"

    def __str__(self) -> str:
        return self.to_sci_str()

    def log10(self) -> Decimal:
        if self.m == 0:
            raise ValueError("log10 of zero")
        ctx = _WORK if self.e < 10**15 else Context(prec=len(str(self.e)) + 32)
        return ctx.add(Decimal(self.e), ctx.divide(ctx.ln(self.m), _LN10))

    def isqrt(self) -> SciNum:
        if self.m == 0:
            return ZERO
        if self.e % 2 == 0:
            return SciNum(_WORK.sqrt(self.m), self.e // 2)
        return SciNum(_WORK.sqrt(_WORK.multiply(self.m, Decimal(10))), (self.e - 1) // 2)

    def __hash__(self) -> int:
        return hash(self.to_exact_int()) if self.e < COMPACT_EXP else hash((self.e, self.m))

    def _cmp_pair(self, other) -> tuple[SciNum, SciNum] | None:
        if isinstance(other, SciNum):
            return self, other
        if isinstance(other, (int, float, Decimal)) and not isinstance(other, bool):
            return self, SciNum.from_value(other)
        return None

    def __eq__(self, other) -> bool:
        if isinstance(other, bool):
            return False
        if isinstance(other, (int, float, Decimal)) and other < 0:
            return False
        pair = self._cmp_pair(other)
        if pair is None:
            return NotImplemented
        a, b = pair
        return a.e == b.e and a.m == b.m

    def __lt__(self, other) -> bool:
        if isinstance(other, (int, float, Decimal)) and not isinstance(other, bool) and other < 0:
            return False
        pair = self._cmp_pair(other)
        if pair is None:
            return NotImplemented
        a, b = pair
        if a.m == 0:
            return b.m != 0
        if b.m == 0:
            return False
        return (a.e, a.m) < (b.e, b.m)

    def __le__(self, other) -> bool:
        res = self.__lt__(other)
        return NotImplemented if res is NotImplemented else (res or self == other)

    def __gt__(self, other) -> bool:
        if isinstance(other, (int, float, Decimal)) and not isinstance(other, bool) and other < 0:
            return True
        pair = self._cmp_pair(other)
        if pair is None:
            return NotImplemented
        a, b = pair
        if b.m == 0:
            return a.m != 0
        if a.m == 0:
            return False
        return (a.e, a.m) > (b.e, b.m)

    def __ge__(self, other) -> bool:
        res = self.__gt__(other)
        return NotImplemented if res is NotImplemented else (res or self == other)

    def __add__(self, other):
        pair = self._cmp_pair(other)
        if pair is None:
            return NotImplemented
        a, b = pair
        if a.m == 0:
            return b
        if b.m == 0:
            return a
        hi, lo = (a, b) if (a.e, a.m) >= (b.e, b.m) else (b, a)
        diff = hi.e - lo.e
        if diff > PREC + 5:
            return hi
        return SciNum(_WORK.add(hi.m, lo.m.scaleb(-diff, context=_WORK)), hi.e)

    __radd__ = __add__

    def __sub__(self, other):
        pair = self._cmp_pair(other)
        if pair is None:
            return NotImplemented
        a, b = pair
        if b.m == 0:
            return a
        if a <= b:
            return ZERO
        diff = a.e - b.e
        if diff > PREC + 5:
            return a
        return SciNum(_WORK.subtract(a.m, b.m.scaleb(-diff, context=_WORK)), a.e)

    def __rsub__(self, other):
        pair = self._cmp_pair(other)
        if pair is None:
            return NotImplemented
        return pair[1].__sub__(pair[0])

    def __mul__(self, other):
        pair = self._cmp_pair(other)
        if pair is None:
            return NotImplemented
        a, b = pair
        if a.m == 0 or b.m == 0:
            return ZERO
        return SciNum(_WORK.multiply(a.m, b.m), a.e + b.e)

    __rmul__ = __mul__

    def __floordiv__(self, other):
        pair = self._cmp_pair(other)
        if pair is None:
            return NotImplemented
        a, b = pair
        if b.m == 0:
            raise ZeroDivisionError("SciNum division by zero")
        if a.m == 0 or a < b:
            return ZERO
        q = SciNum(_WORK.divide(a.m, b.m), a.e - b.e)
        if q.e < PREC:
            return SciNum(q.m.scaleb(q.e, context=_WORK).to_integral_value(rounding="ROUND_FLOOR", context=_WORK), 0)
        return q

    def __rfloordiv__(self, other):
        pair = self._cmp_pair(other)
        if pair is None:
            return NotImplemented
        return pair[1].__floordiv__(pair[0])


ZERO = SciNum(Decimal(0), 0)


def is_num(value) -> bool:
    return isinstance(value, SciNum) or (isinstance(value, int) and not isinstance(value, bool))


def compact(value):
    """Return exact int below 10^COMPACT_EXP, or SciNum at/above 10^COMPACT_EXP."""
    if isinstance(value, SciNum):
        return value.to_exact_int() if value.e < COMPACT_EXP else value
    if isinstance(value, int) and not isinstance(value, bool):
        if value <= 0:
            return 0
        if value.bit_length() >= _COMPACT_BITS and value >= _COMPACT_LIMIT:
            return SciNum.from_value(value)
        return value
    return compact(SciNum.from_value(value))


def parse(raw, *, allow_zero: bool = False):
    """Parse an int, SciNum, integer string, or scientific string into exact int (<10^1000) or SciNum."""
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, SciNum):
        return compact(raw) if (allow_zero or raw.m != 0) else None
    if isinstance(raw, int):
        if raw < 0 or (not allow_zero and raw == 0):
            return None
        return compact(raw)
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        if _INT_RE.match(text):
            if text == "0":
                return 0 if allow_zero else None
            if len(text) <= COMPACT_EXP:
                return int(text)
            lead = text[:PREC + 6]
            mant = Decimal(f"{lead[0]}.{lead[1:]}") if len(lead) > 1 else Decimal(lead)
            return SciNum(mant, len(text) - 1)
        match = _SCI_RE.match(text)
        if match:
            val = SciNum(Decimal(match.group(1)), int(match.group(2)))
            return compact(val) if (allow_zero or val.m != 0) else None
        return None
    if isinstance(raw, (float, Decimal)):
        if isinstance(raw, float) and not math.isfinite(raw):
            return None
        if isinstance(raw, Decimal) and not raw.is_finite():
            return None
        if raw < 0 or (not allow_zero and raw == 0):
            return None
        return compact(SciNum.from_value(int(raw) if raw < _COMPACT_LIMIT else raw))
    return None


def to_json(value):
    """Serialize exact int below 10^COMPACT_EXP as JSON int, or compact scientific string above."""
    val = compact(value)
    return val.to_sci_str() if isinstance(val, SciNum) else val


def to_text(value) -> str:
    """Serialize any pet XP value to a compact string (plain digits <10^1000, sci-string above)."""
    val = compact(value)
    return val.to_sci_str() if isinstance(val, SciNum) else str(val)


def log10(value) -> Decimal:
    if isinstance(value, SciNum):
        return value.log10()
    if value <= 0:
        raise ValueError("log10 of non-positive value")
    return SciNum.from_value(value).log10()


def isqrt(value):
    if isinstance(value, SciNum):
        return compact(value.isqrt())
    return math.isqrt(value)


def format_readable(value, *, threshold: int = 1_000_000) -> str:
    if isinstance(value, SciNum):
        return infinite_number.format_readable_sci(value.m, value.e)
    return infinite_number.format_readable(value, threshold=threshold)


def desc_key(value):
    """Descending sort key comparing mixed exact ints and SciNums in O(1) time."""
    if not value:
        return (1, Decimal(0), 0)
    if isinstance(value, SciNum):
        return (-value.e, -value.m, 0)
    s = SciNum.from_value(value)
    return (-s.e, -s.m, -value if value < _COMPACT_LIMIT else 0)
