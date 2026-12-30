"""GitHub Daily Log card (`images/daily-log.svg` + `images/daily-log.json`):
tracks ~3-hour deltas across README Rank, Virtual Pet, and WakaTime, detects daily milestones,
resets daily at 00:00 UTC+7, and renders an editorial-telemetry SVG card featuring an
Average Comment wall combining the daily multilingual commentator with live visitor issue comments."""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parents[1]
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from metrics import core  # noqa: E402
from pet import bignum, stages  # noqa: E402
from quote import ai_quote as aq  # noqa: E402

TZ_VN = timezone(timedelta(hours=7))
SVG_PATH = Path("images/daily-log.svg")
JSON_PATH = Path("images/daily-log.json")
MAX_WINDOWS = 8  # 24h / 3h = 8 windows/day
MERGE_WINDOW_SECONDS = 45 * 60  # rapid manual re-runs inside 45m update the latest row in place
MAX_STORED_COMMENTS = 8
MAX_VISIBLE_COMMENTS = 4
MAX_USER_COMMENTS_PER_DAY = 3
MAX_COMMENT_CHARS = 140

_RANK_ORDER = [grade for _, grade in reversed(core.RANK_LEVELS)]  # ["C", "C+", ..., "S"]
_RANK_INDEX = {grade: idx for idx, grade in enumerate(_RANK_ORDER)}
_WAKA_MILESTONE_HOURS = (2, 4, 8, 12)
_LINE_MILESTONE_STEPS = (1_000, 10_000, 50_000)
_COUNT_KEYS = ("commits", "prs", "issues", "reviews", "stars", "followers")

_COMMENT_TITLE_RE = re.compile(r"(?i)^\s*(?:log|daily)\s*[:：]\s*(.*)$")
_TEMPLATE_HINT_RE = re.compile(r"(?i)^write your comment about today'?s github daily log[^\n]*[:：]?\s*$")
_MD_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_HTML_TAG_RE = re.compile(r"<[^>]+>")

_SANS = (
    "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans', 'Noto Sans Tamil', "
    "'Noto Sans Myanmar', 'Myanmar Text', 'Nirmala UI', 'Noto Sans Arabic', Tahoma, "
    "'PingFang SC', 'Microsoft YaHei', 'Noto Sans CJK SC', 'Noto Sans JP', 'Malgun Gothic', "
    "'Apple Color Emoji', 'Segoe UI Emoji', 'Noto Color Emoji', 'Segoe UI Symbol', sans-serif"
)
_MONO = "ui-monospace, 'Cascadia Code', Consolas, 'Liberation Mono', monospace"

# Built-in non-English fallback remarks when both Groq and OpenRouter are offline.
ACTIVE_FALLBACK_REACTIONS = (
    (
        "Cày như máy xúc gắn tản nhiệt nitơ lỏng, bảng nhật ký nhảy số ầm ầm làm máy chủ phải uống trà đá hạ hỏa 🔥⚡",
        "Trực Ban Nhật Ký (Ngoại Tuyến)",
    ),
    (
        "今日の進捗グラフがロケット並みに急上昇して、監視サーバーのファンが離陸準備を始めました 🚀🔥",
        "日誌見張り番 (オフライン)",
    ),
    (
        "오늘 코딩 기록이 폭주해서 깃허브 서버가 선풍기 두 대를 더 켜고 버티는 중입니다 ⚡🖥️",
        "일일 기록관 (오프라인)",
    ),
)

IDLE_FALLBACK_REACTIONS = (
    (
        "Ba tiếng trôi qua không đổi nổi một dòng mã nào, con thú cưng ngồi nhìn màn hình trắng đến mức muốn đi hái rau 🌿💀",
        "Thanh Tra Lười Biếng (Ngoại Tuyến)",
    ),
    (
        "変化ゼロ！タイマーもペットも静まり返り、キーボードの上でホコリが新帝国を築いています 🛋️💀",
        "サボり監視猫 (オフライン)",
    ),
    (
        "세 시간 동안 변경 사항 0건! 키보드가 휴가를 떠나고 가상 펫이 창밖만 바라보고 있습니다 🌿💤",
        "휴식 감시원 (오프라인)",
    ),
)

_DAILY_LOG_STYLE = f"""
.card {{ fill: #fffdf9; stroke: #d6cfc2; stroke-width: 1.5 }}
.hdr-bg {{ fill: url(#dl-hdr-l) }}
.rule {{ stroke: #e4ddd0; stroke-width: 1 }}
.rule-v {{ stroke: #e7e1d5; stroke-width: 1 }}
.dot-live {{ fill: #0e7a56; animation: pulse 2.4s ease-in-out infinite }}
.title {{ font: 800 14px {_SANS}; fill: #191815; letter-spacing: .04em }}
.sub {{ font: 600 11px {_MONO}; fill: #5e594f }}
.badge-bg {{ fill: #efeae0; stroke: #d6cfc2; stroke-width: 1 }}
.badge-txt {{ font: 700 10.5px {_MONO}; fill: #454038 }}
.kpi-band {{ fill: #f7f4ec }}
.kpi-lbl {{ font: 700 10px {_MONO}; fill: #5e594f; letter-spacing: .06em }}
.kpi-val {{ font: 800 19px {_MONO}; fill: #191815 }}
.kpi-val.rank {{ fill: #1d4ed8 }}
.kpi-val.pet {{ fill: #0e6f5c }}
.kpi-val.waka {{ fill: #b45309 }}
.kpi-val.lines {{ fill: #0f766e }}
.kpi-val.neg {{ fill: #b91c1c }}
.kpi-val.zero {{ fill: #767166 }}
.kpi-sub {{ font: 500 11px {_MONO}; fill: #575248 }}
.ms-strip {{ fill: #fef9e7 }}
.ms-icon {{ fill: #b45309 }}
.ms-lbl {{ font: 800 10px {_MONO}; fill: #92400e; letter-spacing: .06em }}
.ms-chip-bg {{ fill: #fffbeb; stroke: #f59e0b; stroke-width: 1 }}
.ms-chip-txt {{ font: 700 11px {_SANS}; fill: #78350f }}
.tbl-hdr {{ font: 700 10px {_MONO}; fill: #635e54; letter-spacing: .06em }}
.row-alt {{ fill: #f8f5ee }}
.rail {{ stroke: #d6cfc2; stroke-width: 1.5 }}
.node-on {{ fill: #0e7a56 }}
.node-off {{ fill: #fffdf9; stroke: #a8a194; stroke-width: 1.5 }}
.row-time {{ font: 700 11.5px {_MONO}; fill: #1d4ed8 }}
.row-pos {{ font: 700 11.5px {_MONO}; fill: #0e6f5c }}
.row-waka {{ font: 700 11.5px {_MONO}; fill: #b45309 }}
.row-idle {{ font: italic 11.5px {_MONO}; fill: #6e695f }}
.cmt-band {{ fill: #f6f3ec }}
.cmt-icon {{ fill: #124999 }}
.cmt-hdr {{ font: 800 11px {_MONO}; fill: #191815; letter-spacing: .07em }}
.cmt-meta {{ font: 600 10.5px {_MONO}; fill: #5e594f }}
.cmt-q {{ font: 500 14px {_SANS}; fill: #191815 }}
.cmt-q.upright {{ font-style: normal }}
.cmt-code {{ font: normal 700 12.5px {_MONO}; fill: #124999 }}
.cmt-auth {{ font: 600 11.5px {_SANS}; fill: #544f46 }}
.v-user {{ font: 700 11.5px {_MONO}; fill: #124999 }}
.v-time {{ font: 600 10.5px {_MONO}; fill: #6e695f }}
.v-txt {{ font: 500 12.5px {_SANS}; fill: #26231e }}
.v-empty {{ font: italic 11.5px {_SANS}; fill: #635e54 }}
@keyframes pulse {{ 0%, 100% {{ opacity: 1 }} 50% {{ opacity: 0.35 }} }}
@media (prefers-color-scheme: dark) {{
  .card {{ fill: #0d1117; stroke: #2b323c }}
  .hdr-bg {{ fill: url(#dl-hdr-d) }}
  .rule {{ stroke: #21262d }}
  .rule-v {{ stroke: #21262d }}
  .dot-live {{ fill: #34d399 }}
  .title {{ fill: #f0f6fc }}
  .sub {{ fill: #8b949e }}
  .badge-bg {{ fill: #161b22; stroke: #30363d }}
  .badge-txt {{ fill: #c9d1d9 }}
  .kpi-band {{ fill: #11161e }}
  .kpi-lbl {{ fill: #8b949e }}
  .kpi-val {{ fill: #f0f6fc }}
  .kpi-val.rank {{ fill: #7cb4ff }}
  .kpi-val.pet {{ fill: #34d399 }}
  .kpi-val.waka {{ fill: #fbbf24 }}
  .kpi-val.lines {{ fill: #2dd4bf }}
  .kpi-val.neg {{ fill: #f87171 }}
  .kpi-val.zero {{ fill: #7d8590 }}
  .kpi-sub {{ fill: #9ca3af }}
  .ms-strip {{ fill: #1b1708 }}
  .ms-icon {{ fill: #fbbf24 }}
  .ms-lbl {{ fill: #facc15 }}
  .ms-chip-bg {{ fill: #241d07; stroke: #b45309 }}
  .ms-chip-txt {{ fill: #fde68a }}
  .tbl-hdr {{ fill: #8b949e }}
  .row-alt {{ fill: #121720 }}
  .rail {{ stroke: #2c333e }}
  .node-on {{ fill: #34d399 }}
  .node-off {{ fill: #0d1117; stroke: #525b68 }}
  .row-time {{ fill: #7cb4ff }}
  .row-pos {{ fill: #34d399 }}
  .row-waka {{ fill: #fbbf24 }}
  .row-idle {{ fill: #7d8590 }}
  .cmt-band {{ fill: #11161f }}
  .cmt-icon {{ fill: #7cb4ff }}
  .cmt-hdr {{ fill: #f0f6fc }}
  .cmt-meta {{ fill: #8b949e }}
  .cmt-q {{ fill: #e6edf3 }}
  .cmt-code {{ fill: #7cb4ff }}
  .cmt-auth {{ fill: #9ca3af }}
  .v-user {{ fill: #7cb4ff }}
  .v-time {{ fill: #8b949e }}
  .v-txt {{ fill: #dbe4ee }}
  .v-empty {{ fill: #8b949e }}
}}
@media (prefers-reduced-motion: reduce) {{ .dot-live {{ animation: none }} }}
"""


