//! Virtual pet economy, Expanding Infinite Scaled Cycles, decay/streak/boost, badges,
//! code-lines bonus, crits, and smooth surge damping with Cycle Prestige Resonance.
//!
//! Mirrors `.github/scripts/pet/{stages,rules}.py`.

use crate::bignum::{BigUint, PetNum, SciNum};
use crate::data::EngineData;
use crate::infinite_number::{
    comma_u128, format_petnum, format_readable_i128, format_readable_sci, MAX_NAMED_EXPONENT,
};
use crate::rank::{ContributionMetrics, Grade, HeatType, RankCounts};

/// Level-bonus fixed-point denominator (`10^8`).
pub const BONUS_ONE: u128 = 100_000_000;
/// Smooth surge-damping knee numerator (`60 / 1000 = 6%` of current XP).
pub const SURGE_KNEE_RATIO: f64 = 0.06;
/// Passive GitHub Actions workflow-run XP divisor.
pub const ACTION_PASSIVE_DIV: f64 = 25.0;
/// Cycle Prestige Resonance logarithmic growth rate.
pub const RESONANCE_K: f64 = 0.0078;
/// Cycle Prestige Resonance boost amplification alpha.
pub const RESONANCE_BOOST_ALPHA: f64 = 0.16;
/// Digit depth (`log10(cur_xp)`) where Cycle Prestige Resonance begins ramping.
pub const RESONANCE_START_DIGITS: f64 = 12.0;
/// Digit depth where Resonance smoothly bends from Year-1 sprint (`D`) into `t^5.3` cruise.
pub const RESONANCE_PIVOT_DIGITS: f64 = 15_000.0;
/// Smooth power-law taper exponent so `dD/dt ~ D^(1 - p)` => `D(t) ~ t^(1/p)` (M@1y, B@5y, T@10y).
pub const RESONANCE_TAPER_EXP: f64 = 0.19;
/// Quadratic boost polynomial denominator (`((20 + power) / 20)^2`).
pub const BOOST_POLY_DEN: u128 = 20;
/// Single-day active boost step (when starting a fresh boost).
pub const BOOST_STEP: i64 = 2;
/// Consecutive-day Pet Streak boost step.
pub const STREAK_STEP: i64 = 3;
/// Maximum idle-day decay (`10` = dormant `x0.0`).
pub const DECAY_MAX: i64 = 10;
/// Maximum contribution-momentum bonus added to daily boost step.
pub const MAX_CONTRIB_BOOST_BONUS: i64 = 8;
/// Code-lines bonus denominator (`10^6`).
pub const LINES_ONE: u128 = 1_000_000;
/// GitHub badge bonus denominator (`100`).
pub const BADGE_ONE: u64 = 100;
/// Unknown GitHub badge default weight per tier.
pub const BADGE_UNKNOWN_STEP: u64 = 100;
/// Evolution mastery ratio denominator (`100`).
pub const EVO_STEP: u64 = 100;
/// Total number of evolution stages per cycle (`len(STAGES) - 1 = 304`).
pub const EVO_MAX_STAGES: u64 = 304;
/// Exact `(lo, hi)` XP roll bounds per activity (`commits, prs, issues, reviews, stars, followers`).
pub const ACTIVITY_ROLL: [(u64, u64); 6] = [(1, 2), (2, 8), (2, 5), (2, 5), (5, 15), (10, 30)];
/// Integer floor midpoint `((lo + hi) // 2)` matching `pet/rules.py::ACTIVITY_XP`.
pub const ACTIVITY_XP: [u64; 6] = [1, 5, 3, 3, 10, 20];
/// Maximum exact individual rolls before expected-value tail kicks in (`pet/rules.py::ROLLS`).
pub const ROLLS_CAP: u64 = 1000;

const LN10: f64 = std::f64::consts::LN_10;

/// Deterministic `SplitMix64` PRNG (zero external crates).
#[derive(Clone, Debug)]
pub struct Rng(u64);

impl Rng {
    /// Seed a new deterministic generator.
    #[must_use]
    pub const fn new(seed: u64) -> Self {
        Self(seed ^ 0x9e37_79b9_7f4a_7c15)
    }

    /// Next uniformly distributed `u64`.
    #[inline]
    pub fn next_u64(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9e37_79b9_7f4a_7c15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
        z ^ (z >> 31)
    }

    /// Next uniform float in `[0.0, 1.0)`.
    #[inline]
    pub fn f64(&mut self) -> f64 {
        ((self.next_u64() >> 11) as f64) * (1.0 / ((1u64 << 53) as f64))
    }

    /// Next uniform integer in inclusive range `lo..=hi`.
    #[inline]
    pub fn range_u64(&mut self, lo: u64, hi: u64) -> u64 {
        debug_assert!(lo <= hi, "invalid roll range {lo}..={hi}");
        let span = hi - lo + 1;
        lo + (self.next_u64() % span)
    }
}

/// Exact integer square root for `u128` (`floor(sqrt(n))`).
#[must_use]
pub fn isqrt_u128(n: u128) -> u128 {
    if n < 2 {
        return n;
    }
    let mut x = 1u128 << ((128 - n.leading_zeros()).div_ceil(2));
    loop {
        let next = u128::midpoint(x, n / x);
        if next >= x {
            return x;
        }
        x = next;
    }
}

/// Exact pet level for a `u128` XP value (`floor(sqrt(xp / 10))`).
#[must_use]
pub fn level_u128(xp: u128) -> u128 {
    isqrt_u128(xp / 10)
}

/// Pet level for a [`SciNum`] XP value.
#[must_use]
pub fn level(xp: SciNum) -> SciNum {
    if xp.is_zero() {
        return SciNum::ZERO;
    }
    if let Some(exact) = xp.to_u128_approx() {
        if xp.exp() < 15 {
            return SciNum::from_u128(level_u128(exact));
        }
    }
    xp.checked_div_floor(SciNum::from_u128(10))
        .unwrap_or(SciNum::ZERO)
        .isqrt()
}

/// Expanding Infinite Scaled Cycle number (`1` for `< 10^12`, `2` for `[10^12, 10^36)`, etc.).
#[must_use]
pub fn cycle_of(lv: SciNum) -> u64 {
    if lv.is_zero() || lv.exp() < 12 {
        return 1;
    }
    let q = (lv.exp() as u128) / 12 + 1;
    u64::from(128 - q.leading_zeros())
}

