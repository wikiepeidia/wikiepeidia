"""README rank math, streak card rendering, WakaTime, and GitHub profile metrics."""

from metrics import core, infinite_number, rank_card
from metrics.core import (
    MOST_OF_ANYTHING, RANK_LEVELS, RANK_LEVERS, STYLE, TOP_ZERO,
    _clean_day_count, _finite_number, _fit_width, _safe_sum,
    banner, clipped, compact_number, contribution_metrics, heat_palette,
    label, localize_svg_numbers, rank_mix, rank_needs, rank_score,
    rank_worth, readme_rank, save, shown_top, side_quest,
)
from metrics.rank_card import (
    ABOVE_AVERAGE, CHASE, CONQUEROR, DAY_ONE_AGAIN, FIRST_COMMIT, HEAT_PALETTES,
    LAST_DAYS, MILESTONES, NEEDLE, NEON, OFF, PACE, PRISM, QUIET, RAINBOW,
    RAINBOW_BAR, RANK_BANNER, RANK_THEMES, RECORD_RUN, REDLINE, SUMMIT, TIERS,
    UNKNOWN, UNKNOWN_BANNER, conquered, dial, finish_rank_card, grade_dial,
    heat_style, mix, mythic, quest_box, rainbow, rank_activity_grid,
    rank_activity_level, rank_activity_scale, rank_banner, rank_panel,
    rank_skyline, rank_tier_decor, render_rank_streak, streak_status,
    summit_back, summit_panel, summit_peaks, summit_style, themed, tier,
    unknown_panel,
)

try:
    from metrics import github
    from metrics.github import commit_count, daily_history, gh, graphql_user, main, profile_rank
except ImportError:  # browser preview (Pyodide) ships only browser-safe modules
    github = None

try:
    from metrics import wakatime_archive, wakatime_card
    from metrics.wakatime_card import (
        WAKA_THEMES, archive_history, cached_tokens, duration, public_projects,
        render_wakatime, spend_vnd, summary_stats, waka_activity_graph,
        waka_activity_level, waka_activity_scale, waka_banner, waka_bars,
        waka_breakdown, waka_data, waka_optional, waka_theme_for, waka_today_gauge,
    )
except (ImportError, KeyError, ValueError):  # Pyodide or WakaTime-only theme error never blocks GitHub transport
    wakatime_archive = wakatime_card = None