def rank_progress_pct(grade, score):
    """Return `[0.0, 100.0]` progress percentage within `grade` toward the next rank tier."""
    if not grade or score is None:
        return 0.0
    try:
        sc = float(score)
    except (TypeError, ValueError):
        return 0.0
    if grade == "S":
        return round(max(0.0, min(100.0, (1.0 - min(sc, 1.0)) * 100.0)), 2)
    for idx, (ceiling, name) in enumerate(core.RANK_LEVELS):
        if name == grade and idx > 0:
            target = core.RANK_LEVELS[idx - 1][0]
            span = ceiling - target
            if span <= 0:
                return 0.0
            pct = (ceiling - sc) / span * 100.0
            return round(max(0.0, min(100.0, pct)), 2)
    return 0.0


def _rank_idx(grade):
    return _RANK_INDEX.get(str(grade or ""), -1)


def _big_sub(cur_raw, prev_raw):
    """Exact non-negative difference between two arbitrary-precision pet ints / SciNums."""
    cur = bignum.parse(cur_raw, allow_zero=True) or 0
    prev = bignum.parse(prev_raw, allow_zero=True) or 0
    if cur <= prev:
        return 0
    return bignum.compact(cur - prev)


def _fmt_big_delta(val_raw, suffix=""):
    val = bignum.parse(val_raw, allow_zero=True) or 0
    if not val:
        return f"0{suffix}"
    return f"+{stages.level_number(val)}{suffix}"


def _short_num(value):
    """Compact human number for tight telemetry cells (`1,200` -> `1.2K`, `250,000` -> `250K`, `>=1B` -> readable)."""
    n = abs(_safe_int(value))
    if n < 1_000:
        return str(n)
    if n < 1_000_000:
        return f"{n / 1_000:.1f}K".replace(".0K", "K")
    if n < 1_000_000_000:
        return f"{n / 1_000_000:.1f}M".replace(".0M", "M")
    return core.compact_number(n, threshold=1_000_000_000)


def _fmt_int_delta(delta, suffix="", *, short=False):
    n = int(delta or 0)
    if n == 0:
        return f"0{suffix}"
    sign = "+" if n > 0 else "-"
    num = _short_num(abs(n)) if short else core.compact_number(abs(n), threshold=1_000_000)
    return f"{sign}{num}{suffix}"


def _fmt_duration_delta(seconds):
    total = max(0, int(seconds or 0))
    if total == 0:
        return "0m"
    mins = total // 60
    if mins >= 60:
        h, m = divmod(mins, 60)
        return f"+{h}h {m}m" if m else f"+{h}h"
    return f"+{mins}m" if mins else f"+{total}s"


def _fmt_pct_delta(delta):
    val = round(float(delta or 0.0), 1)
    if abs(val) < 0.05:
        return "0%"
    sign = "+" if val > 0 else ""
    return f"{sign}{val:.1f}%"


def _safe_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _opt_int(value):
    """Preserve `None` for unavailable API search counters so missing data never writes fake 0s (Devin PR #106)."""
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _opt_diff(cur_val, prev_val):
    if cur_val is None or prev_val is None:
        return 0
    return _safe_int(cur_val) - _safe_int(prev_val)


def build_snapshot(rank, counts, history, today, waka=None, pet_state=None, *, streak_info=None):
    """Assemble a compact JSON-serializable telemetry snapshot (preserving `None` for unavailable search counters)."""
    grade = rank[0] if isinstance(rank, (list, tuple)) and rank else (str(rank) if isinstance(rank, str) else None)
    score = rank[1] if isinstance(rank, (list, tuple)) and len(rank) > 1 else None
    if grade and score is None and counts and all(c is not None for c in counts):
        try:
            score = core.rank_score(*counts)
        except Exception:
            score = None
    c_list = list(counts or (None, None, None, None, 0, 0))
    while len(c_list) < 6:
        c_list.append(None)
    commits, prs, issues, reviews, stars, followers = (_opt_int(v) for v in c_list[:6])

    cur_streak = longest_streak = today_contribs = 0
    if isinstance(streak_info, dict):
        cur_streak = _safe_int(streak_info.get("streak"))
        longest_streak = _safe_int(streak_info.get("longest_streak"))
        today_contribs = _safe_int(streak_info.get("today_contribs"))
    elif isinstance(history, dict) and today is not None:
        try:
            start_day = min((d for d in history if hasattr(d, "isoformat")), default=today)
            cm = core.contribution_metrics(history, start_day, today)
            cur_streak = _safe_int(cm.get("current"))
            longest_streak = _safe_int(cm.get("longest"))
            today_contribs = _safe_int(history.get(today, 0))
        except Exception:
            today_contribs = _safe_int(history.get(today, 0))

    wk = waka if isinstance(waka, dict) else {}
    waka_today_sec = max(0, _safe_int(wk.get("today_seconds")))
    waka_ai_lines = max(0, _safe_int(wk.get("ai_lines")))
    waka_human_lines = max(0, _safe_int(wk.get("human_lines")))
    waka_prompts = max(0, _safe_int(wk.get("ai_prompts")))

    pet_lv = 0
    pet_stage = ""
    pet_cycle = 1
    pet_stage_idx = 0
    pet_lines = 0
    pet_visits = 0
    pet_streak = 0
    if isinstance(pet_state, dict) and "xp" in pet_state:
        xp_val = bignum.parse(pet_state.get("xp"), allow_zero=True) or 0
        pet_lv = stages.level(xp_val)
        _, pet_stage = stages.stage(pet_lv)
        pet_cycle = stages.cycle_of(pet_lv)
        pet_stage_idx = stages.stage_index(pet_lv)
        raw_lines = pet_state.get("lines")
        if isinstance(raw_lines, list):
            pet_lines = sum(_safe_int(x) for x in raw_lines[:2])
        elif isinstance(raw_lines, (int, float)):
            pet_lines = max(0, _safe_int(raw_lines))
        pet_visits = max(0, _safe_int(pet_state.get("feeds"))) + max(0, _safe_int(pet_state.get("plays")))
        pet_streak = max(0, _safe_int(pet_state.get("streak")))

    return {
        "rank_grade": grade or "?",
        "rank_score": round(float(score), 4) if score is not None else None,
        "rank_pct": rank_progress_pct(grade, score),
        "commits": commits,
        "prs": prs,
        "issues": issues,
        "reviews": reviews,
        "stars": stars,
        "followers": followers,
        "streak": cur_streak,
        "longest_streak": longest_streak,
        "today_contribs": today_contribs,
        "pet_level": bignum.to_text(pet_lv),
        "pet_stage": pet_stage,
        "pet_cycle": pet_cycle,
        "pet_stage_idx": pet_stage_idx,
        "pet_lines": pet_lines,
        "pet_visits": pet_visits,
        "pet_streak": pet_streak,
        "waka_today_sec": waka_today_sec,
        "waka_lines": waka_ai_lines + waka_human_lines,
        "waka_ai_lines": waka_ai_lines,
        "waka_human_lines": waka_human_lines,
        "waka_prompts": waka_prompts,
    }


