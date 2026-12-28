//! README rank math and contribution-streak metrics mirroring `.github/scripts/metrics/core.py`.
//!
//! Uses exact `github-readme-stats/src/calculateRank.js` (`include_all_commits = true`, commit
//! median = 1,000) weights and thresholds.

use std::fmt;

use crate::date::CivilDate;

/// Upper score threshold for Conqueror (`S★`), matching `math.nextafter(0.005, 0)`.
pub const TOP_ZERO: f64 = 0.004_999_999_999_999_999;
/// Practical single-stat cap before switching to a multi-stat quest (`metrics/core.py`).
pub const MOST_OF_ANYTHING: u128 = 1_000_000;
/// Six rank levers `(singular, plural, RankStat)` in card display order.
pub const RANK_LEVERS: [(&str, &str, RankStat); 6] = [
    ("star", "stars", RankStat::Stars),
    ("PR", "PRs", RankStat::Prs),
    ("commit", "commits", RankStat::Commits),
    ("issue", "issues", RankStat::Issues),
    ("review", "reviews", RankStat::Reviews),
    ("follower", "followers", RankStat::Followers),
];

/// The six GitHub activity counters that determine a profile's README rank.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq, Hash)]
pub struct RankCounts {
    /// Total commits (all-time, `include_all_commits`).
    pub commits: u128,
    /// Total pull requests.
    pub prs: u128,
    /// Total issues.
    pub issues: u128,
    /// Total pull request reviews.
    pub reviews: u128,
    /// Total public stargazers.
    pub stars: u128,
    /// Total followers.
    pub followers: u128,
}

/// Identifies one of the six rank inputs.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Hash)]
pub enum RankStat {
    /// Commits (`median = 1000, weight = 2`, exponential CDF).
    Commits,
    /// Pull requests (`median = 50, weight = 3`, exponential CDF).
    Prs,
    /// Issues (`median = 25, weight = 1`, exponential CDF).
    Issues,
    /// Reviews (`median = 2, weight = 1`, exponential CDF).
    Reviews,
    /// Public stars (`median = 50, weight = 4`, log-normal CDF).
    Stars,
    /// Followers (`median = 10, weight = 1`, log-normal CDF).
    Followers,
}

impl RankStat {
    /// All six stats in canonical order (`commits, prs, issues, reviews, stars, followers`).
    pub const ALL: [Self; 6] = [
        Self::Commits,
        Self::Prs,
        Self::Issues,
        Self::Reviews,
        Self::Stars,
        Self::Followers,
    ];
}

impl RankCounts {
    /// Construct from `[commits, prs, issues, reviews, stars, followers]`.
    #[must_use]
    pub const fn from_array(a: [u128; 6]) -> Self {
        Self {
            commits: a[0],
            prs: a[1],
            issues: a[2],
            reviews: a[3],
            stars: a[4],
            followers: a[5],
        }
    }

    /// Return counts as `[commits, prs, issues, reviews, stars, followers]`.
    #[must_use]
    pub const fn as_array(self) -> [u128; 6] {
        [
            self.commits,
            self.prs,
            self.issues,
            self.reviews,
            self.stars,
            self.followers,
        ]
    }

    /// Read one stat by [`RankStat`].
    #[must_use]
    pub const fn get(self, stat: RankStat) -> u128 {
        match stat {
            RankStat::Commits => self.commits,
            RankStat::Prs => self.prs,
            RankStat::Issues => self.issues,
            RankStat::Reviews => self.reviews,
            RankStat::Stars => self.stars,
            RankStat::Followers => self.followers,
        }
    }

