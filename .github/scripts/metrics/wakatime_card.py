"""CI-only WakaTime API fetching and SVG card rendering (not shipped to the browser preview)."""

import json
import math
import os
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, localcontext
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from metrics import core, rank_card, wakatime_archive

_THEMES = core.load_data("card-themes.json")
WAKA_THEMES = {
    k: {fk: tuple(fv) if isinstance(fv, list) else fv for fk, fv in v.items()}
    for k, v in _THEMES["waka_themes"].items()
}
WAKA_BAR_PALETTE = dict(_THEMES["waka_bar_palette"])
WAKA_MIN_SCALE_SECONDS = 14_400.0
WAKA_MAX_DAY_SECONDS = 86_400.0


def waka_data(endpoint, token):
    request = Request(f"https://wakatime.com/api/v1/users/current/{endpoint}",
                      headers={"Authorization": f"Bearer {token}"})
    with urlopen(request, timeout=15) as response:
        return json.load(response)["data"]


def duration(seconds):
    val = core._finite_number(seconds, 0)
    total = max(0, int(val))
    minutes = total // 60
    if minutes >= 60:
        hours = minutes // 60
        if hours >= 1_000_000_000:
            return f"{core.compact_number(hours, threshold=1_000_000_000)} hrs"
        return f"{hours:,}h {minutes % 60}m"
    return f"{minutes} min" if minutes else f"{total} sec"


def waka_optional(endpoint, token, default, status=None):
    name = endpoint.split("?")[0]
    try:
        result = waka_data(endpoint, token)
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
    stats, models, sections, active = {}, Counter(), defaultdict(Counter), []
    cache_reported, cache_complete, cache_total = False, True, 0
    for day in days:
        totals = day["grand_total"]
        seconds = core._finite_number(totals.get("total_seconds"), 0)
        if seconds > 0:
            active.append((seconds, day["range"]["date"]))
        for key in ("ai_additions", "ai_deletions", "human_additions", "human_deletions",
                    "ai_sessions", "ai_prompt_events_total", "ai_input_tokens",
                    "ai_output_tokens", "ai_model_total_cost"):
            if totals.get(key) is not None:
                stats[key] = stats.get(key, 0) + totals[key]
        cached = cached_tokens(totals)
        if cached is not None:
            cache_reported, cache_total = True, cache_total + cached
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
            stats[key] = [{"name": name, "percent": seconds * 100 / total} for name, seconds in counts.most_common()]
    if active:
        seconds, date_str = max(active)
        stats["best_day"] = {"date": date_str, "text": duration(seconds), "total_seconds": seconds}
    return stats


def _clean_waka_seconds(value, *, cap_day=False):
    finite = core._finite_number(value, None)
    if finite is None or finite <= 0:
        return 0.0
    if isinstance(finite, Decimal):
        if cap_day and finite >= Decimal(str(WAKA_MAX_DAY_SECONDS)):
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
    active = sorted(v for raw in (daily_values or ()) for v in (_clean_waka_seconds(raw, cap_day=True),) if v > 0)
    if not active:
        return WAKA_MIN_SCALE_SECONDS
    ref = active[int(0.9 * (len(active) - 1))] if len(active) >= 5 else active[-1]
    return max(ref, WAKA_MIN_SCALE_SECONDS)


def waka_activity_level(seconds, scale_cap):
    secs = _clean_waka_seconds(seconds, cap_day=True)
    if secs <= 0:
        return 0
    cap = max(_clean_waka_seconds(scale_cap, cap_day=True), WAKA_MIN_SCALE_SECONDS)
    return 1 + min(3, int(4 * min(secs, cap) / cap))


def waka_theme_for(days, today=None):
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
    active = [v for i in range(1, 7) if (v := by_date.get((today - timedelta(days=i)).isoformat(), 0.0)) > 0]
    if not active:
        return WAKA_THEMES["flow"]
    avg = sum(active) / len(active)
    pct = 200 if sec >= 2 * avg else round(100 * sec / avg)
    for limit, name in ((200, "overload"), (150, "fire"), (100, "zone"), (50, "flow")):
        if pct >= limit:
            return WAKA_THEMES[name]
    return WAKA_THEMES["standby"]