def _carry_forward_missing(snapshot, prior):
    """Carry forward last known valid public counts when a GitHub search call returned None/incomplete (Devin PR #106)."""
    merged = dict(snapshot)
    if not isinstance(prior, dict):
        return merged
    for key in _COUNT_KEYS:
        if merged.get(key) is None and prior.get(key) is not None:
            merged[key] = prior[key]
    return merged


def compute_delta(cur, prev, *, same_day=True):
    """Compute signed/non-negative deltas between two snapshots (0 for any unavailable None counter)."""
    cur_grade, prev_grade = cur.get("rank_grade", "?"), prev.get("rank_grade", "?")
    if cur_grade == prev_grade:
        rank_pct_delta = round(float(cur.get("rank_pct") or 0.0) - float(prev.get("rank_pct") or 0.0), 2)
    else:
        if _rank_idx(cur_grade) > _rank_idx(prev_grade):
            rank_pct_delta = round((100.0 - float(prev.get("rank_pct") or 0.0)) + float(cur.get("rank_pct") or 0.0), 2)
        else:
            rank_pct_delta = round(-(float(prev.get("rank_pct") or 0.0) + (100.0 - float(cur.get("rank_pct") or 0.0))), 2)

    pet_lv_delta = _big_sub(cur.get("pet_level", "0"), prev.get("pet_level", "0"))
    pet_lines_delta = max(0, _safe_int(cur.get("pet_lines")) - _safe_int(prev.get("pet_lines")))
    pet_visits_delta = max(0, _safe_int(cur.get("pet_visits")) - _safe_int(prev.get("pet_visits")))

    waka_sec_cur = max(0, _safe_int(cur.get("waka_today_sec")))
    waka_sec_prev = max(0, _safe_int(prev.get("waka_today_sec"))) if same_day else 0
    waka_sec_delta = max(0, waka_sec_cur - waka_sec_prev)
    waka_lines_cur = max(0, _safe_int(cur.get("waka_lines")))
    waka_lines_prev = max(0, _safe_int(prev.get("waka_lines"))) if same_day else 0
    waka_lines_delta = max(0, waka_lines_cur - waka_lines_prev)
    waka_prompts_cur = max(0, _safe_int(cur.get("waka_prompts")))
    waka_prompts_prev = max(0, _safe_int(prev.get("waka_prompts"))) if same_day else 0
    waka_prompts_delta = max(0, waka_prompts_cur - waka_prompts_prev)

    return {
        "rank_from": prev_grade,
        "rank_to": cur_grade,
        "rank_pct": rank_pct_delta,
        "commits": _opt_diff(cur.get("commits"), prev.get("commits")),
        "prs": _opt_diff(cur.get("prs"), prev.get("prs")),
        "issues": _opt_diff(cur.get("issues"), prev.get("issues")),
        "reviews": _opt_diff(cur.get("reviews"), prev.get("reviews")),
        "stars": _opt_diff(cur.get("stars"), prev.get("stars")),
        "followers": _opt_diff(cur.get("followers"), prev.get("followers")),
        "pet_level": bignum.to_text(pet_lv_delta),
        "pet_lines": pet_lines_delta,
        "pet_visits": pet_visits_delta,
        "waka_sec": waka_sec_delta,
        "waka_lines": waka_lines_delta,
        "waka_prompts": waka_prompts_delta,
        "total_lines": pet_lines_delta + waka_lines_delta,
    }


def is_zero_delta(delta):
    """True when every tracked metric in `delta` is effectively zero."""
    if abs(float(delta.get("rank_pct") or 0.0)) >= 0.05:
        return False
    if delta.get("rank_from") != delta.get("rank_to"):
        return False
    if (bignum.parse(delta.get("pet_level"), allow_zero=True) or 0) > 0:
        return False
    for key in ("commits", "prs", "issues", "reviews", "stars", "followers",
                "pet_lines", "pet_visits", "waka_sec", "waka_lines", "waka_prompts"):
        if _safe_int(delta.get(key)) != 0:
            return False
    return True


def detect_milestones(cur, prev, day_totals, existing=()):
    """Detect noteworthy rank, pet, streak, coding-hour, and line milestones without duplicating existing ones."""
    found = []
    seen = set(existing or ())

    def add(label):
        if label not in seen:
            seen.add(label)
            found.append(label)

    p_g, c_g = prev.get("rank_grade", "?"), cur.get("rank_grade", "?")
    p_i, c_i = _rank_idx(p_g), _rank_idx(c_g)
    if p_i >= 0 and c_i >= 0 and c_i != p_i:
        if c_i > p_i:
            add(f"RANK UP {p_g} → {c_g}")
        else:
            add(f"RANK DROP {p_g} → {c_g}")

    if _safe_int(cur.get("pet_cycle"), 1) > _safe_int(prev.get("pet_cycle"), 1):
        add(f"PET CYCLE ★{_safe_int(cur.get('pet_cycle'), 1)}")
    elif _safe_int(cur.get("pet_stage_idx")) > _safe_int(prev.get("pet_stage_idx")) and cur.get("pet_stage"):
        add(f"PET EVO · {cur['pet_stage']}")

    if _safe_int(cur.get("streak")) > _safe_int(prev.get("longest_streak")) and _safe_int(cur.get("streak")) >= 2:
        add(f"STREAK RECORD {cur['streak']}d")

    prev_waka_h = _safe_int(prev.get("waka_today_sec")) // 3600
    cur_waka_h = _safe_int(cur.get("waka_today_sec")) // 3600
    for h in _WAKA_MILESTONE_HOURS:
        if prev_waka_h < h <= cur_waka_h:
            add(f"CODED {h}h+ TODAY")

    tot_lines = _safe_int(day_totals.get("total_lines"))
    for step in reversed(_LINE_MILESTONE_STEPS):
        if tot_lines >= step:
            tag = f"CODE STORM +{_short_num(step)} LN"
            if tag not in seen:
                add(tag)
            break

    stars_d = _opt_diff(cur.get("stars"), prev.get("stars"))
    if stars_d > 0:
        add(f"+{stars_d} NEW STAR{'S' if stars_d != 1 else ''}")

    return found