/// Sorted Cycle 1 stage unlock levels from `.github/scripts/data/{pet-stages,pet-countries}.json`.
pub const CYCLE1_THRESHOLDS: [u128; 305] = [
    0,
    1,
    2,
    3,
    4,
    5,
    6,
    7,
    8,
    9,
    10,
    12,
    15,
    18,
    20,
    25,
    30,
    35,
    40,
    50,
    60,
    75,
    90,
    100,
    110,
    125,
    150,
    200,
    250,
    275,
    300,
    325,
    475,
    500,
    550,
    650,
    750,
    1000,
    1750,
    1969,
    1984,
    1985,
    1986,
    1996,
    1998,
    1999,
    2000,
    2002,
    2007,
    2013,
    2015,
    2018,
    2020,
    2500,
    3000,
    3500,
    5432,
    6000,
    10_000,
    10_240,
    15_000,
    20_000,
    22_000,
    30_000,
    75_000,
    100_000,
    192_006,
    382_013,
    500_000,
    812_018,
    1_000_000,
    1_011_984,
    1_292_016,
    1_552_007,
    1_682_017,
    1_752_016,
    2_132_018,
    2_552_015,
    2_782_006,
    2_842_006,
    2_962_021,
    3_042_025,
    3_112_020,
    3_142_023,
    5_000_000,
    6_122_023,
    10_000_000,
    20_000_000,
    26_112_016,
    30_112_022,
    35_000_000,
    40_000_000,
    45_000_000,
    50_000_000,
    55_000_000,
    60_000_000,
    65_000_000,
    70_000_000,
    75_000_000,
    80_000_000,
    84_000_000,
    88_000_000,
    92_000_000,
    95_000_000,
    98_000_000,
    100_000_000,
    106_000_000,
    112_000_000,
    119_000_000,
    126_000_000,
    133_000_000,
    141_000_000,
    149_000_000,
    158_000_000,
    167_000_000,
    177_000_000,
    188_000_000,
    199_000_000,
    211_000_000,
    223_000_000,
    236_000_000,
    250_000_000,
    266_000_000,
    284_000_000,
    302_000_000,
    322_000_000,
    343_000_000,
    365_000_000,
    389_000_000,
    414_000_000,
    441_000_000,
    469_000_000,
    500_000_000,
    535_000_000,
    572_000_000,
    612_000_000,
    654_000_000,
    699_000_000,
    748_000_000,
    800_000_000,
    1_000_000_000,
    1_050_000_000,
    1_110_000_000,
    1_170_000_000,
    1_240_000_000,
    1_310_000_000,
    1_380_000_000,
    1_450_000_000,
    1_530_000_000,
    1_620_000_000,
    1_700_000_000,
    1_800_000_000,
    1_900_000_000,
    2_000_000_000,
    2_100_000_000,
    2_200_000_000,
    2_310_000_000,
    2_430_000_000,
    2_550_000_000,
    2_670_000_000,
    2_800_000_000,
    2_940_000_000,
    3_090_000_000,
    3_240_000_000,
    3_400_000_000,
    3_570_000_000,
    3_740_000_000,
    3_930_000_000,
    4_120_000_000,
    4_330_000_000,
    4_540_000_000,
    4_760_000_000,
    5_000_000_000,
    5_270_000_000,
    5_550_000_000,
    5_850_000_000,
    6_160_000_000,
    6_490_000_000,
    6_840_000_000,
    7_210_000_000,
    7_590_000_000,
    8_000_000_000,
    8_370_000_000,
    8_750_000_000,
    9_160_000_000,
    9_580_000_000,
    10_000_000_000,
    10_500_000_000,
    11_000_000_000,
    11_500_000_000,
    12_000_000_000,
    15_000_000_000,
    15_700_000_000,
    16_300_000_000,
    17_000_000_000,
    17_800_000_000,
    18_600_000_000,
    19_400_000_000,
    20_200_000_000,
    21_100_000_000,
    22_000_000_000,
    25_000_000_000,
    26_400_000_000,
    27_800_000_000,
    29_300_000_000,
    30_900_000_000,
    32_600_000_000,
    34_400_000_000,
    36_300_000_000,
    38_300_000_000,
    40_400_000_000,
    42_600_000_000,
    44_900_000_000,
    47_400_000_000,
    50_000_000_000,
    51_800_000_000,
    53_600_000_000,
    55_500_000_000,
    57_500_000_000,
    59_600_000_000,
    61_700_000_000,
    63_900_000_000,
    66_200_000_000,
    68_500_000_000,
    71_000_000_000,
    73_500_000_000,
    76_100_000_000,
    78_800_000_000,
    81_600_000_000,
    84_500_000_000,
    87_600_000_000,
    90_700_000_000,
    93_900_000_000,
    97_300_000_000,
    101_000_000_000,
    104_000_000_000,
    108_000_000_000,
    112_000_000_000,
    116_000_000_000,
    120_000_000_000,
    125_000_000_000,
    129_000_000_000,
    134_000_000_000,
    139_000_000_000,
    144_000_000_000,
    150_000_000_000,
    155_000_000_000,
    161_000_000_000,
    167_000_000_000,
    173_000_000_000,
    180_000_000_000,
    187_000_000_000,
    194_000_000_000,
    201_000_000_000,
    209_000_000_000,
    216_000_000_000,
    224_000_000_000,
    233_000_000_000,
    242_000_000_000,
    251_000_000_000,
    260_000_000_000,
    270_000_000_000,
    280_000_000_000,
    289_000_000_000,
    299_000_000_000,
    308_000_000_000,
    318_000_000_000,
    329_000_000_000,
    340_000_000_000,
    351_000_000_000,
    362_000_000_000,
    374_000_000_000,
    386_000_000_000,
    399_000_000_000,
    412_000_000_000,
    425_000_000_000,
    439_000_000_000,
    454_000_000_000,
    468_000_000_000,
    484_000_000_000,
    499_000_000_000,
    516_000_000_000,
    533_000_000_000,
    550_000_000_000,
    565_000_000_000,
    580_000_000_000,
    596_000_000_000,
    612_000_000_000,
    629_000_000_000,
    646_000_000_000,
    664_000_000_000,
    682_000_000_000,
    700_000_000_000,
    720_000_000_000,
    739_000_000_000,
    759_000_000_000,
    780_000_000_000,
    799_000_000_000,
    819_000_000_000,
    840_000_000_000,
    861_000_000_000,
    882_000_000_000,
    904_000_000_000,
    927_000_000_000,
    950_000_000_000,
];

/// Expanding Infinite Scaled Cycle `(cycle, local_idx)` mirroring `pet/stages.py::stage_cycle`.
#[must_use]
pub fn stage_cycle(lv: SciNum, per_cycle: usize) -> (u64, usize) {
    let per_cycle = per_cycle.max(1);
    if lv.is_zero() {
        return (1, 0);
    }
    if lv.exp() < 12 {
        let exact_lv = lv.to_u128_approx().unwrap_or(0);
        let idx = CYCLE1_THRESHOLDS
            .partition_point(|&threshold| threshold <= exact_lv)
            .saturating_sub(1);
        return (1, idx.min(per_cycle));
    }
    let cycle = cycle_of(lv);
    let shift = u32::try_from(cycle.saturating_sub(1)).unwrap_or(62).min(62);
    let start = 12.0 * (((1u64 << shift) - 1) as f64);
    let width = (12u64 << shift) as f64;
    let frac = ((lv.log10() - start) / width).max(0.0);
    let local_idx = 1 + ((frac * (per_cycle as f64)) as usize).min(per_cycle - 1);
    (cycle, local_idx)
}

/// Cycle badge text (`""` on Cycle 1, `"★2"`, `"★1,000"`, etc. on Cycle 2+).
#[must_use]
pub fn cycle_badge(lv: SciNum) -> String {
    let c = cycle_of(lv);
    if c <= 1 {
        String::new()
    } else if c < 1_000_000 {
        format!("★{}", comma_u128(u128::from(c)))
    } else {
        format!("★{}", format_readable_i128(i128::from(c), 1_000_000))
    }
}

/// Rank multiplier `(100 / clamp(score, 1e-300, 100))^8` as `f64` (saturates past `f64::MAX`).
#[must_use]
pub fn rank_multiplier(score: f64) -> f64 {
    let top = if score.is_finite() {
        score.clamp(1e-300, 100.0)
    } else {
        100.0
    };
    (100.0 / top).powi(8)
}

/// Overflow-safe rank multiplier `(100 / clamp(score, 1e-300, 100))^8` as [`SciNum`]
/// (handles Conqueror `S★` `score = 0.0` -> `10^2416` without overflowing `f64`).
#[must_use]
pub fn rank_multiplier_sci(score: f64) -> SciNum {
    let top = if score.is_finite() {
        score.clamp(1e-300, 100.0)
    } else {
        100.0
    };
    let val = (100.0 / top).powi(8);
    if val.is_finite() && val < 1e200 {
        SciNum::new(val, 0)
    } else {
        SciNum::from_log10(8.0 * (2.0 - top.log10()))
    }
}

/// Activity stats multiplier `log10(10 + sum(count_i * ACTIVITY_XP_i))`.
#[must_use]
pub fn stats_multiplier(counts: RankCounts) -> f64 {
    let arr = counts.as_array();
    let units: f64 = arr
        .iter()
        .zip(ACTIVITY_XP.iter())
        .map(|(&c, &xp)| (c as f64) * (xp as f64))
        .sum();
    (10.0 + units).log10()
}

/// Combined rank × stats multiplier as `f64`.
#[must_use]
pub fn multiplier(score: f64, counts: RankCounts) -> f64 {
    rank_multiplier(score) * stats_multiplier(counts)
}

