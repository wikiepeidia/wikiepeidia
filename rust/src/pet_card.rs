//! SVG renderer for the README Virtual Pet card (`pet.svg`), mirroring `.github/scripts/pet/card.py`.

use std::f64::consts::TAU;
use std::fmt::Write as _;

use crate::bignum::PetNum;
use crate::data::EngineData;
use crate::date::visit_date;
use crate::infinite_number::{format_petnum, format_readable_u128};
use crate::pet::{
    badges_bonus_num, bonus_text, crit_style, cycle_badge, cycle_of, decay_text, hunger,
    level_pet, lines_bonus_text, multiplier_sci, stage_cycle_exact, stage_progress,
    streak_days_text, times_sci, PetState, VisitRow, BADGE_ONE, DECAY_MAX,
};
use crate::rank::{escape_xml, fit_width, Grade};

/// Canonical CSS stylesheet embedded in `pet.svg`.
pub const PET_STYLE: &str = "\ntext { font: 15px -apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans', sans-serif, 'Segoe UI Emoji', 'Apple Color Emoji', 'Noto Color Emoji'; fill: #1f2328 }\n\
.surface { fill: #ffffff; stroke: #d1d9e0 }\n\
.name { font-weight: 700; font-size: 18px }\n\
.cycle-pill { stroke-width: 1.1 }\n\
.cycle-txt { font-size: 11px; font-weight: 700; font-variant-numeric: tabular-nums }\n\
.cycle-1-bg { fill: #fef3c7; stroke: #d97706 } .cycle-1-txt { fill: #92400e }\n\
.cycle-2-bg { fill: #ede9fe; stroke: #7c3aed } .cycle-2-txt { fill: #5b21b6 }\n\
.cycle-3-bg { fill: #ffe4e6; stroke: #e11d48 } .cycle-3-txt { fill: #9f1239 }\n\
.cycle-4-bg { fill: #ecfeff; stroke: url(#cycle-prism); stroke-width: 1.5 } .cycle-4-txt { fill: #0e7490 }\n\
.head { font-weight: 700; font-size: 14px }\n\
.muted { fill: #59636e; font-size: 13px }\n\
.xp-meta { fill: #59636e; font-size: 12px; font-variant-numeric: tabular-nums }\n\
.xp-pct { fill: #04479e; font-size: 11.5px; font-weight: 700; font-variant-numeric: tabular-nums }\n\
.owner { fill: #0969da; font-weight: 600 }\n\
.who { font-size: 12px }\n\
.who-muted { fill: #59636e }\n\
.rank-num { font-size: 10px; font-weight: 600; font-variant-numeric: tabular-nums }\n\
.gave { font-weight: 600; font-size: 12px; font-variant-numeric: tabular-nums }\n\
.date-box { fill: #ffffff; fill-opacity: .78; stroke: #d1d9e0; stroke-width: .75 }\n\
.visit-day { font-size: 8.5px; font-weight: 600; font-variant-numeric: tabular-nums }\n\
.visit-year { font-size: 7.5px; font-variant-numeric: tabular-nums }\n\
.board-hint { display: none; font-size: 11px }\n\
.board-dot { fill: #d1d9e0 }\n\
.board-dot-on { fill: #0969da }\n\
.board-recent { animation: board-a 12s ease-in-out infinite }\n\
.board-top { opacity: 0; animation: board-b 12s ease-in-out infinite }\n\
@keyframes board-a { 0%, 45% { opacity: 1 } 50%, 95% { opacity: 0 } 100% { opacity: 1 } }\n\
@keyframes board-b { 0%, 45% { opacity: 0 } 50%, 95% { opacity: 1 } 100% { opacity: 0 } }\n\
.pet { font-size: 64px }\n\
.pet-grade { font-size: 28px }\n\
.pet-star { font-size: 18px; fill: #f59e0b }\n\
.track { fill: #d1d9e0 }\n\
.xp-track { fill: #eef2f6; stroke: #cbd5e1; stroke-width: .9 }\n\
.decay-strip, .lines-strip, .tile { fill: #f6f8fa; stroke: #d1d9e0 }\n\
.crit-lucky { fill: #9a6700 }\n\
.crit-mega { fill: #c2410c }\n\
.crit-mythic { fill: #a21caf }\n\
.crit-ultra { fill: #0369a1; font-weight: 700 }\n\
.tile-lucky { stroke: #d97706 }\n\
.tile-mega { stroke: #ea580c }\n\
.tile-mythic { stroke: #c026d3 }\n\
.tile-ultra { fill: url(#ultra-bg); stroke: url(#ultra-stroke); stroke-width: 1.6 }\n\
.ultra-bg-a { stop-color: #e0f2fe } .ultra-bg-b { stop-color: #f3e8ff } .ultra-bg-c { stop-color: #fef3c7 }\n\
.ultra-star { fill: #0284c7; opacity: .75 }\n\
.ultra-shine { animation-name: ultra-sweep; animation-duration: 3.8s; animation-timing-function: ease-in-out }\n\
@keyframes ultra-sweep { 62%, 100% { transform: translateX(360px) } }\n\
.decay-0 { fill: #15803d } .decay-1 { fill: #367a14 } .decay-2 { fill: #556b08 } .decay-3 { fill: #745d00 }\n\
.decay-4 { fill: #8a5300 } .decay-5 { fill: #9e4600 } .decay-6 { fill: #b03800 } .decay-7 { fill: #bd2b0e }\n\
.decay-8 { fill: #c61f26 } .decay-9 { fill: #b3141e } .decay-10 { fill: #8e0e18 }\n\
.boost-1 { fill: #0550ae }\n\
.streak-1 { fill: #b45309 } .streak-2 { fill: #c2410c } .streak-3 { fill: #be123c }\n\
.streak-4 { fill: #a21caf } .streak-5 { fill: #6d28d9 } .streak-6 { fill: #047857 }\n\
.streak-7 { fill: #854d0e } .streak-8 { fill: #0f766e } .streak-9 { fill: #9d174d }\n\
.streak-strip-1 { stroke: #d97706 } .streak-strip-2 { stroke: #ea580c } .streak-strip-3 { stroke: #e11d48 }\n\
.streak-strip-4 { stroke: #c026d3 } .streak-strip-5 { stroke: #7c3aed } .streak-strip-6 { stroke: #059669 }\n\
.streak-strip-7 { stroke: #ca8a04 } .streak-strip-8, .streak-strip-9 { stroke: url(#boost-rain); stroke-width: 1.4 }\n\
.sg-1a { stop-color: #d97706 } .sg-1b { stop-color: #f59e0b }\n\
.sg-2a { stop-color: #be123c } .sg-2b { stop-color: #ea580c }\n\
.sg-3a { stop-color: #a21caf } .sg-3b { stop-color: #e11d48 }\n\
.sg-4a { stop-color: #6d28d9 } .sg-4b { stop-color: #c026d3 }\n\
.sg-5a { stop-color: #4338ca } .sg-5b { stop-color: #0891b2 }\n\
.sg-6a { stop-color: #047857 } .sg-6b { stop-color: #0d9488 }\n\
.sg-7a { stop-color: #92400e } .sg-7b { stop-color: #eab308 }\n\
.decay-status, .lines-status { font-weight: 600; font-size: 14px; font-variant-numeric: tabular-nums }\n\
.lines-accent, .lines-r0 { fill: #0f766e }\n\
.lines-r1 { fill: #991b1b } .lines-r2 { fill: #a21caf } .lines-r3 { fill: #4338ca }\n\
.lines-r4 { fill: #0e7490 } .lines-r5 { fill: #047857 }\n\
.lines-diff, .lines-total { font-size: 12px; font-variant-numeric: tabular-nums }\n\
.diff-add, .lines-r4 .diff-add { fill: #1a7f37 } .diff-del, .lines-r4 .diff-del { fill: #cf222e }\n\
.lines-r5 .diff-add { fill: #047857 } .lines-r5 .diff-del { fill: #0369a1 }\n\
.lines-r3 .diff-add { fill: #6d28d9 } .lines-r3 .diff-del { fill: #9a5700 }\n\
.lines-r2 .diff-add { fill: #b44300 } .lines-r2 .diff-del { fill: #be123c }\n\
.lines-r1 .diff-add { fill: #92400e } .lines-r1 .diff-del { fill: #b91c1c }\n\
.key { fill: #59636e; font-size: 11px; font-weight: 500 }\n\
.value { font-weight: 700; font-size: 16.5px; font-variant-numeric: tabular-nums }\n\
.tile-div { stroke: #d1d9e0; stroke-width: 1 }\n\
.spark { font-size: 12px }\n\
.move { animation: 3s linear infinite }\n\
.rain { animation-name: rain; animation-duration: 6s }\n\
.shine { animation-name: sweep; animation-timing-function: ease-in-out }\n\
.boost-shine { animation-name: boost-sweep; animation-duration: 3.2s; animation-timing-function: ease-in-out }\n\
.boost-chev { animation: chev-fwd 1.2s linear infinite }\n\
.boost-surge { animation: boost-sweep 2.8s cubic-bezier(.4, 0, .2, 1) infinite }\n\
.decay-calm { animation: boost-sweep 4.6s ease-in-out infinite }\n\
.decay-warn { animation: chev-rev 2.2s linear infinite }\n\
.lines-stream { animation: lines-drift 2.8s cubic-bezier(.4, 0, .2, 1) infinite }\n\
.lines-seam { animation: seam-beat 2.8s ease-in-out infinite }\n\
.spark { animation-name: twinkle; animation-duration: 1.6s }\n\
.pulse { animation-name: twinkle; animation-duration: 2.4s; animation-timing-function: ease-in-out }\n\
@keyframes rain { to { transform: translateX(-300px) } }\n\
@keyframes sweep { 70%, 100% { transform: translateX(600px) } }\n\
@keyframes boost-sweep { 70%, 100% { transform: translateX(700px) } }\n\
@keyframes chev-fwd { from { transform: translateX(0) } to { transform: translateX(24px) } }\n\
@keyframes chev-rev { from { transform: translateX(0) } to { transform: translateX(-16px) } }\n\
@keyframes lines-drift { 0% { transform: translateX(0) } 64%, 100% { transform: translateX(var(--dx)) } }\n\
@keyframes seam-beat { 0%, 44%, 100% { opacity: .28 } 60% { opacity: .95 } }\n\
@keyframes twinkle { 50% { opacity: .15 } }\n\
@media (prefers-reduced-motion: reduce) {\n  .move, .boost-chev, .boost-surge, .decay-calm, .decay-warn, .lines-stream, .lines-seam, .board-recent, .board-top { animation: none }\n  .shine, .boost-shine, .boost-surge, .decay-calm, .lines-stream { opacity: 0 }\n  .lines-seam { opacity: .45 }\n  .board-recent { opacity: 1 }\n  .board-top, .board-dots { display: none }\n  .board-hint { display: inline }\n}\n\
@media (prefers-color-scheme: dark) {\n  text { fill: #e6edf3 }\n  .surface { fill: #0d1117; stroke: #30363d }\n  .muted, .key, .xp-meta, .who-muted { fill: #9198a1 }\n  .xp-pct { fill: #f0f6fc }\n  .owner, .board-dot-on { fill: #4493f8 }\n  .board-dot, .track { fill: #30363d }\n  .xp-track { fill: #30363d; stroke: none }\n  .decay-strip, .lines-strip, .tile { fill: #161b22; stroke: #30363d }\n  .tile-div { stroke: #30363d }\n  .date-box { fill: #0d1117; fill-opacity: .68; stroke: #30363d; stroke-width: .75 }\n  .crit-lucky { fill: #facc15 } .crit-mega { fill: #fb923c } .crit-mythic { fill: #f0abfc } .crit-ultra { fill: #67e8f9 }\n  .tile-lucky { stroke: #ca8a04 } .tile-mega { stroke: #ea580c } .tile-mythic { stroke: #d946ef }\n  .tile-ultra { fill: url(#ultra-bg); stroke: url(#ultra-stroke); stroke-width: 1.6 }\n  .ultra-bg-a { stop-color: #0b2239 } .ultra-bg-b { stop-color: #21133b } .ultra-bg-c { stop-color: #2b1d0c }\n  .ultra-star { fill: #67e8f9; opacity: .9 }\n  .decay-0 { fill: #3fb950 } .decay-1 { fill: #6bd443 } .decay-2 { fill: #9be236 } .decay-3 { fill: #d4dd2c }\n  .decay-4 { fill: #f0c419 } .decay-5 { fill: #f7a524 } .decay-6 { fill: #fb8528 } .decay-7 { fill: #ff6838 }\n  .decay-8 { fill: #ff5e4d } .decay-9 { fill: #ff4a3d } .decay-10 { fill: #ff3b30 }\n  .boost-1 { fill: #58a6ff }\n  .streak-1 { fill: #fbbf24 } .streak-2 { fill: #fb923c } .streak-3 { fill: #fb7185 }\n  .streak-4 { fill: #e879f9 } .streak-5 { fill: #c084fc } .streak-6 { fill: #34d399 }\n  .streak-7 { fill: #facc15 } .streak-8 { fill: #2dd4bf } .streak-9 { fill: #67e8f9 }\n  .streak-strip-1 { stroke: #f59e0b } .streak-strip-2 { stroke: #fb923c } .streak-strip-3 { stroke: #fb7185 }\n  .streak-strip-4 { stroke: #e879f9 } .streak-strip-5 { stroke: #a78bfa } .streak-strip-6 { stroke: #34d399 }\n  .streak-strip-7 { stroke: #facc15 } .streak-strip-8, .streak-strip-9 { stroke: url(#boost-rain); stroke-width: 1.4 }\n  .sg-1a { stop-color: #f59e0b } .sg-1b { stop-color: #fde047 }\n  .sg-2a { stop-color: #fb7185 } .sg-2b { stop-color: #fb923c }\n  .sg-3a { stop-color: #e879f9 } .sg-3b { stop-color: #fb7185 }\n  .sg-4a { stop-color: #c084fc } .sg-4b { stop-color: #f472b6 }\n  .sg-5a { stop-color: #818cf8 } .sg-5b { stop-color: #22d3ee }\n  .sg-6a { stop-color: #34d399 } .sg-6b { stop-color: #2dd4bf }\n  .sg-7a { stop-color: #f59e0b } .sg-7b { stop-color: #fde047 }\n  .lines-accent, .lines-r0 { fill: #2dd4bf }\n  .lines-r1 { fill: #ff4d4d } .lines-r2 { fill: #e879f9 } .lines-r3 { fill: #818cf8 }\n  .lines-r4 { fill: #22d3ee } .lines-r5 { fill: #34d399 }\n  .diff-add, .lines-r4 .diff-add { fill: #3fb950 } .diff-del, .lines-r4 .diff-del { fill: #ff7b72 }\n  .lines-r5 .diff-add { fill: #34d399 } .lines-r5 .diff-del { fill: #38bdf8 }\n  .lines-r3 .diff-add { fill: #c084fc } .lines-r3 .diff-del { fill: #fbbf24 }\n  .lines-r2 .diff-add { fill: #fb923c } .lines-r2 .diff-del { fill: #fb7185 }\n  .lines-r1 .diff-add { fill: #f59e0b } .lines-r1 .diff-del { fill: #ff3b30 }\n  .cycle-1-bg { fill: #2c1d06; stroke: #f59e0b } .cycle-1-txt { fill: #fde68a }\n  .cycle-2-bg { fill: #201238; stroke: #a78bfa } .cycle-2-txt { fill: #ddd6fe }\n  .cycle-3-bg { fill: #330c18; stroke: #fb7185 } .cycle-3-txt { fill: #fecdd3 }\n  .cycle-4-bg { fill: #0b1f2e; stroke: url(#cycle-prism); stroke-width: 1.5 } .cycle-4-txt { fill: #67e8f9 }\n}\n";

