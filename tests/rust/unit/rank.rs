//! Unit tests for `rank_engine::rank`.

use rank_engine::rank::{
    contribution_metrics, rank_needs, rank_score, rank_score_f64, readme_rank, shown_top, Grade,
    RankCounts, RankStat, RANK_LEVELS,
};

#[test]
fn zero_extremes_and_inclusive_grade_boundaries() {
    let zero = RankCounts::default();
    assert!((rank_score(zero) - 100.0).abs() < 1e-12);
    assert_eq!(readme_rank(zero), Grade::C);

    assert!((rank_score_f64([-5.0, -1.0, -1e30, -1.0, -1.0, -1.0]) - 100.0).abs() < 1e-12);

    let maxed = rank_score_f64([1e30; 6]);
    assert!(maxed.abs() < 1e-9);
    assert_eq!(Grade::from_score(maxed), Grade::S);

    for (limit, grade) in RANK_LEVELS {
        assert_eq!(Grade::from_score(limit), grade, "limit={limit}");
    }
    assert_eq!(Grade::from_score(12.500_001), Grade::A);

    // Exact 37.5% cutoff: 3.0 + (4*550/600 + 50/60) = 3.0 + 4.5 = 7.5 -> 37.5% (A-)
    let exact_aminus = RankCounts::from_array([1000, 50, 0, 2, 550, 50]);
    assert_eq!(rank_score(exact_aminus).to_bits(), 37.5_f64.to_bits());
    assert_eq!(readme_rank(exact_aminus), Grade::AMinus);
    assert_eq!(rank_needs(exact_aminus, RankStat::Stars, 37.5), Some(0));
}

#[test]
fn shown_top_never_rounds_onto_next_grade_threshold() {
    let counts = RankCounts::from_array([0, 300, 100, 50, 200, 100]);
    let score = rank_score(counts);
    assert_eq!(readme_rank(counts), Grade::AMinus);
    assert!(shown_top(score, Some(25.0)) > 25.0);

    let near_aplus = RankCounts::from_array([3000, 200, 100, 30, 156, 300]);
    let score2 = rank_score(near_aplus);
    assert_eq!(readme_rank(near_aplus), Grade::A);
    assert!(shown_top(score2, Some(12.5)) > 12.5);
}

#[test]
fn contribution_metrics_quiet_today_vs_quiet_yesterday() {
    // Active days -3, -2, -1, quiet today -> streak survives at 3
    let alive = [0, 0, 1, 2, 3, 0];
    let m_alive = contribution_metrics(&alive);
    assert_eq!(m_alive.current, 3);
    assert_eq!(m_alive.longest, 3);
    assert!(m_alive.record);

    // Active days -4, -3, -2, quiet yesterday & today -> streak broken
    let broken = [0, 1, 2, 3, 0, 0];
    let m_broken = contribution_metrics(&broken);
    assert_eq!(m_broken.current, 0);
    assert_eq!(m_broken.longest, 3);
    assert_eq!(m_broken.prev_longest, 3);
    assert!(!m_broken.record);
}

#[test]
fn rank_needs_exact_minimum_sample() {
    let counts = RankCounts::from_array([40, 3, 0, 3, 40, 3]);
    for stat in RankStat::ALL {
        for target in [1.0, 12.5, 25.0, 50.0, 75.0] {
            match rank_needs(counts, stat, target) {
                None => assert!(
                    rank_score(counts.with_added(stat, 10_u128.pow(24))) > target,
                    "stat={stat:?}, target={target}"
                ),
                Some(need) => {
                    assert!(
                        rank_score(counts.with_added(stat, need)) <= target,
                        "stat={stat:?}, need={need}, target={target}"
                    );
                    if need > 0 {
                        assert!(
                            rank_score(counts.with_added(stat, need - 1)) > target,
                            "not minimal: stat={stat:?}, need={need}, target={target}"
                        );
                    }
                }
            }
        }
    }
}
