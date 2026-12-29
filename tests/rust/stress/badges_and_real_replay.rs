//! Ultra multithreaded stress suites covering:
//! 1. All GitHub achievement badges (combinatorial subsets, duplicates, extreme tiers, overflow, SVG/preview parity)
//! 2. Real `@wikiepeidia` live GitHub activity & 369-digit `pet.json` replay + 10,000-visitor storm + badge forecasts
//! 3. Infinite-number extreme ceiling (`2^53 - 1`, `i128::MAX`, `10^1000` cutoff) & `floor_xp <= format_petnum` torture
//! 4. Rank `u128::MAX` / Conqueror `S★` / grade-threshold & `DecayState` `i64::MIN` torture

use std::thread;

use rank_engine::bignum::{PetNum, SciNum};
use rank_engine::date::CivilDate;
use rank_engine::infinite_number::{
    floor_xp, format_petnum, format_readable_dec_str, format_readable_digits, format_readable_i128,
    format_readable_sci, full_name_from_exponent, giants, ladders, MAX_NAMED_EXPONENT,
};
use rank_engine::json;
use rank_engine::pet::{
    badges_bonus_num, badges_bonus_text, contrib_boost_bonus, decay_multiplier_pair, decay_text,
    fit_card_num, gain_exact_or_damped, gain_exact_or_damped_parts, level_pet, multiplier_sci,
    pure_gain_pet, total_multiplier_text, DecayState, PetState, Rng, BADGE_ONE, BADGE_UNKNOWN_STEP,
    DECAY_MAX,
};
use rank_engine::pet_card;
use rank_engine::preview::{self, hydrate_pet_state};
use rank_engine::rank::{
    conquered, contribution_metrics, rank_mix, rank_needs, rank_score, rank_score_f64, rank_worth,
    readme_rank, shown_top, side_quest, Grade, RankCounts, RankStat, RANK_LEVELS,
};
use rank_engine::rank_card;
use rank_engine::sim::{simulate, Profile};

use crate::common::load_repo_engine_data;

const ALL_KNOWN_BADGES: [(&str, &[u64]); 11] = [
    ("quickdraw", &[25]),
    ("yolo", &[25]),
    ("heart-on-your-sleeve", &[300]),
    ("open-sourcerer", &[300]),
    ("pair-extraordinaire", &[100, 300, 700, 1500]),
    ("galaxy-brain", &[200, 600, 1500, 4000]),
    ("pull-shark", &[100, 400, 1600, 6400]),
    ("starstruck", &[300, 1500, 5000, 20000]),
    ("public-sponsor", &[250]),
    ("arctic-code-vault-contributor", &[2500]),
    ("mars-2020-contributor", &[10000]),
];

const MAX_ALL_BADGES_T4: [(&str, i64); 11] = [
    ("quickdraw", 4),
    ("yolo", 4),
    ("heart-on-your-sleeve", 4),
    ("open-sourcerer", 4),
    ("pair-extraordinaire", 4),
    ("galaxy-brain", 4),
    ("pull-shark", 4),
    ("starstruck", 4),
    ("public-sponsor", 4),
    ("arctic-code-vault-contributor", 4),
    ("mars-2020-contributor", 4),
];

// Live public snapshot of @wikiepeidia captured 2026-12-29 from origin/pet-output & GitHub GraphQL
const WIKI_LIVE_XP: &str = "13732186303118150119217854996528241555209107161850684281394843909436872794881015461483210445178947398959889685384409769184919867958454324113699788587482852980743787949809988287282546269941874010063360300499427793282052182994462216818968189223815562747225078951174990501970799906930566301834253694817237745989665279082574016943204460629820065072232935857980236029052020399548520606993833510028425572327";
const WIKI_LIVE_SEEN: [u128; 6] = [3549, 118, 46, 131, 42, 3];
const WIKI_LIVE_LINES: [u128; 2] = [4_702_640, 2_170_373];
const WIKI_LIVE_BADGES: [(&str, i64); 4] = [
    ("pair-extraordinaire", 3),
    ("pull-shark", 2),
    ("quickdraw", 1),
    ("yolo", 1),
];
const WIKI_LIVE_LAST_30: [u64; 30] = [
    18, 19, 45, 4, 10, 55, 33, 44, 62, 21, 49, 25, 0, 2, 134, 75, 100, 53, 1, 50, 69, 94, 56, 34,
    10, 14, 33, 32, 52, 7,
];