    /// Return a copy with `extra` added to `stat` (saturating on `u128::MAX`).
    #[must_use]
    pub const fn with_added(mut self, stat: RankStat, extra: u128) -> Self {
        match stat {
            RankStat::Commits => self.commits = self.commits.saturating_add(extra),
            RankStat::Prs => self.prs = self.prs.saturating_add(extra),
            RankStat::Issues => self.issues = self.issues.saturating_add(extra),
            RankStat::Reviews => self.reviews = self.reviews.saturating_add(extra),
            RankStat::Stars => self.stars = self.stars.saturating_add(extra),
            RankStat::Followers => self.followers = self.followers.saturating_add(extra),
        }
        self
    }
}

/// README letter grade ordered from best (`S`) to lowest (`C`).
#[derive(Clone, Copy, Debug, Eq, PartialEq, Ord, PartialOrd, Hash)]
pub enum Grade {
    /// Top 1%.
    S,
    /// Top 12.5%.
    APlus,
    /// Top 25%.
    A,
    /// Top 37.5%.
    AMinus,
    /// Top 50%.
    BPlus,
    /// Top 62.5%.
    B,
    /// Top 75%.
    BMinus,
    /// Top 87.5%.
    CPlus,
    /// Top 100%.
    C,
}

/// Inclusive upper percentile thresholds matching `metrics/core.py::RANK_LEVELS`.
pub const RANK_LEVELS: [(f64, Grade); 9] = [
    (1.0, Grade::S),
    (12.5, Grade::APlus),
    (25.0, Grade::A),
    (37.5, Grade::AMinus),
    (50.0, Grade::BPlus),
    (62.5, Grade::B),
    (75.0, Grade::BMinus),
    (87.5, Grade::CPlus),
    (100.0, Grade::C),
];

impl Grade {
    /// Map a percentile score (lower is better) to its [`Grade`] with inclusive cutoffs.
    #[must_use]
    pub fn from_score(score: f64) -> Self {
        for (limit, grade) in RANK_LEVELS {
            if score <= limit {
                return grade;
            }
        }
        Self::C
    }

    /// Parse a grade string (`"S"`, `"A+"`, ..., `"C"`).
    #[must_use]
    pub fn from_str_opt(s: &str) -> Option<Self> {
        match s {
            "S" => Some(Self::S),
            "A+" => Some(Self::APlus),
            "A" => Some(Self::A),
            "A-" => Some(Self::AMinus),
            "B+" => Some(Self::BPlus),
            "B" => Some(Self::B),
            "B-" => Some(Self::BMinus),
            "C+" => Some(Self::CPlus),
            "C" => Some(Self::C),
            _ => None,
        }
    }

    /// Short string label matching Python (`"S"`, `"A+"`, ..., `"C"`).
    #[must_use]
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::S => "S",
            Self::APlus => "A+",
            Self::A => "A",
            Self::AMinus => "A-",
            Self::BPlus => "B+",
            Self::B => "B",
            Self::BMinus => "B-",
            Self::CPlus => "C+",
            Self::C => "C",
        }
    }
}

impl fmt::Display for Grade {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.as_str())
    }
}

#[inline]
fn exp_cdf(count: f64, median: f64) -> f64 {
    if count >= 1024.0 * median {
        1.0
    } else {
        1.0 - 2.0_f64.powf(-count / median)
    }
}

/// Compute the `github-readme-stats` percentile (`include_all_commits`, lower is better) from
/// non-negative `f64` counts. Negative or non-finite inputs clamp to `0.0`.
#[must_use]
pub fn rank_score_f64(raw: [f64; 6]) -> f64 {
    let clean = |v: f64| if v.is_finite() && v > 0.0 { v } else { 0.0 };
    let commits = clean(raw[0]);
    let prs = clean(raw[1]);
    let issues = clean(raw[2]);
    let reviews = clean(raw[3]);
    let stars = clean(raw[4]);
    let followers = clean(raw[5]);

    // Group exponential terms separately from the star+follower sum to match Python's exact
    // IEEE-754 associativity at grade cutoffs (e.g. 37.5% A- for [1000, 50, 0, 2, 550, 50]).
    let exp_part = 2.0 * exp_cdf(commits, 1000.0)
        + 3.0 * exp_cdf(prs, 50.0)
        + exp_cdf(issues, 25.0)
        + exp_cdf(reviews, 2.0);
    let social_part = 4.0 * stars / (stars + 50.0) + followers / (followers + 10.0);
    let weighted = exp_part + social_part;
    100.0 * (1.0 - weighted / 12.0)
}

