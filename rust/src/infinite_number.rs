//! Canonical Roblox / idle-game infinite-number readable naming engine.
//!
//! Ported from `chuchoagaran/chuchoagaran.github.io` and mirrored against
//! `.github/scripts/metrics/infinite_number.py`:
//! - Tier 1 (`10^3..10^3000`): dictionary short-scale spelled the idle-game way
//!   (`Sexdecillion`, `Novemdecillion`, `Sexvigintillion`, `Septenvigintillion`,
//!   `Novemtrigintillion`, `Tresvigintillion`, `Trescentillion` at `10^312`,
//!   `Trecentillion` at `10^903`), never textbook Conway-Wechsler liaisons.
//! - Tier 2+ (`10^3003..10^9,007,199,254,740,991`): `EternityNum` / Bowers-Munafo SI prefixes
//!   (`Millillion`, `Micrillion`, `Nanillion`, `Picillion`, `Femtillion`), never `-nilli-` chaining.

use std::fmt::Write;

/// Maximum exponent covered by upstream `chuchoagaran.github.io` (JS `MAX_SAFE_INTEGER`).
pub const MAX_NAMED_EXPONENT: u64 = (1u64 << 53) - 1;

const BASICS: [&str; 11] = [
    "",
    "Thousand",
    "Million",
    "Billion",
    "Trillion",
    "Quadrillion",
    "Quintillion",
    "Sextillion",
    "Septillion",
    "Octillion",
    "Nonillion",
];

const TIER1_UNITS: [&str; 10] = [
    "", "un", "duo", "tre", "quattuor", "quin", "sex", "septen", "octo", "novem",
];
const TIER1_TENS: [&str; 10] = [
    "",
    "deci",
    "viginti",
    "triginta",
    "quadraginta",
    "quinquaginta",
    "sexaginta",
    "septuaginta",
    "octoginta",
    "nonaginta",
];
const TIER1_HUNDREDS: [&str; 10] = [
    "",
    "centi",
    "ducenti",
    "trecenti",
    "quadringenti",
    "quingenti",
    "sescenti",
    "septingenti",
    "octingenti",
    "nongenti",
];
const MILLI_ONES: [&str; 10] = [
    "", "un", "du", "tri", "quadri", "quin", "sex", "septi", "octi", "noni",
];
const TIER_PREFIXES: [&str; 6] = ["", "milli", "micro", "nano", "pico", "femto"];

/// Format an unsigned integer with ASCII comma thousands separators.
#[must_use]
pub fn comma_u128(value: u128) -> String {
    let raw = value.to_string();
    let bytes = raw.as_bytes();
    let mut out = String::with_capacity(bytes.len() + bytes.len() / 3);
    let lead = bytes.len() % 3;
    for (idx, &b) in bytes.iter().enumerate() {
        if idx > 0 && idx >= lead && (idx - lead).is_multiple_of(3) {
            out.push(',');
        }
        out.push(char::from(b));
    }
    out
}

fn capitalize_ascii(s: &str) -> String {
    let mut chars = s.chars();
    match chars.next() {
        None => String::new(),
        Some(head) => {
            let mut out = String::with_capacity(s.len());
            out.push(head.to_ascii_uppercase());
            out.push_str(chars.as_str());
            out
        }
    }
}

/// Lowercase Latin root for `10..=999` spelled the Roblox/idle-game way.
#[must_use]
pub fn tier1_root(number: u64) -> String {
    let units = (number % 10) as usize;
    let tens = ((number / 10) % 10) as usize;
    let hundreds = ((number / 100) % 10) as usize;
    let tres = if units == 3 && (tens == 2 || (tens == 0 && hundreds == 1)) {
        "s"
    } else {
        ""
    };
    format!(
        "{}{}{}{}",
        TIER1_UNITS[units], tres, TIER1_TENS[tens], TIER1_HUNDREDS[hundreds]
    )
}

/// Canonical Tier 1 English `-illion` name for 1-based group index `1..=1000`.
#[must_use]
pub fn tier1_name(index: u64) -> String {
    if index == 0 {
        return String::new();
    }
    if index <= 10 {
        return BASICS[index as usize].to_owned();
    }
    let mut stem = tier1_root(index - 1);
    if stem.ends_with('a') || stem.ends_with('i') {
        stem.pop();
    }
    let mut out = capitalize_ascii(&stem);
    out.push_str("illion");
    out
}

/// Roblox / Bowers-Munafo multiplier prefix for an upper-tier chunk (`1..=999`).
#[must_use]
pub fn tier_multiplier(chunk: u64) -> String {
    if chunk <= 1 {
        String::new()
    } else if chunk < 10 {
        MILLI_ONES[chunk as usize].to_owned()
    } else {
        tier1_root(chunk)
    }
}

