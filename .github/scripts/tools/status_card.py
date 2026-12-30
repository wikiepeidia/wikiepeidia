"""System-health integrity checker & animated Grass-Field / Red-Alert SVG quote card renderer."""

import json
import os
import random
import subprocess
import sys
import time
from html import escape
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent
_SCRIPTS = _TOOLS_DIR.parent
for _p in (str(_TOOLS_DIR), str(_SCRIPTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import image_check  # noqa: E402
from quote import ai_quote as aq  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
SVG_PATH = Path("images/status-quote.svg")
JSON_PATH = Path("images/status.json")

BRANCH_SUBSYSTEM = {
    "ai-quote-output": "ai",
    "metrics-output": "metrics",
    "pet-output": "pet",
    "output": "pacman",
}
WORKFLOW_SUBSYSTEM = {
    "ai-quote.yml": "ai",
    "metrics.yml": "metrics",
    "pet.yml": "pet",
    "snake.yml": "pacman",
}
SUBSYSTEM_LABELS = (
    ("ai", "AI"),
    ("metrics", "STATS"),
    ("pet", "PET"),
    ("pacman", "PACMAN"),
)

# Chaos multilingual quotes used on the RED ALERT card (red = ERROR, so any chaotic script screams meltdown!).
ERROR_CHAOS_QUOTES = (
    (
        "Còi báo động đỏ hú vang cả dãy máy chủ, con Pikachu trực ca vừa làm rơi cầu dao tổng xuống bát phở 🔥🚨",
        "Trực Ban Khẩn Cấp (Cảnh Báo Đỏ)",
    ),
    (
        "警報発令！サーバー室の冷却ファンが盆踊りを始めて、自動生成パイプラインが布団に逃げ込んだ 🚨🔥",
        "緊急監視猫 (システム警報)",
    ),
    (
        "비상 경보 발령! 자동화 파이프라인이 그래픽카드 위에서 라면을 끓이다가 회로가 뻗어버렸습니다 🚨⚡",
        "적색 경보 요원 (시스템 점검)",
    ),
    (
        "Тривога червоного рівня! Хтось висмикнув кабель живлення, щоб зарядити тостер, і картки впали в кому 🚨🐉",
        "Сирена Репозиторію (Збій Системи)",
    ),
    (
        "¡Alerta roja total! Los hámsters del servidor declararon huelga y dejaron el panel ardiendo en llamas 🚨💀",
        "Inspector del Caos (Fallo Crítico)",
    ),
    (
        "إنذار أحمر! سقطت البطاقات الآلية في حفرة سوداء بينما القطة تضغط على زر إعادة التشغيل بلا توقف 🚨🐱",
        "حارس الإنذار (عطل فوري)",
    ),
    (
        "红色警报拉响！自动化流水线在半夜集体罢工，显卡风扇转成了直升机准备起飞逃跑 🚨🖥️",
        "熔断巡检员 (故障警报)",
    ),
)

HEALTHY_FALLBACK_QUOTES = (
    (
        "Cả cánh đồng cỏ xanh mướt, bốn dây chuyền tự động chạy êm ru như mèo ngủ trưa trên vỏ máy tính 🌿🐱",
        "Người Gác Thảo Nguyên (Hệ Thống Ổn Định)",
    ),
    (
        "草原の風がそよぎ、すべてのカード生成機が昼寝しながら完璧に稼働中です 🌿⚡",
        "草原の番人 (正常稼働)",
    ),
    (
        "푸른 초원 위로 자동화 카드들이 평화롭게 굴러가며 오류 없이 순항 중입니다 🌿✨",
        "초원 감시자 (정상 작동)",
    ),
)

_SANS = (
    "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans', 'Noto Sans Tamil', "
    "'Noto Sans Myanmar', 'Myanmar Text', 'Nirmala UI', 'Noto Sans Arabic', Tahoma, "
    "'PingFang SC', 'Microsoft YaHei', 'Noto Sans CJK SC', 'Noto Sans JP', 'Malgun Gothic', "
    "'Apple Color Emoji', 'Segoe UI Emoji', 'Noto Color Emoji', 'Segoe UI Symbol', sans-serif"
)
_MONO = "ui-monospace, 'Cascadia Code', Consolas, 'Liberation Mono', monospace"

_GRASS_STYLE = f"""
.card {{ fill: url(#sky-l); stroke: #86efac; stroke-width: 1.5 }}
.glass {{ fill: #ffffff; fill-opacity: 0.88; stroke: #bbf7d0; stroke-width: 1 }}
.cloud {{ fill: #ffffff; fill-opacity: 0.85; animation: drift 18s ease-in-out infinite alternate }}
.cloud2 {{ fill: #ffffff; fill-opacity: 0.68; animation: drift 24s ease-in-out -7s infinite alternate }}
.sun {{ fill: #fde047; opacity: 0.85 }}
.hill1 {{ fill: #86efac }}
.hill2 {{ fill: #4ade80 }}
.hill3 {{ fill: #22c55e }}
.blade {{ stroke: #15803d; stroke-width: 2; stroke-linecap: round; fill: none; transform-box: fill-box; transform-origin: bottom center; animation: sway 3.2s ease-in-out infinite alternate }}
.blade2 {{ animation-delay: -1.4s; stroke: #166534 }}
.flower {{ fill: #fb7185 }}
.flower2 {{ fill: #facc15 }}
.firefly {{ opacity: 0 }}
.dot {{ fill: #16a34a; animation: pulse 2.2s ease-in-out infinite }}
.hdr {{ font: 800 11px {_MONO}; fill: #14532d; letter-spacing: .06em }}
.chip-bg {{ fill: #dcfce7; stroke: #86efac; stroke-width: 1 }}
.chip-txt {{ font: 700 9.5px {_MONO}; fill: #166534 }}
.q {{ font: italic 15.5px {_SANS}; fill: #14281d }}
.q.upright {{ font-style: normal }}
.code {{ font: normal 600 14px {_MONO}; fill: #b45309 }}
.author {{ font: 600 13px {_SANS}; fill: #15803d }}
@keyframes drift {{ 0% {{ transform: translateX(-10px) }} 100% {{ transform: translateX(18px) }} }}
@keyframes sway {{ 0% {{ transform: rotate(-6deg) }} 100% {{ transform: rotate(7deg) }} }}
@keyframes pulse {{ 0%, 100% {{ opacity: 1 }} 50% {{ opacity: 0.4 }} }}
@keyframes glow {{ 0%, 100% {{ opacity: 0.15; transform: translateY(0) }} 50% {{ opacity: 0.95; transform: translateY(-6px) }} }}
@media (prefers-reduced-motion: reduce) {{ .cloud, .cloud2, .blade, .blade2, .dot, .firefly {{ animation: none }} }}
@media (prefers-color-scheme: dark) {{
  .card {{ fill: url(#sky-d); stroke: #238636 }}
  .glass {{ fill: #0d1117; fill-opacity: 0.84; stroke: #1f4d36 }}
  .cloud, .cloud2, .sun {{ opacity: 0 }}
  .hill1 {{ fill: #0f3d28 }}
  .hill2 {{ fill: #14532d }}
  .hill3 {{ fill: #166534 }}
  .blade {{ stroke: #4ade80 }}
  .blade2 {{ stroke: #22c55e }}
  .firefly {{ fill: #bef264; animation: glow 3.4s ease-in-out infinite }}
  .dot {{ fill: #4ade80 }}
  .hdr {{ fill: #86efac }}
  .chip-bg {{ fill: #0d2a1b; stroke: #238636 }}
  .chip-txt {{ fill: #86efac }}
  .q {{ fill: #e6edf3 }}
  .code {{ fill: #ffa657 }}
  .author {{ fill: #4ade80 }}
}}
"""

_ERROR_STYLE = f"""
.card {{ fill: #fef2f2; stroke: #dc2626; stroke-width: 2 }}
.hazard-bg {{ fill: #fee2e2 }}
.hazard-stripe {{ fill: #dc2626; opacity: 0.85 }}
.hazard-track {{ animation: march 1.4s linear infinite }}
.panel {{ fill: #ffffff; fill-opacity: 0.92; stroke: #fca5a5; stroke-width: 1 }}
.beacon {{ fill: #dc2626; animation: siren .8s steps(2, end) infinite }}
.warn-tri {{ fill: #dc2626; animation: shake 2.2s ease-in-out infinite }}
.warn-bang {{ fill: #ffffff; font: 900 10px {_MONO} }}
.hdr {{ font: 800 11.5px {_MONO}; fill: #991b1b; letter-spacing: .06em }}
.chip-ok-bg {{ fill: #dcfce7; stroke: #86efac; stroke-width: 1 }}
.chip-ok-txt {{ font: 700 9.5px {_MONO}; fill: #166534 }}
.chip-bad-bg {{ fill: #dc2626; stroke: #991b1b; stroke-width: 1 }}
.chip-bad-txt {{ font: 800 9.5px {_MONO}; fill: #ffffff }}
.q {{ font: 700 15px {_SANS}; fill: #450a0a }}
.q.upright {{ font-style: normal }}
.code {{ font: normal 600 13.5px {_MONO}; fill: #9a3412 }}
.author {{ font: 600 12.5px {_SANS}; fill: #b91c1c }}
.diag-bg {{ fill: #fee2e2; stroke: #fca5a5; stroke-width: 1 }}
.diag-txt {{ font: 700 10.5px {_MONO}; fill: #991b1b }}
@keyframes march {{ 0% {{ transform: translateX(0) }} 100% {{ transform: translateX(28px) }} }}
@keyframes siren {{ 0% {{ opacity: 1 }} 100% {{ opacity: 0.25 }} }}
@keyframes shake {{ 0%, 84%, 100% {{ transform: translateX(0) }} 88% {{ transform: translateX(-1.5px) }} 92% {{ transform: translateX(1.5px) }} 96% {{ transform: translateX(-1px) }} }}
@media (prefers-reduced-motion: reduce) {{ .hazard-track, .beacon, .warn-tri {{ animation: none }} }}
@media (prefers-color-scheme: dark) {{
  .card {{ fill: #1c080a; stroke: #ef4444 }}
  .hazard-bg {{ fill: #2c0b0e }}
  .hazard-stripe {{ fill: #ef4444; opacity: 0.9 }}
  .panel {{ fill: #140709; fill-opacity: 0.92; stroke: #7f1d1d }}
  .beacon {{ fill: #f87171 }}
  .warn-tri {{ fill: #ef4444 }}
  .hdr {{ fill: #fca5a5 }}
  .chip-ok-bg {{ fill: #0d2a1b; stroke: #238636 }}
  .chip-ok-txt {{ fill: #86efac }}
  .chip-bad-bg {{ fill: #b91c1c; stroke: #f87171 }}
  .chip-bad-txt {{ fill: #ffffff }}
  .q {{ fill: #fef2f2 }}
  .code {{ fill: #fdba74 }}
  .author {{ fill: #fca5a5 }}
  .diag-bg {{ fill: #2c0b0e; stroke: #991b1b }}
  .diag-txt {{ fill: #fecaca }}
}}
"""


def collect_health(
    readme,
    workflows_text,
    *,
    read_branch,
    age_branch,
    ai_status_raw=None,
    ai_archive_raw=None,
    workflow_conclusions=None,
):
    """Aggregate README image freshness/XML checks, AI API telemetry, and workflow conclusions."""
    subsystems = {key: True for key, _ in SUBSYSTEM_LABELS}
    errors = []

    found = image_check.images(readme)
    allowed = image_check.limits(workflows_text)
    for problem in image_check.problems(found, allowed, read_branch, age_branch):
        errors.append(problem)
        prefix = problem.split(":", 1)[0].split("/", 1)[0].strip()
        sub = BRANCH_SUBSYSTEM.get(prefix)
        if sub:
            subsystems[sub] = False

    if ai_archive_raw is not None:
        try:
            parsed_arch = json.loads(ai_archive_raw)
            if not isinstance(parsed_arch, list) or not parsed_arch:
                raise ValueError("empty archive")
        except (ValueError, TypeError):
            subsystems["ai"] = False
            errors.append("ai-quote-output: ai-quotes.json unreadable or empty")

    if ai_status_raw is not None:
        try:
            st = json.loads(ai_status_raw)
            if not isinstance(st, dict):
                raise ValueError("bad status JSON")
            fails = int(st.get("consecutive_api_failures") or 0)
            if st.get("last_api_ok") is False or fails > 0:
                subsystems["ai"] = False
                suffix = f" ({fails}x)" if fails > 0 else ""
                errors.append(f"ai-quote: AI API generation failed{suffix}")
        except (ValueError, TypeError):
            subsystems["ai"] = False
            errors.append("ai-quote-output: ai-quote-status.json invalid")

    for wf_name, conclusion in sorted((workflow_conclusions or {}).items()):
        if conclusion in ("failure", "timed_out"):
            sub = WORKFLOW_SUBSYSTEM.get(wf_name)
            if sub:
                subsystems[sub] = False
            errors.append(f"{wf_name}: last run {conclusion}")

    return {
        "ok": len(errors) == 0,
        "subsystems": subsystems,
        "errors": errors,
    }


def _render_chips(subsystems, *, error_mode, width):
    chips = []
    # Right-align 4 compact chips inside x=width-18
    x = width - 18
    for key, label in reversed(SUBSYSTEM_LABELS):
        ok = bool(subsystems.get(key, True))
        txt = f"{label} {'✓' if ok else '✗'}"
        w = max(48, len(txt) * 7 + 14)
        x -= w
        if error_mode:
            bg_cls = "chip-ok-bg" if ok else "chip-bad-bg"
            txt_cls = "chip-ok-txt" if ok else "chip-bad-txt"
        else:
            bg_cls, txt_cls = "chip-bg", "chip-txt"
        chips.append(
            f'<rect class="{bg_cls}" x="{x}" y="14" width="{w}" height="18" rx="9"/>'
            f'<text class="{txt_cls}" x="{x + w / 2:.1f}" y="26.5" text-anchor="middle">{escape(txt)}</text>'
        )
        x -= 6
    return "".join(reversed(chips))


def _render_quote_lines(clean_quote, *, width, text_x, start_y, max_chars, max_px, fit_px):
    segments = aq.tokenize_quote(clean_quote)
    plain_title = "".join(val for _, val in segments)
    prose_only = "".join(val for is_code, val in segments if not is_code)
    is_rtl = aq._is_rtl_text(prose_only)
    upright = aq._needs_upright_font(prose_only)
    tall = aq._has_tall_script(plain_title)
    lh = 26 if tall else 24 if (is_rtl or upright) else 22
    lines = aq._wrap_segments(segments, max_chars=max_chars, max_px=max_px)
    dir_attrs = ' direction="rtl" unicode-bidi="embed" text-anchor="start"' if is_rtl else ""
    cls = "q upright" if upright else "q"
    x = width - text_x if is_rtl else text_x
    svg_lines = []
    for idx, line_tokens in enumerate(lines):
        y = start_y + idx * lh
        spans = []
        for is_code, part in line_tokens:
            if is_code:
                spans.append(f'<tspan class="code">{f"\u2066{escape(part)}\u2069" if is_rtl else escape(part)}</tspan>')
            elif is_rtl and aq._is_kaomoji_token(part):
                spans.append(f"\u2066{escape(part)}\u2069")
            else:
                spans.append(escape(part))
        fit = (f' textLength="{fit_px}" lengthAdjust="spacingAndGlyphs"'
               if aq._est_tokens_px(line_tokens) * (15.5 / 16.0) > fit_px else "")
        svg_lines.append(f'<text x="{x}" y="{y}" class="{cls}"{dir_attrs}{fit}>{"".join(spans)}</text>')
    end_y = start_y + (len(lines) - 1) * lh
    return svg_lines, plain_title, is_rtl, end_y


def _render_author_el(clean_author, *, x, y, is_rtl, max_px):
    author_line = aq._truncate_width(f"— {clean_author}", 54, max_px=max_px, font_px=13.0)
    author_rtl = aq._is_rtl_text(clean_author)
    align = "left" if is_rtl else "right"
    anchor = ("end" if author_rtl else "start") if align == "left" else ("start" if author_rtl else "end")
    author_dir = ' direction="rtl" unicode-bidi="plaintext"' if author_rtl else ' unicode-bidi="plaintext"'
    fit = f' textLength="{int(max_px)}" lengthAdjust="spacingAndGlyphs"' if aq._est_line_px(author_line, 13.0) > max_px else ""
    return f'<text x="{x}" y="{y}" class="author" text-anchor="{anchor}"{author_dir}{fit}>{escape(author_line)}</text>'


def render_status_svg(health, quote, author, output_path=SVG_PATH):
    """Render either the animated Grass-Field healthy card or the Red-Alert meltdown error card."""
    width = 640
    is_ok = bool(health.get("ok"))
    subsystems = health.get("subsystems") or {}
    errors = list(health.get("errors") or ())
    clean_quote = aq._safe_slice(aq._strip_quotes(quote) or (HEALTHY_FALLBACK_QUOTES[0][0] if is_ok else ERROR_CHAOS_QUOTES[0][0]), 220)
    clean_author = aq._safe_slice(aq._strip_quotes(author) or (HEALTHY_FALLBACK_QUOTES[0][1] if is_ok else ERROR_CHAOS_QUOTES[0][1]), 80)

    if is_ok:
        lines_svg, plain_title, is_rtl, end_y = _render_quote_lines(
            clean_quote, width=width, text_x=32, start_y=70, max_chars=60, max_px=540.0, fit_px=568,
        )
        author_y = end_y + 24
        panel_h = author_y - 44 + 14
        height = max(168, author_y + 38)
        hill_y = height - 26
        blades = "".join(
            f'<g transform="translate({bx} {height - 2})"><g class="blade{" blade2" if i % 2 else ""}">'
            f'<path d="M0 0 Q-5 -10 -8 -18 M0 0 Q1 -12 2 -22 M0 0 Q6 -9 9 -16"/></g></g>'
            for i, bx in enumerate((38, 96, 168, 242, 318, 394, 470, 546, 608))
        )
        fireflies = "".join(
            f'<circle class="firefly" cx="{fx}" cy="{fy}" r="2.2" style="animation-delay:{(i * 0.7) % 3:.1f}s"/>'
            for i, (fx, fy) in enumerate(((196, 26), (262, 32), (324, 24), (132, hill_y - 2), (350, hill_y - 4), (528, hill_y - 3)))
        )
        author_x = 32 if is_rtl else width - 32
        elements = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img">',
            f'<title>All systems healthy — {escape(plain_title)} — {escape(clean_author)}</title>',
            '<defs>'
            '<linearGradient id="sky-l" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#e0f2fe"/><stop offset="65%" stop-color="#ecfdf5"/><stop offset="100%" stop-color="#bbf7d0"/></linearGradient>'
            '<linearGradient id="sky-d" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#07131a"/><stop offset="65%" stop-color="#091d17"/><stop offset="100%" stop-color="#0f3322"/></linearGradient>'
            f'<clipPath id="st-clip"><rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="10"/></clipPath>'
            '</defs>',
            f'<style>{_GRASS_STYLE}</style>',
            f'<rect class="card" x="0.75" y="0.75" width="{width - 1.5}" height="{height - 1.5}" rx="10"/>',
            '<g clip-path="url(#st-clip)">',
            '<circle class="sun" cx="258" cy="24" r="14"/>',
            '<g class="cloud"><ellipse cx="204" cy="26" rx="22" ry="8"/><ellipse cx="218" cy="23" rx="14" ry="7"/></g>',
            '<g class="cloud2"><ellipse cx="316" cy="22" rx="20" ry="6.5"/><ellipse cx="330" cy="20" rx="12" ry="5.5"/></g>',
            f'<path class="hill1" d="M0 {hill_y + 2} Q160 {hill_y - 22} 330 {hill_y - 4} T{width} {hill_y - 8} L{width} {height} L0 {height} Z"/>',
            f'<path class="hill2" d="M0 {hill_y + 10} Q200 {hill_y - 12} 420 {hill_y + 6} T{width} {hill_y + 2} L{width} {height} L0 {height} Z"/>',
            f'<path class="hill3" d="M0 {height - 12} Q180 {height - 22} 360 {height - 10} T{width} {height - 14} L{width} {height} L0 {height} Z"/>',
            blades,
            f'<circle class="flower" cx="92" cy="{height - 12}" r="2.6"/><circle class="flower2" cx="274" cy="{height - 10}" r="2.6"/>'
            f'<circle class="flower" cx="468" cy="{height - 13}" r="2.6"/><circle class="flower2" cx="566" cy="{height - 10}" r="2.6"/>',
            fireflies,
            '</g>',
            '<circle class="dot" cx="24" cy="23" r="4.5"/>',
            '<text class="hdr" x="35" y="27">SYSTEMS ONLINE</text>',
            _render_chips(subsystems, error_mode=False, width=width),
            f'<rect class="glass" x="18" y="44" width="{width - 36}" height="{panel_h}" rx="8"/>',
            *lines_svg,
            _render_author_el(clean_author, x=author_x, y=author_y, is_rtl=is_rtl, max_px=560.0),
            "</svg>",
        ]
    else:
        lines_svg, plain_title, is_rtl, end_y = _render_quote_lines(
            clean_quote, width=width, text_x=32, start_y=76, max_chars=60, max_px=540.0, fit_px=568,
        )
        author_y = end_y + 22
        panel_h = author_y - 50 + 12
        diag_y = 50 + panel_h + 10
        height = diag_y + 34
        stripes = "".join(
            f'<polygon class="hazard-stripe" points="{x},0 {x + 12},0 {x + 4},8 {x - 8},8"/>'
            for x in range(-28, width + 56, 28)
        )
        summary = " · ".join(errors[:3]) + (f" (+{len(errors) - 3} more)" if len(errors) > 3 else "")
        diag_line = aq._truncate_width(f"ERR: {summary or 'system integrity check failed'}", 92, max_px=584.0, font_px=10.5)
        author_x = 32 if is_rtl else width - 32
        elements = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img">',
            f'<title>SYSTEM ALERT ({escape(summary or "error")}) — {escape(plain_title)} — {escape(clean_author)}</title>',
            f'<defs><clipPath id="err-clip"><rect x="2" y="2" width="{width - 4}" height="{height - 4}" rx="9"/></clipPath></defs>',
            f'<style>{_ERROR_STYLE}</style>',
            f'<rect class="card" x="1" y="1" width="{width - 2}" height="{height - 2}" rx="10"/>',
            '<g clip-path="url(#err-clip)">',
            f'<rect class="hazard-bg" x="0" y="0" width="{width}" height="8"/>',
            f'<g class="hazard-track">{stripes}</g>',
            f'<rect class="hazard-bg" x="0" y="{height - 8}" width="{width}" height="8"/>',
            f'<g transform="translate(0 {height - 8})"><g class="hazard-track">{stripes}</g></g>',
            '</g>',
            '<circle class="beacon" cx="24" cy="28" r="4.5"/>',
            '<g transform="translate(34 20)"><g class="warn-tri"><polygon points="8,0 16,14 0,14"/><text class="warn-bang" x="8" y="12.5" text-anchor="middle">!</text></g></g>',
            '<text class="hdr" x="56" y="32">SYSTEM ALERT</text>',
            _render_chips(subsystems, error_mode=True, width=width).replace('y="14"', 'y="18"').replace('y="26.5"', 'y="30.5"'),
            f'<rect class="panel" x="18" y="50" width="{width - 36}" height="{panel_h}" rx="8"/>',
            *lines_svg,
            _render_author_el(clean_author, x=author_x, y=author_y, is_rtl=is_rtl, max_px=560.0),
            f'<rect class="diag-bg" x="18" y="{diag_y}" width="{width - 36}" height="20" rx="5"/>',
            f'<text class="diag-txt" x="28" y="{diag_y + 13.5}">{escape(diag_line)}</text>',
            "</svg>",
        ]

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(("\n".join(elements) + "\n").encode("utf8"))
    return output_path