/// Compute the exact `github-readme-stats` percentile for [`RankCounts`] (lower is better).
#[must_use]
pub fn rank_score(counts: RankCounts) -> f64 {
    rank_score_f64([
        counts.commits as f64,
        counts.prs as f64,
        counts.issues as f64,
        counts.reviews as f64,
        counts.stars as f64,
        counts.followers as f64,
    ])
}

/// Map [`RankCounts`] to its letter [`Grade`].
#[must_use]
pub fn readme_rank(counts: RankCounts) -> Grade {
    Grade::from_score(rank_score(counts))
}

/// Smallest non-negative increase of `stat` alone that brings [`rank_score`] to `<= target`,
/// or `None` if even an infinite increase of that single stat cannot reach `target`.
#[must_use]
pub fn rank_needs(counts: RankCounts, stat: RankStat, target: f64) -> Option<u128> {
    if !target.is_finite() || target < 0.0 {
        return None;
    }
    let score_with = |extra: u128| rank_score(counts.with_added(stat, extra));
    if score_with(0) <= target {
        return Some(0);
    }
    let mut low: u128 = 0;
    let mut high: u128 = counts.get(stat).saturating_add(1).max(1);
    while score_with(high) > target {
        let next = high.checked_mul(2)?;
        if (score_with(next) - score_with(high)).abs() == 0.0 {
            return None;
        }
        high = next;
    }
    while low < high {
        let mid = low + (high - low) / 2;
        if score_with(mid) <= target {
            high = mid;
        } else {
            low = mid + 1;
        }
    }
    Some(low)
}

/// Top-% to one decimal, rounded away from `target` so `25.002` never displays as `25.0` at `25%`.
#[must_use]
pub fn shown_top(score: f64, target: Option<f64>) -> f64 {
    let rounded = (score * 10.0).round() / 10.0;
    match target {
        None => rounded,
        Some(t) if rounded > t => rounded,
        Some(_) => (score * 10.0).ceil() / 10.0,
    }
}

/// Whether a profile has maxed every stat into Conqueror (`S★`).
#[must_use]
pub fn conquered(grade: Option<Grade>, counts: Option<RankCounts>) -> bool {
    matches!((grade, counts), (Some(Grade::S), Some(c)) if rank_score(c) <= TOP_ZERO)
}

/// `log10` of the rank points that one more of `stat` brings (matches `metrics/core.py::rank_worth`).
#[must_use]
pub fn rank_worth(stat: RankStat, count: u128) -> f64 {
    let c = (count as f64).min(1e300);
    match stat {
        RankStat::Commits => {
            (2.0 * (1.0 - 2.0_f64.powf(-1.0 / 1000.0))).log10() - (c / 1000.0) * 2.0_f64.log10()
        }
        RankStat::Prs => {
            (3.0 * (1.0 - 2.0_f64.powf(-1.0 / 50.0))).log10() - (c / 50.0) * 2.0_f64.log10()
        }
        RankStat::Issues => {
            (1.0 - 2.0_f64.powf(-1.0 / 25.0)).log10() - (c / 25.0) * 2.0_f64.log10()
        }
        RankStat::Reviews => (1.0 - 2.0_f64.powf(-0.5)).log10() - (c / 2.0) * 2.0_f64.log10(),
        RankStat::Stars => (200.0_f64).log10() - (c + 50.0).log10() - (c + 51.0).log10(),
        RankStat::Followers => (10.0_f64).log10() - (c + 10.0).log10() - (c + 11.0).log10(),
    }
}