const PET_X: i32 = 68;
const PET_Y: i32 = 67;
const TILES_X: i32 = 26;
const TILES_Y: i32 = 126;
const TILE_H: i32 = 48;
const TILE_GAP: i32 = 8;
const DECAY_WIDTH: i32 = 588;
/// Bento tile width in `pet.svg`.
pub const TILE_W: i32 = (DECAY_WIDTH - TILE_GAP) / 2;
const DECAY_Y: i32 = TILES_Y + 2 * TILE_H + 2 * TILE_GAP;
const LINES_Y: i32 = DECAY_Y + 45 + TILE_GAP;
const LINES_H: i32 = 58;
const GROWS_Y: i32 = LINES_Y + LINES_H + 20;
const VISITORS_Y: i32 = GROWS_Y + 36;
const BOARD_W: i32 = (DECAY_WIDTH - TILE_GAP) / 2;
const BOARD_ROW: i32 = 30;
const GAVE_W: f64 = 100.0;
const DATE_W: i32 = 32;
const RECENT_MAX: usize = 10;

/// Rainbow gradient palette shared by level 100B+ XP bar and high Pet Streak tiers.
pub const RAINBOW: [&str; 8] = [
    "#ef4444", "#f59e0b", "#eab308", "#22c55e", "#06b6d4", "#6366f1", "#d946ef", "#ef4444",
];
const FOODS: [&str; 18] = [
    "🍖", "🍕", "🍪", "🍜", "🧁", "🍗", "🥩", "🍔", "🍎", "🍩", "🍣", "🥐", "🧀", "🍉", "🍓", "🥞",
    "🍙", "🌮",
];
const SPORTS: [&str; 18] = [
    "⚽", "🏀", "🏈", "⚾", "🎾", "🏐", "🏉", "🥏", "🎱", "🏓", "🏸", "🏒", "🪀", "🪁", "🛹", "🎳",
    "🥊", "🧶",
];

fn fmt_g(v: f64) -> String {
    if (v - v.round()).abs() < 1e-9 {
        format!("{}", v.round() as i64)
    } else {
        let s = format!("{v:.3}");
        s.trim_end_matches('0').trim_end_matches('.').to_owned()
    }
}

fn grade_class(grade: Option<Grade>) -> &'static str {
    match grade {
        Some(Grade::S) => "rank-S",
        Some(Grade::APlus) => "rank-Ap",
        Some(Grade::A) => "rank-A",
        Some(Grade::AMinus) => "rank-Am",
        Some(Grade::BPlus) => "rank-Bp",
        Some(Grade::B) => "rank-B",
        Some(Grade::BMinus) => "rank-Bm",
        Some(Grade::CPlus) => "rank-Cp",
        Some(Grade::C) => "rank-C",
        None => "",
    }
}

fn rank_css(data: &EngineData) -> String {
    let ladder = [
        Grade::C,
        Grade::CPlus,
        Grade::BMinus,
        Grade::B,
        Grade::BPlus,
        Grade::AMinus,
        Grade::A,
        Grade::APlus,
        Grade::S,
    ];
    let mut out = String::new();
    for g in ladder {
        let _ = write!(
            out,
            ".{} {{ fill: {}; font-weight: 600 }} ",
            grade_class(Some(g)),
            data.rank_themes[g as usize].light_badge
        );
    }
    out.push_str("@media (prefers-color-scheme: dark) { ");
    for g in ladder {
        let _ = write!(
            out,
            ".{} {{ fill: {} }} ",
            grade_class(Some(g)),
            data.rank_themes[g as usize].dark_accent
        );
    }
    out.push('}');
    out
}

