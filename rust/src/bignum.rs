//! Compact scientific big-number arithmetic mirroring `.github/scripts/pet/bignum.py`.
//!
//! Represents non-negative integers up to astronomically large exponents (`10^(10^15)`+) in
//! O(1) memory (`m * 10^e` with `1.0 <= m < 10.0`, or canonical zero `m = 0.0, e = 0`).

use std::cmp::Ordering;
use std::error::Error;
use std::fmt::{self, Write as _};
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

/// Error returned when parsing a [`PetNum`] string fails.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ParsePetNumError {
    input: String,
}

impl fmt::Display for ParsePetNumError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "invalid pet number: {:?}", self.input)
    }
}

impl Error for ParsePetNumError {}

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
        // Lift subnormal floats into the normal range before `log10`/`powi` so `10^shift` never
        // underflows to `0.0` (which would divide by zero into `inf` and hang the scaling loop).
        if m < f64::MIN_POSITIVE {
            m *= 1e16;
            e = e.saturating_sub(16);
        }
        if m >= 1e6 || m < 1e-6 {
            let shift = m.log10().floor() as i128;
            let shift_i32 = i32::try_from(shift).unwrap_or(0);
            if shift_i32 < 0 {
                m *= 10f64.powi(-shift_i32);
            } else if shift_i32 > 0 {
                m /= 10f64.powi(shift_i32);
            }
            e = e.saturating_add(i128::from(shift_i32));
        }
        if !m.is_finite() || m <= 0.0 {
            return Self::ZERO;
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
        let trimmed = if raw.starts_with("10.") {
            "9.999999999999"
        } else {
            raw.trim_end_matches('0').trim_end_matches('.')
        };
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
            let mant = mant_str
                .parse::<f64>()
                .map_err(|_| ParseSciNumError {
                    input: s.to_owned(),
                })?
                .min(f64::from_bits(10.0_f64.to_bits() - 1));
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
        let mut mant = mant_s.parse::<f64>().map_err(|_| ParseSciNumError {
            input: s.to_owned(),
        })?;
        // Avoid rounding 9.9999999999999999e+E up to 10.0 (which would carry past 10^(E+1))
        if mant >= 10.0 && mant_s.starts_with("9.") {
            mant = f64::from_bits(10.0_f64.to_bits() - 1);
        }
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

const BIG_BASE: u64 = 1_000_000_000;
const BIG_BASE_U32: u32 = 1_000_000_000;

/// Arbitrary-precision non-negative integer stored in little-endian base-`10^9` limbs.
/// Used for exact arithmetic strictly below `10^1000` (1-to-1 with Python `int` below `COMPACT_EXP`).
#[derive(Clone, Debug, Default, Eq, PartialEq, Hash)]
pub struct BigUint {
    limbs: Vec<u32>,
}

impl BigUint {
    /// Canonical zero value.
    #[must_use]
    pub const fn zero() -> Self {
        Self { limbs: Vec::new() }
    }

    fn trim(&mut self) {
        while self.limbs.last() == Some(&0) {
            self.limbs.pop();
        }
    }

    /// Construct from `u128`.
    #[must_use]
    pub fn from_u128(mut v: u128) -> Self {
        let mut limbs = Vec::new();
        while v > 0 {
            limbs.push((v % u128::from(BIG_BASE)) as u32);
            v /= u128::from(BIG_BASE);
        }
        Self { limbs }
    }

    /// Parse an ASCII decimal digit string (empty or non-digits returns `None`).
    #[must_use]
    pub fn from_dec_str(s: &str) -> Option<Self> {
        if s.is_empty() || !s.bytes().all(|b| b.is_ascii_digit()) {
            return None;
        }
        let trimmed = s.trim_start_matches('0');
        if trimmed.is_empty() {
            return Some(Self::zero());
        }
        let mut limbs = Vec::with_capacity(trimmed.len().div_ceil(9));
        let mut end = trimmed.len();
        while end > 0 {
            let start = end.saturating_sub(9);
            let chunk = trimmed[start..end].parse::<u32>().ok()?;
            limbs.push(chunk);
            end = start;
        }
        let mut out = Self { limbs };
        out.trim();
        Some(out)
    }

    /// Convert to exact ASCII decimal digit string.
    #[must_use]
    pub fn to_dec_str(&self) -> String {
        let Some(&top) = self.limbs.last() else {
            return "0".to_owned();
        };
        let mut out = String::with_capacity(self.limbs.len() * 9);
        let _ = write!(out, "{top}");
        for &limb in self.limbs[..self.limbs.len() - 1].iter().rev() {
            let _ = write!(out, "{limb:09}");
        }
        out
    }

    /// Number of decimal digits (`1` for zero).
    #[must_use]
    pub fn dec_digits(&self) -> usize {
        let Some(&top) = self.limbs.last() else {
            return 1;
        };
        let mut top_d = 1usize;
        let mut t = top;
        while t >= 10 {
            t /= 10;
            top_d += 1;
        }
        (self.limbs.len() - 1) * 9 + top_d
    }

    /// Whether equal to zero.
    #[must_use]
    pub fn is_zero(&self) -> bool {
        self.limbs.is_empty()
    }

    /// Convert to exact `u128` if representable.
    #[must_use]
    pub fn to_u128(&self) -> Option<u128> {
        let mut acc = 0u128;
        for &limb in self.limbs.iter().rev() {
            acc = acc
                .checked_mul(u128::from(BIG_BASE))?
                .checked_add(u128::from(limb))?;
        }
        Some(acc)
    }

    /// Convert to [`SciNum`].
    #[must_use]
    pub fn to_scinum(&self) -> SciNum {
        if self.is_zero() {
            return SciNum::ZERO;
        }
        let s = self.to_dec_str();
        let exp = (s.len() - 1) as i128;
        let lead = &s[..s.len().min(16)];
        let mant_s = if lead.len() == 1 {
            lead.to_owned()
        } else {
            format!("{}.{}", &lead[..1], &lead[1..])
        };
        let mant = mant_s.parse::<f64>().unwrap_or(1.0);
        SciNum::new(mant, exp)
    }

    /// Convert a [`SciNum`] with `exp < 1000` into an exact floored [`BigUint`].
    #[must_use]
    pub fn from_scinum_floor(s: SciNum) -> Self {
        if s.is_zero() {
            return Self::zero();
        }
        let exp = s.exp().max(0) as usize;
        let formatted = format!("{:.14e}", s.mantissa());
        let coeff = formatted.split('e').next().unwrap_or("1");
        let digits: String = coeff.chars().filter(char::is_ascii_digit).collect();
        let target_len = exp + 1;
        let mut dec = String::with_capacity(target_len);
        if digits.len() >= target_len {
            dec.push_str(&digits[..target_len]);
        } else {
            dec.push_str(&digits);
            for _ in 0..(target_len - digits.len()) {
                dec.push('0');
            }
        }
        Self::from_dec_str(&dec).unwrap_or_else(Self::zero)
    }

    /// Addition.
    #[must_use]
    pub fn add(&self, other: &Self) -> Self {
        let n = self.limbs.len().max(other.limbs.len());
        let mut out = Vec::with_capacity(n + 1);
        let mut carry = 0u64;
        for i in 0..n {
            let a = u64::from(self.limbs.get(i).copied().unwrap_or(0));
            let b = u64::from(other.limbs.get(i).copied().unwrap_or(0));
            let sum = a + b + carry;
            out.push((sum % BIG_BASE) as u32);
            carry = sum / BIG_BASE;
        }
        if carry > 0 {
            out.push(carry as u32);
        }
        Self { limbs: out }
    }

    /// Add a `u64` scalar.
    #[must_use]
    pub fn add_u64(&self, rhs: u64) -> Self {
        self.add(&Self::from_u128(u128::from(rhs)))
    }

    /// Saturating subtraction (floors at zero).
    #[must_use]
    pub fn sub_sat(&self, other: &Self) -> Self {
        if self <= other {
            return Self::zero();
        }
        let mut out = Vec::with_capacity(self.limbs.len());
        let mut borrow = 0i64;
        for (i, &limb) in self.limbs.iter().enumerate() {
            let a = i64::from(limb);
            let b = i64::from(other.limbs.get(i).copied().unwrap_or(0));
            let mut diff = a - b - borrow;
            if diff < 0 {
                diff += BIG_BASE as i64;
                borrow = 1;
            } else {
                borrow = 0;
            }
            out.push(diff as u32);
        }
        let mut res = Self { limbs: out };
        res.trim();
        res
    }

    /// Multiply by a `u64` scalar.
    #[must_use]
    pub fn mul_u64(&self, factor: u64) -> Self {
        if factor == 0 || self.is_zero() {
            return Self::zero();
        }
        let mut out = Vec::with_capacity(self.limbs.len() + 2);
        let mut carry = 0u128;
        for &limb in &self.limbs {
            let prod = u128::from(limb) * u128::from(factor) + carry;
            out.push((prod % u128::from(BIG_BASE)) as u32);
            carry = prod / u128::from(BIG_BASE);
        }
        while carry > 0 {
            out.push((carry % u128::from(BIG_BASE)) as u32);
            carry /= u128::from(BIG_BASE);
        }
        let mut res = Self { limbs: out };
        res.trim();
        res
    }

    /// Multiply two `BigUint` values.
    #[must_use]
    pub fn mul(&self, other: &Self) -> Self {
        if self.is_zero() || other.is_zero() {
            return Self::zero();
        }
        let mut acc = vec![0u128; self.limbs.len() + other.limbs.len()];
        for (i, &a) in self.limbs.iter().enumerate() {
            for (j, &b) in other.limbs.iter().enumerate() {
                acc[i + j] += u128::from(a) * u128::from(b);
            }
        }
        let mut out = Vec::with_capacity(acc.len() + 1);
        let mut carry = 0u128;
        for v in acc {
            let sum = v + carry;
            out.push((sum % u128::from(BIG_BASE)) as u32);
            carry = sum / u128::from(BIG_BASE);
        }
        while carry > 0 {
            out.push((carry % u128::from(BIG_BASE)) as u32);
            carry /= u128::from(BIG_BASE);
        }
        let mut res = Self { limbs: out };
        res.trim();
        res
    }

    /// Exact floor division by a positive `u128` scalar.
    #[must_use]
    pub fn div_u128(&self, denom: u128) -> Self {
        if denom == 0 || self.is_zero() {
            return Self::zero();
        }
        let mut out = vec![0u32; self.limbs.len()];
        let mut rem = 0u128;
        for i in (0..self.limbs.len()).rev() {
            let cur = rem * u128::from(BIG_BASE) + u128::from(self.limbs[i]);
            out[i] = (cur / denom) as u32;
            rem = cur % denom;
        }
        let mut res = Self { limbs: out };
        res.trim();
        res
    }

    /// Compute `min(max_q, floor(self / denom))` exactly using `O(log max_q)` scalar multiplications.
    #[must_use]
    pub fn div_small_quot(&self, denom: &Self, max_q: u64) -> u64 {
        if denom.is_zero() || self.is_zero() {
            return 0;
        }
        let mut lo = 0u64;
        let mut hi = max_q;
        while lo < hi {
            let mid = lo + (hi - lo).div_ceil(2);
            if &denom.mul_u64(mid) <= self {
                lo = mid;
            } else {
                hi = mid - 1;
            }
        }
        lo
    }

    /// Shift left by `k` base-`10^9` limbs (`self * (10^9)^k`).
    fn shl_limbs(&self, k: usize) -> Self {
        if self.is_zero() || k == 0 {
            return self.clone();
        }
        let mut limbs = Vec::with_capacity(self.limbs.len() + k);
        limbs.resize(k, 0);
        limbs.extend_from_slice(&self.limbs);
        Self { limbs }
    }

    /// Exact integer square root (`floor(sqrt(self))`) via base-`10^9` pair-of-limbs longhand root.
    #[must_use]
    pub fn isqrt(&self) -> Self {
        if let Some(n) = self.to_u128() {
            if n < 2 {
                return Self::from_u128(n);
            }
            let mut x = 1u128 << ((128 - n.leading_zeros()).div_ceil(2));
            loop {
                let next = u128::midpoint(x, n / x);
                if next >= x {
                    return Self::from_u128(x);
                }
                x = next;
            }
        }
        let pairs = self.limbs.len().div_ceil(2);
        let mut root = Self::zero();
        let mut rem = Self::zero();
        for p in (0..pairs).rev() {
            let hi_l = u64::from(self.limbs.get(2 * p + 1).copied().unwrap_or(0));
            let lo_l = u64::from(self.limbs.get(2 * p).copied().unwrap_or(0));
            rem = rem.shl_limbs(2).add(&Self::from_u128(
                u128::from(hi_l) * u128::from(BIG_BASE) + u128::from(lo_l),
            ));
            // Find max d in 0..BIG_BASE such that (2 * root * BIG_BASE + d) * d <= rem
            let base_prefix = root.mul_u64(2).shl_limbs(1);
            let mut lo = 0u32;
            let mut hi = BIG_BASE_U32 - 1;
            while lo < hi {
                let mid = lo + (hi - lo).div_ceil(2);
                let cand = base_prefix.add_u64(u64::from(mid)).mul_u64(u64::from(mid));
                if cand <= rem {
                    lo = mid;
                } else {
                    hi = mid - 1;
                }
            }
            if lo > 0 {
                let sub = base_prefix.add_u64(u64::from(lo)).mul_u64(u64::from(lo));
                rem = rem.sub_sat(&sub);
            }
            root = root.shl_limbs(1).add_u64(u64::from(lo));
        }
        root
    }
}

impl PartialOrd for BigUint {
    fn partial_cmp(&self, other: &Self) -> Option<Ordering> {
        Some(self.cmp(other))
    }
}

impl Ord for BigUint {
    fn cmp(&self, other: &Self) -> Ordering {
        self.limbs.len().cmp(&other.limbs.len()).then_with(|| {
            for (a, b) in self.limbs.iter().rev().zip(other.limbs.iter().rev()) {
                match a.cmp(b) {
                    Ordering::Equal => {}
                    ord => return ord,
                }
            }
            Ordering::Equal
        })
    }
}

/// Hybrid exact-or-scientific non-negative big number matching `.github/scripts/pet/bignum.py`:
/// - `Int(BigUint)` for ALL exact integers strictly below `10^1000` (`COMPACT_EXP = 1000`)
/// - `Sci(SciNum)` for values `>= 10^1000` (disjoint ranges -> strictly transitive `Eq`/`Ord`)
#[derive(Clone, Debug)]
pub enum PetNum {
    /// Exact non-negative integer strictly `< 10^1000`.
    Int(BigUint),
    /// Compact scientific big number `>= 10^1000`.
    Sci(SciNum),
}

impl PetNum {
    /// Canonical zero value.
    #[must_use]
    pub const fn zero() -> Self {
        Self::Int(BigUint::zero())
    }

    /// Construct from `u128`.
    #[must_use]
    pub fn from_u128(value: u128) -> Self {
        Self::Int(BigUint::from_u128(value))
    }

    /// Compact a [`BigUint`] into `Int` (`< 10^1000`) or `Sci` (`>= 10^1000`).
    #[must_use]
    pub fn from_big(value: BigUint) -> Self {
        if value.dec_digits() > (COMPACT_EXP as usize) {
            Self::Sci(value.to_scinum())
        } else {
            Self::Int(value)
        }
    }

    /// Convert a [`SciNum`] into [`PetNum`], preserving the `< 10^1000` vs `>= 10^1000` invariant.
    #[must_use]
    pub fn from_scinum(s: SciNum) -> Self {
        if s.is_zero() {
            Self::zero()
        } else if s.exp() < COMPACT_EXP {
            Self::Int(BigUint::from_scinum_floor(s))
        } else {
            Self::Sci(s)
        }
    }

    /// Construct from `10^log10_v`.
    #[must_use]
    pub fn from_log10(log10_v: f64) -> Self {
        Self::from_scinum(SciNum::from_log10(log10_v))
    }

    /// Parse a raw JSON number or scientific string (e.g. `"5000"`, 367-digit int, `"9.9e0"`,
    /// `"1.2e+5000"`), truncating any fractional part toward zero like Python's `pet/bignum.py`.
    #[must_use]
    pub fn parse_raw(raw: &str) -> Option<Self> {
        let trimmed = raw.trim();
        if trimmed.is_empty() || trimmed.starts_with('-') {
            return None;
        }
        let body = trimmed.strip_prefix('+').unwrap_or(trimmed);
        if body.is_empty() {
            return None;
        }
        if body.bytes().all(|b| b.is_ascii_digit()) {
            let clean = body.trim_start_matches('0');
            if clean.is_empty() {
                return Some(Self::zero());
            }
            if clean.len() <= (COMPACT_EXP as usize) {
                return BigUint::from_dec_str(clean).map(Self::Int);
            }
            return clean.parse::<SciNum>().ok().map(Self::Sci);
        }
        // Parse decimal / scientific notation `[int][.frac][e[+-]exp]` with exact floor truncation
        let (mant_part, exp_val) = match body.split_once(['e', 'E']) {
            Some((m, e_s)) => (m, e_s.parse::<i128>().ok()?),
            None => (body, 0i128),
        };
        let (int_s, frac_s) = mant_part.split_once('.').unwrap_or((mant_part, ""));
        if (int_s.is_empty() && frac_s.is_empty())
            || !int_s.bytes().all(|b| b.is_ascii_digit())
            || !frac_s.bytes().all(|b| b.is_ascii_digit())
        {
            return None;
        }
        let mut digits = String::with_capacity(int_s.len() + frac_s.len());
        digits.push_str(int_s);
        digits.push_str(frac_s);
        let Some(first_nz) = digits.bytes().position(|b| b != b'0') else {
            return Some(Self::zero());
        };
        let sig = &digits[first_nz..];
        let shift = (int_s.len() as i128) - (first_nz as i128) - 1;
        let Some(total_exp) = shift.checked_add(exp_val) else {
            return if exp_val < 0 {
                Some(Self::zero())
            } else {
                None
            };
        };
        if total_exp < 0 {
            return Some(Self::zero());
        }
        if total_exp < COMPACT_EXP {
            let keep = (total_exp as usize) + 1;
            let mut dec = String::with_capacity(keep);
            if sig.len() >= keep {
                dec.push_str(&sig[..keep]);
            } else {
                dec.push_str(sig);
                for _ in 0..(keep - sig.len()) {
                    dec.push('0');
                }
            }
            return BigUint::from_dec_str(&dec).map(Self::Int);
        }
        let lead = &sig[..sig.len().min(16)];
        let mant_f = if lead.len() == 1 {
            lead.parse::<f64>().ok()?
        } else {
            format!("{}.{}", &lead[..1], &lead[1..])
                .parse::<f64>()
                .ok()?
                .min(f64::from_bits(10.0_f64.to_bits() - 1))
        };
        Some(Self::Sci(SciNum::new(mant_f, total_exp)))
    }

    /// Whether equal to zero.
    #[must_use]
    pub fn is_zero(&self) -> bool {
        match self {
            Self::Int(b) => b.is_zero(),
            Self::Sci(s) => s.is_zero(),
        }
    }

    /// Convert to [`SciNum`].
    #[must_use]
    pub fn to_scinum(&self) -> SciNum {
        match self {
            Self::Int(b) => b.to_scinum(),
            Self::Sci(s) => *s,
        }
    }

    /// Approximate base-10 logarithm (`0.0` for zero).
    #[must_use]
    pub fn log10(&self) -> f64 {
        match self {
            Self::Int(b) => b.to_scinum().log10(),
            Self::Sci(s) => s.log10(),
        }
    }

    /// Base-10 integer exponent `floor(log10(self))` (`0` for zero).
    #[must_use]
    pub fn exp10(&self) -> i128 {
        match self {
            Self::Int(b) => {
                if b.is_zero() {
                    0
                } else {
                    (b.dec_digits() - 1) as i128
                }
            }
            Self::Sci(s) => s.exp(),
        }
    }

    /// Return exact `u128` when value fits in `u128`.
    #[must_use]
    pub fn as_u128(&self) -> Option<u128> {
        match self {
            Self::Int(b) => b.to_u128(),
            Self::Sci(_) => None,
        }
    }

    /// Addition (compacts to `Sci` at `10^1000`).
    #[must_use]
    pub fn add_num(&self, other: &Self) -> Self {
        match (self, other) {
            (Self::Int(a), Self::Int(b)) => Self::from_big(a.add(b)),
            _ => Self::from_scinum(self.to_scinum() + other.to_scinum()),
        }
    }

    /// Saturating subtraction (floors at zero).
    #[must_use]
    pub fn sub_num(&self, other: &Self) -> Self {
        match (self, other) {
            (Self::Int(a), Self::Int(b)) => Self::Int(a.sub_sat(b)),
            _ => Self::from_scinum(self.to_scinum().sub_sat(other.to_scinum())),
        }
    }

    /// Multiplication by `u128` (compacts to `Sci` at `10^1000`).
    #[must_use]
    pub fn mul_u128(&self, factor: u128) -> Self {
        if factor == 0 || self.is_zero() {
            return Self::zero();
        }
        match self {
            Self::Int(a) => Self::from_big(a.mul(&BigUint::from_u128(factor))),
            Self::Sci(s) => Self::from_scinum(*s * SciNum::from_u128(factor)),
        }
    }

    /// Exact floor division by a positive `u128`.
    #[must_use]
    pub fn div_u128(&self, denom: u128) -> Self {
        if denom == 0 || self.is_zero() {
            return Self::zero();
        }
        match self {
            Self::Int(a) => Self::Int(a.div_u128(denom)),
            Self::Sci(s) => {
                let q = s
                    .checked_div_floor(SciNum::from_u128(denom))
                    .unwrap_or(SciNum::ZERO);
                Self::from_scinum(q)
            }
        }
    }

    /// Exact integer square root (`floor(sqrt(self))`).
    #[must_use]
    pub fn isqrt(&self) -> Self {
        match self {
            Self::Int(b) => Self::Int(b.isqrt()),
            Self::Sci(s) => Self::from_scinum(s.isqrt()),
        }
    }

    /// Serialize losslessly to exact decimal digits (`< 10^1000`) or compact scientific string.
    #[must_use]
    pub fn to_raw_str(&self) -> String {
        match self {
            Self::Int(b) => b.to_dec_str(),
            Self::Sci(s) => s.to_string(),
        }
    }
}

impl Default for PetNum {
    fn default() -> Self {
        Self::zero()
    }
}

impl fmt::Display for PetNum {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.to_raw_str())
    }
}

