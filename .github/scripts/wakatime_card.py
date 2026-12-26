"""CI-only WakaTime API fetching and SVG card rendering (not shipped to the browser preview)."""

import json
import math
import os
import sys
from collections import Counter, defaultdict
from contextvars import ContextVar
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, localcontext
from functools import wraps
from urllib.error import HTTPError, URLError
from urllib.request import Request


class _Proxy:
    def __init__(self, mapping):
        self._m = mapping

    def __getattr__(self, name):
        return self._m[name]


_CURRENT = ContextVar("_wakatime_card_pa", default=None)


def _pa():
    ns = _CURRENT.get()
    if ns is not None:
        return ns
    mod = sys.modules.get("profile_activity")
    if mod is not None:
        return mod
    import profile_activity
    return profile_activity


def _bind_fn(fn, proxy):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        token = _CURRENT.set(proxy)
        try:
            return fn(*args, **kwargs)
        finally:
            _CURRENT.reset(token)
    return wrapped


def bind_exports(namespace, names):
    proxy = _Proxy(namespace)
    g = globals()
    for name in names:
        val = g[name]
        namespace[name] = _bind_fn(val, proxy) if callable(val) else val


def waka_data(endpoint, token):
    pa = _pa()
    request = Request(f"https://wakatime.com/api/v1/users/current/{endpoint}",
                      headers={"Authorization": f"Bearer {token}"})
    with pa.urlopen(request, timeout=15) as response:
        return json.load(response)["data"]


def duration(seconds):
    pa = _pa()
    val = pa._finite_number(seconds, 0)
    total = max(0, int(val))
    minutes = total // 60
    if minutes >= 60:
        hours = minutes // 60
        if hours >= 1_000_000_000:
            return f"{pa.compact_number(hours, threshold=1_000_000_000)} hrs"
        return f"{hours:,}h {minutes % 60}m"
    return f"{minutes} min" if minutes else f"{total} sec"


def waka_optional(endpoint, token, default, status=None):
    pa = _pa()
    name = endpoint.split("?")[0]
    try:
        result = pa.waka_data(endpoint, token)
    except HTTPError as error:
        if status is not None and error.code in (401, 403):
            status["auth_error"] = error.code
        hint = " — token may be expired" if error.code in (401, 403) else ""
        print(f"::warning::WakaTime {name} unavailable (HTTP {error.code}{hint}).")
        return default
    except (URLError, TimeoutError, ValueError, KeyError, TypeError) as error:
        print(f"::warning::WakaTime {name} unavailable ({type(error).__name__}).")
        return default
    if not isinstance(result, type(default)):
        print(f"::warning::WakaTime {name} returned unexpected payload type ({type(result).__name__}).")
        return default
    return result


def cached_tokens(totals):
    if totals.get("ai_cached_input_tokens") is not None:
        return totals["ai_cached_input_tokens"]
    models = totals.get("ai_model_breakdown")
    if models and all(model.get("cached_input_tokens") is not None for model in models):
        return sum(model["cached_input_tokens"] for model in models)
    return None


def summary_stats(days):
    """Combine daily totals and weight chart percentages by tracked seconds."""
    pa = _pa()
    stats = {}
    models = Counter()
    sections = defaultdict(Counter)
    active = []
    cache_reported = False
    cache_complete = True
    cache_total = 0
    for day in days:
        totals = day["grand_total"]
        seconds = pa._finite_number(totals.get("total_seconds"), 0)
        if seconds > 0:
            active.append((seconds, day["range"]["date"]))
        for key in ("ai_additions", "ai_deletions", "human_additions", "human_deletions",
                    "ai_sessions", "ai_prompt_events_total", "ai_input_tokens",
                    "ai_output_tokens", "ai_model_total_cost"):
            if totals.get(key) is not None:
                stats[key] = stats.get(key, 0) + totals[key]
        cached = cached_tokens(totals)
        if cached is not None:
            cache_reported = True
            cache_total += cached
        elif totals.get("ai_input_tokens") or totals.get("ai_sessions") or totals.get("ai_model_breakdown"):
            cache_complete = False
        models.update(totals.get("ai_model_line_changes") or {})
        for section in ("languages", "editors", "projects", "categories", "operating_systems"):
            for row in day.get(section) or []:
                sections[section][row["name"]] += row["total_seconds"]
    if cache_reported and cache_complete:
        stats["ai_cached_input_tokens"] = cache_total
    stats["ai_model_line_changes"] = models
    for key, counts in sections.items():
        total = sum(counts.values())
        if total:
            stats[key] = [{"name": name, "percent": seconds * 100 / total}
                          for name, seconds in counts.most_common()]
    if active:
        seconds, date_str = max(active)
        stats["best_day"] = {"date": date_str, "text": duration(seconds), "total_seconds": seconds}
    return stats


