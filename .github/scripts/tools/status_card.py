"""System-health integrity checker & animated Meadow (Sun/Moon), Volcanic Lava, and Literal Hell SVG card renderer."""

import json
import os
import random
import subprocess
import sys
import time
from datetime import datetime, timezone
from difflib import SequenceMatcher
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
QUOTES_PATH = Path("images/status-quotes.json")
STATUS_REF = "refs/remotes/origin/status-output"
HEALTHY_AI_INTERVAL_SECONDS = 24 * 3600  # calm 1x/day healthy meadow meme refresh when all 4 pass
ERROR_AI_INTERVAL_SECONDS = 4 * 3600     # fresh combo roast every scheduled outage run (6h) until recovery
MAX_STATUS_POOL = 24
MAX_COMBO_POOL = 12
AI_GEN_STALE_FLOOR_SECONDS = 48 * 3600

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
CI_WORKFLOWS = ("pages.yml", "codeql")
IGNORED_WORKFLOWS = frozenset({"image-check.yml", "db-check.yml"})
_CODEQL_PATH = "dynamic/github-code-scanning/codeql"
SUBSYSTEM_LABELS = (
    ("ai", "AI"),
    ("metrics", "STATS"),
    ("pet", "PET"),
    ("pacman", "PACMAN"),
    ("ci", "CI"),
)
_SUBSYSTEM_LABEL_MAP = dict(SUBSYSTEM_LABELS)
_NON_SIGNAL_CONCLUSIONS = frozenset({"skipped", "cancelled", "neutral", ""})
_PR_EVENTS = frozenset({"pull_request", "pull_request_target", "merge_group"})
_WAKATIME_ERROR_MARKERS = (
    "WakaTime access expired or unauthorized",
    "WakaTime unavailable",
    "Waiting for WakaTime access.",
    "Waiting for recorded coding activity.",
)

# Built-in multilingual memes celebrating all 5 systems (AI, STATS, PET, PACMAN, CI) running smoothly in the Sun/Moon meadow.
HEALTHY_SYSTEM_QUOTES = (
    (
        "Cả cánh đồng cỏ xanh mướt, năm dây chuyền AI, Thống Kê, Thú Cưng, Pac-Man và CI chạy êm ru như mèo ngủ trưa 🌿🐱",
        "Người Gác Thảo Nguyên (5/5 Ổn Định)",
    ),
    (
        "草原の風がそよぎ、テストもビルドもカード生成機もピカチュウも仲良く昼寝しながら全５系統が完璧稼働中です 🌿⚡",
        "草原の番人 (全5系統正常)",
    ),
    (
        "푸른 초원 위로 자동화 파이프라인과 메인 CI 테스트 다섯 개가 연기 하나 없이 평화롭게 순항 중입니다 🌿✨",
        "초원 감시자 (전 시스템 정상)",
    ),
    (
        "На зеленому лузі всі п'ять конвеєрів і тести CI муркочуть тихіше за кота, жодна картка не згоріла за ніч 🌿🐉",
        "Вартовий Лугу (5/5 Працює)",
    ),
    (
        "Los cinco engranajes y las pruebas de CI giran en la pradera serena mientras el ventilador descansa en paz 🌿🌙",
        "Guardián del Prado (Sistema Verde)",
    ),
    (
        "في المرج الأخضر تعمل كل الأنظمة الخمسة واختبارات البناء بسلاسة تامة والقطة نائمة فوق الخادم بسلام 🌿🐱",
        "راعي المرج (كل الأنظمة سليمة)",
    ),
    (
        "青青草原微风吹拂，五条自动化流水线连同主分支测试全线绿灯，显卡今天终于不用烤肉了 🌿🖥️",
        "草原巡检猫 (5/5 全绿)",
    ),
)

# Built-in multilingual volcanic lava memes used when AI itself is down (1-3 subsystems failed) or as combo fallback.
ERROR_CHAOS_QUOTES = (
    (
        "Dung nham tràn ngập phòng máy chủ, con Pikachu trực ca vừa làm rơi cầu dao tổng xuống miệng núi lửa 🌋🔥",
        "Trực Ban Núi Lửa (Cảnh Báo Dung Nham)",
    ),
    (
        "溶岩警報発令！サーバー室がマグマ温泉に変わり、自動生成パイプラインが布団へ避難した 🌋🔥",
        "火山監視猫 (システム警報)",
    ),
    (
        "용암 경보 발령! 자동화 파이프라인이 그래픽카드 위에서 라면을 끓이다가 마그마에 빠졌습니다 🌋⚡",
        "화산 경보 요원 (시스템 점검)",
    ),
    (
        "Вулканічна тривога! Хтось висмикнув кабель живлення заради тостера, і картки попливли у лаві 🌋🐉",
        "Сирена Кратера (Збій Системи)",
    ),
    (
        "¡Alerta volcánica! Los hámsters del servidor declararon huelga y dejaron el panel hirviendo en magma 🌋💀",
        "Inspector de Lava (Fallo Crítico)",
    ),
    (
        "إنذار بركاني! سقطت البطاقات الآلية في نهر الحمم بينما القطة تضغط زر إعادة التشغيل بلا توقف 🌋🐱",
        "حارس البركان (عطل فوري)",
    ),
    (
        "岩浆警报拉响！自动化流水线在半夜集体掉进火山口，显卡风扇已经熔化成铁水 🌋🖥️",
        "熔岩巡检员 (故障警报)",
    ),
)

# Built-in multilingual + Vietnamese LITERAL HELL memes for total 5/5 apocalypse (AI + STATS + PET + PACMAN + CI all down!).
HELL_APOCALYPSE_QUOTES = (
    (
        "Cả năm hệ thống AI, Thống Kê, Thú Cưng, Pac-Man và CI đồng loạt rớt xuống địa ngục tầng thứ chín, còn mỗi dòng chữ này sống sót 🔥💀",
        "Chúa Tể Địa Ngục (Sập Toàn Tập 5/5)",
    ),
    (
        "Máy chủ bốc hơi cả năm hướng, CI đỏ rực còn địa ngục mở cổng đón luôn cả đống workflow nên thẻ dự phòng phải cầm đinh ba gánh kèo 🔱🔥",
        "Trực Ban Âm Phủ (Mất Sạch 5/5)",
    ),
    (
        "全５システム同時崩壊！AIも統計もペットもパックマンもCIも仲良く地獄の業火へダイブしました 🔥💀",
        "冥界サーバー管理人 (完全壊滅 5/5)",
    ),
    (
        "전 시스템 5/5 완전 멸망! 파이프라인과 메인 CI 다섯 개가 사이좋게 지옥 불구덩이에서 바비큐 파티를 열었습니다 🔥💀",
        "지옥 관제탑 (전면 마비)",
    ),
    (
        "¡Apocalipsis total 5/5! Cayeron la IA, estadísticas, mascota, Pac-Man y CI directo al abismo infernal 🔥🔱",
        "Guardián del Inframundo (Caída Total)",
    ),
    (
        "انهيار شامل خمسة من خمسة! سقطت كل الأنظمة والاختبارات معًا في الجحيم الحرفي ولم يبقَ سوى هذا الإنذار يصرخ وسط اللهب 🔥💀",
        "حارس الهاوية (انهيار كلي)",
    ),
    (
        "五大系统全军覆没！AI、统计、电子宠物、吃豆人和主分支CI手拉手跳进地狱熔炉，机房彻底升天 🔥💀",
        "地狱值班员 (5/5 全灭)",
    ),
)

HEALTHY_FALLBACK_QUOTES = HEALTHY_SYSTEM_QUOTES  # backwards-compatible alias

_STATUS_PROMPTS = dict(aq._CFG.get("status_prompts") or {})

