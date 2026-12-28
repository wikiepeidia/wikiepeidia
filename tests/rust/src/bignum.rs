//! Compact scientific big-number arithmetic mirroring `.github/scripts/pet/bignum.py`.
//!
//! Represents non-negative integers up to astronomically large exponents (`10^(10^15)`+) in
//! O(1) memory (`m * 10^e` with `1.0 <= m < 10.0`, or canonical zero `m = 0.0, e = 0`).

use std::cmp::Ordering;
use std::error::Error;
use std::fmt;
use std::hash::{Hash, Hasher};
use std::ops::{Add, Mul};
use std::str::FromStr;

/// Exponent threshold above which JSON serializes as a compact scientific string instead of exact digits.
pub const COMPACT_EXP: i128 = 1000;

const LN10: f64 = std::f64::consts::LN_10;

/// Error returned when parsing a [`SciNum`] string fails.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ParseSciNumError {
    input: String,
}

impl fmt::Display for ParseSciNumError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "invalid scientific number: {:?}", self.input)
    }
}

impl Error for ParseSciNumError {}

/// Non-negative compact scientific big number (`m * 10^e`, `1 <= m < 10`, or canonical zero).
#[derive(Clone, Copy, Debug)]
pub struct SciNum {
    m: f64,
    e: i128,
}

impl SciNum {
    /// Canonical zero value.
    pub const ZERO: Self = Self { m: 0.0, e: 0 };

    /// Construct a normalized [`SciNum`] from mantissa `m` and base-10 exponent `e`.
    /// Non-finite, non-positive, or `< 1` values clamp to [`SciNum::ZERO`].
    #[must_use]
    pub fn new(m: f64, e: i128) -> Self {
        Self::norm(m, e)
    }

    /// Construct from an exact `u128` integer.
    #[must_use]
    pub fn from_u128(value: u128) -> Self {
        if value == 0 {
            return Self::ZERO;
        }
        Self::norm(value as f64, 0)
    }

    /// Construct from a base-10 logarithm (`10^log10_v`). Negative or non-finite values yield zero.
    #[must_use]
    pub fn from_log10(log10_v: f64) -> Self {
        if !log10_v.is_finite() || log10_v < 0.0 {
            return Self::ZERO;
        }
        let e = log10_v.floor() as i128;
        let frac = log10_v - (e as f64);
        Self::norm((frac * LN10).exp(), e)
    }

    #[inline]
    fn norm(mut m: f64, mut e: i128) -> Self {
        if !m.is_finite() || m <= 0.0 {
            return Self::ZERO;
        }
        if m >= 1e6 || m < 1e-6 {
            let shift = m.log10().floor() as i128;
            let shift_i32 = i32::try_from(shift).unwrap_or(0);
            m /= 10f64.powi(shift_i32);
            e = e.saturating_add(i128::from(shift_i32));
        }
        while m >= 10.0 {
            m *= 0.1;
            e = e.saturating_add(1);
        }
        while m < 1.0 {
            m *= 10.0;
            e = e.saturating_sub(1);
        }
        if e < 0 || !m.is_finite() {
            return Self::ZERO;
        }
        Self { m, e }
    }

    /// Normalized mantissa (`0.0` for zero, otherwise in `[1.0, 10.0)`).
    #[must_use]
    #[inline]
    pub const fn mantissa(self) -> f64 {
        self.m
    }

    /// Base-10 exponent (`0` for zero).
    #[must_use]
    #[inline]
    pub const fn exp(self) -> i128 {
        self.e
    }

    /// Whether the number equals zero.
    #[must_use]
    #[inline]
    pub fn is_zero(self) -> bool {
        self.m == 0.0
    }

    /// Approximate base-10 logarithm (`0.0` for zero).
    #[must_use]
    #[inline]
    pub fn log10(self) -> f64 {
        if self.m <= 0.0 {
            0.0
        } else {
            (self.e as f64) + self.m.log10()
        }
    }

    /// Exact-order addition (returns the larger operand when exponents differ by > 16).
    #[must_use]
    #[inline]
    pub fn saturating_add(self, other: Self) -> Self {
        if self.is_zero() {
            return other;
        }
        if other.is_zero() {
            return self;
        }
        let (hi, lo) = if self >= other {
            (self, other)
        } else {
            (other, self)
        };
        let diff = hi.e - lo.e;
        if diff > 16 {
            return hi;
        }
        Self::norm(hi.m + lo.m * 10f64.powi(-(diff as i32)), hi.e)
    }

    /// Saturating subtraction (floors at zero).
    #[must_use]
    #[inline]
    pub fn sub_sat(self, other: Self) -> Self {
        if other.is_zero() {
            return self;
        }
        if self <= other {
            return Self::ZERO;
        }
        let diff = self.e - other.e;
        if diff > 16 {
            return self;
        }
        Self::norm(self.m - other.m * 10f64.powi(-(diff as i32)), self.e)
    }

