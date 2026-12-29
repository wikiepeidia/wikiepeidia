//! Multithreaded pet progression, Monte Carlo crit, decay/cycle, and 100-year curve stress tests.

use std::thread;

use rank_engine::bignum::SciNum;
use rank_engine::pet::{
    compute_gain, cycle_of, decay_multiplier_pair, level, level_bonus_u128, level_u128,
    lines_bonus_num, multiplier, pure_gain, roll, roll_crit, stage_cycle, DecayState, EventKind,
    Rng, BOOST_STEP, DECAY_MAX, EVO_MAX_STAGES, STREAK_STEP,
};
use rank_engine::rank::{RankCounts, RankStat};
use rank_engine::sim::{run_all_profiles, run_monte_carlo, simulate, Profile};

#[test]
fn stress_10y_and_100y_real_account_progression_and_json_safety() {
    let reports = run_all_profiles(36_500);
    assert_eq!(reports.len(), 6);

    let sindre = &reports[0];
    let antfu = &reports[1];
    let wiki = &reports[2];
    let b_plus = &reports[3];
    let casual = &reports[4];
    let afk = &reports[5];

    // sindresorhus (Rank S*) climbs past ~1 Trillion digits in 10y with compact <64B JSON XP
    assert!(
        sindre.y10 >= 5e11,
        "sindresorhus 10y log10(xp)={:.3e}",
        sindre.y10
    );
    assert!(sindre.json_xp_bytes_10y < 64);
    assert!(sindre.cycle_10y >= 35);
    assert!(sindre.y100 > sindre.y10 && sindre.y100.is_finite());

    // antfu (Rank S) climbs past 100 Billion digits in 10y
    assert!(antfu.y10 >= 1e11, "antfu 10y log10(xp)={:.3e}", antfu.y10);
    assert!(antfu.json_xp_bytes_10y < 64);

    // wikiepeidia (live A-) climbs smoothly in 30d and hits ~M digits Y1, ~B digits Y5, ~T digits Y10
    let wiki_30_delta = wiki.d30 - 365.0;
    assert!(
        (100.0..800.0).contains(&wiki_30_delta),
        "wikiepeidia 30d delta={wiki_30_delta:.2}"
    );
    assert!(wiki.y1 >= 1e6, "wikiepeidia 1y log10(xp)={:.3e}", wiki.y1);
    assert!(wiki.y5 >= 1e9, "wikiepeidia 5y log10(xp)={:.3e}", wiki.y5);
    assert!(
        wiki.y10 >= 5e11,
        "wikiepeidia 10y log10(xp)={:.3e}",
        wiki.y10
    );
    assert!(wiki.json_xp_bytes_10y < 64);

    // Strict monotonic rank ordering across accounts at both 10y and 100y
    assert!(sindre.y10 > antfu.y10);
    assert!(antfu.y10 > wiki.y10);
    assert!(wiki.y10 > b_plus.y10);
    assert!(b_plus.y10 > casual.y10);
    assert!(sindre.y100 > antfu.y100 && antfu.y100 > wiki.y100 && wiki.y100 > b_plus.y100);

    // AFK CI-only stays frozen (<1 digit in 30d & 10y, then hits dormancy)
    assert!(
        afk.d30 - 365.0 < 1.0,
        "AFK 30d delta={:.3}",
        afk.d30 - 365.0
    );
    assert!(
        afk.y10 - 365.0 < 1.0,
        "AFK 10y delta={:.3}",
        afk.y10 - 365.0
    );
}

#[test]
fn stress_parallel_one_million_monte_carlo_crits_and_scinum_monotonicity() {
    let mc = run_monte_carlo(1_000_000);
    assert!(mc.trials >= 900_000);
    assert!(
        mc.ultras > 0,
        "expected Secret Ultra Lucky x240,905 hits in 1M trials"
    );
    assert!(mc.mythics > 0, "expected Mythic x1,000 hits in 1M trials");
}

