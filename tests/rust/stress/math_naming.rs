//! Multithreaded infinite-number naming, BigUint/PetNum arithmetic, and rank math stress tests.

use std::collections::HashSet;
use std::thread;

use rank_engine::bignum::{BigUint, PetNum};
use rank_engine::infinite_number::{
    format_readable_dec_str, format_readable_digits, full_name_from_exponent, tier1_name,
    tier1_root, MAX_NAMED_EXPONENT,
};
use rank_engine::pet::{multiplier, rank_multiplier, stats_multiplier, Rng};
use rank_engine::rank::{
    rank_mix, rank_needs, rank_score, rank_score_f64, readme_rank, side_quest, RankCounts, RankStat,
};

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