# Dynamic banner & activity-heatmap themes driven by live WakaTime coding pace (today vs 6-day active average).
WAKA_THEMES = {
    "standby": {
        "gradient": ("#0b1926", "#16384c"),
        "levels": ("#1e4b66", "#0284c7", "#38bdf8", "#bae6fd"),
        "tick_light": "#0369a1", "tick_dark": "#38bdf8",
        "orb_light": "#0ea5e9", "orb_dark": "#38bdf8",
        "border_light": "#c8dae6", "border_dark": "#1f3445",
    },
    "flow": {
        "gradient": ("#06261f", "#0f5c4d"),
        "levels": ("#0f6e56", "#10b981", "#34d399", "#a7f3d0"),
        "tick_light": "#0f766e", "tick_dark": "#2dd4bf",
        "orb_light": "#14b8a6", "orb_dark": "#2dd4bf",
        "border_light": "#c4ddd7", "border_dark": "#1e3a36",
    },
    "zone": {
        "gradient": ("#042f2e", "#0e7490"),
        "levels": ("#0e7490", "#06b6d4", "#2dd4bf", "#ccfbf1"),
        "tick_light": "#0e7490", "tick_dark": "#22d3ee",
        "orb_light": "#06b6d4", "orb_dark": "#22d3ee",
        "border_light": "#bfe0e5", "border_dark": "#1c3b44",
    },
    "fire": {
        "gradient": ("#2a0e18", "#9a3412"),
        "levels": ("#9a3412", "#ea580c", "#fb923c", "#fde047"),
        "tick_light": "#c2410c", "tick_dark": "#fb923c",
        "orb_light": "#f97316", "orb_dark": "#fb923c",
        "border_light": "#e6cfc4", "border_dark": "#45241c",
    },
    "overload": {
        "gradient": ("#1e0a3c", "#86198f"),
        "levels": ("#7e22ce", "#c026d3", "#f472b6", "#fde047"),
        "tick_light": "#9333ea", "tick_dark": "#e879f9",
        "orb_light": "#c026d3", "orb_dark": "#e879f9",
        "border_light": "#dcc8e8", "border_dark": "#3d224d",
    },
}


WAKA_MIN_SCALE_SECONDS = 14_400.0  # 4h floor so brief 5m sessions never saturate the hottest square
WAKA_MAX_DAY_SECONDS = 86_400.0    # 24h physical day cap so multi-IDE glitches / huge outliers can't crush normal days


def _clean_waka_seconds(value, *, cap_day=False):
    """Sanitize a WakaTime daily seconds value into a finite non-negative float (never overflows on 10^400/Decimal)."""
    pa = _pa()
    finite = pa._finite_number(value, None)
    if finite is None or finite <= 0:
        return 0.0
    if isinstance(finite, Decimal):
        if finite >= Decimal(str(WAKA_MAX_DAY_SECONDS)) and cap_day:
            return WAKA_MAX_DAY_SECONDS
        try:
            val = float(finite)
        except OverflowError:
            return WAKA_MAX_DAY_SECONDS if cap_day else 1e300
        return min(val, WAKA_MAX_DAY_SECONDS) if cap_day else (val if math.isfinite(val) else 1e300)
    if isinstance(finite, int):
        if cap_day and finite >= WAKA_MAX_DAY_SECONDS:
            return WAKA_MAX_DAY_SECONDS
        try:
            val = float(finite)
        except OverflowError:
            return WAKA_MAX_DAY_SECONDS if cap_day else 1e300
        return min(val, WAKA_MAX_DAY_SECONDS) if cap_day else val
    val = float(finite)
    if not math.isfinite(val) or val <= 0:
        return 0.0
    return min(val, WAKA_MAX_DAY_SECONDS) if cap_day else val