/// Combined stat increases that reach `target` together (matches `metrics/core.py::rank_mix`).
#[must_use]
pub fn rank_mix(counts: RankCounts, target: f64) -> [Option<u128>; 6] {
    let perfect: u128 = 10_u128.pow(30);
    let base = counts.as_array();
    let mut alone = [[0u128; 6]; 6];
    let mut gaps = [0.0f64; 6];
    for i in 0..6 {
        alone[i] = [perfect; 6];
        alone[i][i] = base[i];
        gaps[i] = rank_score(RankCounts::from_array(alone[i]));
    }
    let mut sorted_gaps = gaps;
    sorted_gaps.sort_by(f64::total_cmp);
    let mut left = target * (1.0 - 1e-9);
    let mut share = left;
    for (i, gap) in sorted_gaps.iter().enumerate() {
        share = left / ((6 - i) as f64);
        if *gap > share {
            break;
        }
        left -= *gap;
    }
    let mut more = [0u128; 6];
    for i in 0..6 {
        more[i] =
            rank_needs(RankCounts::from_array(alone[i]), RankStat::ALL[i], share).unwrap_or(0);
    }
    let mut order: Vec<usize> = (0..6).filter(|&i| more[i] > 0).collect();
    order.sort_by(|&a, &b| more[b].cmp(&more[a]));
    for i in order {
        let mut with_others = base;
        for j in 0..6 {
            if j != i {
                with_others[j] = with_others[j].saturating_add(more[j]);
            }
        }
        more[i] = rank_needs(
            RankCounts::from_array(with_others),
            RankStat::ALL[i],
            target,
        )
        .unwrap_or(0);
    }
    let mut out = [None; 6];
    for i in 0..6 {
        let mut amount = more[i];
        if amount >= 1_000_000 {
            let digits = amount.to_string().len();
            let step_exp = ((digits - 1) / 3) * 3 - 1;
            let step = 10_u128.pow(step_exp as u32);
            amount = amount.div_ceil(step) * step;
        }
        out[i] = (amount > 0).then_some(amount);
    }
    out
}