#[test]
fn stress_50k_multi_year_pet_decay_streak_surge_cycles_and_levels() {
    let mut rng = Rng::new(20_261_217);
    let mut ds = DecayState::default();
    let mut today: i64 = 20_000;
    ds.record_activity(today, 0);

    let mut xp = SciNum::from_u128(10_000);
    let mut counts = RankCounts::from_array([100, 10, 5, 10, 5, 1]);
    let jumps: [i64; 10] = [0, 0, 0, 1, 1, 1, 2, 11, 120, -1];

    for _ in 0..50_000 {
        let jump = jumps[rng.range_u64(0, (jumps.len() - 1) as u64) as usize];
        today = (today + jump).max(0);
        let before_xp = xp;
        let before_lv = level(xp);
        let dec_before = ds.current_decay(today);
        let streak_before = ds.current_streak(today);
        assert!(dec_before <= DECAY_MAX);
        let last_day = ds.active_day;
        let already_active = last_day.is_some_and(|l| today <= l);

        let kind_roll = rng.range_u64(0, 3);
        if kind_roll <= 1 {
            // Active event (commit/visit)
            counts = counts.with_added(RankStat::Commits, u128::from(rng.range_u64(1, 25)));
            let (used_dec, _) = ds.record_activity(today, 0);
            assert_eq!(used_dec, dec_before);
            let expected_after = if already_active {
                dec_before
            } else if dec_before > 0 {
                dec_before - 1
            } else if streak_before >= 1 && last_day == Some(today - 1) {
                dec_before - STREAK_STEP
            } else {
                dec_before - BOOST_STEP
            };
            assert_eq!(ds.current_decay(today), expected_after);

            let mult = multiplier(50.0, counts);
            let base = roll(&mut rng, 1, 15, 5);
            let g = compute_gain(
                base,
                mult,
                before_lv,
                dec_before,
                2.0,
                5.0,
                EventKind::Active,
            );
            if dec_before == DECAY_MAX {
                assert!(g.is_zero());
                assert_eq!(ds.current_streak(today), 0);
            } else {
                assert!(!g.is_zero());
                xp = xp + g;
            }
        } else if kind_roll == 2 {
            // Passive GitHub Actions run must NEVER affect decay/streak
            let mult = multiplier(50.0, counts);
            let g = compute_gain(
                6.0,
                mult,
                before_lv,
                dec_before,
                2.0,
                5.0,
                EventKind::PassiveAction,
            );
            xp = xp + g;
            assert_eq!(ds.current_decay(today), dec_before);
        }
        assert!(xp >= before_xp);
        assert!(level(xp) >= before_lv);
    }

    // Verify exact level & level_bonus monotonicity + lines/decay/pure_gain invariants
    for k in [0u128, 1, 2, 10, 1_000, 1_000_000, 10_000_000] {
        assert_eq!(level_u128(10 * k * k), k);
        if k > 0 {
            assert_eq!(level_u128(10 * k * k - 1), k - 1);
        }
        assert!(level_bonus_u128(k, 0) < level_bonus_u128(k + 1, 0));
    }
    assert!(lines_bonus_num(10_000_000, 5_000_000) > lines_bonus_num(1_000_000, 0));
    assert_eq!(decay_multiplier_pair(DECAY_MAX), (0, 10));
    assert_eq!(pure_gain(15, 100.0, DECAY_MAX), 0);

    // Expanding Infinite Scaled Cycles stay strictly non-decreasing from Cycle 1 up to Cycle 40
    let mut prev_stage_key = (0u64, 0usize);
    for exp in [
        0i128,
        3,
        6,
        11,
        12,
        24,
        35,
        36,
        83,
        84,
        180,
        1000,
        12_275,
        12_276,
        1_000_000,
        1_000_000_000_000,
    ] {
        let lv = SciNum::new(1.0, exp);
        let key = stage_cycle(lv, EVO_MAX_STAGES as usize);
        assert!(
            key >= prev_stage_key,
            "stage_cycle regressed at 10^{exp}: {key:?} < {prev_stage_key:?}"
        );
        assert_eq!(key.0, cycle_of(lv));
        prev_stage_key = key;
    }
}