def load_daily_log(raw=None):
    """Parse persisted `images/daily-log.json`, or return a fresh empty document."""
    empty = {
        "date": None,
        "day_start": None,
        "last": None,
        "last_ts": None,
        "entries": [],
        "milestones": [],
        "reaction": None,
        "reaction_history": [],
        "comments": [],
    }
    if not raw:
        return empty
    try:
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            return empty
        out = dict(empty)
        for k in ("date", "day_start", "last", "last_ts", "reaction", "day_delta"):
            if k in parsed:
                out[k] = parsed[k]
        if isinstance(parsed.get("entries"), list):
            out["entries"] = [e for e in parsed["entries"] if isinstance(e, dict)][-MAX_WINDOWS:]
        if isinstance(parsed.get("milestones"), list):
            out["milestones"] = [str(m) for m in parsed["milestones"] if isinstance(m, str) and m.strip()][:12]
        if isinstance(parsed.get("reaction_history"), list):
            out["reaction_history"] = [str(h) for h in parsed["reaction_history"] if isinstance(h, str) and h.strip()][-12:]
        if isinstance(parsed.get("comments"), list):
            out["comments"] = [
                {
                    "user": str(c.get("user") or "").strip()[:39],
                    "text": str(c.get("text") or "").strip()[:MAX_COMMENT_CHARS],
                    "time": str(c.get("time") or "").strip()[:8],
                    **({"issue": int(c["issue"])} if isinstance(c.get("issue"), int) else {}),
                }
                for c in parsed["comments"]
                if isinstance(c, dict) and str(c.get("user") or "").strip() and str(c.get("text") or "").strip()
            ][-MAX_STORED_COMMENTS:]
        return out
    except (ValueError, TypeError):
        return empty


def _parse_iso(raw):
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        return datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
    except ValueError:
        return None


def parse_comment_text(title="", body=""):
    """Extract and sanitize a visitor comment from a `log: ...` issue title/body or workflow_dispatch input."""
    raw_lines = []
    for line in str(body or "").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("<!--") or _TEMPLATE_HINT_RE.match(stripped):
            continue
        raw_lines.append(stripped)
    candidate = " ".join(raw_lines)
    if not candidate and title:
        m = _COMMENT_TITLE_RE.match(str(title))
        if m:
            tail = m.group(1).strip()
            if tail.casefold() not in ("", "comment", "daily", "daily log"):
                candidate = tail
    candidate = _MD_IMAGE_RE.sub("", candidate)
    candidate = _MD_LINK_RE.sub(r"\1", candidate)
    candidate = _HTML_TAG_RE.sub("", candidate)
    candidate = " ".join(aq._XML_ILLEGAL.sub("", candidate).split()).strip()
    return aq._safe_slice(candidate, MAX_COMMENT_CHARS)


def add_visitor_comment(doc, user, raw_text, now_local, *, issue_number=None, title=""):
    """Add a sanitized visitor comment to today's `doc['comments']`; returns `(added_bool, status_message)`."""
    login = re.sub(r"[^A-Za-z0-9_-]", "", str(user or "").strip().lstrip("@"))[:39]
    if not login or login.lower().endswith("bot") or login.lower() == "github-actions":
        return False, "Skipped bot or invalid commenter."
    text = parse_comment_text(title=title, body=raw_text)
    if not text:
        return False, "Empty comment — write a short message in the issue body (or after `log:`) and try again!"

    today_str = now_local.strftime("%Y-%m-%d")
    if doc.get("date") != today_str:
        doc["date"] = today_str
        doc["entries"] = []
        doc["milestones"] = []
        doc["comments"] = []

    comments = list(doc.get("comments") or ())
    user_today = [c for c in comments if str(c.get("user") or "").casefold() == login.casefold()]
    if len(user_today) >= MAX_USER_COMMENTS_PER_DAY:
        return False, f"@{login} already posted {MAX_USER_COMMENTS_PER_DAY} comments today — come back after 00:00 UTC+7!"
    norm_new = aq.comparable_quote(text)
    if any(aq.comparable_quote(c.get("text") or "") == norm_new for c in user_today):
        return False, f"@{login} already posted that exact comment today!"

    entry = {"user": login, "text": text, "time": now_local.strftime("%H:%M")}
    if issue_number is not None:
        entry["issue"] = int(issue_number)
    comments.append(entry)
    doc["comments"] = comments[-MAX_STORED_COMMENTS:]
    return True, f"Added @{login}'s comment to today's GitHub Daily Log card!"


def _summarize_for_ai(date_str, window_label, win_delta, day_delta, milestones, snapshot):
    """Build a dense, structured stat briefing so the AI reacts to the exact real numbers."""
    def fmt_d(d):
        if is_zero_delta(d):
            return "ZERO CHANGES (0 commits, 0 PRs, 0 issues, 0 pet levels, 0m WakaTime, 0 lines — complete slacker / AFK)"
        parts = []
        if d.get("rank_from") != d.get("rank_to"):
            parts.append(f"Rank {d['rank_from']}->{d['rank_to']}")
        if abs(float(d.get("rank_pct") or 0.0)) >= 0.05:
            parts.append(f"Rank progress {_fmt_pct_delta(d['rank_pct'])}")
        if (bignum.parse(d.get("pet_level"), allow_zero=True) or 0) > 0:
            parts.append(f"Pet {_fmt_big_delta(d['pet_level'], ' lv')}")
        if _safe_int(d.get("total_lines")) > 0:
            parts.append(f"+{core.compact_number(_safe_int(d['total_lines']), threshold=1_000_000)} lines changed")
        for k, lbl in (("commits", "commits"), ("prs", "PRs"), ("issues", "issues"), ("reviews", "reviews"), ("stars", "stars")):
            v = _safe_int(d.get(k))
            if v:
                parts.append(f"{v:+d} {lbl}")
        if _safe_int(d.get("waka_sec")) > 0:
            parts.append(f"WakaTime {_fmt_duration_delta(d['waka_sec'])}")
        if _safe_int(d.get("pet_visits")) > 0:
            parts.append(f"+{_safe_int(d['pet_visits'])} pet visits")
        return ", ".join(parts) or "tiny activity"

    return {
        "date": date_str,
        "window": window_label,
        "window_delta": fmt_d(win_delta),
        "day_total": fmt_d(day_delta),
        "milestones": "; ".join(milestones) if milestones else "none yet",
        "current_state": (
            f"Rank {snapshot.get('rank_grade')} ({snapshot.get('rank_pct', 0):.1f}%), "
            f"Pet Lv {stages.level_number(bignum.parse(snapshot.get('pet_level'), allow_zero=True) or 0)}, "
            f"WakaTime today {_fmt_duration_delta(snapshot.get('waka_today_sec'))}"
        ),
    }


def _fetch_daily_reaction(summary_vars, history=(), *, rng=None):
    """Call Groq (85%) / OpenRouter (15%) for one unhinged multilingual reaction to today's stats."""
    prof = (aq._CFG or {}).get("daily_log_prompt")
    if not isinstance(prof, dict):
        return None
    rng = rng or random
    groq_key = (os.environ.get("GROK_API_KEY") or os.environ.get("GROQ_API_KEY") or "").strip()
    openrouter_key = (os.environ.get("OPENROUTER_API_KEY") or "").strip()
    if not groq_key and not openrouter_key:
        return None
    user_prompt = prof["user_prompt"]
    for k, v in (summary_vars or {}).items():
        user_prompt = user_prompt.replace("{" + k + "}", str(v))
    groq_models = list(aq._resolve_groq_models(groq_key)) if groq_key else []
    if groq_models:
        rng.shuffle(groq_models)
    openrouter_cand = (
        ("openrouter", aq.OPENROUTER_URL, openrouter_key, "openrouter/free",
         {"max_tokens": aq.OPENROUTER_MAX_TOKENS, "reasoning": {"effort": "low"}})
        if openrouter_key else None
    )
    candidates = []
    if groq_models and openrouter_cand:
        if rng.random() < aq.GROQ_PRIMARY_WEIGHT:
            candidates = [("groq", aq.GROQ_URL, groq_key, *groq_models[0]), openrouter_cand]
        else:
            candidates = [openrouter_cand, ("groq", aq.GROQ_URL, groq_key, *groq_models[0])]
    elif groq_models:
        candidates = [("groq", aq.GROQ_URL, groq_key, *groq_models[0])]
    elif openrouter_cand:
        candidates = [openrouter_cand]
    candidates += [("groq-fallback", aq.GROQ_URL, groq_key, *m) for m in groq_models[1:]]

    recent = list(history)[-12:]
    for name, url, key, model, extra in candidates:
        try:
            q, a = aq.call_provider(
                name, url, key, model, extra, recent,
                system_prompt=prof["system_prompt"], user_prompt=user_prompt,
            )
            if aq.split_qa_quote(q) is None:
                return (q, a)
        except Exception as err:
            print(f"::warning::Daily log AI reaction via {name} ({model}) failed: {type(err).__name__}")
    return None