/// Second route to `target` from stats that cannot reach it alone (matches `metrics/core.py::side_quest`).
#[must_use]
pub fn side_quest(counts: RankCounts, target: f64, alone: [Option<u128>; 6]) -> Vec<(usize, u128)> {
    let base = counts.as_array();
    let score_of = |more: &[u128; 6]| -> f64 {
        let mut arr = base;
        for i in 0..6 {
            arr[i] = arr[i].saturating_add(more[i]);
        }
        rank_score(RankCounts::from_array(arr))
    };
    let s0 = score_of(&[0; 6]);
    let missing = s0 - target;
    if missing <= 0.0 {
        return Vec::new();
    }
    let mut room = [0.0f64; 6];
    for i in 0..6 {
        let mut m = [0u128; 6];
        m[i] = 10_u128.pow(30);
        room[i] = s0 - score_of(&m);
    }
    let is_easy = |i: usize| alone[i].is_some_and(|a| a <= MOST_OF_ANYTHING);
    let stuck: Vec<usize> = (0..6)
        .filter(|&i| !is_easy(i) && room[i] >= 0.05 * missing)
        .collect();
    if stuck.is_empty() {
        return Vec::new();
    }

    let mut teams: Vec<(Vec<usize>, f64)> = Vec::new();
    for mode in 0..2 {
        let mut team = stuck.clone();
        let mut helpers: Vec<usize> = (0..6)
            .filter(|&i| is_easy(i) && alone[i].unwrap_or(0) > 1)
            .collect();
        if mode == 0 {
            helpers.sort_by(|&a, &b| {
                let ka = alone[a].unwrap_or(0) < 10;
                let kb = alone[b].unwrap_or(0) < 10;
                ka.cmp(&kb).then_with(|| room[b].total_cmp(&room[a]))
            });
        } else {
            helpers.sort_by(|&a, &b| alone[b].unwrap_or(0).cmp(&alone[a].unwrap_or(0)));
        }
        let mut hi = 0;
        while hi < helpers.len()
            && (team == stuck || missing > 0.75 * team.iter().map(|&i| room[i]).sum::<f64>())
        {
            team.push(helpers[hi]);
            hi += 1;
        }
        if !teams.iter().any(|(t, _)| t == &team) {
            let total_room: f64 = team.iter().map(|&i| room[i]).sum();
            teams.push((team, missing / total_room));
        }
    }

    let mut best: Vec<(usize, u128)> = Vec::new();
    let mut best_stuck_hits = 0usize;
    for push in 0..=2u32 {
        if !best.is_empty() {
            break;
        }
        for (team, share) in &teams {
            if *share >= 0.99 {
                continue;
            }
            let mut init = [0u128; 6];
            for &i in team {
                let halvings = (-(1.0 - *share).log2()).max(if stuck.contains(&i) {
                    f64::from(push)
                } else {
                    0.0
                });
                let exact = if i < 4 {
                    halvings * [1000.0, 50.0, 25.0, 2.0][i]
                } else {
                    ((base[i] as f64) + [50.0, 10.0][i - 4]) * (2.0_f64.powf(halvings) - 1.0)
                };
                init[i] = (exact.ceil() as u128).max(1);
            }

            let mut candidates: Vec<[u128; 6]> = Vec::new();
            if push > 0 {
                for trim_mode in 0..2 {
                    let mut seq = team.clone();
                    if trim_mode == 0 {
                        seq.sort_by(|&a, &b| {
                            stuck
                                .contains(&a)
                                .cmp(&stuck.contains(&b))
                                .then_with(|| b.cmp(&a))
                        });
                    } else {
                        seq.sort_by(|&a, &b| {
                            stuck.contains(&a).cmp(&stuck.contains(&b)).then_with(|| {
                                rank_worth(RankStat::ALL[b], base[b])
                                    .total_cmp(&rank_worth(RankStat::ALL[a], base[a]))
                            })
                        });
                    }
                    let mut more = init;
                    for i in seq {
                        let mut with_others = base;
                        for j in 0..6 {
                            if j != i {
                                with_others[j] = with_others[j].saturating_add(more[j]);
                            }
                        }
                        if let Some(needed) = rank_needs(
                            RankCounts::from_array(with_others),
                            RankStat::ALL[i],
                            target,
                        ) {
                            more[i] = needed;
                        }
                    }
                    candidates.push(more);
                }
            } else {
                let mut more = init;
                let mut drop_seq = team.clone();
                drop_seq.sort_by(|&a, &b| {
                    stuck
                        .contains(&a)
                        .cmp(&stuck.contains(&b))
                        .then_with(|| b.cmp(&a))
                });
                for i in drop_seq {
                    let active_count = more.iter().filter(|&&v| v > 0).count();
                    if active_count <= 2 {
                        continue;
                    }
                    let mut without = more;
                    without[i] = 0;
                    if score_of(&without) <= target {
                        more[i] = 0;
                    }
                }
                let mut shrink: Vec<usize> = (0..6)
                    .filter(|&k| more[k] > 0 && (is_easy(k) || k >= 4))
                    .collect();
                shrink.sort_by(|a, b| b.cmp(a));
                for i in shrink {
                    let mut with_others = base;
                    for j in 0..6 {
                        if j != i {
                            with_others[j] = with_others[j].saturating_add(more[j]);
                        }
                    }
                    if let Some(needed) = rank_needs(
                        RankCounts::from_array(with_others),
                        RankStat::ALL[i],
                        target,
                    ) {
                        if needed < more[i] {
                            more[i] = needed;
                        }
                    }
                }
                if score_of(&more) > target {
                    for i in 0..6 {
                        if more[i] == 0 {
                            continue;
                        }
                        let mut with_others = base;
                        for j in 0..6 {
                            if j != i {
                                with_others[j] = with_others[j].saturating_add(more[j]);
                            }
                        }
                        if let Some(needed) = rank_needs(
                            RankCounts::from_array(with_others),
                            RankStat::ALL[i],
                            target,
                        ) {
                            if needed > more[i] {
                                more[i] = needed;
                                break;
                            }
                        }
                    }
                }
                candidates.push(more);
            }

            for more in candidates {
                let quest: Vec<(usize, u128)> = (0..6)
                    .filter_map(|i| (more[i] > 0).then_some((i, more[i])))
                    .collect();
                if quest.len() <= 1 || quest.iter().any(|&(_, v)| v > MOST_OF_ANYTHING) {
                    continue;
                }
                let easy_ok = (0..6)
                    .filter(|&i| is_easy(i))
                    .all(|i| (more[i] as f64) <= 0.95 * (alone[i].unwrap_or(0) as f64));
                if !easy_ok {
                    continue;
                }
                let hits = quest.iter().filter(|&&(i, _)| stuck.contains(&i)).count();
                if best.is_empty() || hits > best_stuck_hits {
                    best = quest;
                    best_stuck_hits = hits;
                }
            }
        }
    }
    best
}

