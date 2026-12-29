//! Typed configuration data loaded once from `.github/scripts/data/*.json` (in CI/tests or WASM init).

use std::error::Error;
use std::fmt;

use crate::json::{self, JsonVal, ParseJsonError};
use crate::rank::Grade;

/// Error returned when loading [`EngineData`] from bundled configuration JSON fails.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum DataError {
    /// Input was not valid JSON.
    Json(ParseJsonError),
    /// A required top-level or nested configuration field was missing.
    MissingField(&'static str),
    /// A required non-empty array (`heat_palettes` or `stages`) contained zero entries.
    EmptyCollection(&'static str),
}

impl fmt::Display for DataError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Json(err) => write!(f, "invalid bundle json: {err}"),
            Self::MissingField(field) => write!(f, "missing required config field: {field}"),
            Self::EmptyCollection(field) => {
                write!(f, "config collection must not be empty: {field}")
            }
        }
    }
}

impl Error for DataError {
    fn source(&self) -> Option<&(dyn Error + 'static)> {
        match self {
            Self::Json(err) => Some(err),
            Self::MissingField(_) | Self::EmptyCollection(_) => None,
        }
    }
}

impl From<ParseJsonError> for DataError {
    fn from(err: ParseJsonError) -> Self {
        Self::Json(err)
    }
}

/// Colour theme for a single README rank grade (matches `card-themes.json`).
#[derive(Clone, Debug)]
pub struct RankTheme {
    /// Banner gradient `[start, end]`.
    pub gradient: [String; 2],
    /// Dark-mode accent colour.
    pub dark_accent: String,
    /// Light-mode badge / progress colour.
    pub light_badge: String,
    /// Vivid dial / bar colour.
    pub vivid: String,
    /// 4 crest crystal facet colours `[dark, mid, bright, highlight]`.
    pub levels: [String; 4],
    /// Crest aura glow colour.
    pub aura: String,
}

/// Summit (Conqueror `S★`) light or dark palette.
#[derive(Clone, Debug)]
pub struct SummitLook {
    /// Card background fill.
    pub card: String,
    /// Stat strip background fill.
    pub strip: String,
    /// Bar track fill.
    pub track: String,
    /// Divider/border stroke.
    pub line: String,
    /// Starfield dot colour.
    pub dots: String,
    /// Headline sign colour.
    pub sign: String,
    /// Comet stroke colour.
    pub comet: String,
    /// Banner ink gradient `[start, end]`.
    pub ink: [String; 2],
    /// Drop-shadow glow tint.
    pub lit: String,
    /// Ambient glow stop opacity.
    pub glow: f64,
    /// 6 neon colours for the 6 stat rows.
    pub neon: [String; 6],
}

/// 30-day contribution heatmap palette entry.
#[derive(Clone, Debug)]
pub struct HeatPalette {
    /// Minimum active days threshold.
    pub min_days: u32,
    /// Short descriptor (`"meh"`, `"on fire"`, `"INFERNO"`).
    pub word: String,
    /// 4 light-mode tile colours.
    pub light: [String; 4],
    /// 4 dark-mode tile colours.
    pub dark: [String; 4],
}

/// Pet evolution stage (either core/stack/game/meme/rank or one of the 197 world countries).
#[derive(Clone, Debug)]
pub struct StageDef {
    /// Cycle 1 unlock level threshold.
    pub level: u128,
    /// Fallback or native emoji.
    pub emoji: String,
    /// Stage display name.
    pub name: String,
    /// Primary XP bar colour (`#rrggbb`).
    pub colour: String,
    /// Four hunger-tier moods (`[full, content, hungry, starving]`).
    pub moods: [String; 4],
    /// Optional icon spec (`data:image/...` or `rank:S★`).
    pub icon: Option<String>,
    /// True for the 197 native-language country stages (`translate="no"` on mood).
    pub native: bool,
}