def waka_activity_scale(daily_values):
    """Compute the outlier-resistant reference cap (in seconds) for WakaTime heatmap intensity scaling.
    - Uses P90 across active days (each capped at 24h) when >= 5 active days exist, so a single 24h marathon
      or corrupted WakaTime double-count never crushes normal 3h-8h days into dim squares.
    - Uses the true peak when < 5 active days exist (e.g. today 3h, tomorrow 8h -> scales straight to 8h).
    - Enforces a 4h minimum floor so tiny 10m sessions stay honest low-intensity squares."""
    active = sorted(v for raw in (daily_values or ()) for v in (_clean_waka_seconds(raw, cap_day=True),) if v > 0)
    if not active:
        return WAKA_MIN_SCALE_SECONDS
    ref = active[int(0.9 * (len(active) - 1))] if len(active) >= 5 else active[-1]
    return max(ref, WAKA_MIN_SCALE_SECONDS)


def waka_activity_level(seconds, scale_cap):
    """Map one day's WakaTime coding seconds to heatmap level 0 (empty) or 1..4 (dimmest..hottest)."""
    secs = _clean_waka_seconds(seconds, cap_day=True)
    if secs <= 0:
        return 0
    cap = max(_clean_waka_seconds(scale_cap, cap_day=True), WAKA_MIN_SCALE_SECONDS)
    ratio = min(secs, cap) / cap
    return 1 + min(3, int(4 * ratio))


def waka_theme_for(days, today=None):
    """Select the dynamic WakaTime banner/heatmap theme from today's coding pace vs the prior 6 active days."""
    if not days or today is None:
        return WAKA_THEMES["flow"] if days else WAKA_THEMES["standby"]
    by_date = {}
    for day in days:
        if not isinstance(day, dict) or not isinstance(day.get("grand_total"), dict):
            continue
        d_str = (day.get("range") or {}).get("date")
        if not d_str:
            continue
        cleaned = _clean_waka_seconds(day["grand_total"].get("total_seconds"), cap_day=True)
        if cleaned > 0:
            by_date[str(d_str)[:10]] = cleaned
    sec = by_date.get(today.isoformat(), 0.0)
    if sec <= 0:
        return WAKA_THEMES["standby"]
    prior = [by_date.get((today - timedelta(days=i)).isoformat(), 0.0) for i in range(1, 7)]
    active = [v for v in prior if v > 0]
    if not active:
        return WAKA_THEMES["flow"]
    avg = sum(active) / len(active)
    pct = 200 if sec >= 2 * avg else round(100 * sec / avg)
    if pct >= 200:
        return WAKA_THEMES["overload"]
    if pct >= 150:
        return WAKA_THEMES["fire"]
    if pct >= 100:
        return WAKA_THEMES["zone"]
    if pct >= 50:
        return WAKA_THEMES["flow"]
    return WAKA_THEMES["standby"]


def waka_style(theme):
    return (
        "<style>"
        f".surface {{ fill: #f7faf9; stroke: {theme['border_light']}; stroke-width: 1 }} "
        ".track { fill: #dce4e8 } .gauge { stroke: #dce4e8 } "
        f".waka-tick {{ fill: {theme['tick_light']} }} "
        f".waka-orb {{ stop-color: {theme['orb_light']}; stop-opacity: .10 }} "
        ".waka-today { animation: waka-breathe 2.6s ease-in-out infinite } "
        "@keyframes waka-breathe { 50% { opacity: .62 } } "
        "@media (prefers-reduced-motion: reduce) { .waka-today { animation: none } } "
        "@media (prefers-color-scheme: dark) { "
        f".surface {{ fill: #0d1318; stroke: {theme['border_dark']} }} "
        ".track { fill: #1f2d38 } .gauge { stroke: #1f2d38 } "
        f".waka-tick {{ fill: {theme['tick_dark']} }} "
        f".waka-orb {{ stop-color: {theme['orb_dark']}; stop-opacity: .16 }} "
        "}</style>"
    )