/// Calibrated SVG text width estimator matching `metrics/core.py::_fit_width`.
#[must_use]
pub fn fit_width(text: &str, font_px: f64, max_px: f64) -> Option<f64> {
    let scale = font_px / 16.0;
    let est: f64 = text
        .chars()
        .map(|c| {
            let w = if matches!(c, 'M' | 'W' | 'm' | 'w') {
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
        .sum();
    (est > max_px + 2.0).then_some(max_px)
}

/// XML/HTML escape matching Python's `html.escape(s, quote=True)`.
#[must_use]
pub fn escape_xml(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    for ch in s.chars() {
        match ch {
            '&' => out.push_str("&amp;"),
            '<' => out.push_str("&lt;"),
            '>' => out.push_str("&gt;"),
            '"' => out.push_str("&quot;"),
            '\'' => out.push_str("&#x27;"),
            c => out.push(c),
        }
    }
    out
}

/// 30-day heatmap intensity label matching `.github/scripts/data/streak-copy.json`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Hash)]
pub enum HeatType {
    /// 0..=4 active days in the last 30 days.
    Frozen,
    /// 5..=11 active days in the last 30 days.
    Warming,
    /// 12..=25 active days in the last 30 days.
    OnFire,
    /// 26..=30 active days in the last 30 days.
    Inferno,
}

impl HeatType {
    /// Classify `active_30` into its heatmap palette tier.
    #[must_use]
    pub const fn from_active_days(active_30: u32) -> Self {
        if active_30 >= 26 {
            Self::Inferno
        } else if active_30 >= 12 {
            Self::OnFire
        } else if active_30 >= 5 {
            Self::Warming
        } else {
            Self::Frozen
        }
    }
}

/// Contribution streak & 30-day heatmap summary mirroring `metrics/core.py::contribution_metrics`.
#[derive(Clone, Debug, PartialEq)]
pub struct ContributionMetrics {
    /// Total contributions across `joined..=today`.
    pub total: u128,
    /// Current active streak (survives a quiet today, breaks on a quiet yesterday).
    pub current: u32,
    /// Longest active streak ever recorded in the span.
    pub longest: u32,
    /// Longest completed streak prior to today.
    pub prev_longest: u32,
    /// Whether the current streak equals or beats the all-time record and ended today/yesterday.
    pub record: bool,
    /// Active days in the trailing 30-day window.
    pub active_30: u32,
    /// Sum of contributions in the trailing 30-day window.
    pub sum_30: u128,
    /// Sum of darkness scores (`0..=4` per day) in the trailing 30-day window.
    pub heat_darkness_30: u32,
    /// Heatmap palette tier for the trailing 30-day window.
    pub heat_type: HeatType,
    /// Rolling daily average over the trailing 365 days (or full span if shorter).
    pub avg_365: f64,
    /// Trailing 30-day counts oldest-to-newest (padded with 0 on the left when span < 30).
    pub counts_30: [u64; 30],
    /// Rolling span length in days (`1..=365`).
    pub span: usize,
    /// Rolling span contribution sum.
    pub span_sum: u128,
    /// Date on which the longest streak ended, if any active day existed.
    pub best_end: Option<CivilDate>,
    /// Most recent active date, if any.
    pub last: Option<CivilDate>,
}

/// Compute [`ContributionMetrics`] from an ordered slice of daily counts (`daily[0] = joined`,
/// `daily[last] = today`).
#[must_use]
pub fn contribution_metrics(daily: &[u64]) -> ContributionMetrics {
    contribution_metrics_dated(daily, CivilDate::from_days(0))
}

/// Compute [`ContributionMetrics`] with real calendar dates (`start = min(joined, today)`).
#[must_use]
pub fn contribution_metrics_dated(daily: &[u64], start: CivilDate) -> ContributionMetrics {
    if daily.is_empty() {
        return ContributionMetrics {
            total: 0,
            current: 0,
            longest: 0,
            prev_longest: 0,
            record: false,
            active_30: 0,
            sum_30: 0,
            heat_darkness_30: 0,
            heat_type: HeatType::Frozen,
            avg_365: 0.0,
            counts_30: [0; 30],
            span: 1,
            span_sum: 0,
            best_end: None,
            last: None,
        };
    }

    let n = daily.len();
    let mut total: u128 = 0;
    let mut run: u32 = 0;
    let mut current: u32 = 0;
    let mut longest: u32 = 0;
    let mut prev_longest: u32 = 0;
    let mut best_end_idx: Option<usize> = None;
    let mut last_idx: Option<usize> = None;

    for (idx, &count) in daily.iter().enumerate() {
        total = total.saturating_add(u128::from(count));
        if count > 0 {
            run += 1;
            last_idx = Some(idx);
            if run > longest {
                longest = run;
                best_end_idx = Some(idx);
            }
        } else {
            if idx + 1 < n && run > prev_longest {
                prev_longest = run;
            }
            run = 0;
        }
        if (n >= 2 && idx == n - 2) || (idx + 1 == n && count > 0) {
            current = run;
        }
    }

    let record = best_end_idx.is_some_and(|end| current >= longest && end + 2 >= n);

    let mut counts_30 = [0u64; 30];
    let pad = 30usize.saturating_sub(n);
    let start_30 = n.saturating_sub(30);
    for (i, &c) in daily[start_30..].iter().enumerate() {
        counts_30[pad + i] = c;
    }
    let mut active_30: u32 = 0;
    let mut sum_30: u128 = 0;
    let mut peak_30: u64 = 0;
    for &c in &counts_30 {
        if c > 0 {
            active_30 += 1;
            sum_30 = sum_30.saturating_add(u128::from(c));
            peak_30 = peak_30.max(c);
        }
    }
    let dark_peak = peak_30.max(4);
    let mut heat_darkness_30: u32 = 0;
    for &c in &counts_30 {
        if c > 0 {
            let level = 1 + ((4 * u128::from(c) - 1) / u128::from(dark_peak)).min(3) as u32;
            heat_darkness_30 += level;
        }
    }

    let start_365 = n.saturating_sub(365);
    let span_slice = &daily[start_365..];
    let span = span_slice.len().max(1);
    let span_sum: u128 = span_slice.iter().map(|&c| u128::from(c)).sum();
    let avg_365 = (span_sum as f64) / (span as f64);

    ContributionMetrics {
        total,
        current,
        longest,
        prev_longest,
        record,
        active_30,
        sum_30,
        heat_darkness_30,
        heat_type: HeatType::from_active_days(active_30),
        avg_365,
        counts_30,
        span,
        span_sum,
        best_end: best_end_idx.map(|i| start.add_days(i as i64)),
        last: last_idx.map(|i| start.add_days(i as i64)),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn zero_extremes_and_inclusive_grade_boundaries() {
        let zero = RankCounts::default();
        assert!((rank_score(zero) - 100.0).abs() < 1e-12);
        assert_eq!(readme_rank(zero), Grade::C);

        assert!((rank_score_f64([-5.0, -1.0, -1e30, -1.0, -1.0, -1.0]) - 100.0).abs() < 1e-12);

        let maxed = rank_score_f64([1e30; 6]);
        assert!(maxed.abs() < 1e-9);
        assert_eq!(Grade::from_score(maxed), Grade::S);

        for (limit, grade) in RANK_LEVELS {
            assert_eq!(Grade::from_score(limit), grade, "limit={limit}");
        }
        assert_eq!(Grade::from_score(12.500_001), Grade::A);

        // Exact 37.5% cutoff: 3.0 + (4*550/600 + 50/60) = 3.0 + 4.5 = 7.5 -> 37.5% (A-)
        let exact_aminus = RankCounts::from_array([1000, 50, 0, 2, 550, 50]);
        assert_eq!(rank_score(exact_aminus).to_bits(), 37.5_f64.to_bits());
        assert_eq!(readme_rank(exact_aminus), Grade::AMinus);
        assert_eq!(rank_needs(exact_aminus, RankStat::Stars, 37.5), Some(0));
    }

    #[test]
    fn shown_top_never_rounds_onto_next_grade_threshold() {
        let counts = RankCounts::from_array([0, 300, 100, 50, 200, 100]);
        let score = rank_score(counts);
        assert_eq!(readme_rank(counts), Grade::AMinus);
        assert!(shown_top(score, Some(25.0)) > 25.0);

        let near_aplus = RankCounts::from_array([3000, 200, 100, 30, 156, 300]);
        let score2 = rank_score(near_aplus);
        assert_eq!(readme_rank(near_aplus), Grade::A);
        assert!(shown_top(score2, Some(12.5)) > 12.5);
    }

    #[test]
    fn contribution_metrics_quiet_today_vs_quiet_yesterday() {
        // Active days -3, -2, -1, quiet today -> streak survives at 3
        let alive = [0, 0, 1, 2, 3, 0];
        let m_alive = contribution_metrics(&alive);
        assert_eq!(m_alive.current, 3);
        assert_eq!(m_alive.longest, 3);
        assert!(m_alive.record);

        // Active days -4, -3, -2, quiet yesterday & today -> streak broken
        let broken = [0, 1, 2, 3, 0, 0];
        let m_broken = contribution_metrics(&broken);
        assert_eq!(m_broken.current, 0);
        assert_eq!(m_broken.longest, 3);
        assert_eq!(m_broken.prev_longest, 3);
        assert!(!m_broken.record);
    }

    #[test]
    fn rank_needs_exact_minimum_sample() {
        let counts = RankCounts::from_array([40, 3, 0, 3, 40, 3]);
        for stat in RankStat::ALL {
            for target in [1.0, 12.5, 25.0, 50.0, 75.0] {
                match rank_needs(counts, stat, target) {
                    None => assert!(
                        rank_score(counts.with_added(stat, 10_u128.pow(24))) > target,
                        "stat={stat:?}, target={target}"
                    ),
                    Some(need) => {
                        assert!(
                            rank_score(counts.with_added(stat, need)) <= target,
                            "stat={stat:?}, need={need}, target={target}"
                        );
                        if need > 0 {
                            assert!(
                                rank_score(counts.with_added(stat, need - 1)) > target,
                                "not minimal: stat={stat:?}, need={need}, target={target}"
                            );
                        }
                    }
                }
            }
        }
    }
}
