"""Hidden-stats AI roast card (`images/daily-roast.svg` + `images/roast-state.json`):
quietly tracks ~3-hour deltas & daily resets (00:00 UTC+7) across public GitHub activity
(commits, PRs, issues, reviews, stars, followers, streak), README Rank progress, Virtual Pet
growth/code lines, and WakaTime coding TIME ONLY — then renders ONLY a sleek coding-IDE SVG
card under ## Quotes roasting those hidden stats in a random non-English language (even at 0 changes)."""

from __future__ import annotations

import json
import os
import random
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
SVG_PATH = Path("images/daily-roast.svg")
JSON_PATH = Path("images/roast-state.json")
MERGE_WINDOW_SECONDS = 45 * 60
IDLE_COOLDOWN_SECONDS = 330 * 60  # skip redundant back-to-back AFK roasts within 5.5h to save free AI quota
MAX_HOURLY_RING = 12              # ~36h of 3h checkpoints for true rolling 24h comparisons
MAX_DAILY_HISTORY = 35            # 35 days of closing snapshots for true 7d & 30d comparisons

_RANK_ORDER = [grade for _, grade in reversed(core.RANK_LEVELS)]
_RANK_INDEX = {grade: idx for idx, grade in enumerate(_RANK_ORDER)}
_WAKA_MILESTONE_HOURS = (2, 4, 8, 12)
_LINE_MILESTONE_STEPS = (1_000, 10_000, 50_000)
_COUNT_KEYS = ("commits", "prs", "issues", "reviews", "stars", "followers")
_PET_KEYS = ("pet_level", "pet_stage", "pet_cycle", "pet_stage_idx", "pet_lines", "pet_visits", "pet_streak")
_HISTORY_KEYS = (
    "rank_grade", "rank_pct", "commits", "prs", "issues", "reviews",
    "stars", "followers", "streak", "pet_level", "pet_lines", "pet_visits",
    "waka_today_sec",
)

_SANS = (
    "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans', 'Noto Sans Tamil', "
    "'Noto Sans Myanmar', 'Myanmar Text', 'Nirmala UI', 'Noto Sans Arabic', Tahoma, "
    "'PingFang SC', 'Microsoft YaHei', 'Noto Sans CJK SC', 'Noto Sans JP', 'Malgun Gothic', "
    "'Apple Color Emoji', 'Segoe UI Emoji', 'Noto Color Emoji', 'Segoe UI Symbol', sans-serif"
)
_MONO = "ui-monospace, 'Cascadia Code', Consolas, 'Liberation Mono', monospace"

# Non-English fallback roasts when both Groq and OpenRouter are offline.
ACTIVE_FALLBACK_ROASTS = (
    (
        "Cày {codeblock: git_push} liên thanh như chạy deadline ngày tận thế, con thú cưng ăn no cấp độ còn đồng hồ code xoay cháy cả quạt 🔥⚡",
        "Trình Biên Dịch Khó Tính (Ngoại Tuyến)",
    ),
    (
        "コミットとレビューの嵐でランク計が悲鳴を上げ、仮想ペットまで過労でコーヒーを淹れ始めました 🔥☕",
        "コード査読猫 (オフライン)",
    ),
    (
        "커밋이랑 리뷰를 폭풍처럼 밀어 넣어서 랭크 게이지가 과열되고 가상 펫도 박수 치는 중입니다 ⚡🖥️",
        "코드 리뷰 봇 (오프라인)",
    ),
)

IDLE_FALLBACK_ROASTS = (
    (
        "Ba tiếng trôi qua {codeblock: git_diff} sạch bóng không một dấu vết, đồng hồ đứng im ở không phút còn thú cưng đòi chuyển nhà 💀🌿",
        "Thanh Tra Bấm Giờ (Ngoại Tuyến)",
    ),
    (
        "三時間ずっと変更ゼロ！タイマーは零分のまま、キーボードの上でホコリが新ブランチを切っています 🛋️💀",
        "サボり検知器 (オフライン)",
    ),
    (
        "세 시간 동안 커밋 0개, 코딩 시간 0분! 키보드가 휴가 가서 펫이 혼자 리포지토리를 지키는 중입니다 🌿💤",
        "방치 감시관 (오프라인)",
    ),
)