fn expected_badge_weight(weights: &[u64], tier: i64) -> u64 {
    if tier < 1 {
        return 0;
    }
    let t = tier.min(100) as usize;
    if t <= weights.len() {
        weights[t - 1]
    } else {
        let last = weights[weights.len() - 1];
        last.saturating_add(((t - weights.len()) as u64).saturating_mul(last))
    }
}

#[test]
fn stress_all_github_badges_combinatorial_tiers_duplicates_and_overflow() {
    let data = load_repo_engine_data();

    // 1. Exhaustive tier sweep across every official badge + unknown/hostile slugs (including i64::MIN / i64::MAX)
    let edge_tiers: [i64; 14] = [
        i64::MIN,
        -100,
        -1,
        0,
        1,
        2,
        3,
        4,
        5,
        10,
        50,
        100,
        101,
        i64::MAX,
    ];
    for &(slug, weights) in &ALL_KNOWN_BADGES {
        let mut prev = 0u64;
        for &tier in &edge_tiers {
            let got = badges_bonus_num(&[(slug, tier)]);
            let want = BADGE_ONE + expected_badge_weight(weights, tier);
            assert_eq!(got, want, "slug={slug} tier={tier}");
            assert!(got >= prev, "non-monotonic badge {slug} at tier={tier}");
            prev = got;
            let txt = badges_bonus_text(&[(slug, tier)]);
            assert!(
                txt.starts_with('×') && !txt.contains("NaN") && !txt.contains("inf"),
                "bad badge text {txt:?} for {slug} tier={tier}"
            );
        }
        // Tier 100 cap holds at 101 and i64::MAX
        assert_eq!(
            badges_bonus_num(&[(slug, 100)]),
            badges_bonus_num(&[(slug, i64::MAX)])
        );
    }

    // Unknown/future badges scale cleanly at BADGE_UNKNOWN_STEP * min(tier, 100) and ignore blanks/<=0
    for unknown in [
        "future-badge",
        "github-campus-expert",
        "security-bounty-2030",
        "🚀-unicode-slug",
        "<script>alert(1)</script>",
    ] {
        assert_eq!(badges_bonus_num(&[(unknown, 0)]), BADGE_ONE);
        assert_eq!(badges_bonus_num(&[(unknown, -5)]), BADGE_ONE);
        assert_eq!(
            badges_bonus_num(&[(unknown, 3)]),
            BADGE_ONE + 3 * BADGE_UNKNOWN_STEP
        );
        assert_eq!(
            badges_bonus_num(&[(unknown, i64::MAX)]),
            BADGE_ONE + 100 * BADGE_UNKNOWN_STEP
        );
    }
    assert_eq!(badges_bonus_num(&[("", 4), ("   ", 4)]), BADGE_ONE);

    // 2. Duplicate / case-variant / whitespace slugs MUST deduplicate keeping max tier (never double-count!)
    assert_eq!(
        badges_bonus_num(&[
            ("pull-shark", 2),
            ("PULL-SHARK", 4),
            ("  Pull-Shark  ", 1),
            ("pull-shark", -5),
        ]),
        badges_bonus_num(&[("pull-shark", 4)])
    );
    let dup_json = r#"{"xp":1000,"badges":{"Pull-Shark":2,"pull-shark":4,"PULL-SHARK ":1,"yolo":0,"":4,"starstruck":999}}"#;
    let hydrated = hydrate_pet_state(Some(dup_json));
    let hyd_refs: Vec<(&str, i64)> = hydrated
        .badges
        .iter()
        .map(|(k, v)| (k.as_str(), *v))
        .collect();
    assert_eq!(hydrated.badges.len(), 2);
    assert_eq!(
        badges_bonus_num(&hyd_refs),
        badges_bonus_num(&[("pull-shark", 4), ("starstruck", 100)])
    );

    // 3. Exact exhaustive sweep over ALL 2^11 = 2,048 subsets of the 11 official GitHub badges
    let max_all_t4: Vec<(&str, i64)> = ALL_KNOWN_BADGES.iter().map(|&(s, _)| (s, 4)).collect();
    let max_all_t4_num = badges_bonus_num(&max_all_t4);
    assert_eq!(
        max_all_t4_num,
        BADGE_ONE
            + 25 * 4 // quickdraw t4
            + 25 * 4 // yolo t4
            + 300 * 4 // heart-on-your-sleeve t4
            + 300 * 4 // open-sourcerer t4
            + 1500 // pair-extraordinaire t4
            + 4000 // galaxy-brain t4
            + 6400 // pull-shark t4
            + 20000 // starstruck t4
            + 250 * 4 // public-sponsor t4
            + 2500 * 4 // arctic-code-vault-contributor t4
            + 10000 * 4 // mars-2020-contributor t4
    );

    let threads = thread::available_parallelism().map_or(4, std::num::NonZeroUsize::get);
    let lv_sample = PetNum::from_u128(10_000);
    let mult_sample = multiplier_sci(33.15, RankCounts::from_array(WIKI_LIVE_SEEN));

    thread::scope(|s| {
        let handles: Vec<_> = (0..threads)
            .map(|tid| {
                let d_ref = &data;
                let lv_ref = &lv_sample;
                s.spawn(move || {
                    // Exhaustive 2,048 subsets split across cores
                    for mask in (tid..(1usize << ALL_KNOWN_BADGES.len())).step_by(threads) {
                        let mut subset = Vec::with_capacity(ALL_KNOWN_BADGES.len());
                        let mut expected = BADGE_ONE;
                        for (bit, &(slug, weights)) in ALL_KNOWN_BADGES.iter().enumerate() {
                            if (mask & (1 << bit)) != 0 {
                                let tier = ((mask + bit) % 4 + 1) as i64;
                                subset.push((slug, tier));
                                expected += expected_badge_weight(weights, tier);
                            }
                        }
                        let num = badges_bonus_num(&subset);
                        assert_eq!(num, expected, "subset mask={mask:#x}");

                        // Adding one more badge never lowers raw gain
                        let (raw_before, gain_before) = gain_exact_or_damped(
                            d_ref,
                            10,
                            mult_sample,
                            lv_ref,
                            0,
                            WIKI_LIVE_LINES,
                            &subset,
                        );
                        subset.push(("extra-future-badge", 2));
                        let (raw_after, gain_after) = gain_exact_or_damped(
                            d_ref,
                            10,
                            mult_sample,
                            lv_ref,
                            0,
                            WIKI_LIVE_LINES,
                            &subset,
                        );
                        assert!(raw_after >= raw_before);
                        assert!(gain_after >= gain_before);
                    }

                    // 20,000 random multi-badge combinations including 200-badge stress vectors
                    let mut rng = Rng::new(0xBA06_E000 + tid as u64);
                    let per_thread = 20_000 / threads;
                    for iter in 0..per_thread {
                        let k = rng.range_u64(0, 15) as usize;
                        let mut vec = Vec::with_capacity(k);
                        for _ in 0..k {
                            let idx =
                                rng.range_u64(0, (ALL_KNOWN_BADGES.len() + 3) as u64) as usize;
                            let slug = if idx < ALL_KNOWN_BADGES.len() {
                                ALL_KNOWN_BADGES[idx].0
                            } else {
                                ["custom-a", "custom-b", "PULL-SHARK", "starstruck"]
                                    [idx - ALL_KNOWN_BADGES.len()]
                            };
                            let tier = (rng.range_u64(0, 120) as i64) - 5;
                            vec.push((slug, tier));
                        }
                        let num = badges_bonus_num(&vec);
                        assert!(num >= BADGE_ONE);
                        let txt = badges_bonus_text(&vec);
                        assert!(txt.starts_with('×') && !txt.contains("NaN"));
                        if iter % 200 == 0 {
                            let tot = total_multiplier_text(
                                d_ref,
                                33.15,
                                RankCounts::from_array(WIKI_LIVE_SEEN),
                                lv_ref,
                                -136,
                                WIKI_LIVE_LINES,
                                &vec,
                            );
                            assert!(
                                tot.starts_with('×')
                                    && !tot.contains("NaN")
                                    && !tot.contains("inf")
                            );
                        }
                    }
                })
            })
            .collect();
        for h in handles {
            h.join().expect("badge stress worker panicked");
        }
    });

    // 4. Giant 500-badge vector + extreme tier 100 across all known badges -> zero overflow & valid SVG
    let mut giant_badges: Vec<(String, i64)> = ALL_KNOWN_BADGES
        .iter()
        .map(|&(s, _)| (s.to_owned(), i64::MAX))
        .collect();
    for i in 0..500 {
        giant_badges.push((format!("synthetic-badge-{i}"), 100));
    }
    let giant_refs: Vec<(&str, i64)> = giant_badges.iter().map(|(s, t)| (s.as_str(), *t)).collect();
    let giant_num = badges_bonus_num(&giant_refs);
    assert!(giant_num > max_all_t4_num);
    let giant_state = PetState {
        xp: PetNum::parse_raw(WIKI_LIVE_XP).expect("valid live xp"),
        feeds: 100,
        plays: 50,
        last_fed: Some(1_798_500_000.0),
        recent: vec![],
        top: None,
        decay_state: DecayState {
            decay: -136,
            streak: 8,
            active_day: Some(20_816),
            day_bonus: Some(8),
        },
        lines: WIKI_LIVE_LINES,
        badges: giant_badges,
        owner: Some("wikiepeidia".to_owned()),
        rank: Some(Grade::AMinus),
        score: 33.147_603_862_209_884,
        seen: RankCounts::from_array(WIKI_LIVE_SEEN),
        xp_approx: false,
    };
    let svg = pet_card::render(&data, &giant_state, 1_798_500_000.0, None, None);
    assert!(svg.starts_with("<svg ") && svg.ends_with("</svg>\n"));
    assert!(!svg.contains("NaN") && !svg.contains("Infinity"));
}