/// Overflow-safe combined rank × stats multiplier as [`SciNum`].
#[must_use]
pub fn multiplier_sci(score: f64, counts: RankCounts) -> SciNum {
    rank_multiplier_sci(score).mul_f64(stats_multiplier(counts))
}

/// Overflow-safe pure XP gain (`PetNum`) matching `pet/rules.py::pure_gain`.
#[must_use]
pub fn pure_gain_pet(base: u64, mult: SciNum, decay_pct: i64) -> PetNum {
    if decay_pct.min(DECAY_MAX) == DECAY_MAX || base == 0 || mult.is_zero() {
        return PetNum::zero();
    }
    let bm = mult.mul_f64(base as f64);
    if bm.exp() < 15 {
        let v = (bm.mantissa() * 10f64.powi(bm.exp() as i32)).floor() as u128;
        PetNum::from_u128(v.max(1))
    } else {
        PetNum::from_scinum(bm)
    }
}

/// GitHub achievement badge numerator (`BADGE_ONE + weighted_sum`) matching `pet/rules.py::badges_bonus_num`.
#[must_use]
pub fn badges_bonus_num(badges: &[(&str, i64)]) -> u64 {
    let mut bonus: u64 = 0;
    for &(raw_slug, raw_tier) in badges {
        let slug = raw_slug.trim().to_ascii_lowercase();
        if slug.is_empty() || raw_tier < 1 {
            continue;
        }
        let tier = (raw_tier.min(100)) as usize;
        let weights: Option<&[u64]> = match slug.as_str() {
            "quickdraw" | "yolo" => Some(&[25]),
            "heart-on-your-sleeve" | "open-sourcerer" => Some(&[300]),
            "pair-extraordinaire" => Some(&[100, 300, 700, 1500]),
            "galaxy-brain" => Some(&[200, 600, 1500, 4000]),
            "pull-shark" => Some(&[100, 400, 1600, 6400]),
            "starstruck" => Some(&[300, 1500, 5000, 20000]),
            "public-sponsor" => Some(&[250]),
            "arctic-code-vault-contributor" => Some(&[2500]),
            "mars-2020-contributor" => Some(&[10000]),
            _ => None,
        };
        if let Some(w) = weights {
            if tier <= w.len() {
                bonus = bonus.saturating_add(w[tier - 1]);
            } else {
                let last = w[w.len() - 1];
                let extra = ((tier - w.len()) as u64).saturating_mul(last);
                bonus = bonus.saturating_add(last.saturating_add(extra));
            }
        } else {
            bonus = bonus.saturating_add(BADGE_UNKNOWN_STEP.saturating_mul(tier as u64));
        }
    }
    BADGE_ONE.saturating_add(bonus)
}

/// Super-linear code-lines bonus numerator (`LINES_ONE + isqrt((added + removed)^3) / 1000`).
#[must_use]
pub fn lines_bonus_num(added: u128, removed: u128) -> u128 {
    let total = added.saturating_add(removed);
    if total == 0 {
        return LINES_ONE;
    }
    if let Some(sq) = total.checked_mul(total).and_then(|v| v.checked_mul(total)) {
        return LINES_ONE.saturating_add(isqrt_u128(sq) / 1000);
    }
    // Overflow-safe fallback for astronomical line totals (> 10^12)
    let est = ((total as f64).powf(1.5) / 1000.0).floor();
    if est.is_finite() && est < (u128::MAX as f64) {
        LINES_ONE.saturating_add(est as u128)
    } else {
        u128::MAX
    }
}

/// Exact integer level bonus numerator for moderate levels (`BONUS_ONE = 10^8`).
#[must_use]
pub fn level_bonus_u128(lv: u128, stage_idx: u64) -> u128 {
    let capped = stage_idx.min(EVO_MAX_STAGES);
    let num = u128::from(EVO_STEP + capped);
    let den = u128::from(EVO_STEP);
    let base = BONUS_ONE
        .saturating_add((BONUS_ONE / 1000).saturating_mul(lv))
        .saturating_add(lv.saturating_mul(lv));
    base.saturating_mul(num) / den
}

/// Decay/boost rational pair `(numerator, denominator)` matching `pet/rules.py::decay_multiplier_pair`.
#[must_use]
pub fn decay_multiplier_pair(decay_pct: i64) -> (u128, u128) {
    let dec = decay_pct.min(DECAY_MAX);
    if dec >= 0 {
        ((DECAY_MAX - dec) as u128, DECAY_MAX as u128)
    } else {
        let power = (-dec) as u128;
        let n = BOOST_POLY_DEN.saturating_add(power);
        (n.saturating_mul(n), BOOST_POLY_DEN * BOOST_POLY_DEN)
    }
}

/// Contribution-momentum bonus (`0..=8`) matching `pet/rules.py::contrib_boost_bonus`.
#[must_use]
pub fn contrib_boost_bonus(metrics: &ContributionMetrics) -> i64 {
    let current = metrics.current;
    let longest = metrics.longest.max(current);
    let prev_longest = metrics.prev_longest;
    let record = metrics.record && current >= longest && current >= 2;
    let active_30 = metrics.active_30.min(30);

    let streak_part: i64 = if current == 0 {
        0
    } else if current < 7 {
        1
    } else if current < 21 {
        2
    } else if current < 60 {
        3
    } else {
        4
    };

    let record_part: i64 = if current < 2 {
        0
    } else if (record && prev_longest > 0 && current > prev_longest) || (record && current >= 14) {
        3
    } else if record || current >= longest {
        2
    } else {
        i64::from(longest > 0 && current.saturating_mul(2) >= longest)
    };

    let avg_log2: i64 = if !metrics.avg_365.is_finite() || metrics.avg_365 < 1.0 {
        0
    } else if metrics.avg_365 >= 1e30 {
        6
    } else {
        let whole = metrics.avg_365 as u128;
        i64::from(128 - (1u128 + whole).leading_zeros() - 1).min(6)
    };
    let avg_part = (avg_log2 / 2).min(2);

    let palette_part: i64 = if active_30 >= 26 || metrics.heat_type == HeatType::Inferno {
        2
    } else {
        i64::from(active_30 >= 12 || metrics.heat_type == HeatType::OnFire)
    };

    let darkness_part: i64 = i64::from(metrics.heat_darkness_30.min(120) >= 48);
    let heat_part: i64 = i64::from((metrics.sum_30 / 30) >= 6);

    (streak_part + record_part + avg_part + palette_part + darkness_part + heat_part)
        .min(MAX_CONTRIB_BOOST_BONUS)
}

/// Decay/boost/streak state machine mirroring `pet/rules.py::record_activity`.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct DecayState {
    /// Stored decay (`<= 10`; negative values represent boost power).
    pub decay: i64,
    /// Stored consecutive active-day Pet Streak.
    pub streak: u64,
    /// Last active UTC day index (epoch seconds / 86400).
    pub active_day: Option<i64>,
    /// Boost bonus already applied on `active_day` (for same-day top-ups).
    pub day_bonus: Option<i64>,
}

impl DecayState {
    /// Effective decay on UTC day `today`.
    #[must_use]
    pub fn current_decay(self, today: i64) -> i64 {
        let base = self.decay.min(DECAY_MAX);
        match self.active_day {
            None => base,
            Some(last) => (base.saturating_add((today - last - 1).max(0))).min(DECAY_MAX),
        }
    }

    /// Effective Pet Streak on UTC day `today`.
    #[must_use]
    pub fn current_streak(self, today: i64) -> u64 {
        if self.current_decay(today) >= 0 || self.streak == 0 {
            return 0;
        }
        match self.active_day {
            None => self.streak,
            Some(last) => {
                if today - last <= 1 {
                    self.streak
                } else {
                    0
                }
            }
        }
    }

