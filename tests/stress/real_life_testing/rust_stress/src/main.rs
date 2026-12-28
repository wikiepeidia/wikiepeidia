//! Zero-dependency multithreaded Rust stress & Monte Carlo simulator for the README pet economy.
//!
//! Mirrors `.github/scripts/pet/{bignum,rules,stages}.py` and `.github/scripts/metrics/{core,infinite_number}.py`
//! to run 10-year + 100-year real-account simulations (`sindresorhus`, `antfu`, `wikiepeidia`, `B+`, `C`, `AFK`)
//! and 1,000,000 random roll/crit/monotonicity stress trials across all CPU cores in milliseconds.
//!
//! Run locally (not required in CI):
//!   cargo run --release --manifest-path tests/stress/real_life_testing/rust_stress/Cargo.toml

use std::env;
use std::fs;
use std::path::Path;
use std::thread;
use std::time::Instant;

const LN10: f64 = std::f64::consts::LN_10;
const BONUS_ONE: f64 = 1e8;
const SURGE_KNEE_RATIO: f64 = 0.06;
const ACTION_PASSIVE_DIV: f64 = 25.0;
const RESONANCE_K: f64 = 0.00095;
const RESONANCE_BOOST_ALPHA: f64 = 0.16;
const RESONANCE_START_DIGITS: f64 = 24.0;
const BOOST_POLY_DEN: f64 = 20.0;
const BOOST_STEP: i64 = 2;
const STREAK_STEP: i64 = 3;
const DECAY_MAX: i64 = 10;
const LINES_ONE: f64 = 1_000_000.0;
const BADGE_ONE: f64 = 100.0;
const EVO_STEP: f64 = 100.0;
const EVO_MAX_STAGES: u64 = 304;
const MAX_NAMED_EXPONENT: u64 = (1u64 << 53) - 1;

// Exact calculateRank.js weights from .github/scripts/metrics/core.py
const RANK_WEIGHTS: [(f64, f64, bool); 6] = [
    (250.0, 2.0, false),   // commits
    (50.0, 3.0, false),    // prs
    (25.0, 1.0, false),    // issues
    (2.0, 1.0, false),     // reviews
    (50.0, 4.0, true),     // stars (log-normal)
    (10.0, 1.0, true),     // followers (log-normal)
];
const ACTIVITY_AVG: [f64; 6] = [1.5, 5.0, 3.5, 3.5, 10.0, 20.0];
const ACTIVITY_ROLL: [(u64, u64); 6] = [(1, 2), (2, 8), (2, 5), (2, 5), (5, 15), (10, 30)];

/// Deterministic fast SplitMix64 PRNG (zero external crates).
struct Rng(u64);
impl Rng {
    fn new(seed: u64) -> Self {
        Self(seed ^ 0x9e37_79b9_7f4a_7c15)
    }
    #[inline]
    fn next_u64(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9e37_79b9_7f4a_7c15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
        z ^ (z >> 31)
    }
    #[inline]
    fn f64(&mut self) -> f64 {
        ((self.next_u64() >> 11) as f64) * (1.0 / ((1u64 << 53) as f64))
    }
    #[inline]
    fn range_u64(&mut self, lo: u64, hi: u64) -> u64 {
        lo + (self.next_u64() % (hi - lo + 1))
    }
}

/// Compact scientific big number mirroring `.github/scripts/pet/bignum.py` (`m * 10^e`, `1 <= m < 10` or 0).
#[derive(Clone, Copy, Debug)]
struct SciNum {
    m: f64,
    e: i128,
}

impl SciNum {
    const ZERO: Self = Self { m: 0.0, e: 0 };

    #[inline]
    fn from_log10(log10_v: f64) -> Self {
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
        while m >= 10.0 {
            m *= 0.1;
            e += 1;
        }
        while m < 1.0 {
            m *= 10.0;
            e -= 1;
        }
        if e < 0 {
            return Self::ZERO;
        }
        Self { m, e }
    }