#[test]
fn stress_real_wikiepeidia_live_snapshot_replay_and_10k_visitor_storm() {
    let data = load_repo_engine_data();
    let now = 1_798_505_000.0;

    // 1. Verify live @wikiepeidia GitHub rank, 30-day contribution streak, badges & 369-digit Pet XP
    let counts = RankCounts::from_array(WIKI_LIVE_SEEN);
    let score = rank_score(counts);
    assert_eq!(readme_rank(counts), Grade::AMinus);
    assert!(
        (score - 33.147_603_862_209_884).abs() < 0.05,
        "score={score}"
    );
    assert_eq!(badges_bonus_num(&WIKI_LIVE_BADGES), 1250);
    assert_eq!(badges_bonus_text(&WIKI_LIVE_BADGES), "×12.50");

    let cm = contribution_metrics(&WIKI_LIVE_LAST_30);
    assert_eq!(cm.current, 17);
    assert_eq!(cm.longest, 17);
    assert!(cm.record);
    assert!(contrib_boost_bonus(&cm) >= 5);

    let live_pet_json = format!(
        r#"{{"owner":"wikiepeidia","rank":"A-","score":{score},"xp":{WIKI_LIVE_XP},"feeds":2,"plays":1,"last_fed":1798500000,"decay":-136,"streak":8,"active_day":20816,"lines":[4702640,2170373],"badges":{{"pair-extraordinaire":3,"pull-shark":2,"quickdraw":1,"yolo":1}},"seen":[3549,118,46,131,42,3],"recent":[]}}"#
    );
    let live_state = hydrate_pet_state(Some(&live_pet_json));
    let live_lv = level_pet(&live_state.xp);
    assert!(live_lv.exp10() >= 180, "live 369d XP -> >=180d level");

    // Live Rank + Pet + Preview E2E render clean XML with zero NaN/Infinity/1000-rollover
    let joined = CivilDate::parse_iso("2018-09-09").expect("joined");
    let today = CivilDate::parse_iso("2026-12-29").expect("today");
    let rank_svg = rank_card::render_rank_streak(
        &data,
        Some(&WIKI_LIVE_LAST_30),
        joined,
        today,
        Some(Grade::AMinus),
        Some(WIKI_LIVE_SEEN.map(Some)),
    );
    assert!(rank_svg.starts_with("<svg ") && rank_svg.ends_with("</svg>\n"));
    assert!(!rank_svg.contains("NaN") && !rank_svg.contains("Infinity"));

    let pet_svg = pet_card::render(&data, &live_state, now, None, None);
    assert!(pet_svg.starts_with("<svg ") && pet_svg.ends_with("</svg>\n"));
    assert!(!pet_svg.contains("NaN") && !pet_svg.contains("Infinity"));
    assert!(pet_svg.contains("✨ Total XP farmed") && pet_svg.contains("🍖 Fed"));

    let preview_payload = format!(
        r#"{{"login":"wikiepeidia","created_at":"2018-09-09T01:04:55Z","today":"2026-12-29","counts":[3549,118,46,131,42,3],"days":[["2026-12-27",32],["2026-12-28",52],["2026-12-29",7]],"commits_refused":false,"commits_partial":false,"others_partial":false,"hidden":false,"stars_partial":false,"pet":{}}}"#,
        json::quote(&live_pet_json)
    );
    let preview_out =
        preview::preview_json(&data, &preview_payload, now, 2026).expect("live preview_json ok");
    let preview_val = json::parse(&preview_out).expect("valid preview json");
    assert_eq!(
        preview_val
            .get("badges_bonus")
            .and_then(json::JsonVal::as_str),
        Some("×12.50")
    );

    // 2. Parallel 10,000-visitor storm hitting @wikiepeidia's real 369-digit pet across all ranks, crits & badge tiers
    let threads = thread::available_parallelism().map_or(4, std::num::NonZeroUsize::get);
    let per_thread = 10_000 / threads;
    let max_all_ref = &MAX_ALL_BADGES_T4;

    thread::scope(|s| {
        let handles: Vec<_> = (0..threads)
            .map(|tid| {
                let d_ref = &data;
                let lv_ref = &live_lv;
                s.spawn(move || {
                    let mut rng = Rng::new(0x7769_6B69 + tid as u64);
                    let visitor_profiles: [(f64, [u128; 6]); 6] = [
                        (99.5, [0, 0, 0, 0, 0, 0]),                               // Bronze C
                        (60.0, [200, 10, 5, 5, 10, 2]),                           // Emerald B
                        (33.15, WIKI_LIVE_SEEN),                                  // Diamond A-
                        (10.0, [5_000, 300, 100, 200, 2_000, 500]),               // Grandmaster A+
                        (0.4, [30_000, 2_000, 1_000, 2_000, 80_000, 10_000]),     // Mythic S
                        (0.0, [250_000, 5_000, 5_000, 5_000, 1_500_000, 90_000]), // Conqueror S*
                    ];
                    let crits: [u64; 5] = [1, 5, 50, 1_000, 240_905];
                    for _ in 0..per_thread {
                        let (v_score, v_arr) = visitor_profiles[rng.range_u64(0, 5) as usize];
                        let v_counts = RankCounts::from_array(v_arr);
                        let base = match rng.range_u64(0, 2) {
                            0 => rng.range_u64(5, 15),      // feed
                            1 => rng.range_u64(1, 9),       // play
                            _ => rng.range_u64(10, 50_000), // code
                        };
                        let crit = crits[rng.range_u64(0, 4) as usize];
                        let eff_mult = multiplier_sci(v_score, v_counts).mul_f64(crit as f64);

                        // Pure XP leaderboard score NEVER depends on owner badges/lines/level/streak
                        let pure_active = pure_gain_pet(base, eff_mult, -136);
                        let pure_neutral = pure_gain_pet(base, eff_mult, 0);
                        let pure_dormant = pure_gain_pet(base, eff_mult, DECAY_MAX);
                        assert_eq!(pure_active, pure_neutral);
                        assert!(pure_dormant.is_zero());
                        assert!(!pure_active.is_zero());

                        // Badge progression: none <= wikiepeidia live <= all 11 maxed Tier 4
                        let (raw_0, gain_0) = gain_exact_or_damped(
                            d_ref,
                            base,
                            eff_mult,
                            lv_ref,
                            -136,
                            WIKI_LIVE_LINES,
                            &[],
                        );
                        let (raw_w, gain_w) = gain_exact_or_damped(
                            d_ref,
                            base,
                            eff_mult,
                            lv_ref,
                            -136,
                            WIKI_LIVE_LINES,
                            &WIKI_LIVE_BADGES,
                        );
                        let (raw_max, gain_max) = gain_exact_or_damped(
                            d_ref,
                            base,
                            eff_mult,
                            lv_ref,
                            -136,
                            WIKI_LIVE_LINES,
                            max_all_ref,
                        );
                        assert!(raw_0 <= raw_w && raw_w <= raw_max);
                        assert!(gain_0 <= gain_w && gain_w <= gain_max);
                        assert!(gain_w >= pure_active && !gain_w.is_zero());
                        // Passive actions (scale_div=25) have no Resonance -> damped gain never exceeds raw
                        let (raw_p, _, gain_p) = gain_exact_or_damped_parts(
                            d_ref,
                            u128::from(base),
                            eff_mult,
                            lv_ref,
                            -136,
                            WIKI_LIVE_LINES,
                            &WIKI_LIVE_BADGES,
                            25,
                        );
                        assert!(gain_p <= raw_p || gain_p == PetNum::from_u128(1));

                        // Dormancy ALWAYS yields 0 even with all 11 badges & Ultra Lucky x240,905
                        let (raw_d, _, gain_d) = gain_exact_or_damped_parts(
                            d_ref,
                            u128::from(base),
                            eff_mult,
                            lv_ref,
                            DECAY_MAX,
                            WIKI_LIVE_LINES,
                            max_all_ref,
                            1,
                        );
                        assert!(raw_d.is_zero() && gain_d.is_zero());

                        let fitted = fit_card_num(&gain_max, 1_000_000, 26);
                        assert!(!fitted.contains("NaN") && !fitted.contains("inf"));
                    }
                })
            })
            .collect();
        for h in handles {
            h.join().expect("live storm worker panicked");
        }
    });

    // 3. Multi-year forecast starting from @wikiepeidia's REAL live 369-digit XP & 30d pace across badge tiers
    let wiki_base = Profile {
        name: "wikiepeidia-live-0badges",
        counts,
        lines_tot: WIKI_LIVE_LINES[0] + WIKI_LIVE_LINES[1],
        badges: &[],
        start_log10_xp: 368.137_7,
        start_decay: -136,
        start_streak: 8,
        daily_counts: [18, 2, 1, 2],
        daily_extras_units: 25.0,
        active_prob: 0.90,
        contrib_bonus: contrib_boost_bonus(&cm),
    };
    let wiki_live = Profile {
        name: "wikiepeidia-live-4badges",
        badges: &WIKI_LIVE_BADGES,
        ..wiki_base
    };
    let wiki_all11 = Profile {
        name: "wikiepeidia-live-all11",
        badges: &MAX_ALL_BADGES_T4,
        ..wiki_base
    };
    let r0 = simulate(&wiki_base, 36_500, 2026);
    let rw = simulate(&wiki_live, 36_500, 2026);
    let rmax = simulate(&wiki_all11, 36_500, 2026);
    for r in [&r0, &rw, &rmax] {
        assert!(r.y1.is_finite() && r.y10.is_finite() && r.y100.is_finite());
        assert!(r.y1 < r.y5 && r.y5 < r.y10 && r.y10 < r.y100);
        assert!(r.json_xp_bytes_10y < 64);
    }
    assert!(r0.y10 <= rw.y10 && rw.y10 <= rmax.y10);
    assert!(r0.y100 <= rw.y100 && rw.y100 <= rmax.y100);
}