/// All static JSON configuration needed to render rank & pet cards in Rust / WASM.
#[derive(Clone, Debug)]
pub struct EngineData {
    /// Grade themes indexed by `Grade as usize` (`S=0 .. C=8`).
    pub rank_themes: [RankTheme; 9],
    /// Tier names indexed by `Grade as usize`.
    pub tiers: [String; 9],
    /// Conqueror tier display name.
    pub conqueror: String,
    /// Unknown-rank fallback theme.
    pub unknown: RankTheme,
    /// 6 rainbow bar stops for record streaks.
    pub rainbow_bar: Vec<String>,
    /// Dial rainbow light/dark stops.
    pub rainbow_light: Vec<String>,
    /// Dial rainbow dark stops.
    pub rainbow_dark: Vec<String>,
    /// Conqueror summit light palette.
    pub summit_light: SummitLook,
    /// Conqueror summit dark palette.
    pub summit_dark: SummitLook,
    /// 7 prism gradient stops.
    pub prism: Vec<String>,
    /// Per-grade needle `[light, dark]` colours (`None` for `S`, which uses rainbow/neon).
    pub needle: [Option<[String; 2]>; 9],
    /// Neon needle light stops (Conqueror).
    pub neon_light: Vec<String>,
    /// Neon needle dark stops (Conqueror).
    pub neon_dark: Vec<String>,
    /// Off/disabled dial stroke colour.
    pub off: String,
    /// 30-day heatmap palettes sorted ascending by `min_days`.
    pub heat_palettes: Vec<HeatPalette>,
    /// Exact-day milestone messages `(days, copy)`.
    pub milestones: Vec<(u32, String)>,
    /// Record-run copy thresholds `(min_days, copy)`.
    pub record_run: Vec<(u32, String)>,
    /// Chase copy thresholds `(min_ratio, copy)`.
    pub chase: Vec<(f64, String)>,
    /// Last-days countdown messages `(days_left, copy)`.
    pub last_days: Vec<(u32, String)>,
    /// Quiet-days copy thresholds `(min_days, copy)`.
    pub quiet: Vec<(u32, String)>,
    /// Copy when no commits ever recorded.
    pub first_commit: String,
    /// Copy for Day 1 after a 30+ day record.
    pub day_one_again: String,
    /// All 305 stages sorted ascending by `level`.
    pub stages: Vec<StageDef>,
}

fn s(v: Option<&JsonVal>) -> String {
    v.and_then(JsonVal::as_str).unwrap_or_default().to_owned()
}

fn arr_strings(v: Option<&JsonVal>) -> Vec<String> {
    v.and_then(JsonVal::as_arr)
        .map_or_default(|a| a.iter().map(|x| s(Some(x))).collect())
}

fn arr2(v: Option<&JsonVal>) -> [String; 2] {
    let mut list = arr_strings(v);
    list.resize(2, String::new());
    [std::mem::take(&mut list[0]), std::mem::take(&mut list[1])]
}

fn arr4(v: Option<&JsonVal>) -> [String; 4] {
    let mut list = arr_strings(v);
    list.resize(4, String::new());
    [
        std::mem::take(&mut list[0]),
        std::mem::take(&mut list[1]),
        std::mem::take(&mut list[2]),
        std::mem::take(&mut list[3]),
    ]
}

fn arr6(v: Option<&JsonVal>) -> [String; 6] {
    let mut list = arr_strings(v);
    list.resize(6, String::new());
    [
        std::mem::take(&mut list[0]),
        std::mem::take(&mut list[1]),
        std::mem::take(&mut list[2]),
        std::mem::take(&mut list[3]),
        std::mem::take(&mut list[4]),
        std::mem::take(&mut list[5]),
    ]
}

fn parse_theme(v: &JsonVal) -> RankTheme {
    RankTheme {
        gradient: arr2(v.get("gradient")),
        dark_accent: s(v.get("dark_accent")),
        light_badge: s(v.get("light_badge")),
        vivid: s(v.get("vivid")),
        levels: arr4(v.get("levels")),
        aura: s(v.get("aura")),
    }
}