def update_daily_log(doc, snapshot, now_local, *, fetch_fn=None, rng=None):
    """Apply a new snapshot to `doc` with midnight UTC+7 reset, ~3h window logging, milestones, and Average Comment."""
    rng = rng or random
    today_str = now_local.strftime("%Y-%m-%d")
    now_hm = now_local.strftime("%H:%M")
    now_iso = now_local.isoformat(timespec="seconds")

    prev_date = doc.get("date")
    prior_last = doc.get("last") if isinstance(doc.get("last"), dict) else None
    eff_snap = _carry_forward_missing(snapshot, prior_last)
    rolled_over = (prev_date != today_str)

    if rolled_over:
        baseline = dict(prior_last) if prior_last else dict(eff_snap)
        doc["date"] = today_str
        doc["day_start"] = baseline
        doc["entries"] = []
        doc["milestones"] = []
        doc["comments"] = []
        prev_for_window = baseline
        start_hm = "00:00" if prior_last else now_hm
        same_day_prev = False if prior_last else True
    else:
        if not isinstance(doc.get("day_start"), dict):
            doc["day_start"] = dict(prior_last or eff_snap)
        else:
            # Backfill any previously unavailable counter on day_start once a clean reading arrives.
            for k in _COUNT_KEYS:
                if doc["day_start"].get(k) is None and eff_snap.get(k) is not None:
                    doc["day_start"][k] = eff_snap[k]
        prev_for_window = prior_last or doc["day_start"]
        last_dt = _parse_iso(doc.get("last_ts"))
        start_hm = last_dt.astimezone(TZ_VN).strftime("%H:%M") if last_dt else now_hm
        same_day_prev = True

    last_dt = _parse_iso(doc.get("last_ts"))
    elapsed_sec = (now_local - last_dt.astimezone(TZ_VN)).total_seconds() if last_dt else None

    merging = (
        not rolled_over
        and bool(doc.get("entries"))
        and elapsed_sec is not None
        and 0 <= elapsed_sec < MERGE_WINDOW_SECONDS
    )
    if merging:
        last_entry = doc["entries"][-1]
        base_snap = last_entry.get("_start_snap") if isinstance(last_entry.get("_start_snap"), dict) else prev_for_window
        start_hm = str(last_entry.get("start") or start_hm)
        win_delta = compute_delta(eff_snap, base_snap, same_day=bool(last_entry.get("_same_day", True)))
    else:
        base_snap = prev_for_window
        win_delta = compute_delta(eff_snap, prev_for_window, same_day=same_day_prev)

    day_delta = compute_delta(eff_snap, doc["day_start"], same_day=(not prior_last and rolled_over))
    day_delta["waka_sec"] = max(day_delta["waka_sec"], _safe_int(eff_snap.get("waka_today_sec")))
    day_delta["waka_lines"] = max(day_delta["waka_lines"], _safe_int(eff_snap.get("waka_lines")))
    day_delta["waka_prompts"] = max(day_delta["waka_prompts"], _safe_int(eff_snap.get("waka_prompts")))
    day_delta["total_lines"] = _safe_int(day_delta.get("pet_lines")) + _safe_int(day_delta["waka_lines"])

    milestone_prev = prev_for_window if same_day_prev else {**prev_for_window, "waka_today_sec": 0}
    new_milestones = detect_milestones(eff_snap, milestone_prev, day_delta, existing=doc.get("milestones"))
    if new_milestones:
        merged_ms = list(doc.get("milestones") or ())
        for m in new_milestones:
            if m.startswith("CODE STORM"):
                merged_ms = [old for old in merged_ms if not old.startswith("CODE STORM")]
            merged_ms.append(m)
        priority = lambda s: (0 if "RANK" in s else 1 if "PET" in s else 2 if "STREAK" in s else 3 if "STAR" in s else 4)
        merged_ms.sort(key=priority)
        doc["milestones"] = merged_ms[:12]

    is_baseline = (rolled_over and not prior_last and not merging)
    window_label = f"{now_hm} START" if is_baseline else f"{start_hm} → {now_hm}"
    entry = {
        "start": start_hm,
        "end": now_hm,
        "label": window_label,
        "baseline": is_baseline,
        "delta": win_delta,
        "idle": is_zero_delta(win_delta),
        "_start_snap": base_snap,
        "_same_day": same_day_prev if not merging else bool(doc["entries"][-1].get("_same_day", True)),
    }
    if merging:
        prev_entry_delta = doc["entries"][-1].get("delta")
        doc["entries"][-1] = entry
    else:
        prev_entry_delta = None
        doc["entries"] = (list(doc.get("entries") or ()) + [entry])[-MAX_WINDOWS:]

    reuse_reaction = (
        merging
        and not new_milestones
        and prev_entry_delta == win_delta
        and isinstance(doc.get("reaction"), list)
        and len(doc["reaction"]) == 2
    )
    if not reuse_reaction:
        summary_vars = _summarize_for_ai(today_str, window_label, win_delta, day_delta, doc["milestones"], eff_snap)
        fetcher = fetch_fn or (lambda sv, hist: _fetch_daily_reaction(sv, hist, rng=rng))
        got = fetcher(summary_vars, doc.get("reaction_history") or ())
        if got and got[0]:
            q, a = str(got[0]), str(got[1])
            doc["reaction"] = [q, a]
            doc["reaction_history"] = (list(doc.get("reaction_history") or ()) + [q])[-12:]
        else:
            fb_pool = IDLE_FALLBACK_REACTIONS if is_zero_delta(win_delta) else ACTIVE_FALLBACK_REACTIONS
            prev_q = doc["reaction"][0] if isinstance(doc.get("reaction"), list) and doc["reaction"] else ""
            fresh_fb = [c for c in fb_pool if aq.comparable_quote(c[0]) != aq.comparable_quote(prev_q)] or list(fb_pool)
            picked = rng.choice(fresh_fb)
            doc["reaction"] = [picked[0], picked[1]]

    doc["last"] = eff_snap
    doc["last_ts"] = now_iso
    doc["day_delta"] = day_delta
    return doc


def _compact_git_summary(delta):
    parts = []
    if delta.get("rank_from") != delta.get("rank_to"):
        parts.append(f"{delta['rank_from']}→{delta['rank_to']}")
    elif abs(float(delta.get("rank_pct") or 0.0)) >= 0.05:
        parts.append(_fmt_pct_delta(delta["rank_pct"]))
    for key, tag in (("commits", "c"), ("prs", "PR"), ("issues", "iss"), ("reviews", "rev"), ("stars", "★")):
        v = _safe_int(delta.get(key))
        if v:
            parts.append(f"{v:+d}{tag}")
    return " · ".join(parts[:4]) if parts else "0"


def _compact_pet_summary(delta):
    parts = []
    lv = bignum.parse(delta.get("pet_level"), allow_zero=True) or 0
    if lv:
        parts.append(_fmt_big_delta(lv, " lv"))
    pl = _safe_int(delta.get("pet_lines"))
    if pl:
        parts.append(f"+{_short_num(pl)} ln")
    pv = _safe_int(delta.get("pet_visits"))
    if pv and len(parts) < 2:
        parts.append(f"+{pv} vis")
    return " · ".join(parts) if parts else "0"


def _compact_waka_summary(delta):
    parts = []
    ws = _safe_int(delta.get("waka_sec"))
    if ws:
        parts.append(_fmt_duration_delta(ws))
    wl = _safe_int(delta.get("waka_lines"))
    if wl:
        parts.append(f"+{_short_num(wl)} ln")
    wp = _safe_int(delta.get("waka_prompts"))
    if wp and len(parts) < 2:
        parts.append(f"+{wp} AI")
    return " · ".join(parts) if parts else "0"


