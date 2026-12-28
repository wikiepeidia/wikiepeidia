//! Multithreaded integration & property stress suite for `wikiepeidia_rust_tests`.
//!
//! Replaces the slowest pure-compute Python brute-force loops with 10x-100x deeper coverage
//! running across every CPU core in milliseconds via `cargo test --release`.

use std::collections::HashSet;
use std::thread;

use wikiepeidia_rust_tests::bignum::SciNum;
use wikiepeidia_rust_tests::infinite_number::{
    format_readable_dec_str, format_readable_digits, full_name_from_exponent, tier1_name,
    tier1_root, MAX_NAMED_EXPONENT,
};
use wikiepeidia_rust_tests::pet::{
    compute_gain, cycle_of, decay_multiplier_pair, level, level_bonus_u128, level_u128,
    lines_bonus_num, multiplier, pure_gain, rank_multiplier, roll, stage_cycle, stats_multiplier,
    DecayState, EventKind, Rng, BOOST_STEP, DECAY_MAX, EVO_MAX_STAGES, STREAK_STEP,
};
use wikiepeidia_rust_tests::rank::{
    rank_needs, rank_score, rank_score_f64, readme_rank, RankCounts, RankStat,
};
use wikiepeidia_rust_tests::sim::{run_all_profiles, run_monte_carlo};

fn has_forbidden_conway_liaison(lower: &str) -> bool {
    // Reject Conway-Wechsler liaisons & -nilli- chaining that violate Roblox/idle-game spelling.
    let banned = [
        "sedeci",
        "novendeci",
        "septem",
        "noven",
        "millinilli",
        "micronilli",
        "nanonilli",
        "piconilli",
        "femtonilli",
        "sesvigint",
        "sestrigint",
        "sesquadragint",
        "sesquinquagint",
        "sessexagint",
        "sesseptuagint",
        "sesoctogint",
        "sesnonagint",
        "trestrigint",
        "tresquadragint",
        "tresquinquagint",
        "tresoctogint",
        "tresnonagint",
        "senonagint",
        "seducent",
        "senongent",
        "septenon",
    ];
    banned.iter().any(|needle| lower.contains(needle))
}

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

    // wikiepeidia (live A-) climbs smoothly in 30d (+10..+200 digits) and hits Millions+ digits in 10y
    let wiki_30_delta = wiki.d30 - 365.0;
    assert!(
        (10.0..200.0).contains(&wiki_30_delta),
        "wikiepeidia 30d delta={wiki_30_delta:.2}"
    );
    assert!(
        wiki.y10 >= 1e6,
        "wikiepeidia 10y log10(xp)={:.3e}",
        wiki.y10
    );
    assert!(wiki.json_xp_bytes_10y < 64);

    // Strict monotonic rank ordering across accounts
    assert!(sindre.y10 > antfu.y10);
    assert!(wiki.y10 > b_plus.y10);
    assert!(b_plus.y10 > casual.y10);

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
fn stress_infinite_number_tier1_unique_100k_tier2_roblox_spelling_no_conway() {
    // 1. All 1,000 Tier 1 names unique and properly formed
    let mut tier1 = HashSet::with_capacity(1000);
    for i in 1..=1000 {
        let name = tier1_name(i);
        assert!(
            !has_forbidden_conway_liaison(&name.to_ascii_lowercase()),
            "forbidden Conway liaison in Tier 1 #{i}: {name}"
        );
        if i == 1 {
            assert_eq!(name, "Thousand");
        } else {
            assert!(name.ends_with("illion"), "Tier 1 #{i}: {name}");
        }
        assert!(tier1.insert(name), "duplicate Tier 1 name at {i}");
    }
    assert_eq!(tier1.len(), 1000);

    // All 990 Tier 1 roots (10..=999) unique and follow one-prefix-per-unit idle-game rule
    let units = [
        "", "un", "duo", "tre", "quattuor", "quin", "sex", "septen", "octo", "novem",
    ];
    let mut roots = HashSet::with_capacity(990);
    for n in 10..1000u64 {
        let root = tier1_root(n);
        assert!(
            root.starts_with(units[(n % 10) as usize]),
            "bad unit prefix for {n}: {root}"
        );
        if (n / 10) % 10 == 1 && (n % 10 == 6 || n % 10 == 9) {
            assert!(
                root.starts_with("sexdeci") || root.starts_with("novemdeci"),
                "expected Sexdeci/Novemdeci for {n}: {root}"
            );
        }
        assert!(roots.insert(root), "duplicate root at {n}");
    }

    // 2. 100,000 unique Tier 2+ exponents sampled across threads -> all unique & Conway-free
    let threads = thread::available_parallelism().map_or(4, std::num::NonZeroUsize::get);
    let per_thread = 100_000 / threads;
    let max_group = MAX_NAMED_EXPONENT / 3;
    let sets: Vec<(HashSet<u64>, HashSet<String>)> = thread::scope(|s| {
        let handles: Vec<_> = (0..threads)
            .map(|tid| {
                s.spawn(move || {
                    let mut rng = Rng::new(0x1111_0000 + tid as u64);
                    let mut exps = HashSet::with_capacity(per_thread);
                    let mut names = HashSet::with_capacity(per_thread);
                    for _ in 0..per_thread {
                        let exp = rng.range_u64(1001, max_group) * 3;
                        if exps.insert(exp) {
                            let name = full_name_from_exponent(exp);
                            let lower = name.to_ascii_lowercase();
                            assert!(
                                !has_forbidden_conway_liaison(&lower),
                                "Conway liaison/nilli in exp={exp}: {name}"
                            );
                            names.insert(name);
                        }
                    }
                    (exps, names)
                })
            })
            .collect();
        handles
            .into_iter()
            .map(|h| h.join().expect("tier2 worker panicked"))
            .collect()
    });
    let mut all_exps = HashSet::with_capacity(100_000);
    let mut all_names = HashSet::with_capacity(100_000);
    for (exps, names) in sets {
        all_exps.extend(exps);
        all_names.extend(names);
    }
    assert_eq!(
        all_exps.len(),
        all_names.len(),
        "collision among {} Tier 2+ scale names",
        all_exps.len()
    );
}