def waka_style(theme):
    return (
        "<style>"
        f".surface {{ fill: #f7faf9; stroke: {theme['border_light']}; stroke-width: 1 }} "
        ".track { fill: #dce4e8 } .gauge { stroke: #dce4e8 } "
        f".waka-tick {{ fill: {theme['tick_light']} }} "
        f".waka-orb {{ stop-color: {theme['orb_light']}; stop-opacity: .10 }} "
        ".waka-today { animation: waka-breathe 2.6s ease-in-out infinite } "
        ".waka-scan { animation: waka-bar-sweep 4.2s ease-in-out infinite } "
        "@keyframes waka-breathe { 50% { opacity: .62 } } "
        "@keyframes waka-bar-sweep { 0% { transform: translateX(0) } 42%, 100% { transform: translateX(220px) } } "
        "@media (prefers-reduced-motion: reduce) { .waka-today, .waka-scan { animation: none } .waka-scan { opacity: 0 } } "
        "@media (prefers-color-scheme: dark) { "
        f".surface {{ fill: #0d1318; stroke: {theme['border_dark']} }} "
        ".track { fill: #1f2d38 } .gauge { stroke: #1f2d38 } "
        f".waka-tick {{ fill: {theme['tick_dark']} }} "
        f".waka-orb {{ stop-color: {theme['orb_dark']}; stop-opacity: .16 }} "
        "}</style>"
    )


def waka_activity_graph(daily_seconds, today, theme, weeks=50):
    levels = theme["levels"]
    today_row = (today.weekday() + 1) % 7
    grid_start = today - timedelta(days=(weeks - 1) * 7 + today_row)
    cleaned = {}
    for col in range(weeks):
        for row in range(7):
            day = grid_start + timedelta(days=col * 7 + row)
            if day <= today:
                cleaned[day] = _clean_waka_seconds((daily_seconds or {}).get(day.isoformat()), cap_day=True)
    if not any(v > 0 for v in cleaned.values()):
        return ""
    scale_cap = waka_activity_scale(cleaned.values())
    x0, y0, size, step = 16.0, 12.5, 7.0, 9.0
    cells = ['<g class="fx" aria-hidden="true">']
    span = max(weeks - 1, 1)
    for col in range(weeks):
        x = x0 + col * step
        col_alpha = 0.09 + 0.91 * ((col / span) ** 1.75)
        cells.append(f'<g opacity="{col_alpha:.2f}">' if col < span else "<g>")
        for row in range(7):
            day = grid_start + timedelta(days=col * 7 + row)
            if day > today:
                continue
            y = y0 + row * step
            lvl = waka_activity_level(cleaned.get(day, 0.0), scale_cap)
            is_today = day == today
            if lvl > 0:
                cls = ' class="waka-today"' if is_today else ""
                cells.append(f'<rect{cls} x="{x:.1f}" y="{y:.1f}" width="{size:.0f}" height="{size:.0f}" rx="1.8" fill="{levels[lvl - 1]}"/>')
            else:
                cells.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{size:.0f}" height="{size:.0f}" rx="1.8" fill="#fff" opacity="0.13"/>')
            if is_today:
                cells.append(f'<rect x="{x - 1:.1f}" y="{y - 1:.1f}" width="{size + 2:.0f}" height="{size + 2:.0f}" rx="2.4" fill="none" stroke="#fff" stroke-opacity=".88" stroke-width="1.2"/>')
        cells.append("</g>")
    cells.append("</g>")
    return "".join(cells)


def waka_banner(caption, value, daily_seconds=None, today=None, theme=None):
    active_theme = theme or WAKA_THEMES["standby"]
    text = str(value)
    graph = waka_activity_graph(daily_seconds, today, active_theme) if today is not None and daily_seconds else ""
    has_graph = bool(graph)
    scrim_defs = (
        '<linearGradient id="waka-scrim" x1="0" y1="0" x2="1" y2="0">'
        f'<stop offset="0" stop-color="{active_theme["gradient"][0]}" stop-opacity=".42"/>'
        f'<stop offset=".48" stop-color="{active_theme["gradient"][0]}" stop-opacity=".16"/>'
        f'<stop offset=".75" stop-color="{active_theme["gradient"][0]}" stop-opacity="0"/>'
        '</linearGradient>'
    ) if has_graph else ""
    return [
        waka_style(active_theme),
        '<defs><radialGradient id="waka-ambient" cx="85%" cy="10%" r="65%">'
        f'<stop offset="0" class="waka-orb"/><stop offset="1" stop-color="{active_theme["orb_light"]}" stop-opacity="0"/>'
        '</radialGradient>'
        '<linearGradient id="waka-scan-grad"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
        '<stop offset=".5" stop-color="#fff" stop-opacity=".44"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>'
        f'{scrim_defs}</defs>',
        '<rect class="fx" x="1" y="86" width="478" height="44" fill="url(#waka-ambient)" aria-hidden="true"/>',
        '<rect width="480" height="86" rx="14" fill="url(#ink)"/>',
        *([graph, '<rect class="fx" width="480" height="86" rx="14" fill="url(#waka-scrim)" aria-hidden="true"/>'] if has_graph else []),
        core.label(18, 28, caption, "kicker"),
        core.label(18, 64, text, "hero", max_width=core._fit_width(text, 28, 310 if has_graph else 444)),
    ]