def _fetch_workflow_conclusions(repo):
    """Best-effort check of latest main-branch run conclusion for generator workflows."""
    if not repo or not (os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")):
        return {}
    out = {}
    for wf_name in WORKFLOW_SUBSYSTEM:
        proc = subprocess.run(
            ["gh", "api", f"repos/{repo}/actions/workflows/{wf_name}/runs?branch=main&status=completed&per_page=1",
             "--jq", ".workflow_runs[0].conclusion // empty"],
            capture_output=True, text=True,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            out[wf_name] = proc.stdout.strip()
    return out


def _pick_status_quote(ok, ai_archive_raw, rng=None):
    rng = rng or random
    if not ok:
        return rng.choice(ERROR_CHAOS_QUOTES)
    if ai_archive_raw:
        try:
            items = json.loads(ai_archive_raw)
            usable = [
                (str(c[0]), str(c[1]))
                for c in items
                if isinstance(c, list) and len(c) >= 2 and isinstance(c[0], str) and c[0].strip()
                and aq.split_qa_quote(c[0]) is None
            ]
            if usable:
                return rng.choice(usable)
        except ValueError:
            pass
    return rng.choice(HEALTHY_FALLBACK_QUOTES)


def main():
    readme = (ROOT / "README.md").read_text(encoding="utf8")
    workflows_text = "".join(p.read_text(encoding="utf8") for p in (ROOT / ".github" / "workflows").glob("*.yml"))
    found = image_check.images(readme)
    branches = sorted({branch for branch, _ in found} | {"ai-quote-output"})
    for branch in branches:
        image_check.git("fetch", "--quiet", "--depth=1", "origin", f"+refs/heads/{branch}:refs/remotes/origin/{branch}")
    now = time.time()

    def age(branch):
        log = image_check.git("log", "-1", "--format=%ct", f"refs/remotes/origin/{branch}")
        return int(now - int(log.stdout)) if log.returncode == 0 and log.stdout.strip() else None

    def read(branch, path):
        show = image_check.git("show", f"refs/remotes/origin/{branch}:{path}")
        return show.stdout if show.returncode == 0 else None

    ai_status_raw = read("ai-quote-output", "images/ai-quote-status.json")
    ai_archive_raw = read("ai-quote-output", "images/ai-quotes.json")
    wf_conclusions = _fetch_workflow_conclusions(os.environ.get("GITHUB_REPOSITORY", ""))
    health = collect_health(
        readme,
        workflows_text,
        read_branch=read,
        age_branch=age,
        ai_status_raw=ai_status_raw,
        ai_archive_raw=ai_archive_raw,
        workflow_conclusions=wf_conclusions,
    )
    quote, author = _pick_status_quote(health["ok"], ai_archive_raw)
    render_status_svg(health, quote, author, SVG_PATH)
    JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    JSON_PATH.write_text(json.dumps({
        "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)),
        "ok": health["ok"],
        "subsystems": health["subsystems"],
        "errors": health["errors"],
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    if health["ok"]:
        print(f"::notice::All {len(found)} README images and generators are healthy.")
    else:
        for line in health["errors"]:
            print(f"::error::{line}")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf8") as out_f:
            print(f"has_error={'false' if health['ok'] else 'true'}", file=out_f)
    return 0


if __name__ == "__main__":
    sys.exit(main())
