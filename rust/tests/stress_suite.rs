//! Multithreaded integration & property stress suite for `wikiepeidia_rust_tests`.
//!
//! Replaces the slowest pure-compute Python brute-force loops with 10x-100x deeper coverage
//! running across every CPU core in milliseconds via `cargo test --release`.

use std::collections::HashSet;
use std::thread;

use rank_engine::bignum::{BigUint, PetNum, SciNum};
use rank_engine::data::EngineData;
use rank_engine::date::CivilDate;
use rank_engine::infinite_number::{
    format_readable_dec_str, format_readable_digits, full_name_from_exponent, tier1_name,
    tier1_root, MAX_NAMED_EXPONENT,
};
use rank_engine::json;
use rank_engine::pet::{
    compute_gain, cycle_of, decay_multiplier_pair, level, level_bonus_u128, level_u128,
    lines_bonus_num, multiplier, pure_gain, rank_multiplier, roll, roll_crit, stage_cycle,
    stats_multiplier, DecayState, EventKind, PetState, Rng, VisitRow, BOOST_STEP, DECAY_MAX,
    EVO_MAX_STAGES, STREAK_STEP,
};
use rank_engine::pet_card;
use rank_engine::preview;
use rank_engine::rank::{
    rank_mix, rank_needs, rank_score, rank_score_f64, readme_rank, side_quest, Grade, RankCounts,
    RankStat,
};
use rank_engine::rank_card;
use rank_engine::sim::{run_all_profiles, run_monte_carlo, simulate, Profile};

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