/// Canonical English scale name for `10^exponent` (matches `chuchoagaran.github.io`).
#[must_use]
pub fn full_name_from_exponent(exponent: u64) -> String {
    if exponent < 3 {
        return "Under a Thousand".to_owned();
    }
    if exponent > MAX_NAMED_EXPONENT {
        return format!("10^{}", comma_u128(u128::from(exponent)));
    }
    let suffix_index = exponent / 3 - 1;
    if suffix_index < 1000 {
        return tier1_name(suffix_index + 1);
    }
    let mut upper = suffix_index / 1000;
    let low = suffix_index % 1000;
    let mut parts = Vec::with_capacity(6);
    let mut tier = 1usize;
    while upper > 0 {
        let chunk = upper % 1000;
        upper /= 1000;
        if chunk > 0 {
            let mult = tier_multiplier(chunk);
            parts.push(format!("{mult}{}", TIER_PREFIXES[tier]));
        }
        tier += 1;
    }
    parts.reverse();
    let mut name = parts.concat();
    if low > 0 {
        name.push_str(&tier1_name(low + 1).to_ascii_lowercase());
    } else {
        name.pop();
        name.push_str("illion");
    }
    capitalize_ascii(&name)
}

/// Round exact significant decimal digits (value = `0.d0 d1 ... * 10^(total_exp + 1)`) half-up
/// to `keep` significant digits, returning `(rounded_digits, carry_increment)`.
fn round_half_up_digits(sig: &[u8], keep: usize) -> (Vec<u8>, i128) {
    let mut out = vec![0u8; keep];
    for (i, slot) in out.iter_mut().enumerate() {
        *slot = sig.get(i).copied().unwrap_or(0);
    }
    let next = sig.get(keep).copied().unwrap_or(0);
    if next >= 5 {
        let mut carry = 1u8;
        for d in out.iter_mut().rev() {
            let sum = *d + carry;
            if sum >= 10 {
                *d = sum - 10;
                carry = 1;
            } else {
                *d = sum;
                carry = 0;
                break;
            }
        }
        if carry == 1 {
            out.fill(0);
            out[0] = 1;
            return (out, 1);
        }
    }
    (out, 0)
}

/// Format an arbitrary non-zero decimal number represented by its leading significant digits
/// (`sig[0] in 1..=9`) and base-10 exponent `total_exp` (`value = sig[0].sig[1..] * 10^total_exp`).
#[must_use]
pub fn format_readable_digits(neg: bool, sig: &[u8], total_exp: i128) -> String {
    let first_nz = sig.iter().position(|&d| d != 0);
    let Some(start) = first_nz else {
        return "0".to_owned();
    };
    let sig = &sig[start..];
    let sign = if neg { "-" } else { "" };

    if total_exp < 3 {
        if total_exp < -1 {
            return "0".to_owned();
        }
        if total_exp == -1 {
            return if sig[0] >= 5 {
                format!("{sign}1")
            } else {
                "0".to_owned()
            };
        }
        let keep = (total_exp + 1) as usize; // 1, 2, or 3
        let (digits, carry) = round_half_up_digits(sig, keep);
        let new_exp = total_exp + carry;
        if new_exp >= 3 {
            return format!("{sign}1 Thousand");
        }
        let mut whole = 0u64;
        for &d in &digits {
            whole = whole * 10 + u64::from(d);
        }
        return if whole == 0 {
            "0".to_owned()
        } else {
            format!("{sign}{whole}")
        };
    }

    if total_exp > i128::from(MAX_NAMED_EXPONENT) {
        let (digits, carry) = round_half_up_digits(sig, 2);
        let mag = (total_exp as u128).saturating_add(carry as u128);
        let coeff = if digits[1] == 0 {
            format!("{}", digits[0])
        } else {
            format!("{}.{}", digits[0], digits[1])
        };
        return format!("{sign}{coeff}e{}", comma_u128(mag));
    }

    let group_exp = (total_exp / 3) * 3;
    let int_digits = (total_exp - group_exp + 1) as usize; // 1, 2, or 3
    let keep = int_digits + 1; // 1 decimal place
    let (digits, carry) = round_half_up_digits(sig, keep);
    let rounded_exp = total_exp + carry;

    if rounded_exp >= group_exp + 3 {
        let next_group = group_exp + 3;
        if next_group > i128::from(MAX_NAMED_EXPONENT) {
            return format!("{sign}1e{}", comma_u128(next_group as u128));
        }
        return format!("{sign}1 {}", full_name_from_exponent(next_group as u64));
    }

    if rounded_exp > i128::from(MAX_NAMED_EXPONENT) {
        return format!("{sign}1e{}", comma_u128(rounded_exp as u128));
    }

    let final_int_digits = (rounded_exp - group_exp + 1) as usize;
    let mut whole = String::with_capacity(6);
    for i in 0..final_int_digits {
        let _ = write!(whole, "{}", digits.get(i).copied().unwrap_or(0));
    }
    let frac = digits.get(final_int_digits).copied().unwrap_or(0);
    let name = full_name_from_exponent(group_exp as u64);
    if frac == 0 {
        format!("{sign}{whole} {name}")
    } else {
        format!("{sign}{whole}.{frac} {name}")
    }
}

