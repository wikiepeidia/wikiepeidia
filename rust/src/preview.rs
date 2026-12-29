//! Browser preview orchestrator mirroring `site/preview.py`.
//!
//! Accepts the exact JSON payload produced by `site/app.js` and returns the exact JSON payload
//! consumed by `site/app.js` (rank SVG card, pet SVG card, XP payout breakdown, notes, ladders,
//! and Conqueror giant scale names).

use std::collections::BTreeMap;
use std::error::Error;
use std::fmt::{self, Write as _};

use crate::bignum::PetNum;
use crate::data::EngineData;
use crate::date::CivilDate;
use crate::infinite_number::{
    comma_u128, floor_xp, format_petnum, format_readable_i128, giants, ladders,
};
use crate::json::{self, write_str, JsonVal, ParseJsonError};

/// Error returned when a browser/RPC preview request fails validation or JSON parsing.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum PreviewError {
    /// Input payload was not valid JSON.
    Json(ParseJsonError),
    /// A required request field (`login`, `created_at`, `today`, `counts`) was missing.
    MissingField(&'static str),
    /// An ISO date field (`created_at` or `today`) was malformed.
    InvalidDate(&'static str),
}

impl fmt::Display for PreviewError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Json(err) => write!(f, "bad preview json: {err}"),
            Self::MissingField(field) => write!(f, "missing {field}"),
            Self::InvalidDate(field) => write!(f, "invalid {field} date"),
        }
    }
}

impl Error for PreviewError {
    fn source(&self) -> Option<&(dyn Error + 'static)> {
        match self {
            Self::Json(err) => Some(err),
            Self::MissingField(_) | Self::InvalidDate(_) => None,
        }
    }
}

impl From<ParseJsonError> for PreviewError {
    fn from(err: ParseJsonError) -> Self {
        Self::Json(err)
    }
}
use crate::pet::{
    badges_bonus_text, bonus_text, decay_text, gain_exact_or_damped, is_damped_gain_approx,
    level_pet, lines_bonus_text, multiplier_sci, pure_gain_pet, rank_multiplier_sci,
    stats_multiplier, times, times_sci, total_multiplier_text, DecayState, PetState, Rng, VisitRow,
    DECAY_MAX,
};
use crate::pet_card;
use crate::rank::{conquered, rank_score, readme_rank, Grade, RankCounts};
use crate::rank_card;

const FOODS: [&str; 18] = [
    "🍖", "🍕", "🍪", "🍜", "🧁", "🍗", "🥩", "🍔", "🍎", "🍩", "🍣", "🥐", "🧀", "🍉", "🍓", "🥞",
    "🍙", "🌮",
];
const VISIT_FEED: (u64, u64) = (5, 15);
const VISIT_PLAY: (u64, u64) = (1, 9);
const CODE_ROLL_LO: u64 = 1;
const CODE_ROLL_HI: u64 = 3;
const RECENT_LIMIT: usize = 10;

fn parse_petnum(v: Option<&JsonVal>, allow_zero: bool) -> Option<PetNum> {
    let val = v?;
    let parsed = match val {
        JsonVal::Num(s) | JsonVal::Str(s) => PetNum::parse_raw(s)?,
        _ => return None,
    };
    if !allow_zero && parsed.is_zero() {
        None
    } else {
        Some(parsed)
    }
}

