//! SVG renderer for the README Rank & Contribution Streak card (`metrics-activity.svg`),
//! mirroring `.github/scripts/metrics/rank_card.py` and `.github/scripts/metrics/core.py`.

use std::f64::consts::PI;
use std::fmt::Write as _;

use crate::data::{EngineData, SummitLook};
use crate::date::CivilDate;
use crate::infinite_number::{comma_u128, format_readable_i128};
use crate::rank::{
    conquered, contribution_metrics_dated, escape_xml, fit_width, rank_mix, rank_needs, rank_score,
    shown_top, side_quest, Grade, RankCounts, MOST_OF_ANYTHING, RANK_LEVELS, RANK_LEVERS, TOP_ZERO,
};

const CORE_STYLE: &str = "\ntext { font: 15px -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; fill: #1f2328 }\n\
.heading { font-size: 21px; font-weight: 650 }\n\
.name { font-size: 17px; font-weight: 600 }\n\
.meta { font-size: 14px; fill: #59636e }\n\
.capped { font-size: 14px; font-weight: 500; fill: #59636e }\n\
.tight { font-size: 13.5px } .xtight { font-size: 11.5px }\n\
.surface { fill: #f6f8fa; stroke: #d0d7de; stroke-width: 1 } .track { fill: #dce4ed }\n\
.bar-track { fill: #dce4ed; stroke: #7b8794; stroke-width: 1 }\n\
.divider { stroke: #d0d7de; stroke-width: 1 }\n\
.stat-strip { fill: #eef2f6; stroke: #d0d7de; stroke-width: 1 }\n\
.stat-label { font-size: 12px; font-weight: 550; fill: #505a66 }\n\
.stat-value { font-size: 14px; font-weight: 650; fill: #1f2328; font-variant-numeric: tabular-nums }\n\
.stat-unit { font-size: 13px; font-weight: 500; fill: #505a66 }\n\
.hero { fill: white; font-size: 28px; font-weight: 700 }\n\
.kicker { fill: #e3eeff; font-weight: 600; letter-spacing: .7px }\n\
.number { font-weight: 700; font-variant-numeric: tabular-nums }\n\
.score { font-size: 32px; font-weight: 750; font-variant-numeric: tabular-nums }\n\
.comparison { font-weight: 650; fill: #a13068 }\n\
.gauge { stroke: #dce4ed }\n\
.grade { font-size: 12px; font-weight: 650; fill: #59636e }\n\
.bar-gloss { fill: #fff; opacity: .34 }\n\
.rank-scan { animation: rank-laser 3s cubic-bezier(.4, 0, .2, 1) infinite }\n\
.rank-tip { animation: tip-breathe 2.2s ease-in-out infinite }\n\
.quest-ping { animation: quest-cascade 3.4s ease-in-out infinite }\n\
.streak-wave { animation: wave-flow 2.6s linear infinite }\n\
.streak-flow { animation-name: streak-scroll; animation-duration: 4.5s; animation-timing-function: linear; animation-iteration-count: infinite }\n\
.flame-glow { animation-name: flame-pulse; animation-duration: 2.6s; animation-timing-function: ease-in-out; animation-iteration-count: infinite }\n\
@keyframes rank-laser { 0% { transform: translateX(0) } 68%, 100% { transform: translateX(280px) } }\n\
@keyframes tip-breathe { 0%, 100% { opacity: .32 } 50% { opacity: .95 } }\n\
@keyframes quest-cascade { 0% { transform: translateX(0) } 48%, 100% { transform: translateX(104px) } }\n\
@keyframes wave-flow { from { transform: translateX(0) } to { transform: translateX(122.5px) } }\n\
@keyframes streak-scroll { from { transform: translateX(0) } to { transform: translateX(-245px) } }\n\
@keyframes flame-pulse { 50% { opacity: .65 } }\n\
@media (prefers-reduced-motion: reduce) {\n  .rank-scan, .rank-tip, .quest-ping, .streak-wave, .streak-flow, .flame-glow { animation: none }\n  .rank-scan, .quest-ping, .streak-wave { opacity: 0 }\n}\n\
@media (prefers-color-scheme: dark) {\n  text { fill: #f0f6fc } .meta, .capped { fill: #b2becb }\n  .surface { fill: #161b22; stroke: #30363d } .track { fill: #303b48 }\n  .bar-track { fill: #303b48; stroke: #6e7b8b }\n  .divider { stroke: #30363d }\n  .stat-strip { fill: #1d242e; stroke: #30363d }\n  .stat-label, .stat-unit { fill: #b2becb } .stat-value { fill: #f0f6fc }\n  .comparison { fill: #fbbfd6 } .gauge { stroke: #303b48 }\n  .grade { fill: #b2becb }\n}\n";

const CREST_CX: f64 = 406.0;
const CREST_CY: f64 = 43.0;
const CREST_R: f64 = 33.0;
const RANK_PRISM_FACETS: [&str; 6] = [
    "#ff2bd6", "#ffb300", "#faff5c", "#2bffb1", "#00d9ff", "#a45cff",
];

fn fmt_g(v: f64) -> String {
    if (v - v.round()).abs() < 1e-9 {
        format!("{}", v.round() as i64)
    } else {
        let s = format!("{v:.6}");
        s.trim_end_matches('0').trim_end_matches('.').to_owned()
    }
}

fn label(
    x: &str,
    y: &str,
    value: &str,
    style: &str,
    anchor: &str,
    max_width: Option<f64>,
) -> String {
    let fit = max_width.map_or_else(String::new, |w| {
        format!(
            r#" textLength="{}" lengthAdjust="spacingAndGlyphs""#,
            fmt_g(w)
        )
    });
    format!(
        r#"<text x="{x}" y="{y}" class="{style}" text-anchor="{anchor}"{fit}>{}</text>"#,
        escape_xml(value)
    )
}

fn label_i(
    x: i32,
    y: i32,
    value: &str,
    style: &str,
    anchor: &str,
    max_width: Option<f64>,
) -> String {
    label(
        &x.to_string(),
        &y.to_string(),
        value,
        style,
        anchor,
        max_width,
    )
}

fn mix_hex(start: &str, end: &str, t: f64) -> String {
    let parse_pair = |hex: &str, idx: usize| -> f64 {
        u8::from_str_radix(hex.get(idx..idx + 2).unwrap_or("00"), 16).unwrap_or(0) as f64
    };
    let mut out = String::from("#");
    for idx in [1usize, 3, 5] {
        let ch = (parse_pair(start, idx) * (1.0 - t) + parse_pair(end, idx) * t)
            .round()
            .clamp(0.0, 255.0) as u8;
        let _ = write!(out, "{ch:02x}");
    }
    out
}

fn themed(name: &str, light: &str, dark: &str) -> String {
    format!(
        "<style>.{name} {{ fill: {light} }} .{name}-line {{ stroke: {light} }} \
@media (prefers-color-scheme: dark) {{ .{name} {{ fill: {dark} }} .{name}-line {{ stroke: {dark} }} }}</style>"
    )
}

fn sparkle(x: f64, y: f64, size: f64, wait: f64, col: &str, cls: &str) -> String {
    format!(
        r#"<path class="{cls}" style="animation-delay:-{wait:.1}s" fill="{col}" d="M{x:.1} {:.1}Q{x:.1} {y:.1} {:.1} {y:.1}Q{x:.1} {y:.1} {x:.1} {:.1}Q{x:.1} {y:.1} {:.1} {y:.1}Z"/>"#,
        y - size,
        x + size,
        y + size,
        x - size
    )
}

fn hex_points(cx: f64, cy: f64, radii: [f64; 6]) -> [(f64, f64); 6] {
    let mut pts = [(0.0, 0.0); 6];
    for i in 0..6 {
        let a = (-90.0 + (i as f64) * 60.0).to_radians();
        pts[i] = (cx + radii[i] * a.cos(), cy + radii[i] * a.sin());
    }
    pts
}

fn rank_tier_level(grade: Option<Grade>) -> u8 {
    match grade {
        Some(Grade::C | Grade::CPlus) => 1,
        Some(Grade::BMinus | Grade::B | Grade::BPlus) => 2,
        Some(Grade::AMinus | Grade::A) => 3,
        Some(Grade::APlus) => 4,
        Some(Grade::S) => 5,
        None => 0,
    }
}

/// Normalized `[0.0, 1.0]` per-stat ratios used by the Esports Rank Crest radar crystal.
#[must_use]
pub fn rank_stat_ratios(counts: Option<[Option<u128>; 6]>, summit: bool) -> [Option<f64>; 6] {
    if summit {
        return [Some(1.0); 6];
    }
    let Some(arr) = counts else {
        return [None; 6];
    };
    let mut out = [None; 6];
    for idx in 0..6 {
        if let Some(val) = arr[idx] {
            let v = val as f64;
            out[idx] = Some(if idx < 4 {
                let median = [1000.0, 50.0, 25.0, 2.0][idx];
                if v >= 1024.0 * median {
                    1.0
                } else {
                    1.0 - 2.0_f64.powf(-v / median)
                }
            } else {
                let median = if idx == 4 { 50.0 } else { 10.0 };
                if val >= 10_u128.pow(18) {
                    1.0
                } else {
                    v / (v + median)
                }
            });
        }
    }
    out
}

fn summit_style(look: &SummitLook) -> String {
    let order = [3usize, 5, 0, 2, 1, 4, 3];
    let mut out = format!(
        ".surface {{ fill: {} }} .stat-strip {{ fill: {}; stroke: {} }} \
.track, .bar-track {{ fill: {} }} .bar-track, .divider {{ stroke: {} }} \
.dot {{ fill: {} }} .summit {{ fill: {} }} .comet {{ stroke: {} }} .glow {{ stop-opacity: {} }} \
.lit {{ filter: drop-shadow(0 0 3px {}) }} \
#ink stop:first-child {{ stop-color: {} }} #ink stop:last-child {{ stop-color: {} }} ",
        look.card,
        look.strip,
        look.line,
        look.track,
        look.line,
        look.dots,
        look.sign,
        look.comet,
        fmt_g(look.glow),
        look.lit,
        look.ink[0],
        look.ink[1]
    );
    for (i, &idx) in order.iter().enumerate() {
        let _ = write!(out, ".d{i} {{ stop-color: {} }} ", look.neon[idx]);
    }
    for (i, col) in look.neon.iter().enumerate() {
        if i > 0 {
            out.push(' ');
        }
        let _ = write!(out, ".t{i} {{ fill: {col} }}");
    }
    out
}