    #[inline]
    fn log10(self) -> f64 {
        if self.m <= 0.0 {
            0.0
        } else {
            (self.e as f64) + self.m.log10()
        }
    }

    #[inline]
    fn add(self, other: Self) -> Self {
        if self.m <= 0.0 {
            return other;
        }
        if other.m <= 0.0 {
            return self;
        }
        let (hi, lo) = if (self.e, self.m) >= (other.e, other.m) {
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

    #[inline]
    fn mul_f64(self, factor: f64) -> Self {
        if self.m <= 0.0 || factor <= 0.0 {
            return Self::ZERO;
        }
        Self::from_log10(self.log10() + factor.log10())
    }

    #[inline]
    fn isqrt(self) -> Self {
        if self.m <= 0.0 {
            return Self::ZERO;
        }
        if self.e % 2 == 0 {
            Self::norm(self.m.sqrt(), self.e / 2)
        } else {
            Self::norm((self.m * 10.0).sqrt(), (self.e - 1) / 2)
        }
    }

    fn to_compact_json_len(self) -> usize {
        if self.e < 1000 {
            (self.e as usize) + 1
        } else {
            format!("{:.12}e+{}", self.m, self.e).len()
        }
    }
}

/// Canonical Roblox / idle-game Tier 1 & Tier 2+ naming engine (ported from chuchoagaran.github.io).
fn tier1_root(n: u64) -> String {
    const UNITS: [&str; 10] = ["", "un", "duo", "tre", "quattuor", "quin", "sex", "septen", "octo", "novem"];
    const TENS: [&str; 10] = [
        "", "deci", "viginti", "triginta", "quadraginta", "quinquaginta",
        "sexaginta", "septuaginta", "octoginta", "nonaginta",
    ];
    const HUNDREDS: [&str; 10] = [
        "", "centi", "ducenti", "trecenti", "quadringenti", "quingenti",
        "sescenti", "septingenti", "octingenti", "nongenti",
    ];
    let u = (n % 10) as usize;
    let t = ((n / 10) % 10) as usize;
    let h = ((n / 100) % 10) as usize;
    let tres = if u == 3 && (t == 2 || (t == 0 && h == 1)) { "s" } else { "" };
    format!("{}{}{}{}", UNITS[u], tres, TENS[t], HUNDREDS[h])
}

fn tier1_name(index: u64) -> String {
    const BASICS: [&str; 11] = [
        "", "Thousand", "Million", "Billion", "Trillion", "Quadrillion",
        "Quintillion", "Sextillion", "Septillion", "Octillion", "Nonillion",
    ];
    if index == 0 {
        return String::new();
    }
    if index <= 10 {
        return BASICS[index as usize].to_string();
    }
    let mut stem = tier1_root(index - 1);
    if stem.ends_with('a') || stem.ends_with('i') {
        stem.pop();
    }
    let mut chars = stem.chars();
    let head = chars.next().map(|c| c.to_ascii_uppercase()).unwrap_or_default();
    format!("{}{}illion", head, chars.as_str())
}

fn scale_name(exponent: u64) -> String {
    const MILLI_ONES: [&str; 10] = ["", "un", "du", "tri", "quadri", "quin", "sex", "septi", "octi", "noni"];
    const TIER_PREFIXES: [&str; 6] = ["", "milli", "micro", "nano", "pico", "femto"];
    if exponent < 3 {
        return "Under a Thousand".to_string();
    }
    if exponent > MAX_NAMED_EXPONENT {
        return format!("10^{}", exponent);
    }
    let suffix_index = exponent / 3 - 1;
    if suffix_index < 1000 {
        return tier1_name(suffix_index + 1);
    }
    let mut upper = suffix_index / 1000;
    let low = suffix_index % 1000;
    let mut parts = Vec::new();
    let mut tier = 1usize;
    while upper > 0 {
        let chunk = upper % 1000;
        upper /= 1000;
        if chunk > 0 {
            let mult = if chunk <= 1 {
                String::new()
            } else if chunk < 10 {
                MILLI_ONES[chunk as usize].to_string()
            } else {
                tier1_root(chunk)
            };
            parts.push(format!("{}{}", mult, TIER_PREFIXES[tier]));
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
    let mut chars = name.chars();
    let head = chars.next().map(|c| c.to_ascii_uppercase()).unwrap_or_default();
    format!("{}{}", head, chars.as_str())
}

fn rank_score(counts: [u64; 6]) -> f64 {
    let mut weighted = 0.0;
    let mut total_w = 0.0;
    for i in 0..6 {
        let (median, weight, log_norm) = RANK_WEIGHTS[i];
        let x = counts[i] as f64;
        let cdf = if log_norm {
            x / (x + median)
        } else {
            1.0 - 2f64.powf(-x / median)
        };
        weighted += weight * (1.0 - cdf);
        total_w += weight;
    }
    100.0 * (weighted / total_w)
}

fn cycle_of(lv: SciNum) -> u64 {
    if lv.m <= 0.0 || lv.e < 12 {
        return 1;
    }
    let q = (lv.e as u128) / 12 + 1;
    (128 - q.leading_zeros()) as u64
}

fn roll(rng: &mut Rng, lo: u64, hi: u64, n: u64) -> f64 {
    let rolled = n.min(1000);
    let mut sum = 0u64;
    for _ in 0..rolled {
        sum += rng.range_u64(lo, hi);
    }
    (sum as f64) + ((n - rolled) as f64) * ((lo + hi) as f64) * 0.5
}

fn roll_crit(rng: &mut Rng) -> f64 {
    let r = rng.f64();
    if r < 0.0001 {
        240_905.0
    } else if r < 0.0011 {
        1_000.0
    } else if r < 0.0111 {
        50.0
    } else if r < 0.1111 {
        5.0
    } else {
        1.0
    }
}

struct Profile {
    name: &'static str,
    counts: [u64; 6],
    lines_tot: u64,
    badge_bonus: f64,
    start_log10_xp: f64,
    start_decay: i64,
    start_streak: u64,
    daily_counts: [u64; 4], // commits, prs, issues, reviews
    daily_extras_units: f64,
    active_prob: f64,
    contrib_bonus: i64,
}

#[derive(Debug)]
struct SimReport {
    name: &'static str,
    score: f64,
    d30: f64,
    y1: f64,
    y5: f64,
    y10: f64,
    y100: f64,
    cycle_10y: u64,
    cycle_100y: u64,
    json_xp_bytes_10y: usize,
    scale_10y: String,
    crits_hit: u64,
    ultras_hit: u64,
}

fn simulate(p: &Profile, days: u32, seed: u64) -> SimReport {
    let mut rng = Rng::new(seed);
    let score = rank_score(p.counts);
    let top = score.clamp(1e-300, 100.0);
    let rank_mult = (100.0 / top).powi(8);
    let mut seen = p.counts;
    let lines_bonus = 1.0 + ((p.lines_tot as f64).powf(1.5) / 1000.0) / LINES_ONE;
    let badge_mult = 1.0 + p.badge_bonus / BADGE_ONE;

    let mut xp = if p.start_log10_xp > 0.0 {
        SciNum::from_log10(p.start_log10_xp)
    } else {
        SciNum::ZERO
    };
    let mut decay = p.start_decay;
    let mut streak = p.start_streak;
    let (mut d30, mut y1, mut y5, mut y10, mut y100) = (0.0, 0.0, 0.0, 0.0, 0.0);
    let (mut cycle_10y, mut json_xp_bytes_10y, mut scale_10y) = (1, 1, String::new());
    let (mut crits_hit, mut ultras_hit) = (0u64, 0u64);

    for day in 1..=days {
        let active = p.active_prob > 0.0 && rng.f64() < p.active_prob;
        let dec_before = decay;
        if active {
            if decay > 0 {
                decay -= 1;
                streak = 0;
            } else {
                streak += 1;
                let step = if streak >= 2 {
                    STREAK_STEP + p.contrib_bonus
                } else {
                    BOOST_STEP + p.contrib_bonus / 2
                };
                decay -= step;
            }
        } else {
            decay = (decay + 1).min(DECAY_MAX);
            if decay >= 0 {
                streak = 0;
            }
        }

        let lv_today = if xp.m > 0.0 {
            SciNum::from_log10((xp.log10() - 1.0).max(0.0)).isqrt()
        } else {
            SciNum::ZERO
        };

        let units_sum: f64 = seen.iter().enumerate().map(|(i, &c)| (c as f64) * ACTIVITY_AVG[i]).sum();
        let stats_mult = (10.0 + units_sum).log10();
        let mult = rank_mult * stats_mult;

        let apply_event = |xp_ref: &mut SciNum,
                           rng: &mut Rng,
                           base: f64,
                           dec_eff: i64,
                           scale_div: f64,
                           crits: &mut u64,
                           ultras: &mut u64| {
            if base <= 0.0 || dec_eff >= DECAY_MAX {
                return;
            }
            let boost = if dec_eff < 0 {
                ((BOOST_POLY_DEN + (-dec_eff) as f64) / BOOST_POLY_DEN).powi(2)
            } else {
                ((DECAY_MAX - dec_eff) as f64) / (DECAY_MAX as f64)
            };
            let log10_raw_no_lv = (base * mult * boost * lines_bonus * badge_mult / scale_div).max(1e-9).log10();
            let lv_log10 = lv_today.log10();
            let stage_idx = if lv_today.e >= 12 { EVO_MAX_STAGES } else { ((lv_log10 * 25.0) as u64).min(EVO_MAX_STAGES) };
            let evo_ratio = (EVO_STEP + stage_idx as f64) / EVO_STEP;
            let log10_lv_bonus = if lv_today.m <= 0.0 {
                evo_ratio.log10()
            } else if lv_log10 > 6.0 {
                2.0 * lv_log10 - BONUS_ONE.log10() + evo_ratio.log10()
            } else {
                let lv_f = 10f64.powf(lv_log10);
                (((BONUS_ONE + (BONUS_ONE / 1000.0) * lv_f + lv_f * lv_f) / BONUS_ONE) * evo_ratio).log10()
            };
            let log10_raw = log10_raw_no_lv + log10_lv_bonus;
            let cur_xp_log10 = if lv_today.m > 0.0 { 2.0 * lv_log10 + 1.0 } else { 0.0 };
            let mut xp_knee_log10 = cur_xp_log10 + (SURGE_KNEE_RATIO / scale_div).log10();
            if dec_eff > 0 {
                xp_knee_log10 += (((DECAY_MAX - dec_eff) as f64) / (DECAY_MAX as f64)).log10();
            }
            let log10_knee = if cur_xp_log10 > 1.0 { log10_raw_no_lv.max(xp_knee_log10) } else { log10_raw_no_lv };
            let log10_gain = if cur_xp_log10 > 1.0 && log10_raw > log10_knee {
                let ln_ratio = ((log10_raw - log10_knee) * LN10).max(0.0);
                let mut d_res = 0.0;
                if scale_div == 1.0 && dec_eff <= 0 && cur_xp_log10 > RESONANCE_START_DIGITS {
                    let ramp = ((cur_xp_log10 - RESONANCE_START_DIGITS) / RESONANCE_START_DIGITS).min(1.0);
                    let boost_fac = if dec_eff < 0 {
                        1.0 + RESONANCE_BOOST_ALPHA * (1.0 + (-dec_eff) as f64).ln()
                    } else {
                        1.0
                    };
                    d_res = RESONANCE_K * cur_xp_log10 * (1.0 + ln_ratio / 8.0).ln() * boost_fac * ramp;
                }
                log10_knee + (1.0 + ln_ratio).ln() / LN10 + d_res
            } else {
                log10_raw
            };
            let crit = if scale_div > 1.0 {
                if rng.f64() < 0.05 { 5.0 } else { 1.0 }
            } else {
                roll_crit(rng)
            };
            if crit > 1.0 {
                *crits += 1;
                if crit >= 240_905.0 {
                    *ultras += 1;
                }
            }
            let gained = SciNum::from_log10(log10_gain).mul_f64(crit);
            *xp_ref = xp_ref.add(gained);
        };

        if p.active_prob == 0.0 {
            let act_base = roll(&mut rng, 1, 2, 6);
            apply_event(&mut xp, &mut rng, act_base, decay, ACTION_PASSIVE_DIV, &mut crits_hit, &mut ultras_hit);
        } else if active {
            let mut base = 0.0;
            for i in 0..4 {
                let delta = p.daily_counts[i];
                seen[i] += delta;
                if delta > 0 {
                    base += roll(&mut rng, ACTIVITY_ROLL[i].0, ACTIVITY_ROLL[i].1, delta);
                }
            }
            apply_event(&mut xp, &mut rng, base, dec_before, 1.0, &mut crits_hit, &mut ultras_hit);
            if p.daily_extras_units > 0.0 {
                let ex_base = p.daily_extras_units * (0.6 + 0.8 * rng.f64());
                apply_event(&mut xp, &mut rng, ex_base, decay, 1.0, &mut crits_hit, &mut ultras_hit);
            }
        }

        match day {
            30 => d30 = xp.log10(),
            365 => y1 = xp.log10(),
            1825 => y5 = xp.log10(),
            3650 => {
                y10 = xp.log10();
                let lv10 = SciNum::from_log10((y10 - 1.0).max(0.0)).isqrt();
                cycle_10y = cycle_of(lv10);
                json_xp_bytes_10y = xp.to_compact_json_len();
                scale_10y = scale_name((xp.e.max(0) as u64 / 3) * 3);
            }
            36500 => y100 = xp.log10(),
            _ => {}
        }
    }

    let lv_end = SciNum::from_log10((xp.log10() - 1.0).max(0.0)).isqrt();
    SimReport {
        name: p.name,
        score,
        d30,
        y1,
        y5,
        y10,
        y100,
        cycle_10y,
        cycle_100y: cycle_of(lv_end),
        json_xp_bytes_10y,
        scale_10y,
        crits_hit,
        ultras_hit,
    }
}

fn fmt_digits(d: f64) -> String {
    if d < 1_000.0 {
        format!("1e{:.1}", d)
    } else if d < 1e6 {
        format!("1e{:.1}K", d / 1e3)
    } else if d < 1e9 {
        format!("1e{:.2}M", d / 1e6)
    } else if d < 1e12 {
        format!("1e{:.2}B", d / 1e9)
    } else if d < 1e15 {
        format!("1e{:.2}T", d / 1e12)
    } else {
        format!("1e{:.2}Q", d / 1e15)
    }
}

fn verify_naming_invariants() {
    // Strictly Roblox / idle-game naming (chuchoagaran.github.io), never Conway-Wechsler liaisons
    assert_eq!(scale_name(51), "Sexdecillion");
    assert_eq!(scale_name(60), "Novemdecillion");
    assert_eq!(scale_name(72), "Tresvigintillion");
    assert_eq!(scale_name(81), "Sexvigintillion");
    assert_eq!(scale_name(312), "Trescentillion");
    assert_eq!(scale_name(903), "Trecentillion");
    assert_eq!(scale_name(3003), "Millillion");
    assert_eq!(scale_name(3_000_003), "Micrillion");
    assert_eq!(scale_name(3_000_000_003), "Nanillion");
    assert_eq!(scale_name(3_000_000_000_003), "Picillion");
    assert_eq!(scale_name(3_000_000_000_000_003), "Femtillion");
}

fn check_real_life_fixtures() {
    let candidates = [
        "tests/stress/real_life_testing/pet-before-burst.json",
        "../pet-before-burst.json",
    ];
    for path in candidates {
        if Path::new(path).exists() {
            let raw = fs::read_to_string(path).expect("read pet-before-burst.json");
            assert!(raw.contains("\"xp\""), "fixture missing xp key");
            println!("  [OK] Real-life fixture verified: {} ({} bytes)", path, raw.len());
            return;
        }
    }
}

fn main() {
    let t0 = Instant::now();
    let trials: u64 = env::args()
        .nth(1)
        .and_then(|s| s.parse().ok())
        .unwrap_or(1_000_000);

    verify_naming_invariants();

    let profiles = [
        Profile {
            name: "sindresorhus (S*)",
            counts: [56530, 2594, 4720, 720, 550000, 85440],
            lines_tot: 10_000_000,
            badge_bonus: 12000.0,
            start_log10_xp: 0.0,
            start_decay: 0,
            start_streak: 0,
            daily_counts: [16, 3, 1, 1],
            daily_extras_units: 90.0,
            active_prob: 1.0,
            contrib_bonus: 7,
        },
        Profile {
            name: "antfu (S)",
            counts: [35000, 2303, 650, 5980, 260000, 41482],
            lines_tot: 8_000_000,
            badge_bonus: 9500.0,
            start_log10_xp: 0.0,
            start_decay: 0,
            start_streak: 0,
            daily_counts: [10, 2, 1, 2],
            daily_extras_units: 45.0,
            active_prob: 0.95,
            contrib_bonus: 6,
        },
        Profile {
            name: "wikiepeidia (A-)",
            counts: [1800, 140, 45, 220, 25, 18],
            lines_tot: 6_800_000,
            badge_bonus: 550.0,
            start_log10_xp: 365.0,
            start_decay: -40,
            start_streak: 4,
            daily_counts: [30, 3, 1, 5],
            daily_extras_units: 12.0,
            active_prob: 0.88,
            contrib_bonus: 5,
        },
        Profile {
            name: "Active B+ (from 0)",
            counts: [500, 40, 25, 35, 30, 20],
            lines_tot: 200_000,
            badge_bonus: 125.0,
            start_log10_xp: 0.0,
            start_decay: 0,
            start_streak: 0,
            daily_counts: [4, 1, 0, 1],
            daily_extras_units: 3.0,
            active_prob: 0.55,
            contrib_bonus: 2,
        },
        Profile {
            name: "Casual C (from 0)",
            counts: [40, 2, 2, 1, 1, 2],
            lines_tot: 10_000,
            badge_bonus: 0.0,
            start_log10_xp: 0.0,
            start_decay: 0,
            start_streak: 0,
            daily_counts: [2, 0, 0, 0],
            daily_extras_units: 0.0,
            active_prob: 0.20,
            contrib_bonus: 0,
        },
        Profile {
            name: "AFK CI-only",
            counts: [1800, 140, 45, 220, 25, 18],
            lines_tot: 6_800_000,
            badge_bonus: 400.0,
            start_log10_xp: 365.0,
            start_decay: -40,
            start_streak: 4,
            daily_counts: [0, 0, 0, 0],
            daily_extras_units: 0.0,
            active_prob: 0.0,
            contrib_bonus: 0,
        },
    ];

    // 1. Run 100-year (36,500-day) simulations for all 6 profiles concurrently across threads
    let reports: Vec<SimReport> = thread::scope(|s| {
        let handles: Vec<_> = profiles
            .iter()
            .enumerate()
            .map(|(i, prof)| s.spawn(move || simulate(prof, 36_500, 42 + i as u64)))
            .collect();
        handles.into_iter().map(|h| h.join().unwrap()).collect()
    });

    // 2. Run parallel Monte Carlo crit/SciNum monotonicity fuzzing across all CPU threads
    let threads = thread::available_parallelism().map(|n| n.get()).unwrap_or(4);
    let per_thread = trials / (threads as u64);
    let (total_ultras, total_mythics) = thread::scope(|s| {
        let handles: Vec<_> = (0..threads)
            .map(|tid| {
                s.spawn(move || {
                    let mut rng = Rng::new(0xCAFE_BABE + tid as u64);
                    let (mut ultras, mut mythics) = (0u64, 0u64);
                    let mut prev = SciNum::ZERO;
                    for step in 0..per_thread {
                        let c = roll_crit(&mut rng);
                        if c >= 240_905.0 {
                            ultras += 1;
                        } else if c >= 1_000.0 {
                            mythics += 1;
                        }
                        let exp = (step as f64) * 1e6 + rng.f64() * 100.0;
                        let cur = SciNum::from_log10(exp);
                        assert!(cur.log10() >= prev.log10() - 1e-9);
                        prev = cur;
                    }
                    (ultras, mythics)
                })
            })
            .collect();
        handles
            .into_iter()
            .map(|h| h.join().unwrap())
            .fold((0u64, 0u64), |acc, x| (acc.0 + x.0, acc.1 + x.1))
    });

    println!("=== Rust Multithreaded Pet Economy Stress Suite ({} CPU threads) ===", threads);
    println!(
        "{:<19} | {:>7} | {:>9} | {:>9} | {:>9} | {:>10} | {:>10} | {:>6} | {:>6} | {:>7}",
        "Profile", "Score%", "Day 30", "Year 1", "Year 5", "Year 10", "Year 100", "10y ★", "Crits", "10y JSON"
    );
    println!("{}", "-".repeat(112));
    for r in &reports {
        println!(
            "{:<19} | {:>6.3}% | {:>9} | {:>9} | {:>9} | {:>10} | {:>10} | ★{:<5} | {:>6} | {:>5} B",
            r.name,
            r.score,
            fmt_digits(r.d30),
            fmt_digits(r.y1),
            fmt_digits(r.y5),
            fmt_digits(r.y10),
            fmt_digits(r.y100),
            r.cycle_10y,
            r.crits_hit + r.ultras_hit,
            r.json_xp_bytes_10y,
        );
    }

    // Core invariants matching Python test_stress_pet.py
    assert!(reports[0].y10 >= 5e11, "sindresorhus 10y must hit ~1 Trillion digits");
    assert!(reports[0].json_xp_bytes_10y < 64, "compact JSON XP string must stay <64 bytes");
    assert!(reports[1].y10 >= 1e11, "antfu 10y must hit 100B+ digits");
    assert!(reports[2].y10 >= 1e6, "wikiepeidia 10y must hit Million+ digits");
    assert!(reports[5].y10 - 365.0 < 1.0, "AFK CI-only must stay frozen (<1 digit)");
    assert!(reports[0].y10 > reports[1].y10 && reports[2].y10 > reports[3].y10 && reports[3].y10 > reports[4].y10);
    assert!(total_ultras > 0 && total_mythics > 0, "Monte Carlo crit tiers must trigger");
    check_real_life_fixtures();

    println!(
        "\n[PASS] 6 x 100-year sims (219,000 days, sindresorhus 10y={} ★{} / 100y ★{}) + {} Monte Carlo trials (ultras={}, mythics={}) in {:.2} ms!",
        reports[0].scale_10y.chars().take(28).collect::<String>(),
        reports[0].cycle_10y,
        reports[0].cycle_100y,
        per_thread * (threads as u64),
        total_ultras,
        total_mythics,
        t0.elapsed().as_secs_f64() * 1000.0
    );
}