def waka_activity_graph(daily_seconds, today, theme, weeks=50):
    """Draw a full-width miniature GitHub-contribution-graph heatmap across the banner strictly from WakaTime daily
    coding hours (never GitHub contributions), fading smoothly from faint behind the left title to bright on the right."""
    levels = theme["levels"]
    today_row = (today.weekday() + 1) % 7
    grid_start = today - timedelta(days=(weeks - 1) * 7 + today_row)
    cleaned = {}
    for col in range(weeks):
        for row in range(7):
            day = grid_start + timedelta(days=col * 7 + row)
            if day > today:
                continue
            cleaned[day] = _clean_waka_seconds((daily_seconds or {}).get(day.isoformat()), cap_day=True)
    if not any(v > 0 for v in cleaned.values()):
        return ""
    scale_cap = waka_activity_scale(cleaned.values())
    x0, y0, size, step = 16.0, 12.5, 7.0, 9.0
    cells = ['<g class="fx" aria-hidden="true">']
    span = max(weeks - 1, 1)
    for col in range(weeks):
        x = x0 + col * step
        t = col / span
        # Smooth ease-in ramp: faint atmospheric mosaic behind the left WakaTime text -> vivid full brightness on the right.
        col_alpha = 0.09 + 0.91 * (t ** 1.75)
        g_open = f'<g opacity="{col_alpha:.2f}">' if col < span else "<g>"
        cells.append(g_open)
        for row in range(7):
            day = grid_start + timedelta(days=col * 7 + row)
            if day > today:
                continue
            y = y0 + row * step
            lvl = waka_activity_level(cleaned.get(day, 0.0), scale_cap)
            is_today = day == today
            if lvl > 0:
                fill = levels[lvl - 1]
                cls = ' class="waka-today"' if is_today else ""
                cells.append(f'<rect{cls} x="{x:.1f}" y="{y:.1f}" width="{size:.0f}" height="{size:.0f}" '
                             f'rx="1.8" fill="{fill}"/>')
            else:
                cells.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{size:.0f}" height="{size:.0f}" '
                             f'rx="1.8" fill="#fff" opacity="0.13"/>')
            if is_today:
                cells.append(f'<rect x="{x - 1:.1f}" y="{y - 1:.1f}" width="{size + 2:.0f}" height="{size + 2:.0f}" '
                             f'rx="2.4" fill="none" stroke="#fff" stroke-opacity=".88" stroke-width="1.2"/>')
        cells.append("</g>")
    cells.append("</g>")
    return "".join(cells)


def waka_banner(caption, value, daily_seconds=None, today=None, theme=None):
    """Dynamic WakaTime header: pace-reactive gradient + full-width fading WakaTime coding contribution graph."""
    pa = _pa()
    active_theme = theme or WAKA_THEMES["standby"]
    text = str(value)
    graph = waka_activity_graph(daily_seconds, today, active_theme) if today is not None and daily_seconds else ""
    has_graph = bool(graph)
    graph_svg = [graph] if has_graph else []
    scrim_defs = (
        '<linearGradient id="waka-scrim" x1="0" y1="0" x2="1" y2="0">'
        f'<stop offset="0" stop-color="{active_theme["gradient"][0]}" stop-opacity=".42"/>'
        f'<stop offset=".48" stop-color="{active_theme["gradient"][0]}" stop-opacity=".16"/>'
        f'<stop offset=".75" stop-color="{active_theme["gradient"][0]}" stop-opacity="0"/>'
        '</linearGradient>'
    ) if has_graph else ""
    scrim_rect = ['<rect class="fx" width="480" height="86" rx="14" fill="url(#waka-scrim)" aria-hidden="true"/>'] if has_graph else []
    hero_max = 310 if has_graph else 444
    return [
        waka_style(active_theme),
        '<defs><radialGradient id="waka-ambient" cx="85%" cy="10%" r="65%">'
        f'<stop offset="0" class="waka-orb"/><stop offset="1" stop-color="{active_theme["orb_light"]}" stop-opacity="0"/>'
        f'</radialGradient>{scrim_defs}</defs>',
        '<rect class="fx" x="1" y="86" width="478" height="44" fill="url(#waka-ambient)" aria-hidden="true"/>',
        '<rect width="480" height="86" rx="14" fill="url(#ink)"/>',
        *graph_svg,
        *scrim_rect,
        pa.label(18, 28, caption, "kicker"),
        pa.label(18, 64, text, "hero", max_width=pa._fit_width(text, 28, hero_max)),
    ]