_SANS = (
    "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans', 'Noto Sans Tamil', "
    "'Noto Sans Myanmar', 'Myanmar Text', 'Nirmala UI', 'Noto Sans Arabic', Tahoma, "
    "'PingFang SC', 'Microsoft YaHei', 'Noto Sans CJK SC', 'Noto Sans JP', 'Malgun Gothic', "
    "'Apple Color Emoji', 'Segoe UI Emoji', 'Noto Color Emoji', 'Segoe UI Symbol', sans-serif"
)
_MONO = "ui-monospace, 'Cascadia Code', Consolas, 'Liberation Mono', monospace"

# Theme 1: SYSTEMS ONLINE — Daytime Sun Meadow (light) <-> Moonlit Starfield Meadow (dark)
_GRASS_STYLE = f"""
.card {{ fill: url(#sky-l); stroke: #86efac; stroke-width: 1.5 }}
.glass {{ fill: #ffffff; fill-opacity: 0.90; stroke: #bbf7d0; stroke-width: 1 }}
.cloud {{ fill: #ffffff; fill-opacity: 0.88; animation: drift 18s ease-in-out infinite alternate }}
.cloud2 {{ fill: #ffffff; fill-opacity: 0.72; animation: drift 24s ease-in-out -7s infinite alternate }}
.sun-halo {{ fill: #fde047; opacity: 0.28 }}
.sun {{ fill: #facc15; opacity: 0.95 }}
.sun-rays {{ stroke: #eab308; stroke-width: 1.6; stroke-linecap: round; opacity: 0.75; transform-box: fill-box; transform-origin: center; animation: sunspin 28s linear infinite }}
.moon, .stars {{ opacity: 0 }}
.hill1 {{ fill: #86efac }}
.hill2 {{ fill: #4ade80 }}
.hill3 {{ fill: #22c55e }}
.blade {{ stroke: #15803d; stroke-width: 1.9; stroke-linecap: round; fill: none; transform-box: fill-box; transform-origin: bottom center; animation: sway 3.4s ease-in-out infinite alternate }}
.blade2 {{ animation-delay: -1.5s; stroke: #166534 }}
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
@keyframes sunspin {{ 0% {{ transform: rotate(0deg) }} 100% {{ transform: rotate(360deg) }} }}
@keyframes sway {{ 0% {{ transform: rotate(-6deg) }} 100% {{ transform: rotate(7deg) }} }}
@keyframes pulse {{ 0%, 100% {{ opacity: 1 }} 50% {{ opacity: 0.42 }} }}
@keyframes twinkle {{ 0%, 100% {{ opacity: 0.30 }} 50% {{ opacity: 1 }} }}
@keyframes glow {{ 0%, 100% {{ opacity: 0.16; transform: translateY(0) }} 50% {{ opacity: 0.95; transform: translateY(-6px) }} }}
@media (prefers-color-scheme: dark) {{
  .card {{ fill: url(#sky-d); stroke: #238636 }}
  .glass {{ fill: #0a1218; fill-opacity: 0.86; stroke: #1e4d38 }}
  .cloud, .cloud2, .sun, .sun-halo, .sun-rays {{ opacity: 0 }}
  .moon {{ opacity: 1 }}
  .moon-halo {{ fill: #fef08a; opacity: 0.16 }}
  .moon-body {{ fill: #fef3c7 }}
  .stars {{ opacity: 1 }}
  .star {{ fill: #e2e8f0; animation: twinkle 3.2s ease-in-out infinite }}
  .star-warm {{ fill: #fde68a }}
  .hill1 {{ fill: #0c3322 }}
  .hill2 {{ fill: #10452d }}
  .hill3 {{ fill: #155736 }}
  .blade {{ stroke: #4ade80 }}
  .blade2 {{ stroke: #22c55e }}
  .flower {{ fill: #fda4af; opacity: 0.72 }}
  .flower2 {{ fill: #fde047; opacity: 0.78 }}
  .firefly {{ fill: #bef264; animation: glow 3.4s ease-in-out infinite }}
  .dot {{ fill: #4ade80 }}
  .hdr {{ fill: #86efac }}
  .chip-bg {{ fill: #0d2a1b; stroke: #238636 }}
  .chip-txt {{ fill: #86efac }}
  .q {{ fill: #e6edf3 }}
  .code {{ fill: #ffa657 }}
  .author {{ fill: #86efac }}
}}
@media (prefers-reduced-motion: reduce) {{ .cloud, .cloud2, .sun-rays, .blade, .blade2, .dot, .star, .firefly {{ animation: none }} }}
"""

# Theme 2: LAVA ALERT (1-3 subsystems down) — Volcanic Magma Caldera (light & dark)
_LAVA_STYLE = f"""
.card {{ fill: url(#lava-sky-l); stroke: #ea580c; stroke-width: 1.8 }}
.panel {{ fill: #ffffff; fill-opacity: 0.93; stroke: #fb923c; stroke-width: 1 }}
.peak {{ fill: #9a3412; opacity: 0.34 }}
.peak2 {{ fill: #7c2d12; opacity: 0.45 }}
.lava-back {{ fill: #dc2626; opacity: 0.82; animation: flow 9s ease-in-out infinite alternate }}
.lava-front {{ fill: url(#magma-l); animation: flow2 6.5s ease-in-out infinite alternate }}
.lava-vein {{ stroke: #fef08a; stroke-width: 1.6; stroke-linecap: round; fill: none; opacity: 0.78; animation: flow2 6.5s ease-in-out infinite alternate }}
.bubble {{ fill: #fde047; stroke: #ea580c; stroke-width: 1; animation: pop 2.8s ease-in-out infinite }}
.ember {{ fill: #f97316; animation: rise 3.6s ease-out infinite }}
.icon-flame-outer {{ fill: #ea580c }}
.icon-flame-inner {{ fill: #fde047 }}
.beacon {{ fill: #ea580c; animation: pulse 1.2s ease-in-out infinite }}
.hdr {{ font: 800 11px {_MONO}; fill: #9a3412; letter-spacing: .06em }}
.chip-ok-bg {{ fill: #dcfce7; stroke: #86efac; stroke-width: 1 }}
.chip-ok-txt {{ font: 700 9.5px {_MONO}; fill: #166534 }}
.chip-bad-bg {{ fill: #dc2626; stroke: #991b1b; stroke-width: 1 }}
.chip-bad-txt {{ font: 800 9.5px {_MONO}; fill: #ffffff }}
.q {{ font: 700 15px {_SANS}; fill: #431407 }}
.q.upright {{ font-style: normal }}
.code {{ font: normal 600 13.5px {_MONO}; fill: #9a3412 }}
.author {{ font: 600 12.5px {_SANS}; fill: #c2410c }}
.diag-bg {{ fill: #ffedd5; stroke: #fdba74; stroke-width: 1 }}
.diag-txt {{ font: 700 10.5px {_MONO}; fill: #9a3412 }}
@keyframes flow {{ 0% {{ transform: translateX(-14px) }} 100% {{ transform: translateX(14px) }} }}
@keyframes flow2 {{ 0% {{ transform: translateX(12px) }} 100% {{ transform: translateX(-12px) }} }}
@keyframes pop {{ 0%, 100% {{ opacity: 0.25; transform: translateY(2px) }} 50% {{ opacity: 0.95; transform: translateY(-4px) }} }}
@keyframes rise {{ 0% {{ opacity: 0; transform: translateY(6px) }} 25% {{ opacity: 0.95 }} 100% {{ opacity: 0; transform: translateY(-28px) }} }}
@keyframes pulse {{ 0%, 100% {{ opacity: 1 }} 50% {{ opacity: 0.35 }} }}
@media (prefers-color-scheme: dark) {{
  .card {{ fill: url(#lava-sky-d); stroke: #f97316 }}
  .panel {{ fill: #160805; fill-opacity: 0.90; stroke: #c2410c }}
  .peak {{ fill: #290d07; opacity: 0.92 }}
  .peak2 {{ fill: #3f1309; opacity: 0.95 }}
  .lava-back {{ fill: #b91c1c; opacity: 0.90 }}
  .lava-front {{ fill: url(#magma-d) }}
  .lava-vein {{ stroke: #fde047; opacity: 0.9 }}
  .bubble {{ fill: #fef08a; stroke: #f97316 }}
  .ember {{ fill: #fdba74 }}
  .icon-flame-outer {{ fill: #fb923c }}
  .icon-flame-inner {{ fill: #fef08a }}
  .beacon {{ fill: #fb923c }}
  .hdr {{ fill: #fdba74 }}
  .chip-ok-bg {{ fill: #0d2a1b; stroke: #238636 }}
  .chip-ok-txt {{ fill: #86efac }}
  .chip-bad-bg {{ fill: #b91c1c; stroke: #fb923c }}
  .chip-bad-txt {{ fill: #ffffff }}
  .q {{ fill: #fff7ed }}
  .code {{ fill: #fde047 }}
  .author {{ fill: #fdba74 }}
  .diag-bg {{ fill: #2b0f07; stroke: #c2410c }}
  .diag-txt {{ fill: #fed7aa }}
}}
@media (prefers-reduced-motion: reduce) {{ .lava-back, .lava-front, .lava-vein, .bubble, .ember, .beacon {{ animation: none }} }}
"""