def archive_history(token, today):
    if wakatime_archive is None:
        return
    for start, end in wakatime_archive.missing_ranges(today - timedelta(days=365), today - timedelta(days=7)):
        days = waka_optional(f"summaries?start={start}&end={end}&timezone=Asia%2FHo_Chi_Minh", token, [])
        wakatime_archive.store_days([day for day in days if isinstance(day, dict)], start, end)


def public_projects(projects, public_repos):
    shown = [row for row in projects if str(row["name"]).casefold() in public_repos][:5]
    other = sum(row["percent"] for row in projects) - sum(row["percent"] for row in shown)
    return shown + ([{"name": "Other projects", "percent": other}] if other >= 1 else [])


def spend_vnd(usd):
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
            with urlopen(f"{base}/v1/currencies/usd.min.json", timeout=8) as response:
                rate = json.load(response)["usd"]["vnd"]
            if rate > 0:
                with localcontext() as ctx:
                    usd_dec = usd if isinstance(usd, Decimal) else (Decimal(usd) if isinstance(usd, int) else Decimal(str(usd)))
                    exp_need = abs(usd_dec.adjusted()) + 100
                    if exp_need > ctx.Emax:
                        ctx.Emax, ctx.Emin = exp_need, -exp_need
                    vnd = usd_dec * Decimal(str(rate))
                return f"{core.compact_number(vnd, threshold=1_000_000_000_000)} VND"
        except (URLError, TimeoutError, KeyError, ValueError, TypeError, InvalidOperation, ArithmeticError):
            continue
    print("::warning::USD/VND rate unavailable.")
    return "Unavailable"


def waka_today_gauge(body, y, days, today, as_of=None):
    seconds_by_date = {day.get("range", {}).get("date"): core._finite_number(day["grand_total"].get("total_seconds"), None)
                       for day in days}
    seconds = seconds_by_date.get(today.isoformat())
    if seconds is None:
        return y
    prior = [seconds_by_date.get((today - timedelta(days=i)).isoformat()) for i in range(1, 7)]
    active = [value for value in prior if value is not None and value > 0]
    caption = f"{as_of:%d/%m/%Y}  ·  as of {as_of:%H:%M}" if as_of else "Today so far"
    dur_text = duration(seconds)
    body.extend([core.label(18, y+4, caption, "meta"),
                 core.label(17, y+39, dur_text, "score", max_width=core._fit_width(dur_text, 32, 258))])
    if not active:
        return y + 60
    ratio = seconds / (sum(active) / len(active))
    percent = round(100 * ratio)
    delta = percent - 100
    pct_str = str(percent) if percent < 1_000_000 else core.compact_number(percent, threshold=1_000_000)
    delta_str = str(abs(delta)) if abs(delta) < 1_000_000 else core.compact_number(abs(delta), threshold=1_000_000)
    change = f"{'↑' if delta > 0 else '↓'} {delta_str}% {'increase' if delta > 0 else 'decrease'}" if delta else "At your daily average"
    week = active + ([seconds] if seconds > 0 else [])
    status = f"OVERLOAD  ·  {pct_str}% of average" if ratio > 2 else f"{pct_str}% of your daily average"
    colour = (rank_card.rainbow("heat", 360, y+58, 412, y+58) if percent >= 200
              else rank_card.themed("heat", *max(pace for pace in rank_card.PACE if pace[0] <= percent)[1:]))
    body.extend([colour,
                 *rank_card.dial(360, y+58, min(ratio, 2) / 2, {step: step * 5 for step in range(0, 41, 10)},
                                 ((20, rank_card.ABOVE_AVERAGE), (30, rank_card.REDLINE)), needle="heat-line"),
                 core.label(360, y+84, status, "comparison heat", "middle", max_width=core._fit_width(status, 15, 216)),
                 core.label(18, y+66, change, "comparison heat", max_width=core._fit_width(change, 15, 212)),
                 core.label(18, y+88, f"Daily average {duration(sum(week) / len(week))}", "meta")])
    return y + 112