def _render_wrapped_lines(clean_text, *, width, text_x, start_y, cls_base, code_cls, font_px, max_chars, max_px, fit_px):
    segments = aq.tokenize_quote(clean_text)
    plain_title = "".join(val for _, val in segments)
    prose_only = "".join(val for is_code, val in segments if not is_code)
    is_rtl = aq._is_rtl_text(prose_only)
    upright = aq._needs_upright_font(prose_only)
    tall = aq._has_tall_script(plain_title)
    lh = int(round(font_px * (1.72 if tall else 1.58 if (is_rtl or upright) else 1.46)))
    lines = aq._wrap_segments(segments, max_chars=max_chars, max_px=max_px)
    dir_attrs = ' direction="rtl" unicode-bidi="embed" text-anchor="start"' if is_rtl else ""
    cls = f"{cls_base} upright" if upright else cls_base
    x = width - text_x if is_rtl else text_x
    svg_lines = []
    for idx, line_tokens in enumerate(lines):
        y = start_y + idx * lh
        spans = []
        for is_code, part in line_tokens:
            if is_code:
                spans.append(f'<tspan class="{code_cls}">{f"\u2066{escape(part)}\u2069" if is_rtl else escape(part)}</tspan>')
            elif is_rtl and aq._is_kaomoji_token(part):
                spans.append(f"\u2066{escape(part)}\u2069")
            else:
                spans.append(escape(part))
        fit = (f' textLength="{fit_px}" lengthAdjust="spacingAndGlyphs"'
               if aq._est_tokens_px(line_tokens) * (font_px / 16.0) > fit_px else "")
        svg_lines.append(f'<text x="{x}" y="{y}" class="{cls}"{dir_attrs}{fit}>{"".join(spans)}</text>')
    end_y = start_y + (len(lines) - 1) * lh
    return svg_lines, plain_title, is_rtl, end_y