fn clean_u128(v: Option<&JsonVal>) -> u128 {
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

fn clean_crit(v: Option<&JsonVal>) -> u64 {
    let n = v.and_then(JsonVal::as_i64).unwrap_or(1);
    if n > 1 {
        n as u64
    } else {
        1
    }
}

fn parse_visit_row(v: &JsonVal) -> Option<VisitRow> {
    let arr = v.as_arr()?;
    if arr.len() < 2 {
        return None;
    }
    let login = arr[0].as_str()?.to_owned();
    let action = arr[1].as_str().unwrap_or("feed").to_owned();
    let when = arr
        .get(2)
        .and_then(JsonVal::as_f64)
        .filter(|f| f.is_finite());
    let grade = arr
        .get(3)
        .and_then(JsonVal::as_str)
        .and_then(Grade::from_str_opt);
    let xp = arr.get(4).and_then(|x| parse_petnum(Some(x), true));
    let treat = arr
        .get(5)
        .and_then(JsonVal::as_str)
        .unwrap_or("")
        .to_owned();
    let crit = clean_crit(arr.get(6));
    let pure_xp = arr.get(7).and_then(|x| parse_petnum(Some(x), true));
    Some(VisitRow {
        login,
        action,
        when,
        grade,
        xp,
        treat,
        crit,
        pure_xp,
    })
}

/// Parse raw `pet.json` text into a normalized [`PetState`].
#[must_use]
pub fn hydrate_pet_state(raw_pet: Option<&str>) -> PetState {
    let mut state = PetState::default();
    let Some(raw) = raw_pet.filter(|s| !s.trim().is_empty()) else {
        return state;
    };
    let Ok(val) = json::parse(raw) else {
        return state;
    };
    if val.as_obj().is_none() {
        return state;
    }

    state.xp = parse_petnum(val.get("xp"), true).unwrap_or_else(PetNum::zero);
    state.feeds = clean_u128(val.get("feeds"));
    state.plays = clean_u128(val.get("plays"));
    state.last_fed = val
        .get("last_fed")
        .and_then(JsonVal::as_f64)
        .filter(|f| f.is_finite());

    if let Some(arr) = val.get("recent").and_then(JsonVal::as_arr) {
        state.recent = arr.iter().filter_map(parse_visit_row).collect();
    }
    if let Some(arr) = val.get("top").and_then(JsonVal::as_arr) {
        state.top = Some(arr.iter().filter_map(parse_visit_row).collect());
    }

    let decay = val
        .get("decay")
        .and_then(JsonVal::as_i64)
        .unwrap_or(0)
        .min(DECAY_MAX);
    let active_day = val.get("active_day").and_then(JsonVal::as_i64);
    let has_streak_key = val.get("streak").is_some();
    let mut streak = val
        .get("streak")
        .and_then(JsonVal::as_i64)
        .unwrap_or(0)
        .max(0) as u64;
    if !has_streak_key && decay < 0 && active_day.is_some() {
        streak = 1;
    }
    let day_bonus = val.get("day_bonus").and_then(JsonVal::as_i64);
    state.decay_state = DecayState {
        decay,
        streak,
        active_day,
        day_bonus,
    };

    if let Some(arr) = val.get("lines").and_then(JsonVal::as_arr) {
        if arr.len() == 2 {
            state.lines = [clean_u128(arr.first()), clean_u128(arr.get(1))];
        }
    }

    if let Some(entries) = val.get("badges").and_then(JsonVal::as_obj) {
        let mut dedup: std::collections::BTreeMap<String, i64> = std::collections::BTreeMap::new();
        for (raw_slug, raw_tier) in entries {
            let slug = raw_slug.trim().to_ascii_lowercase();
            if slug.is_empty() {
                continue;
            }
            if let Some(t) = raw_tier.as_i64() {
                if t >= 1 {
                    let clamped = t.min(100);
                    dedup
                        .entry(slug)
                        .and_modify(|prev| *prev = (*prev).max(clamped))
                        .or_insert(clamped);
                }
            }
        }
        state.badges = dedup.into_iter().collect();
    }

    state.owner = val
        .get("owner")
        .and_then(JsonVal::as_str)
        .filter(|s| !s.is_empty())
        .map(ToOwned::to_owned);
    state.rank = val
        .get("rank")
        .and_then(JsonVal::as_str)
        .and_then(Grade::from_str_opt);
    state.score = val
        .get("score")
        .and_then(JsonVal::as_f64)
        .filter(|f| f.is_finite())
        .unwrap_or(100.0);

    if let Some(arr) = val.get("seen").and_then(JsonVal::as_arr) {
        let mut seen = [0u128; 6];
        for (i, item) in arr.iter().take(6).enumerate() {
            seen[i] = clean_u128(Some(item));
        }
        state.seen = RankCounts::from_array(seen);
    }

    state.xp_approx = !state.xp.is_zero()
        && val
            .get("xp_approx")
            .and_then(JsonVal::as_bool)
            .unwrap_or(false);

    state
}

fn is_fallback_snack(row: &VisitRow) -> bool {
    row.action == "code" && !row.treat.is_empty() && row.treat != "🍝"
}

fn top_eligible(row: &VisitRow) -> bool {
    let xp_pos = row.xp.as_ref().is_some_and(|v| !v.is_zero());
    let pure_pos = row.pure_xp.as_ref().is_some_and(|v| !v.is_zero());
    xp_pos && pure_pos && !is_fallback_snack(row)
}

fn sort_top(rows: &mut Vec<VisitRow>) {
    let zero = PetNum::zero();
    rows.sort_by(|a, b| {
        let pa = a.pure_xp.as_ref().unwrap_or(&zero);
        let pb = b.pure_xp.as_ref().unwrap_or(&zero);
        let xa = a.xp.as_ref().unwrap_or(&zero);
        let xb = b.xp.as_ref().unwrap_or(&zero);
        let wa = a.when.unwrap_or(f64::INFINITY);
        let wb = b.when.unwrap_or(f64::INFINITY);
        pb.cmp(pa)
            .then_with(|| xb.cmp(xa))
            .then_with(|| wa.total_cmp(&wb))
    });
    rows.truncate(RECENT_LIMIT);
}

fn apply_preview_feed(
    data: &EngineData,
    state: &mut PetState,
    login: &str,
    now: f64,
    grade: Grade,
    score: f64,
    counts: RankCounts,
    rng: &mut Rng,
) {
    let is_owner = state
        .owner
        .as_deref()
        .is_some_and(|o| o.eq_ignore_ascii_case(login));
    let mult = multiplier_sci(score, counts);
    let base = rng.range_u64(VISIT_FEED.0, VISIT_FEED.1);
    let treat = FOODS[rng.range_u64(0, (FOODS.len() - 1) as u64) as usize].to_owned();
    let before_lv = level_pet(&state.xp);
    let today = (now.floor() as i64).div_euclid(86_400);
    let (decay_before, _) = state.decay_state.record_activity(today, 0);

    let (raw_gain, gained, pure_xp) = if is_owner {
        let g = if decay_before == DECAY_MAX || base == 0 {
            PetNum::zero()
        } else {
            PetNum::from_u128(u128::from(base))
        };
        (g.clone(), g.clone(), g)
    } else {
        let badge_refs: Vec<(&str, i64)> =
            state.badges.iter().map(|(k, v)| (k.as_str(), *v)).collect();
        let (raw, g) = gain_exact_or_damped(
            data,
            base,
            mult,
            &before_lv,
            decay_before,
            state.lines,
            &badge_refs,
        );
        let p = pure_gain_pet(base, mult, decay_before);
        (raw, g, p)
    };

    state.xp = state.xp.add_num(&gained);
    let after_lv = level_pet(&state.xp);
    if !is_owner && is_damped_gain_approx(&raw_gain, &gained, &after_lv) {
        state.xp_approx = true;
    }
    state.feeds = state.feeds.saturating_add(1);
    state.last_fed = Some(now);

    let entry = VisitRow {
        login: login.to_owned(),
        action: "feed".to_owned(),
        when: Some(now),
        grade: Some(grade),
        xp: Some(gained),
        treat,
        crit: 1,
        pure_xp: Some(pure_xp),
    };

    let mut seeded_top: Vec<VisitRow> = match &state.top {
        Some(list) => list.iter().filter(|r| top_eligible(r)).cloned().collect(),
        None => state
            .recent
            .iter()
            .filter(|r| top_eligible(r))
            .cloned()
            .collect(),
    };
    if top_eligible(&entry) {
        seeded_top.push(entry.clone());
    }
    sort_top(&mut seeded_top);
    state.top = Some(seeded_top);

    state.recent.insert(0, entry);
    state.recent.truncate(RECENT_LIMIT);
}

struct BoardPayload {
    rank: Option<String>,
    tier: Option<String>,
    multiplier: String,
    total_multiplier: String,
    damped: bool,
    rank_part: String,
    stats_part: String,
    level_bonus: String,
    decay: String,
    lines_bonus: String,
    badges_bonus: String,
    counts: [Option<String>; 6],
    feed: String,
    play: String,
    code: String,
}

fn build_board_known(
    data: &EngineData,
    grade: Grade,
    score: f64,
    counts: RankCounts,
    xp: &PetNum,
    decay_pct: i64,
    lines: [u128; 2],
    badges: &[(&str, i64)],
    owner_visit: bool,
) -> BoardPayload {
    let mult = multiplier_sci(score, counts);
    let lv = level_pet(xp);
    let dec = decay_pct.min(DECAY_MAX);
    let is_conq = conquered(Some(grade), Some(counts));

    let (feed, play, code, damped) = if owner_visit {
        let dormant = dec == DECAY_MAX;
        let feed_s = if dormant {
            "+0 to +0 XP".to_owned()
        } else {
            format!(
                "+{} to +{} XP",
                format_readable_i128(i128::from(VISIT_FEED.0), 1_000_000),
                format_readable_i128(i128::from(VISIT_FEED.1), 1_000_000)
            )
        };
        let play_s = if dormant {
            "+0 to +0 XP".to_owned()
        } else {
            format!(
                "+{} to +{} XP",
                format_readable_i128(i128::from(VISIT_PLAY.0), 1_000_000),
                format_readable_i128(i128::from(VISIT_PLAY.1), 1_000_000)
            )
        };
        let code_v = if dormant {
            0
        } else {
            1000 * i128::from(CODE_ROLL_HI)
        };
        let code_s = format!(
            "Up to +{} XP / 1K lines",
            format_readable_i128(code_v, 1_000_000)
        );
        (feed_s, play_s, code_s, false)
    } else {
        let (_, f_lo) = gain_exact_or_damped(data, VISIT_FEED.0, mult, &lv, dec, lines, badges);
        let (f_hi_raw, f_hi) =
            gain_exact_or_damped(data, VISIT_FEED.1, mult, &lv, dec, lines, badges);
        let (_, p_lo) = gain_exact_or_damped(data, VISIT_PLAY.0, mult, &lv, dec, lines, badges);
        let (p_hi_raw, p_hi) =
            gain_exact_or_damped(data, VISIT_PLAY.1, mult, &lv, dec, lines, badges);
        let (c_hi_raw, c_hi) =
            gain_exact_or_damped(data, 1000 * CODE_ROLL_HI, mult, &lv, dec, lines, badges);

        let feed_s = format!(
            "+{} to +{} XP",
            format_petnum(&f_lo, 1_000_000),
            format_petnum(&f_hi, 1_000_000)
        );
        let play_s = format!(
            "+{} to +{} XP",
            format_petnum(&p_lo, 1_000_000),
            format_petnum(&p_hi, 1_000_000)
        );
        let suffix = if c_hi.is_zero() {
            ""
        } else {
            " (before crits)"
        };
        let code_s = format!(
            "Up to +{} XP / 1K lines{suffix}",
            format_petnum(&c_hi, 1_000_000)
        );
        let is_damped = f_hi_raw != f_hi || p_hi_raw != p_hi || c_hi_raw != c_hi;
        (feed_s, play_s, code_s, is_damped)
    };

    let arr = counts.as_array();
    BoardPayload {
        rank: Some(grade.as_str().to_owned()),
        tier: Some(data.tier_name(Some(grade), is_conq).to_owned()),
        multiplier: times_sci(mult),
        total_multiplier: total_multiplier_text(data, score, counts, &lv, dec, lines, badges),
        damped,
        rank_part: times_sci(rank_multiplier_sci(score)),
        stats_part: times(stats_multiplier(counts)),
        level_bonus: bonus_text(data, &lv),
        decay: decay_text(dec),
        lines_bonus: lines_bonus_text(lines[0], lines[1]),
        badges_bonus: badges_bonus_text(badges),
        counts: arr.map(|c| Some(comma_u128(c))),
        feed,
        play,
        code,
    }
}

fn build_board_unknown(
    data: &EngineData,
    raw_counts: [Option<u128>; 6],
    xp: &PetNum,
    decay_pct: i64,
    lines: [u128; 2],
    badges: &[(&str, i64)],
) -> BoardPayload {
    let known = RankCounts::from_array(raw_counts.map(|c| c.unwrap_or(0)));
    let known_score = rank_score(known);
    let known_grade = readme_rank(known);
    let known_mult = multiplier_sci(known_score, known);
    let lv = level_pet(xp);
    let dec = decay_pct.min(DECAY_MAX);
    let least = build_board_known(
        data,
        known_grade,
        known_score,
        known,
        xp,
        dec,
        lines,
        badges,
        false,
    );

    let (f_lo_raw, f_lo) =
        gain_exact_or_damped(data, VISIT_FEED.0, known_mult, &lv, dec, lines, badges);
    let (f_hi_raw, f_hi) =
        gain_exact_or_damped(data, VISIT_FEED.1, known_mult, &lv, dec, lines, badges);
    let (p_lo_raw, p_lo) =
        gain_exact_or_damped(data, VISIT_PLAY.0, known_mult, &lv, dec, lines, badges);
    let (p_hi_raw, p_hi) =
        gain_exact_or_damped(data, VISIT_PLAY.1, known_mult, &lv, dec, lines, badges);
    let (c_lo_raw, c_lo) = gain_exact_or_damped(
        data,
        1000 * CODE_ROLL_LO,
        known_mult,
        &lv,
        dec,
        lines,
        badges,
    );

    let damped = f_lo_raw != f_lo
        || f_hi_raw != f_hi
        || p_lo_raw != p_lo
        || p_hi_raw != p_hi
        || c_lo_raw != c_lo;

    BoardPayload {
        rank: None,
        tier: None,
        multiplier: format!("at least {}", least.multiplier),
        total_multiplier: format!("at least {}", least.total_multiplier),
        damped,
        rank_part: format!("at least {}", least.rank_part),
        stats_part: format!("at least {}", least.stats_part),
        level_bonus: least.level_bonus,
        decay: least.decay,
        lines_bonus: least.lines_bonus,
        badges_bonus: least.badges_bonus,
        counts: raw_counts.map(|c| c.map(comma_u128)),
        feed: format!("at least +{} to +{} XP", floor_xp(&f_lo), floor_xp(&f_hi)),
        play: format!("at least +{} to +{} XP", floor_xp(&p_lo), floor_xp(&p_hi)),
        code: format!("at least +{} XP / 1K lines", floor_xp(&c_lo)),
    }
}

/// Execute a full browser preview request (exact JSON contract of `site/preview.py::preview`).
///
/// # Errors
/// Returns [`PreviewError`] if `raw` is invalid JSON, omits required fields, or carries
/// invalid ISO dates.
pub fn preview_json(
    data: &EngineData,
    raw: &str,
    now_secs: f64,
    rng_seed: u64,
) -> Result<String, PreviewError> {
    let req = json::parse(raw)?;
    let login = req
        .get("login")
        .and_then(JsonVal::as_str)
        .ok_or(PreviewError::MissingField("login"))?;
    let created_str = req
        .get("created_at")
        .and_then(JsonVal::as_str)
        .ok_or(PreviewError::MissingField("created_at"))?;
    let today_str = req
        .get("today")
        .and_then(JsonVal::as_str)
        .ok_or(PreviewError::MissingField("today"))?;
    let joined =
        CivilDate::parse_iso(created_str).ok_or(PreviewError::InvalidDate("created_at"))?;
    let today = CivilDate::parse_iso(today_str).ok_or(PreviewError::InvalidDate("today"))?;

    let mut counts: [Option<u128>; 6] = [None; 6];
    let counts_arr = req
        .get("counts")
        .and_then(JsonVal::as_arr)
        .ok_or(PreviewError::MissingField("counts"))?;
    for (i, item) in counts_arr.iter().take(6).enumerate() {
        counts[i] = match item {
            JsonVal::Null => None,
            _ => Some(clean_u128(Some(item))),
        };
    }

    let mut notes: Vec<&'static str> = Vec::new();
    let history_map: Option<BTreeMap<CivilDate, u64>> = match req.get("days") {
        Some(JsonVal::Arr(days)) => {
            let mut map = BTreeMap::new();
            for row in days {
                if let Some(pair) = row.as_arr() {
                    if let (Some(d_s), Some(c_v)) =
                        (pair.first().and_then(JsonVal::as_str), pair.get(1))
                    {
                        if let Some(day) = CivilDate::parse_iso(d_s) {
                            if day <= today {
                                let c = c_v.as_i64().unwrap_or(0).max(0) as u64;
                                map.insert(day, c);
                            }
                        }
                    }
                }
            }
            Some(map)
        }
        _ => None,
    };
    let history_sum: u128 = history_map
        .as_ref()
        .map_or(0, |m| m.values().map(|&v| u128::from(v)).sum());

    let commits_refused = req
        .get("commits_refused")
        .and_then(JsonVal::as_bool)
        .unwrap_or(false);
    let commits_partial = req
        .get("commits_partial")
        .and_then(JsonVal::as_bool)
        .unwrap_or(false);
    let others_partial = req
        .get("others_partial")
        .and_then(JsonVal::as_bool)
        .unwrap_or(false);
    let hidden = req
        .get("hidden")
        .and_then(JsonVal::as_bool)
        .unwrap_or(false);
    let stars_partial = req
        .get("stars_partial")
        .and_then(JsonVal::as_bool)
        .unwrap_or(false);

    if commits_refused && counts[1].is_some() && counts[2].is_some() && counts[3].is_some() {
        let other = counts[1]
            .unwrap_or(0)
            .saturating_add(counts[2].unwrap_or(0))
            .saturating_add(counts[3].unwrap_or(0));
        counts[0] = Some(history_sum.saturating_sub(other));
        notes.push("GitHub wouldn't count the commits just now, so they are worked out from the daily contributions.");
    }
    if commits_partial {
        if history_map.as_ref().is_some_and(|m| !m.is_empty()) {
            if let Some(c0) = counts[0].as_mut() {
                *c0 = (*c0).min(history_sum);
            }
        }
        notes.push("GitHub couldn't count every commit for this account, so the commit count is an estimate.");
    }
    if others_partial {
        notes.push("GitHub couldn't count every PR, issue and review for this account, so those counts are estimates.");
    }
    if hidden {
        notes.push("GitHub hides this account from search, so its commits, PRs, issues and reviews can't be counted, and the rank can't be calculated.");
    }
    if stars_partial {
        notes.push(
            "Not every repository could be loaded, so there may be more stars than counted here.",
        );
    }
    let check_slice = if hidden { &counts[4..] } else { &counts[..] };
    if check_slice.iter().any(Option::is_none) {
        notes.push("GitHub didn't answer for the counts shown as –, so the rank can't be calculated. Try again in a minute.");
    }

    let counts_full = (|| {
        Some(RankCounts::from_array([
            counts[0]?, counts[1]?, counts[2]?, counts[3]?, counts[4]?, counts[5]?,
        ]))
    })();
    let (grade, score) = match counts_full {
        Some(c) => (Some(readme_rank(c)), Some(rank_score(c))),
        None => (None, None),
    };

    let dense_days: Option<Vec<u64>> = history_map.as_ref().map(|map| {
        let start = joined.min(today);
        let len = (today.days_since(start).max(0) as usize) + 1;
        let mut dense = vec![0u64; len];
        for (&day, &cnt) in map {
            if day >= start && day <= today {
                let idx = day.days_since(start) as usize;
                if idx < len {
                    dense[idx] = cnt;
                }
            }
        }
        dense
    });
    if dense_days.is_none() {
        notes.push("The daily contribution data didn't load, so the card has no streak right now.");
    }

    let card_svg = rank_card::render_rank_streak(
        data,
        dense_days.as_deref(),
        joined.min(today),
        today,
        grade,
        Some(counts),
    );

    let raw_pet_str = req.get("pet").and_then(JsonVal::as_str);
    let mut state = hydrate_pet_state(raw_pet_str);
    if raw_pet_str.is_none_or(str::is_empty) {
        notes.push("The pet's current state didn't load, so this shows a newly hatched pet.");
    }

    let today_utc = (now_secs.floor() as i64).div_euclid(86_400);
    let decay_pct = state.decay_state.current_decay(today_utc);
    let streak_days = state.decay_state.current_streak(today_utc);
    if decay_pct == DECAY_MAX {
        notes.push("The pet has been idle for 10 days (×0.0 decay): the next visit gives 0 XP and reopens it at ×0.1.");
    } else if decay_pct > 0 {
        notes.push("The pet has activity decay right now: each idle day takes 0.1 off its XP multiplier, and each active day restores 0.1.");
    } else if decay_pct < 0 {
        notes.push("The pet has an active boost right now: single active days start at ×1.21, consecutive Pet Streak days build quadratic power-law momentum, and idle days step it back gently toward ×1.0 (then decay down to ×0.0).");
    }

    let mut rng = Rng::new(rng_seed);
    let badge_refs: Vec<(&str, i64)> = state.badges.iter().map(|(k, v)| (k.as_str(), *v)).collect();
    let board = if let (Some(g), Some(sc), Some(full)) = (grade, score, counts_full) {
        let is_owner = state
            .owner
            .as_deref()
            .is_some_and(|o| o.eq_ignore_ascii_case(login));
        let b = build_board_known(
            data,
            g,
            sc,
            full,
            &state.xp,
            decay_pct,
            state.lines,
            &badge_refs,
            is_owner,
        );
        if is_owner {
            notes.push("Owner visits pay the raw roll only (no multipliers), since the owner's GitHub activity already grows the pet.");
        }
        apply_preview_feed(data, &mut state, login, now_secs, g, sc, full, &mut rng);
        b
    } else {
        notes.push("The XP only counts the known stats, so it's the least you'd give. The pet is shown as it is now, not fed.");
        build_board_unknown(data, counts, &state.xp, decay_pct, state.lines, &badge_refs)
    };
    if board.damped {
        notes.push("Smooth surge scaling is active at this pet level: the multiplier total above is pre-scaling, while per-visit XP estimates already apply the logarithmic damper (crits still apply in full).");
    }

    let pet_svg = pet_card::render(data, &state, now_secs, Some(decay_pct), Some(streak_days));
    let is_conquered = conquered(grade, counts_full);

    // Serialize all fields prior to `ladders` and `giants`, then scan the JSON string for scale ladders.
    let mut out = String::with_capacity(card_svg.len() + pet_svg.len() + 8192);
    out.push('{');
    let mut first = true;
    let mut field_str = |buf: &mut String, k: &str, v: &str| {
        if !first {
            buf.push(',');
        }
        first = false;
        write_str(buf, k);
        buf.push(':');
        write_str(buf, v);
    };
    if let Some(ref r) = board.rank {
        field_str(&mut out, "rank", r);
    }
    if let Some(ref t) = board.tier {
        field_str(&mut out, "tier", t);
    }
    field_str(&mut out, "multiplier", &board.multiplier);
    field_str(&mut out, "total_multiplier", &board.total_multiplier);
    out.push_str(",\"damped\":");
    out.push_str(if board.damped { "true" } else { "false" });
    field_str(&mut out, "rank_part", &board.rank_part);
    field_str(&mut out, "stats_part", &board.stats_part);
    field_str(&mut out, "level_bonus", &board.level_bonus);
    field_str(&mut out, "decay", &board.decay);
    field_str(&mut out, "lines_bonus", &board.lines_bonus);
    field_str(&mut out, "badges_bonus", &board.badges_bonus);

    out.push_str(",\"counts\":[");
    for (i, c) in board.counts.iter().enumerate() {
        if i > 0 {
            out.push(',');
        }
        match c {
            Some(s) => write_str(&mut out, s),
            None => out.push_str("null"),
        }
    }
    out.push(']');

    field_str(&mut out, "feed", &board.feed);
    field_str(&mut out, "play", &board.play);
    field_str(&mut out, "code", &board.code);
    field_str(&mut out, "login", login);
    field_str(&mut out, "card", &card_svg);
    field_str(&mut out, "pet", &pet_svg);
    if let Some(sc) = score {
        let _ = write!(out, ",\"score\":{sc}");
        out.push_str(",\"conquered\":");
        out.push_str(if is_conquered { "true" } else { "false" });
    }
    let _ = write!(out, ",\"streak\":{streak_days},\"notes\":[");
    for (i, n) in notes.iter().enumerate() {
        if i > 0 {
            out.push(',');
        }
        write_str(&mut out, n);
    }
    out.push(']');

    let ladder_list = ladders(&out);
    out.push_str(",\"ladders\":{");
    for (i, (name, steps)) in ladder_list.iter().enumerate() {
        if i > 0 {
            out.push(',');
        }
        write_str(&mut out, name);
        out.push_str(":[");
        for (j, st) in steps.iter().enumerate() {
            if j > 0 {
                out.push(',');
            }
            write_str(&mut out, st);
        }
        out.push(']');
    }
    out.push_str("},\"giants\":[");
    if is_conquered {
        let giant_list = giants(&mut rng);
        for (i, g) in giant_list.iter().enumerate() {
            if i > 0 {
                out.push(',');
            }
            write_str(&mut out, g);
        }
    }
    out.push_str("]}");
    Ok(out)
}