    /// Record real activity on UTC day `today` with contribution-momentum `boost_bonus` (`0..=8`).
    /// Returns `(decay_before, decay_after)`.
    pub fn record_activity(&mut self, today: i64, boost_bonus: i64) -> (i64, i64) {
        let before = self.current_decay(today);
        let bonus = boost_bonus.clamp(0, MAX_CONTRIB_BOOST_BONUS);
        if let Some(last) = self.active_day {
            if today <= last {
                if today == last && before < 0 {
                    if let Some(raw_applied) = self.day_bonus {
                        let applied = raw_applied.clamp(0, MAX_CONTRIB_BOOST_BONUS);
                        let target = if self.current_streak(today) >= 2 {
                            bonus
                        } else {
                            bonus / 2
                        };
                        if target > applied {
                            let after = before - (target - applied);
                            self.decay = after;
                            self.day_bonus = Some(target);
                            return (before, after);
                        }
                    }
                }
                return (before, before);
            }
        }

        let (after, new_streak, applied) = if self.active_day.is_none() && before == 0 {
            (0, 0, None)
        } else if before > 0 {
            (before - 1, 0, None)
        } else {
            let cur_streak = self.current_streak(today);
            if cur_streak >= 1 && self.active_day == Some(today - 1) {
                (before - (STREAK_STEP + bonus), cur_streak + 1, Some(bonus))
            } else {
                (before - (BOOST_STEP + bonus / 2), 1, Some(bonus / 2))
            }
        };

        self.decay = after;
        self.streak = new_streak;
        self.active_day = Some(today);
        self.day_bonus = applied;
        (before, after)
    }
}

/// Pure XP gain (visitor leaderboard score: ignores level bonus, boost, lines, and badges).
#[must_use]
pub fn pure_gain(base: u64, mult: f64, decay_pct: i64) -> u128 {
    if decay_pct.min(DECAY_MAX) == DECAY_MAX || base == 0 || !mult.is_finite() || mult <= 0.0 {
        return 0;
    }
    let val = ((base as f64) * mult).floor();
    if val < 1.0 {
        1
    } else if val >= (u128::MAX as f64) {
        u128::MAX
    } else {
        val as u128
    }
}

/// Event-type scaling mode for [`compute_gain`].
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum EventKind {
    /// Active owner/visitor activity (`scale_div = 1`, eligible for Cycle Prestige Resonance).
    Active,
    /// Passive GitHub Actions workflow runs (`scale_div = 25`, never triggers Resonance).
    PassiveAction,
}

/// Smooth Cycle Prestige Resonance digit-depth bonus (`log10` increment).
///
/// Uses `d_eff(D) = D / (1 + D / RESONANCE_PIVOT_DIGITS)^(1/6)` so active accounts sprint to
/// ~Million digits in Year 1, cruise at `D(t) ~ t^6` through ~Billion digits in Year 5 and
/// ~Trillion digits in Year 10, and remain strictly ordered & finite over 100 years.
#[must_use]
pub fn resonance_delta(log10_xp: f64, ln_ratio: f64, dec_eff: i64) -> f64 {
    if dec_eff > 0 || log10_xp <= RESONANCE_START_DIGITS || ln_ratio <= 0.0 {
        return 0.0;
    }
    let ramp = ((log10_xp - RESONANCE_START_DIGITS) / RESONANCE_START_DIGITS).min(1.0);
    let boost_fac = if dec_eff < 0 {
        1.0 + RESONANCE_BOOST_ALPHA * (1.0 + (-dec_eff) as f64).ln()
    } else {
        1.0
    };
    let d_eff = log10_xp / (1.0 + log10_xp / RESONANCE_PIVOT_DIGITS).powf(RESONANCE_TAPER_EXP);
    RESONANCE_K * d_eff * (1.0 + ln_ratio).ln() * boost_fac * ramp
}

/// Compute damped XP gain (including smooth 6% surge knee and Cycle Prestige Resonance).
#[must_use]
pub fn compute_gain(
    base: f64,
    mult: f64,
    lv: SciNum,
    decay_pct: i64,
    lines_mult: f64,
    badge_mult: f64,
    kind: EventKind,
) -> SciNum {
    let dec_eff = decay_pct.min(DECAY_MAX);
    if base <= 0.0 || dec_eff >= DECAY_MAX || !mult.is_finite() || mult <= 0.0 {
        return SciNum::ZERO;
    }
    let scale_div = match kind {
        EventKind::Active => 1.0,
        EventKind::PassiveAction => ACTION_PASSIVE_DIV,
    };
    let boost = if dec_eff < 0 {
        let den = BOOST_POLY_DEN as f64;
        ((den + (-dec_eff) as f64) / den).powi(2)
    } else {
        ((DECAY_MAX - dec_eff) as f64) / (DECAY_MAX as f64)
    };
    let raw_no_lv_lin = base * mult * boost * lines_mult * badge_mult / scale_div;
    let log10_raw_no_lv = raw_no_lv_lin.max(1e-9).log10();

    let lv_log10 = lv.log10();
    let (cycle, local_idx) = stage_cycle(lv, EVO_MAX_STAGES as usize);
    let stage_idx = (cycle.saturating_sub(1))
        .saturating_mul(EVO_MAX_STAGES)
        .saturating_add(local_idx as u64)
        .min(EVO_MAX_STAGES);
    let evo_ratio = ((EVO_STEP + stage_idx) as f64) / (EVO_STEP as f64);
    let bonus_one_f = BONUS_ONE as f64;
    let log10_lv_bonus = if lv.is_zero() {
        evo_ratio.log10()
    } else if lv.exp() >= 14 {
        2.0 * lv_log10 - bonus_one_f.log10() + evo_ratio.log10()
    } else {
        let lv_f = lv.mantissa() * 10f64.powi(lv.exp() as i32);
        (((bonus_one_f + (bonus_one_f / 1000.0) * lv_f + lv_f * lv_f) / bonus_one_f) * evo_ratio)
            .log10()
    };

    let log10_raw = log10_raw_no_lv + log10_lv_bonus;
    let cur_xp_log10 = if lv.is_zero() {
        0.0
    } else {
        2.0 * lv_log10 + 1.0
    };
    let xp_knee_offset = (SURGE_KNEE_RATIO / scale_div).log10()
        + if dec_eff > 0 {
            (((DECAY_MAX - dec_eff) as f64) / (DECAY_MAX as f64)).log10()
        } else {
            0.0
        };
    let xp_knee_log10 = cur_xp_log10 + xp_knee_offset;
    let use_xp_knee = cur_xp_log10 > 1.0 && xp_knee_log10 >= log10_raw_no_lv;
    let log10_knee = if use_xp_knee {
        xp_knee_log10
    } else {
        log10_raw_no_lv
    };
    // Exact cancellation of `2 * lv_log10` prevents f64 ULP loss past 10^15 digits
    let log10_diff = if cur_xp_log10 > 1.0 {
        if use_xp_knee {
            let lv_minus_xp = if lv.exp() >= 14 {
                -bonus_one_f.log10() + evo_ratio.log10() - 1.0
            } else {
                log10_lv_bonus - cur_xp_log10
            };
            log10_raw_no_lv + lv_minus_xp - xp_knee_offset
        } else {
            log10_lv_bonus
        }
    } else {
        0.0
    };

    let log10_gain = if cur_xp_log10 > 1.0 && log10_diff > 0.0 {
        let ln_ratio = (log10_diff * LN10).max(0.0);
        let d_res = if kind == EventKind::Active {
            resonance_delta(cur_xp_log10, ln_ratio, dec_eff)
        } else {
            0.0
        };
        log10_knee + (1.0 + ln_ratio).ln() / LN10 + d_res
    } else {
        log10_raw
    };

    let out = SciNum::from_log10(log10_gain);
    if out.is_zero() {
        SciNum::from_u128(1)
    } else {
        out
    }
}

/// Roll `n` dice in `lo..=hi` (capping individual draws at [`ROLLS_CAP`] like `pet/rules.py::roll`).
#[must_use]
pub fn roll(rng: &mut Rng, lo: u64, hi: u64, n: u64) -> f64 {
    let rolled = n.min(ROLLS_CAP);
    let mut sum = 0u128;
    for _ in 0..rolled {
        sum += u128::from(rng.range_u64(lo, hi));
    }
    let tail = (u128::from(n - rolled) * (u128::from(lo) + u128::from(hi))) / 2;
    (sum + tail) as f64
}