# Theme 3: LITERAL HELL (4/4 subsystems down!) — Abyssal Inferno with Blood Eclipse & Roaring Hellfire
_HELL_STYLE = f"""
.card {{ fill: url(#hell-sky); stroke: #ef4444; stroke-width: 2 }}
.panel {{ fill: #0c0204; fill-opacity: 0.90; stroke: #dc2626; stroke-width: 1.2 }}
.eclipse-aura {{ fill: #ef4444; opacity: 0.30; animation: pulse 2.4s ease-in-out infinite }}
.eclipse-ring {{ fill: none; stroke: #fca5a5; stroke-width: 1.6; opacity: 0.9 }}
.eclipse-core {{ fill: #070103 }}
.crag {{ fill: #180307 }}
.flame-back {{ fill: #b91c1c; opacity: 0.90; transform-box: fill-box; transform-origin: bottom center; animation: lick 2.4s ease-in-out infinite alternate }}
.flame-mid {{ fill: #ea580c; opacity: 0.92; transform-box: fill-box; transform-origin: bottom center; animation: lick2 1.9s ease-in-out infinite alternate }}
.flame-core {{ fill: #facc15; opacity: 0.88; transform-box: fill-box; transform-origin: bottom center; animation: lick 1.5s ease-in-out -0.6s infinite alternate }}
.cinder {{ fill: #fde047; animation: rise 3.0s ease-out infinite }}
.cinder2 {{ fill: #f87171; animation: rise 3.8s ease-out -1.4s infinite }}
.trident {{ stroke: #fde047; stroke-width: 1.7; stroke-linecap: round; stroke-linejoin: round; fill: none }}
.beacon {{ fill: #ef4444; animation: pulse 0.9s ease-in-out infinite }}
.hdr {{ font: 800 11.5px {_MONO}; fill: #fde047; letter-spacing: .07em }}
.chip-bad-bg {{ fill: #991b1b; stroke: #f87171; stroke-width: 1 }}
.chip-bad-txt {{ font: 800 9.5px {_MONO}; fill: #fef2f2 }}
.q {{ font: 700 15px {_SANS}; fill: #fef2f2 }}
.q.upright {{ font-style: normal }}
.code {{ font: normal 600 13.5px {_MONO}; fill: #fde047 }}
.author {{ font: 600 12.5px {_SANS}; fill: #fcd34d }}
.diag-bg {{ fill: #240609; stroke: #b91c1c; stroke-width: 1 }}
.diag-txt {{ font: 700 10.5px {_MONO}; fill: #fecaca }}
@keyframes lick {{ 0% {{ transform: scaleY(0.92) skewX(-2deg) }} 100% {{ transform: scaleY(1.08) skewX(2deg) }} }}
@keyframes lick2 {{ 0% {{ transform: scaleY(1.06) skewX(2.5deg) }} 100% {{ transform: scaleY(0.90) skewX(-2.5deg) }} }}
@keyframes rise {{ 0% {{ opacity: 0; transform: translateY(6px) }} 20% {{ opacity: 0.95 }} 100% {{ opacity: 0; transform: translateY(-34px) }} }}
@keyframes pulse {{ 0%, 100% {{ opacity: 1 }} 50% {{ opacity: 0.35 }} }}
@media (prefers-reduced-motion: reduce) {{ .eclipse-aura, .flame-back, .flame-mid, .flame-core, .cinder, .cinder2, .beacon {{ animation: none }} }}
"""