fn parse_summit(v: &JsonVal) -> SummitLook {
    SummitLook {
        card: s(v.get("card")),
        strip: s(v.get("strip")),
        track: s(v.get("track")),
        line: s(v.get("line")),
        dots: s(v.get("dots")),
        sign: s(v.get("sign")),
        comet: s(v.get("comet")),
        ink: arr2(v.get("ink")),
        lit: s(v.get("lit")),
        glow: v.get("glow").and_then(JsonVal::as_f64).unwrap_or(0.2),
        neon: arr6(v.get("neon")),
    }
}

fn parse_stage_level(v: Option<&JsonVal>) -> u128 {
    match v {
        Some(JsonVal::Num(s) | JsonVal::Str(s)) => {
            let trimmed = s.trim();
            if let Ok(exact) = trimmed.parse::<u128>() {
                return exact;
            }
            if let Ok(f) = trimmed.parse::<f64>() {
                if f.is_finite() && f >= 0.0 && f < (u128::MAX as f64) {
                    return f.round() as u128;
                }
            }
            0
        }
        _ => 0,
    }
}

fn parse_stages_into(v: &JsonVal, out: &mut Vec<StageDef>) {
    let Some(arr) = v.get("stages").and_then(JsonVal::as_arr) else {
        return;
    };
    for item in arr {
        let level = parse_stage_level(item.get("level"));
        out.push(StageDef {
            level,
            emoji: s(item.get("emoji")),
            name: s(item.get("name")),
            colour: s(item.get("colour")),
            moods: arr4(item.get("moods")),
            icon: item
                .get("icon")
                .and_then(JsonVal::as_str)
                .map(ToOwned::to_owned),
            native: item
                .get("native")
                .and_then(JsonVal::as_bool)
                .unwrap_or(false),
        });
    }
}

const ALL_GRADES: [Grade; 9] = [
    Grade::S,
    Grade::APlus,
    Grade::A,
    Grade::AMinus,
    Grade::BPlus,
    Grade::B,
    Grade::BMinus,
    Grade::CPlus,
    Grade::C,
];

