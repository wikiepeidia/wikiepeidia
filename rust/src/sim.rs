//! Multithreaded 10-year and 100-year real-account economy simulator and Monte Carlo harness.

use std::thread;

use crate::bignum::SciNum;
use crate::infinite_number::full_name_from_exponent;
use crate::pet::{
    badges_bonus_num, compute_gain, cycle_of, level, lines_bonus_num, multiplier, roll,
    roll_action_crit, roll_crit, DecayState, EventKind, Rng, ACTIVITY_ROLL, BADGE_ONE, LINES_ONE,
};
use crate::rank::{rank_score, RankCounts};

/// Representative real-world GitHub profile parameters for long-horizon progression simulations.
#[derive(Clone, Debug)]
pub struct Profile {
    /// Human-readable label printed in benchmark reports.
    pub name: &'static str,
    /// Baseline `[commits, prs, issues, reviews, stars, followers]`.
    pub counts: RankCounts,
    /// Total code lines modified (added + removed).
    pub lines_tot: u128,
    /// GitHub achievement badges (`(slug, tier)`).
    pub badges: &'static [(&'static str, i64)],
    /// Initial `log10(xp)` (`0.0` starts from zero XP).
    pub start_log10_xp: f64,
    /// Starting decay (`<= 10`; negative = active boost).
    pub start_decay: i64,
    /// Starting Pet Streak days.
    pub start_streak: u64,
    /// Daily `[commits, prs, issues, reviews]` added on active days.
    pub daily_counts: [u64; 4],
    /// Expected daily extra-activity units (repos, releases, comments, deployments).
    pub daily_extras_units: f64,
    /// Probability of real human activity on a given UTC day (`0.0` = AFK CI-only).
    pub active_prob: f64,
    /// Contribution-momentum boost bonus (`0..=8`).
    pub contrib_bonus: i64,
}

/// Summary metrics captured across Day 30, Year 1, Year 5, Year 10, and Year 100.
#[derive(Clone, Debug)]
pub struct SimReport {
    /// Profile label.
    pub name: &'static str,
    /// Initial `calculateRank.js` percentile (lower is better).
    pub score: f64,
    /// `log10(xp)` at Day 30.
    pub d30: f64,
    /// `log10(xp)` at Year 1 (Day 365).
    pub y1: f64,
    /// `log10(xp)` at Year 5 (Day 1,825).
    pub y5: f64,
    /// `log10(xp)` at Year 10 (Day 3,650).
    pub y10: f64,
    /// `log10(xp)` at Year 100 (Day 36,500).
    pub y100: f64,
    /// Evolution cycle badge at Year 10.
    pub cycle_10y: u64,
    /// Evolution cycle badge at Year 100.
    pub cycle_100y: u64,
    /// Byte length of serialized `xp` in `pet.json` at Year 10.
    pub json_xp_bytes_10y: usize,
    /// Roblox/idle-game scale name of `xp` at Year 10.
    pub scale_10y: String,
    /// Non-ultra crits triggered over the full run.
    pub crits_hit: u64,
    /// Secret Ultra Lucky (`x240,905`) crits triggered over the full run.
    pub ultras_hit: u64,
    /// Accumulated GitHub activity counts at the end of the simulation.
    pub final_totals: RankCounts,
}

/// The six canonical real-account profiles (`sindresorhus`, `antfu`, `wikiepeidia`, `B+`, `C`, `AFK`).
#[must_use]
pub fn default_profiles() -> [Profile; 6] {
    [
        Profile {
            name: "sindresorhus (S*)",
            counts: RankCounts::from_array([56_530, 2_594, 4_720, 720, 550_000, 85_440]),
            lines_tot: 10_000_000,
            badges: &[
                ("pull-shark", 4),
                ("starstruck", 4),
                ("galaxy-brain", 4),
                ("pair-extraordinaire", 3),
                ("arctic-code-vault-contributor", 1),
                ("public-sponsor", 1),
                ("yolo", 1),
                ("quickdraw", 1),
            ],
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
            counts: RankCounts::from_array([35_000, 2_303, 650, 5_980, 260_000, 41_482]),
            lines_tot: 8_000_000,
            badges: &[
                ("pull-shark", 4),
                ("starstruck", 4),
                ("galaxy-brain", 3),
                ("pair-extraordinaire", 3),
                ("public-sponsor", 1),
                ("yolo", 1),
            ],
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
            counts: RankCounts::from_array([1_800, 140, 45, 220, 25, 18]),
            lines_tot: 6_800_000,
            badges: &[
                ("pull-shark", 2),
                ("yolo", 1),
                ("quickdraw", 1),
                ("pair-extraordinaire", 1),
            ],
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
            counts: RankCounts::from_array([500, 40, 25, 35, 30, 20]),
            lines_tot: 200_000,
            badges: &[("pull-shark", 1), ("quickdraw", 1)],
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
            counts: RankCounts::from_array([40, 2, 2, 1, 1, 2]),
            lines_tot: 10_000,
            badges: &[],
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
            counts: RankCounts::from_array([1_800, 140, 45, 220, 25, 18]),
            lines_tot: 6_800_000,
            badges: &[("pull-shark", 2)],
            start_log10_xp: 365.0,
            start_decay: -40,
            start_streak: 4,
            daily_counts: [0, 0, 0, 0],
            daily_extras_units: 0.0,
            active_prob: 0.0,
            contrib_bonus: 0,
        },
    ]
}