/// Format an exact `i128` using commas below `threshold` or Roblox/idle-game names at/above it.
#[must_use]
pub fn format_readable_i128(value: i128, threshold: u128) -> String {
    if value == 0 {
        return "0".to_owned();
    }
    let neg = value < 0;
    let mag = value.unsigned_abs();
    if threshold > 0 && mag < threshold {
        return if neg {
            format!("-{}", comma_u128(mag))
        } else {
            comma_u128(mag)
        };
    }
    let raw = mag.to_string();
    let digits: Vec<u8> = raw.bytes().map(|b| b - b'0').collect();
    let exp = (digits.len() - 1) as i128;
    format_readable_digits(neg, &digits, exp)
}

/// Format `mantissa * 10^exponent` using exact half-up decimal rounding (matches `format_readable_sci`).
#[must_use]
pub fn format_readable_sci(mantissa: f64, exponent: i128) -> String {
    if !mantissa.is_finite() || mantissa == 0.0 {
        return "0".to_owned();
    }
    let neg = mantissa.is_sign_negative();
    let abs_m = mantissa.abs();
    // Convert via scientific string with 15 significant digits to avoid binary float artifacts on round inputs
    let sci = format!("{abs_m:.14e}");
    let Some((coeff_s, exp_s)) = sci.split_once('e') else {
        return "0".to_owned();
    };
    let m_exp: i128 = exp_s.parse().unwrap_or(0);
    let digits: Vec<u8> = coeff_s
        .bytes()
        .filter(u8::is_ascii_digit)
        .map(|b| b - b'0')
        .collect();
    format_readable_digits(neg, &digits, exponent.saturating_add(m_exp))
}

/// Format an exact decimal string mantissa (e.g. `"999.949999999"`) times `10^exponent`.
#[must_use]
pub fn format_readable_dec_str(mantissa_str: &str, exponent: i128) -> String {
    let trimmed = mantissa_str.trim();
    if trimmed.is_empty() {
        return "0".to_owned();
    }
    let (neg, body) = if let Some(rest) = trimmed.strip_prefix('-') {
        (true, rest)
    } else if let Some(rest) = trimmed.strip_prefix('+') {
        (false, rest)
    } else {
        (false, trimmed)
    };
    let (int_part, frac_part) = body.split_once('.').unwrap_or((body, ""));
    let mut digits = Vec::with_capacity(int_part.len() + frac_part.len());
    for b in int_part.bytes().chain(frac_part.bytes()) {
        if !b.is_ascii_digit() {
            return "0".to_owned();
        }
        digits.push(b - b'0');
    }
    let Some(first_nz) = digits.iter().position(|&d| d != 0) else {
        return "0".to_owned();
    };
    let dec_exp = -(frac_part.len() as i128);
    let sig = &digits[first_nz..];
    let total_exp = exponent
        .saturating_add(dec_exp)
        .saturating_add((sig.len() as i128) - 1);
    format_readable_digits(neg, sig, total_exp)
}

/// Format an unsigned `u128` using commas below `threshold` or Roblox/idle-game names at/above it.
#[must_use]
pub fn format_readable_u128(value: u128, threshold: u128) -> String {
    if value == 0 {
        return "0".to_owned();
    }
    if threshold > 0 && value < threshold {
        return comma_u128(value);
    }
    let raw = value.to_string();
    let digits: Vec<u8> = raw.bytes().map(|b| b - b'0').collect();
    let exp = (digits.len() - 1) as i128;
    format_readable_digits(false, &digits, exp)
}

/// Format a [`crate::bignum::PetNum`] with commas below `threshold` or Roblox/idle-game names.
#[must_use]
pub fn format_petnum(value: &crate::bignum::PetNum, threshold: u128) -> String {
    match value {
        crate::bignum::PetNum::Int(b) => {
            if b.is_zero() {
                return "0".to_owned();
            }
            if let Some(v) = b.to_u128() {
                return format_readable_u128(v, threshold);
            }
            let raw = b.to_dec_str();
            let digits: Vec<u8> = raw.bytes().map(|ch| ch - b'0').collect();
            let exp = (digits.len() - 1) as i128;
            format_readable_digits(false, &digits, exp)
        }
        crate::bignum::PetNum::Sci(s) => format_readable_sci(s.mantissa(), s.exp()),
    }
}