def _parse_iso_utc(raw):
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        return datetime.fromisoformat(raw.strip().replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def _workflow_subsystem(wf_name):
    """Map a workflow key (`pages.yml`, `codeql`, `metrics.yml`, etc.) to its status subsystem (None if ignored)."""
    key = str(wf_name or "").strip()
    if not key or key in IGNORED_WORKFLOWS:
        return None
    if key in WORKFLOW_SUBSYSTEM:
        return WORKFLOW_SUBSYSTEM[key]
    if key in CI_WORKFLOWS or key.endswith((".yml", ".yaml")):
        return "ci"
    return None


def _normalize_workflow_key(path):
    """Normalize a GitHub Actions run `path` into a short monitored key, or None if not monitored."""
    raw = str(path or "").strip()
    if raw == _CODEQL_PATH:
        return "codeql"
    if raw.startswith(".github/workflows/"):
        name = Path(raw).name
        return None if name in IGNORED_WORKFLOWS else name
    return None


def is_main_branch_run(run, repo=None):
    """True iff `run` belongs to the target repository's `main` branch (never a fork/PR run)."""
    if not isinstance(run, dict):
        return False
    event = str(run.get("event") or "").strip().lower()
    if event in _PR_EVENTS:
        return False
    head_branch = str(run.get("head_branch") or "").strip()
    if head_branch and head_branch != "main":
        return False
    if repo:
        head_repo = run.get("head_repository")
        if isinstance(head_repo, dict):
            full_name = str(head_repo.get("full_name") or "").strip()
            if full_name and full_name.casefold() != str(repo).strip().casefold():
                return False
    return True


def extract_workflow_conclusions(runs, *, repo=None, is_gate_only=None):
    """Group main-branch completed workflow runs (from a single API page) into `{wf_key: latest_conclusion}`."""
    grouped = {}
    for run in runs or ():
        if not is_main_branch_run(run, repo=repo):
            continue
        key = _normalize_workflow_key(run.get("path"))
        if key:
            grouped.setdefault(key, []).append(run)
    out = {}
    for key, wf_runs in grouped.items():
        concl = pick_latest_meaningful_conclusion(wf_runs, is_gate_only=is_gate_only)
        if concl:
            out[key] = concl
    return out


def failure_combo_info(subsystems):
    """Return `(combo_key, failed_labels, working_labels, failed_count)` for all monitored subsystems."""
    subs = subsystems or {}
    failed_keys = [k for k, _ in SUBSYSTEM_LABELS if not subs.get(k, True)]
    failed_labels = [_SUBSYSTEM_LABEL_MAP[k] for k in failed_keys]
    working_labels = [lbl for k, lbl in SUBSYSTEM_LABELS if subs.get(k, True)]
    return "+".join(sorted(failed_keys)), failed_labels, working_labels, len(failed_keys)


def status_theme(health):
    """Return `'grass'` (0 down), `'hell'` (all 5/5 down), or `'lava'` (1-4 down)."""
    if health.get("ok"):
        return "grass"
    _, _, _, failed_count = failure_combo_info(health.get("subsystems"))
    if failed_count >= len(SUBSYSTEM_LABELS):
        return "hell"
    return "lava"


def inspect_card_content(branch, path, data):
    """Detect soft degradation markers inside otherwise well-formed SVGs (WakaTime, Rank, Overview)."""
    if not data:
        return None
    text = data.decode("utf8", "ignore") if isinstance(data, (bytes, bytearray)) else str(data)
    if branch == "metrics-output":
        if path.endswith("metrics-overview.svg") and 'class="error"' in text:
            return "metrics-overview.svg: lowlighter plugin error"
        if path.endswith("metrics-activity.svg") and "Rank unknown" in text:
            return "metrics-activity.svg: GitHub README rank unknown"
        if path.endswith("metrics-wakatime.svg"):
            for marker in _WAKATIME_ERROR_MARKERS:
                if marker in text:
                    return f"metrics-wakatime.svg: {marker.rstrip('.')}"
    return None


def collect_health(
    readme,
    workflows_text,
    *,
    read_branch,
    age_branch,
    ai_status_raw=None,
    ai_archive_raw=None,
    pet_state_raw=None,
    workflow_conclusions=None,
    now_utc=None,
    require_json=False,
):
    """Aggregate README image freshness/XML checks, card content checks, AI telemetry, and workflow runs."""
    subsystems = {key: True for key, _ in SUBSYSTEM_LABELS}
    errors = []
    now_dt = now_utc or datetime.now(timezone.utc)

    found = image_check.images(readme)
    allowed = image_check.limits(workflows_text)
    for problem in image_check.problems(found, allowed, read_branch, age_branch):
        errors.append(problem)
        prefix = problem.split(":", 1)[0].split("/", 1)[0].strip()
        sub = BRANCH_SUBSYSTEM.get(prefix)
        if sub:
            subsystems[sub] = False

    # Deep card-content checks (catches WakaTime token/auth expiry, Rank unknown, lowlighter plugin errors).
    for branch, path in found:
        if age_branch(branch) is None:
            continue
        soft_err = inspect_card_content(branch, path, read_branch(branch, path))
        if soft_err:
            sub = BRANCH_SUBSYSTEM.get(branch)
            if sub:
                subsystems[sub] = False
            errors.append(soft_err)

    if pet_state_raw is not None or (require_json and age_branch("pet-output") is not None):
        try:
            pet_doc = json.loads(pet_state_raw)
            if not isinstance(pet_doc, dict) or "xp" not in pet_doc:
                raise ValueError("missing xp")
        except (ValueError, TypeError):
            subsystems["pet"] = False
            errors.append("pet-output: pet.json unreadable or corrupt")

    if ai_archive_raw is not None or (require_json and age_branch("ai-quote-output") is not None):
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
            else:
                last_ok_dt = _parse_iso_utc(st.get("last_api_ok_utc"))
                stride_h = max(1, int(st.get("stride_hours") or 8))
                max_age = max(4 * stride_h * 3600, AI_GEN_STALE_FLOOR_SECONDS)
                if last_ok_dt is not None and (now_dt - last_ok_dt).total_seconds() > max_age:
                    subsystems["ai"] = False
                    hours = int((now_dt - last_ok_dt).total_seconds() // 3600)
                    errors.append(f"ai-quote: no fresh AI generation in {hours}h")
        except (ValueError, TypeError):
            subsystems["ai"] = False
            errors.append("ai-quote-output: ai-quote-status.json invalid")

    for wf_name, conclusion in sorted((workflow_conclusions or {}).items()):
        sub = _workflow_subsystem(wf_name)
        if sub is None:
            continue
        if conclusion in ("failure", "timed_out"):
            subsystems[sub] = False
            errors.append(f"{wf_name}: last run {conclusion}")

    return {
        "ok": len(errors) == 0,
        "subsystems": subsystems,
        "errors": errors,
    }


def load_status_quotes(raw=None):
    """Load persisted status-meme pools (`healthy` + per-failure `combos`) from status-output."""
    doc = {
        "healthy": [],
        "combos": {},
        "last_healthy_gen_utc": None,
        "last_error_gen_utc": None,
        "last_error_combo": None,
    }
    if not raw:
        return doc
    try:
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            return doc
        items = parsed.get("healthy")
        if isinstance(items, list):
            doc["healthy"] = [
                [str(c[0]).strip(), str(c[1]).strip()]
                for c in items
                if isinstance(c, (list, tuple)) and len(c) >= 2 and str(c[0]).strip() and str(c[1]).strip()
            ][-MAX_STATUS_POOL:]
        combos = parsed.get("combos")
        if isinstance(combos, dict):
            for combo_key, entries in combos.items():
                if isinstance(combo_key, str) and combo_key.strip() and isinstance(entries, list):
                    cleaned = [
                        [str(c[0]).strip(), str(c[1]).strip()]
                        for c in entries
                        if isinstance(c, (list, tuple)) and len(c) >= 2 and str(c[0]).strip() and str(c[1]).strip()
                    ][-MAX_COMBO_POOL:]
                    if cleaned:
                        doc["combos"][combo_key.strip()] = cleaned
        for stamp_key in ("last_healthy_gen_utc", "last_error_gen_utc"):
            stamp = parsed.get(stamp_key)
            if isinstance(stamp, str) and _parse_iso_utc(stamp) is not None:
                doc[stamp_key] = stamp
        last_combo = parsed.get("last_error_combo")
        if isinstance(last_combo, str) and last_combo.strip():
            doc["last_error_combo"] = last_combo.strip()
    except (ValueError, TypeError):
        return doc
    return doc


def _fetch_status_meme(prompt_kind, history, *, user_vars=None, rng=None):
    """Generate one multilingual status meme using Groq/OpenRouter (never raises)."""
    prof = _STATUS_PROMPTS.get(prompt_kind)
    if not prof:
        return None
    rng = rng or random
    groq_key = (os.environ.get("GROK_API_KEY") or os.environ.get("GROQ_API_KEY") or "").strip()
    openrouter_key = (os.environ.get("OPENROUTER_API_KEY") or "").strip()
    if not groq_key and not openrouter_key:
        return None
    user_prompt = prof["user_prompt"]
    if user_vars:
        for k, v in user_vars.items():
            user_prompt = user_prompt.replace("{" + k + "}", str(v))
    candidates = []
    if groq_key:
        for model, extra in aq._resolve_groq_models(groq_key):
            candidates.append(("groq", aq.GROQ_URL, groq_key, model, extra))
    if openrouter_key:
        candidates.append((
            "openrouter", aq.OPENROUTER_URL, openrouter_key, "openrouter/free",
            {"max_tokens": aq.OPENROUTER_MAX_TOKENS, "reasoning": {"effort": "low"}},
        ))
    rng.shuffle(candidates)
    recent = list(history)[-12:]
    for name, url, key, model, extra in candidates:
        try:
            q, a = aq.call_provider(
                name, url, key, model, extra, recent,
                system_prompt=prof["system_prompt"], user_prompt=user_prompt,
            )
            if aq.split_qa_quote(q) is None:
                norm = aq.comparable_quote(q)
                if any(SequenceMatcher(None, norm, aq.comparable_quote(old)).ratio() >= 0.86 for old in history):
                    raise ValueError("Repeated status meme")
                return (q, a)
        except Exception as err:
            print(f"::warning::Status meme ({prompt_kind}) via {name} ({model}) skipped: {type(err).__name__}")
    return None


def maybe_refresh_healthy_pool(pool_doc, now_utc, *, force=False, fetch_fn=None, rng=None):
    """Normally generate 1 fresh healthy meadow meme at most once every 24h when all 4 systems are online."""
    last_dt = _parse_iso_utc(pool_doc.get("last_healthy_gen_utc"))
    due = force or last_dt is None or (now_utc - last_dt).total_seconds() >= HEALTHY_AI_INTERVAL_SECONDS
    if not due:
        return None
    history = [c[0] for c in HEALTHY_SYSTEM_QUOTES] + [c[0] for c in pool_doc.get("healthy") or ()]
    fetcher = fetch_fn or (lambda k, h, uv=None: _fetch_status_meme(k, h, user_vars=uv, rng=rng))
    got = fetcher("healthy", history, None)
    if not got:
        return None
    q, a = got[0], got[1]
    seen = {aq.comparable_quote(c[0]) for c in HEALTHY_SYSTEM_QUOTES} | {aq.comparable_quote(c[0]) for c in pool_doc.get("healthy") or ()}
    if aq.comparable_quote(q) in seen:
        return None
    pool_doc["healthy"] = (list(pool_doc.get("healthy") or ()) + [[q, a]])[-MAX_STATUS_POOL:]
    pool_doc["last_healthy_gen_utc"] = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    return (q, a)


def maybe_generate_combo_error_meme(pool_doc, health, now_utc, *, force=False, fetch_fn=None, rng=None):
    """When non-AI subsystems fail while AI is alive, prompt AI to roast the exact broken-vs-working combo.

    Generates fresh roasts on an ongoing cadence (every 4h / every scheduled outage run, or immediately if the
    broken combo changes) until the outage resolves. Never calls AI when `subsystems['ai']` is False!
    """
    if health.get("ok"):
        return None
    subsystems = health.get("subsystems") or {}
    if not subsystems.get("ai", True):
        return None
    combo_key, failed_labels, working_labels, failed_count = failure_combo_info(subsystems)
    if not failed_labels or failed_count >= len(SUBSYSTEM_LABELS):
        return None

    last_dt = _parse_iso_utc(pool_doc.get("last_error_gen_utc"))
    combo_changed = combo_key != pool_doc.get("last_error_combo")
    due = force or combo_changed or last_dt is None or (now_utc - last_dt).total_seconds() >= ERROR_AI_INTERVAL_SECONDS
    if not due:
        return None

    combos = pool_doc.setdefault("combos", {})
    existing = list(combos.get(combo_key) or ())
    history = [c[0] for c in ERROR_CHAOS_QUOTES] + [c[0] for c in existing]
    details = "; ".join(str(e) for e in (health.get("errors") or ())[:3]) or "output branch check failed"
    user_vars = {
        "failed": ", ".join(failed_labels),
        "working": ", ".join(working_labels),
        "details": details[:220],
    }
    fetcher = fetch_fn or (lambda k, h, uv=None: _fetch_status_meme(k, h, user_vars=uv, rng=rng))
    got = fetcher("combo_error", history, user_vars)
    if not got:
        return None
    q, a = got[0], got[1]
    seen = {aq.comparable_quote(c[0]) for c in ERROR_CHAOS_QUOTES} | {aq.comparable_quote(c[0]) for c in existing}
    if aq.comparable_quote(q) in seen:
        return None
    combos[combo_key] = (existing + [[q, a]])[-MAX_COMBO_POOL:]
    pool_doc["last_error_gen_utc"] = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    pool_doc["last_error_combo"] = combo_key
    return (q, a)


def pick_status_quote(health, pool_doc=None, *, prev_quote="", fresh_quote=None, rng=None):
    """Select the quote matching current health regime:
    - Freshly generated combo/healthy meme for this run wins immediately.
    - All 4 healthy -> Sun/Moon meadow memes (`HEALTHY_SYSTEM_QUOTES` + saved `healthy`).
    - All 4 down (Literal Hell) -> `HELL_APOCALYPSE_QUOTES` + Vietnamese non-Q&A `FALLBACK_QUOTES`.
    - AI down (1-3 failed) -> built-in fallbacks only (`ERROR_CHAOS_QUOTES` + Vietnamese `FALLBACK_QUOTES`).
    - Non-AI failure (AI alive, e.g. within cooldown or transient API blip) -> cached combo memes first, then fallbacks.
    """
    if fresh_quote and fresh_quote[0]:
        return fresh_quote
    rng = rng or random
    doc = pool_doc or {}
    prev_key = aq.comparable_quote(prev_quote or "")
    non_qa_fallbacks = [(q, a) for q, a in aq.FALLBACK_QUOTES if aq.split_qa_quote(q) is None]

    if health.get("ok"):
        pool = list(HEALTHY_SYSTEM_QUOTES) + [(c[0], c[1]) for c in (doc.get("healthy") or ())]
    else:
        subsystems = health.get("subsystems") or {}
        combo_key, _, _, failed_count = failure_combo_info(subsystems)
        if failed_count >= len(SUBSYSTEM_LABELS):
            pool = list(HELL_APOCALYPSE_QUOTES) + non_qa_fallbacks
        elif not subsystems.get("ai", True):
            pool = list(ERROR_CHAOS_QUOTES) + non_qa_fallbacks
        else:
            combo_pool = [(c[0], c[1]) for c in ((doc.get("combos") or {}).get(combo_key) or ())]
            fresh_combo = [c for c in combo_pool if aq.comparable_quote(c[0]) != prev_key]
            if fresh_combo:
                return rng.choice(fresh_combo)
            pool = combo_pool + list(ERROR_CHAOS_QUOTES) + non_qa_fallbacks

    fresh = [c for c in pool if aq.comparable_quote(c[0]) != prev_key] or pool
    return rng.choice(fresh)


def _render_chips(subsystems, *, error_mode, width):
    chips = []
    x = width - 16
    for key, label in reversed(SUBSYSTEM_LABELS):
        ok = bool(subsystems.get(key, True))
        txt = f"{label} {'✓' if ok else '✗'}"
        w = max(42, int(round(len(txt) * 6.4 + 12)))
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
        x -= 5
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
    """Render Sun/Moon Grass Meadow (`grass`), Volcanic Lava (`lava`), or Literal Hell (`hell`, 4/4 down)."""
    width = 640
    theme = status_theme(health)
    subsystems = health.get("subsystems") or {}
    errors = list(health.get("errors") or ())
    _, _, _, failed_count = failure_combo_info(subsystems)
    default_pool = (
        HEALTHY_SYSTEM_QUOTES if theme == "grass"
        else HELL_APOCALYPSE_QUOTES if theme == "hell"
        else ERROR_CHAOS_QUOTES
    )
    clean_quote = aq._safe_slice(aq._strip_quotes(quote) or default_pool[0][0], 220)
    clean_author = aq._safe_slice(aq._strip_quotes(author) or default_pool[0][1], 80)

    total_subs = len(SUBSYSTEM_LABELS)
    if theme == "grass":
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
            for i, (fx, fy) in enumerate(((190, 28), (296, 33), (344, 24), (132, hill_y - 2), (350, hill_y - 4), (528, hill_y - 3)))
        )
        stars = (
            '<g class="stars">'
            '<path class="star star-warm" d="M214 14 L215.4 17.6 L219 19 L215.4 20.4 L214 24 L212.6 20.4 L209 19 L212.6 17.6 Z" style="animation-delay:0.2s"/>'
            '<path class="star" d="M312 16 L313 18.6 L315.6 19.6 L313 20.6 L312 23.2 L311 20.6 L308.4 19.6 L311 18.6 Z" style="animation-delay:1.5s"/>'
            '<circle class="star" cx="184" cy="18" r="1.3" style="animation-delay:0.8s"/>'
            '<circle class="star" cx="234" cy="31" r="1.1" style="animation-delay:2.1s"/>'
            '<circle class="star star-warm" cx="290" cy="14" r="1.4" style="animation-delay:0.5s"/>'
            '<circle class="star" cx="338" cy="29" r="1.2" style="animation-delay:1.9s"/>'
            '<circle class="star" cx="166" cy="30" r="1.0" style="animation-delay:1.1s"/>'
            '</g>'
        )
        sun_rays = (
            '<g class="sun-rays">'
            '<line x1="258" y1="6" x2="258" y2="10"/><line x1="258" y1="38" x2="258" y2="42"/>'
            '<line x1="240" y1="24" x2="244" y2="24"/><line x1="272" y1="24" x2="276" y2="24"/>'
            '<line x1="245.3" y1="11.3" x2="248.1" y2="14.1"/><line x1="267.9" y1="33.9" x2="270.7" y2="36.7"/>'
            '<line x1="270.7" y1="11.3" x2="267.9" y2="14.1"/><line x1="248.1" y1="33.9" x2="245.3" y2="36.7"/>'
            '</g>'
        )
        crescent_moon = (
            '<g class="moon">'
            '<circle class="moon-halo" cx="258" cy="24" r="16"/>'
            '<path class="moon-body" d="M263.5 13.5 A11.5 11.5 0 1 0 267.2 33.2 A9.2 9.2 0 1 1 263.5 13.5 Z"/>'
            '</g>'
        )
        author_x = 32 if is_rtl else width - 32
        elements = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img">',
            f'<title>All systems healthy — {escape(plain_title)} — {escape(clean_author)}</title>',
            '<defs>'
            '<linearGradient id="sky-l" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#e0f2fe"/><stop offset="65%" stop-color="#ecfdf5"/><stop offset="100%" stop-color="#bbf7d0"/></linearGradient>'
            '<linearGradient id="sky-d" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#050b18"/><stop offset="60%" stop-color="#0a1a2a"/><stop offset="100%" stop-color="#0d2b20"/></linearGradient>'
            f'<clipPath id="st-clip"><rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="12"/></clipPath>'
            '</defs>',
            f'<style>{_GRASS_STYLE}</style>',
            f'<rect class="card" x="0.75" y="0.75" width="{width - 1.5}" height="{height - 1.5}" rx="12"/>',
            '<g clip-path="url(#st-clip)">',
            '<circle class="sun-halo" cx="258" cy="24" r="18"/>',
            sun_rays,
            '<circle class="sun" cx="258" cy="24" r="11"/>',
            '<g class="cloud"><ellipse cx="204" cy="26" rx="22" ry="8"/><ellipse cx="218" cy="23" rx="14" ry="7"/></g>',
            '<g class="cloud2"><ellipse cx="316" cy="22" rx="20" ry="6.5"/><ellipse cx="330" cy="20" rx="12" ry="5.5"/></g>',
            stars,
            crescent_moon,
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
    elif theme == "lava":
        lines_svg, plain_title, is_rtl, end_y = _render_quote_lines(
            clean_quote, width=width, text_x=32, start_y=72, max_chars=60, max_px=540.0, fit_px=568,
        )
        author_y = end_y + 22
        panel_h = author_y - 46 + 12
        diag_y = 46 + panel_h + 9
        height = max(196, diag_y + 42)
        lava_y = height - 22
        diag_summary = aq._truncate_width(
            " · ".join(errors[:2]) + (f" (+{len(errors) - 2} more)" if len(errors) > 2 else ""),
            80, max_px=578.0, font_px=10.5,
        )
        author_x = 32 if is_rtl else width - 32
        embers = "".join(
            f'<circle class="ember" cx="{ex}" cy="{height - 14}" r="{er}" style="animation-delay:{(i * 0.55) % 3:.2f}s"/>'
            for i, (ex, er) in enumerate(((72, 2.0), (168, 1.7), (264, 2.3), (356, 1.8), (452, 2.1), (558, 1.7)))
        )
        bubbles = "".join(
            f'<circle class="bubble" cx="{bx}" cy="{height - 7}" r="{br}" style="animation-delay:{i * 0.9:.1f}s"/>'
            for i, (bx, br) in enumerate(((124, 3.2), (326, 3.8), (508, 2.9)))
        )
        flame_icon = (
            '<g transform="translate(30 14)">'
            '<path class="icon-flame-outer" d="M7 1 C10.5 5 13 8.2 13 11.4 A6 6 0 0 1 1 11.4 C1 8.8 2.8 6.4 4.4 4.8 C4.3 6.8 5.4 7.8 6.3 7.4 C5.4 5.2 6.0 2.8 7 1 Z"/>'
            '<path class="icon-flame-inner" d="M7 7.4 C8.8 9.2 9.6 10.6 9.6 12.1 A2.6 2.6 0 0 1 4.4 12.1 C4.4 10.7 5.5 9.2 7 7.4 Z"/>'
            '</g>'
        )
        elements = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img">',
            f'<title>Volcanic lava system alert ({failed_count}/{total_subs} down): {escape(diag_summary)} — {escape(plain_title)} — {escape(clean_author)}</title>',
            '<defs>'
            '<linearGradient id="lava-sky-l" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#fff7ed"/><stop offset="68%" stop-color="#ffedd5"/><stop offset="100%" stop-color="#fdba74"/></linearGradient>'
            '<linearGradient id="lava-sky-d" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#120604"/><stop offset="62%" stop-color="#260b05"/><stop offset="100%" stop-color="#5c1909"/></linearGradient>'
            '<linearGradient id="magma-l" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#fb923c"/><stop offset="55%" stop-color="#ea580c"/><stop offset="100%" stop-color="#b91c1c"/></linearGradient>'
            '<linearGradient id="magma-d" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#f97316"/><stop offset="55%" stop-color="#dc2626"/><stop offset="100%" stop-color="#7f1d1d"/></linearGradient>'
            f'<clipPath id="lv-clip"><rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="12"/></clipPath>'
            '</defs>',
            f'<style>{_LAVA_STYLE}</style>',
            f'<rect class="card" x="1" y="1" width="{width - 2}" height="{height - 2}" rx="12"/>',
            '<g clip-path="url(#lv-clip)">',
            f'<polygon class="peak" points="-10,{height} 68,{lava_y - 16} 148,{height} 230,{lava_y - 22} 324,{height} 420,{lava_y - 14} 520,{height} 596,{lava_y - 20} 660,{height}"/>',
            f'<polygon class="peak2" points="30,{height} 118,{lava_y - 10} 214,{height} 360,{lava_y - 12} 472,{height} 560,{lava_y - 11} 650,{height}"/>',
            f'<path class="lava-back" d="M-24 {lava_y + 4} Q60 {lava_y - 7} 144 {lava_y + 3} T312 {lava_y + 2} T480 {lava_y + 4} T664 {lava_y} L664 {height} L-24 {height} Z"/>',
            f'<path class="lava-front" d="M-24 {lava_y + 10} Q74 {lava_y} 166 {lava_y + 9} T354 {lava_y + 8} T540 {lava_y + 10} T664 {lava_y + 6} L664 {height} L-24 {height} Z"/>',
            f'<path class="lava-vein" d="M18 {height - 6} Q88 {height - 11} 152 {height - 6} M244 {height - 5} Q322 {height - 11} 404 {height - 6} M484 {height - 6} Q548 {height - 10} 614 {height - 5}"/>',
            bubbles,
            embers,
            '</g>',
            '<circle class="beacon" cx="21" cy="23" r="4"/>',
            flame_icon,
            f'<text class="hdr" x="48" y="27">LAVA ALERT · {failed_count}/{total_subs} DOWN</text>',
            _render_chips(subsystems, error_mode=True, width=width),
            f'<rect class="panel" x="18" y="46" width="{width - 36}" height="{panel_h}" rx="8"/>',
            *lines_svg,
            _render_author_el(clean_author, x=author_x, y=author_y, is_rtl=is_rtl, max_px=560.0),
            f'<rect class="diag-bg" x="18" y="{diag_y}" width="{width - 36}" height="22" rx="6"/>',
            f'<text class="diag-txt" x="28" y="{diag_y + 14.5}">ERR: {escape(diag_summary)}</text>',
            "</svg>",
        ]
    else:
        # LITERAL HELL — all 4/4 subsystems down!
        lines_svg, plain_title, is_rtl, end_y = _render_quote_lines(
            clean_quote, width=width, text_x=32, start_y=72, max_chars=60, max_px=540.0, fit_px=568,
        )
        author_y = end_y + 22
        panel_h = author_y - 46 + 12
        diag_y = 46 + panel_h + 9
        height = max(210, diag_y + 52)
        base_y = height
        diag_summary = aq._truncate_width(
            " · ".join(errors[:2]) + (f" (+{len(errors) - 2} more)" if len(errors) > 2 else ""),
            80, max_px=578.0, font_px=10.5,
        )
        author_x = 32 if is_rtl else width - 32
        # Multi-layered roaring hellfire tongues along the abyss floor
        back_flames = "".join(
            f'<path d="M{fx} {base_y} Q{fx + 14} {base_y - fh} {fx + 26} {base_y - fh + 6} Q{fx + 38} {base_y - fh * 0.45:.0f} {fx + 52} {base_y} Z"/>'
            for fx, fh in ((0, 34), (44, 42), (96, 32), (146, 44), (200, 36), (254, 46), (312, 34), (364, 44), (420, 36), (474, 42), (528, 34), (580, 42))
        )
        mid_flames = "".join(
            f'<path d="M{fx} {base_y} Q{fx + 10} {base_y - fh} {fx + 22} {base_y - fh + 5} Q{fx + 32} {base_y - fh * 0.4:.0f} {fx + 44} {base_y} Z"/>'
            for fx, fh in ((18, 28), (74, 34), (130, 26), (186, 36), (242, 28), (296, 34), (350, 28), (404, 35), (460, 26), (514, 34), (568, 28))
        )
        core_flames = "".join(
            f'<path d="M{fx} {base_y} Q{fx + 8} {base_y - fh} {fx + 16} {base_y - fh + 3} Q{fx + 24} {base_y - fh * 0.35:.0f} {fx + 32} {base_y} Z"/>'
            for fx, fh in ((32, 18), (94, 22), (160, 17), (222, 23), (284, 18), (344, 22), (408, 17), (472, 21), (534, 18), (590, 20))
        )
        cinders = "".join(
            f'<circle class="{"cinder" if i % 2 == 0 else "cinder2"}" cx="{cx}" cy="{height - 16}" r="{cr}" style="animation-delay:{(i * 0.42) % 3:.2f}s"/>'
            for i, (cx, cr) in enumerate(((48, 2.0), (118, 1.6), (194, 2.2), (272, 1.8), (348, 2.1), (424, 1.7), (496, 2.2), (576, 1.8)))
        )
        trident_icon = (
            '<g transform="translate(30 14)" class="trident">'
            '<path d="M7 14 L7 2 M7 2 L5.2 4.5 M7 2 L8.8 4.5 M2.5 4 L2.5 7.5 Q2.5 10 7 10 Q11.5 10 11.5 7.5 L11.5 4"/>'
            '</g>'
        )
        elements = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img">',
            f'<title>LITERAL HELL — ALL {total_subs}/{total_subs} SYSTEMS DOWN: {escape(diag_summary)} — {escape(plain_title)} — {escape(clean_author)}</title>',
            '<defs>'
            '<linearGradient id="hell-sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#070103"/><stop offset="48%" stop-color="#1e0308"/><stop offset="82%" stop-color="#450a0a"/><stop offset="100%" stop-color="#7f1d1d"/></linearGradient>'
            f'<clipPath id="hl-clip"><rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="12"/></clipPath>'
            '</defs>',
            f'<style>{_HELL_STYLE}</style>',
            f'<rect class="card" x="1" y="1" width="{width - 2}" height="{height - 2}" rx="12"/>',
            '<g clip-path="url(#hl-clip)">',
            '<circle class="eclipse-aura" cx="296" cy="24" r="17"/>',
            '<circle class="eclipse-core" cx="296" cy="24" r="10.5"/>',
            '<circle class="eclipse-ring" cx="296" cy="24" r="11"/>',
            f'<polygon class="crag" points="0,{height} 28,{height - 52} 66,{height - 24} 112,{height - 46} 162,{height - 18} 228,{height - 40} 296,{height - 16} 368,{height - 44} 436,{height - 20} 510,{height - 48} 574,{height - 22} 618,{height - 50} 640,{height}"/>',
            f'<g class="flame-back">{back_flames}</g>',
            f'<g class="flame-mid">{mid_flames}</g>',
            f'<g class="flame-core">{core_flames}</g>',
            cinders,
            '</g>',
            '<circle class="beacon" cx="21" cy="23" r="4"/>',
            trident_icon,
            f'<text class="hdr" x="48" y="27">LITERAL HELL · {total_subs}/{total_subs} DOWN</text>',
            _render_chips(subsystems, error_mode=True, width=width),
            f'<rect class="panel" x="18" y="46" width="{width - 36}" height="{panel_h}" rx="8"/>',
            *lines_svg,
            _render_author_el(clean_author, x=author_x, y=author_y, is_rtl=is_rtl, max_px=560.0),
            f'<rect class="diag-bg" x="18" y="{diag_y}" width="{width - 36}" height="22" rx="6"/>',
            f'<text class="diag-txt" x="28" y="{diag_y + 14.5}">ERR: {escape(diag_summary)}</text>',
            "</svg>",
        ]

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(elements) + "\n", encoding="utf8")
    return output_path