    /// Multiplication of two scientific numbers.
    #[must_use]
    #[inline]
    pub fn saturating_mul(self, other: Self) -> Self {
        if self.is_zero() || other.is_zero() {
            return Self::ZERO;
        }
        Self::norm(self.m * other.m, self.e.saturating_add(other.e))
    }

    /// Multiplication by a non-negative `f64` factor.
    #[must_use]
    #[inline]
    pub fn mul_f64(self, factor: f64) -> Self {
        if self.is_zero() || !factor.is_finite() || factor <= 0.0 {
            return Self::ZERO;
        }
        Self::from_log10(self.log10() + factor.log10())
    }

    /// Floor division (`None` when dividing by zero).
    #[must_use]
    #[inline]
    pub fn checked_div_floor(self, other: Self) -> Option<Self> {
        if other.is_zero() {
            return None;
        }
        if self.is_zero() || self < other {
            return Some(Self::ZERO);
        }
        let q = Self::norm(self.m / other.m, self.e - other.e);
        if q.e < 15 {
            let whole = (q.m * 10f64.powi(q.e as i32)).floor();
            return Some(Self::norm(whole, 0));
        }
        Some(q)
    }

    /// Integer square root (`floor(sqrt(self))`).
    #[must_use]
    #[inline]
    pub fn isqrt(self) -> Self {
        if self.is_zero() {
            return Self::ZERO;
        }
        if self.e < 15 {
            let exact = (self.m * 10f64.powi(self.e as i32)).floor().sqrt().floor();
            return Self::norm(exact, 0);
        }
        if self.e % 2 == 0 {
            Self::norm(self.m.sqrt(), self.e / 2)
        } else {
            Self::norm((self.m * 10.0).sqrt(), (self.e - 1) / 2)
        }
    }

    /// Byte length when serialized to `pet.json` (plain digits below `10^1000`, compact sci string above).
    #[must_use]
    pub fn to_compact_json_len(self) -> usize {
        if self.is_zero() {
            return 1;
        }
        if self.e < COMPACT_EXP {
            (self.e as usize) + 1
        } else {
            format!("{:.12}e+{}", self.m, self.e).len()
        }
    }

    /// Convert to `u128` when value fits within `0..10^38`.
    #[must_use]
    pub fn to_u128_approx(self) -> Option<u128> {
        if self.is_zero() {
            return Some(0);
        }
        if self.e > 38 {
            return None;
        }
        let val = self.m * 10f64.powi(self.e as i32);
        if !val.is_finite() || val >= (u128::MAX as f64) {
            None
        } else {
            Some(val.round() as u128)
        }
    }
}

impl Add for SciNum {
    type Output = Self;

    fn add(self, rhs: Self) -> Self::Output {
        self.saturating_add(rhs)
    }
}

impl Mul for SciNum {
    type Output = Self;

    fn mul(self, rhs: Self) -> Self::Output {
        self.saturating_mul(rhs)
    }
}

impl Default for SciNum {
    fn default() -> Self {
        Self::ZERO
    }
}

impl PartialEq for SciNum {
    fn eq(&self, other: &Self) -> bool {
        self.e == other.e && self.m.to_bits() == other.m.to_bits()
    }
}

impl Eq for SciNum {}

impl Hash for SciNum {
    fn hash<H: Hasher>(&self, state: &mut H) {
        self.e.hash(state);
        self.m.to_bits().hash(state);
    }
}

impl PartialOrd for SciNum {
    fn partial_cmp(&self, other: &Self) -> Option<Ordering> {
        Some(self.cmp(other))
    }
}

impl Ord for SciNum {
    fn cmp(&self, other: &Self) -> Ordering {
        match (self.is_zero(), other.is_zero()) {
            (true, true) => Ordering::Equal,
            (true, false) => Ordering::Less,
            (false, true) => Ordering::Greater,
            (false, false) => self
                .e
                .cmp(&other.e)
                .then_with(|| self.m.to_bits().cmp(&other.m.to_bits())),
        }
    }
}

impl fmt::Display for SciNum {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        if self.is_zero() {
            return f.write_str("0");
        }
        let raw = format!("{:.12}", self.m);
        let trimmed = raw.trim_end_matches('0').trim_end_matches('.');
        write!(f, "{trimmed}e+{}", self.e)
    }
}

impl FromStr for SciNum {
    type Err = ParseSciNumError;

