//! Persistent NDJSON stdio RPC server (`--serve`) so CI Python scripts and tests call the
//! single compiled Rust `rank_engine` directly — zero duplicated math, naming, or SVG logic
//! between the GitHub Pages WASM app and GitHub Actions CI.

use std::fmt::Write as _;
use std::io::{self, BufRead, BufWriter, Write as _};

use crate::bignum::{PetNum, SciNum};
use crate::data::EngineData;
use crate::date::{visit_date, CivilDate};
use crate::infinite_number::{
    floor_xp, format_readable_dec_str, full_name_from_exponent, ladders, tier1_name, tier1_root,
    tier_multiplier,
};
use crate::json::{self, quote, write_str, JsonVal};
use crate::pet::{
    badges_bonus_num, bonus_text, contrib_boost_bonus, crit_style, cycle_badge, cycle_of,
    decay_multiplier_pair, decay_text, gain_exact_or_damped_parts, hunger, level_bonus_pet,
    level_pet, lines_bonus_num, multiplier_sci, pure_gain_pet, rank_multiplier_sci,
    stage_cycle_exact, stage_progress, stats_multiplier, streak_days_text, times, times_sci,
    total_multiplier_text, DECAY_MAX,
};
use crate::pet_card;
use crate::preview;
use crate::rank::{
    conquered, contribution_metrics_dated, rank_mix, rank_needs, rank_score, rank_worth,
    readme_rank, shown_top, side_quest, ContributionMetrics, Grade, HeatType, RankCounts, RankStat,
};
use crate::rank_card;

fn err_json(msg: &str) -> String {
    format!("{{\"ok\":false,\"err\":{}}}", quote(msg))
}

fn ok_str(s: &str) -> String {
    let mut out = String::with_capacity(s.len() + 20);
    out.push_str("{\"ok\":true,\"v\":");
    write_str(&mut out, s);
    out.push('}');
    out
}

fn ok_raw(raw_json_val: &str) -> String {
    format!("{{\"ok\":true,\"v\":{raw_json_val}}}")
}

fn parse_u128_val(v: Option<&JsonVal>) -> u128 {
    match v {
        Some(JsonVal::Num(s) | JsonVal::Str(s)) => s
            .trim()
            .parse::<u128>()
            .or_else(|_| {
                s.trim()
                    .parse::<f64>()
                    .ok()
                    .filter(|f| f.is_finite() && *f >= 0.0)
                    .map(|f| f.floor() as u128)
                    .ok_or(())
            })
            .unwrap_or(0),
        _ => 0,
    }
}

fn parse_i128_val(v: Option<&JsonVal>) -> i128 {
    match v {
        Some(JsonVal::Num(s) | JsonVal::Str(s)) => s.trim().parse::<i128>().unwrap_or(0),
        _ => 0,
    }
}

fn parse_counts_arr(v: Option<&JsonVal>) -> Result<RankCounts, &'static str> {
    let arr = v.and_then(JsonVal::as_arr).ok_or("missing counts array")?;
    let mut out = [0u128; 6];
    for (i, item) in arr.iter().take(6).enumerate() {
        out[i] = parse_u128_val(Some(item));
    }
    Ok(RankCounts::from_array(out))
}

fn parse_opt_counts(v: Option<&JsonVal>) -> Option<[Option<u128>; 6]> {
    let arr = v.and_then(JsonVal::as_arr)?;
    let mut out = [None; 6];
    for (i, item) in arr.iter().take(6).enumerate() {
        out[i] = match item {
            JsonVal::Null => None,
            _ => Some(parse_u128_val(Some(item))),
        };
    }
    Some(out)
}

fn parse_petnum_val(v: Option<&JsonVal>) -> PetNum {
    match v {
        Some(JsonVal::Num(s) | JsonVal::Str(s)) => {
            PetNum::parse_raw(s).unwrap_or_else(PetNum::zero)
        }
        _ => PetNum::zero(),
    }
}