impl EngineData {
    /// Parse bundled JSON `{card_themes, streak_copy, pet_stages, pet_countries}`.
    ///
    /// # Errors
    /// Returns [`DataError`] if `raw` is malformed JSON, lacks required theme/stage fields,
    /// or defines empty `heat_palettes` / `stages`.
    pub fn from_bundle_json(raw: &str) -> Result<Self, DataError> {
        let root = json::parse(raw)?;
        let themes = root
            .get("card_themes")
            .ok_or(DataError::MissingField("card_themes"))?;
        let streak = root
            .get("streak_copy")
            .ok_or(DataError::MissingField("streak_copy"))?;
        let core_stages = root
            .get("pet_stages")
            .ok_or(DataError::MissingField("pet_stages"))?;
        let country_stages = root
            .get("pet_countries")
            .ok_or(DataError::MissingField("pet_countries"))?;

        let rt_obj = themes
            .get("rank_themes")
            .ok_or(DataError::MissingField("rank_themes"))?;
        let tiers_obj = themes
            .get("tiers")
            .ok_or(DataError::MissingField("tiers"))?;
        let needle_obj = themes
            .get("needle")
            .ok_or(DataError::MissingField("needle"))?;
        let unknown = parse_theme(
            themes
                .get("unknown")
                .ok_or(DataError::MissingField("unknown"))?,
        );

        let rank_themes = ALL_GRADES.map(|g| {
            rt_obj
                .get(g.as_str())
                .map_or_else(|| unknown.clone(), parse_theme)
        });
        let tiers = ALL_GRADES.map(|g| s(tiers_obj.get(g.as_str())));
        let needle = ALL_GRADES.map(|g| needle_obj.get(g.as_str()).map(|v| arr2(Some(v))));

        let summit_obj = themes
            .get("summit")
            .ok_or(DataError::MissingField("summit"))?;
        let summit_light = parse_summit(
            summit_obj
                .get("light")
                .ok_or(DataError::MissingField("summit.light"))?,
        );
        let summit_dark = parse_summit(
            summit_obj
                .get("dark")
                .ok_or(DataError::MissingField("summit.dark"))?,
        );

        let heat_palettes: Vec<HeatPalette> = streak
            .get("heat_palettes")
            .and_then(JsonVal::as_arr)
            .map_or_default(|arr| {
                arr.iter()
                    .map(|p| HeatPalette {
                        min_days: p
                            .get("min_days")
                            .and_then(JsonVal::as_i64)
                            .unwrap_or(0)
                            .max(0) as u32,
                        word: s(p.get("word")),
                        light: arr4(p.get("light")),
                        dark: arr4(p.get("dark")),
                    })
                    .collect()
            });

        let parse_u32_map = |key: &str| -> Vec<(u32, String)> {
            streak
                .get(key)
                .and_then(JsonVal::as_obj)
                .map_or_default(|entries| {
                    entries
                        .iter()
                        .filter_map(|(k, v)| Some((k.parse::<u32>().ok()?, s(Some(v)))))
                        .collect()
                })
        };
        let parse_day_thresholds = |key: &str| -> Vec<(u32, String)> {
            streak
                .get(key)
                .and_then(JsonVal::as_arr)
                .map_or_default(|arr| {
                    arr.iter()
                        .filter_map(|row| {
                            let a = row.as_arr()?;
                            Some((a.first()?.as_i64()?.max(0) as u32, s(a.get(1))))
                        })
                        .collect()
                })
        };
        let parse_ratio_thresholds = |key: &str| -> Vec<(f64, String)> {
            streak
                .get(key)
                .and_then(JsonVal::as_arr)
                .map_or_default(|arr| {
                    arr.iter()
                        .filter_map(|row| {
                            let a = row.as_arr()?;
                            Some((a.first()?.as_f64()?, s(a.get(1))))
                        })
                        .collect()
                })
        };

        let mut stages = Vec::with_capacity(320);
        parse_stages_into(core_stages, &mut stages);
        parse_stages_into(country_stages, &mut stages);
        if heat_palettes.is_empty() {
            return Err(DataError::EmptyCollection("heat_palettes"));
        }
        if stages.is_empty() {
            return Err(DataError::EmptyCollection("stages"));
        }
        stages.sort_by_key(|st| st.level);

        Ok(Self {
            rank_themes,
            tiers,
            conqueror: s(themes.get("conqueror")),
            unknown,
            rainbow_bar: arr_strings(themes.get("rainbow_bar")),
            rainbow_light: arr_strings(themes.get("rainbow").and_then(|r| r.get("light"))),
            rainbow_dark: arr_strings(themes.get("rainbow").and_then(|r| r.get("dark"))),
            summit_light,
            summit_dark,
            prism: arr_strings(themes.get("prism")),
            needle,
            neon_light: arr_strings(themes.get("neon").and_then(|r| r.get("light"))),
            neon_dark: arr_strings(themes.get("neon").and_then(|r| r.get("dark"))),
            off: s(themes.get("off")),
            heat_palettes,
            milestones: parse_u32_map("milestones"),
            record_run: parse_day_thresholds("record_run"),
            chase: parse_ratio_thresholds("chase"),
            last_days: parse_u32_map("last_days"),
            quiet: parse_day_thresholds("quiet"),
            first_commit: s(streak.get("first_commit")),
            day_one_again: s(streak.get("day_one_again")),
            stages,
        })
    }

    /// Look up the [`RankTheme`] for a grade (or `unknown` if `None`).
    #[must_use]
    pub fn theme(&self, grade: Option<Grade>) -> &RankTheme {
        grade.map_or(&self.unknown, |g| &self.rank_themes[g as usize])
    }

    /// Look up the tier name for a grade (or `"unknown"` if `None`).
    #[must_use]
    pub fn tier_name(&self, grade: Option<Grade>, is_conquered: bool) -> &str {
        if is_conquered {
            &self.conqueror
        } else {
            grade.map_or("unknown", |g| self.tiers[g as usize].as_str())
        }
    }

    /// Pick the matching 30-day heatmap palette for `active_days`.
    #[must_use]
    pub fn heat_palette(&self, active_days: u32) -> &HeatPalette {
        self.heat_palettes
            .iter()
            .rev()
            .find(|p| p.min_days <= active_days)
            .unwrap_or(&self.heat_palettes[0])
    }
}