/// Roll main crit tiers (`0.01% x240,905`, `0.1% x1,000`, `1% x50`, `10% x5`).
#[must_use]
pub fn roll_crit(rng: &mut Rng) -> f64 {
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

/// Roll passive GitHub Actions crit tier (`5% x5`).
#[must_use]
pub fn roll_action_crit(rng: &mut Rng) -> f64 {
    if rng.f64() < 0.05 {
        5.0
    } else {
        1.0
    }
}

/// Pet level for a hybrid [`PetNum`] XP value.
#[must_use]
pub fn level_pet(xp: &PetNum) -> PetNum {
    xp.div_u128(10).isqrt()
}

/// Exact Expanding Infinite Scaled Cycle `(cycle, local_idx)` using the 305 sorted stage thresholds.
#[must_use]
pub fn stage_cycle_exact(data: &EngineData, lv: &PetNum) -> (u64, usize) {
    let n = data.stages.len();
    if lv.is_zero() || n <= 1 {
        return (1, 0);
    }
    if let Some(exact_lv) = lv.as_u128() {
        if exact_lv < 1_000_000_000_000 {
            let idx = data.stages.partition_point(|s| s.level <= exact_lv);
            return (1, idx.saturating_sub(1));
        }
    }
    let exp10 = lv.exp10();
    if exp10 < 12 {
        let exact_lv = lv.as_u128().unwrap_or(0);
        let idx = data.stages.partition_point(|s| s.level <= exact_lv);
        return (1, idx.saturating_sub(1));
    }
    let cycle = cycle_of(lv.to_scinum());
    let shift = u32::try_from(cycle.saturating_sub(1)).unwrap_or(62).min(62);
    let start = 12.0 * (((1u64 << shift) - 1) as f64);
    let width = (12u64 << shift) as f64;
    let frac = ((lv.log10() - start) / width).max(0.0);
    let per_cycle = (n - 1).max(1);
    let local_idx = 1 + ((frac * (per_cycle as f64)) as usize).min(per_cycle - 1);
    (cycle, local_idx)
}

/// Smooth `[0.0, 0.9999]` within-stage fractional progress for giant Cycle 2+ levels.
#[must_use]
pub fn stage_progress(data: &EngineData, lv: &PetNum) -> f64 {
    let n = data.stages.len();
    if lv.is_zero() || n <= 1 || lv.exp10() < 12 {
        return 0.0;
    }
    let cycle = cycle_of(lv.to_scinum());
    let shift = u32::try_from(cycle.saturating_sub(1)).unwrap_or(62).min(62);
    let start = 12.0 * (((1u64 << shift) - 1) as f64);
    let width = (12u64 << shift) as f64;
    let per_cycle = (n - 1).max(1) as f64;
    let pos = ((lv.log10() - start) / width).max(0.0) * per_cycle;
    (pos - pos.floor()).clamp(0.0, 0.9999)
}

/// Global stage index `(cycle - 1) * (len(STAGES) - 1) + local_idx`.
#[must_use]
pub fn stage_index_exact(data: &EngineData, lv: &PetNum) -> u64 {
    let (cycle, local_idx) = stage_cycle_exact(data, lv);
    let per_cycle = data.stages.len().saturating_sub(1).max(1) as u64;
    (cycle.saturating_sub(1))
        .saturating_mul(per_cycle)
        .saturating_add(local_idx as u64)
}

/// Format a multiplier matching `pet/rules.py::times`.
#[must_use]
pub fn times(mult: f64) -> String {
    if !mult.is_finite() || mult <= 0.0 {
        return "×1.0".to_owned();
    }
    if mult < 999.95 {
        format!("×{mult:.1}")
    } else if mult < 1e15 {
        format!("×{}", format_readable_i128(mult.round() as i128, 1_000_000))
    } else {
        format!("×{}", format_readable_sci(mult, 0))
    }
}

/// Format an overflow-safe [`SciNum`] multiplier matching `pet/rules.py::times`.
#[must_use]
pub fn times_sci(mult: SciNum) -> String {
    if mult.is_zero() {
        return "×1.0".to_owned();
    }
    if mult.exp() < 3 {
        let val = mult.mantissa() * 10f64.powi(mult.exp() as i32);
        if val < 999.95 {
            return format!("×{val:.1}");
        }
    }
    if mult.exp() < 15 {
        let val = (mult.mantissa() * 10f64.powi(mult.exp() as i32))
            .round()
            .max(1000.0) as i128;
        return format!("×{}", format_readable_i128(val, 1_000_000));
    }
    format!("×{}", format_readable_sci(mult.mantissa(), mult.exp()))
}

/// Format a fixed-point bonus (`num / one`) matching `pet/rules.py::_fixed_bonus_text`.
#[must_use]
pub fn fixed_bonus_text(num: u128, one: u128) -> String {
    if num >= 1_000_000u128.saturating_mul(one) {
        return format!("×{}", format_readable_i128((num / one) as i128, 1_000_000));
    }
    let places: u32 = if num < 1_000u128.saturating_mul(one) {
        2
    } else {
        0
    };
    let scale = 10u128.pow(places);
    let rounded = (num.saturating_mul(scale) + one / 2) / one;
    let whole = rounded / scale;
    let part = rounded % scale;
    if whole >= 1_000_000 {
        return format!("×{}", format_readable_i128(whole as i128, 1_000_000));
    }
    if whole >= 1_000 && places == 2 {
        return format!("×{}", comma_u128(whole));
    }
    if places > 0 {
        format!(
            "×{}.{part:0width$}",
            comma_u128(whole),
            width = places as usize
        )
    } else {
        format!("×{}", comma_u128(whole))
    }
}

/// Formatted GitHub badges bonus text (e.g. `"×1.25"`, `"×65.00"`).
#[must_use]
pub fn badges_bonus_text(badges: &[(&str, i64)]) -> String {
    fixed_bonus_text(u128::from(badges_bonus_num(badges)), u128::from(BADGE_ONE))
}

/// Formatted code-lines bonus text (e.g. `"×2.00"`).
#[must_use]
pub fn lines_bonus_text(added: u128, removed: u128) -> String {
    fixed_bonus_text(lines_bonus_num(added, removed), LINES_ONE)
}

/// Exact level bonus as [`PetNum`] (matches `pet/rules.py::level_bonus`).
#[must_use]
pub fn level_bonus_pet(data: &EngineData, lv: &PetNum) -> PetNum {
    let idx = stage_index_exact(data, lv).min(EVO_MAX_STAGES);
    let num = EVO_STEP + idx;
    let den = u128::from(EVO_STEP);
    match lv {
        PetNum::Int(exact) if exact.dec_digits() <= 498 => {
            let base = BigUint::from_u128(BONUS_ONE)
                .add(&exact.mul_u64((BONUS_ONE / 1000) as u64))
                .add(&exact.mul(exact));
            PetNum::from_big(base.mul_u64(num).div_u128(den))
        }
        _ => {
            let s = lv.to_scinum();
            PetNum::from_scinum((s * s).mul_f64((num as f64) / (den as f64)))
        }
    }
}

/// Formatted level bonus text matching `pet/rules.py::bonus_text`.
#[must_use]
pub fn bonus_text(data: &EngineData, lv: &PetNum) -> String {
    let bonus = level_bonus_pet(data, lv);
    match &bonus {
        PetNum::Sci(s) => {
            let ratio = s
                .checked_div_floor(SciNum::from_u128(BONUS_ONE))
                .unwrap_or(SciNum::ZERO);
            format!("×{}", format_petnum(&PetNum::from_scinum(ratio), 1_000_000))
        }
        PetNum::Int(b_big) => {
            if let Some(b) = b_big.to_u128() {
                if b < 1_000_000_000_000u128.saturating_mul(BONUS_ONE) {
                    let exact_lv = lv.as_u128().unwrap_or(0);
                    let idx = stage_index_exact(data, lv).min(EVO_MAX_STAGES);
                    let num = u128::from(EVO_STEP + idx);
                    let den = u128::from(EVO_STEP);
                    let step = ((BONUS_ONE / 1000) + 2 * exact_lv + 1).saturating_mul(num) / den;
                    let mut places = 0u32;
                    while places < 3 && step.saturating_mul(10u128.pow(places)) < BONUS_ONE {
                        places += 1;
                    }
                    let scale = 10u128.pow(places);
                    let rounded = (b.saturating_mul(scale) + BONUS_ONE / 2) / BONUS_ONE;
                    let whole = rounded / scale;
                    let part = rounded % scale;
                    if places > 0 {
                        return format!(
                            "×{}.{part:0width$}",
                            comma_u128(whole),
                            width = places as usize
                        );
                    }
                    return format!("×{}", comma_u128(whole));
                }
            }
            format!(
                "×{}",
                format_petnum(&PetNum::Int(b_big.div_u128(BONUS_ONE)), 1_000_000)
            )
        }
    }
}

/// Formatted Pet Streak days text (`"4d"`, `"1.2 Million-d"`).
#[must_use]
pub fn streak_days_text(days: u64) -> String {
    if days < 1_000_000 {
        format!("{}d", comma_u128(u128::from(days)))
    } else {
        format!("{}-d", format_readable_i128(i128::from(days), 1_000_000))
    }
}

/// Formatted Pet Decay / Boost multiplier text matching `pet/rules.py::decay_text`.
#[must_use]
pub fn decay_text(decay_pct: i64) -> String {
    let dec = decay_pct.min(DECAY_MAX);
    if dec >= 0 {
        let num = DECAY_MAX - dec;
        return format!("×{}.{}", num / DECAY_MAX, num % DECAY_MAX);
    }
    let power = (-dec) as f64;
    let den = BOOST_POLY_DEN as f64;
    let val = ((den + power) / den).powi(2);
    if !val.is_finite() {
        return "×1e15".to_owned();
    }
    let exp10 = val.log10().floor() as i128;
    if exp10 < 6 {
        if exp10 < 2 {
            let rounded = (val * 100.0).round() / 100.0;
            if rounded < 100.0 {
                return format!("×{rounded:.2}");
            }
            return format!("×{}", comma_u128(rounded.round() as u128));
        }
        let whole = val.round() as u128;
        return if whole >= 1_000_000 {
            format!("×{}", format_readable_i128(whole as i128, 1_000_000))
        } else {
            format!("×{}", comma_u128(whole))
        };
    }
    if exp10 > i128::from(MAX_NAMED_EXPONENT) {
        return format!("×1e{}", format_readable_i128(exp10, 1_000_000));
    }
    let named = format_readable_sci(val, 0);
    if named.len() > 36 {
        let mant = val / 10f64.powi(exp10 as i32);
        let mut m_round = (mant * 10.0).round() / 10.0;
        let mut e = exp10;
        if m_round >= 10.0 {
            m_round = 1.0;
            e += 1;
        }
        let raw = format!("{m_round:.1}");
        let trimmed = raw.trim_end_matches('0').trim_end_matches('.');
        return format!("×{trimmed}e{}", format_readable_i128(e, 1_000_000));
    }
    format!("×{named}")
}

/// Crit tier CSS style name matching `pet/rules.py::crit_style`.
#[must_use]
pub const fn crit_style(mult: u64) -> &'static str {
    if mult >= 240_905 {
        "ultra"
    } else if mult >= 1_000 {
        "mythic"
    } else if mult >= 50 {
        "mega"
    } else if mult >= 5 {
        "lucky"
    } else {
        ""
    }
}

