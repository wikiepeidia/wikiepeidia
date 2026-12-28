//! CLI runner for the `wikiepeidia` multithreaded Rust stress benchmark and live Python parity dump.
//!
//! Usage:
//! ```text
//! cargo run --release --manifest-path rust/Cargo.toml --bin wikiepeidia_rust_tests            # 6x100y sim + 1M Monte Carlo
//! cargo run --release --manifest-path rust/Cargo.toml --bin wikiepeidia_rust_tests -- --parity # emit JSON parity vectors
//! cargo run --release --manifest-path rust/Cargo.toml --bin wikiepeidia_rust_tests -- --serve  # NDJSON stdio RPC worker
//! ```

use std::env;
use std::time::Instant;

use rank_engine::bignum::SciNum;
use rank_engine::infinite_number::{
    format_readable_dec_str, format_readable_i128, full_name_from_exponent, MAX_NAMED_EXPONENT,
};
use rank_engine::pet::{
    badges_bonus_num, compute_gain, contrib_boost_bonus, cycle_badge, cycle_of,
    decay_multiplier_pair, level_u128, lines_bonus_num, multiplier, pure_gain, DecayState,
    EventKind,
};
use rank_engine::rank::{
    contribution_metrics, rank_needs, rank_score, readme_rank, shown_top, RankCounts, RankStat,
};
use rank_engine::sim::{fmt_digits, run_all_profiles, run_monte_carlo};

fn escape_json_str(s: &str) -> String {
    let mut out = String::with_capacity(s.len() + 2);
    out.push('"');
    for ch in s.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            c => out.push(c),
        }
    }
    out.push('"');
    out
}

fn emit_parity_json() {
    let name_exps: [u64; 18] = [
        0,
        3,
        6,
        51,
        60,
        72,
        81,
        102,
        261,
        312,
        351,
        372,
        903,
        3000,
        3003,
        3_000_003,
        3_000_000_000_000_003,
        MAX_NAMED_EXPONENT,
    ];
    let names_json: Vec<String> = name_exps
        .iter()
        .map(|&e| format!("[{e},{}]", escape_json_str(&full_name_from_exponent(e))))
        .collect();

    let fmt_cases: [(&str, i128); 8] = [
        ("999.949999999", 3000),
        ("999.95", 3000),
        ("999.949999999", 3_000_000),
        ("999.95", 3_000_000),
        ("-999.5", 0),
        ("125", i128::from(MAX_NAMED_EXPONENT) + 1),
        ("9.95", i128::from(MAX_NAMED_EXPONENT) + 1),
        ("1", 2_999_999),
    ];
    let fmts_json: Vec<String> = fmt_cases
        .iter()
        .map(|&(m, e)| {
            format!(
                "[{},{e},{}]",
                escape_json_str(m),
                escape_json_str(&format_readable_dec_str(m, e))
            )
        })
        .collect();

    let int_cases: [(i128, u128); 7] = [
        (9_950, 0),
        (99_950, 0),
        (999_999, 1_000_000),
        (1_000_000, 1_000_000),
        (999_949_999, 1_000_000),
        (999_950_000, 1_000_000),
        (-1_500_000, 1_000_000),
    ];
    let ints_json: Vec<String> = int_cases
        .iter()
        .map(|&(v, thr)| {
            format!(
                "[{v},{thr},{}]",
                escape_json_str(&format_readable_i128(v, thr))
            )
        })
        .collect();

    let rank_profiles: [[u128; 6]; 5] = [
        [0, 0, 0, 0, 0, 0],
        [40, 2, 2, 1, 1, 2],
        [1_800, 140, 45, 220, 25, 18],
        [3_000, 200, 100, 30, 156, 300],
        [56_530, 2_594, 4_720, 720, 550_000, 85_440],
    ];
    let ranks_json: Vec<String> = rank_profiles
        .iter()
        .map(|&arr| {
            let c = RankCounts::from_array(arr);
            let s = rank_score(c);
            let g = readme_rank(c);
            let need_star = rank_needs(c, RankStat::Stars, 12.5)
                .map_or_else(|| "null".to_owned(), |v| v.to_string());
            let top = shown_top(s, Some(12.5));
            let mult = multiplier(s, c);
            format!(
                "{{\"counts\":[{},{},{},{},{},{}],\"score\":{s:.12},\"grade\":{},\"need_star_12_5\":{need_star},\"shown_top_12_5\":{top:.1},\"multiplier\":{mult:.6e}}}",
                arr[0], arr[1], arr[2], arr[3], arr[4], arr[5],
                escape_json_str(g.as_str()),
            )
        })
        .collect();

    let cm_alive = contribution_metrics(&[0, 0, 1, 2, 3, 0]);
    let cm_inferno = contribution_metrics(&[10; 65]);
    let mut ds = DecayState::default();
    let r0 = ds.record_activity(20_000, 0);
    let r1 = ds.record_activity(20_001, 0);
    let r2 = ds.record_activity(20_001, 6);
    let r3 = ds.record_activity(20_002, 6);

    let lv_1e12 = SciNum::new(1.0, 12);
    let lv_1e12276 = SciNum::new(1.0, 12_276);
    let sample_mult = multiplier(25.0, RankCounts::from_array([500, 20, 10, 10, 50, 20]));
    let pure = pure_gain(10, sample_mult, -10);
    let damped_log10 = compute_gain(
        50.0,
        sample_mult,
        SciNum::new(1.0, 20),
        -10,
        2.0,
        65.0,
        EventKind::Active,
    )
    .log10();

    println!(
        "{{\
\"scale_names\":[{}],\
\"format_sci\":[{}],\
\"format_int\":[{}],\
\"ranks\":[{}],\
\"pet\":{{\
\"level_1000\":{},\
\"cycle_1e12\":[{},{}],\
\"cycle_1e12276\":[{},{}],\
\"badges_pull_shark_4\":{},\
\"badges_starstruck_4\":{},\
\"lines_1m\":{},\
\"decay_neg5\":[{},{}],\
\"contrib_alive\":[{},{},{}],\
\"contrib_inferno\":[{},{},{}],\
\"decay_seq\":[[{},{}],[{},{}],[{},{}],[{},{}]],\
\"pure_gain_sample\":{},\
\"damped_gain_log10\":{:.6}\
}}\
}}",
        names_json.join(","),
        fmts_json.join(","),
        ints_json.join(","),
        ranks_json.join(","),
        level_u128(10 * 1000 * 1000),
        cycle_of(lv_1e12),
        escape_json_str(&cycle_badge(lv_1e12)),
        cycle_of(lv_1e12276),
        escape_json_str(&cycle_badge(lv_1e12276)),
        badges_bonus_num(&[("pull-shark", 4)]),
        badges_bonus_num(&[("starstruck", 4)]),
        lines_bonus_num(1_000_000, 0),
        decay_multiplier_pair(-5).0,
        decay_multiplier_pair(-5).1,
        cm_alive.current,
        cm_alive.longest,
        contrib_boost_bonus(&cm_alive),
        cm_inferno.current,
        cm_inferno.longest,
        contrib_boost_bonus(&cm_inferno),
        r0.0,
        r0.1,
        r1.0,
        r1.1,
        r2.0,
        r2.1,
        r3.0,
        r3.1,
        pure,
        damped_log10,
    );
}