def render_daily_log_svg(doc, output_path=SVG_PATH):
    """Render the editorial-telemetry GitHub Daily Log SVG card (`width=840`, zero redundant header chips)."""
    width = 840
    date_str = str(doc.get("date") or datetime.now(TZ_VN).strftime("%Y-%m-%d"))
    snap = doc.get("last") if isinstance(doc.get("last"), dict) else {}
    day_d = doc.get("day_delta") if isinstance(doc.get("day_delta"), dict) else {}
    entries = list(doc.get("entries") or ())[-MAX_WINDOWS:]
    milestones = list(doc.get("milestones") or ())
    comments = list(doc.get("comments") or ())[-MAX_VISIBLE_COMMENTS:]
    reaction = doc.get("reaction") if isinstance(doc.get("reaction"), list) and len(doc["reaction"]) >= 2 else IDLE_FALLBACK_REACTIONS[0]

    # Single calm header badge (window count — zero duplicate Rank/Pet/Waka chips!)
    active_wins = sum(1 for e in entries if not e.get("idle") and not e.get("baseline"))
    win_badge = f"{len(entries)} WINDOW{'S' if len(entries) != 1 else ''} · {active_wins} ACTIVE" if entries else "DAY START"
    badge_w = max(110, int(round(len(win_badge) * 6.8 + 20)))
    badge_x = width - 20 - badge_w

    # 4-Column Flat Split-Rule Delta Band (y = 54..128)
    rank_delta_txt = (
        f"{day_d.get('rank_from')} → {day_d.get('rank_to')}"
        if day_d.get("rank_from") and day_d.get("rank_to") and day_d.get("rank_from") != day_d.get("rank_to")
        else _fmt_pct_delta(day_d.get("rank_pct"))
    )
    rank_val_cls = (
        "kpi-val rank" if (float(day_d.get("rank_pct") or 0) > 0.05 or _rank_idx(day_d.get("rank_to")) > _rank_idx(day_d.get("rank_from")))
        else "kpi-val neg" if (float(day_d.get("rank_pct") or 0) < -0.05 or _rank_idx(day_d.get("rank_to")) < _rank_idx(day_d.get("rank_from")))
        else "kpi-val zero"
    )
    rank_sub = aq._truncate_width(
        f"{_fmt_int_delta(day_d.get('commits'), 'c', short=True)} · {_fmt_int_delta(day_d.get('prs'), ' PR')} · {_fmt_int_delta(day_d.get('issues'), ' iss')}",
        26,
    )

    pet_lv_d = bignum.parse(day_d.get("pet_level"), allow_zero=True) or 0
    pet_val_txt = aq._truncate_width(_fmt_big_delta(pet_lv_d, " lv"), 14)
    pet_val_cls = "kpi-val pet" if pet_lv_d else "kpi-val zero"
    pet_sub = aq._truncate_width(
        f"{snap.get('pet_stage') or 'Pet'} · {_fmt_int_delta(day_d.get('pet_visits'), ' vis')}",
        26,
    )

    waka_sec_d = _safe_int(day_d.get("waka_sec"))
    waka_val_txt = _fmt_duration_delta(waka_sec_d)
    waka_val_cls = "kpi-val waka" if waka_sec_d > 0 else "kpi-val zero"
    waka_sub = aq._truncate_width(
        f"{_fmt_int_delta(day_d.get('waka_lines'), ' ln', short=True)} · {_fmt_int_delta(day_d.get('waka_prompts'), ' AI')}",
        26,
    )

    tot_lines = _safe_int(day_d.get("total_lines"))
    lines_val_txt = _fmt_int_delta(tot_lines, " ln", short=True)
    lines_val_cls = "kpi-val lines" if tot_lines > 0 else "kpi-val zero"
    lines_sub = aq._truncate_width(
        f"Pet {_fmt_int_delta(day_d.get('pet_lines'), short=True)} · Waka {_fmt_int_delta(day_d.get('waka_lines'), short=True)}",
        26,
    )

    kpi_y, kpi_h = 54, 72
    kpi_items = (
        ("RANK PROGRESS Δ", rank_delta_txt, rank_val_cls, rank_sub),
        ("PET GROWTH Δ", pet_val_txt, pet_val_cls, pet_sub),
        ("CODING TIME Δ", waka_val_txt, waka_val_cls, waka_sub),
        ("LINES CHANGED Δ", lines_val_txt, lines_val_cls, lines_sub),
    )
    col_w = width // 4
    kpi_svg = [
        f'<rect class="kpi-band" x="1" y="{kpi_y}" width="{width - 2}" height="{kpi_h}"/>',
        f'<line class="rule" x1="1" y1="{kpi_y + kpi_h}" x2="{width - 1}" y2="{kpi_y + kpi_h}"/>',
    ]
    for idx, (lbl, val, vcls, sub) in enumerate(kpi_items):
        kx = idx * col_w
        if idx > 0:
            kpi_svg.append(f'<line class="rule-v" x1="{kx}" y1="{kpi_y + 10}" x2="{kx}" y2="{kpi_y + kpi_h - 10}"/>')
        kpi_svg.append(
            f'<text class="kpi-lbl" x="{kx + 20}" y="{kpi_y + 20}">{escape(lbl)}</text>'
            f'<text class="{vcls}" x="{kx + 20}" y="{kpi_y + 45}">{escape(val)}</text>'
            f'<text class="kpi-sub" x="{kx + 20}" y="{kpi_y + 62}">{escape(sub)}</text>'
        )

    y = kpi_y + kpi_h

    # Individual Milestone Chips Strip (clean vector trophy icon + auto-fitted individual pills, zero mid-word truncation!)
    ms_svg = []
    if milestones:
        ms_h = 36
        ms_svg.append(f'<rect class="ms-strip" x="1" y="{y}" width="{width - 2}" height="{ms_h}"/>')
        # Authored crisp vector star-badge icon
        ms_svg.append(
            f'<g transform="translate(20 {y + 10})">'
            '<path class="ms-icon" d="M8 1l2.1 4.3 4.7.7-3.4 3.3.8 4.7L8 11.7 3.8 14l.8-4.7L1.2 6l4.7-.7L8 1Z"/>'
            '</g>'
        )
        ms_svg.append(f'<text class="ms-lbl" x="42" y="{y + 21.5}">MILESTONES</text>')
        cx = 122
        max_x = width - 20
        shown_ms = 0
        for ms in milestones:
            chip_txt = aq._truncate_width(ms, 28)
            cw = max(72, int(round(aq._est_line_px(chip_txt, 11.0) + 18)))
            remaining = len(milestones) - shown_ms - 1
            reserve = 46 if remaining > 0 else 0
            if cx + cw + reserve > max_x:
                if remaining + 1 > 0:
                    rem_txt = f"+{remaining + 1} more"
                    rw = max(52, int(round(len(rem_txt) * 6.5 + 14)))
                    if cx + rw <= max_x:
                        ms_svg.append(
                            f'<rect class="ms-chip-bg" x="{cx}" y="{y + 8}" width="{rw}" height="20" rx="10"/>'
                            f'<text class="ms-chip-txt" x="{cx + rw / 2:.1f}" y="{y + 21.5}" text-anchor="middle">{escape(rem_txt)}</text>'
                        )
                break
            ms_svg.append(
                f'<rect class="ms-chip-bg" x="{cx}" y="{y + 8}" width="{cw}" height="20" rx="10"/>'
                f'<text class="ms-chip-txt" x="{cx + cw / 2:.1f}" y="{y + 21.5}" text-anchor="middle">{escape(chip_txt)}</text>'
            )
            cx += cw + 7
            shown_ms += 1
        ms_svg.append(f'<line class="rule" x1="1" y1="{y + ms_h}" x2="{width - 1}" y2="{y + ms_h}"/>')
        y += ms_h

    # 3-Hour Timeline Table with vertical rail + node dots
    row_h = 28
    visible_rows = list(reversed(entries))
    tbl_rows_n = max(1, len(visible_rows))
    tbl_hdr_y = y + 20
    row_y0 = y + 30
    tbl_svg = [
        f'<text class="tbl-hdr" x="42" y="{tbl_hdr_y}">WINDOW (UTC+7)</text>',
        f'<text class="tbl-hdr" x="184" y="{tbl_hdr_y}">RANK &amp; GITHUB</text>',
        f'<text class="tbl-hdr" x="444" y="{tbl_hdr_y}">VIRTUAL PET</text>',
        f'<text class="tbl-hdr" x="646" y="{tbl_hdr_y}">WAKATIME</text>',
        f'<line class="rule" x1="1" y1="{row_y0 - 2}" x2="{width - 1}" y2="{row_y0 - 2}"/>',
    ]
    if not visible_rows:
        tbl_svg.append(f'<text class="row-idle" x="42" y="{row_y0 + 18}">Waiting for first 3-hour telemetry window…</text>')
    else:
        if len(visible_rows) > 1:
            tbl_svg.append(
                f'<line class="rail" x1="25" y1="{row_y0 + 14}" x2="25" y2="{row_y0 + (len(visible_rows) - 1) * row_h + 14}"/>'
            )
        for r_idx, item in enumerate(visible_rows):
            ry = row_y0 + r_idx * row_h
            if r_idx % 2 == 1:
                tbl_svg.append(f'<rect class="row-alt" x="1" y="{ry}" width="{width - 2}" height="{row_h}"/>')
            w_lbl = str(item.get("label") or f"{item.get('start', '--:--')} → {item.get('end', '--:--')}")
            d = item.get("delta") if isinstance(item.get("delta"), dict) else {}
            is_idle = bool(item.get("idle") or is_zero_delta(d))
            node_cls = "node-off" if (is_idle or item.get("baseline")) else "node-on"
            tbl_svg.append(f'<circle class="{node_cls}" cx="25" cy="{ry + 14}" r="3.5"/>')
            tbl_svg.append(f'<text class="row-time" x="42" y="{ry + 18}">{escape(w_lbl)}</text>')
            if item.get("baseline") and is_idle:
                tbl_svg.append(f'<text class="row-idle" x="184" y="{ry + 18}">day baseline captured · tracking next 3h window</text>')
            elif is_idle:
                tbl_svg.append(f'<text class="row-idle" x="184" y="{ry + 18}">0 changes · afk / touching grass</text>')
            else:
                g_txt = aq._truncate_width(_compact_git_summary(d), 34)
                p_txt = aq._truncate_width(_compact_pet_summary(d), 26)
                w_txt = aq._truncate_width(_compact_waka_summary(d), 24)
                tbl_svg.append(f'<text class="{"row-pos" if g_txt != "0" else "row-idle"}" x="184" y="{ry + 18}">{escape(g_txt)}</text>')
                tbl_svg.append(f'<text class="{"row-pos" if p_txt != "0" else "row-idle"}" x="444" y="{ry + 18}">{escape(p_txt)}</text>')
                tbl_svg.append(f'<text class="{"row-waka" if w_txt != "0" else "row-idle"}" x="646" y="{ry + 18}">{escape(w_txt)}</text>')
    y = row_y0 + tbl_rows_n * row_h + 4

    # Unified AVERAGE COMMENT Wall (Daily Commentator + Live Visitor Comments together!)
    cmt_top = y
    clean_q = aq._safe_slice(aq._strip_quotes(reaction[0]) or IDLE_FALLBACK_REACTIONS[0][0], 240)
    clean_a = aq._safe_slice(aq._strip_quotes(reaction[1]) or IDLE_FALLBACK_REACTIONS[0][1], 80)
    lead_lines, plain_q, is_rtl, lead_end_y = _render_wrapped_lines(
        clean_q, width=width, text_x=24, start_y=cmt_top + 46,
        cls_base="cmt-q", code_cls="cmt-code", font_px=14.0, max_chars=82, max_px=772.0, fit_px=784,
    )
    auth_y = lead_end_y + 19
    auth_line = aq._truncate_width(f"— {clean_a}", 72, max_px=770.0, font_px=11.5)
    auth_rtl = aq._is_rtl_text(clean_a)
    auth_x = 24 if is_rtl else width - 24
    auth_align = "left" if is_rtl else "right"
    auth_anchor = ("end" if auth_rtl else "start") if auth_align == "left" else ("start" if auth_rtl else "end")
    auth_dir = ' direction="rtl" unicode-bidi="plaintext"' if auth_rtl else ' unicode-bidi="plaintext"'

    # Visitor comments feed right underneath the daily remark
    v_svg = []
    vy = auth_y + 12
    v_svg.append(f'<line class="rule" x1="20" y1="{vy}" x2="{width - 20}" y2="{vy}"/>')
    vy += 18
    if not comments:
        v_svg.append(
            f'<text class="v-empty" x="24" y="{vy + 2}">No visitor comments yet today — click "Comment on Daily Log" below to join the wall!</text>'
        )
        cmt_end_y = vy + 14
    else:
        msg_x = 206
        for c_item in reversed(comments):  # newest visitor comment first
            u_str = aq._truncate_width(f"@{c_item['user']}", 16)
            t_str = c_item.get("time") or ""
            msg_max_px = float(width - msg_x - 24)
            msg_txt = aq._truncate_width(c_item["text"], 88, max_px=msg_max_px, font_px=12.5)
            msg_rtl = aq._is_rtl_text(msg_txt)
            v_svg.append(f'<text class="v-user" x="24" y="{vy + 2}">{escape(u_str)}</text>')
            if t_str:
                v_svg.append(f'<text class="v-time" x="152" y="{vy + 2}">· {escape(t_str)}</text>')
            if msg_rtl:
                v_svg.append(
                    f'<text class="v-txt" x="{width - 24}" y="{vy + 2}" direction="rtl" unicode-bidi="embed" text-anchor="start">{escape(msg_txt)}</text>'
                )
            else:
                v_svg.append(f'<text class="v-txt" x="{msg_x}" y="{vy + 2}">{escape(msg_txt)}</text>')
            vy += 22
        cmt_end_y = vy + 2

    cmt_h = cmt_end_y - cmt_top
    height = cmt_end_y + 1
    v_count = len(doc.get("comments") or ())
    cmt_meta_txt = f"{v_count} visitor comment{'s' if v_count != 1 else ''} today · open \"log: comment\"" if v_count else "open \"log: comment\" issue to appear here"

    elements = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img">',
        f'<title>GitHub Daily Log ({escape(date_str)} UTC+7) — {escape(plain_q)} — {escape(clean_a)}</title>',
        '<defs>'
        '<linearGradient id="dl-hdr-l" x1="0" y1="0" x2="1" y2="0"><stop offset="0%" stop-color="#f7f4ec"/><stop offset="100%" stop-color="#efebe0"/></linearGradient>'
        '<linearGradient id="dl-hdr-d" x1="0" y1="0" x2="1" y2="0"><stop offset="0%" stop-color="#11161e"/><stop offset="100%" stop-color="#161d29"/></linearGradient>'
        f'<clipPath id="dl-clip"><rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="12"/></clipPath>'
        '</defs>',
        f'<style>{_DAILY_LOG_STYLE}</style>',
        f'<rect class="card" x="0.75" y="0.75" width="{width - 1.5}" height="{height - 1.5}" rx="12"/>',
        '<g clip-path="url(#dl-clip)">',
        f'<rect class="hdr-bg" x="1" y="1" width="{width - 2}" height="52"/>',
        *kpi_svg,
        *ms_svg,
        *tbl_svg,
        f'<rect class="cmt-band" x="1" y="{cmt_top}" width="{width - 2}" height="{cmt_h}"/>',
        '</g>',
        f'<line class="rule" x1="1" y1="53" x2="{width - 1}" y2="53"/>',
        f'<line class="rule" x1="1" y1="{cmt_top}" x2="{width - 1}" y2="{cmt_top}"/>',
        '<circle class="dot-live" cx="24" cy="27" r="4.5"/>',
        '<text class="title" x="37" y="25.5">GITHUB DAILY LOG</text>',
        f'<text class="sub" x="37" y="41">{escape(date_str)} · UTC+7 · ~3H DELTA · RESETS 00:00</text>',
        f'<rect class="badge-bg" x="{badge_x}" y="16" width="{badge_w}" height="22" rx="11"/>',
        f'<text class="badge-txt" x="{badge_x + badge_w / 2:.1f}" y="30.5" text-anchor="middle">{escape(win_badge)}</text>',
        # Authored crisp vector speech-bubble icon for AVERAGE COMMENT
        f'<g transform="translate(22 {cmt_top + 11})">'
        '<path class="cmt-icon" d="M2 2.5A1.5 1.5 0 0 1 3.5 1h9A1.5 1.5 0 0 1 14 2.5v6A1.5 1.5 0 0 1 12.5 10H6.6L3.4 12.7A.5.5 0 0 1 2.6 12.3V10H3.5A1.5 1.5 0 0 1 2 8.5v-6Z"/>'
        '</g>',
        f'<text class="cmt-hdr" x="42" y="{cmt_top + 22}">AVERAGE COMMENT</text>',
        f'<text class="cmt-meta" x="{width - 22}" y="{cmt_top + 22}" text-anchor="end">{escape(cmt_meta_txt)}</text>',
        *lead_lines,
        f'<text class="cmt-auth" x="{auth_x}" y="{auth_y}" text-anchor="{auth_anchor}"{auth_dir}>{escape(auth_line)}</text>',
        *v_svg,
        "</svg>",
    ]
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(elements) + "\n", encoding="utf8")
    return output_path