/// Exact `(raw_before_damp, raw_without_level_bonus, final_gain)` for a [`PetNum`] level
/// with optional passive `scale_div` (`1` for active events, `25` for passive Actions).
#[must_use]
#[allow(clippy::too_many_arguments)]
pub fn gain_exact_or_damped_parts(
    data: &EngineData,
    base: u128,
    mult: SciNum,
    lv: &PetNum,
    decay_pct: i64,
    lines: [u128; 2],
    badges: &[(&str, i64)],
    scale_div: u64,
) -> (PetNum, PetNum, PetNum) {
    let (dec_num, dec_den) = decay_multiplier_pair(decay_pct);
    if dec_num == 0 || base == 0 || mult.is_zero() {
        return (PetNum::zero(), PetNum::zero(), PetNum::zero());
    }
    let div = u128::from(scale_div.max(1));
    let lines_num = lines_bonus_num(lines[0], lines[1]);
    let badge_num = u128::from(badges_bonus_num(badges));

    let lv_b = level_bonus_pet(data, lv);
    let base_mult = mult * SciNum::from_u128(base);

    // Match `int(base * mult)` truncation BEFORE multiplying by decay/lines/badges/level_bonus.
    let (raw_before_damp, raw_no_lv) = if base_mult.exp() < 15 {
        let bm_exact = if base_mult.is_zero() {
            0u128
        } else {
            (base_mult.mantissa() * 10f64.powi(base_mult.exp() as i32))
                .floor()
                .max(0.0) as u128
        };
        if bm_exact == 0 {
            return (PetNum::zero(), PetNum::zero(), PetNum::from_u128(1));
        }
        let ext_num = BigUint::from_u128(bm_exact)
            .mul(&BigUint::from_u128(dec_num))
            .mul(&BigUint::from_u128(lines_num))
            .mul(&BigUint::from_u128(badge_num));
        let ext_den = dec_den * LINES_ONE * u128::from(BADGE_ONE) * div;
        let raw_no_lv = PetNum::from_big(ext_num.div_u128(ext_den));
        let raw_before_damp = match &lv_b {
            PetNum::Int(lv_big) => {
                PetNum::from_big(ext_num.mul(lv_big).div_u128(ext_den * BONUS_ONE))
            }
            PetNum::Sci(lv_sci) => {
                let raw_no_lv_log10 = (bm_exact as f64).log10()
                    + (dec_num as f64 / dec_den as f64).log10()
                    + (lines_num as f64 / LINES_ONE as f64).log10()
                    + (badge_num as f64 / BADGE_ONE as f64).log10()
                    - (div as f64).log10();
                PetNum::from_log10(raw_no_lv_log10 + (lv_sci.log10() - (BONUS_ONE as f64).log10()))
            }
        };
        (raw_before_damp, raw_no_lv)
    } else {
        let raw_no_lv_log10 = base_mult.log10()
            + (dec_num as f64 / dec_den as f64).log10()
            + (lines_num as f64 / LINES_ONE as f64).log10()
            + (badge_num as f64 / BADGE_ONE as f64).log10()
            - (div as f64).log10();
        let raw_no_lv = PetNum::from_log10(raw_no_lv_log10);
        let raw_before_damp =
            PetNum::from_log10(raw_no_lv_log10 + (lv_b.log10() - (BONUS_ONE as f64).log10()));
        (raw_before_damp, raw_no_lv)
    };

    let cur_xp = match lv {
        PetNum::Int(k) if k.dec_digits() <= 499 => PetNum::from_big(k.mul(k).mul_u64(10)),
        _ => {
            let s = lv.to_scinum();
            PetNum::from_scinum((s * s).mul_f64(10.0))
        }
    };
    let dec = decay_pct.min(DECAY_MAX);
    let mut xp_knee = cur_xp.mul_u128(60).div_u128(1000 * div);
    if dec > 0 {
        xp_knee = xp_knee
            .mul_u128((DECAY_MAX - dec) as u128)
            .div_u128(DECAY_MAX as u128);
    }
    let (knee, use_xp_knee) = if raw_no_lv >= xp_knee {
        (&raw_no_lv, false)
    } else {
        (&xp_knee, true)
    };

    let damped = if !knee.is_zero() && &raw_before_damp > knee {
        let log10_raw = raw_before_damp.log10();
        let log10_knee = knee.log10();
        let log10_xp = if cur_xp.is_zero() {
            0.0
        } else {
            cur_xp.log10()
        };
        // Avoid f64 ULP cancellation when log10_raw & log10_knee exceed 10^15
        let log10_diff = if log10_xp > 1e12 && use_xp_knee {
            let idx = stage_index_exact(data, lv).min(EVO_MAX_STAGES);
            let evo_ratio = ((EVO_STEP + idx) as f64) / (EVO_STEP as f64);
            let xp_knee_offset = (SURGE_KNEE_RATIO / (div as f64)).log10()
                + if dec > 0 {
                    (((DECAY_MAX - dec) as f64) / (DECAY_MAX as f64)).log10()
                } else {
                    0.0
                };
            (raw_no_lv.log10() - (BONUS_ONE as f64).log10() + evo_ratio.log10()
                - 1.0
                - xp_knee_offset)
                .max(0.0)
        } else {
            (log10_raw - log10_knee).max(0.0)
        };
        let ln_ratio = log10_diff * LN10;
        let d_res = if div == 1 {
            resonance_delta(log10_xp, ln_ratio, dec)
        } else {
            0.0
        };
        let log10_out = log10_knee + (1.0 + ln_ratio).ln() / LN10 + d_res;
        if d_res == 0.0 {
            if let Some(k_exact) = knee.as_u128() {
                if k_exact < 10_000_000_000_000_000 {
                    let v = ((k_exact as f64) * (1.0 + ln_ratio)).floor() as u128;
                    return (
                        raw_before_damp,
                        raw_no_lv,
                        PetNum::from_u128(v.max(k_exact).max(1)),
                    );
                }
            }
        }
        PetNum::from_log10(log10_out)
    } else {
        raw_before_damp.clone()
    };

    let final_gain = if damped.is_zero() {
        PetNum::from_u128(1)
    } else {
        damped
    };
    (raw_before_damp, raw_no_lv, final_gain)
}