def render_wakatime(public_repos=frozenset()):
    pa = _pa()
    title = "WakaTime · all time"
    theme = WAKA_THEMES["standby"]
    body = waka_banner("WAKATIME", "All-time coding", theme=theme)
    token = (os.environ.get("WAKATIME_TOKEN") or "").strip()
    y = 118
    if not token:
        body.append(pa.label(16, y, "Waiting for WakaTime access.", "meta"))
    else:
        api_status = {}
        lifetime = waka_optional("all_time_since_today", token, {}, api_status)
        stats = waka_optional("stats/all_time", token, {}, api_status)
        now = datetime.now(timezone(timedelta(hours=7)))
        today = now.date()
        start = today - timedelta(days=6)
        days = waka_optional(f"summaries?start={start}&end={today}&timezone=Asia%2FHo_Chi_Minh", token, [], api_status)
        days = [day for day in days if isinstance(day, dict) and isinstance(day.get("grand_total"), dict)]
        observed = sum((day["grand_total"].get("total_seconds") or 0) for day in days)
        # Archive everything in Neon (when DATABASE_URL is set); a half-calculated all-time falls back to the last good one.
        # If WakaTime explicitly denied the token (401/403) and returned no live data, do not republish archived daily activity.
        live_auth_denied = bool(api_status.get("auth_error")) and not days and not lifetime and not stats
        daily_seconds = {}
        if pa.wakatime_archive is not None and not live_auth_denied:
            lifetime, stats = pa.wakatime_archive.remember(lifetime, stats, days, observed)
            archive_history(token, today)
            recent_fn = getattr(pa.wakatime_archive, "recent_totals", None)
            if callable(recent_fn):
                daily_seconds.update(recent_fn(355, today) or {})
        for day in days:
            d_str = (day.get("range") or {}).get("date")
            raw_sec = pa._finite_number(day["grand_total"].get("total_seconds"), None)
            if d_str and raw_sec is not None and raw_sec >= 0:
                daily_seconds[str(d_str)[:10]] = _clean_waka_seconds(raw_sec, cap_day=True)
        theme = waka_theme_for(days, today)
        aggregate = stats.get("total_seconds_including_other_language") or stats.get("total_seconds") or 0
        lifetime_seconds = max(lifetime.get("total_seconds") or 0, aggregate)
        # WakaTime recalculates all-time stats in the background; log its state so a drop can be explained.
        print(f"::notice::WakaTime all-time: since_today {duration(lifetime.get('total_seconds') or 0)} "
              f"(up to date: {lifetime.get('is_up_to_date')}), stats {duration(aggregate)} "
              f"(status: {stats.get('status')}, up to date: {stats.get('is_up_to_date')}, "
              f"calculated: {stats.get('percent_calculated')}%, range: {stats.get('range')}), "
              f"last 7 days {duration(observed)}")
        if lifetime_seconds or observed:
            lagging = observed > lifetime_seconds
            caption = " or more tracked" if lagging else " tracked"
            body = waka_banner("WAKATIME  ·  ALL TIME", duration(max(lifetime_seconds, observed)) + caption,
                               daily_seconds=daily_seconds, today=today, theme=theme)
        else:
            body = waka_banner("WAKATIME", "All-time coding", daily_seconds=daily_seconds, today=today, theme=theme)
        recent_tokens = None
        if observed and (aggregate < observed or not stats.get("languages")):
            stats = summary_stats(days)
        elif aggregate:
            # Today's summary can beat a record before WakaTime refreshes its lifetime cache.
            recent = summary_stats(days)
            recent_best = recent.get("best_day")
            if cached_tokens(stats) is None and cached_tokens(recent) is not None:
                recent_tokens = recent
            cached_best = stats.get("best_day") or {}
            # A cached best day without a finite total is no record, so any recorded recent day replaces it.
            if recent_best and recent_best["total_seconds"] > pa._finite_number(cached_best.get("total_seconds")):
                stats["best_day"] = recent_best
        else:
            stats = {}
            if not lifetime_seconds:  # the banner already shows tracked time otherwise
                message = ("WakaTime access expired or unauthorized."
                           if api_status.get("auth_error") else "Waiting for recorded coding activity.")
                body.append(pa.label(16, y, message, "meta"))
                y += 24
        y = waka_today_gauge(body, y, days, today, now)
        y = waka_breakdown(body, y, stats, recent_tokens, public_repos)
    pa.save("metrics-wakatime.svg", title, body, y+20, theme["gradient"])