_ROAST_CARD_STYLE = f"""
.card {{ fill: #ffffff; stroke: #d0d7de; stroke-width: 1.25 }}
.chrome {{ fill: #f6f8fa }}
.tab-active {{ fill: #ffffff; stroke: #d0d7de; stroke-width: 1 }}
.tab-accent {{ fill: #0969da }}
.tab-cover {{ fill: #ffffff }}
.gutter {{ fill: #f8fafc }}
.status-bar {{ fill: #f6f8fa }}
.rule {{ stroke: #d8dee4; stroke-width: 1 }}
.dot-r {{ fill: #ff5f56 }}
.dot-y {{ fill: #ffbd2e }}
.dot-g {{ fill: #27c93f }}
.tab-icon {{ fill: #0969da }}
.tab-name {{ font: 700 11.5px {_MONO}; fill: #1f2328 }}
.branch {{ font: 600 10.5px {_MONO}; fill: #57606a }}
.stamp {{ font: 600 10.5px {_MONO}; fill: #57606a }}
.ln {{ font: 500 11.5px {_MONO}; fill: #8c959f }}
.cmd-prompt {{ font: 700 12.5px {_MONO}; fill: #6e7781 }}
.cmd-kw {{ font: 700 12.5px {_MONO}; fill: #8250df }}
.cmd-flag {{ font: 600 12.5px {_MONO}; fill: #0550ae }}
.cmd-arg {{ font: 700 12.5px {_MONO}; fill: #116329 }}
.cursor {{ font: 700 12.5px {_MONO}; fill: #0969da; animation: blink 1.15s steps(1, end) infinite }}
.roast {{ font: 500 15px {_SANS}; fill: #1f2328 }}
.roast.upright {{ font-style: normal }}
.code {{ font: normal 700 13.5px {_MONO}; fill: #953800 }}
.auth {{ font: italic 600 12px {_MONO}; fill: #57606a }}
.auth.upright {{ font-style: normal; font-family: {_SANS} }}
.sb-mode-ok {{ fill: #1a7f37 }}
.sb-mode-afk {{ fill: #9a6700 }}
.sb-txt {{ font: 700 10px {_MONO}; fill: #57606a; letter-spacing: .04em }}
.sb-hint {{ font: 600 10px {_MONO}; fill: #6e7781 }}
@keyframes blink {{ 0%, 49% {{ opacity: 1 }} 50%, 100% {{ opacity: 0 }} }}
@media (prefers-color-scheme: dark) {{
  .card {{ fill: #0d1117; stroke: #30363d }}
  .chrome {{ fill: #161b22 }}
  .tab-active {{ fill: #0d1117; stroke: #30363d }}
  .tab-accent {{ fill: #58a6ff }}
  .tab-cover {{ fill: #0d1117 }}
  .gutter {{ fill: #10151c }}
  .status-bar {{ fill: #161b22 }}
  .rule {{ stroke: #21262d }}
  .tab-icon {{ fill: #58a6ff }}
  .tab-name {{ fill: #e6edf3 }}
  .branch {{ fill: #8b949e }}
  .stamp {{ fill: #8b949e }}
  .ln {{ fill: #6e7681 }}
  .cmd-prompt {{ fill: #8b949e }}
  .cmd-kw {{ fill: #d2a8ff }}
  .cmd-flag {{ fill: #79c0ff }}
  .cmd-arg {{ fill: #7ee787 }}
  .cursor {{ fill: #58a6ff }}
  .roast {{ fill: #f0f6fc }}
  .code {{ fill: #ffa657 }}
  .auth {{ fill: #8b949e }}
  .sb-mode-ok {{ fill: #3fb950 }}
  .sb-mode-afk {{ fill: #d29922 }}
  .sb-txt {{ fill: #c9d1d9 }}
  .sb-hint {{ fill: #8b949e }}
}}
@media (prefers-reduced-motion: reduce) {{ .cursor {{ animation: none; opacity: 0.9 }} }}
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
            return round(max(0.0, min(100.0, (ceiling - sc) / span * 100.0)), 2)
    return 0.0


def _rank_idx(grade):
    return _RANK_INDEX.get(str(grade or ""), -1)


def _safe_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _opt_int(value):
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


def _big_sub(cur_raw, prev_raw):
    cur = bignum.parse(cur_raw, allow_zero=True) or 0
    prev = bignum.parse(prev_raw, allow_zero=True) or 0
    if cur <= prev:
        return 0
    return bignum.compact(cur - prev)


def _fmt_duration(seconds):
    total = max(0, int(seconds or 0))
    if total == 0:
        return "0m"
    mins = total // 60
    if mins >= 60:
        h, m = divmod(mins, 60)
        return f"{h}h {m}m" if m else f"{h}h"
    return f"{mins}m" if mins else f"{total}s"


def build_snapshot(rank, counts, history, today, waka=None, pet_state=None, *, streak_info=None):
    """Build hidden telemetry snapshot: GitHub public activity, README Rank, Pet stats, and WakaTime TIME ONLY."""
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

    cur_streak = longest_streak = 0
    if isinstance(streak_info, dict):
        cur_streak = _safe_int(streak_info.get("streak"))
        longest_streak = _safe_int(streak_info.get("longest_streak"))
    elif isinstance(history, dict) and today is not None:
        try:
            start_day = min((d for d in history if hasattr(d, "isoformat")), default=today)
            cm = core.contribution_metrics(history, start_day, today)
            cur_streak = _safe_int(cm.get("current"))
            longest_streak = _safe_int(cm.get("longest"))
        except Exception:
            pass

    # WakaTime: strictly coding TIME ONLY (today + yesterday totals, zero line/prompt leaks). None when unavailable.
    wk = waka if isinstance(waka, dict) else {}
    raw_waka_sec = _opt_int(wk.get("today_seconds"))
    waka_today_sec = max(0, raw_waka_sec) if raw_waka_sec is not None else None
    raw_waka_yest = _opt_int(wk.get("yesterday_seconds"))
    waka_yesterday_sec = max(0, raw_waka_yest) if raw_waka_yest is not None else None

    pet_lv = None
    pet_stage = None
    pet_cycle = None
    pet_stage_idx = None
    pet_lines = None
    pet_visits = None
    pet_streak = None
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
        else:
            pet_lines = 0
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
        "pet_level": bignum.to_text(pet_lv) if pet_lv is not None else None,
        "pet_stage": pet_stage,
        "pet_cycle": pet_cycle,
        "pet_stage_idx": pet_stage_idx,
        "pet_lines": pet_lines,
        "pet_visits": pet_visits,
        "pet_streak": pet_streak,
        "waka_today_sec": waka_today_sec,
        "waka_yesterday_sec": waka_yesterday_sec,
    }


def _carry_forward_missing(snapshot, prior, *, carry_waka=True):
    merged = dict(snapshot)
    if not isinstance(prior, dict):
        return merged
    for key in (*_COUNT_KEYS, *_PET_KEYS):
        if merged.get(key) is None and prior.get(key) is not None:
            merged[key] = prior[key]
    if carry_waka and merged.get("waka_today_sec") is None and prior.get("waka_today_sec") is not None:
        merged["waka_today_sec"] = prior["waka_today_sec"]
    return merged


def compute_delta(cur, prev, *, same_day=True, pre_midnight_waka=0):
    """Compute hidden deltas between two snapshots (0 for any unavailable None counter)."""
    cur_grade, prev_grade = cur.get("rank_grade", "?"), prev.get("rank_grade", "?")
    if cur_grade == prev_grade:
        rank_pct_delta = round(float(cur.get("rank_pct") or 0.0) - float(prev.get("rank_pct") or 0.0), 2)
    elif _rank_idx(cur_grade) > _rank_idx(prev_grade):
        rank_pct_delta = round((100.0 - float(prev.get("rank_pct") or 0.0)) + float(cur.get("rank_pct") or 0.0), 2)
    else:
        rank_pct_delta = round(-(float(prev.get("rank_pct") or 0.0) + (100.0 - float(cur.get("rank_pct") or 0.0))), 2)

    pet_lv_delta = (
        0 if cur.get("pet_level") is None or prev.get("pet_level") is None
        else _big_sub(cur.get("pet_level", "0"), prev.get("pet_level", "0"))
    )
    pet_lines_delta = max(0, _opt_diff(cur.get("pet_lines"), prev.get("pet_lines")))
    pet_visits_delta = max(0, _opt_diff(cur.get("pet_visits"), prev.get("pet_visits")))

    waka_cur = _opt_int(cur.get("waka_today_sec"))
    if same_day:
        waka_prev = _opt_int(prev.get("waka_today_sec"))
        if waka_cur is None or waka_prev is None:
            waka_sec_delta = 0
        else:
            waka_sec_delta = max(0, max(0, waka_cur) - max(0, waka_prev))
    else:
        waka_sec_delta = max(0, _safe_int(pre_midnight_waka)) + (max(0, waka_cur) if waka_cur is not None else 0)

    streak_from = _safe_int(prev.get("streak"))
    streak_to = _safe_int(cur.get("streak"))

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
        "streak": streak_to - streak_from,
        "streak_from": streak_from,
        "streak_to": streak_to,
        "pet_level": bignum.to_text(pet_lv_delta),
        "pet_lines": pet_lines_delta,
        "pet_visits": pet_visits_delta,
        "waka_sec": waka_sec_delta,
    }


def is_zero_delta(delta):
    if abs(float(delta.get("rank_pct") or 0.0)) >= 0.05:
        return False
    if delta.get("rank_from") != delta.get("rank_to"):
        return False
    if (bignum.parse(delta.get("pet_level"), allow_zero=True) or 0) > 0:
        return False
    for key in ("commits", "prs", "issues", "reviews", "stars", "followers", "streak", "pet_lines", "pet_visits", "waka_sec"):
        if _safe_int(delta.get(key)) != 0:
            return False
    return True


def detect_milestones(cur, prev, day_totals, existing=()):
    found, seen = [], set(existing or ())

    def add(label):
        if label not in seen:
            seen.add(label)
            found.append(label)

    p_g, c_g = prev.get("rank_grade", "?"), cur.get("rank_grade", "?")
    p_i, c_i = _rank_idx(p_g), _rank_idx(c_g)
    if p_i >= 0 and c_i >= 0 and c_i != p_i:
        add(f"RANK UP {p_g}->{c_g}" if c_i > p_i else f"RANK DROP {p_g}->{c_g}")

    if cur.get("pet_cycle") is not None and prev.get("pet_cycle") is not None and _safe_int(cur.get("pet_cycle"), 1) > _safe_int(prev.get("pet_cycle"), 1):
        add(f"PET CYCLE *{cur['pet_cycle']}")
    elif (
        cur.get("pet_stage_idx") is not None
        and prev.get("pet_stage_idx") is not None
        and _safe_int(cur.get("pet_stage_idx")) > _safe_int(prev.get("pet_stage_idx"))
        and cur.get("pet_stage")
    ):
        add(f"PET EVO {cur['pet_stage']}")

    if _safe_int(cur.get("streak")) > _safe_int(prev.get("longest_streak")) and _safe_int(cur.get("streak")) >= 2:
        add(f"NEW STREAK RECORD {cur['streak']}d")
    elif _safe_int(prev.get("streak")) >= 2 and _safe_int(cur.get("streak")) == 0:
        add(f"STREAK BROKEN {prev['streak']}d->0d")

    prev_h = _safe_int(prev.get("waka_today_sec")) // 3600
    cur_h = _safe_int(cur.get("waka_today_sec")) // 3600
    for h in _WAKA_MILESTONE_HOURS:
        if prev_h < h <= cur_h:
            add(f"CODED {h}h+ TODAY")

    tot_pet_lines = _safe_int(day_totals.get("pet_lines"))
    for step in reversed(_LINE_MILESTONE_STEPS):
        if tot_pet_lines >= step:
            add(f"CODE STORM +{step:,} LINES")
            break

    stars_d = _opt_diff(cur.get("stars"), prev.get("stars"))
    if stars_d > 0:
        add(f"+{stars_d} NEW STAR{'S' if stars_d != 1 else ''}")

    return found


def _slim_snap(snap):
    """Extract a compact public-only snapshot for bounded 24h/7d/30d history storage."""
    if not isinstance(snap, dict):
        return {}
    return {k: snap[k] for k in _HISTORY_KEYS if k in snap}


def load_roast_state(raw=None):
    empty = {
        "date": None,
        "day_start": None,
        "last": None,
        "last_ts": None,
        "last_window_start": None,
        "last_window_delta": None,
        "milestones": [],
        "roast": None,
        "idle": True,
        "history": [],
        "hourly_ring": [],
        "daily_history": {},
    }
    if not raw:
        return empty
    try:
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            return empty
        out = dict(empty)
        for k in ("date", "day_start", "last", "last_ts", "last_window_start", "last_window_delta", "roast", "idle"):
            if k in parsed:
                out[k] = parsed[k]
        for snap_key in ("day_start", "last"):
            if isinstance(out.get(snap_key), dict):
                out[snap_key] = {k: v for k, v in out[snap_key].items() if k != "today_contribs"}
        if isinstance(parsed.get("milestones"), list):
            out["milestones"] = [str(m) for m in parsed["milestones"] if isinstance(m, str) and m.strip()][:12]
        if isinstance(parsed.get("history"), list):
            out["history"] = [str(h) for h in parsed["history"] if isinstance(h, str) and h.strip()][-12:]
        if isinstance(parsed.get("hourly_ring"), list):
            ring = []
            for entry in parsed["hourly_ring"]:
                if isinstance(entry, dict) and isinstance(entry.get("ts"), str) and isinstance(entry.get("snap"), dict):
                    ring.append({"ts": entry["ts"], "snap": _slim_snap(entry["snap"])})
            out["hourly_ring"] = ring[-MAX_HOURLY_RING:]
        if isinstance(parsed.get("daily_history"), dict):
            hist = {}
            for d_key in sorted(k for k in parsed["daily_history"] if isinstance(k, str) and len(k) == 10)[-MAX_DAILY_HISTORY:]:
                val = parsed["daily_history"][d_key]
                if isinstance(val, dict):
                    hist[d_key] = _slim_snap(val)
            out["daily_history"] = hist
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


def _parse_date(raw):
    if not isinstance(raw, str) or len(raw) < 10:
        return None
    try:
        return datetime.strptime(raw[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _compute_horizon_deltas(eff_snap, now_local, hourly_ring, daily_history, day_start):
    """Compute true rolling 24h, 7d (weekly), and 30d (monthly) diffs from bounded local history (0 API calls)."""
    today_date = now_local.date()
    today_str = today_date.isoformat()
    yesterday_str = (today_date - timedelta(days=1)).isoformat()

    # 1. Rolling 24h diff: pick checkpoint closest to 24h ago (preferring 12h..36h old; else oldest checkpoint).
    best_24h = None
    best_24h_err = None
    oldest_ring = None
    for entry in hourly_ring or ():
        dt = _parse_iso(entry.get("ts"))
        snap = entry.get("snap")
        if dt is None or not isinstance(snap, dict):
            continue
        age_sec = (now_local - dt.astimezone(TZ_VN)).total_seconds()
        if age_sec < 30 * 60:
            continue
        if oldest_ring is None or dt < oldest_ring[0]:
            oldest_ring = (dt, age_sec, snap)
        if 12 * 3600 <= age_sec <= 36 * 3600:
            err = abs(age_sec - 24 * 3600)
            if best_24h_err is None or err < best_24h_err:
                best_24h_err = err
                best_24h = (dt, age_sec, snap)
    chosen_24h = best_24h or oldest_ring
    if chosen_24h is not None:
        b_dt, b_age_sec, b_snap = chosen_24h
        b_date_str = b_dt.astimezone(TZ_VN).strftime("%Y-%m-%d")
        pre_waka = 0
        if b_date_str == yesterday_str:
            yest_final = _opt_int(eff_snap.get("waka_yesterday_sec"))
            if yest_final is None and isinstance(daily_history.get(yesterday_str), dict):
                yest_final = _opt_int(daily_history[yesterday_str].get("waka_today_sec"))
            b_waka = _opt_int(b_snap.get("waka_today_sec"))
            if yest_final is not None and b_waka is not None:
                pre_waka = max(0, yest_final - b_waka)
        delta_24h = compute_delta(eff_snap, b_snap, same_day=(b_date_str == today_str), pre_midnight_waka=pre_waka)
        label_24h = "24h" if b_age_sec >= 18 * 3600 else f"{max(1, round(b_age_sec / 3600))}h"
    else:
        delta_24h = compute_delta(eff_snap, day_start or eff_snap, same_day=False)
        delta_24h["waka_sec"] = max(0, _safe_int(eff_snap.get("waka_today_sec")))
        label_24h = "today"

    def _sum_waka_days(num_days):
        cutoff = today_date - timedelta(days=num_days - 1)
        total = max(0, _safe_int(eff_snap.get("waka_today_sec")))
        for d_key, d_snap in (daily_history or {}).items():
            d_obj = _parse_date(d_key)
            if d_obj is not None and cutoff <= d_obj < today_date and isinstance(d_snap, dict):
                total += max(0, _safe_int(d_snap.get("waka_today_sec")))
        return total

    prior_days = []
    for d_key, d_snap in (daily_history or {}).items():
        d_obj = _parse_date(d_key)
        if d_obj is not None and d_obj < today_date and isinstance(d_snap, dict):
            prior_days.append(((today_date - d_obj).days, d_key, d_snap))
    prior_days.sort(key=lambda item: item[0])

    # 2. Weekly (7d) diff: once >= 1 prior day exists, compare against snapshot closest to 7d ago (within 1..10d).
    delta_7d, label_7d = None, None
    week_cands = [item for item in prior_days if 1 <= item[0] <= 10]
    if week_cands:
        span_7, _, snap_7 = min(week_cands, key=lambda item: (abs(item[0] - 7), -item[0]))
        delta_7d = compute_delta(eff_snap, snap_7, same_day=False)
        delta_7d["waka_sec"] = _sum_waka_days(min(7, span_7 + 1))
        label_7d = "7d" if span_7 >= 6 else f"{span_7}d"

    # 3. Monthly (30d) diff: once history spans >= 8 days, compare against snapshot closest to 30d ago.
    delta_30d, label_30d = None, None
    month_cands = [item for item in prior_days if item[0] >= 8]
    if month_cands:
        span_30, _, snap_30 = min(month_cands, key=lambda item: (abs(item[0] - 30), -item[0]))
        delta_30d = compute_delta(eff_snap, snap_30, same_day=False)
        delta_30d["waka_sec"] = _sum_waka_days(min(30, span_30 + 1))
        label_30d = "30d" if span_30 >= 25 else f"{span_30}d"

    return {
        "delta_24h": delta_24h, "label_24h": label_24h,
        "delta_7d": delta_7d, "label_7d": label_7d,
        "delta_30d": delta_30d, "label_30d": label_30d,
    }


def _brief_for_ai(
    date_str, window_label, win_delta, day_delta, milestones, snapshot,
    *, rolled_over=False, has_prior=False, horizons=None,
):
    """Build the secret behind-the-scenes multi-horizon stat briefing (3h / 24h / 7d / 30d) fed to the AI roaster."""
    def fmt_d(d, empty_msg):
        if d is None:
            return empty_msg
        if is_zero_delta(d):
            return empty_msg
        parts = []
        if d.get("rank_from") != d.get("rank_to"):
            parts.append(f"Rank {d['rank_from']}->{d['rank_to']}")
        if abs(float(d.get("rank_pct") or 0.0)) >= 0.05:
            parts.append(f"Rank progress {float(d['rank_pct']):+.1f}%")
        sd = _safe_int(d.get("streak"))
        if sd < 0 and _safe_int(d.get("streak_to")) == 0 and _safe_int(d.get("streak_from")) > 0:
            parts.append(f"GitHub streak BROKEN ({_safe_int(d['streak_from'])}d->0d)")
        elif sd:
            parts.append(f"{sd:+d}d GitHub streak")
        lv = bignum.parse(d.get("pet_level"), allow_zero=True) or 0
        if lv:
            parts.append(f"Pet +{stages.level_number(lv)} lv")
        if _safe_int(d.get("pet_lines")) > 0:
            parts.append(f"+{core.compact_number(_safe_int(d['pet_lines']), threshold=1_000_000)} pet code lines")
        if _safe_int(d.get("pet_visits")) > 0:
            parts.append(f"+{_safe_int(d['pet_visits'])} pet visits")
        for k, lbl in (("commits", "commits"), ("prs", "PRs"), ("issues", "issues"), ("reviews", "reviews"), ("stars", "stars"), ("followers", "followers")):
            v = _safe_int(d.get(k))
            if v:
                parts.append(f"{v:+d} {lbl}")
        if _safe_int(d.get("waka_sec")) > 0:
            parts.append(f"WakaTime +{_fmt_duration(d['waka_sec'])} coding time")
        return ", ".join(parts) or "tiny activity"

    h = horizons or {}
    d24, l24 = h.get("delta_24h"), h.get("label_24h") or "24h"
    d7, l7 = h.get("delta_7d"), h.get("label_7d")
    d30, l30 = h.get("delta_30d"), h.get("label_30d")

    win_empty = "ZERO CHANGES in this ~3h window (0 commits, 0 PRs, 0 issues, 0 reviews, 0 streak changes, 0 pet levels, 0m coding time)"
    day_empty = (
        "new day started at 00:00 (0m WakaTime since midnight; overnight activity is in WINDOW DELTA)"
        if (rolled_over and has_prior)
        else "ZERO CHANGES today so far (0 commits, 0 PRs, 0m coding time)"
    )
    h24_text = (
        f"({l24}) {fmt_d(d24, 'ZERO CHANGES in the last 24h (0 commits, 0 PRs, 0 pet levels, 0m coding time — full AFK day!)')}"
        if d24 is not None else fmt_d(day_delta, day_empty)
    )
    h7_text = (
        f"({l7}) {fmt_d(d7, f'ZERO CHANGES over the last {l7} — total ghost town!')}"
        if d7 is not None else "building 7d history (<2d stored)"
    )
    h30_text = (
        f"({l30}) {fmt_d(d30, f'ZERO CHANGES over the last {l30} — retired from coding!')}"
        if d30 is not None else "building 30d history (<8d stored)"
    )

    return {
        "date": date_str,
        "window": window_label,
        "window_delta": fmt_d(win_delta, win_empty),
        "day_total": fmt_d(day_delta, day_empty),
        "delta_24h": h24_text,
        "delta_7d": h7_text,
        "delta_30d": h30_text,
        "milestones": "; ".join(milestones) if milestones else "none yet",
        "current_state": (
            f"Rank {snapshot.get('rank_grade')} ({snapshot.get('rank_pct', 0):.1f}%), "
            f"Streak {snapshot.get('streak', 0)}d, "
            f"Pet Lv {stages.level_number(bignum.parse(snapshot.get('pet_level'), allow_zero=True) or 0)} ({snapshot.get('pet_stage') or 'Pet'}), "
            f"WakaTime today {_fmt_duration(snapshot.get('waka_today_sec'))}"
        ),
    }


def _fetch_roast(summary_vars, history=(), *, rng=None):
    """Call Groq (85%) / OpenRouter (15%) for one unhinged multilingual coding roast."""
    prof = (aq._CFG or {}).get("stats_roast_prompt")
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
            print(f"::warning::Stats AI roast via {name} ({model}) failed: {type(err).__name__}")
    return None


def update_roast_state(doc, snapshot, now_local, *, fetch_fn=None, rng=None):
    """Compare hidden stats (~3h window + daily reset at 00:00 UTC+7) and generate a fresh coding roast."""
    rng = rng or random
    today_str = now_local.strftime("%Y-%m-%d")
    now_hm = now_local.strftime("%H:%M")
    now_iso = now_local.isoformat(timespec="seconds")

    prev_date = doc.get("date")
    prior_last = doc.get("last") if isinstance(doc.get("last"), dict) else None
    last_dt = _parse_iso(doc.get("last_ts"))
    rolled_over = (prev_date != today_str)
    eff_snap = _carry_forward_missing(snapshot, prior_last, carry_waka=(not rolled_over))

    pre_midnight_waka = 0
    if rolled_over:
        doc["date"] = today_str
        # Start the new day's cumulative baseline at the first post-midnight snapshot so late-evening
        # pre-midnight commits stay in the rollover window delta instead of bleeding into all of today's totals.
        doc["day_start"] = dict(eff_snap)
        doc["milestones"] = []
        prev_for_window = dict(prior_last) if prior_last else dict(eff_snap)
        same_day_prev = False if prior_last else True
        if prior_last:
            yesterday_str = (now_local.date() - timedelta(days=1)).isoformat()
            if prev_date == yesterday_str:
                cur_yest = _opt_int(eff_snap.get("waka_yesterday_sec"))
                prev_today = _opt_int(prior_last.get("waka_today_sec"))
                if cur_yest is not None and prev_today is not None:
                    pre_midnight_waka = max(0, cur_yest - prev_today)
            if last_dt is not None:
                prev_local = last_dt.astimezone(TZ_VN)
                start_hm = prev_local.strftime("%H:%M")
                window_label = f"{prev_local.strftime('%Y-%m-%d %H:%M')} -> {today_str} {now_hm}"
            else:
                start_hm = prev_date or "prev"
                window_label = f"{start_hm} -> {today_str} {now_hm}"
        else:
            start_hm = now_hm
            window_label = f"{now_hm} -> {now_hm}"
    else:
        if not isinstance(doc.get("day_start"), dict):
            doc["day_start"] = dict(prior_last or eff_snap)
        else:
            for k in (*_COUNT_KEYS, *_PET_KEYS):
                if doc["day_start"].get(k) is None and eff_snap.get(k) is not None:
                    doc["day_start"][k] = eff_snap[k]
        prev_for_window = prior_last or doc["day_start"]
        start_hm = last_dt.astimezone(TZ_VN).strftime("%H:%M") if last_dt else now_hm
        window_label = f"{start_hm} -> {now_hm}"
        same_day_prev = True

    hourly_ring = list(doc.get("hourly_ring") or ())
    daily_history = dict(doc.get("daily_history") or {})
    if rolled_over and prior_last and prev_date and len(str(prev_date)) == 10:
        prev_entry = _slim_snap(prior_last)
        yesterday_str = (now_local.date() - timedelta(days=1)).isoformat()
        if prev_date == yesterday_str:
            cur_yest = _opt_int(eff_snap.get("waka_yesterday_sec"))
            if cur_yest is not None:
                prev_entry["waka_today_sec"] = max(_safe_int(prev_entry.get("waka_today_sec")), cur_yest)
        daily_history[prev_date] = prev_entry

    elapsed_sec = (now_local - last_dt.astimezone(TZ_VN)).total_seconds() if last_dt else None
    rapid_rerun = (not rolled_over and elapsed_sec is not None and 0 <= elapsed_sec < MERGE_WINDOW_SECONDS)

    win_delta = compute_delta(eff_snap, prev_for_window, same_day=same_day_prev, pre_midnight_waka=pre_midnight_waka)
    day_delta = compute_delta(eff_snap, doc["day_start"], same_day=False)
    day_delta["waka_sec"] = max(0, _safe_int(eff_snap.get("waka_today_sec")))
    horizons = _compute_horizon_deltas(eff_snap, now_local, hourly_ring, daily_history, doc["day_start"])

    milestone_prev = prev_for_window if same_day_prev else {**prev_for_window, "waka_today_sec": 0}
    new_milestones = detect_milestones(eff_snap, milestone_prev, day_delta, existing=doc.get("milestones"))
    if new_milestones:
        doc["milestones"] = (list(doc.get("milestones") or ()) + new_milestones)[-12:]

    idle_win = is_zero_delta(win_delta)
    # Save free AI quota during extended overnight/AFK stretches: reuse consecutive identical AFK roasts for 5.5h,
    # while ALWAYS generating immediately on any active change, Active->AFK transition, milestone, or new day.
    consecutive_idle_skip = (
        not rolled_over
        and idle_win
        and not new_milestones
        and bool(doc.get("idle"))
        and elapsed_sec is not None
        and 0 <= elapsed_sec < IDLE_COOLDOWN_SECONDS
    )
    reuse = (
        (rapid_rerun or consecutive_idle_skip)
        and not new_milestones
        and idle_win
        and isinstance(doc.get("roast"), list)
        and len(doc["roast"]) == 2
    )
    if not reuse:
        brief = _brief_for_ai(
            today_str, window_label, win_delta, day_delta, doc["milestones"], eff_snap,
            rolled_over=rolled_over, has_prior=(prior_last is not None), horizons=horizons,
        )
        fetcher = fetch_fn or (lambda sv, hist: _fetch_roast(sv, hist, rng=rng))
        got = fetcher(brief, doc.get("history") or ())
        if got and got[0]:
            q, a = str(got[0]), str(got[1])
            doc["roast"] = [q, a]
            doc["history"] = (list(doc.get("history") or ()) + [q])[-12:]
        else:
            fb_pool = IDLE_FALLBACK_ROASTS if idle_win else ACTIVE_FALLBACK_ROASTS
            prev_q = doc["roast"][0] if isinstance(doc.get("roast"), list) and doc["roast"] else ""
            fresh_fb = [c for c in fb_pool if aq.comparable_quote(c[0]) != aq.comparable_quote(prev_q)] or list(fb_pool)
            picked = rng.choice(fresh_fb)
            doc["roast"] = [picked[0], picked[1]]

    # Update bounded rolling 24h ring (~36h max) and 35-day daily closing history (zero unbounded JSON growth).
    ring_item = {"ts": now_iso, "snap": _slim_snap(eff_snap)}
    if rapid_rerun and hourly_ring:
        hourly_ring[-1] = ring_item
    else:
        hourly_ring.append(ring_item)
    doc["hourly_ring"] = hourly_ring[-MAX_HOURLY_RING:]

    daily_history[today_str] = _slim_snap(eff_snap)
    keep_days = sorted(daily_history.keys())[-MAX_DAILY_HISTORY:]
    doc["daily_history"] = {k: daily_history[k] for k in keep_days}

    doc["last"] = eff_snap
    if not reuse:
        doc["last_ts"] = now_iso
        doc["last_window_start"] = start_hm
        doc["last_window_delta"] = win_delta
        doc["idle"] = idle_win
    return doc


def _fmt_display_date(raw):
    """Format ISO `YYYY-MM-DD` as `DD-MM-YYYY` for the IDE card stamp."""
    text = str(raw or "").strip()
    try:
        return datetime.strptime(text[:10], "%Y-%m-%d").strftime("%d-%m-%Y")
    except ValueError:
        return text


def render_roast_svg(doc, output_path=SVG_PATH):
    """Render the coding-IDE AI roast card (`width=640`, sits under ## Quotes — zero raw stat tables)."""
    width = 640
    date_str = str(doc.get("date") or datetime.now(TZ_VN).strftime("%Y-%m-%d"))
    display_date = _fmt_display_date(date_str)
    last_dt = _parse_iso(doc.get("last_ts"))
    hm_str = last_dt.astimezone(TZ_VN).strftime("%H:%M") if last_dt else "00:00"
    idle = bool(doc.get("idle", False))
    roast = doc.get("roast") if isinstance(doc.get("roast"), list) and len(doc["roast"]) >= 2 else IDLE_FALLBACK_ROASTS[0]

    clean_q = aq._safe_slice(aq._strip_quotes(roast[0]) or IDLE_FALLBACK_ROASTS[0][0], 240)
    clean_a = aq._safe_slice(aq._strip_quotes(roast[1]) or IDLE_FALLBACK_ROASTS[0][1], 80)

    segments = aq.tokenize_quote(clean_q)
    plain_title = "".join(val for _, val in segments)
    prose_only = "".join(val for is_code, val in segments if not is_code)
    is_rtl = aq._is_rtl_text(prose_only)
    upright = aq._needs_upright_font(prose_only)
    auth_upright = aq._needs_upright_font(clean_a)
    tall = aq._has_tall_script(plain_title)
    lh = 27 if tall else 25 if (is_rtl or upright) else 23
    lines = aq._wrap_segments(segments, max_chars=62, max_px=550.0)

    chrome_h = 34
    gutter_w = 42
    code_x = 56
    fit_px = 562
    cmd_y = chrome_h + 24
    roast_y0 = cmd_y + 28
    roast_end_y = roast_y0 + (len(lines) - 1) * lh
    auth_y = roast_end_y + 26
    body_bottom = auth_y + 16
    sb_h = 26
    height = body_bottom + sb_h

    # Line numbers in code editor gutter (01 = command, 02.. = roast lines, last = author comment)
    gutter_nums = [f'<text class="ln" x="{gutter_w - 10}" y="{cmd_y}" text-anchor="end">01</text>']
    roast_svg = []
    dir_attrs = ' direction="rtl" unicode-bidi="embed" text-anchor="start"' if is_rtl else ""
    roast_cls = "roast upright" if upright else "roast"
    text_x = width - 22 if is_rtl else code_x
    for idx, line_tokens in enumerate(lines):
        y = roast_y0 + idx * lh
        gutter_nums.append(f'<text class="ln" x="{gutter_w - 10}" y="{y}" text-anchor="end">{idx + 2:02d}</text>')
        spans = []
        for is_code, part in line_tokens:
            if is_code:
                spans.append(f'<tspan class="code">{f"\u2066{escape(part)}\u2069" if is_rtl else escape(part)}</tspan>')
            elif is_rtl and aq._is_kaomoji_token(part):
                spans.append(f"\u2066{escape(part)}\u2069")
            else:
                spans.append(escape(part))
        fit = (f' textLength="{fit_px}" lengthAdjust="spacingAndGlyphs"'
               if aq._est_tokens_px(line_tokens) * (15.0 / 16.0) > fit_px else "")
        roast_svg.append(f'<text x="{text_x}" y="{y}" class="{roast_cls}"{dir_attrs}{fit}>{"".join(spans)}</text>')

    gutter_nums.append(f'<text class="ln" x="{gutter_w - 10}" y="{auth_y}" text-anchor="end">{len(lines) + 2:02d}</text>')

    auth_line = aq._truncate_width(f"// — {clean_a}", 58, max_px=554.0, font_px=12.0)
    auth_rtl = aq._is_rtl_text(clean_a)
    auth_cls = "auth upright" if auth_upright else "auth"
    auth_x = code_x if is_rtl else width - 22
    auth_align = "left" if is_rtl else "right"
    auth_anchor = ("end" if auth_rtl else "start") if auth_align == "left" else ("start" if auth_rtl else "end")
    auth_dir = ' direction="rtl" unicode-bidi="plaintext"' if auth_rtl else ' unicode-bidi="plaintext"'

    mode_dot_cls = "sb-mode-afk" if idle else "sb-mode-ok"
    mode_lbl = "AFK DETECTOR" if idle else "LIVE CODE ROAST"
    total_lines = len(lines) + 2

    elements = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img">',
        f'<title>Code Stats Roast ({escape(display_date)} {escape(hm_str)}) — {escape(plain_title)} — {escape(clean_a)}</title>',
        f'<defs><clipPath id="rs-clip"><rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="10"/></clipPath></defs>',
        f'<style>{_ROAST_CARD_STYLE}</style>',
        f'<rect class="card" x="0.75" y="0.75" width="{width - 1.5}" height="{height - 1.5}" rx="10"/>',
        '<g clip-path="url(#rs-clip)">',
        # Editor titlebar & tab
        f'<rect class="chrome" x="1" y="1" width="{width - 2}" height="{chrome_h}"/>',
        f'<rect class="gutter" x="1" y="{chrome_h}" width="{gutter_w - 1}" height="{body_bottom - chrome_h}"/>',
        f'<rect class="status-bar" x="1" y="{body_bottom}" width="{width - 2}" height="{sb_h}"/>',
        '</g>',
        f'<line class="rule" x1="1" y1="{chrome_h}" x2="{width - 1}" y2="{chrome_h}"/>',
        f'<line class="rule" x1="{gutter_w}" y1="{chrome_h}" x2="{gutter_w}" y2="{body_bottom}"/>',
        f'<line class="rule" x1="1" y1="{body_bottom}" x2="{width - 1}" y2="{body_bottom}"/>',
        # macOS/IDE window dots
        '<circle class="dot-r" cx="18" cy="17.5" r="4.2"/>',
        '<circle class="dot-y" cx="32" cy="17.5" r="4.2"/>',
        '<circle class="dot-g" cx="46" cy="17.5" r="4.2"/>',
        # Active file tab (`roast.log`) overlapping top chrome rule cleanly with IDE top accent bar
        '<path class="tab-active" d="M64 34 V11 Q64 6 69 6 H172 Q177 6 177 11 V34"/>',
        '<rect class="tab-accent" x="68" y="6" width="105" height="2" rx="1"/>',
        '<rect class="tab-cover" x="65" y="33" width="111" height="3"/>',
        '<g transform="translate(75 15)">'
        '<path class="tab-icon" d="M1 2.2 L6.2 6 L1 9.8 L2.1 11 L8.5 6 L2.1 1 Z M7.5 9.5 H12.5 V11 H7.5 Z"/>'
        '</g>',
        '<text class="tab-name" x="93" y="24.5">roast.log</text>',
        '<text class="branch" x="190" y="23">git:main</text>',
        f'<text class="stamp" x="{width - 16}" y="23" text-anchor="end">{escape(display_date)} {escape(hm_str)}</text>',
        # Code gutter line numbers + syntax-highlighted command line + font-metric-safe blinking cursor
        *gutter_nums,
        f'<text x="{code_x}" y="{cmd_y}">'
        '<tspan class="cmd-prompt">$ </tspan>'
        '<tspan class="cmd-kw">git review</tspan>'
        '<tspan class="cmd-flag"> --roast </tspan>'
        '<tspan class="cmd-arg">@wikiepeidia</tspan>'
        '<tspan class="cursor" dx="3">&#x258C;</tspan>'
        '</text>',
        *roast_svg,
        f'<text x="{auth_x}" y="{auth_y}" class="{auth_cls}" text-anchor="{auth_anchor}"{auth_dir}>{escape(auth_line)}</text>',
        # Bottom IDE statusbar
        f'<circle class="{mode_dot_cls}" cx="18" cy="{body_bottom + 13}" r="3.5"/>',
        f'<text class="sb-txt" x="28" y="{body_bottom + 16.5}">{escape(mode_lbl)}</text>',
        f'<text class="sb-hint" x="{width - 16}" y="{body_bottom + 16.5}" text-anchor="end">Ln {total_lines} · UTF-8 · LF</text>',
        "</svg>",
    ]
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(elements) + "\n", encoding="utf8")
    return output_path