/// Format a non-negative XP lower bound with `pet.number` scale, never rounding upward
/// (matches `site/preview.py::_floor_xp`).
#[must_use]
pub fn floor_xp(value: &crate::bignum::PetNum) -> String {
    match value {
        crate::bignum::PetNum::Int(b) => {
            if b.is_zero() {
                return "0".to_owned();
            }
            if let Some(v) = b.to_u128() {
                if v < 1_000_000 {
                    return comma_u128(v);
                }
            }
            let raw = b.to_dec_str();
            let exp = (raw.len() - 1) as u64;
            let group_exp = (exp / 3) * 3;
            let int_digits = (exp - group_exp + 1) as usize;
            let whole = &raw[..int_digits];
            let frac = raw.as_bytes().get(int_digits).copied().unwrap_or(b'0') - b'0';
            let name = full_name_from_exponent(group_exp);
            if frac == 0 {
                format!("{whole} {name}")
            } else {
                format!("{whole}.{frac} {name}")
            }
        }
        crate::bignum::PetNum::Sci(s) => {
            if s.is_zero() {
                return "0".to_owned();
            }
            if s.exp() > i128::from(MAX_NAMED_EXPONENT) {
                let m10 = (s.mantissa() * 10.0).floor().clamp(10.0, 99.0) as u64;
                let whole = m10 / 10;
                let frac = m10 % 10;
                let coeff = if frac == 0 {
                    format!("{whole}")
                } else {
                    format!("{whole}.{frac}")
                };
                return format!("{coeff}e{}", comma_u128(s.exp() as u128));
            }
            let group_exp = (s.exp() / 3) * 3;
            let shift = (s.exp() - group_exp) as i32;
            let scaled = s.mantissa() * 10f64.powi(shift);
            let floored = (scaled * 10.0).floor() / 10.0;
            format_readable_sci(floored, group_exp)
        }
    }
}

/// Find every `[A-Z][a-z]+llion` scale name in `text` and return up to 26 ladder steps
/// climbing through Million, Billion, ... up to that name (matches `site/preview.py::ladders`).
#[must_use]
pub fn ladders(text: &str) -> Vec<(String, Vec<String>)> {
    let mut missing: Vec<String> = Vec::new();
    let bytes = text.as_bytes();
    let mut i = 0;
    while i < bytes.len() {
        if bytes[i].is_ascii_uppercase() {
            let start = i;
            i += 1;
            while i < bytes.len() && bytes[i].is_ascii_lowercase() {
                i += 1;
            }
            let word = &text[start..i];
            if word.len() > 5 && word.ends_with("llion") && !missing.iter().any(|w| w == word) {
                missing.push(word.to_owned());
            }
        } else {
            i += 1;
        }
    }
    if missing.is_empty() {
        return Vec::new();
    }
    let mut below: Vec<String> = Vec::new();
    let mut found: Vec<(String, Vec<String>)> = Vec::new();
    let mut exps: Vec<u64> = (6..30_000).step_by(3).collect();
    exps.push(300_003);
    for tier in 2u32..6 {
        exps.push(3 * 1000u64.pow(tier) + 3);
    }
    for exp in exps {
        if missing.is_empty() {
            break;
        }
        let name = full_name_from_exponent(exp);
        if let Some(pos) = missing.iter().position(|w| w == &name) {
            missing.remove(pos);
            let max_len = name.len() + 2;
            let shorter: Vec<&str> = below
                .iter()
                .map(String::as_str)
                .filter(|step| step.len() <= max_len)
                .collect();
            let stride = shorter.len() / 25 + 1;
            let mut steps: Vec<String> = shorter
                .iter()
                .step_by(stride)
                .map(|s| (*s).to_owned())
                .collect();
            steps.push(name.clone());
            found.push((name.clone(), steps));
        }
        below.push(name);
    }
    found
}

/// Real names of absurd numbers (Quintillion up to 60 letters) for Conqueror's dancing card.
#[must_use]
pub fn giants(rng: &mut crate::pet::Rng) -> Vec<String> {
    use std::collections::BTreeSet;
    let caps: [u64; 4] = [100, 1_000, 10_000, 10_000_000];
    let mut names = BTreeSet::new();
    for _ in 0..400 {
        let cap = caps[rng.range_u64(0, 3) as usize];
        let size = rng.range_u64(6, cap - 1);
        let name = full_name_from_exponent(3 * size);
        if name.len() <= 60 {
            names.insert(name);
        }
    }
    for i in 1u32..6 {
        let name = full_name_from_exponent(3 * (10u64.pow(3 * i) + 1));
        if name.len() <= 60 {
            names.insert(name);
        }
    }
    names.into_iter().collect()
}