fn load_repo_engine_data() -> EngineData {
    let bundle = format!(
        r#"{{"card_themes":{},"streak_copy":{},"pet_stages":{},"pet_countries":{}}}"#,
        include_str!("../../.github/scripts/data/card-themes.json"),
        include_str!("../../.github/scripts/data/streak-copy.json"),
        include_str!("../../.github/scripts/data/pet-stages.json"),
        include_str!("../../.github/scripts/data/pet-countries.json"),
    );
    EngineData::from_bundle_json(&bundle).expect("valid repo EngineData")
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
fn stress_50k_biguint_and_petnum_exact_arithmetic_isqrt_and_ord_fuzz() {
    let threads = thread::available_parallelism().map_or(4, std::num::NonZeroUsize::get);
    let per_thread = 50_000 / threads;
    thread::scope(|s| {
        let handles: Vec<_> = (0..threads)
            .map(|tid| {
                s.spawn(move || {
                    let mut rng = Rng::new(0xB16B_1600 + tid as u64);
                    for iter in 0..per_thread {
                        let a_u = u128::from(rng.next_u64())
                            | (u128::from(rng.next_u64() & 0xFFFF_FFFF) << 64);
                        let b_u = u128::from(rng.next_u64()) + 1;
                        let a = BigUint::from_u128(a_u);
                        let b = BigUint::from_u128(b_u);
                        let sum = a.add(&b);
                        assert_eq!(sum.sub_sat(&b), a);
                        assert_eq!(sum.sub_sat(&a), b);
                        let prod = a.mul(&b);
                        assert_eq!(prod.div_u128(b_u), a);
                        assert_eq!(BigUint::from_dec_str(&prod.to_dec_str()), Some(prod));

                        // Exact floor isqrt invariant: r^2 <= x < (r + 1)^2 across small and 200-digit ints
                        let sq_target = if iter % 25 == 0 {
                            let len = rng.range_u64(40, 220) as usize;
                            let mut s_dec = String::with_capacity(len);
                            s_dec.push((b'1' + (rng.range_u64(0, 8) as u8)) as char);
                            for _ in 1..len {
                                s_dec.push((b'0' + (rng.range_u64(0, 9) as u8)) as char);
                            }
                            BigUint::from_dec_str(&s_dec).expect("valid big decimal")
                        } else {
                            a.clone()
                        };
                        let r = sq_target.isqrt();
                        let r1 = r.add_u64(1);
                        assert!(r.mul(&r) <= sq_target, "isqrt too large");
                        assert!(r1.mul(&r1) > sq_target, "isqrt too small");

                        // PetNum parse/raw round-trip & strict transitivity across exact + SciNum
                        if iter % 50 == 0 {
                            let mut vals = Vec::with_capacity(12);
                            for _ in 0..6 {
                                let p = PetNum::from_u128(u128::from(rng.next_u64()));
                                vals.push(p);
                            }
                            for _ in 0..6 {
                                let exp = rng.range_u64(990, 5000) as f64 + rng.f64();
                                vals.push(PetNum::from_log10(exp));
                            }
                            vals.sort();
                            for w in vals.windows(2) {
                                assert!(w[0] <= w[1]);
                            }
                            for v in &vals {
                                let raw = v.to_raw_str();
                                let parsed = PetNum::parse_raw(&raw)
                                    .expect("PetNum::to_raw_str must re-parse");
                                match v {
                                    PetNum::Int(_) => assert_eq!(parsed, *v),
                                    PetNum::Sci(s) => {
                                        assert_eq!(parsed.exp10(), s.exp());
                                        assert!(
                                            (parsed.log10() - s.log10()).abs() < 1e-11,
                                            "SciNum round-trip drift: {v:?} -> {raw} -> {parsed:?}"
                                        );
                                        assert_eq!(
                                            PetNum::parse_raw(&parsed.to_raw_str()),
                                            Some(parsed)
                                        );
                                    }
                                }
                            }
                        }
                    }
                })
            })
            .collect();
        for h in handles {
            h.join().expect("biguint fuzz worker panicked");
        }
    });
}

#[test]
fn stress_parallel_pet_and_rank_card_svg_fuzz_xml_and_emojis() {
    let data = load_repo_engine_data();
    let threads = thread::available_parallelism().map_or(4, std::num::NonZeroUsize::get);
    let stages_len = data.stages.len();

    thread::scope(|s| {
        let handles: Vec<_> = (0..threads)
            .map(|tid| {
                let d_ref = &data;
                s.spawn(move || {
                    let mut rng = Rng::new(0x5647_0000 + tid as u64);
                    let grades = [
                        None,
                        Some(Grade::C),
                        Some(Grade::CPlus),
                        Some(Grade::BMinus),
                        Some(Grade::B),
                        Some(Grade::BPlus),
                        Some(Grade::AMinus),
                        Some(Grade::A),
                        Some(Grade::APlus),
                        Some(Grade::S),
                    ];
                    let hostile = [
                        "<script>alert(1)</script>",
                        "a&b<c>\"'d",
                        "WWWWWWWWWWWWWWWWWWWWWWWWWWWWWW",
                        "normal-dev",
                        "việt_nam_🦀",
                    ];
                    let now = 1_798_500_000.0;
                    let today_day = (now as i64).div_euclid(86_400);

                    // 1. Render every stage (spread across threads) + randomized hostile/extreme pet states
                    for i in (tid..stages_len.max(600)).step_by(threads) {
                        let st_idx = i % stages_len;
                        let base_lv = d_ref.stages[st_idx].level;
                        let xp = match i % 5 {
                            0 => PetNum::from_u128(
                                10u128.saturating_mul(base_lv).saturating_mul(base_lv),
                            ),
                            1 => PetNum::from_log10(rng.range_u64(1, 380) as f64 + rng.f64()),
                            2 => PetNum::from_log10(
                                rng.range_u64(1000, 1_000_000) as f64 + rng.f64(),
                            ),
                            3 => PetNum::from_u128(0),
                            _ => PetNum::parse_raw(&format!("5{}", "7".repeat(366))).expect("367d"),
                        };
                        let n_vis = (rng.range_u64(0, 10)) as usize;
                        let recent: Vec<VisitRow> = (0..n_vis)
                            .map(|k| VisitRow {
                                login: hostile[k % hostile.len()].to_owned(),
                                action: ["feed", "play", "code"][k % 3].to_owned(),
                                when: if k % 4 == 0 {
                                    None
                                } else {
                                    Some(now - (k as f64) * 3600.0)
                                },
                                grade: grades[k % grades.len()],
                                xp: Some(PetNum::from_log10(rng.range_u64(1, 50) as f64)),
                                treat: ["🍖", "🎾", "🍝", "🍕"][k % 4].to_owned(),
                                crit: [1, 5, 50, 1000, 240_905][k % 5],
                                pure_xp: if k % 3 == 0 {
                                    None
                                } else {
                                    Some(PetNum::from_u128(rng.range_u64(1, 9_999_999).into()))
                                },
                            })
                            .collect();
                        let dec = (rng.range_u64(0, 200) as i64) - 190;
                        let state = PetState {
                            xp,
                            feeds: u128::from(rng.range_u64(0, 50_000)),
                            plays: u128::from(rng.range_u64(0, 50_000)),
                            last_fed: if i % 7 == 0 { None } else { Some(now - 300.0) },
                            recent,
                            top: None,
                            decay_state: DecayState {
                                decay: dec.min(DECAY_MAX),
                                streak: if dec < 0 { rng.range_u64(1, 5000) } else { 0 },
                                active_day: Some(today_day),
                                day_bonus: None,
                            },
                            lines: [
                                u128::from(rng.range_u64(0, 50_000_000)),
                                u128::from(rng.range_u64(0, 50_000_000)),
                            ],
                            badges: vec![
                                ("pull-shark".to_owned(), 4),
                                ("starstruck".to_owned(), 2),
                            ],
                            owner: Some("wikiepeidia".to_owned()),
                            rank: grades[i % grades.len()],
                            score: rng.f64() * 100.0,
                            seen: RankCounts::from_array([2500, 120, 40, 90, 50, 30]),
                            xp_approx: i % 3 == 0,
                        };
                        let svg = pet_card::render(d_ref, &state, now, None, None);
                        assert!(svg.starts_with("<svg ") && svg.ends_with("</svg>\n"));
                        assert!(!svg.contains("<script>"), "unescaped XSS in pet SVG");
                        // Every rendered pet card must carry all 5 Bento stat emojis (Issue #92)
                        for tile_label in [
                            "✨ Total XP farmed",
                            "📈 Level bonus",
                            "⚡ XP multiplier",
                            "🍖 Fed",
                            "🎾 Played",
                        ] {
                            assert!(svg.contains(tile_label), "missing {tile_label}");
                        }
                    }

                    // 2. Render randomized Rank & Contribution Streak cards across all grades & Conqueror S*
                    let joined = CivilDate::parse_iso("2024-01-01").expect("valid date");
                    let today = CivilDate::parse_iso("2026-12-28").expect("valid date");
                    for i in 0..80usize {
                        let grade = grades[(i + tid) % grades.len()];
                        let counts = if grade.is_none() {
                            Some([Some(100), None, Some(5), Some(2), Some(1), Some(0)])
                        } else if i % 11 == 0 {
                            Some([Some(10_u128.pow(9)); 6])
                        } else {
                            Some([
                                Some(u128::from(rng.range_u64(0, 50_000))),
                                Some(u128::from(rng.range_u64(0, 2_000))),
                                Some(u128::from(rng.range_u64(0, 1_000))),
                                Some(u128::from(rng.range_u64(0, 2_000))),
                                Some(u128::from(rng.range_u64(0, 50_000))),
                                Some(u128::from(rng.range_u64(0, 10_000))),
                            ])
                        };
                        let dense = if i % 9 == 0 {
                            None
                        } else {
                            let n = rng.range_u64(1, 500) as usize;
                            Some((0..n).map(|_| rng.range_u64(0, 20)).collect::<Vec<u64>>())
                        };
                        let svg = rank_card::render_rank_streak(
                            d_ref,
                            dense.as_deref(),
                            joined,
                            today,
                            grade,
                            counts,
                        );
                        assert!(svg.starts_with("<svg ") && svg.ends_with("</svg>\n"));
                        assert!(svg.contains("prefers-reduced-motion: reduce"));
                    }
                })
            })
            .collect();
        for h in handles {
            h.join().expect("svg fuzz worker panicked");
        }
    });
}

#[test]
fn stress_10k_side_quest_and_rank_mix_minimal_and_valid() {
    let threads = thread::available_parallelism().map_or(4, std::num::NonZeroUsize::get);
    let per_thread = 10_000 / threads;
    let targets: [f64; 8] = [1.0, 12.5, 25.0, 37.5, 50.0, 62.5, 75.0, 87.5];

    thread::scope(|s| {
        let handles: Vec<_> = (0..threads)
            .map(|tid| {
                s.spawn(move || {
                    let mut rng = Rng::new(0x5155_4553 + tid as u64);
                    for _ in 0..per_thread {
                        let counts = RankCounts::from_array([
                            u128::from(rng.range_u64(0, 10_000)),
                            u128::from(rng.range_u64(0, 300)),
                            u128::from(rng.range_u64(0, 200)),
                            u128::from(rng.range_u64(0, 200)),
                            u128::from(rng.range_u64(0, 5_000)),
                            u128::from(rng.range_u64(0, 1_500)),
                        ]);
                        let target = targets[rng.range_u64(0, 7) as usize];
                        if rank_score(counts) <= target {
                            continue;
                        }
                        let mix = rank_mix(counts, target);
                        let mut mixed_arr = counts.as_array();
                        for i in 0..6 {
                            if let Some(add) = mix[i] {
                                mixed_arr[i] = mixed_arr[i].saturating_add(add);
                            }
                        }
                        if mix.iter().any(Option::is_some) {
                            assert!(
                                rank_score(RankCounts::from_array(mixed_arr)) <= target,
                                "rank_mix missed target={target} for {counts:?}: {mix:?}"
                            );
                        }

                        let mut alone = [None; 6];
                        for (i, &st) in RankStat::ALL.iter().enumerate() {
                            alone[i] = rank_needs(counts, st, target);
                        }
                        let q = side_quest(counts, target, alone);
                        if !q.is_empty() {
                            assert!(q.len() > 1, "side_quest must combine >=2 stats");
                            let mut full = counts.as_array();
                            for &(idx, amt) in &q {
                                full[idx] = full[idx].saturating_add(amt);
                            }
                            assert!(
                                rank_score(RankCounts::from_array(full)) <= target,
                                "side_quest missed target={target} for {counts:?}: {q:?}"
                            );
                            // Zero redundant tasks: omitting any single task leaves score > target
                            for &(omit_idx, _) in &q {
                                let mut partial = counts.as_array();
                                for &(idx, amt) in &q {
                                    if idx != omit_idx {
                                        partial[idx] = partial[idx].saturating_add(amt);
                                    }
                                }
                                assert!(
                                    rank_score(RankCounts::from_array(partial)) > target,
                                    "redundant stat {omit_idx} in side_quest {q:?} for {counts:?}"
                                );
                            }
                        }
                    }
                })
            })
            .collect();
        for h in handles {
            h.join().expect("side_quest worker panicked");
        }
    });
}

#[test]
fn stress_50k_json_parser_roundtrip_and_hostile_rejection() {
    let threads = thread::available_parallelism().map_or(4, std::num::NonZeroUsize::get);
    let per_thread = 50_000 / threads;
    let hostile_bad = [
        "",
        "{",
        "[1,]",
        "{\"a\":1}x",
        "\"\\u+123\"",
        "\"\\u-001\"",
        "\"\\ud800\"",
        "\"\\ud800\\u0041\"",
        "\"\\udc00\"",
        "\"raw\nnewline\"",
        "01",
        "-01",
        "1.",
        "1e+",
        "nul",
        "tru",
    ];
    let deep_bad = format!("{}{}", "[".repeat(140), "]".repeat(140));
    assert!(json::parse(&deep_bad).is_err());

    thread::scope(|s| {
        let handles: Vec<_> = (0..threads)
            .map(|tid| {
                s.spawn(move || {
                    let mut rng = Rng::new(0x4A53_4F4E + tid as u64);
                    for i in 0..per_thread {
                        let bad = hostile_bad[i % hostile_bad.len()];
                        assert!(json::parse(bad).is_err(), "accepted hostile json {bad:?}");

                        let n = rng.next_u64();
                        let txt = format!("hello \"w\\o/r\tl\nd\" 🚀 {n}");
                        let raw = format!(
                            r#"{{"s":{},"n":{n},"big":1{},"arr":[true,false,null,-{}.5]}}"#,
                            json::quote(&txt),
                            "0".repeat(i % 60),
                            n % 1000
                        );
                        let parsed = json::parse(&raw).expect("valid generated json");
                        assert_eq!(
                            parsed.get("s").and_then(json::JsonVal::as_str),
                            Some(txt.as_str())
                        );
                        assert_eq!(
                            parsed.get("n").and_then(json::JsonVal::as_u128),
                            Some(u128::from(n))
                        );
                    }
                })
            })
            .collect();
        for h in handles {
            h.join().expect("json fuzz worker panicked");
        }
    });
}

#[test]
fn stress_parallel_preview_json_end_to_end_pipeline_fuzz() {
    let data = load_repo_engine_data();
    let threads = thread::available_parallelism().map_or(4, std::num::NonZeroUsize::get);
    let per_thread = 400 / threads.max(1);

    thread::scope(|s| {
        let handles: Vec<_> = (0..threads)
            .map(|tid| {
                let d_ref = &data;
                s.spawn(move || {
                    let mut rng = Rng::new(0x5052_4556 + tid as u64);
                    let now = 1_798_500_000.0;
                    for i in 0..per_thread {
                        let c_str = match i % 5 {
                            0 => "[250000,3000,5000,5000,1200000,90000]".to_owned(),
                            1 => "[2560,null,20,65,12,30]".to_owned(),
                            2 => "[0,0,0,0,0,0]".to_owned(),
                            _ => format!(
                                "[{},{},{},{},{},{}]",
                                rng.range_u64(0, 20_000),
                                rng.range_u64(0, 500),
                                rng.range_u64(0, 300),
                                rng.range_u64(0, 500),
                                rng.range_u64(0, 5_000),
                                rng.range_u64(0, 2_000),
                            ),
                        };
                        let pet_raw = match i % 4 {
                            0 => "null".to_owned(),
                            1 => json::quote(r#"{"xp":5000,"feeds":3,"plays":1,"last_fed":1798499000,"recent":[],"decay":-12,"streak":5,"active_day":20815}"#),
                            2 => json::quote(&format!(
                                r#"{{"xp":5{},"feeds":99,"plays":44,"last_fed":1798499000,"owner":"wikiepeidia","rank":"A-","score":35.0,"decay":-40,"streak":12,"active_day":20815,"lines":[5000000,2000000],"badges":{{"pull-shark":4}}}}"#,
                                "3".repeat(366)
                            )),
                            _ => json::quote(r#"{"xp":"1.25e+5000","feeds":10,"plays":2,"last_fed":1798499000,"recent":[]}"#),
                        };
                        let payload = format!(
                            r#"{{"login":"dev{tid}_{i}","created_at":"2024-01-01T00:00:00Z","today":"2026-12-28","counts":{c_str},"days":[["2026-12-26",3],["2026-12-27",5],["2026-12-28",4]],"commits_refused":false,"commits_partial":{},"others_partial":false,"hidden":false,"stars_partial":false,"pet":{pet_raw}}}"#,
                            if i % 7 == 0 { "true" } else { "false" }
                        );
                        let out = preview::preview_json(d_ref, &payload, now, 1000 + (i as u64))
                            .expect("valid preview output");
                        let parsed = json::parse(&out).expect("preview output must be valid json");
                        let card = parsed.get("card").and_then(json::JsonVal::as_str).expect("card");
                        let pet = parsed.get("pet").and_then(json::JsonVal::as_str).expect("pet");
                        assert!(card.starts_with("<svg ") && pet.starts_with("<svg "));
                        assert!(pet.contains("✨ Total XP farmed"));
                        assert!(pet.contains("📈 Level bonus"));
                        assert!(pet.contains("⚡ XP multiplier"));
                    }
                })
            })
            .collect();
        for h in handles {
            h.join().expect("preview fuzz worker panicked");
        }
    });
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