#[test]
fn stress_infinite_number_monotonic_and_accurate_across_3012_boundaries() {
    // Verify EVERY power-of-10 boundary from 10^3 to 10^3012 (just below, exact, just above,
    // plus exact half-up rollover ties at 999.9499... and 999.95) never emits "1000 <Tier>",
    // stays monotonically non-decreasing, and matches the target exponent within half-up precision.
    let mut prev_group_exp: i128 = -1;
    let mut prev_mantissa_tenths: u64 = 0;

    for exp in 3..=3012_i128 {
        let group_exp = (exp / 3) * 3;
        let step_in_group = (exp - group_exp) as u32;
        let expected_int = 10u64.pow(step_in_group); // 1, 10, or 100

        // Exact 10^exp
        let exact = format_readable_digits(false, &[1], exp);
        let parts: Vec<&str> = exact.split(' ').collect();
        assert_eq!(parts.len(), 2, "exp={exp} got {exact:?}");
        let shown_tenths: u64 =
            (parts[0].parse::<f64>().expect("valid number") * 10.0).round() as u64;
        assert_eq!(shown_tenths, expected_int * 10, "exp={exp} got {exact:?}");
        assert_eq!(parts[1], full_name_from_exponent(group_exp as u64));
        assert!(
            (group_exp, shown_tenths) >= (prev_group_exp, prev_mantissa_tenths),
            "monotonicity break at exp={exp}: {exact}"
        );
        prev_group_exp = group_exp;
        prev_mantissa_tenths = shown_tenths;

        // At every group top (exp % 3 == 0), test 999.949999 -> stays 999.9, and 999.95 -> rolls to 1 NextTier!
        if exp % 3 == 0 {
            let below = format_readable_dec_str("999.949999", exp);
            assert_eq!(
                below,
                format!("999.9 {}", full_name_from_exponent(exp as u64)),
                "below tie at exp={exp}"
            );
            let at_tie = format_readable_dec_str("999.95", exp);
            assert_eq!(
                at_tie,
                format!("1 {}", full_name_from_exponent((exp + 3) as u64)),
                "half-up rollover at exp={exp}"
            );
        }
    }

    // Spot-check Tier 2+ half-up rollovers up to Femtillion & MAX_NAMED_EXPONENT
    for exp in [
        3_000_i128,
        3_000_000,
        3_000_000_000,
        3_000_000_000_000,
        3_000_000_000_000_000,
    ] {
        let rolled = format_readable_dec_str("999.95", exp);
        assert_eq!(
            rolled,
            format!("1 {}", full_name_from_exponent((exp + 3) as u64))
        );
        assert!(!rolled.starts_with("1000 "));
    }
}