def is_gate_only_run(jobs_payload):
    """Return True iff a completed workflow run only executed `schedule_gate.py` and skipped every step after it."""
    jobs = (jobs_payload or {}).get("jobs") or []
    if not jobs:
        return False
    saw_gate = False
    for job in jobs:
        steps = sorted((job or {}).get("steps") or [], key=lambda s: int((s or {}).get("number") or 0))
        gate_num = None
        for step in steps:
            name = str((step or {}).get("name") or "").strip().lower()
            if name.startswith("skip backup schedule if") and str((step or {}).get("conclusion") or "").lower() == "success":
                gate_num = int((step or {}).get("number") or 0)
                saw_gate = True
                break
        if gate_num is None:
            continue
        after = [
            s for s in steps
            if int((s or {}).get("number") or 0) > gate_num
            and not str((s or {}).get("name") or "").strip().lower().startswith("post ")
            and str((s or {}).get("name") or "").strip().lower() != "complete job"
        ]
        if not after or any(str((s or {}).get("conclusion") or "").lower() != "skipped" for s in after):
            return False
    return saw_gate


def pick_latest_meaningful_conclusion(runs, *, is_gate_only=None):
    """Return conclusion of the newest completed run that actually executed its generator.

    Skips `skipped`/`cancelled`/`neutral` runs AND scheduled `schedule_gate.py`-only runs when an earlier
    `failure`/`timed_out` run exists, so a fresh-gate no-op never masks a prior generator failure.
    """
    run_list = list(runs or ())
    has_prior_fail = any(
        str((r or {}).get("conclusion") or "").strip().lower() in ("failure", "timed_out")
        for r in run_list
    )
    for run in run_list:
        concl = str((run or {}).get("conclusion") or "").strip().lower()
        if not concl or concl in _NON_SIGNAL_CONCLUSIONS:
            continue
        if (
            concl == "success"
            and has_prior_fail
            and str((run or {}).get("event") or "").strip().lower() == "schedule"
            and is_gate_only is not None
            and is_gate_only(run)
        ):
            continue
        return concl
    return None


