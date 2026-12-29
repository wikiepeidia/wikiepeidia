//! Multithreaded SVG card, hostile JSON parser, and end-to-end `preview_json` pipeline fuzz tests.

use std::thread;

use rank_engine::bignum::PetNum;
use rank_engine::date::CivilDate;
use rank_engine::json;
use rank_engine::pet::{DecayState, PetState, Rng, VisitRow, DECAY_MAX};
use rank_engine::pet_card;
use rank_engine::preview;
use rank_engine::rank::{Grade, RankCounts};
use rank_engine::rank_card;

use crate::common::load_repo_engine_data;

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