def waka_bars(body, y, heading, rows):
    y += 12
    body.append(core.label(16, y, heading, "name"))
    color = WAKA_BAR_PALETTE.get(heading, "#8175d6")
    max_display = max((len(str(display)) for _, _, display in rows), default=0)
    if max_display <= 9:
        bar_x, bar_max, name_limit, val_style = 240, 145, 24, "meta"
    elif max_display <= 20:
        bar_x, bar_max, name_limit, val_style = 240, max(56, 224 - int(max_display * 7.8 + 12)), 24, "meta"
    else:
        bar_x, bar_max, name_limit, val_style = 152, 60, 16, "meta xtight"
    label_space = 464 - (bar_x + bar_max + 12)
    slug = "".join(c for c in heading.lower() if c.isalnum()) or "bar"
    sec_defs, sec_rows = [], []
    for row_idx, (name, percent, display) in enumerate(rows):
        y += 22
        width = max(0, min(100, float(core._finite_number(percent, 0.0)))) * bar_max / 100
        disp_text = str(display)
        fit = core._fit_width(disp_text, 11.5, label_space) if val_style == "meta xtight" else None
        scan_fx = []
        if width >= 10:
            cid = f"wb-{slug}-{y}-{row_idx}"
            sec_defs.append(f'<clipPath id="{cid}"><rect x="{bar_x}" y="{y-10}" width="{width:.1f}" height="8" rx="4"/></clipPath>')
            sx0 = bar_x - 48
            s_pts = f"{sx0},{y-2} {sx0 + 4},{y-10} {sx0 + 48},{y-10} {sx0 + 44},{y-2}"
            delay = -(1.2 - min(row_idx, 5) * 0.24)
            scan_fx = [f'<g class="fx" clip-path="url(#{cid})"><polygon class="waka-scan" style="animation-delay:{delay:.2f}s" points="{s_pts}" fill="url(#waka-scan-grad)"/></g>']
        sec_rows.extend([core.label(16, y, core.clipped(name, name_limit)),
                         f'<rect class="track" x="{bar_x}" y="{y-10}" width="{bar_max}" height="8" rx="4"/>',
                         f'<rect fill="{color}" x="{bar_x}" y="{y-10}" width="{width:.1f}" height="8" rx="4"/>',
                         *([f'<rect class="fx" x="{bar_x + 1}" y="{y-9}" width="{width - 2:.1f}" height="2.4" rx="1.2" fill="#fff" fill-opacity=".28"/>']
                           if width >= 6 else []),
                         *scan_fx,
                         core.label(464, y, disp_text, val_style, "end", max_width=fit)])
    if sec_defs:
        body.append(f'<defs>{"".join(sec_defs)}</defs>')
    body.extend(sec_rows)
    return y + 24