impl FromStr for PetNum {
    type Err = ParsePetNumError;

    fn from_str(s: &str) -> Result<Self, Self::Err> {
        Self::parse_raw(s).ok_or_else(|| ParsePetNumError {
            input: s.to_owned(),
        })
    }
}

impl Hash for PetNum {
    fn hash<H: Hasher>(&self, state: &mut H) {
        // Invariant: `Int` holds values strictly `< 10^COMPACT_EXP` and `Sci` holds values
        // `>= 10^COMPACT_EXP`, so distinct variants are never equal under `PartialEq`/`Ord`.
        std::mem::discriminant(self).hash(state);
        match self {
            Self::Int(b) => b.hash(state),
            Self::Sci(s) => s.hash(state),
        }
    }
}

impl PartialEq for PetNum {
    fn eq(&self, other: &Self) -> bool {
        self.cmp(other) == Ordering::Equal
    }
}

impl Eq for PetNum {}

impl PartialOrd for PetNum {
    fn partial_cmp(&self, other: &Self) -> Option<Ordering> {
        Some(self.cmp(other))
    }
}

impl Ord for PetNum {
    fn cmp(&self, other: &Self) -> Ordering {
        match (self, other) {
            (Self::Int(a), Self::Int(b)) => a.cmp(b),
            (Self::Sci(a), Self::Sci(b)) => a.cmp(b),
            (Self::Int(_), Self::Sci(_)) => Ordering::Less,
            (Self::Sci(_), Self::Int(_)) => Ordering::Greater,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::BTreeSet;

    #[test]
    fn petnum_truncation_exact_isqrt_and_transitive_ord() {
        // Scientific truncation matches Python int(Decimal("9.9e0")) == 9 (never rounds up to 10)
        assert_eq!(PetNum::parse_raw("9.9e0"), Some(PetNum::from_u128(9)));
        assert_eq!(PetNum::parse_raw("9.9"), Some(PetNum::from_u128(9)));
        assert_eq!(PetNum::parse_raw("0.999e0"), Some(PetNum::zero()));

        // Exact floor isqrt for 2e15 (must be 44721359, not 44721360) and 367-digit XP
        let n_2e15 = PetNum::from_scinum(SciNum::new(2.0, 15));
        assert_eq!(n_2e15.isqrt(), PetNum::from_u128(44_721_359));
        let giant_367 = format!("5{}", "3".repeat(366));
        let p_giant = PetNum::parse_raw(&giant_367).expect("valid 367-digit int");
        let r = p_giant.isqrt();
        let PetNum::Int(ref rb) = r else {
            panic!("expected exact Int for 367-digit isqrt");
        };
        let PetNum::Int(ref orig) = p_giant else {
            panic!("expected exact Int");
        };
        assert!(&rb.mul(rb) <= orig);
        let r1 = rb.add_u64(1);
        assert!(&r1.mul(&r1) > orig);

        // Strictly transitive Eq/Ord across exact & scientific conversions
        let a = PetNum::from_u128(10_000_000_000_000_000);
        let b = PetNum::from_u128(10_000_000_000_000_001);
        let c = PetNum::from_scinum(a.to_scinum());
        assert_ne!(a, b);
        assert_eq!(a, c);
        assert_ne!(b, c);
        assert!(a < b && c < b);
    }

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

        // Subnormal positive floats and extreme exponents must normalize without hanging or NaN
        let sub = SciNum::new(5e-324, 500);
        assert_eq!(sub.exp(), 176);
        assert!((sub.mantissa() - 5.0).abs() < 0.5);
        let sub_tiny = SciNum::new(1e-320, 100);
        assert_eq!(sub_tiny, SciNum::ZERO);
        let huge = SciNum::new(f64::MAX, i128::MAX);
        assert_eq!(huge.exp(), i128::MAX);
        assert!(huge.mantissa().is_finite());

        // PetNum Hash, Display, and FromStr agree with Eq across Int and Sci variants
        let mut set = std::collections::HashSet::new();
        let p_int: PetNum = "9876543210".parse().expect("valid int petnum");
        let p_sci: PetNum = "1.25e+5000".parse().expect("valid sci petnum");
        assert_eq!(p_int.to_string(), "9876543210");
        assert_eq!(p_sci.to_string(), "1.25e+5000");
        assert!("invalid".parse::<PetNum>().is_err());
        // Extreme negative/positive exponents must never overflow i128 (CodeRabbit regression)
        assert_eq!(
            ".1e-170141183460469231731687303715884105728"
                .parse::<PetNum>()
                .expect("i128::MIN exponent underflows cleanly to zero"),
            PetNum::zero()
        );
        assert_eq!(
            ".1e-170141183460469231731687303715884105727"
                .parse::<PetNum>()
                .expect("i128::MIN+1 exponent underflows cleanly to zero"),
            PetNum::zero()
        );
        assert!("10e+170141183460469231731687303715884105727"
            .parse::<PetNum>()
            .is_err());
        set.insert(p_int.clone());
        set.insert(p_int);
        set.insert(p_sci.clone());
        set.insert(p_sci);
        assert_eq!(set.len(), 2);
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

        // Near-10 mantissa must never emit unparseable "10e+E" or roll across 10^(E+1)
        let edge: SciNum = "9.999999999999999e+12275".parse().expect("edge sci");
        assert_eq!(edge.to_string(), "9.999999999999e+12275");
        let reparsed: SciNum = edge.to_string().parse().expect("reparsed edge sci");
        assert_eq!(reparsed.exp(), 12275);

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