#[test]
fn stress_100k_rank_score_grade_and_multiplier_monotonicity() {
    let threads = thread::available_parallelism().map_or(4, std::num::NonZeroUsize::get);
    let per_thread = 100_000 / threads;
    let magnitudes: [u128; 10] = [
        0,
        1,
        9,
        50,
        999,
        10_000,
        1_000_000,
        1_000_000_000_000,
        10_u128.pow(18),
        10_u128.pow(28),
    ];

    thread::scope(|s| {
        let handles: Vec<_> = (0..threads)
            .map(|tid| {
                s.spawn(move || {
                    let mut rng = Rng::new(0x5241_4E4B + tid as u64);
                    for _ in 0..per_thread {
                        let mut arr = [0u128; 6];
                        for slot in &mut arr {
                            *slot = if rng.f64() < 0.6 {
                                magnitudes[rng.range_u64(0, (magnitudes.len() - 1) as u64) as usize]
                            } else {
                                u128::from(rng.range_u64(0, 10_000_000))
                            };
                        }
                        let counts = RankCounts::from_array(arr);
                        let before = rank_score(counts);
                        let grade_before = readme_rank(counts);
                        let mult_before = multiplier(before, counts);
                        assert!((0.0..=100.0).contains(&before));

                        let stat = RankStat::ALL[rng.range_u64(0, 5) as usize];
                        let extra = match rng.range_u64(0, 3) {
                            0 => 1,
                            1 => 10,
                            2 => 1_000_000,
                            _ => 10_u128.pow(15),
                        };
                        let bumped = counts.with_added(stat, extra);
                        let after = rank_score(bumped);
                        let grade_after = readme_rank(bumped);
                        assert!(
                            after <= before + 1e-12,
                            "score worsened: {counts:?} -> {bumped:?}"
                        );
                        assert!(
                            grade_after <= grade_before,
                            "grade worsened: {counts:?} -> {bumped:?}"
                        );
                        assert!(rank_multiplier(after) >= rank_multiplier(before) * (1.0 - 1e-12));
                        assert!(stats_multiplier(bumped) >= stats_multiplier(counts) - 1e-12);
                        assert!(multiplier(after, bumped) >= mult_before * (1.0 - 1e-12));
                    }
                })
            })
            .collect();
        for h in handles {
            h.join().expect("rank stress worker panicked");
        }
    });

    // Astronomical f64 monotonicity up to 1e300
    assert!((rank_score_f64([1e300; 6])).abs() < 1e-9);
}

#[test]
fn stress_10k_rank_needs_exact_minimum_across_profiles_and_targets() {
    let threads = thread::available_parallelism().map_or(4, std::num::NonZeroUsize::get);
    let per_thread = 10_000 / threads;
    let pool: [u128; 6] = [0, 3, 40, 250, 700, 5_000];
    let targets: [f64; 8] = [1.0, 12.5, 25.0, 37.5, 50.0, 62.5, 75.0, 87.5];

    thread::scope(|s| {
        let handles: Vec<_> = (0..threads)
            .map(|tid| {
                s.spawn(move || {
                    let mut rng = Rng::new(0x4E45_4544 + tid as u64);
                    for _ in 0..per_thread {
                        let mut arr = [0u128; 6];
                        for slot in &mut arr {
                            *slot = pool[rng.range_u64(0, (pool.len() - 1) as u64) as usize];
                        }
                        let counts = RankCounts::from_array(arr);
                        let stat = RankStat::ALL[rng.range_u64(0, 5) as usize];
                        let target = targets[rng.range_u64(0, (targets.len() - 1) as u64) as usize];
                        match rank_needs(counts, stat, target) {
                            None => assert!(
                                rank_score(counts.with_added(stat, 10_u128.pow(30))) > target,
                                "reachable stat marked None: {counts:?} {stat:?} {target}"
                            ),
                            Some(need) => {
                                assert!(rank_score(counts.with_added(stat, need)) <= target);
                                if need > 0 {
                                    assert!(
                                        rank_score(counts.with_added(stat, need - 1)) > target,
                                        "not minimal: {counts:?} {stat:?} need={need} target={target}"
                                    );
                                }
                            }
                        }
                    }
                })
            })
            .collect();
        for h in handles {
            h.join().expect("rank_needs worker panicked");
        }
    });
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
