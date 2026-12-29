//! Unit tests for `rank_engine::pet` and `rank_engine::sim`.

use rank_engine::bignum::{PetNum, SciNum};
use rank_engine::pet::{
    badges_bonus_num, compute_gain, contrib_boost_bonus, cycle_badge, cycle_of,
    gain_exact_or_damped, level_u128, lines_bonus_num, multiplier, pure_gain, roll, stage_cycle,
    DecayState, EventKind, Rng, BADGE_ONE, DECAY_MAX, EVO_MAX_STAGES, LINES_ONE,
    MAX_CONTRIB_BOOST_BONUS,
};
use rank_engine::rank::{contribution_metrics, RankCounts};
use rank_engine::sim::{simulate, Profile};

use crate::common::load_repo_engine_data;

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
    let data = load_repo_engine_data();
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