fn est_text_px(text: &str, font_px: f64, bold: bool) -> f64 {
    let scale = (font_px / 16.0) * if bold { 1.12 } else { 1.04 };
    text.chars()
        .map(|c| {
            let w = if matches!(c, 'M' | 'W' | 'm' | 'w' | '@' | '…') {
                13.0
            } else if c.is_ascii_uppercase() {
                10.2
            } else if matches!(
                c,
                'i' | 'l'
                    | 'I'
                    | '1'
                    | '|'
                    | '.'
                    | ','
                    | ';'
                    | ':'
                    | '\''
                    | '!'
                    | ' '
                    | '('
                    | ')'
                    | '/'
                    | '\\'
                    | '-'
                    | 't'
                    | 'f'
                    | 'j'
                    | 'r'
            ) {
                4.8
            } else {
                8.4
            };
            w * scale
        })
        .sum()
}

/// Shrink font-size proportionally first (keeping full `-illion` names crisp instead of
/// barcode-squished), then apply a `textLength` hard clamp if still wider than `width`.
fn fit_text_attrs(text: &str, px: f64, width: f64, bold: bool) -> String {
    if width <= 0.0 || px <= 0.0 {
        return String::new();
    }
    let est = est_text_px(text, px, bold);
    if est <= width {
        return String::new();
    }
    let min_px = (px * 0.52).max(8.0).min(px);
    let raw_scaled = px * (width / est);
    let scaled = ((raw_scaled * 2.0).floor() / 2.0).clamp(min_px, px);
    let mut attrs = String::new();
    if scaled < px - 0.1 {
        let _ = write!(attrs, r#" style="font-size:{}px""#, fmt_g(scaled));
    }
    if est_text_px(text, scaled, bold) > width * 0.85 {
        let _ = write!(
            attrs,
            r#" textLength="{}" lengthAdjust="spacingAndGlyphs""#,
            fmt_g(width)
        );
    }
    attrs
}

fn line_svg(
    x: i32,
    y: i32,
    text: &str,
    cls: &str,
    width: f64,
    px: f64,
    lead: &str,
    lead_cls: &str,
    no_translate: bool,
    anchor: Option<&str>,
) -> String {
    let combined = if lead.is_empty() {
        text.to_owned()
    } else {
        format!("{lead}{text}")
    };
    let is_bold = cls
        .split_whitespace()
        .any(|c| matches!(c, "value" | "name" | "head" | "gave" | "decay-status" | "lines-status"));
    let fit = fit_text_attrs(&combined, px, width, is_bold);
    let lead_el = if lead.is_empty() {
        String::new()
    } else if lead_cls.is_empty() {
        format!(r#"<tspan class="owner">{}</tspan>"#, escape_xml(lead))
    } else {
        format!(
            r#"<tspan class="owner {lead_cls}">{}</tspan>"#,
            escape_xml(lead)
        )
    };
    let tr_attr = if no_translate {
        r#" translate="no""#
    } else {
        ""
    };
    let anc_attr = anchor.map_or_else(String::new, |a| format!(r#" text-anchor="{a}""#));
    format!(
        r#"<text class="{cls}" x="{x}" y="{y}"{anc_attr}{tr_attr}{fit}>{lead_el}{}</text>"#,
        escape_xml(text)
    )
}

fn short_login(text: &str, px: f64, width: f64) -> String {
    let mut chars: Vec<char> = text.chars().collect();
    // 1.18x safety margin accommodates wider Linux/DejaVu Sans bold glyphs so `@login` never crowds `+XP`.
    while est_text_px(&chars.iter().collect::<String>(), px, true) * 1.18 > width && chars.len() > 2
    {
        chars.truncate(chars.len() - 2);
        chars.push('…');
    }
    chars.into_iter().collect()
}

fn rank_ring(data: &EngineData, spec: &str) -> Vec<String> {
    let ladder = [
        Grade::C,
        Grade::CPlus,
        Grade::BMinus,
        Grade::B,
        Grade::BPlus,
        Grade::AMinus,
        Grade::A,
        Grade::APlus,
        Grade::S,
    ];
    let has_star = spec.contains('★');
    let base_grade = if has_star {
        Grade::S
    } else {
        Grade::from_str_opt(spec).unwrap_or(Grade::C)
    };
    let top = ladder.iter().position(|&g| g == base_grade).unwrap_or(0);
    let r = 34.0_f64;
    let pt = |turn: f64| {
        format!(
            "{:.1} {:.1}",
            f64::from(PET_X) + r * (TAU * turn).sin(),
            f64::from(PET_Y) - r * (TAU * turn).cos()
        )
    };
    let mut arcs = Vec::with_capacity(9);
    for (i, g) in ladder.iter().enumerate() {
        let sw = if i == top { 9 } else { 6 };
        let op = if i > top { r#" opacity=".2""# } else { "" };
        arcs.push(format!(
            r#"<path d="M{} A34 34 0 0 1 {}" fill="none" stroke="{}" stroke-width="{sw}"{op}/>"#,
            pt((i as f64) / 9.0 + 0.012),
            pt(((i + 1) as f64) / 9.0 - 0.012),
            data.rank_themes[*g as usize].vivid
        ));
    }
    let mut out = Vec::with_capacity(13);
    if has_star {
        out.push(format!(
            r#"<g class="move pulse" filter="url(#glow)">{}</g>"#,
            arcs.concat()
        ));
    }
    out.extend(arcs);
    out.push(format!(
        r#"<text class="pet-grade {}" x="{PET_X}" y="{}" text-anchor="middle">{}</text>"#,
        grade_class(Some(ladder[top])),
        PET_Y + if has_star { 5 } else { 10 },
        ladder[top].as_str()
    ));
    if has_star {
        out.push(format!(
            r#"<text class="pet-star" x="{PET_X}" y="{}" text-anchor="middle">★</text>"#,
            PET_Y + 23
        ));
    }
    out
}

/// Render the pet stage portrait SVG elements (icon, rank ring, or native emoji).
#[must_use]
pub fn portrait(data: &EngineData, stage_idx: usize) -> Vec<String> {
    let st = &data.stages[stage_idx];
    if let Some(icon) = &st.icon {
        if let Some(spec) = icon.strip_prefix("rank:") {
            return rank_ring(data, spec);
        }
        if icon.starts_with("data:") {
            return vec![format!(
                r#"<image class="pet" x="{}" y="{}" width="68" height="68" href="{}"/>"#,
                PET_X - 34,
                PET_Y - 34,
                escape_xml(icon)
            )];
        }
    }
    vec![format!(
        r#"<text class="pet" x="{PET_X}" y="{PET_Y}" text-anchor="middle" dominant-baseline="central">{}</text>"#,
        escape_xml(&st.emoji)
    )]
}

fn cycle_pill(lv: &PetNum) -> (Vec<String>, i32) {
    let sci = lv.to_scinum();
    let c = cycle_of(sci);
    if c <= 1 {
        return (Vec::new(), 0);
    }
    let badge = cycle_badge(sci);
    let tier = if c >= 8 {
        4
    } else if c >= 6 {
        3
    } else if c >= 4 {
        2
    } else {
        1
    };
    let est_w: f64 = badge
        .chars()
        .map(|ch| {
            let w = if matches!(ch, 'M' | 'W' | 'm' | 'w' | '★') {
                13.0
            } else if ch.is_ascii_uppercase() {
                10.2
            } else if matches!(
                ch,
                'i' | 'l'
                    | 'I'
                    | '1'
                    | '|'
                    | '.'
                    | ','
                    | ';'
                    | ':'
                    | '\''
                    | '!'
                    | ' '
                    | '('
                    | ')'
                    | '/'
                    | '\\'
                    | '-'
                    | 't'
                    | 'f'
                    | 'j'
                    | 'r'
            ) {
                4.8
            } else {
                8.4
            };
            w * (11.0 / 16.0)
        })
        .sum();
    let mut pill_w = (est_w + 18.0).ceil().clamp(40.0, 116.0) as i32;
    pill_w += pill_w % 2;
    let (px, py, ph) = (614 - pill_w, 21, 22);
    let fit_attr = fit_width(&badge, 11.0, f64::from(pill_w - 14)).map_or_else(String::new, |w| {
        format!(
            r#" textLength="{}" lengthAdjust="spacingAndGlyphs""#,
            fmt_g(w)
        )
    });
    let mut out = Vec::new();
    if tier == 4 {
        out.push(r##"<defs><linearGradient id="cycle-prism" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#06b6d4"/><stop offset=".35" stop-color="#8b5cf6"/><stop offset=".7" stop-color="#ec4899"/><stop offset="1" stop-color="#f59e0b"/></linearGradient></defs>"##.to_owned());
    }
    out.push(format!(
        r#"<rect class="cycle-pill cycle-{tier}-bg" x="{:.1}" y="{:.1}" width="{}" height="{}" rx="11"/>"#,
        f64::from(px) + 0.5,
        f64::from(py) + 0.5,
        pill_w - 1,
        ph - 1
    ));
    out.push(format!(
        r#"<text class="cycle-txt cycle-{tier}-txt" x="{}" y="{}" text-anchor="middle"{fit_attr}>{}</text>"#,
        px + pill_w / 2,
        py + 15,
        escape_xml(&badge)
    ));
    (out, pill_w)
}

/// Parse a `#rrggbb` hex string into `[r, g, b]`.
#[must_use]
pub fn hex_rgb(code: &str) -> [u8; 3] {
    let b = |i: usize| u8::from_str_radix(code.get(i..i + 2).unwrap_or("00"), 16).unwrap_or(0);
    [b(1), b(3), b(5)]
}

/// Compute WCAG 2.1 contrast ratio between two sRGB colours.
#[must_use]
pub fn wcag_contrast(a: [u8; 3], b: [u8; 3]) -> f64 {
    let lum = |rgb: [u8; 3]| -> f64 {
        let lin = |v: u8| {
            let x = f64::from(v) / 255.0;
            if x <= 0.03928 {
                x / 12.92
            } else {
                ((x + 0.055) / 1.055).powf(2.4)
            }
        };
        0.2126 * lin(rgb[0]) + 0.7152 * lin(rgb[1]) + 0.0722 * lin(rgb[2])
    };
    let (l1, l2) = (lum(a), lum(b));
    (l1.max(l2) + 0.05) / (l1.min(l2) + 0.05)
}

/// Choose highest-contrast text ink and optional stroke halo for tucked-in XP percentage labels.
#[must_use]
pub fn bar_pct_ink(
    samples: &[[u8; 3]],
    glow: f64,
    track_hex: &str,
) -> (&'static str, &'static str) {
    let track = hex_rgb(track_hex);
    let mut w_min = f64::INFINITY;
    let mut b_min = f64::INFINITY;
    for &rgb in samples {
        let comp = [0, 1, 2]
            .map(|i| (glow * f64::from(rgb[i]) + (1.0 - glow) * f64::from(track[i])).round() as u8);
        w_min = w_min.min(wcag_contrast([255, 255, 255], comp));
        b_min = b_min.min(wcag_contrast([5, 7, 10], comp));
    }
    if w_min >= b_min {
        let halo = if w_min < 4.5 {
            "paint-order: stroke fill; stroke: #0d1117; stroke-opacity: .72; stroke-width: 2.2px; stroke-linejoin: round"
        } else {
            ""
        };
        ("#ffffff", halo)
    } else {
        let halo = if b_min < 4.5 {
            "paint-order: stroke fill; stroke: #ffffff; stroke-opacity: .72; stroke-width: 2.2px; stroke-linejoin: round"
        } else {
            ""
        };
        ("#05070a", halo)
    }
}

fn meter(data: &EngineData, lv: &PetNum, done: f64, glow: f64, pct: i32) -> Vec<String> {
    let (_, idx) = stage_cycle_exact(data, lv);
    let has_grad = lv >= &PetNum::from_u128(3);
    let has_gloss = lv >= &PetNum::from_u128(10);
    let has_shimmer = lv >= &PetNum::from_u128(100);
    let has_glow = lv >= &PetNum::from_u128(10_000);
    let has_pulse = lv >= &PetNum::from_u128(10_000_000);
    let is_rainbow = lv >= &PetNum::from_u128(100_000_000_000);

    let start = &data.stages[idx].colour;
    let nxt_idx = if idx + 1 >= data.stages.len() {
        1.min(data.stages.len() - 1)
    } else {
        idx + 1
    };
    let end = if has_grad {
        &data.stages[nxt_idx].colour
    } else {
        start
    };
    let stops: String = if is_rainbow {
        let mut s = String::new();
        for (i, c) in RAINBOW.iter().enumerate() {
            let _ = write!(
                s,
                r#"<stop offset="{}" stop-color="{c}"/>"#,
                fmt_g((i as f64) / 7.0)
            );
        }
        s
    } else {
        format!(r#"<stop offset="0" stop-color="{start}"/><stop offset="1" stop-color="{end}"/>"#)
    };

    let track_w = 486;
    let done = done.clamp(0.0, 1.0);
    let width = (f64::from(track_w) * done).round() as i32;
    let bar = format!(r#"x="128" y="71" width="{width}" height="18" rx="9""#);
    let grad_x2 = if is_rainbow { 428 } else { 128 + track_w };
    let pct_val = pct.clamp(0, 99);
    let label_w = if pct_val < 10 { 22 } else { 28 };
    let gap = if width > 0 { 11 } else { 8 };
    let outside = (track_w - width) >= (label_w + gap + 6);
    let tx = if outside {
        128 + width + gap
    } else {
        128 + width - 8
    };
    let anchor = if outside { "start" } else { "end" };
    let lbl_left = if outside { tx } else { tx - label_w };
    let lbl_right = if outside { tx + label_w } else { tx };

    let mut pct_style = Vec::new();
    let mut shine_defs = Vec::new();
    if !outside {
        let samples: Vec<[u8; 3]> = if is_rainbow {
            RAINBOW[..7].iter().map(|c| hex_rgb(c)).collect()
        } else {
            let s_rgb = hex_rgb(start);
            let e_rgb = hex_rgb(end);
            [
                f64::from(width - label_w - 8) / f64::from(track_w),
                (f64::from(width) - f64::from(label_w) / 2.0 - 8.0) / f64::from(track_w),
                f64::from(width - 8) / f64::from(track_w),
            ]
            .into_iter()
            .map(|t| {
                let tc = t.clamp(0.0, 1.0);
                [0, 1, 2].map(|i| {
                    (f64::from(s_rgb[i]) * (1.0 - tc) + f64::from(e_rgb[i]) * tc).round() as u8
                })
            })
            .collect()
        };
        let (l_ink, l_halo) = bar_pct_ink(&samples, glow, "#eef2f6");
        let (d_ink, d_halo) = bar_pct_ink(&samples, glow, "#30363d");
        let l_rule = if l_halo.is_empty() {
            format!("fill: {l_ink}")
        } else {
            format!("fill: {l_ink}; {l_halo}")
        };
        let d_rule = if d_halo.is_empty() {
            format!("fill: {d_ink}; stroke: none")
        } else {
            format!("fill: {d_ink}; {d_halo}")
        };
        pct_style.push(format!("<style>.xp-pct {{ {l_rule} }} @media (prefers-color-scheme: dark) {{ .xp-pct {{ {d_rule} }} }}</style>"));
        if has_shimmer {
            let fade_end = (lbl_left - 2).max(128);
            let fade_start = (fade_end - 14).max(128);
            shine_defs.push(format!(
                r##"<linearGradient id="shine-fade" gradientUnits="userSpaceOnUse" x1="{fade_start}" x2="{fade_end}" y1="0" y2="0"><stop offset="0" stop-color="#fff"/><stop offset="1" stop-color="#000"/></linearGradient>"##
            ));
            shine_defs.push(format!(
                r##"<mask id="shine-mask" maskUnits="userSpaceOnUse" x="128" y="71" width="{width}" height="18"><rect x="128" y="71" width="{}" height="18" fill="#fff"/><rect x="{fade_start}" y="71" width="{}" height="18" fill="url(#shine-fade)"/></mask>"##,
                fade_start - 128,
                fade_end - fade_start
            ));
        }
    }

    let mut out = vec![
        "<defs>".to_owned(),
        format!(r#"<linearGradient id="grow" gradientUnits="userSpaceOnUse" x1="128" x2="{grad_x2}" y1="0" y2="0" spreadMethod="repeat">{stops}</linearGradient>"#),
        r##"<linearGradient id="shine"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".7"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>"##.to_owned(),
        format!(r#"<clipPath id="fill"><rect {bar}/></clipPath>"#),
    ];
    out.extend(shine_defs);
    out.push(r#"<filter id="glow" x="-20%" y="-150%" width="140%" height="400%"><feGaussianBlur stdDeviation="3"/></filter>"#.to_owned());
    out.push("</defs>".to_owned());
    out.extend(pct_style);
    out.push(format!(
        r#"<rect class="xp-track" x="128.5" y="71.5" width="{}" height="17" rx="8.5"/>"#,
        track_w - 1
    ));
    out.push(format!(r#"<g class="meter" opacity="{}">"#, fmt_g(glow)));
    if has_glow {
        let pcls = if has_pulse {
            r#" class="move pulse""#
        } else {
            ""
        };
        out.push(format!(
            r#"<rect{pcls} {bar} fill="url(#grow)" filter="url(#glow)"/>"#
        ));
    }
    out.push(format!(r#"<rect class="bar" {bar} fill="url(#grow)"/>"#));
    let mut layers = Vec::new();
    if is_rainbow {
        layers.push(format!(
            r#"<rect class="move rain" x="128" y="71" width="{}" height="18" fill="url(#grow)"/>"#,
            track_w + 300
        ));
    }
    if has_gloss {
        layers.push(format!(r##"<rect class="gloss" x="128" y="72" width="{width}" height="3.5" fill="#fff" fill-opacity=".35"/>"##));
    }
    if has_shimmer {
        let sr =
            r#"<rect class="move shine" x="68" y="71" width="60" height="18" fill="url(#shine)"/>"#;
        layers.push(if outside {
            sr.to_owned()
        } else {
            format!(r#"<g mask="url(#shine-mask)">{sr}</g>"#)
        });
    }
    if !layers.is_empty() {
        out.push(r#"<g clip-path="url(#fill)">"#.to_owned());
        out.extend(layers);
        out.push("</g>".to_owned());
    }
    if is_rainbow && width >= 30 {
        for (f, d) in [(0.2_f64, "0"), (0.5, "0.5"), (0.8, "1.1")] {
            let sx = 128 + (f64::from(width) * f).round() as i32 - 6;
            let scx = sx + 6;
            if outside || scx < lbl_left - 10 || scx > lbl_right + 10 {
                out.push(format!(r#"<text class="move spark" x="{sx}" y="84" style="animation-delay:-{d}s">✨</text>"#));
            }
        }
    }
    out.push("</g>".to_owned());
    out.push(format!(
        r#"<text class="xp-pct number" x="{tx}" y="83.8" text-anchor="{anchor}">{pct_val}%</text>"#
    ));
    out
}

fn decay_meter(decay_pct: i64, streak: u64) -> Vec<String> {
    let dec = decay_pct.min(DECAY_MAX);
    let st = if dec < 0 { streak } else { 0 };
    let (left, track, bar_y) = (TILES_X + 10, DECAY_WIDTH - 20, DECAY_Y + 28);
    let (
        heading,
        tone,
        strip_cls,
        bar_w,
        status,
        has_grad,
        has_rain,
        has_shimmer,
        has_glow,
        has_pulse,
    ) = if dec < 0 && st >= 2 {
        let (tone_num, rain, shimmer, glow, pulse) = if st >= 1_000_000 {
            (9, true, true, true, true)
        } else if st >= 1_000 {
            (8, true, true, true, false)
        } else if st >= 365 {
            (7, false, true, true, false)
        } else if st >= 100 {
            (6, false, true, true, false)
        } else if st >= 69 {
            (5, false, true, true, false)
        } else if st >= 30 {
            (4, false, true, false, false)
        } else if st >= 10 {
            (3, false, true, false, false)
        } else if st >= 5 {
            (2, false, false, false, false)
        } else {
            (1, false, false, false, false)
        };
        (
            "🔥 Pet streak",
            format!("streak-{tone_num}"),
            format!("decay-strip streak-strip-{tone_num}"),
            track,
            format!("{} · {} Pet Streak", decay_text(dec), streak_days_text(st)),
            !rain,
            rain,
            shimmer,
            glow,
            pulse,
        )
    } else if dec < 0 {
        (
            "Pet boost",
            "boost-1".to_owned(),
            "decay-strip".to_owned(),
            track,
            format!("{} · Boost", decay_text(dec)),
            false,
            false,
            false,
            false,
            false,
        )
    } else {
        let bw =
            (f64::from(track) * ((DECAY_MAX - dec) as f64) / (DECAY_MAX as f64)).round() as i32;
        let status_txt = if dec == 0 {
            "×1.0 · Full XP".to_owned()
        } else if dec == DECAY_MAX {
            "×0.0 · Dormant (feed to reopen)".to_owned()
        } else if dec == 1 {
            format!("{} · 1 day to ×1.0", decay_text(dec))
        } else {
            format!("{} · {dec} days to ×1.0", decay_text(dec))
        };
        (
            "Pet decay",
            format!("decay-{dec}"),
            "decay-strip".to_owned(),
            bw,
            status_txt,
            false,
            false,
            false,
            false,
            false,
        )
    };

    let fit_attr = fit_text_attrs(&status, 14.0, f64::from(track - 150), true);
    if bar_w <= 0 {
        return vec![
            format!(
                r#"<rect class="{strip_cls}" x="{:.1}" y="{:.1}" width="{}" height="45" rx="6"/>"#,
                f64::from(TILES_X) + 0.5,
                f64::from(DECAY_Y) + 0.5,
                DECAY_WIDTH - 1
            ),
            line_svg(
                left,
                DECAY_Y + 19,
                heading,
                "head",
                490.0,
                14.0,
                "",
                "",
                false,
                None,
            ),
            format!(
                r#"<text class="decay-status {tone}" x="{}" y="{}" text-anchor="end"{fit_attr}>{}</text>"#,
                left + track,
                DECAY_Y + 19,
                escape_xml(&status)
            ),
            format!(
                r#"<rect class="track" x="{left}" y="{bar_y}" width="{track}" height="8" rx="4"/>"#
            ),
            format!(
                r#"<rect class="decay-fill {tone}" x="{left}" y="{bar_y}" width="0" height="8" rx="4"/>"#
            ),
        ];
    }

    let mut defs = format!(
        r#"<clipPath id="boost-clip"><rect x="{left}" y="{bar_y}" width="{bar_w}" height="8" rx="4"/></clipPath>"#
    );
    let mut fill_url: Option<&str> = None;
    if has_rain {
        let mut stops = String::new();
        for (i, c) in RAINBOW.iter().enumerate() {
            let _ = write!(
                stops,
                r#"<stop offset="{}" stop-color="{c}"/>"#,
                fmt_g((i as f64) / 7.0)
            );
        }
        let _ = write!(
            defs,
            r#"<linearGradient id="boost-rain" gradientUnits="userSpaceOnUse" x1="{left}" x2="{}" y1="0" y2="0" spreadMethod="repeat">{stops}</linearGradient>"#,
            left + 300
        );
        fill_url = Some("url(#boost-rain)");
    } else if has_grad {
        let tn = tone.split('-').nth(1).unwrap_or("1");
        let _ = write!(
            defs,
            r#"<linearGradient id="boost-grad" x1="0" y1="0" x2="1" y2="0"><stop offset="0" class="sg-{tn}a"/><stop offset="1" class="sg-{tn}b"/></linearGradient>"#
        );
        fill_url = Some("url(#boost-grad)");
    }
    let is_boost = dec < 0;
    let is_decaying = dec > 0;
    if is_boost {
        defs.push_str(r##"<pattern id="boost-chev" width="24" height="8" patternUnits="userSpaceOnUse"><path d="M0 0 L6 0 L10 4 L6 8 L0 8 L4 4 Z M12 0 L18 0 L22 4 L18 8 L12 8 L16 4 Z" fill="#fff" fill-opacity=".22"/></pattern><linearGradient id="boost-shine"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".62"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>"##);
    } else if is_decaying {
        defs.push_str(r##"<pattern id="decay-warn" width="16" height="8" patternUnits="userSpaceOnUse"><path d="M0 8 L8 0 L12 0 L4 8 Z M8 8 L16 0 L16 4 L12 8 Z M0 0 L4 0 L0 4 Z" fill="#fff" fill-opacity=".18"/></pattern>"##);
    } else {
        defs.push_str(r##"<linearGradient id="decay-calm-grad"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".38"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>"##);
    }
    if has_glow {
        defs.push_str(r#"<filter id="boost-glow" x="-10%" y="-150%" width="120%" height="400%"><feGaussianBlur stdDeviation="2.5"/></filter>"#);
    }
    let fill_attr = fill_url.map_or_else(String::new, |u| format!(r#" fill="{u}""#));
    let mut parts = vec![
        format!("<defs>{defs}</defs>"),
        format!(
            r#"<rect class="{strip_cls}" x="{:.1}" y="{:.1}" width="{}" height="45" rx="6"/>"#,
            f64::from(TILES_X) + 0.5,
            f64::from(DECAY_Y) + 0.5,
            DECAY_WIDTH - 1
        ),
        line_svg(
            left,
            DECAY_Y + 19,
            heading,
            "head",
            490.0,
            14.0,
            "",
            "",
            false,
            None,
        ),
        format!(
            r#"<text class="decay-status {tone}" x="{}" y="{}" text-anchor="end"{fit_attr}>{}</text>"#,
            left + track,
            DECAY_Y + 19,
            escape_xml(&status)
        ),
        format!(
            r#"<rect class="track" x="{left}" y="{bar_y}" width="{track}" height="8" rx="4"/>"#
        ),
    ];
    if has_glow {
        let gcls = if has_pulse { "fx move pulse" } else { "fx" };
        parts.push(format!(r#"<rect class="{gcls}" x="{left}" y="{bar_y}" width="{bar_w}" height="8" rx="4"{fill_attr} filter="url(#boost-glow)"/>"#));
    }
    parts.push(format!(r#"<rect class="decay-fill {tone}" x="{left}" y="{bar_y}" width="{bar_w}" height="8" rx="4"{fill_attr}/>"#));
    let mut layers = String::new();
    if has_rain {
        let _ = write!(
            layers,
            r#"<rect class="move rain" x="{left}" y="{bar_y}" width="900" height="8" fill="url(#boost-rain)"/>"#
        );
    }
    if is_boost {
        let dur = if st >= 1000 {
            "0.8s"
        } else if st >= 10 {
            "0.95s"
        } else if st >= 2 {
            "1.15s"
        } else {
            "1.4s"
        };
        let sweep_cls = if has_shimmer {
            "move boost-shine"
        } else {
            "boost-surge"
        };
        let _ = write!(
            layers,
            r##"<rect class="boost-chev" style="animation-duration:{dur}" x="{}" y="{bar_y}" width="{}" height="8" fill="url(#boost-chev)"/><rect class="gloss" x="{left}" y="{}" width="{bar_w}" height="2.5" fill="#fff" fill-opacity=".32"/><rect class="{sweep_cls}" x="{}" y="{bar_y}" width="84" height="8" fill="url(#boost-shine)"/>"##,
            left - 24,
            bar_w + 48,
            bar_y + 1,
            left - 84
        );
    } else if is_decaying {
        let _ = write!(
            layers,
            r##"<rect class="decay-warn" x="{}" y="{bar_y}" width="{}" height="8" fill="url(#decay-warn)"/><rect class="gloss" x="{left}" y="{}" width="{bar_w}" height="2.2" fill="#fff" fill-opacity=".22"/>"##,
            left - 16,
            bar_w + 32,
            bar_y + 1
        );
    } else {
        let _ = write!(
            layers,
            r##"<rect class="gloss" x="{left}" y="{}" width="{bar_w}" height="2.2" fill="#fff" fill-opacity=".24"/><rect class="decay-calm" x="{}" y="{bar_y}" width="90" height="8" fill="url(#decay-calm-grad)"/>"##,
            bar_y + 1,
            left - 90
        );
    }
    parts.push(format!(
        r#"<g class="fx" clip-path="url(#boost-clip)">{layers}</g>"#
    ));
    parts
}

/// Pick the CSS ratio class (`lines-r0`..`lines-r5`) for `[added, removed]` code lines.
#[must_use]
pub fn lines_ratio_class(added: u128, removed: u128) -> &'static str {
    let total = added.saturating_add(removed);
    if total == 0 {
        return "lines-r0";
    }
    let pct = added.saturating_mul(100) / total;
    if pct >= 90 {
        "lines-r5"
    } else if pct >= 70 {
        "lines-r4"
    } else if pct >= 45 {
        "lines-r3"
    } else if pct >= 20 {
        "lines-r2"
    } else {
        "lines-r1"
    }
}

fn lines_meter(lines: [u128; 2]) -> Vec<String> {
    let [added, removed] = lines;
    let total = added.saturating_add(removed);
    let (left, track) = (TILES_X + 10, DECAY_WIDTH - 20);
    let ratio_cls = lines_ratio_class(added, removed);
    let status = format!("{} · Code bonus", lines_bonus_text(added, removed));
    let status_attr =
        fit_width(&status, 14.0, f64::from(track - 170)).map_or_else(String::new, |w| {
            format!(
                r#" textLength="{}" lengthAdjust="spacingAndGlyphs""#,
                fmt_g(w)
            )
        });
    let diff_el = if total == 0 {
        format!(
            r#"<text class="muted lines-diff {ratio_cls}" x="{left}" y="{}">No code lines counted yet</text>"#,
            LINES_Y + 35
        )
    } else {
        let add_txt = format!(
            "+{} added",
            format_readable_u128(added, 1_000_000_000_000)
        );
        let del_txt = format!(
            "−{} removed",
            format_readable_u128(removed, 1_000_000_000_000)
        );
        let diff_attr = fit_width(&format!("{add_txt} · {del_txt}"), 12.0, 285.0).map_or_else(
            String::new,
            |w| {
                format!(
                    r#" textLength="{}" lengthAdjust="spacingAndGlyphs""#,
                    fmt_g(w)
                )
            },
        );
        format!(
            r#"<text class="muted lines-diff {ratio_cls}" x="{left}" y="{}"{diff_attr}><tspan class="diff-add">{}</tspan> · <tspan class="diff-del">{}</tspan></text>"#,
            LINES_Y + 35,
            escape_xml(&add_txt),
            escape_xml(&del_txt)
        )
    };
    let total_txt = if total == 1 {
        "Total lines modified: 1 line".to_owned()
    } else {
        format!(
            "Total lines modified: {} lines",
            format_readable_u128(total, 1_000_000_000_000)
        )
    };
    let tot_attr = fit_width(&total_txt, 12.0, 270.0).map_or_else(String::new, |w| {
        format!(
            r#" textLength="{}" lengthAdjust="spacingAndGlyphs""#,
            fmt_g(w)
        )
    });
    let bar_y = LINES_Y + 43;
    let mut defs = format!(
        r#"<clipPath id="lines-clip"><rect x="{left}" y="{bar_y}" width="{track}" height="8" rx="4"/></clipPath>"#
    );
    let mut bar_parts = vec![format!(
        r#"<rect class="track" x="{left}" y="{bar_y}" width="{track}" height="8" rx="4"/>"#
    )];
    if total > 0 {
        let add_w = if added == 0 {
            0
        } else if removed == 0 {
            track
        } else {
            ((track as u128).saturating_mul(added) + total / 2)
                .checked_div(total)
                .unwrap_or(0)
                .clamp(2, (track - 2) as u128) as i32
        };
        let del_w = track - add_w;
        let mut segs = String::new();
        if add_w > 0 {
            let _ = write!(
                segs,
                r#"<rect class="diff-add" x="{left}" y="{bar_y}" width="{add_w}" height="8"/>"#
            );
        }
        if del_w > 0 {
            let _ = write!(
                segs,
                r#"<rect class="diff-del" x="{}" y="{bar_y}" width="{del_w}" height="8"/>"#,
                left + add_w
            );
        }
        let mut fx_layers = format!(
            r##"<rect class="gloss" x="{left}" y="{}" width="{track}" height="2.2" fill="#fff" fill-opacity=".26"/>"##,
            bar_y + 1
        );
        if add_w >= 16 {
            let w_r = (add_w / 2).clamp(36, 84);
            let _ = write!(
                defs,
                r##"<clipPath id="lines-add-clip"><rect x="{left}" y="{bar_y}" width="{add_w}" height="8"/></clipPath><linearGradient id="lines-pulse-r"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".68" stop-color="#fff" stop-opacity=".46"/><stop offset=".9" stop-color="#fff" stop-opacity=".82"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>"##
            );
            let x0 = left - w_r;
            let pts_r = format!(
                "{x0},{} {},{bar_y} {},{bar_y} {},{}",
                bar_y + 8,
                x0 + 4,
                x0 + w_r,
                x0 + w_r - 4,
                bar_y + 8
            );
            let _ = write!(
                fx_layers,
                r#"<g clip-path="url(#lines-add-clip)"><polygon class="lines-stream" style="--dx:{}px" points="{pts_r}" fill="url(#lines-pulse-r)"/></g>"#,
                add_w + w_r
            );
        }
        if del_w >= 16 {
            let w_l = (del_w / 2).clamp(36, 84);
            let _ = write!(
                defs,
                r##"<clipPath id="lines-del-clip"><rect x="{}" y="{bar_y}" width="{del_w}" height="8"/></clipPath><linearGradient id="lines-pulse-l"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".1" stop-color="#fff" stop-opacity=".82"/><stop offset=".32" stop-color="#fff" stop-opacity=".46"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>"##,
                left + add_w
            );
            let x0 = left + track;
            let pts_l = format!(
                "{},{by8} {x0},{bar_y} {},{bar_y} {},{by8}",
                x0 + 4,
                x0 + w_l - 4,
                x0 + w_l,
                by8 = bar_y + 8
            );
            let _ = write!(
                fx_layers,
                r#"<g clip-path="url(#lines-del-clip)"><polygon class="lines-stream" style="--dx:-{}px" points="{pts_l}" fill="url(#lines-pulse-l)"/></g>"#,
                del_w + w_l
            );
        }
        if add_w >= 4 && del_w >= 4 {
            let _ = write!(
                fx_layers,
                r##"<rect class="lines-seam" x="{}" y="{bar_y}" width="2" height="8" fill="#fff"/>"##,
                left + add_w - 1
            );
        }
        bar_parts.push(format!(r#"<g class="lines-bar {ratio_cls}" clip-path="url(#lines-clip)">{segs}<g class="fx">{fx_layers}</g></g>"#));
    }
    let mut out = vec![
        format!(
            r#"<rect class="lines-strip" x="{:.1}" y="{:.1}" width="{}" height="{}" rx="6"/>"#,
            f64::from(TILES_X) + 0.5,
            f64::from(LINES_Y) + 0.5,
            DECAY_WIDTH - 1,
            LINES_H - 1
        ),
        line_svg(
            left,
            LINES_Y + 19,
            "💻 Code lines",
            "head",
            180.0,
            14.0,
            "",
            "",
            false,
            None,
        ),
        format!(
            r#"<text class="lines-status lines-accent {ratio_cls}" x="{}" y="{}" text-anchor="end"{status_attr}>{}</text>"#,
            left + track,
            LINES_Y + 19,
            escape_xml(&status)
        ),
        diff_el,
        format!(
            r#"<text class="muted lines-total" x="{}" y="{}" text-anchor="end"{tot_attr}>{}</text>"#,
            left + track,
            LINES_Y + 35,
            escape_xml(&total_txt)
        ),
        format!("<defs>{defs}</defs>"),
    ];
    out.extend(bar_parts);
    out
}

fn is_fallback_snack(action: &str, treat: &str) -> bool {
    action == "code" && !treat.is_empty() && treat != "🍝"
}

fn valid_when_key(when: Option<f64>) -> f64 {
    when.filter(|w| w.is_finite()).unwrap_or(f64::INFINITY)
}

fn seed_top(state: &PetState) -> Vec<VisitRow> {
    let source = state.top.as_deref().unwrap_or(state.recent.as_slice());
    let zero = PetNum::zero();
    let mut valid: Vec<VisitRow> = source
        .iter()
        .filter(|r| {
            r.xp.is_some()
                && r.pure_xp.as_ref().is_some_and(|p| !p.is_zero())
                && !is_fallback_snack(&r.action, &r.treat)
        })
        .cloned()
        .collect();
    valid.sort_by(|a, b| {
        b.pure_xp
            .as_ref()
            .unwrap_or(&zero)
            .cmp(a.pure_xp.as_ref().unwrap_or(&zero))
            .then_with(|| {
                b.xp.as_ref()
                    .unwrap_or(&zero)
                    .cmp(a.xp.as_ref().unwrap_or(&zero))
            })
            .then_with(|| valid_when_key(a.when).total_cmp(&valid_when_key(b.when)))
    });
    valid.truncate(RECENT_MAX);
    valid
}

fn legacy_top(state: &PetState) -> Vec<VisitRow> {
    let zero = PetNum::zero();
    let mut rows: Vec<VisitRow> = state
        .recent
        .iter()
        .filter(|r| {
            r.xp.as_ref().is_some_and(|v| !v.is_zero()) && !is_fallback_snack(&r.action, &r.treat)
        })
        .cloned()
        .collect();
    rows.sort_by(|a, b| {
        b.xp.as_ref()
            .unwrap_or(&zero)
            .cmp(a.xp.as_ref().unwrap_or(&zero))
            .then_with(|| valid_when_key(a.when).total_cmp(&valid_when_key(b.when)))
    });
    rows.truncate(RECENT_MAX);
    rows
}

fn render_visitor(
    state: &PetState,
    i: usize,
    entry: &VisitRow,
    ranked: bool,
    has_ultra: &mut bool,
) -> Vec<String> {
    let owner = state.owner.as_deref();
    let grade = entry.grade.or_else(|| {
        if owner.is_some_and(|o| o == entry.login) {
            state.rank
        } else {
            None
        }
    });
    let gcls = grade_class(grade);
    let login_cls = if gcls.is_empty() {
        "who who-muted".to_owned()
    } else {
        format!("who {gcls}")
    };
    let given = if ranked {
        entry.pure_xp.as_ref().or(entry.xp.as_ref())
    } else {
        entry.xp.as_ref()
    };
    let ccls = crit_style(entry.crit);
    let lead_mark = if ranked {
        match i {
            0 => "🥇".to_owned(),
            1 => "🥈".to_owned(),
            2 => "🥉".to_owned(),
            _ => format!(r#"<tspan class="rank-num">#{}</tspan>"#, i + 1),
        }
    } else if FOODS.contains(&entry.treat.as_str())
        || SPORTS.contains(&entry.treat.as_str())
        || matches!(entry.treat.as_str(), "🍖" | "🎾" | "🍝")
    {
        entry.treat.clone()
    } else {
        match entry.action.as_str() {
            "play" => "🎾".to_owned(),
            "code" => "🍝".to_owned(),
            _ => "🍖".to_owned(),
        }
    };
    let gave = given.map_or_else(
        || "–".to_owned(),
        |v| format!("+{} XP", format_petnum(v, 1_000_000)),
    );
    let when_txt = entry.when.map_or_default(visit_date);
    let x = TILES_X + (BOARD_W + TILE_GAP) * ((i % 2) as i32);
    let top = VISITORS_Y + 10 + BOARD_ROW * ((i / 2) as i32);
    let date_x = x + BOARD_W - 4 - DATE_W;
    let xp_x = if when_txt.is_empty() {
        x + BOARD_W - 10
    } else {
        date_x - 8
    };
    let gave_est = est_text_px(&gave, 12.0, true);
    let max_xp_room = if when_txt.is_empty() {
        GAVE_W + 82.0
    } else {
        GAVE_W + 50.0
    };
    let xp_room = gave_est.clamp(GAVE_W, max_xp_room);
    let gave_used = xp_room.min(gave_est + 4.0);
    let name_x = x + 29;
    let avail_name_px = (f64::from(xp_x) - gave_used - f64::from(name_x) - 6.0).max(36.0);
    let fit_attr = fit_text_attrs(&gave, 12.0, xp_room, true);
    let tile_cls = if ccls.is_empty() {
        "tile".to_owned()
    } else {
        format!("tile tile-{ccls}")
    };
    let gave_cls = if ccls.is_empty() {
        "gave diff-add".to_owned()
    } else {
        format!("gave crit-{ccls}")
    };

    let mut parts = Vec::new();
    if ccls == "ultra" {
        *has_ultra = true;
        let cid = format!("uclip-{}-{i}", if ranked { "t" } else { "r" });
        let s1x = if when_txt.is_empty() {
            x + BOARD_W - 9
        } else {
            date_x - 5
        };
        let (s1y, s2x, s2y) = (top + 5, x + 6, top + 21);
        parts.push(format!(r#"<defs><clipPath id="{cid}"><rect x="{:.1}" y="{:.1}" width="{}" height="25" rx="6"/></clipPath></defs>"#, f64::from(x) + 0.5, f64::from(top) + 0.5, BOARD_W - 1));
        parts.push(format!(r#"<rect class="fx" x="{:.1}" y="{:.1}" width="{}" height="25" rx="6" fill="none" stroke="url(#ultra-stroke)" stroke-width="2.2" opacity=".45" filter="url(#ultra-glow)"/>"#, f64::from(x) + 0.5, f64::from(top) + 0.5, BOARD_W - 1));
        parts.push(format!(
            r#"<rect class="{tile_cls}" x="{:.1}" y="{:.1}" width="{}" height="25" rx="6"/>"#,
            f64::from(x) + 0.5,
            f64::from(top) + 0.5,
            BOARD_W - 1
        ));
        parts.push(format!(
            r#"<g class="fx" clip-path="url(#{cid})"><polygon class="move ultra-shine" points="{},{top} {},{top} {},{} {},{}" fill="url(#ultra-sheen)"/><path class="move spark ultra-star" d="M{s1x},{} L{},{} L{},{s1y} L{},{} L{s1x},{} L{},{} L{},{s1y} L{},{} Z"/><path class="move spark ultra-star" style="animation-delay:-.8s" d="M{s2x},{} L{},{} L{},{s2y} L{},{} L{s2x},{} L{},{} L{},{s2y} L{},{} Z"/></g>"#,
            x - 52, x - 16, x - 32, top + 26, x - 68, top + 26,
            f64::from(s1y) - 3.5, s1x + 1, s1y - 1, f64::from(s1x) + 3.5, s1x + 1, s1y + 1, f64::from(s1y) + 3.5, s1x - 1, s1y + 1, f64::from(s1x) - 3.5, s1x - 1, s1y - 1,
            f64::from(s2y) - 2.6, f64::from(s2x) + 0.75, f64::from(s2y) - 0.75, f64::from(s2x) + 2.6, f64::from(s2x) + 0.75, f64::from(s2y) + 0.75, f64::from(s2y) + 2.6, f64::from(s2x) - 0.75, f64::from(s2y) + 0.75, f64::from(s2x) - 2.6, f64::from(s2x) - 0.75, f64::from(s2y) - 0.75
        ));
    } else {
        parts.push(format!(
            r#"<rect class="{tile_cls}" x="{:.1}" y="{:.1}" width="{}" height="25" rx="6"/>"#,
            f64::from(x) + 0.5,
            f64::from(top) + 0.5,
            BOARD_W - 1
        ));
    }
    let user_short = short_login(&format!("@{}", entry.login), 12.0, avail_name_px);
    let name_fit = fit_text_attrs(&user_short, 12.0, avail_name_px, true);
    let nclip = format!("nclip-{}-{i}", if ranked { "t" } else { "r" });
    parts.push(format!(
        r#"<defs><clipPath id="{nclip}"><rect x="{name_x}" y="{top}" width="{}" height="25"/></clipPath></defs>"#,
        fmt_g(avail_name_px)
    ));
    parts.push(format!(
        r#"<text class="muted who" x="{}" y="{}">{lead_mark}</text>"#,
        x + 9,
        top + 17
    ));
    parts.push(format!(
        r#"<text class="{login_cls}" x="{name_x}" y="{}" clip-path="url(#{nclip})"{name_fit}>{}</text>"#,
        top + 17,
        escape_xml(&user_short)
    ));
    parts.push(format!(
        r#"<text class="{gave_cls}" x="{xp_x}" y="{}" text-anchor="end"{fit_attr}>{}</text>"#,
        top + 17,
        escape_xml(&gave)
    ));
    if !when_txt.is_empty() {
        if let Some((day_mon, year)) = when_txt.rsplit_once('/') {
            let box_mid = date_x + DATE_W / 2;
            parts.push(format!(
                r#"<rect class="date-box" x="{:.1}" y="{:.1}" width="{}" height="19" rx="4"/>"#,
                f64::from(date_x) + 0.5,
                f64::from(top) + 3.5,
                DATE_W - 1
            ));
            parts.push(format!(r#"<text class="muted visit-day" x="{box_mid}" y="{}" text-anchor="middle">{day_mon}</text>"#, top + 11));
            parts.push(format!(r#"<text class="muted visit-year" x="{box_mid}" y="{}" text-anchor="middle">{year}</text>"#, top + 20));
        }
    }
    parts
}

/// Render the full README Virtual Pet SVG card (`pet.svg`).
#[must_use]
pub fn render(
    data: &EngineData,
    state: &PetState,
    now: f64,
    payout_decay: Option<i64>,
    payout_streak: Option<u64>,
) -> String {
    let xp = &state.xp;
    let lv = level_pet(xp);
    let (_, stage_idx) = stage_cycle_exact(data, &lv);
    let evo = &data.stages[stage_idx];

    let (done, pct, span, cur_xp, need_xp) =
        if let (false, PetNum::Int(x_b), PetNum::Int(l_b)) = (state.xp_approx, xp, &lv) {
            let low = l_b.mul(l_b).mul_u64(10);
            let l1 = l_b.add_u64(1);
            let high = l1.mul(&l1).mul_u64(10);
            let raw_sp = high.sub_sat(&low);
            let sp = if raw_sp.is_zero() {
                crate::bignum::BigUint::from_u128(1)
            } else {
                raw_sp
            };
            let cur = x_b.sub_sat(&low);
            let need = high.sub_sat(x_b);
            let done_bp = cur.mul_u64(10_000).div_small_quot(&sp, 10_000);
            let d = ((done_bp as f64) / 10_000.0).min(1.0);
            let p = if cur.is_zero() {
                0
            } else {
                cur.mul_u64(200).add(&sp).div_small_quot(&sp.mul_u64(2), 99) as i32
            };
            (
                d,
                p,
                PetNum::from_big(sp),
                PetNum::from_big(cur),
                PetNum::from_big(need),
            )
        } else {
            let d = stage_progress(data, &lv);
            let p = ((100.0 * d).round() as i32).clamp(0, 99);
            let sp = lv.mul_u128(20);
            let num_done = (d * 10_000.0).round() as u128;
            let cur = if num_done > 0 {
                sp.mul_u128(num_done).div_u128(10_000)
            } else {
                PetNum::zero()
            };
            let need = sp.sub_num(&cur);
            (d, p, sp, cur, need)
        };

    let tier = hunger(state.last_fed, now);
    let feeling = tier.map_or("Waiting for its first snack", |t| evo.moods[t].as_str());
    let today = (now.floor() as i64).div_euclid(86_400);
    let dec = payout_decay.unwrap_or_else(|| state.decay_state.current_decay(today));
    let st = if dec < 0 {
        payout_streak.unwrap_or_else(|| state.decay_state.current_streak(today))
    } else {
        0
    };
    let glow = tier.map_or(0.6, |t| [1.0, 0.85, 0.6, 0.4][t]);

    let badge_refs: Vec<(&str, i64)> = state.badges.iter().map(|(k, v)| (k.as_str(), *v)).collect();
    let mult = if state.owner.is_some() {
        let base_m = multiplier_sci(state.score, state.seen);
        let b_mult = (badges_bonus_num(&badge_refs) as f64) / (BADGE_ONE as f64);
        times_sci(base_m.mul_f64(b_mult))
    } else {
        "×1.0".to_owned()
    };
    let grows = if state.owner.is_some() {
        "'s GitHub activity sets the multiplier; visitors bring their own rank"
    } else {
        "Grows when it's fed; visitors' rank and contributions multiply their XP"
    };

    let shown = &state.recent[..state.recent.len().min(RECENT_MAX)];
    let mut top_shown = seed_top(state);
    if top_shown.is_empty() {
        top_shown = legacy_top(state);
    }
    let has_top = !shown.is_empty() && !top_shown.is_empty();
    let recent_heading = if shown.is_empty() {
        "Nobody has visited yet. Open an issue titled pet: feed".to_owned()
    } else {
        format!(
            "🐾 Last {} visitor{}",
            shown.len(),
            if shown.len() > 1 { "s" } else { "" }
        )
    };

    let mut has_ultra = false;
    let mut recent_items = Vec::new();
    for (i, entry) in shown.iter().enumerate() {
        recent_items.extend(render_visitor(state, i, entry, false, &mut has_ultra));
    }
    let board_section = if has_top {
        let mut top_items = Vec::new();
        for (i, entry) in top_shown.iter().enumerate() {
            top_items.extend(render_visitor(state, i, entry, true, &mut has_ultra));
        }
        let dots = |on: usize| {
            format!(
                r#"<g class="board-dots" aria-hidden="true"><circle class="board-dot{}" cx="602" cy="{}" r="2.5"/><circle class="board-dot{}" cx="611" cy="{}" r="2.5"/></g>"#,
                if on == 0 { "-on" } else { "" },
                VISITORS_Y - 5,
                if on == 1 { "-on" } else { "" },
                VISITORS_Y - 5
            )
        };
        let mut s = vec![
            r#"<g class="board-page board-recent">"#.to_owned(),
            line_svg(
                26,
                VISITORS_Y,
                &recent_heading,
                "head",
                440.0,
                14.0,
                "",
                "",
                false,
                None,
            ),
            dots(0),
            format!(
                r#"<text class="muted board-hint" x="614" y="{VISITORS_Y}" text-anchor="end">Top 10 on the website</text>"#
            ),
        ];
        s.extend(recent_items);
        s.push("</g>".to_owned());
        s.push(r#"<g class="board-page board-top">"#.to_owned());
        s.push(line_svg(
            26,
            VISITORS_Y,
            &format!(
                "🏆 Top {} visit{}",
                top_shown.len(),
                if top_shown.len() > 1 { "s" } else { "" }
            ),
            "head",
            550.0,
            14.0,
            "",
            "",
            false,
            None,
        ));
        s.push(dots(1));
        s.extend(top_items);
        s.push("</g>".to_owned());
        s
    } else {
        let mut s = vec![line_svg(
            26,
            VISITORS_Y,
            &recent_heading,
            "head",
            588.0,
            14.0,
            "",
            "",
            false,
            None,
        )];
        s.extend(recent_items);
        s
    };

    let lv_txt = format_petnum(&lv, 1_000_000_000);
    let next_lv_txt = format_petnum(&lv.add_num(&PetNum::from_u128(1)), 1_000_000_000);
    let need_txt = format_petnum(&need_xp, 1_000_000_000_000);
    let xp_left = if next_lv_txt == lv_txt {
        format!("{need_txt} XP left")
    } else {
        format!("{need_txt} XP to level {next_lv_txt}")
    };
    let lv_bonus_txt = bonus_text(data, &lv);

    let mut tiles = Vec::with_capacity(18);
    let xp_exact = format_petnum(xp, 1_000_000_000_000);
    for (x, y, key, val) in [
        (TILES_X, TILES_Y, "✨ Total XP farmed", xp_exact.as_str()),
        (
            TILES_X + TILE_W + TILE_GAP,
            TILES_Y,
            "📈 Level bonus",
            lv_bonus_txt.as_str(),
        ),
        (
            TILES_X,
            TILES_Y + TILE_H + TILE_GAP,
            "⚡ XP multiplier",
            mult.as_str(),
        ),
    ] {
        tiles.push(format!(
            r#"<rect class="tile" x="{:.1}" y="{:.1}" width="{}" height="{}" rx="7"/>"#,
            f64::from(x) + 0.5,
            f64::from(y) + 0.5,
            TILE_W - 1,
            TILE_H - 1
        ));
        tiles.push(line_svg(
            x + 12,
            y + 18,
            key,
            "key",
            f64::from(TILE_W - 24),
            11.0,
            "",
            "",
            false,
            None,
        ));
        tiles.push(line_svg(
            x + 12,
            y + 39,
            val,
            "value",
            f64::from(TILE_W - 24),
            16.5,
            "",
            "",
            false,
            None,
        ));
    }
    let (bx, by) = (TILES_X + TILE_W + TILE_GAP, TILES_Y + TILE_H + TILE_GAP);
    let mid = bx + TILE_W / 2;
    let half_w = f64::from(TILE_W / 2 - 22);
    tiles.push(format!(
        r#"<rect class="tile" x="{:.1}" y="{:.1}" width="{}" height="{}" rx="7"/>"#,
        f64::from(bx) + 0.5,
        f64::from(by) + 0.5,
        TILE_W - 1,
        TILE_H - 1
    ));
    tiles.push(line_svg(
        bx + 12,
        by + 18,
        "🍖 Fed",
        "key",
        half_w,
        11.0,
        "",
        "",
        false,
        None,
    ));
    tiles.push(line_svg(
        bx + 12,
        by + 39,
        &format_readable_u128(state.feeds, 1_000_000),
        "value",
        half_w,
        16.5,
        "",
        "",
        false,
        None,
    ));
    tiles.push(format!(
        r#"<line class="tile-div" x1="{mid}" y1="{}" x2="{mid}" y2="{}"/>"#,
        by + 8,
        by + TILE_H - 8
    ));
    tiles.push(line_svg(
        mid + 12,
        by + 18,
        "🎾 Played",
        "key",
        half_w,
        11.0,
        "",
        "",
        false,
        None,
    ));
    tiles.push(line_svg(
        mid + 12,
        by + 39,
        &format_readable_u128(state.plays, 1_000_000),
        "value",
        half_w,
        16.5,
        "",
        "",
        false,
        None,
    ));

    let board_rows = shown.len().div_ceil(2).max(if has_top {
        top_shown.len().div_ceil(2)
    } else {
        0
    }) as i32;
    let height = if shown.is_empty() {
        VISITORS_Y + 20
    } else {
        VISITORS_Y + BOARD_ROW * board_rows + 20
    };
    let decay_note = if dec != 0 {
        format!(" Activity multiplier {}.", decay_text(dec))
    } else {
        String::new()
    };
    let badge = cycle_badge(lv.to_scinum());
    let (cycle_parts, pill_w) = cycle_pill(&lv);
    let name_w = if pill_w > 0 {
        f64::from(486 - pill_w - 10)
    } else {
        490.0
    };
    let owner_lead = state
        .owner
        .as_deref()
        .map_or_else(String::new, |o| format!("@{o}"));

    let mut out = String::with_capacity(14_000);
    let _ = writeln!(
        out,
        r#"<svg xmlns="http://www.w3.org/2000/svg" width="640" height="{height}" viewBox="0 0 640 {height}" role="img">"#
    );
    let badge_suffix = if badge.is_empty() {
        String::new()
    } else {
        format!(" ({})", escape_xml(&badge))
    };
    let _ = writeln!(
        out,
        "<title>README pet: {}{badge_suffix}, level {}, {pct}% to next level. {}{}</title>",
        escape_xml(&evo.name),
        escape_xml(&lv_txt),
        escape_xml(feeling),
        escape_xml(&decay_note)
    );
    let _ = writeln!(out, "<style>{PET_STYLE}{}</style>", rank_css(data));
    if has_ultra {
        out.push_str(r##"<defs><linearGradient id="ultra-stroke" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#06b6d4"/><stop offset=".25" stop-color="#8b5cf6"/><stop offset=".5" stop-color="#ec4899"/><stop offset=".75" stop-color="#f59e0b"/><stop offset="1" stop-color="#10b981"/></linearGradient><linearGradient id="ultra-bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" class="ultra-bg-a"/><stop offset=".55" class="ultra-bg-b"/><stop offset="1" class="ultra-bg-c"/></linearGradient><linearGradient id="ultra-sheen" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".42"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient><filter id="ultra-glow" x="-6%" y="-40%" width="112%" height="180%"><feGaussianBlur stdDeviation="1.6"/></filter></defs>"##);
        out.push('\n');
    }
    let _ = writeln!(
        out,
        r#"<rect class="surface" x="0.5" y="0.5" width="639" height="{}" rx="10"/>"#,
        height - 1
    );
    for p in portrait(data, stage_idx) {
        let _ = writeln!(out, "{p}");
    }
    let _ = writeln!(
        out,
        "{}",
        line_svg(
            128,
            38,
            &format!("{} · level {lv_txt}", evo.name),
            "name",
            name_w,
            18.0,
            "",
            "",
            false,
            None
        )
    );
    for p in cycle_parts {
        let _ = writeln!(out, "{p}");
    }
    let _ = writeln!(
        out,
        "{}",
        line_svg(
            128,
            58,
            feeling,
            "",
            490.0,
            15.0,
            "",
            "",
            evo.native && tier.is_some(),
            None
        )
    );
    for p in meter(data, &lv, done, glow, pct) {
        let _ = writeln!(out, "{p}");
    }
    let _ = writeln!(
        out,
        "{}",
        line_svg(
            128,
            107,
            &format!(
                "{} / {} XP",
                format_petnum(&cur_xp, 1_000_000_000_000),
                format_petnum(&span, 1_000_000_000_000)
            ),
            "muted xp-meta",
            270.0,
            12.0,
            "",
            "",
            false,
            None
        )
    );
    let _ = writeln!(
        out,
        "{}",
        line_svg(
            614,
            107,
            &xp_left,
            "muted xp-meta",
            202.0,
            12.0,
            "",
            "",
            false,
            Some("end")
        )
    );
    for p in tiles {
        let _ = writeln!(out, "{p}");
    }
    for p in decay_meter(dec, st) {
        let _ = writeln!(out, "{p}");
    }
    for p in lines_meter(state.lines) {
        let _ = writeln!(out, "{p}");
    }
    let _ = writeln!(
        out,
        "{}",
        line_svg(
            26,
            GROWS_Y,
            grows,
            "muted",
            588.0,
            13.0,
            &owner_lead,
            grade_class(state.rank),
            false,
            None
        )
    );
    let _ = writeln!(
        out,
        r#"<rect class="track" x="26" y="{}" width="588" height="1"/>"#,
        VISITORS_Y - 20
    );
    for p in board_section {
        let _ = writeln!(out, "{p}");
    }
    out.push_str("</svg>\n");
    out
}

/// Format a non-negative [`PetNum`] with `pet.number` scale (threshold 1M).
#[must_use]
pub fn number_text(v: &PetNum) -> String {
    format_petnum(v, 1_000_000)
}