def archive_history(token, today):
    """Copy older days into the archive while the API still returns them, a few months per run."""
    pa = _pa()
    if pa.wakatime_archive is None:
        return
    for start, end in pa.wakatime_archive.missing_ranges(today - timedelta(days=365), today - timedelta(days=7)):
        days = waka_optional(f"summaries?start={start}&end={end}&timezone=Asia%2FHo_Chi_Minh", token, [])
        pa.wakatime_archive.store_days([day for day in days if isinstance(day, dict)], start, end)


def public_projects(projects, public_repos):
    """Name up to five projects that match a public repo; private repos and local folders stay anonymous."""
    shown = [row for row in projects if str(row["name"]).casefold() in public_repos][:5]
    other = sum(row["percent"] for row in projects) - sum(row["percent"] for row in shown)
    return shown + ([{"name": "Other projects", "percent": other}] if other >= 1 else [])


def spend_vnd(usd):
    pa = _pa()
    if isinstance(usd, float) and not math.isfinite(usd):
        return "0 VND"
    if isinstance(usd, Decimal):
        if not usd.is_finite() or usd.is_zero():
            return "0 VND"
    elif usd == 0:
        return "0 VND"
    for base in ("https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest",
                 "https://latest.currency-api.pages.dev"):
        try:
            with pa.urlopen(f"{base}/v1/currencies/usd.min.json", timeout=8) as response:
                rate = json.load(response)["usd"]["vnd"]
            if rate > 0:
                with localcontext() as ctx:
                    usd_dec = (usd if isinstance(usd, Decimal)
                               else (Decimal(usd) if isinstance(usd, int) else Decimal(str(usd))))
                    exp_need = abs(usd_dec.adjusted()) + 100
                    if exp_need > ctx.Emax:
                        ctx.Emax = exp_need
                        ctx.Emin = -exp_need
                    vnd = usd_dec * Decimal(str(rate))
                return f"{pa.compact_number(vnd, threshold=1_000_000_000_000)} VND"
        except (URLError, TimeoutError, KeyError, ValueError, TypeError, InvalidOperation, ArithmeticError):
            continue
    print("::warning::USD/VND rate unavailable.")
    return "Unavailable"