/// Simulate one [`Profile`] for `days` UTC days using deterministic `seed`.
#[must_use]
pub fn simulate(p: &Profile, days: u32, seed: u64) -> SimReport {
    let mut rng = Rng::new(seed);
    let score = rank_score(p.counts);
    let mut totals = p.counts;
    let lines_mult = (lines_bonus_num(p.lines_tot, 0) as f64) / (LINES_ONE as f64);
    let badge_mult = (badges_bonus_num(p.badges) as f64) / (BADGE_ONE as f64);

    let mut xp = if p.start_log10_xp > 0.0 {
        SciNum::from_log10(p.start_log10_xp)
    } else {
        SciNum::ZERO
    };
    let mut decay_state = DecayState {
        decay: p.start_decay,
        streak: p.start_streak,
        active_day: if p.start_log10_xp > 0.0 {
            Some(20_800)
        } else {
            None
        },
        day_bonus: None,
    };

    let (mut d30, mut y1, mut y5, mut y10, mut y100) = (0.0, 0.0, 0.0, 0.0, 0.0);
    let (mut cycle_10y, mut json_xp_bytes_10y, mut scale_10y) = (1, 1, String::new());
    let (mut crits_hit, mut ultras_hit) = (0u64, 0u64);

    for day in 1..=days {
        let today = 20_800 + i64::from(day);
        let active = p.active_prob > 0.0 && rng.f64() < p.active_prob;
        let lv_today = level(xp);
        let mult = multiplier(score, totals);

        let mut apply_event = |rng: &mut Rng, base: f64, dec_eff: i64, kind: EventKind| {
            let g = compute_gain(base, mult, lv_today, dec_eff, lines_mult, badge_mult, kind);
            if g.is_zero() {
                return;
            }
            let crit = match kind {
                EventKind::Active => roll_crit(rng),
                EventKind::PassiveAction => roll_action_crit(rng),
            };
            if crit >= 240_905.0 {
                ultras_hit += 1;
            } else if crit > 1.0 {
                crits_hit += 1;
            }
            xp = xp + g.mul_f64(crit);
        };

        if p.active_prob == 0.0 {
            let act_base = roll(&mut rng, 1, 2, 6);
            let dec = decay_state.current_decay(today);
            apply_event(&mut rng, act_base, dec, EventKind::PassiveAction);
        } else if active {
            let (dec_before, dec_after) = decay_state.record_activity(today, p.contrib_bonus);
            totals.commits = totals.commits.saturating_add(u128::from(p.daily_counts[0]));
            totals.prs = totals.prs.saturating_add(u128::from(p.daily_counts[1]));
            totals.issues = totals.issues.saturating_add(u128::from(p.daily_counts[2]));
            totals.reviews = totals.reviews.saturating_add(u128::from(p.daily_counts[3]));
            let mut base = 0.0;
            for (i, &delta) in p.daily_counts.iter().enumerate() {
                if delta > 0 {
                    base += roll(&mut rng, ACTIVITY_ROLL[i].0, ACTIVITY_ROLL[i].1, delta);
                }
            }
            apply_event(&mut rng, base, dec_before, EventKind::Active);
            if p.daily_extras_units > 0.0 {
                let ex_base = p.daily_extras_units * (0.6 + 0.8 * rng.f64());
                apply_event(&mut rng, ex_base, dec_after, EventKind::Active);
            }
        }

        match day {
            30 => d30 = xp.log10(),
            365 => y1 = xp.log10(),
            1_825 => y5 = xp.log10(),
            3_650 => {
                y10 = xp.log10();
                let lv10 = level(xp);
                cycle_10y = cycle_of(lv10);
                json_xp_bytes_10y = xp.to_compact_json_len();
                let group_exp = (xp.exp().max(0) as u64 / 3) * 3;
                scale_10y = full_name_from_exponent(group_exp);
            }
            36_500 => y100 = xp.log10(),
            _ => {}
        }
    }

    SimReport {
        name: p.name,
        score,
        d30,
        y1,
        y5,
        y10,
        y100,
        cycle_10y,
        cycle_100y: cycle_of(level(xp)),
        json_xp_bytes_10y,
        scale_10y,
        crits_hit,
        ultras_hit,
        final_totals: totals,
    }
}