def waka_breakdown(body, y, stats, recent_tokens=None, public_repos=frozenset()):
    metrics = []
    best = stats.get("best_day") or {}
    if best.get("date"):
        try:
            best_date = date.fromisoformat(str(best["date"])[:10])
        except ValueError:
            best_date = None
        if best_date:
            metrics.append(("Best day", f"{best_date:%d/%m/%Y}", best.get("text")))
    for key, caption in (("ai_model_total_cost", "Estimated AI spend"), ("ai_sessions", "AI sessions"),
                         ("ai_prompt_events_total", "AI prompts")):
        value = stats.get(key)
        if value is None:
            continue
        if key == "ai_model_total_cost":
            usd_display = (f"${math.floor(value + 0.5):,}"
                           if (isinstance(value, int) or (isinstance(value, float) and math.isfinite(value))) and abs(value) < 100_000_000_000
                           else f"${core.compact_number(value)}")
            metrics.append((caption, spend_vnd(value), usd_display))
        else:
            metrics.append((caption, core.compact_number(value) if isinstance(value, (int, float, Decimal)) else value, None))
    tokens = recent_tokens if recent_tokens is not None else stats
    parts = (tokens.get("ai_input_tokens"), cached_tokens(tokens), tokens.get("ai_output_tokens"))
    suffix = " · 7 days" if recent_tokens is not None else ""
    if all(value is not None for value in parts):
        metrics.append(("Total tokens" + suffix, core.compact_number(core._safe_sum(parts)), None))
    if tokens.get("ai_output_tokens") is not None:
        metrics.append(("Output tokens" + suffix, core.compact_number(tokens["ai_output_tokens"]), None))
    for index in range(0, len(metrics), 2):
        row = metrics[index:index+2]
        height = 54 if any(detail for _, _, detail in row) else 35
        for col, (caption, value, detail) in enumerate(row):
            x, val_text = 18 + col * 226, str(value)
            val_class = "name number" + (" xtight" if len(val_text) > 26 else (" tight" if len(val_text) > 19 else ""))
            val_px = 11.5 if "xtight" in val_class else (13.5 if "tight" in val_class else 17.0)
            body.extend([f'<rect class="waka-tick" x="{x}" y="{y-12}" width="3" height="{height}" rx="1.5"/>',
                         core.label(x+12, y, caption, "meta"),
                         core.label(x+12, y+23, val_text, val_class, max_width=core._fit_width(val_text, val_px, 208))])
            if detail:
                detail_text = str(detail)
                detail_class = "meta xtight" if len(detail_text) > 28 else "meta"
                body.append(core.label(x+12, y+42, detail_text, detail_class,
                                       max_width=core._fit_width(detail_text, 11.5 if "xtight" in detail_class else 14.0, 208)))
        y += height + 22
    sections = []
    if all(stats.get(k) is not None for k in ("ai_additions", "ai_deletions", "human_additions", "human_deletions")):
        sections.append(("Line changes", {
            "AI": core._safe_sum((stats["ai_additions"], stats["ai_deletions"])),
            "Human": core._safe_sum((stats["human_additions"], stats["human_deletions"])),
        }))
    sections.append(("AI model line changes", stats.get("ai_model_line_changes") or {}))
    for heading, values in sections:
        if not values:
            continue
        with localcontext() as ctx:
            max_exp = max((abs(v.adjusted()) for v in values.values() if isinstance(v, Decimal) and v.is_finite()), default=0)
            if max_exp + 100 > ctx.Emax:
                ctx.Emax, ctx.Emin = max_exp + 100, -(max_exp + 100)
            total = sum(values.values())
            if total:
                rows = [(name, float(value * 100 / total), core.compact_number(value, threshold=1_000_000))
                        for name, value in sorted(values.items(), key=lambda item: -item[1])[:5]]
                y = waka_bars(body, y, heading, rows)
    for key in ("languages", "editors", "projects", "categories", "operating_systems"):
        entries = stats.get(key) or []
        entries = (public_projects(entries, public_repos) if key == "projects" else
                   [row for row in entries if row["name"] != "Other"][:5] +
                   [row for row in entries if row["name"] == "Other"])
        rows = [(row["name"], pct, f"{pct:.0f}%")
                for row in entries for pct in (float(core._finite_number(row.get("percent"), 0.0)),)]
        if rows:
            y = waka_bars(body, y, key.replace("_", " ").capitalize(), rows)
    return y