fn main() {
    let args: Vec<String> = env::args().skip(1).collect();
    if args.iter().any(|a| a == "--serve") {
        rank_engine::rpc::serve();
        return;
    }
    if args.iter().any(|a| a == "--parity") {
        emit_parity_json();
        return;
    }

    let t0 = Instant::now();
    let trials: u64 = args
        .first()
        .and_then(|s| s.parse().ok())
        .unwrap_or(1_000_000);

    let reports = run_all_profiles(36_500);
    let mc = run_monte_carlo(trials);

    println!(
        "=== Rust Multithreaded Pet Economy Stress Suite ({} CPU threads) ===",
        mc.threads
    );
    println!(
        "{:<19} | {:>7} | {:>9} | {:>9} | {:>9} | {:>10} | {:>10} | {:>6} | {:>6} | {:>7}",
        "Profile",
        "Score%",
        "Day 30",
        "Year 1",
        "Year 5",
        "Year 10",
        "Year 100",
        "10y ★",
        "Crits",
        "10y JSON"
    );
    println!("{}", "-".repeat(112));
    for r in &reports {
        println!(
            "{:<19} | {:>6.3}% | {:>9} | {:>9} | {:>9} | {:>10} | {:>10} | ★{:<5} | {:>6} | {:>5} B",
            r.name,
            r.score,
            fmt_digits(r.d30),
            fmt_digits(r.y1),
            fmt_digits(r.y5),
            fmt_digits(r.y10),
            fmt_digits(r.y100),
            r.cycle_10y,
            r.crits_hit + r.ultras_hit,
            r.json_xp_bytes_10y,
        );
    }

    assert!(
        reports[0].y10 >= 5e11,
        "sindresorhus 10y must hit ~1 Trillion digits"
    );
    assert!(
        reports[0].json_xp_bytes_10y < 64,
        "compact JSON XP string must stay <64 bytes"
    );
    assert!(reports[1].y10 >= 1e11, "antfu 10y must hit 100B+ digits");
    assert!(
        reports[2].y1 >= 1e6 && reports[2].y5 >= 1e9 && reports[2].y10 >= 5e11,
        "wikiepeidia must hit ~M digits Y1, ~B digits Y5, ~T digits Y10"
    );
    assert!(
        reports[5].y10 - 365.0 < 1.0,
        "AFK CI-only must stay frozen (<1 digit)"
    );
    assert!(
        reports[0].y10 > reports[1].y10
            && reports[2].y10 > reports[3].y10
            && reports[3].y10 > reports[4].y10
    );
    assert!(
        mc.ultras > 0 && mc.mythics > 0,
        "Monte Carlo crit tiers must trigger"
    );

    println!(
        "\n[PASS] 6 x 100-year sims (219,000 days, sindresorhus 10y={} ★{} / 100y ★{}) + {} Monte Carlo trials (ultras={}, mythics={}) in {:.2} ms!",
        reports[0].scale_10y.chars().take(28).collect::<String>(),
        reports[0].cycle_10y,
        reports[0].cycle_100y,
        mc.trials,
        mc.ultras,
        mc.mythics,
        t0.elapsed().as_secs_f64() * 1000.0
    );
}