def waka_today_gauge(body, y, days, today, as_of=None):
    """Mirror the WakaTime dashboard's Today widget for the last 7 days."""
    pa = _pa()
    seconds_by_date = {day.get("range", {}).get("date"): pa._finite_number(day["grand_total"].get("total_seconds"), None)
                       for day in days}
    seconds = seconds_by_date.get(today.isoformat())
    if seconds is None:
        return y
    prior = [seconds_by_date.get((today - timedelta(days=i)).isoformat()) for i in range(1, 7)]
    active = [value for value in prior if value is not None and value > 0]
    # GitHub's cron scheduler can skip runs, so show both date and time of the snapshot.
    caption = f"{as_of:%d/%m/%Y}  ·  as of {as_of:%H:%M}" if as_of else "Today so far"
    dur_text = duration(seconds)
    body.extend([pa.label(18, y+4, caption, "meta"),
                 pa.label(17, y+39, dur_text, "score", max_width=pa._fit_width(dur_text, 32, 258))])
    if not active:  # nothing to compare with yet, so no dial
        return y + 60
    # Same numbers as the dashboard: the percentage compares today with the prior active days,
    # while "Daily average" also counts today when it has activity.
    ratio = seconds / (sum(active) / len(active))
    percent = round(100 * ratio)
    delta = percent - 100
    pct_str = str(percent) if percent < 1_000_000 else pa.compact_number(percent, threshold=1_000_000)
    delta_str = str(abs(delta)) if abs(delta) < 1_000_000 else pa.compact_number(abs(delta), threshold=1_000_000)
    change = (f"{'↑' if delta > 0 else '↓'} {delta_str}% {'increase' if delta > 0 else 'decrease'}"
              if delta else "At your daily average")
    week = active + ([seconds] if seconds > 0 else [])
    # The dial reads the same percentage: 0-200% of the daily average, 100% straight up, green from 100%
    # (beating the average is good) and red from 150% (the redline).
    # The needle and the text are red until the average is reached, then green, blue from 150% and a rainbow from 200%.
    # Past 200% the needle stays pinned and the text says so.
    status = f"OVERLOAD  ·  {pct_str}% of average" if ratio > 2 else f"{pct_str}% of your daily average"
    colour = (pa.rainbow("heat", 360, y+58, 412, y+58) if percent >= 200
              else pa.themed("heat", *max(pace for pace in pa.PACE if pace[0] <= percent)[1:]))
    body.extend([colour,
                 *pa.dial(360, y+58, min(ratio, 2) / 2, {step: step * 5 for step in range(0, 41, 10)},
                          ((20, pa.ABOVE_AVERAGE), (30, pa.REDLINE)), needle="heat-line"),
                 pa.label(360, y+84, status, "comparison heat", "middle", max_width=pa._fit_width(status, 15, 216)),
                 pa.label(18, y+66, change, "comparison heat", max_width=pa._fit_width(change, 15, 212)),
                 pa.label(18, y+88, f"Daily average {duration(sum(week) / len(week))}", "meta")])
    return y + 112


def waka_breakdown(body, y, stats, recent_tokens=None, public_repos=frozenset()):
    pa = _pa()
    metrics = []
    best = stats.get("best_day") or {}
    if best.get("date"):
        try:
            best_date = date.fromisoformat(str(best["date"])[:10])
        except ValueError:
            best_date = None
        if best_date:
            metrics.append(("Best day", f"{best_date:%d/%m/%Y}", best.get("text")))
    # The daily average lives in the today panel, as on the WakaTime dashboard.
    # Spend sits beside Best day so both two-line tiles share a row.
    for key, caption in (("ai_model_total_cost", "Estimated AI spend"), ("ai_sessions", "AI sessions"),
                         ("ai_prompt_events_total", "AI prompts")):
        value = stats.get(key)
        if value is None:
            continue
        if key == "ai_model_total_cost":
            # WakaTime reports USD; the VND line uses the day's live rate.
            # Whole dollars, rounding .5 up (Python's round() would send 2.5 to 2).
            if (isinstance(value, int) or (isinstance(value, float) and math.isfinite(value))) and abs(value) < 100_000_000_000:
                usd_display = f"${math.floor(value + 0.5):,}"
            else:
                usd_display = f"${pa.compact_number(value)}"
            metrics.append((caption, pa.spend_vnd(value), usd_display))
        else:
            metrics.append((caption, pa.compact_number(value) if isinstance(value, (int, float, Decimal)) else value, None))
    tokens = recent_tokens if recent_tokens is not None else stats
    parts = (tokens.get("ai_input_tokens"), cached_tokens(tokens), tokens.get("ai_output_tokens"))
    suffix = " · 7 days" if recent_tokens is not None else ""
    if all(value is not None for value in parts):
        metrics.append(("Total tokens" + suffix, pa.compact_number(pa._safe_sum(parts)), None))
    output_tokens = tokens.get("ai_output_tokens")
    if output_tokens is not None:
        metrics.append(("Output tokens" + suffix, pa.compact_number(output_tokens), None))
    for index in range(0, len(metrics), 2):
        row = metrics[index:index+2]
        height = 54 if any(detail for _, _, detail in row) else 35
        for col, (caption, value, detail) in enumerate(row):
            x = 18 + col * 226
            val_text = str(value)
            val_class = "name number" + (" xtight" if len(val_text) > 26 else (" tight" if len(val_text) > 19 else ""))
            val_px = 11.5 if "xtight" in val_class else (13.5 if "tight" in val_class else 17.0)
            body.extend([f'<rect class="waka-tick" x="{x}" y="{y-12}" width="3" height="{height}" rx="1.5"/>',
                         pa.label(x+12, y, caption, "meta"),
                         pa.label(x+12, y+23, val_text, val_class, max_width=pa._fit_width(val_text, val_px, 208))])
            if detail:
                detail_text = str(detail)
                detail_class = "meta xtight" if len(detail_text) > 28 else "meta"
                detail_px = 11.5 if "xtight" in detail_class else 14.0
                body.append(pa.label(x+12, y+42, detail_text, detail_class,
                                     max_width=pa._fit_width(detail_text, detail_px, 208)))
        y += height + 22

    sections = []
    if all(stats.get(k) is not None for k in ("ai_additions","ai_deletions","human_additions","human_deletions")):
        changes = {"AI": pa._safe_sum((stats["ai_additions"], stats["ai_deletions"])),
                   "Human": pa._safe_sum((stats["human_additions"], stats["human_deletions"]))}
        sections.append(("Line changes", changes))
    sections.append(("AI model line changes", stats.get("ai_model_line_changes") or {}))
    for heading, values in sections:
        if not values:
            continue
        with localcontext() as ctx:
            max_exp = max((abs(v.adjusted()) for v in values.values() if isinstance(v, Decimal) and v.is_finite()), default=0)
            if max_exp + 100 > ctx.Emax:
                ctx.Emax = max_exp + 100
                ctx.Emin = -(max_exp + 100)
            total = sum(values.values())
            if total:
                rows = [(name, float(value * 100 / total), pa.compact_number(value, threshold=1_000_000)) for name, value in
                        sorted(values.items(), key=lambda item: -item[1])[:5]]
                y = waka_bars(body, y, heading, rows)
    for key in ("languages", "editors", "projects", "categories", "operating_systems"):
        entries = stats.get(key) or []
        # Top five named rows, with WakaTime's catch-all "Other" always last, like "Other projects".
        entries = (public_projects(entries, public_repos) if key == "projects" else
                   [row for row in entries if row["name"] != "Other"][:5] +
                   [row for row in entries if row["name"] == "Other"])
        rows = [(row["name"], pct, f"{pct:.0f}%")
                for row in entries for pct in (float(pa._finite_number(row.get("percent"), 0.0)),)]
        if rows:
            y = waka_bars(body, y, key.replace("_", " ").capitalize(), rows)
    return y