def _fetch_workflow_conclusions(repo):
    """Fetch latest meaningful completed `main` runs across generator & CI workflows (1 primary API call)."""
    if not repo or not (os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")):
        return {}

    def _check_gate_only(run):
        run_id = (run or {}).get("id")
        if not run_id:
            return False
        jp = subprocess.run(
            ["gh", "api", f"repos/{repo}/actions/runs/{run_id}/jobs"],
            capture_output=True, text=True,
        )
        if jp.returncode != 0 or not jp.stdout.strip():
            return False
        try:
            return is_gate_only_run(json.loads(jp.stdout))
        except ValueError:
            return False

    out = {}
    # Single batch API call catches every recently active workflow on `main` (generators + pages.yml + CodeQL + custom CI).
    batch = subprocess.run(
        ["gh", "api", f"repos/{repo}/actions/runs?branch=main&status=completed&per_page=100"],
        capture_output=True, text=True,
    )
    if batch.returncode == 0 and batch.stdout.strip():
        try:
            payload = json.loads(batch.stdout)
            out = extract_workflow_conclusions(
                (payload.get("workflow_runs") or []) if isinstance(payload, dict) else [],
                repo=repo,
                is_gate_only=_check_gate_only,
            )
        except ValueError:
            out = {}

    # Targeted fallback ONLY for tracked workflows that had zero runs in the newest 100 main-branch runs.
    for wf_name in (*WORKFLOW_SUBSYSTEM, "pages.yml"):
        if wf_name in out:
            continue
        proc = subprocess.run(
            ["gh", "api", f"repos/{repo}/actions/workflows/{wf_name}/runs?branch=main&status=completed&per_page=15"],
            capture_output=True, text=True,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            continue
        try:
            payload = json.loads(proc.stdout)
        except ValueError:
            continue
        wf_runs = [r for r in ((payload.get("workflow_runs") or []) if isinstance(payload, dict) else []) if is_main_branch_run(r, repo=repo)]
        concl = pick_latest_meaningful_conclusion(wf_runs, is_gate_only=_check_gate_only)
        if concl:
            out[wf_name] = concl

    if "codeql" not in out:
        wfs = subprocess.run(["gh", "api", f"repos/{repo}/actions/workflows?per_page=50"], capture_output=True, text=True)
        if wfs.returncode == 0 and wfs.stdout.strip():
            try:
                wf_list = (json.loads(wfs.stdout) or {}).get("workflows") or []
            except ValueError:
                wf_list = []
            cql_id = next((w.get("id") for w in wf_list if isinstance(w, dict) and w.get("path") == _CODEQL_PATH), None)
            if cql_id:
                cp = subprocess.run(
                    ["gh", "api", f"repos/{repo}/actions/workflows/{cql_id}/runs?branch=main&status=completed&per_page=10"],
                    capture_output=True, text=True,
                )
                if cp.returncode == 0 and cp.stdout.strip():
                    try:
                        c_payload = json.loads(cp.stdout)
                        c_runs = [r for r in ((c_payload.get("workflow_runs") or []) if isinstance(c_payload, dict) else []) if is_main_branch_run(r, repo=repo)]
                        concl = pick_latest_meaningful_conclusion(c_runs)
                        if concl:
                            out["codeql"] = concl
                    except ValueError:
                        pass
    return out


def classify_fetch_result(returncode, stderr):
    """Distinguish clean fetch (`'ok'`), genuinely nonexistent remote branch (`'missing'`), and network error (`'error'`)."""
    if returncode == 0:
        return "ok"
    err_text = stderr.decode("utf8", "ignore") if isinstance(stderr, (bytes, bytearray)) else str(stderr or "")
    if "couldn't find remote ref" in err_text.lower():
        return "missing"
    return "error"


def main():
    readme = (ROOT / "README.md").read_text(encoding="utf8")
    workflows_text = "".join(p.read_text(encoding="utf8") for p in (ROOT / ".github" / "workflows").glob("*.yml"))
    found = image_check.images(readme)
    branches = sorted({branch for branch, _ in found} | {"ai-quote-output", "pet-output", "status-output"})
    fetch_state = {}
    for branch in branches:
        proc = image_check.git("fetch", "--quiet", "--depth=1", "origin", f"+refs/heads/{branch}:refs/remotes/origin/{branch}")
        fetch_state[branch] = classify_fetch_result(proc.returncode, proc.stderr)
    status_fetch = fetch_state.get("status-output", "error")
    now_ts = time.time()
    now_utc = datetime.fromtimestamp(now_ts, timezone.utc)

    def age(branch):
        log = image_check.git("log", "-1", "--format=%ct", f"refs/remotes/origin/{branch}")
        return int(now_ts - int(log.stdout)) if log.returncode == 0 and log.stdout.strip() else None

    def read(branch, path):
        show = image_check.git("show", f"refs/remotes/origin/{branch}:{path}")
        return show.stdout if show.returncode == 0 else None

    ai_status_raw = read("ai-quote-output", "images/ai-quote-status.json")
    ai_archive_raw = read("ai-quote-output", "images/ai-quotes.json")
    pet_state_raw = read("pet-output", "images/pet.json")
    prev_status_raw = read("status-output", "images/status.json")
    prev_quote = ""
    if prev_status_raw:
        try:
            prev_quote = str((json.loads(prev_status_raw) or {}).get("quote") or "")
        except ValueError:
            prev_quote = ""
    pool_doc = load_status_quotes(read("status-output", "images/status-quotes.json"))

    wf_conclusions = _fetch_workflow_conclusions(os.environ.get("GITHUB_REPOSITORY", ""))
    health = collect_health(
        readme,
        workflows_text,
        read_branch=read,
        age_branch=age,
        ai_status_raw=ai_status_raw,
        ai_archive_raw=ai_archive_raw,
        pet_state_raw=pet_state_raw,
        workflow_conclusions=wf_conclusions,
        now_utc=now_utc,
        require_json=True,
    )

    # Smart on-state AI generation (skip pool mutations if status-output fetch hit a network error so we never wipe saved quotes):
    force_status_ai = os.environ.get("FORCE_NEW_STATUS_QUOTE") == "1"
    fresh_quote = None
    if status_fetch in ("ok", "missing"):
        if health["ok"]:
            fresh_quote = maybe_refresh_healthy_pool(pool_doc, now_utc, force=force_status_ai)
        elif health["subsystems"].get("ai", True):
            fresh_quote = maybe_generate_combo_error_meme(pool_doc, health, now_utc, force=force_status_ai)
    else:
        print("::warning::Failed to fetch status-output due to network error; preserving remote status-quotes.json.")

    quote, author = pick_status_quote(health, pool_doc, prev_quote=prev_quote, fresh_quote=fresh_quote)
    theme = status_theme(health)
    combo_key, _, _, _ = failure_combo_info(health["subsystems"])
    render_status_svg(health, quote, author, SVG_PATH)
    JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    JSON_PATH.write_text(json.dumps({
        "utc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "ok": health["ok"],
        "theme": theme,
        "combo": combo_key,
        "subsystems": health["subsystems"],
        "errors": health["errors"],
        "quote": quote,
        "author": author,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    if status_fetch in ("ok", "missing"):
        QUOTES_PATH.write_text(json.dumps(pool_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    elif QUOTES_PATH.exists():
        QUOTES_PATH.unlink()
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