/// Exact raw `(raw_before_damp, final_gain)` for active visits (`scale_div = 1`).
#[must_use]
pub fn gain_exact_or_damped(
    data: &EngineData,
    base: u64,
    mult: SciNum,
    lv: &PetNum,
    decay_pct: i64,
    lines: [u128; 2],
    badges: &[(&str, i64)],
) -> (PetNum, PetNum) {
    let (raw, _, gained) = gain_exact_or_damped_parts(
        data,
        u128::from(base),
        mult,
        lv,
        decay_pct,
        lines,
        badges,
        1,
    );
    (raw, gained)
}

/// Formatted total multiplier text matching `pet/rules.py::total_multiplier_text`.
#[must_use]
pub fn total_multiplier_text(
    data: &EngineData,
    score: f64,
    counts: RankCounts,
    lv: &PetNum,
    decay_pct: i64,
    lines: [u128; 2],
    badges: &[(&str, i64)],
) -> String {
    let (dec_num, dec_den) = decay_multiplier_pair(decay_pct);
    if dec_num == 0 {
        return "×0.0".to_owned();
    }
    let mult = multiplier_sci(score, counts);
    let lv_b = level_bonus_pet(data, lv);
    let lines_num = lines_bonus_num(lines[0], lines[1]);
    let badge_num = u128::from(badges_bonus_num(badges));

    if mult.exp() < 12 {
        if let PetNum::Int(ref lv_big) = lv_b {
            let ext_num = (mult.mantissa() * 10f64.powi((mult.exp() + 3) as i32))
                .floor()
                .max(0.0) as u128;
            let total_num = BigUint::from_u128(ext_num)
                .mul(lv_big)
                .mul(&BigUint::from_u128(dec_num))
                .mul(&BigUint::from_u128(lines_num))
                .mul(&BigUint::from_u128(badge_num));
            let total_den = 1000 * BONUS_ONE * dec_den * LINES_ONE * u128::from(BADGE_ONE);
            let half = BigUint::from_u128(total_den / 2);
            let tenths = total_num.mul_u64(10).add(&half).div_u128(total_den);
            if let Some(t) = tenths.to_u128().filter(|&v| v < 10_000) {
                return format!("×{}.{}", t / 10, t % 10);
            }
            let rounded = total_num.add(&half).div_u128(total_den);
            let val = PetNum::from_big(rounded).max(PetNum::from_u128(1000));
            return format!("×{}", format_petnum(&val, 1_000_000));
        }
    }

    let log10_total = mult.log10()
        + (lv_b.log10() - (BONUS_ONE as f64).log10())
        + (dec_num as f64 / dec_den as f64).log10()
        + (lines_num as f64 / LINES_ONE as f64).log10()
        + (badge_num as f64 / BADGE_ONE as f64).log10();

    if log10_total < 3.0 {
        let val = 10f64.powf(log10_total);
        let tenths = (val * 10.0).round() as u64;
        if tenths < 10_000 {
            return format!("×{}.{}", tenths / 10, tenths % 10);
        }
    }
    if log10_total < 15.0 {
        let val = 10f64.powf(log10_total).round().max(1000.0) as i128;
        return format!("×{}", format_readable_i128(val, 1_000_000));
    }
    format!(
        "×{}",
        format_petnum(&PetNum::from_log10(log10_total), 1_000_000)
    )
}

/// Hunger tier (`0..=3`, or `None` if never fed) matching `pet/stages.py::hunger`.
#[must_use]
pub fn hunger(last_fed: Option<f64>, now: f64) -> Option<usize> {
    let fed = last_fed?;
    let hours = (now - fed) / 3600.0;
    if hours < 6.0 {
        Some(0)
    } else if hours < 24.0 {
        Some(1)
    } else if hours < 72.0 {
        Some(2)
    } else {
        Some(3)
    }
}

/// Hydrated visit row used by `pet_card::render` and preview `apply_feed`.
#[derive(Clone, Debug)]
pub struct VisitRow {
    /// Visitor GitHub login.
    pub login: String,
    /// Action (`"feed"`, `"play"`, `"code"`).
    pub action: String,
    /// Visit Unix timestamp (if finite).
    pub when: Option<f64>,
    /// Visitor rank grade (if known).
    pub grade: Option<Grade>,
    /// Total pet XP awarded.
    pub xp: Option<PetNum>,
    /// Treat emoji.
    pub treat: String,
    /// Crit multiplier (`1`, `5`, `50`, `1000`, `240905`).
    pub crit: u64,
    /// Pure XP leaderboard score (absent on legacy visits).
    pub pure_xp: Option<PetNum>,
}

/// Hydrated pet state for rendering `pet.svg` and computing preview payouts.
#[derive(Clone, Debug, Default)]
pub struct PetState {
    /// Total accumulated pet XP.
    pub xp: PetNum,
    /// Total feed visits.
    pub feeds: u128,
    /// Total play visits.
    pub plays: u128,
    /// Last fed Unix timestamp.
    pub last_fed: Option<f64>,
    /// Recent visits (newest first).
    pub recent: Vec<VisitRow>,
    /// Optional saved Top Pure XP visits.
    pub top: Option<Vec<VisitRow>>,
    /// Decay/boost state machine.
    pub decay_state: DecayState,
    /// Owner code lines `[added, removed]`.
    pub lines: [u128; 2],
    /// Owner GitHub badges `(slug, tier)`.
    pub badges: Vec<(String, i64)>,
    /// Owner GitHub login.
    pub owner: Option<String>,
    /// Owner README grade.
    pub rank: Option<Grade>,
    /// Owner README score.
    pub score: f64,
    /// Owner seen activity counts.
    pub seen: RankCounts,
    /// True when XP includes a surge-damped gain whose precision is coarser than one level span.
    pub xp_approx: bool,
}

/// Whether a surge-damped gain lacks single-level precision (rounding error could shift the
/// single-level XP remainder), so the progress meter should render smooth `stage_progress`.
#[must_use]
pub fn is_damped_gain_approx(raw: &PetNum, gained: &PetNum, lv_after: &PetNum) -> bool {
    raw != gained && !gained.is_zero() && gained.exp10() >= lv_after.exp10() + 11
}

