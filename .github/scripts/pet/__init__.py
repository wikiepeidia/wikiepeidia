"""README pet package: browser-safe rules/stages/store/card plus CI-only GitHub/lines/archive/cli."""

from pet import bignum, card, rules, stages, store
from pet.bignum import SciNum
from pet.card import (
    BAR_FX, BOARD_ROW, BOARD_W, DATE_W, DECAY_WIDTH, DECAY_Y, GAVE_W, GROWS_Y,
    LINES_H, LINES_RATIOS, LINES_Y, PET_X, PET_Y, RAINBOW, RANK_CSS, STYLE,
    TILE_GAP, TILE_H, TILE_W, TILES_X, TILES_Y, VISITORS_Y, cycle_pill, decay_meter,
    grade_class, icon, line, lines_meter, lines_ratio_class, meter, portrait,
    rank_ring, render, short, visit_date,
)
from pet.rules import (
    ACTION_CRIT_TIERS, ACTION_PASSIVE_DIV, ACTION_RUN_ROLL, ACTIONS,
    ACTIVITY_ROLL, ACTIVITY_XP, ALIASES, BADGE_ONE, BADGE_UNKNOWN_STEP,
    BADGE_WEIGHTS, BONUS_ONE, BOOST_MAX_POWER, BOOST_POLY_DEN, BOOST_STEP, BOT,
    CODE_ROLL, COMMAND, CONFUSED, COOLDOWNS, CRIT_STYLES, CRIT_TIERS, DAY,
    DECAY_MAX, EMOJI_ACTIONS, EVO_STEP, EXTRA_ACTIVITY_ROLL,
    EXTRA_ACTIVITY_ROLLS, FEED_VI, FOODS, LINES_ONE, MAX_BOOST_XP_EXP,
    MAX_CONTRIB_BOOST_BONUS, NEGATED, NEGATIONS, NEW_PET, RECENT, REVIEWS,
    ROLLS, RESONANCE_BOOST_ALPHA, RESONANCE_K, RESONANCE_START_DIGITS, SOUNDS, SPORTS, STAMP, STREAK_STEP, STREAK_TIERS, SURGE_KNEE_DEN,
    SURGE_KNEE_NUM, VISIT_ROLL, VISIT_XP, WORD, _cache_extras_count,
    _clean_badges, _clean_count, _clean_crit, _clean_day, _clean_decay,
    _clean_lines, _clean_streak, _clean_xp, badges_bonus_num,
    badges_bonus_text, board, bonus_text, clean, contrib_boost_bonus,
    cooldowns, crit_style, current_decay, current_streak, damp_gain,
    decay_multiplier_pair, decay_text, gain, grow, grow_actions, grow_extras,
    level_bonus, lines_bonus_num, lines_bonus_text, lines_total, multiplier,
    pure_gain, rank_multiplier, raw_gain_parts, read_command, record_activity,
    roll, roll_crit, stamp_time, stats_multiplier, streak_days_text, times,
    total_multiplier_text, utc_day, wait_text,
)
from pet.stages import (
    CYCLE_SPAN, CYCLE_STAGES, EVO_MAX_STAGES, HUNGER, ICONS, LOOKS,
    NATIVE_STAGES, STAGES, _STAGES, cycle_badge, cycle_of, exact_number, hunger, level,
    level_number, mood, number, stage, stage_cycle, stage_index, stage_progress,
)
from pet.store import (
    ARCHIVE_QUEUE_UNCONFIGURED_LIMIT, LEADERBOARD_LIMIT, _clean_visit,
    _entry_pure_xp, _is_fallback_snack, _is_top_eligible, _seed_top, apply,
    dump_leaderboard, hydrate_state, load_leaderboard, load_visit_lists,
    merge_visits, record_leaderboard, record_top, serialize_state, sort_recent_visits,
    sort_top_visits,
)

try:
    from pet import archive, cli, github, lines
    from pet.cli import (
        BASELINES_PATH, FULL_BUDGET, ISSUE_LIMIT, ISSUES_PATH,
        LEADERBOARD_ALL_PATH, LEADERBOARD_PATH, LINES_CACHE_PATH,
        MERGED_STATE_PATH, OUTPUT_REF, QUICK_BUDGET, REPLIES_PATH, STATE_PATH,
        SVG_PATH, main,
    )
    from pet.github import (
        PR_CODE_QUERY, QUICK_QUERY, REPO_CODE_QUERY, SINCE_QUERY,
        YEAR_COMMITS_SCALE, code_lines, fetch_stats, quick_counts, reviews_since,
    )
    from pet.lines import (
        ACTIONS_BUDGET, ACTIONS_CAP_PAGES, ACTIONS_MAX_PAGES, ACTIONS_MAX_SLICES,
        ACTIONS_REPO_LIMIT, BRANCH_HISTORY_QUERY, CACHE_VERSION, COMMENTS_MAX_PAGES,
        CONTRIB_BUDGET, CONTRIB_CALENDAR_QUERY, CONTRIB_YEARS_QUERY, EXTRA_KEYS,
        LINES_BUDGET, LINES_STOP_AFTER, PUSH_PERMISSIONS, REPO_MERGED_PRS_QUERY,
        REPO_REFS_QUERY, VIEWER_CREATED_REPOS_QUERY, VIEWER_ISSUE_COMMENTS_QUERY,
        VIEWER_ORGS_QUERY, VIEWER_PR_COMMENTS_QUERY, VIEWER_PROJECTS_QUERY,
        VIEWER_REPOS_QUERY, _cache_hash, fetch_action_runs, fetch_badges,
        fetch_code_lines, fetch_contrib_history,
    )
except ImportError:  # browser preview (Pyodide) ships only browser-safe modules
    archive = cli = github = lines = None