    fn from_str(s: &str) -> Result<Self, Self::Err> {
        let trimmed = s.trim();
        if trimmed.is_empty() {
            return Err(ParseSciNumError {
                input: s.to_owned(),
            });
        }
        if trimmed == "0" {
            return Ok(Self::ZERO);
        }
        if trimmed.bytes().all(|b| b.is_ascii_digit()) {
            if trimmed.starts_with('0') {
                return Err(ParseSciNumError {
                    input: s.to_owned(),
                });
            }
            let exp = (trimmed.len() - 1) as i128;
            let lead_len = trimmed.len().min(16);
            let lead = &trimmed[..lead_len];
            let mant_str = if lead.len() == 1 {
                lead.to_owned()
            } else {
                format!("{}.{}", &lead[..1], &lead[1..])
            };
            let mant = mant_str.parse::<f64>().map_err(|_| ParseSciNumError {
                input: s.to_owned(),
            })?;
            return Ok(Self::norm(mant, exp));
        }
        let Some((mant_s, exp_s)) = trimmed.split_once(['e', 'E']) else {
            return Err(ParseSciNumError {
                input: s.to_owned(),
            });
        };
        let exp_clean = exp_s.strip_prefix('+').unwrap_or(exp_s);
        if exp_clean.is_empty() || !exp_clean.bytes().all(|b| b.is_ascii_digit()) {
            return Err(ParseSciNumError {
                input: s.to_owned(),
            });
        }
        let mant = mant_s.parse::<f64>().map_err(|_| ParseSciNumError {
            input: s.to_owned(),
        })?;
        if !mant.is_finite() || !(1.0..10.0).contains(&mant) {
            return Err(ParseSciNumError {
                input: s.to_owned(),
            });
        }
        let exp = exp_clean.parse::<i128>().map_err(|_| ParseSciNumError {
            input: s.to_owned(),
        })?;
        Ok(Self::norm(mant, exp))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::BTreeSet;

    #[test]
    fn zero_and_normalization_invariants() {
        assert_eq!(SciNum::ZERO, SciNum::new(0.0, 0));
        assert_eq!(SciNum::ZERO, SciNum::new(-5.0, 10));
        assert_eq!(SciNum::ZERO, SciNum::new(f64::NAN, 10));
        assert_eq!(SciNum::ZERO, SciNum::new(f64::INFINITY, 10));
        assert_eq!(SciNum::ZERO, SciNum::from_log10(-1.0));
        assert_eq!(SciNum::ZERO, SciNum::new(0.5, 0));

        let n = SciNum::new(125.0, 3);
        assert_eq!(n.exp(), 5);
        assert!((n.mantissa() - 1.25).abs() < 1e-12);
    }

    #[test]
    fn arithmetic_ordering_and_isqrt() {
        let a = SciNum::from_u128(1_000_000);
        let b = SciNum::from_u128(2_500_000);
        assert!(a < b);
        assert_eq!((a + b).to_u128_approx(), Some(3_500_000));
        assert_eq!((a * SciNum::from_u128(2)).to_u128_approx(), Some(2_000_000));
        assert_eq!(b.sub_sat(a).to_u128_approx(), Some(1_500_000));
        assert_eq!(a.sub_sat(b), SciNum::ZERO);
        assert_eq!(a.isqrt().to_u128_approx(), Some(1_000));

        // Giant exponents: 10^(10^12)
        let giant = SciNum::from_log10(1e12);
        assert_eq!(giant.exp(), 1_000_000_000_000);
        assert!(giant.to_compact_json_len() < 40);
        let root = giant.isqrt();
        assert_eq!(root.exp(), 500_000_000_000);
        assert_eq!(giant.checked_div_floor(SciNum::ZERO), None);
        let q = giant
            .checked_div_floor(SciNum::from_u128(10))
            .expect("non-zero divisor");
        assert_eq!(q.exp(), 999_999_999_999);
    }

    #[test]
    fn parse_display_and_btree_order_consistency() {
        let parsed: SciNum = "1.25e+5000".parse().expect("valid sci string");
        assert_eq!(parsed.exp(), 5000);
        assert_eq!(parsed.to_string(), "1.25e+5000");

        let big_digits = format!("9{}", "0".repeat(1200));
        let parsed_big: SciNum = big_digits.parse().expect("valid digit string");
        assert_eq!(parsed_big.exp(), 1200);
        assert!((parsed_big.mantissa() - 9.0).abs() < 1e-12);

        for bad in ["", " ", "01", "-5", "1e-5", "0e+5", "abc", "12e+5"] {
            assert!(bad.parse::<SciNum>().is_err(), "expected err for {bad:?}");
        }

        let mut set = BTreeSet::new();
        for v in [
            SciNum::from_log10(1e9),
            SciNum::ZERO,
            SciNum::from_u128(42),
            SciNum::from_log10(1e9),
        ] {
            set.insert(v);
        }
        let ordered: Vec<_> = set.into_iter().collect();
        assert_eq!(ordered.len(), 3);
        assert_eq!(ordered[0], SciNum::ZERO);
        assert!(ordered[0] < ordered[1] && ordered[1] < ordered[2]);
    }
}