/// Run all six canonical profiles concurrently across OS threads.
#[must_use]
pub fn run_all_profiles(days: u32) -> Vec<SimReport> {
    let profiles = default_profiles();
    thread::scope(|s| {
        let handles: Vec<_> = profiles
            .iter()
            .enumerate()
            .map(|(i, prof)| s.spawn(move || simulate(prof, days, 42 + i as u64)))
            .collect();
        handles
            .into_iter()
            .map(|h| h.join().expect("simulation worker thread panicked"))
            .collect()
    })
}

/// Summary of parallel Monte Carlo crit & `SciNum` monotonicity verification.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct MonteCarloSummary {
    /// Total trials executed across all threads.
    pub trials: u64,
    /// Number of threads used.
    pub threads: usize,
    /// Number of Secret Ultra Lucky (`x240,905`) crits observed.
    pub ultras: u64,
    /// Number of Mythic (`x1,000`) crits observed.
    pub mythics: u64,
}

/// Execute `trials` parallel Monte Carlo crit & `SciNum` monotonicity checks across CPU threads.
#[must_use]
pub fn run_monte_carlo(trials: u64) -> MonteCarloSummary {
    let threads = thread::available_parallelism().map_or(4, std::num::NonZeroUsize::get);
    let per_thread = (trials / (threads as u64)).max(1);
    let (ultras, mythics) = thread::scope(|s| {
        let handles: Vec<_> = (0..threads)
            .map(|tid| {
                s.spawn(move || {
                    let mut rng = Rng::new(0xCAFE_BABE + tid as u64);
                    let (mut u, mut m) = (0u64, 0u64);
                    let mut prev = SciNum::ZERO;
                    for step in 0..per_thread {
                        let c = roll_crit(&mut rng);
                        if c >= 240_905.0 {
                            u += 1;
                        } else if c >= 1_000.0 {
                            m += 1;
                        }
                        let exp = (step as f64) * 1e6 + rng.f64() * 100.0;
                        let cur = SciNum::from_log10(exp);
                        assert!(
                            cur.log10() >= prev.log10() - 1e-9,
                            "SciNum monotonicity violated at step {step}"
                        );
                        prev = cur;
                    }
                    (u, m)
                })
            })
            .collect();
        handles
            .into_iter()
            .map(|h| h.join().expect("monte carlo worker panicked"))
            .fold((0u64, 0u64), |acc, x| (acc.0 + x.0, acc.1 + x.1))
    });
    MonteCarloSummary {
        trials: per_thread * (threads as u64),
        threads,
        ultras,
        mythics,
    }
}

/// Compact human-readable formatter for a `log10(xp)` digit depth.
#[must_use]
pub fn fmt_digits(d: f64) -> String {
    if d < 1_000.0 {
        format!("1e{d:.1}")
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn daily_reviews_accumulate_into_running_totals() {
        let low = Profile {
            name: "reviews-low",
            counts: RankCounts::default(),
            lines_tot: 0,
            badges: &[],
            start_log10_xp: 0.0,
            start_decay: 0,
            start_streak: 0,
            daily_counts: [0, 0, 0, 1],
            daily_extras_units: 0.0,
            active_prob: 1.0,
            contrib_bonus: 0,
        };
        let high = Profile {
            name: "reviews-high",
            daily_counts: [0, 0, 0, 500],
            ..low
        };
        let r_low = simulate(&low, 365, 7);
        let r_high = simulate(&high, 365, 7);
        assert_eq!(
            r_low.final_totals.reviews, 365,
            "expected daily reviews to accumulate 1/day across 365 active days"
        );
        assert_eq!(
            r_high.final_totals.reviews,
            365 * 500,
            "expected daily reviews to accumulate 500/day across 365 active days"
        );
        assert!(
            r_high.y1 > r_low.y1 + 2.5,
            "expected high daily reviews to boost multiplier + XP: low={:.2}, high={:.2}",
            r_low.y1,
            r_high.y1
        );
    }
}