#[test]
fn stress_5m_parallel_monte_carlo_crit_distribution_and_scinum_algebra() {
    let threads = thread::available_parallelism().map_or(4, std::num::NonZeroUsize::get);
    let per_thread = 5_000_000u64 / (threads as u64);
    let totals: [u64; 5] = thread::scope(|s| {
        let handles: Vec<_> = (0..threads)
            .map(|tid| {
                s.spawn(move || {
                    let mut rng = Rng::new(0x5000_0000 + tid as u64);
                    let mut buckets = [0u64; 5]; // [normal, lucky, mega, mythic, ultra]
                    for step in 0..per_thread {
                        let c = roll_crit(&mut rng);
                        if c >= 240_905.0 {
                            buckets[4] += 1;
                        } else if c >= 1_000.0 {
                            buckets[3] += 1;
                        } else if c >= 50.0 {
                            buckets[2] += 1;
                        } else if c >= 5.0 {
                            buckets[1] += 1;
                        } else {
                            buckets[0] += 1;
                        }
                        if step % 64 == 0 {
                            let e1 = rng.range_u64(0, 10_000_000) as f64 + rng.f64();
                            let e2 = rng.range_u64(0, 10_000_000) as f64 + rng.f64();
                            let a = SciNum::from_log10(e1);
                            let b = SciNum::from_log10(e2);
                            let sum = a + b;
                            assert!(sum >= a && sum >= b);
                            let prod = a * b;
                            assert!(prod >= a || b.is_zero());
                            let root = (a * a).isqrt();
                            assert!((root.log10() - a.log10()).abs() < 1e-6);
                        }
                    }
                    buckets
                })
            })
            .collect();
        handles
            .into_iter()
            .map(|h| h.join().expect("5M mc worker panicked"))
            .fold([0u64; 5], |mut acc, b| {
                for i in 0..5 {
                    acc[i] += b[i];
                }
                acc
            })
    });
    let total = totals.iter().sum::<u64>() as f64;
    let lucky_rate = (totals[1] as f64) / total;
    let mega_rate = (totals[2] as f64) / total;
    let mythic_rate = (totals[3] as f64) / total;
    let ultra_rate = (totals[4] as f64) / total;
    assert!((0.095..=0.105).contains(&lucky_rate), "lucky={lucky_rate}");
    assert!((0.009..=0.011).contains(&mega_rate), "mega={mega_rate}");
    assert!(
        (0.0008..=0.0012).contains(&mythic_rate),
        "mythic={mythic_rate}"
    );
    assert!(
        (0.00005..=0.00018).contains(&ultra_rate),
        "ultra={ultra_rate}"
    );
}

#[test]
fn stress_100y_curve_matrix_across_20_archetypes() {
    let archetypes: Vec<Profile> = (0..20usize)
        .map(|i| {
            let tier = i % 5;
            let base_c = [20u128, 400, 2_000, 15_000, 60_000][tier];
            let base_s = [1u128, 25, 120, 4_000, 300_000][tier];
            let prob = [0.15, 0.45, 0.75, 0.92, 1.0][i / 4];
            Profile {
                name: "archetype",
                counts: RankCounts::from_array([
                    base_c,
                    base_c / 15,
                    base_c / 30,
                    base_c / 10,
                    base_s,
                    base_s / 5,
                ]),
                lines_tot: base_c * 1000,
                badges: if tier >= 2 { &[("pull-shark", 3)] } else { &[] },
                start_log10_xp: if i % 2 == 0 { 0.0 } else { 365.0 },
                start_decay: if i % 2 == 0 { 0 } else { -20 },
                start_streak: if i % 2 == 0 { 0 } else { 4 },
                daily_counts: [(tier as u64 + 1) * 3, (tier as u64).min(3), 1, tier as u64],
                daily_extras_units: (tier as f64) * 10.0,
                active_prob: prob,
                contrib_bonus: (tier as i64) + 1,
            }
        })
        .collect();

    let reports: Vec<_> = thread::scope(|s| {
        let handles: Vec<_> = archetypes
            .iter()
            .enumerate()
            .map(|(i, p)| s.spawn(move || simulate(p, 36_500, 9000 + i as u64)))
            .collect();
        handles
            .into_iter()
            .map(|h| h.join().expect("archetype worker panicked"))
            .collect()
    });
    for (i, r) in reports.iter().enumerate() {
        assert!(r.y1.is_finite() && r.y5.is_finite() && r.y10.is_finite() && r.y100.is_finite());
        assert!(
            r.y1 <= r.y5 + 1e-6 && r.y5 <= r.y10 + 1e-6 && r.y10 <= r.y100 + 1e-6,
            "archetype {i} regressed"
        );
        if r.y10 >= 1000.0 {
            assert!(
                r.json_xp_bytes_10y < 64,
                "archetype {i} JSON too large: {}",
                r.json_xp_bytes_10y
            );
        }
    }
}