fn summit_back(data: &EngineData, height: i32) -> Vec<String> {
    let mut prism_stops = String::new();
    let mut digit_stops = String::new();
    for i in 0..7 {
        let off = format!("{:.3}", (i as f64) / 6.0);
        let col = data.prism.get(i).map_or("#ff2bd6", String::as_str);
        let _ = write!(prism_stops, r#"<stop offset="{off}" stop-color="{col}"/>"#);
        let _ = write!(digit_stops, r#"<stop offset="{off}" class="d{i}"/>"#);
    }
    let glow = |name: &str, col: &str| {
        format!(
            r#"<radialGradient id="{name}"><stop class="glow" stop-color="{col}"/><stop offset="1" stop-color="{col}" stop-opacity="0"/></radialGradient>"#
        )
    };
    let mut stars = String::new();
    let span_y = (height - 110).max(1);
    for i in 0..46i32 {
        let cx = (i * 137 + 23) % 470 + 5;
        let cy = 96 + (i * 89) % span_y;
        let r = 0.6 + ((i % 3) as f64) * 0.35;
        let op = 0.25 + ((i % 4) as f64) * 0.12;
        let _ = write!(
            stars,
            r#"<circle class="dot" cx="{cx}" cy="{cy}" r="{r:.2}" opacity="{op:.2}"/>"#
        );
    }
    vec![
        format!(
            r##"<defs><linearGradient id="prism" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="172" y2="0" spreadMethod="repeat">{prism_stops}</linearGradient><linearGradient id="digits" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="172" y2="0" spreadMethod="repeat">{digit_stops}</linearGradient>{}{}{}<linearGradient id="peak" x2="0" y2="1"><stop stop-color="#fff" stop-opacity=".5"/><stop offset=".7" stop-color="#7b2cff" stop-opacity=".12"/></linearGradient></defs>"##,
            glow("glow-a", "#ff2bd6"),
            glow("glow-b", "#00d9ff"),
            glow("glow-c", "#7b2cff")
        ),
        format!(
            "<style>{} .score {{ fill: url(#digits) }} .summit {{ font-weight: 650 }} .sweep {{ opacity: .45 }} \
.crown {{ fill: #ffe45e }} @media (prefers-color-scheme: dark) {{ {} }} \
@media (prefers-reduced-motion: no-preference) {{ \
.flow {{ animation: flow 3s linear infinite }} @keyframes flow {{ from {{ transform: translateX(-172px) }} }} \
.comet {{ animation: comet 7s linear infinite }} @keyframes comet {{ to {{ stroke-dashoffset: -100 }} }} \
.twinkle {{ animation: twinkle 2.4s ease-in-out infinite alternate }} @keyframes twinkle {{ from {{ opacity: .15 }} }} }}</style>",
            summit_style(&data.summit_light),
            summit_style(&data.summit_dark)
        ),
        format!(
            r#"<g class="fx" aria-hidden="true" clip-path="url(#card)"><ellipse cx="440" cy="250" rx="230" ry="190" fill="url(#glow-a)"/><ellipse cx="20" cy="330" rx="260" ry="200" fill="url(#glow-c)"/><ellipse cx="240" cy="{}" rx="330" ry="150" fill="url(#glow-b)"/>{stars}</g>"#,
            height - 20
        ),
    ]
}

fn summit_peaks() -> String {
    let (cx, cy) = (CREST_CX, CREST_CY);
    let mut s = format!(
        r##"<g class="fx" aria-hidden="true"><ellipse cx="{cx:.0}" cy="{cy:.0}" rx="98" ry="54" fill="url(#glow-b)"/><ellipse cx="{:.0}" cy="{:.0}" rx="74" ry="34" fill="url(#glow-a)" opacity=".75"/><circle class="rb-halo" cx="{cx:.0}" cy="{cy:.0}" r="42" pathLength="252" fill="none" stroke="#ffe45e" stroke-opacity=".55" stroke-width="1.2" stroke-dasharray="3 4"/><ellipse cx="{cx:.0}" cy="{cy:.0}" rx="58" ry="17" fill="none" stroke="url(#prism)" stroke-width="1.8" transform="rotate(-19 {cx:.0} {cy:.0})" class="lit" opacity=".9"/><ellipse cx="{cx:.0}" cy="{cy:.0}" rx="58" ry="17" fill="none" stroke="url(#prism)" stroke-width="1.8" transform="rotate(19 {cx:.0} {cy:.0})" class="lit" opacity=".9"/><path d="M{:.1} {:.1} L{:.1} {:.1} L{:.1} {:.1} L{cx:.1} {:.1} L{:.1} {:.1} L{:.1} {:.1} L{:.1} {:.1} Z" fill="#ffe45e" stroke="#fff" stroke-width=".9" stroke-linejoin="round" class="lit"/><rect x="{:.1}" y="{:.1}" width="18" height="2.4" rx="1.2" fill="#ffe45e" class="lit"/>"##,
        cx - 46.0,
        cy + 24.0,
        cx - 9.0,
        cy + 4.0,
        cx - 11.0,
        cy - 6.0,
        cx - 4.5,
        cy - 1.0,
        cy - 9.0,
        cx + 4.5,
        cy - 1.0,
        cx + 11.0,
        cy - 6.0,
        cx + 9.0,
        cy + 4.0,
        cx - 9.0,
        cy + 5.2
    );
    s.push_str(&sparkle(cx, cy - 35.5, 5.4, 0.2, "#ffe45e", "twinkle"));
    s.push_str(&sparkle(cx - 56.0, cy - 22.0, 5.2, 0.0, "#fff", "twinkle"));
    s.push_str(&sparkle(
        cx + 56.0,
        cy - 20.0,
        5.0,
        1.1,
        "#67e8f9",
        "twinkle",
    ));
    s.push_str(&sparkle(
        cx - 42.0,
        cy + 26.0,
        3.8,
        1.6,
        "#ffe45e",
        "twinkle",
    ));
    s.push_str(&sparkle(cx + 48.0, cy + 24.0, 4.0, 0.7, "#fff", "twinkle"));
    s.push_str(&sparkle(
        cx - 84.0,
        cy - 8.0,
        3.4,
        1.3,
        "#67e8f9",
        "twinkle",
    ));
    s.push_str("</g>");
    s
}

fn rank_crest_backdrop(tier_level: u8, accent: &str, aura: &str, summit: bool) -> String {
    let (cx, cy) = (CREST_CX, CREST_CY);
    let mut out = String::from(r#"<g class="fx" mask="url(#rb-fade-mask)" aria-hidden="true">"#);
    for (y, op) in [(19, ".12"), (43, ".16"), (67, ".12")] {
        let _ = write!(
            out,
            r#"<line x1="18" y1="{y}" x2="{:.0}" y2="{y}" stroke="{accent}" stroke-opacity="{op}" stroke-width="1"/>"#,
            cx - 44.0
        );
    }
    let animated = tier_level >= 1 || summit;
    for (i, x) in [154i32, 186, 218, 250, 282, 314].iter().enumerate() {
        let op = if animated {
            0.12 + (i as f64) * 0.045
        } else {
            0.08 + (i as f64) * 0.035
        };
        let h = f64::from(14 + (i % 2) as i32 * 8);
        let cls_attr = if animated {
            format!(
                r#" class="rb-chev" style="animation-delay:-{:.2}s""#,
                3.6 - (i as f64) * 0.25
            )
        } else {
            String::new()
        };
        let _ = write!(
            out,
            r#"<path{cls_attr} d="M{} {:.0} L{x} {cy:.0} L{} {:.0}" fill="none" stroke="{accent}" stroke-opacity="{op:.2}" stroke-width="1.3" stroke-linecap="round"/>"#,
            x - 7,
            cy - h,
            x - 7,
            cy + h
        );
    }
    for deg in [-155.0_f64, -130.0, 130.0, 155.0, -25.0, 25.0] {
        let a = deg.to_radians();
        let _ = write!(
            out,
            r#"<line x1="{:.1}" y1="{:.1}" x2="{:.1}" y2="{:.1}" stroke="{aura}" stroke-opacity=".11" stroke-width="1"/>"#,
            cx + 48.0 * a.cos(),
            cy + 48.0 * a.sin(),
            cx + 190.0 * a.cos(),
            cy + 190.0 * a.sin()
        );
    }
    if tier_level >= 2 || summit {
        let _ = write!(
            out,
            r#"<polygon points="274,0 342,0 302,86 234,86" fill="{aura}" opacity=".07"/>"#
        );
    }
    if tier_level >= 3 || summit {
        out.push_str(
            r##"<polygon points="348,0 412,0 374,86 310,86" fill="#fff" opacity=".07"/>"##,
        );
        let _ = write!(
            out,
            r#"<polygon points="424,0 478,0 442,86 388,86" fill="{aura}" opacity=".09"/>"#
        );
        out.push_str(r##"<line x1="274" y1="0" x2="234" y2="86" stroke="#fff" stroke-opacity=".14" stroke-width="1"/>"##);
        out.push_str(r##"<line x1="348" y1="0" x2="310" y2="86" stroke="#fff" stroke-opacity=".16" stroke-width="1"/>"##);
    }
    out.push_str("</g>");
    out
}

fn rank_crest_rings_and_wings(tier_level: u8, accent: &str, aura: &str, summit: bool) -> String {
    let (cx, cy) = (CREST_CX, CREST_CY);
    let mut out = String::from(r#"<g class="fx" aria-hidden="true">"#);
    if tier_level >= 1 || summit {
        let _ = write!(
            out,
            r#"<ellipse class="rb-breathe" cx="{cx:.0}" cy="{:.0}" rx="120" ry="52" fill="url(#rb-aura)"/>"#,
            cy + 14.0
        );
    }
    if tier_level >= 3 || summit {
        let _ = write!(
            out,
            r#"<ellipse class="rb-breathe" style="animation-delay:-1.7s" cx="{:.0}" cy="{:.0}" rx="108" ry="44" fill="url(#rb-aura2)"/>"#,
            cx - 48.0,
            cy - 22.0
        );
    }
    let tick_count: usize = if summit {
        36
    } else if tier_level >= 2 {
        24
    } else {
        12
    };
    let ring_op = if tier_level >= 2 || summit {
        ".34"
    } else {
        ".20"
    };
    let _ = write!(
        out,
        r#"<circle cx="{cx:.0}" cy="{cy:.0}" r="44" fill="none" stroke="{accent}" stroke-opacity="{ring_op}" stroke-width="1.1"/>"#
    );
    for i in 0..tick_count {
        let a = (-90.0 + (i as f64) * (360.0 / (tick_count as f64))).to_radians();
        let major = i.is_multiple_of(tick_count / 6);
        let r_in = if major { 39.2 } else { 41.5 };
        let stroke = if summit && major { "#ffe45e" } else { accent };
        let sop = if major { ".65" } else { ".26" };
        let sw = if major { "1.5" } else { ".9" };
        let _ = write!(
            out,
            r#"<line x1="{:.1}" y1="{:.1}" x2="{:.1}" y2="{:.1}" stroke="{stroke}" stroke-opacity="{sop}" stroke-width="{sw}"/>"#,
            cx + r_in * a.cos(),
            cy + r_in * a.sin(),
            cx + 44.0 * a.cos(),
            cy + 44.0 * a.sin()
        );
    }
    if tier_level >= 3 || summit {
        let arc_stroke = if summit {
            "url(#prism)"
        } else {
            "url(#rb-edge)"
        };
        let _ = write!(
            out,
            r#"<circle class="rb-orbit" cx="{cx:.0}" cy="{cy:.0}" r="38.5" pathLength="144" fill="none" stroke="{arc_stroke}" stroke-width="1.6" stroke-dasharray="28 16 12 16" stroke-linecap="round" stroke-opacity=".82"/>"#
        );
    }
    if tier_level == 4 && !summit {
        let _ = write!(
            out,
            r#"<ellipse cx="{cx:.0}" cy="{cy:.0}" rx="54" ry="15" fill="none" stroke="url(#rb-edge)" stroke-width="1.5" transform="rotate(-17 {cx:.0} {cy:.0})" opacity=".72"/>"#
        );
    } else if tier_level == 5 && !summit {
        let _ = write!(
            out,
            r#"<ellipse cx="{cx:.0}" cy="{cy:.0}" rx="56" ry="16" fill="none" stroke="url(#rb-edge)" stroke-width="1.7" transform="rotate(-19 {cx:.0} {cy:.0})" filter="url(#rb-glow)" opacity=".88"/><ellipse cx="{cx:.0}" cy="{cy:.0}" rx="56" ry="16" fill="none" stroke="url(#rb-edge)" stroke-width="1.7" transform="rotate(19 {cx:.0} {cy:.0})" filter="url(#rb-glow)" opacity=".88"/>"#
        );
    }
    let wing_stroke = if summit {
        "url(#prism)"
    } else {
        "url(#rb-edge)"
    };
    if tier_level >= 2 || summit {
        let blades: usize = if tier_level >= 4 || summit {
            3
        } else if tier_level >= 3 {
            2
        } else {
            1
        };
        for side in [-1.0_f64, 1.0] {
            for b in 0..blades {
                let bf = b as f64;
                let dx = 44.0 + bf * 9.5;
                let span_y = 21.5 - bf * 4.5;
                let tip_x = cx + side * (dx + 8.0);
                let root_x = cx + side * dx;
                let op = 0.85 - bf * 0.18;
                let w = 2.0 - bf * 0.25;
                if tier_level >= 3 || summit {
                    let fill_col = if summit && b == 0 { "#ffe45e" } else { aura };
                    let _ = write!(
                        out,
                        r#"<polygon points="{root_x:.1},{:.1} {tip_x:.1},{cy:.1} {root_x:.1},{:.1} {:.1},{cy:.1}" fill="{fill_col}" opacity="{:.2}"/>"#,
                        cy - span_y,
                        cy + span_y,
                        root_x + side * 4.0,
                        0.22 - bf * 0.04
                    );
                }
                let _ = write!(
                    out,
                    r#"<path d="M{root_x:.1} {:.1} L{tip_x:.1} {cy:.1} L{root_x:.1} {:.1}" fill="none" stroke="{wing_stroke}" stroke-width="{w:.2}" stroke-linecap="round" stroke-linejoin="round" opacity="{op:.2}"/>"#,
                    cy - span_y,
                    cy + span_y
                );
            }
        }
    }
    if tier_level >= 4 || summit {
        out.push_str(r#"<rect class="rb-sheen" x="-90" y="0" width="90" height="86" fill="url(#rb-sheen)" transform="skewX(-18)"/>"#);
        for (i, (sx, sy, sr, wait)) in [
            (266, 17, 1.3, 0.2),
            (304, 68, 1.2, 1.1),
            (336, 14, 1.5, 0.6),
            (458, 15, 1.4, 1.4),
            (468, 66, 1.2, 0.9),
            (322, 34, 1.1, 1.8),
        ]
        .iter()
        .enumerate()
        {
            let sc = if tier_level >= 5 && i.is_multiple_of(2) {
                "#67e8f9"
            } else {
                "#fff"
            };
            let _ = write!(
                out,
                r#"<circle class="rb-twinkle" style="animation-delay:-{wait}s" cx="{sx}" cy="{sy}" r="{sr}" fill="{sc}"/>"#
            );
        }
    }
    out.push_str("</g>");
    out
}

/// Render the 6-stat faceted crystal SVG fragment for the Esports Rank Crest.
#[must_use]
pub fn rank_stat_crystal(
    counts: Option<[Option<u128>; 6]>,
    levels: &[String; 4],
    aura: &str,
    tier_level: u8,
    summit: bool,
) -> String {
    let (cx, cy, r_max) = (CREST_CX, CREST_CY, CREST_R);
    let ratios = rank_stat_ratios(counts, summit);
    let is_unknown = tier_level == 0 && !summit;
    let mut out = String::from(r#"<g class="fx" aria-hidden="true">"#);
    for (frac, op) in [(0.42_f64, ".14"), (0.72, ".18"), (1.0, ".28")] {
        let ring = hex_points(cx, cy, [r_max * frac; 6]);
        let pts: Vec<String> = ring.iter().map(|(x, y)| format!("{x:.1},{y:.1}")).collect();
        let dash = if is_unknown && (frac - 1.0).abs() < 1e-9 {
            r#" stroke-dasharray="3 3""#
        } else {
            ""
        };
        let _ = write!(
            out,
            r##"<polygon points="{}" fill="none" stroke="#fff" stroke-opacity="{op}" stroke-width=".9"{dash}/>"##,
            pts.join(" ")
        );
    }
    for (ox, oy) in hex_points(cx, cy, [r_max; 6]) {
        let _ = write!(
            out,
            r##"<line x1="{cx:.1}" y1="{cy:.1}" x2="{ox:.1}" y2="{oy:.1}" stroke="#fff" stroke-opacity=".16" stroke-width=".8"/>"##
        );
    }
    let mut radii = [0.0f64; 6];
    for i in 0..6 {
        radii[i] = r_max * ratios[i].map_or(0.26, |v| 0.28 + 0.72 * v);
    }
    let verts = hex_points(cx, cy, radii);
    let poly_s: Vec<String> = verts
        .iter()
        .map(|(x, y)| format!("{x:.1},{y:.1}"))
        .collect();
    let facet_ops: [f64; 6] = if tier_level >= 2 || summit {
        [0.48, 0.24, 0.36, 0.52, 0.28, 0.40]
    } else {
        [0.34, 0.20, 0.28, 0.36, 0.22, 0.30]
    };
    for i in 0..6 {
        let (x1, y1) = verts[i];
        let (x2, y2) = verts[(i + 1) % 6];
        let (fcol, fop) = if summit {
            (
                RANK_PRISM_FACETS[i],
                if i.is_multiple_of(2) { 0.46 } else { 0.30 },
            )
        } else if is_unknown {
            (
                levels[1].as_str(),
                if i.is_multiple_of(2) { 0.16 } else { 0.10 },
            )
        } else {
            let col = if i == 0 || i == 3 {
                &levels[3]
            } else if i == 2 || i == 5 {
                &levels[2]
            } else {
                &levels[1]
            };
            (col.as_str(), facet_ops[i])
        };
        let _ = write!(
            out,
            r#"<polygon points="{cx:.1},{cy:.1} {x1:.1},{y1:.1} {x2:.1},{y2:.1}" fill="{fcol}" opacity="{fop:.2}"/>"#
        );
    }
    if tier_level >= 2 || summit {
        let inner = hex_points(cx, cy, radii.map(|r| r * 0.48));
        let in_s: Vec<String> = inner
            .iter()
            .map(|(x, y)| format!("{x:.1},{y:.1}"))
            .collect();
        let fop = if summit { ".24" } else { ".16" };
        let _ = write!(
            out,
            r##"<polygon class="rb-breathe" style="animation-delay:-1.2s" points="{}" fill="#fff" fill-opacity="{fop}" stroke="#fff" stroke-opacity=".32" stroke-width=".7"/>"##,
            in_s.join(" ")
        );
    }
    let edge_ref = if summit {
        "url(#prism)"
    } else {
        "url(#rb-edge)"
    };
    let edge_w = if tier_level >= 5 || summit {
        "2.2"
    } else if tier_level >= 2 {
        "1.8"
    } else {
        "1.4"
    };
    let glow_attr = if tier_level >= 3 || summit {
        r#" filter="url(#rb-glow)""#
    } else {
        ""
    };
    let dash_attr = if is_unknown {
        r#" stroke-dasharray="4 3""#
    } else {
        ""
    };
    let _ = write!(
        out,
        r#"<polygon points="{}" fill="none" stroke="{edge_ref}" stroke-width="{edge_w}" stroke-linejoin="round"{glow_attr}{dash_attr}/>"#,
        poly_s.join(" ")
    );
    for i in 0..6 {
        let Some(ratio) = ratios[i] else { continue };
        let (vx, vy) = verts[i];
        let is_peak = ratio >= 0.72;
        if (tier_level >= 3 || summit) && is_peak {
            let star_col = if summit {
                "#ffe45e"
            } else if tier_level >= 5 {
                "#67e8f9"
            } else {
                "#fff"
            };
            out.push_str(&sparkle(
                vx,
                vy,
                if summit { 4.4 } else { 3.8 },
                (i as f64) * 0.4,
                star_col,
                "rb-twinkle",
            ));
        } else {
            let r_dot = if is_peak { 2.4 } else { 1.7 };
            let op = if is_peak { ".95" } else { ".75" };
            let _ = write!(
                out,
                r##"<circle cx="{vx:.1}" cy="{vy:.1}" r="{r_dot:.1}" fill="#fff" opacity="{op}"/>"##
            );
            if tier_level >= 2 && is_peak {
                let _ = write!(
                    out,
                    r#"<circle cx="{vx:.1}" cy="{vy:.1}" r="4.8" fill="{aura}" opacity=".28"/>"#
                );
            }
        }
    }
    if !summit {
        if tier_level >= 3 {
            let core_col = if tier_level >= 5 { "#67e8f9" } else { "#fff" };
            out.push_str(&sparkle(
                cx,
                cy,
                if tier_level >= 5 { 6.2 } else { 4.8 },
                0.0,
                core_col,
                "rb-twinkle",
            ));
        } else if tier_level >= 1 {
            let _ = write!(
                out,
                r##"<circle cx="{cx:.1}" cy="{cy:.1}" r="2.6" fill="#fff" opacity=".85"/>"##
            );
        }
    }
    out.push_str("</g>");
    out
}

fn rank_banner(
    data: &EngineData,
    caption: &str,
    value: &str,
    grade: Option<Grade>,
    counts: Option<[Option<u128>; 6]>,
    summit: bool,
) -> Vec<String> {
    let theme = data.theme(grade);
    let tier_level = if summit { 6 } else { rank_tier_level(grade) };
    let backdrop = rank_crest_backdrop(tier_level, &theme.dark_accent, &theme.aura, summit);
    let rings = rank_crest_rings_and_wings(tier_level, &theme.dark_accent, &theme.aura, summit);
    let crystal = rank_stat_crystal(counts, &theme.levels, &theme.aura, tier_level, summit);
    let crown = if summit {
        summit_peaks()
    } else {
        String::new()
    };

    let edge_stops = if tier_level >= 5 && !summit {
        r##"<stop offset="0" stop-color="#ff006e"/><stop offset=".5" stop-color="#c026ff"/><stop offset="1" stop-color="#00e5ff"/>"##
            .to_owned()
    } else {
        format!(
            r##"<stop offset="0" stop-color="{}"/><stop offset=".55" stop-color="#fff"/><stop offset="1" stop-color="{}"/>"##,
            theme.dark_accent, theme.aura
        )
    };
    let scrim_color = if summit {
        "#1b0638"
    } else {
        &theme.gradient[0]
    };
    let aura_op = if tier_level >= 4 {
        ".38"
    } else if tier_level >= 2 {
        ".26"
    } else {
        ".18"
    };

    let mut style = format!(
        "<style>.rb-orb {{ stop-color: {}; stop-opacity: .09 }} ",
        theme.light_badge
    );
    if tier_level >= 1 || summit {
        style.push_str(".rb-chev { animation: rb-chev 3.6s ease-in-out infinite } @keyframes rb-chev { 0%, 55%, 100% { opacity: .42 } 22% { opacity: 1 } } .rb-breathe { animation: rb-breathe 3.4s ease-in-out infinite } @keyframes rb-breathe { 50% { opacity: .55 } } ");
    }
    if tier_level >= 3 || summit {
        style.push_str(".rb-orbit { animation: rb-orbit 14s linear infinite } @keyframes rb-orbit { to { stroke-dashoffset: -72 } } .rb-twinkle { animation: rb-twinkle 2.4s ease-in-out infinite alternate } @keyframes rb-twinkle { from { opacity: .28 } to { opacity: 1 } } ");
    }
    if summit {
        style.push_str(".rb-halo { animation: rb-halo 12s linear infinite } @keyframes rb-halo { to { stroke-dashoffset: 28 } } ");
    }
    if tier_level >= 4 || summit {
        style.push_str(".rb-sheen { animation: rb-sheen 5.2s ease-in-out infinite } @keyframes rb-sheen { 0% { transform: translateX(-110px) skewX(-18deg) } 55%, 100% { transform: translateX(620px) skewX(-18deg) } } ");
    }
    let _ = write!(
        style,
        "@media (prefers-reduced-motion: reduce) {{ .rb-chev, .rb-breathe, .rb-orbit, .rb-halo, .rb-twinkle, .rb-sheen {{ animation: none }} .rb-sheen {{ opacity: 0 }} }} @media (prefers-color-scheme: dark) {{ .rb-orb {{ stop-color: {}; stop-opacity: .14 }} }}</style>",
        theme.dark_accent
    );

    let mut defs = format!(
        r##"<defs><clipPath id="rb-clip"><rect width="480" height="86" rx="14"/></clipPath><linearGradient id="rb-fade" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#fff" stop-opacity=".06"/><stop offset=".34" stop-color="#fff" stop-opacity=".28"/><stop offset=".68" stop-color="#fff" stop-opacity=".95"/><stop offset="1" stop-color="#fff" stop-opacity="1"/></linearGradient><mask id="rb-fade-mask"><rect width="480" height="86" fill="url(#rb-fade)"/></mask><linearGradient id="rb-scrim" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{scrim_color}" stop-opacity=".66"/><stop offset=".38" stop-color="{scrim_color}" stop-opacity=".34"/><stop offset=".66" stop-color="{scrim_color}" stop-opacity="0"/></linearGradient><radialGradient id="rb-ambient" cx="85%" cy="10%" r="65%"><stop offset="0" class="rb-orb"/><stop offset="1" stop-color="{}" stop-opacity="0"/></radialGradient>"##,
        theme.dark_accent
    );
    if tier_level >= 1 || summit {
        let _ = write!(
            defs,
            r#"<radialGradient id="rb-aura"><stop offset="0" stop-color="{}" stop-opacity="{aura_op}"/><stop offset="1" stop-color="{}" stop-opacity="0"/></radialGradient>"#,
            theme.aura, theme.aura
        );
    }
    if tier_level >= 3 || summit {
        let _ = write!(
            defs,
            r#"<radialGradient id="rb-aura2"><stop offset="0" stop-color="{}" stop-opacity=".28"/><stop offset="1" stop-color="{}" stop-opacity="0"/></radialGradient>"#,
            theme.vivid, theme.vivid
        );
    }
    if !summit {
        let _ = write!(
            defs,
            r#"<linearGradient id="rb-edge" x1="0" y1="0" x2="1" y2="1">{edge_stops}</linearGradient>"#
        );
    }
    if tier_level >= 4 || summit {
        defs.push_str(r##"<linearGradient id="rb-sheen" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".24"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>"##);
    }
    if tier_level >= 3 || summit {
        defs.push_str(r#"<filter id="rb-glow" x="-25%" y="-25%" width="150%" height="150%"><feGaussianBlur stdDeviation="2.2" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>"#);
    }
    defs.push_str("</defs>");

    let mut hero = label_i(
        18,
        64,
        value,
        "hero",
        "start",
        fit_width(value, 28.0, 300.0),
    );
    if summit {
        hero = hero.replace("</text>", r#"<tspan class="crown"> ★</tspan></text>"#);
    }
    vec![
        style,
        defs,
        r#"<rect class="fx" x="1" y="86" width="478" height="44" fill="url(#rb-ambient)" aria-hidden="true"/>"#.to_owned(),
        r#"<rect width="480" height="86" rx="14" fill="url(#ink)"/>"#.to_owned(),
        format!(
            r#"<g clip-path="url(#rb-clip)">{backdrop}{rings}{crystal}{crown}<rect class="fx" width="480" height="86" fill="url(#rb-scrim)" aria-hidden="true"/></g>"#
        ),
        label_i(18, 28, caption, "kicker", "start", None),
        hero,
    ]
}

fn rainbow_grad(
    name: &str,
    x1: i32,
    y1: i32,
    x2: &str,
    y2: &str,
    light: &[String],
    dark: &[String],
) -> String {
    let mut stops = String::new();
    let last = light.len().saturating_sub(1).max(1) as f64;
    for i in 0..light.len() {
        let _ = write!(
            stops,
            r#"<stop offset="{}" class="rb{i}"/>"#,
            fmt_g((i as f64) / last)
        );
    }
    let shades = |cols: &[String]| -> String {
        cols.iter()
            .enumerate()
            .map(|(i, c)| format!(".rb{i} {{ stop-color: {c} }}"))
            .collect::<Vec<_>>()
            .join(" ")
    };
    format!(
        r#"<defs><linearGradient id="{name}-text">{stops}</linearGradient><linearGradient id="{name}-needle" gradientUnits="userSpaceOnUse" x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}">{stops}</linearGradient></defs><style>{} .{name} {{ fill: url(#{name}-text) }} .{name}-line {{ stroke: url(#{name}-needle) }} @media (prefers-color-scheme: dark) {{ {} }}</style>"#,
        shades(light),
        shades(dark)
    )
}

fn grade_dial(
    data: &EngineData,
    cx: i32,
    cy: i32,
    grade: Option<Grade>,
    within: f64,
    is_conquered: bool,
) -> Vec<String> {
    let ladder: [Grade; 9] = [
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
    let slices = 9.0_f64;
    let radius = 80.0_f64;
    let gap = 0.012_f64;
    let cxf = f64::from(cx);
    let cyf = f64::from(cy);
    let angle = |frac: f64| PI * (1.0 - frac);
    let pt = |r: f64, a: f64| format!("{:.1} {:.1}", cxf + r * a.cos(), cyf - r * a.sin());

    let mut parts = Vec::with_capacity(24);
    for (i, g) in ladder.iter().enumerate() {
        let start = angle((i as f64) / slices) - gap;
        let end = angle(((i + 1) as f64) / slices) + gap;
        let stroke = if grade.is_some() {
            data.rank_themes[*g as usize].vivid.as_str()
        } else {
            data.off.as_str()
        };
        let sw = if grade == Some(*g) || is_conquered {
            12
        } else {
            7
        };
        let lit = if is_conquered { r#" class="lit""# } else { "" };
        parts.push(format!(
            r#"<path d="M{} A80 80 0 0 1 {}" fill="none" stroke="{stroke}" stroke-width="{sw}"{lit}/>"#,
            pt(radius, start),
            pt(radius, end)
        ));
        let middle = angle(((i as f64) + 0.5) / slices);
        parts.push(label(
            &format!("{:.1}", cxf + 60.0 * middle.cos()),
            &format!("{:.1}", cyf - 60.0 * middle.sin() + 4.0),
            g.as_str(),
            "grade",
            "middle",
            None,
        ));
    }
    let Some(g) = grade else {
        parts.push(format!(
            r#"<line x1="{cx}" y1="{cy}" x2="{}" y2="{cy}" stroke="{}" stroke-width="3.5" stroke-linecap="round"/>"#,
            cx - 44,
            data.off
        ));
        parts.push(format!(
            r#"<circle cx="{cx}" cy="{cy}" r="6" fill="{}"/>"#,
            data.off
        ));
        return parts;
    };
    let pos = ladder.iter().position(|&item| item == g).unwrap_or(0);
    let tip = angle(((pos as f64) + within) / slices);
    let x = format!("{:.1}", cxf + 44.0 * tip.cos());
    let y = format!("{:.1}", cyf - 44.0 * tip.sin());
    if let Some([light, dark]) = &data.needle[g as usize] {
        parts.push(themed("aim", light, dark));
    } else if is_conquered {
        parts.push(rainbow_grad(
            "aim",
            cx,
            cy,
            &x,
            &y,
            &data.neon_light,
            &data.neon_dark,
        ));
    } else {
        parts.push(rainbow_grad(
            "aim",
            cx,
            cy,
            &x,
            &y,
            &data.rainbow_light,
            &data.rainbow_dark,
        ));
    }
    if is_conquered {
        parts.push("<style>.aim, .aim-line { filter: drop-shadow(0 0 3px #c026ff) } .aim-line { stroke-width: 5px }</style>".to_owned());
    } else {
        parts.push(String::new());
    }
    parts.push(format!(
        r#"<line x1="{cx}" y1="{cy}" x2="{x}" y2="{y}" class="pointer aim-line" stroke-width="3.5" stroke-linecap="round"/>"#
    ));
    parts.push(format!(
        r#"<circle cx="{cx}" cy="{cy}" r="6" class="aim"/>"#
    ));
    parts.push(format!(
        r#"<circle cx="{cx}" cy="{cy}" r="2.5" class="surface"/>"#
    ));
    parts
}

fn summit_panel(data: &EngineData, body: &mut Vec<String>, y: i32) -> (i32, String) {
    let (bar_x, bar_y, bar_w) = (112, y + 21, 164);
    body.push(label_i(
        18,
        y + 4,
        "Top 0.00% reached",
        "summit",
        "start",
        None,
    ));
    body.push(label_i(17, y + 39, "100%", "score", "start", None));
    body.push(format!(
        r#"<defs><clipPath id="rank-bar-clip"><rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="12" rx="6"/></clipPath></defs>"#
    ));
    body.push(format!(
        r#"<rect class="bar-track" x="{bar_x}" y="{bar_y}" width="{bar_w}" height="12" rx="6"/>"#
    ));
    body.push(format!(
        r#"<g class="bar-fill" clip-path="url(#rank-bar-clip)"><rect class="flow" x="{bar_x}" y="{bar_y}" width="{}" height="12" fill="url(#prism)"/></g>"#,
        bar_w + 172
    ));
    body.extend(grade_dial(data, 376, y + 112, Some(Grade::S), 1.0, true));
    body.push(label_i(376, y + 134, "Top 0.00%", "meta", "middle", None));
    for (i, (_, plural, _)) in RANK_LEVERS.iter().enumerate() {
        let text = format!("999 Femtillion {plural}");
        let line = y + 64 + 19 * (i as i32);
        body.push(format!(
            r#"<g class="dance"><path class="t{i}" transform="translate(18,{})" aria-hidden="true" d="M6 0l1.8 4.1 4.2.4-3.2 2.9 1 4.3L6 9.4 2.2 11.7l1-4.3L0 4.5l4.2-.4z"/>"#,
            line - 11
        ));
        body.push(format!(
            "{}</g>",
            label_i(
                37,
                line,
                &text,
                &format!("comparison t{i}"),
                "start",
                fit_width(&text, 15.0, 245.0)
            )
        ));
    }
    body.push(label_i(
        18,
        y + 180,
        "Nothing left to climb. Go touch grass",
        "meta",
        "start",
        None,
    ));
    (y + 192, ", top 0.00% reached".to_owned())
}

fn quest_box(
    body: &mut Vec<String>,
    top: i32,
    counts: RankCounts,
    tasks: &[(usize, u128, String)],
    title: &str,
) -> i32 {
    let height = 30 + 19 * (tasks.len() as i32);
    let arr = counts.as_array();
    let mut q_defs = String::from(
        r##"<linearGradient id="quest-ping-grad"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".65"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>"##,
    );
    let mut rows = Vec::with_capacity(tasks.len() * 5);
    for (i, (index, amount, text)) in tasks.iter().enumerate() {
        let line = top + 39 + 19 * (i as i32);
        let cur = arr[*index] as f64;
        let need = *amount as f64;
        let q_w = (72.0 * cur / (cur + need)).max(3.0);
        rows.push(label_i(
            30,
            line,
            text,
            "comparison progress",
            "start",
            fit_width(text, 15.0, 158.0),
        ));
        rows.push(format!(
            r#"<rect class="bar-track" x="198" y="{}" width="72" height="8" rx="4"/>"#,
            line - 9
        ));
        rows.push(format!(r#"<rect class="bar-fill progress" x="198" y="{}" width="{q_w:.1}" height="8" rx="4"/>"#, line - 9));
        rows.push(format!(
            r#"<rect class="fx bar-gloss" x="199" y="{}" width="{:.1}" height="2.2" rx="1.1"/>"#,
            line - 8,
            (q_w - 2.0).max(0.0)
        ));
        if q_w >= 8.0 {
            let _ = write!(
                q_defs,
                r#"<clipPath id="quest-clip-{i}"><rect x="198" y="{}" width="{q_w:.1}" height="8" rx="4"/></clipPath>"#,
                line - 9
            );
            let q_pts = format!(
                "174,{} 178,{} 202,{} 198,{}",
                line - 1,
                line - 9,
                line - 9,
                line - 1
            );
            let delay = -(1.1 - (i.min(4) as f64) * 0.27);
            rows.push(format!(
                r#"<g class="fx" clip-path="url(#quest-clip-{i})"><polygon class="quest-ping" style="animation-delay:{delay:.2}s" points="{q_pts}" fill="url(#quest-ping-grad)"/></g>"#
            ));
        }
    }
    body.push(format!("<defs>{q_defs}</defs>"));
    body.push(format!(
        r#"<rect x="18" y="{top}" width="264" height="{height}" rx="10" fill="none" class="progress-line" stroke-width="1.5"/>"#
    ));
    body.push(label_i(
        30,
        top + 19,
        title,
        "meta",
        "start",
        fit_width(title, 13.0, 240.0),
    ));
    body.extend(rows);
    top + height
}

fn wanted_label(stat_idx: usize, amount: u128) -> String {
    let (singular, plural) = RANK_LEVERS
        .iter()
        .find(|&&(_, _, st)| st as usize == stat_idx)
        .map_or(("item", "items"), |&(s, p, _)| (s, p));
    let unit = if amount == 1 { singular } else { plural };
    format!(
        "+{} {unit}",
        format_readable_i128(amount as i128, 1_000_000)
    )
}

/// Render the rank gauge and quest/roadmap panel into `body`, returning `(next_y, note)`.
pub fn rank_panel(
    data: &EngineData,
    body: &mut Vec<String>,
    y: i32,
    grade: Grade,
    counts: RankCounts,
) -> (i32, String) {
    if conquered(Some(grade), Some(counts)) {
        return summit_panel(data, body, y);
    }
    let idx = grade as usize;
    let score = rank_score(counts);
    let upper = RANK_LEVELS[idx].0;
    let (target, upcoming) = if idx > 0 {
        (RANK_LEVELS[idx - 1].0, Some(RANK_LEVELS[idx - 1].1))
    } else {
        (TOP_ZERO, None)
    };
    let within = ((upper - score) / (upper - target)).clamp(0.0, 1.0);
    let progress = ((100.0 * within + 0.5).floor() as i32).min(99);
    let goal = upcoming.map_or("top 0.00%", Grade::as_str);

    let mut amounts = [None; 6];
    for (_, _, st) in RANK_LEVERS {
        amounts[st as usize] = rank_needs(counts, st, target);
    }
    let min_single = amounts.iter().flatten().copied().min();
    let mut mixed = min_single.is_none_or(|m| m > MOST_OF_ANYTHING);
    let mut quest: Vec<(usize, u128)>;
    if mixed {
        let mix_res = rank_mix(counts, target);
        amounts = mix_res;
        quest = (0..6).filter_map(|i| mix_res[i].map(|v| (i, v))).collect();
        mixed = quest.len() > 1;
        if !mixed {
            quest.clear();
        }
    } else {
        quest = side_quest(counts, target, amounts);
    }

    let mut singles: Vec<(usize, u128, String)> = Vec::new();
    if !mixed {
        for (i, amt_opt) in amounts.iter().enumerate() {
            if let Some(amt) = *amt_opt {
                if amt <= MOST_OF_ANYTHING || !quest.iter().any(|&(qi, _)| qi == i) {
                    singles.push((i, amt, wanted_label(i, amt)));
                }
            }
        }
        singles.sort_by_key(|&(_, amt, _)| amt);
    }
    let mut quest_tasks: Vec<(usize, u128, String)> = quest
        .iter()
        .map(|&(i, amt)| (i, amt, wanted_label(i, amt)))
        .collect();
    quest_tasks.sort_by_key(|&(_, amt, _)| amt);

    let next_grade = upcoming.unwrap_or(grade);
    let start_light = &data.rank_themes[grade as usize].light_badge;
    let end_light = &data.rank_themes[next_grade as usize].light_badge;
    let start_dark = &data.rank_themes[grade as usize].dark_accent;
    let end_dark = &data.rank_themes[next_grade as usize].dark_accent;
    let tint = themed(
        "progress",
        &mix_hex(start_light, end_light, within),
        &mix_hex(start_dark, end_dark, within),
    );

    let bar_x = if progress < 10 { 84 } else { 104 };
    let bar_w = 276 - bar_x;
    let bar_y = y + 21;
    let fill_w = if progress == 0 {
        0.0
    } else {
        (f64::from(bar_w) * within).max(6.0)
    };
    let bar_defs = format!(
        r##"<defs><linearGradient id="rank-bar" x1="0" y1="0" x2="1" y2="0"><stop offset="0" class="pb0"/><stop offset="1" class="pb1"/></linearGradient><linearGradient id="rank-scan-grad"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".55" stop-color="#fff" stop-opacity=".22"/><stop offset=".8" stop-color="#fff" stop-opacity=".75"/><stop offset=".88" stop-color="#fff" stop-opacity=".18"/><stop offset=".95" stop-color="#fff" stop-opacity=".62"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient><radialGradient id="rank-tip-grad"><stop offset="0" stop-color="#fff" stop-opacity=".95"/><stop offset=".55" stop-color="#fff" stop-opacity=".35"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></radialGradient><clipPath id="rank-bar-clip"><rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="12" rx="6"/></clipPath><clipPath id="rank-fill-clip"><rect x="{bar_x}" y="{bar_y}" width="{fill_w:.1}" height="12" rx="6"/></clipPath></defs><style>.pb0 {{ stop-color: {start_light} }} .pb1 {{ stop-color: {end_light} }} @media (prefers-color-scheme: dark) {{ .pb0 {{ stop-color: {start_dark} }} .pb1 {{ stop-color: {end_dark} }} }}</style>"##
    );
    let dial_cy = y + 112;
    let scan_x0 = bar_x - 74;
    let scan_pts = format!(
        "{scan_x0},{} {},{bar_y} {},{bar_y} {},{}",
        bar_y + 12,
        scan_x0 + 6,
        scan_x0 + 70,
        scan_x0 + 64,
        bar_y + 12
    );
    let tip_fx = if fill_w >= 10.0 {
        format!(
            r#"<circle class="rank-tip" cx="{:.1}" cy="{}" r="7" fill="url(#rank-tip-grad)"/>"#,
            f64::from(bar_x) + fill_w - 4.0,
            bar_y + 6
        )
    } else {
        String::new()
    };

    body.push(tint);
    body.push(bar_defs);
    body.push(label_i(
        18,
        y + 4,
        &format!("Progress to {goal}"),
        "meta",
        "start",
        None,
    ));
    body.push(label_i(
        17,
        y + 39,
        &format!("{progress}%"),
        "score progress",
        "start",
        None,
    ));
    body.push(format!(
        r#"<rect class="bar-track" x="{bar_x}" y="{bar_y}" width="{bar_w}" height="12" rx="6"/>"#
    ));
    body.push(format!(
        r#"<rect class="bar-fill" x="{bar_x}" y="{bar_y}" width="{fill_w:.1}" height="12" rx="6" fill="url(#rank-bar)" clip-path="url(#rank-bar-clip)"/>"#
    ));
    if fill_w > 0.0 {
        body.push(format!(
            r#"<g class="fx" clip-path="url(#rank-fill-clip)"><rect class="bar-gloss" x="{bar_x}" y="{}" width="{fill_w:.1}" height="3.5" rx="1.75"/><polygon class="rank-scan" points="{scan_pts}" fill="url(#rank-scan-grad)"/>{tip_fx}</g>"#,
            bar_y + 1
        ));
    }
    body.extend(grade_dial(data, 376, dial_cy, Some(grade), within, false));
    let dial_cap = match upcoming {
        None => format!("Top {score:.2}%"),
        Some(up) => format!(
            "Top {:.1}%  ·  {} at {}%",
            shown_top(score, Some(target)),
            up.as_str(),
            fmt_g(target)
        ),
    };
    body.push(label_i(
        376,
        dial_cy + 22,
        &dial_cap,
        "meta",
        "middle",
        None,
    ));

    let mut line = y + 45;
    for (_, _, text) in &singles {
        line += 19;
        let (size, font_px) = if text.len() > 36 {
            (" xtight", 11.5)
        } else if text.len() > 28 {
            (" tight", 13.5)
        } else {
            ("", 15.0)
        };
        body.push(label_i(
            18,
            line,
            text,
            &format!("comparison progress{size}"),
            "start",
            fit_width(text, font_px, 264.0),
        ));
    }
    if !singles.is_empty() {
        line += 21;
        let reached = if singles.len() == 1 {
            format!("This alone reaches {goal}")
        } else {
            format!("Any one of these reaches {goal}")
        };
        body.push(label_i(18, line, &reached, "meta", "start", None));
    }
    if !quest_tasks.is_empty() {
        let q_title = if singles.is_empty() {
            format!("Quest: do all {} to reach {goal}", quest_tasks.len())
        } else {
            format!("Or a quest: do all {}", quest_tasks.len())
        };
        line = quest_box(
            body,
            if singles.is_empty() {
                y + 51
            } else {
                line + 13
            },
            counts,
            &quest_tasks,
            &q_title,
        );
    }
    (
        (line + 13).max(y + 146),
        format!(", {progress}% of the way to {goal}"),
    )
}

fn unknown_panel(
    data: &EngineData,
    body: &mut Vec<String>,
    y: i32,
    counts: [Option<u128>; 6],
) -> (i32, String) {
    body.push(label_i(
        18,
        y + 4,
        "What GitHub answered",
        "heading",
        "start",
        None,
    ));
    let names = [
        "Commits",
        "Pull requests",
        "Issues",
        "Reviews",
        "Stars",
        "Followers",
    ];
    for (i, (name, count)) in names.iter().zip(counts.iter()).enumerate() {
        let row_y = y + 35 + 22 * (i as i32);
        let text = count.map_or_else(
            || "–".to_owned(),
            |c| format_readable_i128(c as i128, 100_000_000_000),
        );
        body.push(label_i(
            18,
            row_y,
            name,
            if count.is_none() { "meta" } else { "" },
            "start",
            None,
        ));
        body.push(label_i(
            268,
            row_y,
            &text,
            if count.is_none() { "capped" } else { "number" },
            "end",
            fit_width(&text, 15.0, 150.0),
        ));
    }
    body.extend(grade_dial(data, 376, y + 112, None, 0.0, false));
    body.push(label_i(
        376,
        y + 134,
        "Rank unknown",
        "meta",
        "middle",
        None,
    ));
    body.push(label_i(
        18,
        y + 174,
        "Without the rest, any rank would be a guess",
        "meta",
        "start",
        None,
    ));
    (y + 186, String::new())
}

fn heat_style(light: &[String; 4], dark: &[String; 4]) -> String {
    let levels = |cols: &[String; 4]| -> String {
        cols.iter()
            .enumerate()
            .map(|(i, c)| format!(".e{i} {{ fill: {c} }}"))
            .collect::<Vec<_>>()
            .join(" ")
    };
    format!(
        "<style>{} .heat-glint {{ fill: #fff; opacity: 0; animation: heat-glint 4.8s ease-in-out infinite }} \
.heat-today {{ animation: heat-breathe 2.6s ease-in-out infinite }} \
@keyframes heat-glint {{ 0%, 55%, 100% {{ opacity: 0 }} 24% {{ opacity: .45 }} }} \
@keyframes heat-breathe {{ 50% {{ opacity: .38 }} }} \
@media (prefers-reduced-motion: reduce) {{ .heat-glint, .heat-today {{ animation: none }} .heat-glint {{ opacity: 0 }} }} \
@media (prefers-color-scheme: dark) {{ {} }}</style>",
        levels(light),
        levels(dark)
    )
}

/// Build the contribution streak status pill copy.
#[must_use]
pub fn streak_status(
    data: &EngineData,
    current: u32,
    longest: u32,
    record: bool,
    quiet: Option<u32>,
) -> String {
    if current == 0 {
        let Some(q) = quiet else {
            return data.first_commit.clone();
        };
        let tpl = data
            .quiet
            .iter()
            .rev()
            .find(|(start, _)| *start <= q)
            .map_or("", |(_, line)| line.as_str());
        let n_val = if q < 365 { q } else { q / 365 };
        return tpl.replace("{n}", &comma_u128(u128::from(n_val)));
    }
    if let Some((_, line)) = data.milestones.iter().find(|(k, _)| *k == current) {
        return line.clone();
    }
    if record {
        return data
            .record_run
            .iter()
            .rev()
            .find(|(start, _)| *start <= current)
            .map_or_else(String::new, |(_, line)| line.clone());
    }
    let left = longest.saturating_sub(current) + 1;
    if current == 1 && longest >= 30 {
        return data
            .day_one_again
            .replace("{n}", &comma_u128(u128::from(left)));
    }
    if current.saturating_mul(2) >= longest {
        if let Some((_, line)) = data.last_days.iter().find(|(k, _)| *k == left) {
            return line.clone();
        }
    }
    let ratio = f64::from(current) / f64::from(longest.max(1));
    let tpl = data
        .chase
        .iter()
        .rev()
        .find(|(start, _)| *start <= ratio)
        .map_or("", |(_, line)| line.as_str());
    tpl.replace("{n}", &comma_u128(u128::from(left)))
}

fn mythic(height: i32) -> Vec<String> {
    let stops = |cols: &[&str]| -> String {
        let last = (cols.len() - 1) as f64;
        let mut s = String::new();
        for (i, c) in cols.iter().enumerate() {
            let _ = write!(
                s,
                r#"<stop offset="{}" stop-color="{c}"/>"#,
                fmt_g((i as f64) / last)
            );
        }
        s
    };
    vec![
        format!(
            r#"<defs><linearGradient id="neon" x2="1" y2="1">{}</linearGradient><linearGradient id="sweep">{}</linearGradient><clipPath id="card"><rect width="480" height="{height}" rx="14"/></clipPath></defs>"#,
            stops(&["#ff006e", "#7a0bc0", "#00e5ff"]),
            stops(&["#ffffff00", "#ffffff66", "#ffffff00"])
        ),
        "<style>.hero { filter: drop-shadow(0 0 6px #ff006e) drop-shadow(0 0 10px #00e5ff) } .sweep { animation: sweep 4s ease-in-out infinite } @keyframes sweep { from { transform: translateX(-200px) } to { transform: translateX(560px) } } @media (prefers-reduced-motion: reduce) { .sweep { animation: none; opacity: 0 } }</style>".to_owned(),
        format!(
            r#"<g clip-path="url(#card)"><rect class="sweep" x="0" y="0" width="140" height="{height}" fill="url(#sweep)" transform="skewX(-20)"/></g>"#
        ),
        format!(
            r#"<rect x="1" y="1" width="478" height="{}" rx="13" fill="none" stroke="url(#neon)" stroke-width="2"/>"#,
            height - 2
        ),
    ]
}

fn finish_rank_card(
    data: &EngineData,
    mut body: Vec<String>,
    height: i32,
    grade: Option<Grade>,
    counts_full: Option<RankCounts>,
    gradient: &[String; 2],
    notes: &str,
) -> String {
    if grade == Some(Grade::S) {
        body.extend(mythic(height));
    }
    let is_conq = conquered(grade, counts_full);
    if is_conq {
        let mut back = summit_back(data, height);
        back.append(&mut body);
        body = back;
        let comet = format!(
            r#"<rect x="1.5" y="1.5" width="477" height="{}" rx="13" fill="none" stroke-linecap="round" pathLength="100" "#,
            height - 3
        );
        body.push(format!(
            r#"<g class="fx" aria-hidden="true">{comet}stroke="url(#prism)" stroke-width="3"/>{comet}stroke-width="3" stroke-dasharray="5 45" class="comet lit"/></g>"#
        ));
    }
    let title = format!(
        "README rank {} ({}){notes}",
        grade.map_or("?", Grade::as_str),
        data.tier_name(grade, is_conq)
    );
    let mut svg = String::with_capacity(12_000);
    let _ = writeln!(
        svg,
        r#"<svg xmlns="http://www.w3.org/2000/svg" width="480" height="{height}" viewBox="0 0 480 {height}" role="img"><title>{}</title>"#,
        escape_xml(&title)
    );
    let _ = writeln!(svg, "<style>{CORE_STYLE}</style>");
    let _ = writeln!(
        svg,
        r#"<defs><linearGradient id="ink" x2="1" y2="1" gradientUnits="objectBoundingBox"><stop stop-color="{}"/><stop offset="1" stop-color="{}"/></linearGradient></defs>"#,
        gradient[0], gradient[1]
    );
    let _ = writeln!(
        svg,
        r#"<rect class="surface" x="0.5" y="0.5" width="479" height="{}" rx="14"/>"#,
        height - 1
    );
    for part in body {
        svg.push_str(&part);
        svg.push('\n');
    }
    svg.push_str("</svg>\n");
    svg
}

/// Render the full README Rank & Contribution Streak SVG card (`metrics-activity.svg`).
#[must_use]
pub fn render_rank_streak(
    data: &EngineData,
    daily_history: Option<&[u64]>,
    joined: CivilDate,
    today: CivilDate,
    grade: Option<Grade>,
    raw_counts: Option<[Option<u128>; 6]>,
) -> String {
    let loaded = daily_history.is_some();
    let start = joined.min(today);
    let metrics = daily_history.map(|d| contribution_metrics_dated(d, start));

    let counts_full = raw_counts.and_then(|arr| {
        Some(RankCounts::from_array([
            arr[0]?, arr[1]?, arr[2]?, arr[3]?, arr[4]?, arr[5]?,
        ]))
    });
    let theme = data.theme(grade);
    let summit = conquered(grade, counts_full);

    let caption = if summit {
        format!(
            "{}  ·  EVERY STAT MAXED",
            data.conqueror.to_ascii_uppercase()
        )
    } else {
        format!(
            "GITHUB README RANK  ·  {}",
            data.tier_name(grade, false).to_ascii_uppercase()
        )
    };
    let hero_val = grade.map_or_else(
        || "Rank can't be calculated".to_owned(),
        |g| format!("Grade {}", g.as_str()),
    );
    let mut body = rank_banner(data, &caption, &hero_val, grade, raw_counts, summit);

    let total = metrics.as_ref().map_or(0, |m| m.total);
    let total_str = if total < 10_u128.pow(15) {
        comma_u128(total)
    } else {
        format_readable_i128(total as i128, 10_u128.pow(15))
    };
    let joined_str = joined.format_short_joined();
    let headline = if loaded {
        format!("{total_str} contributions since {joined_str}")
    } else {
        format!("On GitHub since {joined_str}")
    };
    body.push(label_i(
        18,
        116,
        &headline,
        if loaded { "name" } else { "name date" },
        "start",
        fit_width(&headline, 17.0, 444.0),
    ));

    let grade_row = [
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
    for (i, g) in grade_row.iter().enumerate() {
        let x = 18 + (i as i32) * 50;
        let active = grade == Some(*g) || summit;
        let fill = if active {
            let col = if summit {
                &data.rank_themes[*g as usize].light_badge
            } else {
                &theme.light_badge
            };
            format!(r#"fill="{col}""#)
        } else {
            r#"class="track""#.to_owned()
        };
        body.push(format!(
            r#"<rect x="{x}" y="133" width="42" height="30" rx="8" {fill}/>"#
        ));
        let lbl_cls = if active {
            "kicker"
        } else if grade.is_some() {
            "number"
        } else {
            "meta"
        };
        body.push(label_i(x + 21, 154, g.as_str(), lbl_cls, "middle", None));
    }

    let (panel_end, progress_note) = match (raw_counts, grade, counts_full) {
        (None, _, _) => (196, String::new()),
        (Some(_), Some(g), Some(full)) => rank_panel(data, &mut body, 196, g, full),
        (Some(arr), _, _) => unknown_panel(data, &mut body, 196, arr),
    };
    let top = if panel_end > 196 {
        let t = panel_end + 40;
        body.push(format!(
            r#"<line x1="18" y1="{}" x2="462" y2="{}" class="divider"/>"#,
            t - 34,
            t - 34
        ));
        t
    } else {
        200
    };

    let Some(m) = metrics else {
        body.push(label_i(
            18,
            top,
            "Contribution streak",
            "heading",
            "start",
            None,
        ));
        body.push(label_i(
            462,
            top - 2,
            "Didn't load. Try again",
            "meta",
            "end",
            None,
        ));
        for i in 0..30 {
            body.push(format!(
                r#"<rect x="{:.1}" y="{}" width="12" height="12" rx="3" class="track"/>"#,
                18.0 + f64::from(i) * 14.8,
                top + 18
            ));
        }
        return finish_rank_card(
            data,
            body,
            top + 48,
            grade,
            counts_full,
            &theme.gradient,
            &progress_note,
        );
    };

    let on_record = m.current > 0 && m.current >= m.longest;
    let mut streak_defs = String::from(
        r##"<linearGradient id="streak-wave" gradientUnits="userSpaceOnUse" x1="109" y1="0" x2="231.5" y2="0" spreadMethod="repeat"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".35" stop-color="#fff" stop-opacity=".08"/><stop offset=".55" stop-color="#fff" stop-opacity=".38"/><stop offset=".75" stop-color="#fff" stop-opacity=".08"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>"##,
    );
    let (current_color, longest_color) = if on_record {
        let n_bar = data.rainbow_bar.len().max(1);
        let mut static_stops = String::new();
        for (i, c) in data.rainbow_bar.iter().enumerate() {
            let _ = write!(
                static_stops,
                r#"<stop offset="{:.3}" stop-color="{c}"/>"#,
                (i as f64) / ((n_bar - 1).max(1) as f64)
            );
        }
        let mut rb_stops = String::new();
        for (i, c) in data.rainbow_bar.iter().enumerate() {
            let _ = write!(
                rb_stops,
                r#"<stop offset="{:.3}" stop-color="{c}"/>"#,
                (i as f64) / (n_bar as f64)
            );
        }
        if let Some(first) = data.rainbow_bar.first() {
            let _ = write!(rb_stops, r#"<stop offset="1" stop-color="{first}"/>"#);
        }
        let _ = write!(
            streak_defs,
            r#"<linearGradient id="rainbow">{static_stops}</linearGradient>"#
        );
        let _ = write!(
            streak_defs,
            r#"<linearGradient id="rainbow-flow" gradientUnits="userSpaceOnUse" x1="109" y1="0" x2="354" y2="0" spreadMethod="repeat">{rb_stops}</linearGradient>"#
        );
        ("url(#rainbow)".to_owned(), "url(#rainbow)".to_owned())
    } else {
        (
            mix_hex(
                "#8995a6",
                &theme.vivid,
                f64::from(m.current) / f64::from(m.longest.max(1)),
            ),
            theme.vivid.clone(),
        )
    };

    let streak_rows = [
        (top + 33, "Current", m.current, &current_color),
        (top + 66, "Longest", m.longest, &longest_color),
    ];
    for (idx, &(y, _, days, _)) in streak_rows.iter().enumerate() {
        let width = 245.0 * f64::from(days) / f64::from(m.longest.max(1));
        if width > 0.0 {
            let _ = write!(
                streak_defs,
                r#"<clipPath id="streak-bar-{idx}"><rect x="109" y="{}" width="{width:.1}" height="9" rx="4"/></clipPath>"#,
                y - 11
            );
        }
    }
    body.push(format!("<defs>{streak_defs}</defs>"));

    for (idx, &(y, caption, days, color)) in streak_rows.iter().enumerate() {
        body.push(label_i(18, y, caption, "", "start", None));
        body.push(format!(
            r#"<rect class="track" x="109" y="{}" width="245" height="9" rx="4"/>"#,
            y - 11
        ));
        let width = 245.0 * f64::from(days) / f64::from(m.longest.max(1));
        body.push(format!(
            r#"<rect fill="{color}" x="109" y="{}" width="{width:.1}" height="9" rx="4"/>"#,
            y - 11
        ));
        if width > 0.0 {
            let flow = if on_record {
                format!(
                    r#"<rect class="streak-flow" x="109" y="{}" width="490" height="9" fill="url(#rainbow-flow)"/>"#,
                    y - 11
                )
            } else {
                String::new()
            };
            let delay = if idx > 0 {
                r#" style="animation-delay:-1.3s""#
            } else {
                ""
            };
            body.push(format!(
                r#"<g class="fx" clip-path="url(#streak-bar-{idx})">{flow}<rect class="bar-gloss" x="109" y="{}" width="{width:.1}" height="2.6" rx="1.3"/><rect class="streak-wave" x="-13.5" y="{}" width="367.5" height="9" fill="url(#streak-wave)"{delay}/></g>"#,
                y - 10,
                y - 11
            ));
        }
        let day_txt = if days == 1 {
            "1 day".to_owned()
        } else {
            format!("{} days", comma_u128(u128::from(days)))
        };
        body.push(label_i(462, y, &day_txt, "number", "end", None));
    }

    let quiet_days = m.last.map(|l| today.days_since(l).max(0) as u32);
    let status = streak_status(data, m.current, m.longest, m.record, quiet_days);
    let chip_w = (status.chars().count() as f64) * 6.6 + 24.0;
    let flame_cls = if on_record {
        r#" class="fx flame-glow""#
    } else {
        ""
    };
    body.push(themed(
        "strip-accent",
        &theme.light_badge,
        &theme.dark_accent,
    ));
    body.push(format!(
        r#"<path transform="translate(14,{}) scale(.95)" fill="{current_color}" aria-hidden="true"{flame_cls} d="M12 23c-4.4 0-8-3.1-8-7.7 0-3.2 1.9-5.7 3.6-7.6.4 1.6 1.4 2.9 2.6 3.4C10 7.5 11.5 3.6 15 1c-.6 3 .5 5.4 2.1 7.4C18.8 10.4 20 12.6 20 15.3 20 19.9 16.4 23 12 23z"/>"#,
        top - 22
    ));
    body.push(label_i(
        42,
        top,
        "Contribution streak",
        "heading",
        "start",
        None,
    ));
    body.push(format!(
        r#"<rect class="stat-strip" x="{:.1}" y="{}" width="{chip_w:.1}" height="24" rx="12"/>"#,
        462.0 - chip_w,
        top - 20
    ));
    body.push(label(
        &format!("{}", 462.0 - chip_w / 2.0),
        &(top - 4).to_string(),
        &status,
        "stat-label",
        "middle",
        None,
    ));

    let heat_y = top + 92;
    let peak = m.counts_30.iter().copied().max().unwrap_or(0).max(1);
    let palette = data.heat_palette(m.active_30);
    body.push(heat_style(&palette.light, &palette.dark));
    body.push(label_i(
        18,
        heat_y,
        "Last 30 days",
        "stat-label",
        "start",
        None,
    ));
    body.push(label_i(166, heat_y, "quiet", "stat-label", "end", None));
    for (i, lvl) in ["track", "e0", "e1", "e2", "e3"].iter().enumerate() {
        body.push(format!(
            r#"<rect x="{}" y="{}" width="10" height="10" rx="2" class="{lvl}"/>"#,
            172 + 14 * (i as i32),
            heat_y - 9
        ));
    }
    body.push(label_i(
        244,
        heat_y,
        &palette.word,
        "stat-label",
        "start",
        None,
    ));
    body.push(label_i(
        462,
        heat_y,
        &format!("{} of 30 days active", m.active_30),
        "stat-label",
        "end",
        None,
    ));
    for (i, &count) in m.counts_30.iter().enumerate() {
        let x = 18.0 + (i as f64) * 14.8;
        if count > 0 {
            let level = ((4 * u128::from(count) - 1) / u128::from(peak)).min(3);
            let delay = -(4.8 - (i as f64) * 0.14);
            body.push(format!(
                r#"<rect x="{x:.1}" y="{}" width="12" height="12" rx="3" class="e{level}"/>"#,
                heat_y + 8
            ));
            body.push(format!(
                r#"<rect class="fx heat-glint" x="{:.1}" y="{:.1}" width="8" height="1.8" rx="0.9" style="animation-delay:{delay:.2}s" aria-hidden="true"/>"#,
                x + 2.0,
                f64::from(heat_y) + 9.2
            ));
        } else {
            body.push(format!(
                r#"<rect x="{x:.1}" y="{}" width="12" height="12" rx="3" class="track"/>"#,
                heat_y + 8
            ));
        }
    }
    body.push(format!(
        r#"<rect x="{:.1}" y="{:.1}" width="15" height="15" rx="4" fill="none" class="strip-accent-line heat-today" stroke-width="1.5"/>"#,
        18.0 + 29.0 * 14.8 - 1.5,
        f64::from(heat_y) + 6.5
    ));

    let average = (m.span_sum as f64) / (m.span as f64);
    let avg_num = if average < 10_000.0 {
        format!("{average:.2}")
    } else {
        format_readable_i128(average.round() as i128, 10_000)
    };
    let avg_title = format!("{average:.2}");
    let strip_y = heat_y + 36;
    body.push(format!(
        r#"<rect class="stat-strip" x="18" y="{strip_y}" width="444" height="56" rx="10"/>"#
    ));
    let avg_x = if let Some(best_end) = m.best_end {
        let best_start = best_end.add_days(-(i64::from(m.longest.saturating_sub(1))));
        body.push(format!(
            r#"<g transform="translate(32,{})" fill="none" class="strip-accent-line" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="1" y="2.5" width="11" height="9.5" rx="2"/><line x1="1" y1="6" x2="12" y2="6"/><line x1="4" y1="1" x2="4" y2="3.5"/><line x1="9" y1="1" x2="9" y2="3.5"/></g>"#,
            strip_y + 10
        ));
        body.push(label_i(
            50,
            strip_y + 21,
            "Best streak",
            "stat-label",
            "start",
            None,
        ));
        body.push(label_i(
            32,
            strip_y + 42,
            &format!(
                "{} – {}",
                best_start.format_padded_mon(),
                best_end.format_padded_mon()
            ),
            "stat-value",
            "start",
            None,
        ));
        body.push(format!(
            r#"<line x1="272" y1="{}" x2="272" y2="{}" class="divider"/>"#,
            strip_y + 11,
            strip_y + 45
        ));
        288
    } else {
        32
    };
    let span_label = format!(
        "Last {} day{} · avg",
        m.span,
        if m.span > 1 { "s" } else { "" }
    );
    let avg_fit = fit_width(
        &format!("{avg_num} / day"),
        14.0,
        if m.best_end.is_some() { 162.0 } else { 416.0 },
    )
    .map_or_else(String::new, |w| {
        format!(
            r#" textLength="{}" lengthAdjust="spacingAndGlyphs""#,
            fmt_g(w)
        )
    });
    body.push(format!(
        r#"<g transform="translate({avg_x},{})" fill="none" class="strip-accent-line" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="1,7 3.5,7 5.2,2.5 7.8,11 9.5,7 12,7"/></g>"#,
        strip_y + 10
    ));
    body.push(label_i(
        avg_x + 18,
        strip_y + 21,
        &span_label,
        "stat-label",
        "start",
        None,
    ));
    body.push(format!(
        r#"<text x="{avg_x}" y="{}" class="stat-value" text-anchor="start"{avg_fit}><tspan class="number">{}</tspan><tspan class="stat-unit"> / day</tspan></text>"#,
        strip_y + 42,
        escape_xml(&avg_num)
    ));

    let notes = format!(
        "{progress_note}, current streak {} days, best {} days, {avg_title} contributions a day",
        m.current, m.longest
    );
    finish_rank_card(
        data,
        body,
        strip_y + 74,
        grade,
        counts_full,
        &theme.gradient,
        &notes,
    )
}