#[test]
fn stress_infinite_number_extreme_boundaries_floor_xp_and_i128_extremes() {
    // 1. i128::MAX / i128::MIN / MAX_NAMED_EXPONENT ceiling / subnormal f64 must never panic or overflow
    assert_eq!(format_readable_sci(f64::NAN, 100), "0");
    assert_eq!(format_readable_sci(f64::INFINITY, i128::MAX), "0");
    assert_eq!(format_readable_sci(f64::NEG_INFINITY, i128::MIN), "0");
    assert_eq!(format_readable_sci(-0.0, 100), "0");
    let sub_fmt = format_readable_sci(5e-324, 500);
    assert!(!sub_fmt.is_empty() && !sub_fmt.contains("NaN"));

    // i128::MAX carry rollover (9.99 * 10^(i128::MAX)) must NOT panic or wrap negative!
    let carried = format_readable_sci(9.99, i128::MAX);
    assert_eq!(
        carried,
        "1e170,141,183,460,469,231,731,687,303,715,884,105,728"
    );
    let dec_carried = format_readable_dec_str("9.99", i128::MAX);
    assert_eq!(
        dec_carried,
        "1e170,141,183,460,469,231,731,687,303,715,884,105,728"
    );
    assert_eq!(format_readable_dec_str("9.99", i128::MIN), "0");
    assert_eq!(
        format_readable_digits(false, &[9, 9, 9], i128::MAX),
        carried
    );
    assert_eq!(format_readable_digits(true, &[9, 9], i128::MIN), "0");
    assert_eq!(
        format_readable_i128(i128::MIN, 1_000_000),
        "-170.1 Undecillion"
    );
    assert_eq!(
        format_readable_i128(i128::MAX, 1_000_000),
        "170.1 Undecillion"
    );

    // fit_card_num at i128::MAX with mantissa >= 9.95 must not overflow i128
    let max_pet = PetNum::from_scinum(SciNum::new(9.99, i128::MAX));
    let fit_max = fit_card_num(&max_pet, 1_000_000, 12);
    assert!(
        fit_max.starts_with("1e") && !fit_max.contains('-'),
        "fit_card_num wrapped: {fit_max}"
    );

    // 2. floor_xp MUST NEVER round upward — even past MAX_NAMED_EXPONENT (regression for 9.99e(2^53+1))
    for offset in [-3_i128, -2, -1, 0, 1, 2, 3, 4, 5, 100] {
        let exp = i128::from(MAX_NAMED_EXPONENT) + offset;
        let p = PetNum::from_scinum(SciNum::new(9.99, exp));
        let fl = floor_xp(&p);
        let fmt = format_petnum(&p, 1_000_000);
        assert!(
            !fl.starts_with("1e") && !fl.starts_with("1000 "),
            "floor_xp rounded up at offset={offset}: floor={fl:?}, fmt={fmt:?}"
        );
        if exp > i128::from(MAX_NAMED_EXPONENT) {
            assert!(fl.starts_with("9.9e"), "expected 9.9e... got {fl:?}");
            assert!(fmt.starts_with("1e"), "expected half-up 1e... got {fmt:?}");
        }
    }

    // 3. 50,000 parallel trials across Exact, 10^1000 COMPACT_EXP seam, Tier 2+, and past-ceiling SciNum
    let threads = thread::available_parallelism().map_or(4, std::num::NonZeroUsize::get);
    let per_thread = 50_000 / threads;
    thread::scope(|s| {
        let handles: Vec<_> = (0..threads)
            .map(|tid| {
                s.spawn(move || {
                    let mut rng = Rng::new(0x14F1_417E + tid as u64);
                    for i in 0..per_thread {
                        let p = match i % 5 {
                            0 => PetNum::from_u128(u128::from(rng.next_u64())),
                            1 => {
                                // Seam around 10^998..10^1005 (Exact BigUint <-> SciNum boundary)
                                let exp = rng.range_u64(998, 1005) as i128;
                                let m = 1.0 + rng.f64() * 8.999;
                                PetNum::from_scinum(SciNum::new(m, exp))
                            }
                            2 => {
                                let exp = rng.range_u64(3_000, 10_000_000) as i128;
                                PetNum::from_scinum(SciNum::new(1.0 + rng.f64() * 8.999, exp))
                            }
                            3 => {
                                let exp = i128::from(MAX_NAMED_EXPONENT)
                                    + (rng.range_u64(0, 100) as i128)
                                    - 20;
                                PetNum::from_scinum(SciNum::new(1.0 + rng.f64() * 8.999, exp))
                            }
                            _ => {
                                // Exact 300-digit integer near 999.95 rollover
                                let d = rng.range_u64(15, 380) as usize;
                                let s_dec = format!("9999{}", "5".repeat(d));
                                PetNum::parse_raw(&s_dec).expect("valid big int")
                            }
                        };
                        let fmt = format_petnum(&p, 1_000_000);
                        let fl = floor_xp(&p);
                        let fit = fit_card_num(&p, 1_000_000, 26);
                        assert!(
                            !fmt.starts_with("1000 ") && !fl.starts_with("1000 "),
                            "emitted 1000 tier: fmt={fmt:?}, fl={fl:?}"
                        );
                        assert!(
                            !fmt.contains("NaN") && !fl.contains("NaN") && !fit.contains("NaN")
                        );
                        assert!(
                            !fmt.contains("inf") && !fl.contains("inf") && !fit.contains("inf")
                        );
                    }
                    // Exercise ladders & giants across every thread
                    let mut g_rng = Rng::new(0x61A4_7500 + tid as u64);
                    let g = giants(&mut g_rng);
                    assert!(!g.is_empty() && g.iter().all(|name| name.len() <= 60));
                    let lad = ladders("10 Sexdecillion and 5 Millillion and 999 Femtillion");
                    assert_eq!(lad.len(), 3);
                    for (target, steps) in lad {
                        assert_eq!(steps.last().map(String::as_str), Some(target.as_str()));
                    }
                })
            })
            .collect();
        for h in handles {
            h.join().expect("infinite_number torture worker panicked");
        }
    });

    // Verify full_name_from_exponent stays valid at u64::MAX without overflow
    assert!(full_name_from_exponent(u64::MAX).starts_with("10^"));
}