/// Format a pet card number with compact scientific fallback past `max_chars` (matches `pet/card.py::_fit_num`).
#[must_use]
pub fn fit_card_num(value: &PetNum, threshold: u128, max_chars: usize) -> String {
    let text = format_petnum(value, threshold);
    if text.len() <= max_chars {
        return text;
    }
    let sci = value.to_scinum();
    if sci.is_zero() {
        return "0".to_owned();
    }
    let mut m_round = (sci.mantissa() * 10.0).round() / 10.0;
    let mut exp = sci.exp();
    if m_round >= 10.0 {
        m_round = 1.0;
        exp += 1;
    }
    let raw = format!("{m_round:.1}");
    let m_txt = raw.trim_end_matches('0').trim_end_matches('.');
    format!("{m_txt}e{}", format_readable_i128(exp, 1_000_000))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::rank::contribution_metrics;

    #[test]
    fn levels_cycles_and_badges_match_python_rules() {
        for k in [0u128, 1, 2, 3, 1_000_000, 10_000_000_000] {
            assert_eq!(level_u128(10 * k * k), k);
            if k > 0 {
                assert_eq!(level_u128(10 * k * k - 1), k - 1);
            }
        }
        assert_eq!(cycle_of(SciNum::ZERO), 1);
        assert_eq!(cycle_of(SciNum::from_u128(999_999_999_999)), 1);
        assert_eq!(cycle_badge(SciNum::from_u128(999_999_999_999)), "");
        for (exp, want_cycle, want_badge) in [
            (12, 2, "★2"),
            (35, 2, "★2"),
            (36, 3, "★3"),
            (83, 3, "★3"),
            (84, 4, "★4"),
            (180, 5, "★5"),
            (12275, 10, "★10"),
            (12276, 11, "★11"),
        ] {
            let lv = SciNum::new(1.0, exp);
            assert_eq!(cycle_of(lv), want_cycle, "exp={exp}");
            assert_eq!(cycle_badge(lv), want_badge, "exp={exp}");
        }

        assert_eq!(
            stage_cycle(SciNum::from_u128(1000), EVO_MAX_STAGES as usize),
            (1, 37)
        );
        let g1000 = compute_gain(
            100.0,
            1.0,
            SciNum::from_u128(1000),
            0,
            1.0,
            1.0,
            EventKind::Active,
        );
        assert_eq!(g1000.to_u128_approx(), Some(275));

        // Linear bonus stays continuous and strictly increasing across lv=1,000,000 -> 1,000,001
        let g_1m = compute_gain(
            100.0,
            1.0,
            SciNum::from_u128(1_000_000),
            0,
            1.0,
            1.0,
            EventKind::Active,
        );
        let g_1m1 = compute_gain(
            100.0,
            1.0,
            SciNum::from_u128(1_000_001),
            0,
            1.0,
            1.0,
            EventKind::Active,
        );
        assert!(
            g_1m1 >= g_1m,
            "gain dropped at 1M boundary: {g_1m} -> {g_1m1}"
        );

        // Expected-value tail floors complete product `(n - 1000) * (lo + hi) / 2` (1002 -> +3, not +2)
        let mut r1 = Rng::new(77);
        let mut r2 = Rng::new(77);
        let first_1000 = roll(&mut r1, 1, 2, 1000);
        let all_1002 = roll(&mut r2, 1, 2, 1002);
        assert_eq!((all_1002 - first_1000).round() as u64, 3);

        assert_eq!(badges_bonus_num(&[]), BADGE_ONE);
        assert_eq!(badges_bonus_num(&[("pull-shark", 1)]), 200);
        assert_eq!(badges_bonus_num(&[("pull-shark", 4)]), 6500);
        assert_eq!(badges_bonus_num(&[("starstruck", 4)]), 20100);
        assert_eq!(badges_bonus_num(&[("future-badge", 2)]), 300);
        assert_eq!(badges_bonus_num(&[("quickdraw", 1)]), 125);
        assert_eq!(lines_bonus_num(0, 0), LINES_ONE);
        assert_eq!(lines_bonus_num(1_000_000, 0), 2 * LINES_ONE);
    }

    #[test]
    fn decay_boost_streak_and_same_day_bonus_topup() {
        let mut st = DecayState::default();
        // Day 20000 establishes baseline x1.0
        assert_eq!(st.record_activity(20_000, 0), (0, 0));
        // Day 20001 enters 1-day Boost (-2)
        assert_eq!(st.record_activity(20_001, 0), (0, -2));
        assert_eq!(st.current_streak(20_001), 1);
        // Same-day top-up with contrib bonus=6 adds +3 (bonus // 2)
        assert_eq!(st.record_activity(20_001, 6), (-2, -5));
        // Day 20002 enters 2d Pet Streak (-5 - (3 + 6) = -14)
        assert_eq!(st.record_activity(20_002, 6), (-5, -14));
        assert_eq!(st.current_streak(20_002), 2);
        // 30 idle days reach dormancy cap DECAY_MAX = 10
        assert_eq!(st.current_decay(20_032), DECAY_MAX);
        assert_eq!(st.current_streak(20_032), 0);
        // Reopening from dormancy pays 0 (before == 10) and steps decay to 9
        assert_eq!(st.record_activity(20_032, 8), (DECAY_MAX, DECAY_MAX - 1));
    }

    #[test]
    fn contrib_boost_bonus_scales_with_streak_record_and_heat() {
        let idle = contribution_metrics(&[0; 30]);
        assert_eq!(contrib_boost_bonus(&idle), 0);

        let inferno = contribution_metrics(&[10; 65]);
        assert_eq!(contrib_boost_bonus(&inferno), MAX_CONTRIB_BOOST_BONUS);
    }

    #[test]
    fn pure_gain_excludes_owner_multipliers_and_respects_dormancy() {
        let mult = multiplier(25.0, RankCounts::from_array([500, 20, 10, 10, 50, 20]));
        let g = compute_gain(
            10.0,
            mult,
            SciNum::from_u128(5_000),
            -10,
            25.0,
            201.0,
            EventKind::Active,
        );
        let p = pure_gain(10, mult, -10);
        assert!(g > SciNum::from_u128(p));
        assert_eq!(p, pure_gain(10, mult, 0));
        assert_eq!(pure_gain(10, mult, DECAY_MAX), 0);
    }

    #[test]
    fn gain_exact_or_damped_truncates_fractional_base_mult_before_bonuses() {
        let bundle = format!(
            r#"{{"card_themes":{},"streak_copy":{},"pet_stages":{},"pet_countries":{}}}"#,
            include_str!("../../.github/scripts/data/card-themes.json"),
            include_str!("../../.github/scripts/data/streak-copy.json"),
            include_str!("../../.github/scripts/data/pet-stages.json"),
            include_str!("../../.github/scripts/data/pet-countries.json"),
        );
        let data = EngineData::from_bundle_json(&bundle).expect("repo data");
        // base=1, mult=1.9 -> int(1 * 1.9) == 1 (exact match to Python raw_gain_parts), NOT 1.9
        let lv = PetNum::from_log10(40.0);
        let (raw_19, gain_19) =
            gain_exact_or_damped(&data, 1, SciNum::new(1.9, 0), &lv, 0, [0, 0], &[]);
        let (raw_10, gain_10) =
            gain_exact_or_damped(&data, 1, SciNum::new(1.0, 0), &lv, 0, [0, 0], &[]);
        assert_eq!(raw_19, raw_10);
        assert_eq!(gain_19, gain_10);

        // base=5, mult=1.9 -> int(5 * 1.9) == 9, matching base=9, mult=1.0
        let (raw_5_19, gain_5_19) =
            gain_exact_or_damped(&data, 5, SciNum::new(1.9, 0), &lv, 0, [0, 0], &[]);
        let (raw_9_10, gain_9_10) =
            gain_exact_or_damped(&data, 9, SciNum::new(1.0, 0), &lv, 0, [0, 0], &[]);
        assert_eq!(raw_5_19, raw_9_10);
        assert_eq!(gain_5_19, gain_9_10);
    }
}