def _git_read_branch_file(branch, rel_path):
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
    prev_state_raw=None,
    now_local=None,
    fetch_fn=None,
    svg_path=None,
    json_path=None,
):
    """Fetch hidden prior state & pet.json via git (0 API calls), compute deltas, generate roast, render SVG."""
    svg_out = SVG_PATH if svg_path is None else Path(svg_path)
    json_out = JSON_PATH if json_path is None else Path(json_path)
    if pet_state is None:
        raw_pet = _git_read_branch_file("pet-output", "images/pet.json")
        if raw_pet:
            try:
                pet_state = json.loads(raw_pet)
            except ValueError:
                pet_state = None
    if prev_state_raw is None:
        prev_state_raw = _git_read_branch_file("metrics-output", JSON_PATH.as_posix())

    doc = load_roast_state(prev_state_raw)
    now_dt = now_local or datetime.now(TZ_VN)
    snap = build_snapshot(rank, counts, history, today, waka=waka, pet_state=pet_state, streak_info=streak_info)
    update_roast_state(doc, snap, now_dt, fetch_fn=fetch_fn)
    render_roast_svg(doc, output_path=svg_out)
    json_out.parent.mkdir(parents=True, exist_ok=True)
    json_out.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    return doc


def main(argv=None, snapshot_path=Path("images/.metrics-snapshot.json")):
    if argv is None:
        argv = sys.argv[1:]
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
        },
        now_local=now_local,
    )
    try:
        snap_path.unlink()
    except OSError:
        pass
    print(f"::notice::Stats AI roast updated ({doc.get('date')}, idle={doc.get('idle')}, {len(doc.get('milestones') or ())} milestone(s)).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