#[test]
fn stress_rank_extremes_u128_max_conqueror_and_decay_i64_extremes() {
    let data = load_repo_engine_data();

    // 1. Decay & Boost extreme i64 boundaries (regression for -i64::MIN negation & active_day overflow)
    let extreme_decays: [i64; 12] = [
        i64::MIN,
        i64::MIN + 1,
        -1_000_000_000,
        -100_000,
        -136,
        -1,
        0,
        1,
        9,
        10,
        100,
        i64::MAX,
    ];
    for &dec in &extreme_decays {
        let (num, den) = decay_multiplier_pair(dec);
        assert!(den > 0);
        if dec >= DECAY_MAX {
            assert_eq!(num, 0);
        } else {
            assert!(num > 0);
        }
        let txt = decay_text(dec);
        assert!(
            txt.starts_with('×') && !txt.contains("NaN") && !txt.contains("inf"),
            "bad decay_text for {dec}: {txt:?}"
        );
    }
    // Exact i128 gap regression (Devin PR #96): decay = active_day = i64::MIN on day 20816 MUST be dormant (DECAY_MAX = 10), not -2!
    let extreme_dormant = DecayState {
        decay: i64::MIN,
        streak: 500,
        active_day: Some(i64::MIN),
        day_bonus: Some(8),
    };
    assert_eq!(extreme_dormant.current_decay(20_816), DECAY_MAX);
    assert_eq!(extreme_dormant.current_streak(20_816), 0);

    // Hostile DecayState with i64::MIN active_day / decay must never panic or wrap active
    for (decay, active_day, today) in [
        (i64::MIN, Some(i64::MIN), 20_816),
        (-50, Some(i64::MIN), i64::MAX),
        (i64::MIN, Some(20_816), 20_817),
        (i64::MAX, Some(i64::MAX), i64::MIN),
    ] {
        let mut ds = DecayState {
            decay,
            streak: u64::MAX,
            active_day,
            day_bonus: Some(8),
        };
        let d = ds.current_decay(today);
        assert!(d <= DECAY_MAX);
        let _ = ds.current_streak(today);
        let (before, after) = ds.record_activity(today, 8);
        assert!(before <= DECAY_MAX && after <= DECAY_MAX);
    }

    // 2. Rank math & card extremes: 0, u128::MAX, Conqueror S*, all 9 grade boundaries, 0..4000 day calendars
    let umax = RankCounts::from_array([u128::MAX; 6]);
    assert_eq!(readme_rank(umax), Grade::S);
    assert!(rank_score(umax) <= 1e-9);
    assert!(conquered(Some(Grade::S), Some(umax)));
    assert!(!conquered(Some(Grade::APlus), Some(umax)));
    assert!(!conquered(Some(Grade::S), Some(RankCounts::default())));

    for stat in RankStat::ALL {
        assert_eq!(rank_needs(umax, stat, 1.0), Some(0));
        assert!(rank_worth(stat, u128::MAX).is_finite());
        assert!(rank_worth(stat, 0).is_finite());
    }
    assert!(rank_mix(umax, 1.0).iter().all(Option::is_none));
    assert_eq!(side_quest(umax, 1.0, [Some(0); 6]), vec![]);

    // Exact inclusive grade boundaries & shown_top safety
    for (limit, grade) in RANK_LEVELS {
        assert_eq!(Grade::from_score(limit), grade);
        if limit < 100.0 {
            let slightly_above = limit + 1e-6;
            assert!(shown_top(slightly_above, Some(limit)) > limit);
        }
    }
    assert!(
        (rank_score_f64([f64::INFINITY; 6])).abs() < 1e-9 || rank_score_f64([1e308; 6]) <= 1e-9
    );

    // Extreme calendar lengths (0, 1, 30, 365, 4000 days) + u128::MAX counts render valid XML Rank cards
    let joined = CivilDate::parse_iso("2015-01-01").expect("joined");
    let today = CivilDate::parse_iso("2026-12-29").expect("today");
    let long_cal: Vec<u64> = (0..4000).map(|i| (i % 25) as u64).collect();
    let cal_cases: [Option<&[u64]>; 5] = [
        None,
        Some(&[]),
        Some(&[0]),
        Some(&WIKI_LIVE_LAST_30),
        Some(&long_cal),
    ];
    for cal in cal_cases {
        for (grade, counts) in [
            (None, None),
            (Some(Grade::C), Some([Some(0); 6])),
            (Some(Grade::AMinus), Some(WIKI_LIVE_SEEN.map(Some))),
            (Some(Grade::S), Some([Some(u128::MAX); 6])),
        ] {
            let svg = rank_card::render_rank_streak(&data, cal, joined, today, grade, counts);
            assert!(svg.starts_with("<svg ") && svg.ends_with("</svg>\n"));
            assert!(!svg.contains("NaN") && !svg.contains("Infinity"));
        }
    }
}