def _git_read_branch_file(branch, rel_path):
    """Best-effort depth-1 git read of a single file on an output branch (0 GitHub API calls)."""
    subprocess.run(
        ["git", "fetch", "--quiet", "--depth=1", "origin", f"+refs/heads/{branch}:refs/remotes/origin/{branch}"],
        capture_output=True,
    )
    proc = subprocess.run(
        ["git", "show", f"refs/remotes/origin/{branch}:{rel_path}"],
        capture_output=True,
    )
    return proc.stdout if proc.returncode == 0 else None


def update_and_render(
    *,
    rank,
    counts,
    history=None,
    today=None,
    waka=None,
    pet_state=None,
    streak_info=None,
    prev_log_raw=None,
    now_local=None,
    fetch_fn=None,
    svg_path=None,
    json_path=None,
):
    """End-to-end daily log update: fetch pet.json & prior log via git (0 API calls), update, render SVG & JSON."""
    svg_out = SVG_PATH if svg_path is None else Path(svg_path)
    json_out = JSON_PATH if json_path is None else Path(json_path)
    if pet_state is None:
        raw_pet = _git_read_branch_file("pet-output", "images/pet.json")
        if raw_pet:
            try:
                pet_state = json.loads(raw_pet)
            except ValueError:
                pet_state = None
    if prev_log_raw is None:
        prev_log_raw = _git_read_branch_file("metrics-output", JSON_PATH.as_posix())

    doc = load_daily_log(prev_log_raw)
    now_dt = now_local or datetime.now(TZ_VN)
    snap = build_snapshot(rank, counts, history, today, waka=waka, pet_state=pet_state, streak_info=streak_info)
    update_daily_log(doc, snap, now_dt, fetch_fn=fetch_fn)
    render_daily_log_svg(doc, output_path=svg_out)
    json_out.parent.mkdir(parents=True, exist_ok=True)
    json_out.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    return doc


def handle_comment_update(
    *,
    user,
    title="",
    body="",
    issue_number=None,
    prev_log_raw=None,
    now_local=None,
    svg_path=None,
    json_path=None,
):
    """Append a visitor comment to `metrics-output`'s daily-log.json and re-render `daily-log.svg`."""
    svg_out = SVG_PATH if svg_path is None else Path(svg_path)
    json_out = JSON_PATH if json_path is None else Path(json_path)
    if prev_log_raw is None:
        prev_log_raw = _git_read_branch_file("metrics-output", JSON_PATH.as_posix())
    doc = load_daily_log(prev_log_raw)
    now_dt = now_local or datetime.now(TZ_VN)
    added, message = add_visitor_comment(doc, user, body, now_dt, issue_number=issue_number, title=title)
    if added:
        render_daily_log_svg(doc, output_path=svg_out)
        json_out.parent.mkdir(parents=True, exist_ok=True)
        json_out.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    return added, message, doc


def main(argv=None, snapshot_path=Path("images/.metrics-snapshot.json")):
    if argv is None:
        argv = sys.argv[1:]
    if argv and argv[0] == "--add-comment":
        parser = argparse.ArgumentParser(prog="daily_log.py --add-comment")
        parser.add_argument("--user", required=True)
        parser.add_argument("--title", default="")
        parser.add_argument("--body", default="")
        parser.add_argument("--issue", type=int, default=None)
        ns = parser.parse_args(argv[1:])
        added, message, _ = handle_comment_update(
            user=ns.user,
            title=ns.title,
            body=ns.body,
            issue_number=ns.issue,
        )
        print(f"::notice::{message}")
        if os.environ.get("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf8") as out_f:
                print(f"added={'true' if added else 'false'}", file=out_f)
                print(f"reply={message}", file=out_f)
        return 0

    snap_path = Path(argv[0]) if argv else Path(snapshot_path)
    if not snap_path.exists():
        raise SystemExit(f"Missing metrics snapshot at {snap_path}")
    data = json.loads(snap_path.read_text(encoding="utf8"))
    captured_dt = _parse_iso(data.get("captured_at"))
    now_local = captured_dt.astimezone(TZ_VN) if captured_dt is not None else datetime.now(TZ_VN)
    raw_today = data.get("today")
    today_date = datetime.fromisoformat(raw_today).date() if isinstance(raw_today, str) and raw_today else now_local.date()
    doc = update_and_render(
        rank=data.get("rank"),
        counts=data.get("counts") or (),
        today=today_date,
        waka=data.get("waka"),
        streak_info={
            "streak": data.get("streak", 0),
            "longest_streak": data.get("longest_streak", 0),
            "today_contribs": data.get("today_contribs", 0),
        },
        now_local=now_local,
    )
    try:
        snap_path.unlink()
    except OSError:
        pass
    print(f"::notice::GitHub Daily Log updated ({doc.get('date')}, {len(doc.get('entries') or ())} window(s), {len(doc.get('milestones') or ())} milestone(s)).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