/// Parse a non-negative decimal/scientific multiplier string into `(small_f64_opt, SciNum)`.
/// Handles `0 < m < 1` via `small_f64_opt` without clamping to zero.
fn parse_mult_str(s: &str) -> (Option<f64>, SciNum) {
    let trimmed = s.trim();
    if let Ok(f) = trimmed.parse::<f64>() {
        if f.is_finite() && f > 0.0 && f < 1e200 {
            return (Some(f), SciNum::new(f, 0));
        }
    }
    if let Ok(sci) = trimmed.parse::<SciNum>() {
        return (None, sci);
    }
    // General decimal scientific notation `[m]e[+-][e]`
    if let Some((m_s, e_s)) = trimmed.split_once(['e', 'E']) {
        if let (Ok(m), Ok(e)) = (m_s.parse::<f64>(), e_s.parse::<i128>()) {
            if m.is_finite() && m > 0.0 {
                return (None, SciNum::new(m, e));
            }
        }
    }
    (Some(0.0), SciNum::ZERO)
}

fn parse_badges(v: Option<&JsonVal>) -> Vec<(String, i64)> {
    let Some(arr) = v.and_then(JsonVal::as_arr) else {
        return Vec::new();
    };
    let mut out = Vec::with_capacity(arr.len());
    for pair in arr {
        if let Some(p) = pair.as_arr() {
            if let (Some(slug), Some(tier)) = (
                p.first().and_then(JsonVal::as_str),
                p.get(1).and_then(JsonVal::as_i64),
            ) {
                out.push((slug.to_owned(), tier));
            }
        }
    }
    out
}

fn parse_lines(v: Option<&JsonVal>) -> [u128; 2] {
    let Some(arr) = v.and_then(JsonVal::as_arr) else {
        return [0, 0];
    };
    [parse_u128_val(arr.first()), parse_u128_val(arr.get(1))]
}

fn fmt_f64_clean(v: f64) -> String {
    if !v.is_finite() {
        return "null".to_owned();
    }
    format!("{v}")
}

fn format_sci_decimal(s: SciNum) -> String {
    if s.is_zero() {
        return "0".to_owned();
    }
    if s.exp() < 15 {
        let v = s.mantissa() * 10f64.powi(s.exp() as i32);
        return format!("{v}");
    }
    format!("{:.15}e+{}", s.mantissa(), s.exp())
}