def waka_bars(body, y, heading, rows):
    pa = _pa()
    y += 12
    body.append(pa.label(16, y, heading, "name"))
    palette = {"Languages": "#287fc1", "Editors": "#895cc7", "Projects": "#188576",
               "Categories": "#bc6941", "Operating systems": "#5270ba",
               "Line changes": "#a85492", "AI model line changes": "#765bc7"}
    color = palette.get(heading, "#8175d6")
    max_display = max((len(str(display)) for _, _, display in rows), default=0)
    if max_display <= 9:
        bar_x, bar_max, name_limit, val_style = 240, 145, 24, "meta"
    elif max_display <= 20:
        bar_x, bar_max, name_limit, val_style = 240, max(56, 224 - int(max_display * 7.8 + 12)), 24, "meta"
    else:
        bar_x, bar_max, name_limit, val_style = 152, 60, 16, "meta xtight"
    label_space = 464 - (bar_x + bar_max + 12)
    for name, percent, display in rows:
        y += 22
        safe_pct = float(pa._finite_number(percent, 0.0))
        width = max(0, min(100, safe_pct)) * bar_max / 100
        disp_text = str(display)
        fit = pa._fit_width(disp_text, 11.5, label_space) if val_style == "meta xtight" else None
        body.extend([pa.label(16, y, pa.clipped(name, name_limit)),
                     f'<rect class="track" x="{bar_x}" y="{y-10}" width="{bar_max}" height="8" rx="4"/>',
                     f'<rect fill="{color}" x="{bar_x}" y="{y-10}" width="{width:.1f}" height="8" rx="4"/>',
                     *([f'<rect class="fx" x="{bar_x + 1}" y="{y-9}" width="{width - 2:.1f}" height="2.4" rx="1.2" fill="#fff" fill-opacity=".28"/>']
                       if width >= 6 else []),
                     pa.label(464, y, disp_text, val_style, "end", max_width=fit)])
    return y+24