def render_wakatime(public_repos=frozenset(), *, now=None):
    title, theme = "WakaTime · all time", WAKA_THEMES["standby"]
    body = waka_banner("WAKATIME", "All-time coding", theme=theme)
    token = (os.environ.get("WAKATIME_TOKEN") or "").strip()
    y = 118
    snapshot = {"today_seconds": 0, "lifetime_seconds": 0, "ai_lines": 0, "human_lines": 0, "ai_prompts": 0}
    if not token:
        body.append(core.label(16, y, "Waiting for WakaTime access.", "meta"))
    else:
        api_status = {}
        lifetime = waka_optional("all_time_since_today", token, {}, api_status)
        stats = waka_optional("stats/all_time", token, {}, api_status)
        now = now if now is not None else datetime.now(timezone(timedelta(hours=7)))
        today = now.date()
        start = today - timedelta(days=6)
        days = waka_optional(f"summaries?start={start}&end={today}&timezone=Asia%2FHo_Chi_Minh", token, [], api_status)
        days = [day for day in days if isinstance(day, dict) and isinstance(day.get("grand_total"), dict)]
        observed = sum((day["grand_total"].get("total_seconds") or 0) for day in days)
        live_auth_denied = bool(api_status.get("auth_error")) and not days and not lifetime and not stats
        daily_seconds = {}
        if wakatime_archive is not None and not live_auth_denied:
            lifetime, stats = wakatime_archive.remember(lifetime, stats, days, observed)
            archive_history(token, today)
            recent_fn = getattr(wakatime_archive, "recent_totals", None)
            if callable(recent_fn):
                daily_seconds.update(recent_fn(355, today) or {})
        for day in days:
            d_str = (day.get("range") or {}).get("date")
            raw_sec = core._finite_number(day["grand_total"].get("total_seconds"), None)
            if d_str and raw_sec is not None and raw_sec >= 0:
                daily_seconds[str(d_str)[:10]] = _clean_waka_seconds(raw_sec, cap_day=True)
        theme = waka_theme_for(days, today)
        aggregate = stats.get("total_seconds_including_other_language") or stats.get("total_seconds") or 0
        lifetime_seconds = max(lifetime.get("total_seconds") or 0, aggregate)
        print(f"::notice::WakaTime all-time: since_today {duration(lifetime.get('total_seconds') or 0)} "
              f"(up to date: {lifetime.get('is_up_to_date')}), stats {duration(aggregate)} "
              f"(status: {stats.get('status')}, up to date: {stats.get('is_up_to_date')}, "
              f"calculated: {stats.get('percent_calculated')}%, range: {stats.get('range')}), "
              f"last 7 days {duration(observed)}")
        if lifetime_seconds or observed:
            caption = " or more tracked" if observed > lifetime_seconds else " tracked"
            body = waka_banner("WAKATIME  ·  ALL TIME", duration(max(lifetime_seconds, observed)) + caption,
                               daily_seconds=daily_seconds, today=today, theme=theme)
        else:
            body = waka_banner("WAKATIME", "All-time coding", daily_seconds=daily_seconds, today=today, theme=theme)
        recent_tokens = None
        if observed and (aggregate < observed or not stats.get("languages")):
            stats = summary_stats(days)
        elif aggregate:
            recent = summary_stats(days)
            recent_best = recent.get("best_day")
            if cached_tokens(stats) is None and cached_tokens(recent) is not None:
                recent_tokens = recent
            cached_best = stats.get("best_day") or {}
            if recent_best and recent_best["total_seconds"] > core._finite_number(cached_best.get("total_seconds")):
                stats["best_day"] = recent_best
        else:
            stats = {}
            if not lifetime_seconds:
                message = ("WakaTime access expired or unauthorized."
                           if api_status.get("auth_error") else "Waiting for recorded coding activity.")
                body.append(core.label(16, y, message, "meta"))
                y += 24
        y = waka_today_gauge(body, y, days, today, now)
        y = waka_breakdown(body, y, stats, recent_tokens, public_repos)
        # Daily-log snapshot MUST come strictly from today's summary entry (never mixed 7-day/all-time scopes or null sums).
        today_entry = next((d for d in days if str((d.get("range") or {}).get("date") or "")[:10] == str(today)), None)
        today_gt = (today_entry or {}).get("grand_total") or {}
        today_sec = _clean_waka_seconds(today_gt.get("total_seconds"), cap_day=True)
        ai_lines = int(core._safe_sum([core._finite_number(today_gt.get(k), 0) for k in ("ai_additions", "ai_deletions")]))
        human_lines = int(core._safe_sum([core._finite_number(today_gt.get(k), 0) for k in ("human_additions", "human_deletions")]))
        snapshot = {
            "today_seconds": int(today_sec),
            "lifetime_seconds": int(max(lifetime_seconds, observed)),
            "ai_lines": max(0, ai_lines),
            "human_lines": max(0, human_lines),
            "ai_prompts": max(0, int(core._finite_number(today_gt.get("ai_prompt_events_total"), 0))),
        }
    core.save("metrics-wakatime.svg", title, body, y + 20, theme["gradient"])
    return snapshot