fn dispatch(req: &JsonVal, data: &mut Option<EngineData>) -> String {
    let Some(op) = req.get("op").and_then(JsonVal::as_str) else {
        return err_json("missing op");
    };
    match op {
        "init" => {
            let Some(bundle) = req.get("bundle").and_then(JsonVal::as_str) else {
                return err_json("missing bundle string");
            };
            match EngineData::from_bundle_json(bundle) {
                Ok(d) => {
                    *data = Some(d);
                    ok_raw("true")
                }
                Err(e) => err_json(&e.to_string()),
            }
        }

        // ---- Infinite number ----
        "format_readable_sci" => {
            let m = req.get("m").and_then(JsonVal::as_str).unwrap_or("0");
            let e = parse_i128_val(req.get("e"));
            ok_str(&format_readable_dec_str(m, e))
        }
        "tier1_root" => {
            let n = req.get("n").and_then(JsonVal::as_i64).unwrap_or(0).max(0) as u64;
            ok_str(&tier1_root(n))
        }
        "tier1_name" => {
            let n = req.get("n").and_then(JsonVal::as_i64).unwrap_or(0).max(0) as u64;
            ok_str(&tier1_name(n))
        }
        "tier_multiplier" => {
            let n = req.get("n").and_then(JsonVal::as_i64).unwrap_or(0).max(0) as u64;
            ok_str(&tier_multiplier(n))
        }
        "full_name_from_exp" => {
            let exp = req.get("exp").and_then(JsonVal::as_i64).unwrap_or(0).max(0) as u64;
            ok_str(&full_name_from_exponent(exp))
        }
        "floor_xp" => {
            let v = parse_petnum_val(req.get("value"));
            ok_str(&floor_xp(&v))
        }
        "ladders" => {
            let txt = req.get("text").and_then(JsonVal::as_str).unwrap_or("");
            let list = ladders(txt);
            let mut out = String::from("{\"ok\":true,\"v\":{");
            for (i, (k, steps)) in list.iter().enumerate() {
                if i > 0 {
                    out.push(',');
                }
                write_str(&mut out, k);
                out.push_str(":[");
                for (j, st) in steps.iter().enumerate() {
                    if j > 0 {
                        out.push(',');
                    }
                    write_str(&mut out, st);
                }
                out.push(']');
            }
            out.push_str("}}");
            out
        }

        // ---- Rank math ----
        "rank_score" => match parse_counts_arr(req.get("counts")) {
            Ok(c) => ok_raw(&fmt_f64_clean(rank_score(c))),
            Err(e) => err_json(e),
        },
        "readme_rank" => match parse_counts_arr(req.get("counts")) {
            Ok(c) => ok_str(readme_rank(c).as_str()),
            Err(e) => err_json(e),
        },
        "rank_needs" => {
            let Ok(c) = parse_counts_arr(req.get("counts")) else {
                return err_json("missing counts");
            };
            let idx = req.get("stat").and_then(JsonVal::as_i64).unwrap_or(0) as usize;
            let Some(&stat) = RankStat::ALL.get(idx) else {
                return err_json("invalid stat index");
            };
            let target = req.get("target").and_then(JsonVal::as_f64).unwrap_or(100.0);
            match rank_needs(c, stat, target) {
                Some(n) => ok_str(&n.to_string()),
                None => ok_raw("null"),
            }
        }
        "rank_mix" => {
            let Ok(c) = parse_counts_arr(req.get("counts")) else {
                return err_json("missing counts");
            };
            let target = req.get("target").and_then(JsonVal::as_f64).unwrap_or(100.0);
            let mix = rank_mix(c, target);
            let mut out = String::from("{\"ok\":true,\"v\":[");
            for (i, item) in mix.iter().enumerate() {
                if i > 0 {
                    out.push(',');
                }
                match item {
                    Some(n) => {
                        let _ = write!(out, "\"{n}\"");
                    }
                    None => out.push_str("null"),
                }
            }
            out.push_str("]}");
            out
        }
        "side_quest" => {
            let Ok(c) = parse_counts_arr(req.get("counts")) else {
                return err_json("missing counts");
            };
            let target = req.get("target").and_then(JsonVal::as_f64).unwrap_or(100.0);
            let alone = parse_opt_counts(req.get("alone")).unwrap_or([None; 6]);
            let pairs = side_quest(c, target, alone);
            let mut out = String::from("{\"ok\":true,\"v\":{");
            for (i, (idx, amt)) in pairs.iter().enumerate() {
                if i > 0 {
                    out.push(',');
                }
                let _ = write!(out, "\"{idx}\":\"{amt}\"");
            }
            out.push_str("}}");
            out
        }
        "rank_worth" => {
            let idx = req.get("stat").and_then(JsonVal::as_i64).unwrap_or(0) as usize;
            let Some(&stat) = RankStat::ALL.get(idx) else {
                return err_json("invalid stat index");
            };
            let count = parse_u128_val(req.get("count"));
            ok_raw(&fmt_f64_clean(rank_worth(stat, count)))
        }
        "shown_top" => {
            let score = req.get("score").and_then(JsonVal::as_f64).unwrap_or(100.0);
            let target = req.get("target").and_then(JsonVal::as_f64);
            ok_raw(&fmt_f64_clean(shown_top(score, target)))
        }
        "conquered" => {
            let grade = req
                .get("grade")
                .and_then(JsonVal::as_str)
                .and_then(Grade::from_str_opt);
            let counts = parse_opt_counts(req.get("counts")).and_then(|arr| {
                Some(RankCounts::from_array([
                    arr[0]?, arr[1]?, arr[2]?, arr[3]?, arr[4]?, arr[5]?,
                ]))
            });
            ok_raw(if conquered(grade, counts) {
                "true"
            } else {
                "false"
            })
        }
        "contribution_metrics" => {
            let Some(days_arr) = req.get("days").and_then(JsonVal::as_arr) else {
                return err_json("missing days");
            };
            let days: Vec<u64> = days_arr
                .iter()
                .map(|v| v.as_i64().unwrap_or(0).max(0) as u64)
                .collect();
            let start = req
                .get("start")
                .and_then(JsonVal::as_str)
                .and_then(CivilDate::parse_iso)
                .unwrap_or_else(|| CivilDate::from_days(18_262));
            let m = contribution_metrics_dated(&days, start);
            let heat_word = data.as_ref().map_or_else(
                || match m.heat_type {
                    HeatType::Frozen => "Frozen",
                    HeatType::Warming => "Warming up",
                    HeatType::OnFire => "On fire",
                    HeatType::Inferno => "INFERNO",
                },
                |d| d.heat_palette(m.active_30).word.as_str(),
            );
            let last_json = m.last.map_or_else(
                || "null".to_owned(),
                |d| quote(&format!("{:04}-{:02}-{:02}", d.year, d.month, d.day)),
            );
            let best_end_json = m.best_end.map_or_else(
                || "null".to_owned(),
                |d| quote(&format!("{:04}-{:02}-{:02}", d.year, d.month, d.day)),
            );
            let mut c30 = String::from("[");
            for (i, &c) in m.counts_30.iter().enumerate() {
                if i > 0 {
                    c30.push(',');
                }
                let _ = write!(c30, "{c}");
            }
            c30.push(']');
            let body = format!(
                "{{\"total\":{},\"current\":{},\"longest\":{},\"prev_longest\":{},\"best_end\":{best_end_json},\"last\":{last_json},\"record\":{},\"counts_30\":{c30},\"active_30\":{},\"sum_30\":{},\"heat_darkness_30\":{},\"heat_type\":{},\"avg_365\":{},\"span\":{},\"span_sum\":{}}}",
                m.total,
                m.current,
                m.longest,
                m.prev_longest,
                if m.record { "true" } else { "false" },
                m.active_30,
                m.sum_30,
                m.heat_darkness_30,
                quote(heat_word),
                fmt_f64_clean(m.avg_365),
                m.span,
                m.span_sum
            );
            ok_raw(&body)
        }

        // ---- Rank card SVG ----
        "render_rank_streak" => {
            let Some(ref d) = *data else {
                return err_json("engine not initialized");
            };
            let joined = req
                .get("joined")
                .and_then(JsonVal::as_str)
                .and_then(CivilDate::parse_iso)
                .unwrap_or_else(|| CivilDate::from_days(18_262));
            let today = req
                .get("today")
                .and_then(JsonVal::as_str)
                .and_then(CivilDate::parse_iso)
                .unwrap_or(joined);
            let dense: Option<Vec<u64>> = req.get("days").and_then(JsonVal::as_arr).map(|arr| {
                arr.iter()
                    .map(|v| v.as_i64().unwrap_or(0).max(0) as u64)
                    .collect()
            });
            let grade = req
                .get("grade")
                .and_then(JsonVal::as_str)
                .and_then(Grade::from_str_opt);
            let counts = parse_opt_counts(req.get("counts"));
            let svg = rank_card::render_rank_streak(
                d,
                dense.as_deref(),
                joined.min(today),
                today,
                grade,
                counts,
            );
            ok_str(&svg)
        }
        "rank_panel" => {
            let Some(ref d) = *data else {
                return err_json("engine not initialized");
            };
            let Some(grade) = req
                .get("grade")
                .and_then(JsonVal::as_str)
                .and_then(Grade::from_str_opt)
            else {
                return err_json("missing grade");
            };
            let Ok(counts) = parse_counts_arr(req.get("counts")) else {
                return err_json("missing counts");
            };
            let y = req.get("y").and_then(JsonVal::as_i64).unwrap_or(114) as i32;
            let mut body = Vec::new();
            let (next_y, note) = rank_card::rank_panel(d, &mut body, y, grade, counts);
            let mut out = String::from("{\"ok\":true,\"v\":{\"body\":[");
            for (i, line) in body.iter().enumerate() {
                if i > 0 {
                    out.push(',');
                }
                write_str(&mut out, line);
            }
            let _ = write!(out, "],\"y\":{next_y},\"note\":");
            write_str(&mut out, &note);
            out.push_str("}}");
            out
        }
        "rank_stat_ratios" => {
            let counts = parse_opt_counts(req.get("counts"));
            let summit = req
                .get("summit")
                .and_then(JsonVal::as_bool)
                .unwrap_or(false);
            let ratios = rank_card::rank_stat_ratios(counts, summit);
            let mut out = String::from("{\"ok\":true,\"v\":[");
            for (i, r) in ratios.iter().enumerate() {
                if i > 0 {
                    out.push(',');
                }
                match r {
                    Some(v) => out.push_str(&fmt_f64_clean(*v)),
                    None => out.push_str("null"),
                }
            }
            out.push_str("]}");
            out
        }
        "rank_stat_crystal" => {
            let counts = parse_opt_counts(req.get("counts"));
            let levels_arr = req.get("levels").and_then(JsonVal::as_arr);
            let lv = |i: usize| {
                levels_arr
                    .and_then(|a| a.get(i))
                    .and_then(JsonVal::as_str)
                    .unwrap_or("#fff")
                    .to_owned()
            };
            let levels = [lv(0), lv(1), lv(2), lv(3)];
            let aura = req.get("aura").and_then(JsonVal::as_str).unwrap_or("#fff");
            let tier_level = req
                .get("tier_level")
                .and_then(JsonVal::as_i64)
                .unwrap_or(0)
                .clamp(0, 5) as u8;
            let summit = req
                .get("summit")
                .and_then(JsonVal::as_bool)
                .unwrap_or(false);
            let svg = rank_card::rank_stat_crystal(counts, &levels, aura, tier_level, summit);
            ok_str(&svg)
        }
        "streak_status" => {
            let Some(ref d) = *data else {
                return err_json("engine not initialized");
            };
            let current = req
                .get("current")
                .and_then(JsonVal::as_i64)
                .unwrap_or(0)
                .max(0) as u32;
            let longest = req
                .get("longest")
                .and_then(JsonVal::as_i64)
                .unwrap_or(0)
                .max(0) as u32;
            let record = req
                .get("record")
                .and_then(JsonVal::as_bool)
                .unwrap_or(false);
            let quiet = req
                .get("quiet")
                .and_then(JsonVal::as_i64)
                .map(|q| q.max(0) as u32);
            ok_str(&rank_card::streak_status(
                d, current, longest, record, quiet,
            ))
        }

        // ---- Pet economy & stages ----
        "pet_level" => {
            let xp = parse_petnum_val(req.get("xp"));
            ok_str(&level_pet(&xp).to_raw_str())
        }
        "pet_cycle_of" => {
            let lv = parse_petnum_val(req.get("lv"));
            ok_raw(&cycle_of(lv.to_scinum()).to_string())
        }
        "pet_stage_cycle" => {
            let Some(ref d) = *data else {
                return err_json("engine not initialized");
            };
            let lv = parse_petnum_val(req.get("lv"));
            let (c, idx) = stage_cycle_exact(d, &lv);
            ok_raw(&format!("[{c},{idx}]"))
        }
        "pet_stage_progress" => {
            let Some(ref d) = *data else {
                return err_json("engine not initialized");
            };
            let lv = parse_petnum_val(req.get("lv"));
            ok_raw(&fmt_f64_clean(stage_progress(d, &lv)))
        }
        "pet_cycle_badge" => {
            let lv = parse_petnum_val(req.get("lv"));
            ok_str(&cycle_badge(lv.to_scinum()))
        }
        "pet_hunger" => {
            let last_fed = req.get("last_fed").and_then(JsonVal::as_f64);
            let now = req.get("now").and_then(JsonVal::as_f64).unwrap_or(0.0);
            match hunger(last_fed, now) {
                Some(t) => ok_raw(&t.to_string()),
                None => ok_raw("null"),
            }
        }
        "pet_rank_multiplier" => {
            let score = req.get("score").and_then(JsonVal::as_f64).unwrap_or(100.0);
            let top = if score.is_finite() {
                score.clamp(1e-300, 100.0)
            } else {
                100.0
            };
            let direct = (100.0 / top).powi(8);
            if direct.is_finite() && direct < 1e200 {
                ok_str(&format!("{direct}"))
            } else {
                ok_str(&format_sci_decimal(rank_multiplier_sci(score)))
            }
        }
        "pet_stats_multiplier" => {
            let Ok(c) = parse_counts_arr(req.get("counts")) else {
                return err_json("missing counts");
            };
            ok_raw(&fmt_f64_clean(stats_multiplier(c)))
        }
        "pet_multiplier" => {
            let score = req.get("score").and_then(JsonVal::as_f64).unwrap_or(100.0);
            let Ok(c) = parse_counts_arr(req.get("counts")) else {
                return err_json("missing counts");
            };
            ok_str(&format_sci_decimal(multiplier_sci(score, c)))
        }
        "pet_badges_bonus_num" => {
            let badges = parse_badges(req.get("badges"));
            let refs: Vec<(&str, i64)> = badges.iter().map(|(k, v)| (k.as_str(), *v)).collect();
            ok_raw(&badges_bonus_num(&refs).to_string())
        }
        "pet_lines_bonus_num" => {
            let [a, r] = parse_lines(req.get("lines"));
            ok_str(&lines_bonus_num(a, r).to_string())
        }
        "pet_level_bonus" => {
            let Some(ref d) = *data else {
                return err_json("engine not initialized");
            };
            let lv = parse_petnum_val(req.get("lv"));
            ok_str(&level_bonus_pet(d, &lv).to_raw_str())
        }
        "pet_bonus_text" => {
            let Some(ref d) = *data else {
                return err_json("engine not initialized");
            };
            let lv = parse_petnum_val(req.get("lv"));
            ok_str(&bonus_text(d, &lv))
        }
        "pet_decay_pair" => {
            let dec = req.get("decay").and_then(JsonVal::as_i64).unwrap_or(0);
            let (n, d) = decay_multiplier_pair(dec);
            ok_raw(&format!("[\"{n}\",\"{d}\"]"))
        }
        "pet_decay_text" => {
            let dec = req.get("decay").and_then(JsonVal::as_i64).unwrap_or(0);
            ok_str(&decay_text(dec))
        }
        "pet_contrib_boost_bonus" => {
            let Some(m) = req.get("metrics") else {
                return err_json("missing metrics");
            };
            let heat_raw = m
                .get("heat_type")
                .and_then(JsonVal::as_str)
                .unwrap_or("")
                .to_ascii_lowercase();
            let heat_type = if heat_raw == "inferno" {
                HeatType::Inferno
            } else if heat_raw == "on fire" {
                HeatType::OnFire
            } else if heat_raw.contains("warm") {
                HeatType::Warming
            } else {
                HeatType::Frozen
            };
            let cm = ContributionMetrics {
                total: 0,
                current: m
                    .get("current")
                    .and_then(JsonVal::as_i64)
                    .unwrap_or(0)
                    .max(0) as u32,
                longest: m
                    .get("longest")
                    .and_then(JsonVal::as_i64)
                    .unwrap_or(0)
                    .max(0) as u32,
                prev_longest: m
                    .get("prev_longest")
                    .and_then(JsonVal::as_i64)
                    .unwrap_or(0)
                    .max(0) as u32,
                best_end: None,
                last: None,
                record: m.get("record").and_then(JsonVal::as_bool).unwrap_or(false),
                counts_30: [0; 30],
                active_30: m
                    .get("active_30")
                    .and_then(JsonVal::as_i64)
                    .unwrap_or(0)
                    .max(0) as u32,
                sum_30: parse_u128_val(m.get("sum_30")),
                heat_darkness_30: m
                    .get("heat_darkness_30")
                    .and_then(JsonVal::as_i64)
                    .unwrap_or(0)
                    .max(0) as u32,
                heat_type,
                avg_365: m.get("avg_365").and_then(JsonVal::as_f64).unwrap_or(0.0),
                span: 1,
                span_sum: 0,
            };
            ok_raw(&contrib_boost_bonus(&cm).to_string())
        }
        "pet_gain_parts" => {
            let Some(ref d) = *data else {
                return err_json("engine not initialized");
            };
            let base = parse_u128_val(req.get("base"));
            let mult_s = req.get("mult").and_then(JsonVal::as_str).unwrap_or("1");
            let (small_f, mult_sci) = parse_mult_str(mult_s);
            let lv = parse_petnum_val(req.get("lv"));
            let dec = req.get("decay").and_then(JsonVal::as_i64).unwrap_or(0);
            let lines = parse_lines(req.get("lines"));
            let badges = parse_badges(req.get("badges"));
            let refs: Vec<(&str, i64)> = badges.iter().map(|(k, v)| (k.as_str(), *v)).collect();
            let scale_div = req
                .get("scale_div")
                .and_then(JsonVal::as_i64)
                .unwrap_or(1)
                .max(1) as u64;
            let (raw, raw_no_lv, gained) = if let Some(f) = small_f {
                if f <= 0.0 {
                    let z = PetNum::zero();
                    (z.clone(), z.clone(), z)
                } else if f < 1.0 {
                    // Preserve fractional mult < 1 (`int(base * f)`) cleanly
                    let bm = ((base as f64) * f).floor().max(0.0) as u128;
                    if bm == 0 {
                        let z = PetNum::zero();
                        let g = if dec.min(DECAY_MAX) == DECAY_MAX || base == 0 {
                            PetNum::zero()
                        } else {
                            PetNum::from_u128(1)
                        };
                        (z.clone(), z, g)
                    } else {
                        gain_exact_or_damped_parts(
                            d,
                            bm,
                            SciNum::from_u128(1),
                            &lv,
                            dec,
                            lines,
                            &refs,
                            scale_div,
                        )
                    }
                } else {
                    gain_exact_or_damped_parts(d, base, mult_sci, &lv, dec, lines, &refs, scale_div)
                }
            } else {
                gain_exact_or_damped_parts(d, base, mult_sci, &lv, dec, lines, &refs, scale_div)
            };
            format!(
                "{{\"ok\":true,\"raw\":{},\"raw_no_lv\":{},\"gain\":{}}}",
                quote(&raw.to_raw_str()),
                quote(&raw_no_lv.to_raw_str()),
                quote(&gained.to_raw_str())
            )
        }
        "pet_pure_gain" => {
            let base = parse_u128_val(req.get("base"));
            let mult_s = req.get("mult").and_then(JsonVal::as_str).unwrap_or("1");
            let dec = req.get("decay").and_then(JsonVal::as_i64).unwrap_or(0);
            if dec.min(DECAY_MAX) == DECAY_MAX || base == 0 {
                return ok_str("0");
            }
            let (small_f, mult_sci) = parse_mult_str(mult_s);
            let out = if let Some(f) = small_f {
                if f <= 0.0 {
                    PetNum::zero()
                } else if f < 1.0 {
                    let v = ((base as f64) * f).floor().max(1.0) as u128;
                    PetNum::from_u128(v)
                } else if base <= u128::from(u64::MAX) {
                    pure_gain_pet(base as u64, mult_sci, dec)
                } else {
                    PetNum::from_scinum(mult_sci * SciNum::from_u128(base))
                }
            } else if base <= u128::from(u64::MAX) {
                pure_gain_pet(base as u64, mult_sci, dec)
            } else {
                PetNum::from_scinum(mult_sci * SciNum::from_u128(base))
            };
            ok_str(&out.to_raw_str())
        }
        "pet_total_multiplier_text" => {
            let Some(ref d) = *data else {
                return err_json("engine not initialized");
            };
            let score = req.get("score").and_then(JsonVal::as_f64).unwrap_or(100.0);
            let Ok(c) = parse_counts_arr(req.get("counts")) else {
                return err_json("missing counts");
            };
            let lv = parse_petnum_val(req.get("lv"));
            let dec = req.get("decay").and_then(JsonVal::as_i64).unwrap_or(0);
            let lines = parse_lines(req.get("lines"));
            let badges = parse_badges(req.get("badges"));
            let refs: Vec<(&str, i64)> = badges.iter().map(|(k, v)| (k.as_str(), *v)).collect();
            ok_str(&total_multiplier_text(d, score, c, &lv, dec, lines, &refs))
        }
        "pet_times" => {
            let mult_s = req.get("mult").and_then(JsonVal::as_str).unwrap_or("1");
            let (small_f, mult_sci) = parse_mult_str(mult_s);
            let txt = match small_f {
                Some(f) if f < 1.0 => format!("×{f:.1}"),
                Some(f) => times(f),
                None => times_sci(mult_sci),
            };
            ok_str(&txt)
        }
        "pet_streak_days_text" => {
            let days = req
                .get("days")
                .and_then(JsonVal::as_i64)
                .unwrap_or(0)
                .max(0) as u64;
            ok_str(&streak_days_text(days))
        }
        "pet_crit_style" => {
            let mult = req
                .get("mult")
                .and_then(JsonVal::as_i64)
                .unwrap_or(1)
                .max(0) as u64;
            ok_str(crit_style(mult))
        }

        // ---- Pet card SVG ----
        "render_pet_card" => {
            let Some(ref d) = *data else {
                return err_json("engine not initialized");
            };
            let raw_state = req.get("state_json").and_then(JsonVal::as_str);
            let state = preview::hydrate_pet_state(raw_state);
            let now = req.get("now").and_then(JsonVal::as_f64).unwrap_or(0.0);
            let payout_decay = req.get("payout_decay").and_then(JsonVal::as_i64);
            let payout_streak = req
                .get("payout_streak")
                .and_then(JsonVal::as_i64)
                .map(|s| s.max(0) as u64);
            ok_str(&pet_card::render(
                d,
                &state,
                now,
                payout_decay,
                payout_streak,
            ))
        }
        "pet_portrait" => {
            let Some(ref d) = *data else {
                return err_json("engine not initialized");
            };
            let name = req.get("name").and_then(JsonVal::as_str).unwrap_or("");
            let idx = d.stages.iter().position(|s| s.name == name).unwrap_or(0);
            let parts = pet_card::portrait(d, idx);
            let mut out = String::from("{\"ok\":true,\"v\":[");
            for (i, p) in parts.iter().enumerate() {
                if i > 0 {
                    out.push(',');
                }
                write_str(&mut out, p);
            }
            out.push_str("]}");
            out
        }
        "pet_icon" => {
            let Some(ref d) = *data else {
                return err_json("engine not initialized");
            };
            let name = req.get("name").and_then(JsonVal::as_str).unwrap_or("");
            let icon = d
                .stages
                .iter()
                .find(|s| s.name == name)
                .and_then(|s| s.icon.as_deref())
                .filter(|ic| ic.starts_with("data:"));
            match icon {
                Some(uri) => ok_str(uri),
                None => ok_raw("null"),
            }
        }
        "pet_visit_date" => {
            let when = req
                .get("when")
                .and_then(JsonVal::as_f64)
                .unwrap_or(f64::NAN);
            ok_str(&visit_date(when))
        }
        "pet_lines_ratio_class" => {
            let [a, r] = parse_lines(req.get("lines"));
            ok_str(pet_card::lines_ratio_class(a, r))
        }
        "pet_style" => ok_str(pet_card::PET_STYLE),
        "pet_bar_pct_ink" => {
            let samples_arr = req.get("samples").and_then(JsonVal::as_arr);
            let mut samples = Vec::new();
            if let Some(arr) = samples_arr {
                for rgb in arr {
                    if let Some(t) = rgb.as_arr() {
                        if t.len() == 3 {
                            samples.push([
                                t[0].as_i64().unwrap_or(0).clamp(0, 255) as u8,
                                t[1].as_i64().unwrap_or(0).clamp(0, 255) as u8,
                                t[2].as_i64().unwrap_or(0).clamp(0, 255) as u8,
                            ]);
                        }
                    }
                }
            }
            let glow = req.get("glow").and_then(JsonVal::as_f64).unwrap_or(1.0);
            let track = req
                .get("track")
                .and_then(JsonVal::as_str)
                .unwrap_or("#eef2f6");
            let (ink, halo) = pet_card::bar_pct_ink(&samples, glow, track);
            ok_raw(&format!("[{},{}]", quote(ink), quote(halo)))
        }
        "pet_wcag_contrast" => {
            let parse_rgb = |v: Option<&JsonVal>| -> [u8; 3] {
                let Some(t) = v.and_then(JsonVal::as_arr) else {
                    return [0, 0, 0];
                };
                [
                    t.first()
                        .and_then(JsonVal::as_i64)
                        .unwrap_or(0)
                        .clamp(0, 255) as u8,
                    t.get(1)
                        .and_then(JsonVal::as_i64)
                        .unwrap_or(0)
                        .clamp(0, 255) as u8,
                    t.get(2)
                        .and_then(JsonVal::as_i64)
                        .unwrap_or(0)
                        .clamp(0, 255) as u8,
                ]
            };
            let a = parse_rgb(req.get("a"));
            let b = parse_rgb(req.get("b"));
            ok_raw(&fmt_f64_clean(pet_card::wcag_contrast(a, b)))
        }

        // ---- Full browser preview ----
        "preview" => {
            let Some(ref d) = *data else {
                return err_json("engine not initialized");
            };
            let raw = req.get("payload").and_then(JsonVal::as_str).unwrap_or("");
            let now = req.get("now").and_then(JsonVal::as_f64).unwrap_or(0.0);
            let seed = parse_u128_val(req.get("rng_seed")) as u64;
            match preview::preview_json(d, raw, now, seed) {
                Ok(out) => ok_str(&out),
                Err(e) => err_json(&e.to_string()),
            }
        }

        _ => err_json("unknown op"),
    }
}

/// Run the blocking NDJSON RPC loop over stdin/stdout until EOF.
pub fn serve() {
    let stdin = io::stdin();
    let stdout = io::stdout();
    let mut reader = stdin.lock();
    let mut writer = BufWriter::new(stdout.lock());
    let mut data: Option<EngineData> = None;
    let mut line = String::new();

    loop {
        line.clear();
        match reader.read_line(&mut line) {
            Ok(0) | Err(_) => break,
            Ok(_) => {
                let trimmed = line.trim();
                if trimmed.is_empty() {
                    continue;
                }
                let resp = match json::parse(trimmed) {
                    Ok(req) => dispatch(&req, &mut data),
                    Err(e) => err_json(&e.to_string()),
                };
                if writeln!(writer, "{resp}").is_err() || writer.flush().is_err() {
                    break;
                }
            }
        }
    }
}
