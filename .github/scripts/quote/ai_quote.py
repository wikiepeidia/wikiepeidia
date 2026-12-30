"""Generate a daily funny AI programming quote SVG via Groq and OpenRouter."""

import http.client
import json
import os
import random
import re
import subprocess
import sys
import unicodedata
from datetime import datetime, timezone
from difflib import SequenceMatcher
from html import escape
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from xml.etree import ElementTree

_SCRIPTS = Path(__file__).resolve().parents[1]
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from quote.cards import (  # noqa: E402
    EDITORIAL_SLIDE_COUNT,
    EXTRA_QUOTE_CARDS,
    PROFILE_TO_STYLE,
    PROFILE_WEIGHTS,
    STYLE_PROFILES,
    render_styled_quote_svg,
    sanitize_ai_svg,
)

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODELS_URL = "https://api.groq.com/openai/v1/models"
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
OPENROUTER_MAX_TOKENS = 1536
HISTORY_PROMPT_LIMIT = 12
GROQ_PRIMARY_WEIGHT = 0.85  # proportional to free daily caps: Groq ~300 RPD (3x100) vs OpenRouter 50 RPD

_CFG = json.loads((_SCRIPTS / "data" / "quote-config.json").read_text(encoding="utf8"))
SYSTEM_PROMPT = _CFG["system_prompt"]
USER_PROMPT = _CFG["user_prompt"]
PROMPT_PROFILES = dict(_CFG.get("prompt_profiles") or {})
STYLE_FALLBACKS = {k: tuple(v) for k, v in (_CFG.get("style_fallbacks") or {}).items()}
FALLBACK_QUOTES = [tuple(q) for q in _CFG["fallback_quotes"]]
_QUOTE_PAIRS = tuple(tuple(p) for p in _CFG["quote_pairs"])

GROQ_AVAILABLE = os.environ.get("GROQ_AVAILABLE_MODELS", "").split()
_GROQ_LIVE_CACHE = {}
GROQ_MODELS = (
    ("openai/gpt-oss-120b", {"max_completion_tokens": 1024, "reasoning_effort": "low"}),
    ("openai/gpt-oss-20b", {"max_completion_tokens": 1024, "reasoning_effort": "low"}),
    (max((m for m in GROQ_AVAILABLE if m.startswith("qwen/qwen3")), default="qwen/qwen3.8-27b"),
     {"max_completion_tokens": 1024}),
)

OUTPUT_REF = "refs/remotes/origin/ai-quote-output"
ARCHIVE_PATH = Path("images/ai-quotes.json")
STATUS_PATH = Path("images/ai-quote-status.json")
MIN_ARCHIVE = 20
MAX_ARCHIVE = 150
MAX_FILL_BATCH = 5
# Deterministic UTC-hour generation cadence: (archive_limit, every_N_hours) -> hard cap = 24 / N calls/day
API_STRIDE_TIERS = ((50, 2), (100, 4), (150, 6))
API_STRIDE_FLOOR = 8  # once full (150 quotes): 3 fresh quotes/day (UTC 00, 08, 16) -> <1% of free quota
API_BUDGET_TIERS = tuple((limit, 1.0 / stride) for limit, stride in API_STRIDE_TIERS)
API_BUDGET_FLOOR = 1.0 / API_STRIDE_FLOOR
SVG_NS = "{http://www.w3.org/2000/svg}"

STYLE = """
text { font: italic 16px -apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans', 'Noto Sans Tamil', 'Noto Sans Myanmar', 'Myanmar Text', 'Nirmala UI', 'Noto Sans Arabic', Tahoma, 'PingFang SC', 'Microsoft YaHei', 'Noto Sans CJK SC', 'Noto Sans JP', 'Malgun Gothic', 'Apple Color Emoji', 'Segoe UI Emoji', 'Noto Color Emoji', 'Segoe UI Symbol', 'Apple Symbols', 'Noto Sans Symbols 2', sans-serif; fill: #1f2328 }
.surface { fill: #ffffff; stroke: #d1d9e0; stroke-width: 1 }
.mark { font: normal 700 22px Georgia, 'Times New Roman', serif; fill: #2563eb }
.code { font: normal 600 14.5px ui-monospace, 'Cascadia Code', Consolas, 'Liberation Mono', monospace; fill: #b45309 }
.author { font: italic 15px -apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans', 'Noto Sans Tamil', 'Noto Sans Myanmar', 'Myanmar Text', 'Nirmala UI', 'Noto Sans Arabic', Tahoma, 'PingFang SC', 'Microsoft YaHei', 'Noto Sans CJK SC', 'Noto Sans JP', 'Malgun Gothic', 'Apple Color Emoji', 'Segoe UI Emoji', 'Noto Color Emoji', 'Segoe UI Symbol', 'Apple Symbols', 'Noto Sans Symbols 2', sans-serif; fill: #2563eb }
.upright { font-style: normal }
@media (prefers-color-scheme: dark) {
  text { fill: #e6edf3 }
  .surface { fill: #0d1117; stroke: #30363d }
  .mark, .author { fill: #58a6ff }
  .code { fill: #ffa657 }
}
"""

_XML_ILLEGAL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff\ufffe\uffff]")
_CODEBLOCK_RE = re.compile(r"\{codeblock\s*:", re.IGNORECASE)
_NARROW_CHARS = frozenset("ilI1|.,;:'!` ()[]{}/\\-tfjr")
_WIDE_CHARS = frozenset("MWmw@%&")


def _git_show(path, commit=OUTPUT_REF):
    blob = subprocess.run(["git", "show", f"{commit}:{path}"], capture_output=True)
    return blob.stdout if blob.returncode == 0 else None


def _has_balanced_braces(text):
    depth = 0
    for ch in text:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0


def _extract_quote_and_shown(container):
    lines, shown = [], ""
    for text in container.iter(f"{SVG_NS}text"):
        if "author" in (text.get("class") or "").split():
            shown = "".join(text.itertext()).strip().removeprefix("- ").removeprefix("— ").rstrip("…")
            continue
        parts = [text.text or ""]
        for span in text:
            span_cls = (span.get("class") or "").split()
            if "code" in span_cls:
                code_txt = span.text or ""
                if "`" not in code_txt and not _has_balanced_braces(code_txt):
                    parts.append(f"`{code_txt}`")
                else:
                    parts.append("{codeblock: " + code_txt + "}")
            elif "mark" not in span_cls:
                parts.append(span.text or "")
            parts.append(span.tail or "")
        line = "".join(parts).strip()
        if text.get("data-part") == "a" and lines:
            lines.append("||")
            lines.append(line)
        elif text.get("data-join") and lines:
            if lines[-1].endswith("}") and line.startswith("{codeblock: "):
                lines[-1], line = lines[-1][:-1], line[len("{codeblock: "):]
            elif lines[-1].endswith("`") and line.startswith("`"):
                lines[-1], line = lines[-1][:-1], line[1:]
            lines[-1] += line
        else:
            lines.append(line)
    quote = " ".join(line for line in lines if line)
    isolates = str.maketrans("", "", "\u2066\u2067\u2068\u2069")
    return quote.translate(isolates), shown.translate(isolates)


def card_from_svg(svg_bytes):
    try:
        root = ElementTree.fromstring(svg_bytes)
    except (ElementTree.ParseError, TypeError):
        return None
    title = root.findtext(f"{SVG_NS}title") or ""
    if " — " not in title:
        return None
    slide0 = next((el for el in root.iter(f"{SVG_NS}g") if el.get("data-slide") == "0"), None)
    quote, shown = _extract_quote_and_shown(slide0 if slide0 is not None else root)
    cut = title.rfind(f" — {shown}") if shown else -1
    author = title[cut + 3:] if cut >= 0 else title.rsplit(" — ", 1)[1]
    return (quote, author) if quote else None


def slides_from_svg(svg_bytes):
    """Return every displayed slide's quote string from a multi-slide SVG (or `[quote]` for single-slide)."""
    if not svg_bytes:
        return []
    try:
        root = ElementTree.fromstring(svg_bytes)
    except (ElementTree.ParseError, TypeError):
        return []
    slide_groups = [el for el in root.iter(f"{SVG_NS}g") if el.get("data-slide") is not None]
    if slide_groups:
        out = []
        for grp in slide_groups:
            q, _ = _extract_quote_and_shown(grp)
            if q:
                out.append(q)
        return out
    card = card_from_svg(svg_bytes)
    return [card[0]] if card else []


def load_archive():
    saved = _git_show(ARCHIVE_PATH.as_posix())
    if saved:
        try:
            out = []
            for item in json.loads(saved):
                if not isinstance(item, (list, tuple)) or len(item) not in (2, 3):
                    raise ValueError("Invalid archive entry")
                q, a = str(item[0]), _byline(str(item[1]), "")
                if len(item) == 3:
                    meta = item[2]
                    if not isinstance(meta, dict):
                        raise ValueError("Invalid archive metadata")
                    clean_meta = {
                        k: meta[k].strip()
                        for k in ("lang", "profile")
                        if isinstance(meta.get(k), str) and meta[k].strip()
                    }
                    if isinstance(meta.get("svg"), str):
                        safe_svg = sanitize_ai_svg(meta["svg"])
                        if safe_svg:
                            clean_meta["svg"] = safe_svg
                    if not clean_meta:
                        raise ValueError("Invalid archive metadata")
                    out.append((q, a, clean_meta))
                else:
                    out.append((q, a))
            return out[-MAX_ARCHIVE:]
        except (ValueError, TypeError):
            print("::warning::Quote archive unreadable; rebuilding it from the card history.")
    commits = subprocess.run(["git", "log", "--reverse", "--format=%H", OUTPUT_REF, "--", "images/ai-quote.svg"],
                             capture_output=True).stdout.decode("ascii").split()
    archive, seen = [], set()
    for commit in commits:
        card = card_from_svg(_git_show("images/ai-quote.svg", commit))
        card = card and (card[0], _byline(card[1], ""))
        if card and comparable_quote(card[0]) not in seen and card not in FALLBACK_QUOTES:
            seen.add(comparable_quote(card[0]))
            archive.append(card)
    return archive[-MAX_ARCHIVE:]


def _last_generated_utc():
    """Return UTC timestamp of the last commit that modified `images/ai-quotes.json`, or None."""
    proc = subprocess.run(
        ["git", "log", "-1", "--format=%ct", OUTPUT_REF, "--", ARCHIVE_PATH.as_posix()],
        capture_output=True, text=True,
    )
    raw = proc.stdout.strip() if proc.returncode == 0 else ""
    if not raw.isdigit():
        return None
    return datetime.fromtimestamp(int(raw), timezone.utc)


def _utc_slot(dt, stride):
    return (dt.year, dt.month, dt.day, dt.hour // stride)


def generate_stride_hours(archive_size):
    """Adaptive UTC-hour generation stride: fast bootstrap (<20), tapering to 3 calls/day at full archive."""
    n = max(0, int(archive_size))
    if n < MIN_ARCHIVE:
        return 1
    for limit, stride in API_STRIDE_TIERS:
        if n < limit:
            return stride
    return API_STRIDE_FLOOR


def api_generate_chance(archive_size):
    """Equivalent hourly API generation fraction (`1 / generate_stride_hours`)."""
    return 1.0 / generate_stride_hours(archive_size)


def pick_prompt_profile(archive, rng=None, *, exclude=()):
    """Pick the most underrepresented prompt profile (weighted so 5-slide `world_chaos` gets 2x share)."""
    names = [name for name in PROMPT_PROFILES if name not in exclude]
    if not names:
        return None
    rng = rng or random
    counts = {name: 0 for name in names}
    for card in archive or ():
        if len(card) >= 3 and isinstance(card[2], dict):
            prof = card[2].get("profile")
            if prof in counts:
                counts[prof] += 1
    scores = {name: counts[name] / PROFILE_WEIGHTS.get(name, 1) for name in names}
    lowest = min(scores.values())
    return rng.choice([name for name, score in scores.items() if score == lowest])


def _effective_profile(archive, profile, quote, has_svg, rng=None):
    """Ensure a profile tag matches the quote's actual format so malformed Q&A/SVG outputs never orphan."""
    if not profile:
        return None
    if (profile == "qa_antijoke" and not _is_qa_quote(quote)) or (profile == "xkcd_slop" and not has_svg):
        return pick_prompt_profile(archive, rng, exclude={"qa_antijoke", "xkcd_slop"}) or STYLE_PROFILES.get("classic")
    return profile
def needs_profile_bootstrap(archive):
    """Return True while any of the 7 card profiles still lacks minimum quotes (1 each, 5 for editorial)."""
    if not PROMPT_PROFILES:
        return False
    counts = {name: 0 for name in PROMPT_PROFILES}
    for card in archive or ():
        prof = _card_profile(card)
        if prof in counts:
            counts[prof] += 1
    ed_prof = STYLE_PROFILES.get("editorial")
    return any(c < (EDITORIAL_SLIDE_COUNT if p == ed_prof else 1) for p, c in counts.items())


def choose_quote(
    archive, current=None, rng=None, *, force_new=None, utc_hour=None,
    now_utc=None, last_gen_utc=None, exhausted=None, profile=None, status_out=None,
    bootstrap_profiles=False,
):
    rng = rng or random
    force = (os.environ.get("FORCE_NEW_QUOTE") == "1") if force_new is None else bool(force_new)
    stride = 1 if (bootstrap_profiles and needs_profile_bootstrap(archive)) else generate_stride_hours(len(archive))
    if force:
        want_new = True
    elif now_utc is not None:
        want_new = now_utc.hour % stride == 0 and (
            last_gen_utc is None
            or (now_utc >= last_gen_utc and _utc_slot(now_utc, stride) != _utc_slot(last_gen_utc, stride))
        )
    elif utc_hour is not None:
        want_new = (int(utc_hour) % stride == 0)
    else:
        want_new = rng.random() < api_generate_chance(len(archive))
    if status_out is not None:
        status_out["api_attempted"] = bool(want_new)
    if want_new:
        fetch_kwargs = {"history": [card[0] for card in archive], "exhausted": exhausted}
        svg_box = None
        active_profile = profile
        if active_profile is not None:
            fetch_kwargs["profile"] = active_profile
            if active_profile == "xkcd_slop":
                svg_box = {}
                fetch_kwargs["svg_out"] = svg_box
        quote, author, from_api = fetch_ai_quote(rng, **fetch_kwargs)
        # If xkcd_slop failed only because no provider returned a valid SVG, try a text profile so text quotes never stall (Devin PR #102).
        if not from_api and active_profile == "xkcd_slop":
            text_profile = pick_prompt_profile(archive, rng, exclude={"xkcd_slop"})
            if text_profile:
                svg_box = None
                active_profile = text_profile
                quote, author, from_api = fetch_ai_quote(
                    rng, history=[card[0] for card in archive], exhausted=exhausted, profile=text_profile,
                )
        if status_out is not None:
            status_out["api_ok"] = bool(from_api)
        if from_api:
            has_svg = bool(svg_box and svg_box.get("svg"))
            stored_profile = _effective_profile(archive, active_profile, quote, has_svg, rng)
            meta = {"profile": stored_profile} if stored_profile else None
            if has_svg:
                meta = dict(meta or {}, svg=svg_box["svg"])
            archive.append((quote, author, meta) if meta else (quote, author))
            if len(archive) > MAX_ARCHIVE:
                del archive[:-MAX_ARCHIVE]
            return quote, author, "new"
        if not archive:
            return quote, author, "fallback"
    shown = comparable_quote(current or "")
    pool = [card for card in archive if comparable_quote(card[0]) != shown] or archive
    picked = rng.choice(pool)
    return picked[0], picked[1], "rotated"


def comparable_quote(text):
    visible = unicodedata.normalize("NFC", "".join(value for _, value in tokenize_quote(text)))
    stripped = "".join(ch for ch in unicodedata.normalize("NFD", visible) if not unicodedata.category(ch).startswith("M"))
    words = " ".join(re.findall(r"\w+", unicodedata.normalize("NFC", stripped).casefold()))
    return words or visible.strip()


def _strip_quotes(text):
    cleaned = " ".join(_XML_ILLEGAL.sub("", str(text or "")).split()).strip()
    changed = True
    while changed and len(cleaned) >= 2:
        changed = False
        for left, right in _QUOTE_PAIRS:
            if cleaned.startswith(left) and cleaned.endswith(right):
                inner = cleaned[len(left):-len(right)]
                # Don't strip outer backticks when inner backticks exist (e.g. `` `{` || `}` `` or `` `a` vs `b` ``).
                if left == "`" and right == "`" and "`" in inner:
                    continue
                cleaned = inner.strip()
                changed = True
                break
    return cleaned.strip("“”").strip()


def _is_rtl_text(text):
    rtl = ltr = 0
    first_strong = None
    for ch in text:
        bidi = unicodedata.bidirectional(ch)
        if bidi in ("R", "AL"):
            rtl += 1
            first_strong = first_strong or "R"
        elif bidi == "L":
            ltr += 1
            first_strong = first_strong or "L"
    return rtl > 0 and (rtl >= ltr or (first_strong == "R" and rtl >= 3))


def _needs_upright_font(text):
    for ch in text:
        if unicodedata.bidirectional(ch) in ("R", "AL"):
            return True
        code = ord(ch)
        if (0x0900 <= code <= 0x18AF or 0x2500 <= code <= 0x25FF or 0x3000 <= code <= 0x9FFF
                or 0xAC00 <= code <= 0xD7AF or 0xF900 <= code <= 0xFAFF
                or 0xFE30 <= code <= 0xFE4F or 0xFF00 <= code <= 0xFFEF or 0x20000 <= code <= 0x2FA1F):
            return True
    return False


def _friendly_model(model_name):
    if not model_name:
        return "Mystery Neural Net"
    tail = str(model_name).split("/")[-1].removesuffix(":free")
    parts = [part.upper() if part.lower() in ("gpt", "oss", "ai") or re.fullmatch(r"\d+[bm]", part.lower())
             else part.capitalize() for part in re.split(r"[-_]+", tail) if part]
    return " ".join(parts) or str(model_name)


def _byline(author, model_name):
    author = _strip_quotes(author)
    model = _friendly_model(model_name)
    legacy = re.match(r"(?i)^i\s+am\s+an\s+ai\b[^\w(]*(.*)$", author)
    if legacy:
        rest = re.sub(r"^\((.*)\)$", r"\1", legacy.group(1).strip()) or model
        return rest if "(" in rest else f"Self-Aware Autocomplete ({rest})"
    return author or f"Anonymous Autocomplete ({model})"


def _strip_think_tags(text):
    cleaned = re.sub(r"<think>[\s\S]*?</think>", "", text, flags=re.IGNORECASE).strip()
    return re.sub(r"<think>[\s\S]*$", "", cleaned, flags=re.IGNORECASE).strip()


def _looks_like_json(candidate):
    if candidate.startswith("["):
        return True
    if candidate.startswith("{") and not re.match(r"^\{codeblock\s*:", candidate, re.IGNORECASE):
        return True
    return bool(re.search(r'"quote"\s*:', candidate))


def parse_quote_response(raw_content, model_name=""):
    """Parse `(quote, author, safe_svg)` from raw model output (`safe_svg` is None unless valid SVG was returned)."""
    text = _strip_think_tags(str(raw_content or "").strip())
    if not text:
        return None
    if text.startswith("```"):
        candidate = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE).strip()
    else:
        fenced = re.search(r"```json\s*([\s\S]*?)```", text, re.IGNORECASE)
        candidate = fenced.group(1).strip() if fenced else text
    if not candidate:
        return None
    if _looks_like_json(candidate):
        match = re.search(r"(\{[\s\S]*\}|\[[\s\S]*\])", candidate)
        if not match:
            return None
        try:
            obj = json.loads(match.group(1))
        except ValueError:
            return None
        if not isinstance(obj, dict) or not isinstance(obj.get("quote"), str):
            return None
        quote = _strip_quotes(obj["quote"])
        if not quote:
            return None
        author = _strip_quotes(obj["author"]) if isinstance(obj.get("author"), str) else ""
        sliced = _sliced(quote, author, model_name)
        if not sliced:
            return None
        safe_svg = sanitize_ai_svg(obj.get("svg")) if isinstance(obj.get("svg"), str) else None
        return (sliced[0], sliced[1], safe_svg)
    lines = [line.strip() for line in candidate.splitlines() if line.strip()]
    if not lines:
        return None
    if len(lines) >= 2 and re.match(r"^[-–—~]", lines[-1]):
        quote, author = _strip_quotes(" ".join(lines[:-1])), _strip_quotes(lines[-1].lstrip("-–—~ "))
    elif re.search(r"\s+[—–-]{1,2}\s+", lines[0]):
        left, right = re.split(r"\s+[—–-]{1,2}\s+", lines[0], maxsplit=1)
        quote, author = _strip_quotes(left), _strip_quotes(right)
    else:
        quote, author = _strip_quotes(" ".join(lines)), ""
    sliced = _sliced(quote, author, model_name) if quote else None
    return (sliced[0], sliced[1], None) if sliced else None


def parse_quote_payload(raw_content, model_name=""):
    parsed = parse_quote_response(raw_content, model_name)
    return (parsed[0], parsed[1]) if parsed else None


def _sliced(quote, author, model_name):
    quote = _safe_slice(quote, 260)
    return (quote, _safe_slice(_byline(author, model_name), 100)) if quote else None


def tokenize_quote(text):
    segments, pos, buf, length = [], 0, [], len(text)
    while pos < length:
        if text[pos] == "{":
            codeblock = _CODEBLOCK_RE.match(text, pos)
            if codeblock:
                depth, cursor = 1, codeblock.end()
                while cursor < length and depth > 0:
                    depth += (text[cursor] == "{") - (text[cursor] == "}")
                    cursor += 1
                if depth == 0:
                    inner = " ".join(text[codeblock.end():cursor - 1].split()).strip()
                    if buf:
                        segments.append((False, "".join(buf)))
                        buf.clear()
                    if inner:
                        segments.append((True, inner))
                    pos = cursor
                    continue
        if text[pos] == "`":
            end = text.find("`", pos + 1)
            if end != -1:
                inner = " ".join(text[pos + 1:end].split()).strip()
                if buf:
                    segments.append((False, "".join(buf)))
                    buf.clear()
                if inner:
                    segments.append((True, inner))
                pos = end + 1
                continue
        buf.append(text[pos])
        pos += 1
    if buf:
        segments.append((False, "".join(buf)))
    return segments or [(False, text)]


def _is_regional_indicator(ch):
    return 0x1F1E6 <= ord(ch) <= 0x1F1FF


def _is_skin_tone(ch):
    return 0x1F3FB <= ord(ch) <= 0x1F3FF


def _graphemes(text):
    clusters, ri_open = [], False
    for ch in text:
        cat = unicodedata.category(ch)
        if clusters and (cat in ("Mn", "Me") or ch == "\u200d" or _is_skin_tone(ch) or clusters[-1].endswith("\u200d")):
            clusters[-1] += ch
            ri_open = False
        elif _is_regional_indicator(ch) and ri_open and clusters:
            clusters[-1] += ch
            ri_open = False
        else:
            clusters.append(ch)
            ri_open = _is_regional_indicator(ch)
    return clusters


def _cluster_width(cluster):
    first = cluster[0]
    if unicodedata.category(first) in ("Mn", "Me", "Cf"):
        return 0
    if _is_regional_indicator(first) or "\ufe0f" in cluster or "\u200d" in cluster:
        return 2
    return 2 if unicodedata.east_asian_width(first) in ("W", "F") else 1


def _safe_slice(text, max_codepoints):
    if len(text) <= max_codepoints:
        return text
    out, total = [], 0
    for cluster in _graphemes(text):
        if total + len(cluster) > max_codepoints:
            break
        out.append(cluster)
        total += len(cluster)
    return "".join(out)


def _display_width(text):
    return sum(_cluster_width(cluster) for cluster in _graphemes(text))


def _wide_script_px(ch):
    """Estimated 16px glyph advance for wide complex scripts (Tamil, Myanmar, Malayalam, Khmer, Indic, etc.)."""
    code = ord(ch)
    if (0x0B80 <= code <= 0x0DFF or 0x0F00 <= code <= 0x109F or 0x1200 <= code <= 0x139F
            or 0x1780 <= code <= 0x17FF or 0xA9E0 <= code <= 0xAA7F):
        return 14.5  # Tamil, Telugu, Kannada, Malayalam, Sinhala, Tibetan, Myanmar, Ethiopic, Khmer
    if 0x0900 <= code <= 0x0B7F or 0x0E00 <= code <= 0x0EFF or 0x10A0 <= code <= 0x10FF or 0x0530 <= code <= 0x058F:
        return 12.5  # Devanagari, Bengali, Gurmukhi, Gujarati, Oriya, Thai, Lao, Georgian, Armenian
    return 0.0


def _has_tall_script(text):
    return any(_wide_script_px(ch) > 0 for ch in text)


_TRAILING_PUNCT = frozenset("。、！？，．：；）》」』】.,!?;:)]}")


def _is_breakable_cluster(cluster):
    first = cluster[0]
    if _cluster_width(cluster) >= 2:
        return True
    code = ord(first)
    return 0x0E00 <= code <= 0x0EFF or 0x1000 <= code <= 0x109F or 0x1780 <= code <= 0x17FF


def _atomic_pieces(token):
    """Split an unspaced token into breakable CJK/emoji clusters while keeping Latin/numeric words intact."""
    pieces, word = [], []
    for cluster in _graphemes(token):
        if _is_breakable_cluster(cluster):
            if word:
                pieces.append("".join(word))
                word = []
            if cluster[0] in _TRAILING_PUNCT and pieces:
                pieces[-1] += cluster
            else:
                pieces.append(cluster)
        else:
            word.append(cluster)
    if word:
        pieces.append("".join(word))
    return pieces


def _split_wide(token, max_chars, max_px=None, is_code=False):
    chunks, cur, width, px = [], [], 0, 0.0

    def _append_graphemes(piece):
        nonlocal cur, width, px
        for cluster in _graphemes(piece):
            w = _cluster_width(cluster)
            cpx = _est_cluster_px(cluster, 16.0, is_code=is_code)
            if cur and w > 0 and (width + w > max_chars or (max_px is not None and px + cpx > max_px)):
                chunks.append("".join(cur))
                cur, width, px = [], 0, 0.0
            cur.append(cluster)
            width += w
            px += cpx

    for piece in _atomic_pieces(token):
        pw = _display_width(piece)
        ppx = _est_line_px(piece, 16.0, is_code=is_code)
        if cur and pw > 0 and (width + pw > max_chars or (max_px is not None and px + ppx > max_px)):
            chunks.append("".join(cur))
            cur, width, px = [], 0, 0.0
        if pw > max_chars or (max_px is not None and ppx > max_px):
            _append_graphemes(piece)
        else:
            cur.append(piece)
            width += pw
            px += ppx
    if cur:
        chunks.append("".join(cur))
    return chunks


def _truncate_width(text, max_cols, max_px=None, font_px=15.0):
    if _display_width(text) <= max_cols and (max_px is None or _est_line_px(text, font_px) <= max_px):
        return text
    out, width, px = [], 0, 0.0
    ell_px = 14.0 * (font_px / 16.0)
    for cluster in _graphemes(text):
        w = _cluster_width(cluster)
        cpx = _est_cluster_px(cluster, font_px)
        if w > 0 and (width + w > max_cols - 1 or (max_px is not None and px + cpx + ell_px > max_px)):
            break
        out.append(cluster)
        width += w
        px += cpx
    return "".join(out).rstrip() + "…"


def _is_kaomoji_token(token):
    if len(token) < 3 or any(unicodedata.bidirectional(ch) in ("R", "AL") for ch in token):
        return False
    return any(ch in "\\_¯╯┻━◕ʕᴥ⌐■" for ch in token)


def _est_cluster_px(cluster, font_px=16.0, is_code=False):
    w = _cluster_width(cluster)
    if w == 0:
        return 0.0
    scale, first = font_px / 16.0, cluster[0]
    if _is_regional_indicator(first) or "\ufe0f" in cluster or "\u200d" in cluster or ord(first) >= 0x1F000:
        return 21.5 * scale
    if w == 2:
        return 16.0 * scale
    wide_px = _wide_script_px(first)
    if wide_px:
        return wide_px * scale
    if is_code:
        return 8.0 * scale
    if first == "W":
        return 14.5 * scale
    if first in _WIDE_CHARS or 0x2500 <= ord(first) <= 0x25FF:
        return 12.8 * scale
    if "A" <= first <= "Z":
        return 10.2 * scale
    if first in _NARROW_CHARS:
        return 4.6 * scale
    return 8.2 * scale


def _est_line_px(text, font_px=16.0, is_code=False):
    return sum(_est_cluster_px(cluster, font_px, is_code=is_code) for cluster in _graphemes(text))


def _est_tokens_px(line_tokens):
    return sum(_est_line_px(part, 16.0, is_code=is_code) for is_code, part in line_tokens)


def _wrap_segments(segments, max_chars=66, joins=None, max_px=572.0):
    tokens = [(True, value) if is_code else (False, part)
              for is_code, value in segments
              for part in ((value,) if is_code else re.findall(r"\S+|\s+", value))]
    lines, current, line_len, line_px = [], [], 0, 0.0
    space_px = _est_cluster_px(" ", 16.0)

    def flush():
        nonlocal current, line_len, line_px
        while current and not current[-1][0] and not current[-1][1].strip():
            current.pop()
        if current:
            lines.append(current)
        current, line_len, line_px = [], 0, 0.0

    for is_code, token in tokens:
        if not is_code and not token.strip():
            if current and line_len < max_chars and line_px + space_px <= max_px:
                current.append((False, " "))
                line_len += 1
                line_px += space_px
            continue
        needed = _display_width(token)
        tok_px = _est_line_px(token, 16.0, is_code=is_code)
        # Split tokens that exceed column limit, OR exceed pixel limit
        over_px = tok_px > max_px and (any(_wide_script_px(c) > 0 for c in token) or needed > max_chars)
        if needed > max_chars or over_px:
            if current:
                flush()
            split_px = max_px if (over_px or tok_px > max_px) else None
            for n, chunk in enumerate(_split_wide(token, max_chars, max_px=split_px, is_code=is_code)):
                if n and joins is not None:
                    joins.append(len(lines))
                lines.append([(is_code, chunk)])
            continue
        if current and (line_len + needed > max_chars or line_px + tok_px > max_px):
            flush()
        current.append((is_code, token))
        line_len += needed
        line_px += tok_px
    flush()
    return lines or [[(False, "")]]


def split_qa_quote(text):
    """Split `Question || Punchline` only outside `{codeblock: ...}` and backtick code spans, preserving raw delimiters."""
    raw = str(text or "")
    if "||" not in raw:
        return None
    pos, length = 0, len(raw)
    while pos < length:
        if raw[pos] == "{":
            cb = _CODEBLOCK_RE.match(raw, pos)
            if cb:
                depth, cursor = 1, cb.end()
                while cursor < length and depth > 0:
                    depth += (raw[cursor] == "{") - (raw[cursor] == "}")
                    cursor += 1
                if depth == 0:
                    pos = cursor
                    continue
        if raw[pos] == "`":
            end = raw.find("`", pos + 1)
            if end != -1:
                pos = end + 1
                continue
        if raw.startswith("||", pos):
            left, right = raw[:pos].strip(), raw[pos + 2:].strip()
            return (left, right) if (left and right) else None
        pos += 1
    return None


def call_provider(
    name, url, api_key, model, extra_payload=None, history=(), *,
    system_prompt=None, user_prompt=None, timeout=25, require_svg=False,
):
    sys_p = SYSTEM_PROMPT if system_prompt is None else system_prompt
    usr_p = USER_PROMPT if user_prompt is None else user_prompt
    user_content = f"{usr_p}\n{json.dumps(list(history), ensure_ascii=False)}"
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": sys_p}, {"role": "user", "content": user_content}],
        "temperature": 1.0,
    }
    if extra_payload:
        payload.update(extra_payload)
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json", "User-Agent": "wikiepeidia-ai-quote/1.0"}
    if name == "openrouter":
        headers["HTTP-Referer"] = "https://github.com/wikiepeidia/wikiepeidia"
        headers["X-Title"] = "wikiepeidia profile quote"
    request = Request(url, data=json.dumps(payload).encode("utf8"), headers=headers, method="POST")
    with urlopen(request, timeout=timeout) as response:
        data = json.load(response)
    if not isinstance(data, dict):
        raise ValueError("Unexpected API response type")
    choices = data.get("choices") or []
    if not choices or not isinstance(choices[0], dict):
        raise ValueError("Missing choices in API response")
    message = choices[0].get("message")
    if not isinstance(message, dict):
        raise ValueError("Missing message in API response")
    actual_model = data.get("model") or model
    parsed = parse_quote_response(message.get("content") or "", actual_model)
    if not parsed:
        raise ValueError(f"no usable quote from {actual_model} (finish_reason={choices[0].get('finish_reason')})")
    if require_svg:
        if not parsed[2]:
            raise ValueError(f"no usable AI SVG from {actual_model}")
        return parsed
    return parsed[0], parsed[1]


def _discover_groq_models(groq_key):
    """Lazily fetch live Groq model IDs only when actually generating (never on rotation-only runs)."""
    if GROQ_AVAILABLE:
        return list(GROQ_AVAILABLE)
    if os.environ.get("GROQ_DISCOVER_MODELS") != "1" or not groq_key:
        return []
    if groq_key in _GROQ_LIVE_CACHE:
        return _GROQ_LIVE_CACHE[groq_key]
    headers = {"Authorization": f"Bearer {groq_key}", "User-Agent": "wikiepeidia-ai-quote/1.0"}
    try:
        with urlopen(Request(GROQ_MODELS_URL, headers=headers), timeout=8) as response:
            data = json.load(response)
        items = (data.get("data") or []) if isinstance(data, dict) else []
        models = [item["id"] for item in items if isinstance(item, dict) and isinstance(item.get("id"), str)]
    except (HTTPError, OSError, http.client.HTTPException, ValueError, KeyError, TypeError):
        models = []
    _GROQ_LIVE_CACHE[groq_key] = models
    return models


def _resolve_groq_models(groq_key):
    available = _discover_groq_models(groq_key)
    qwen = max((m for m in available if m.startswith("qwen/qwen3")), default=None)
    configured = tuple(
        (qwen, extra) if (qwen and mid.startswith("qwen/qwen3")) else (mid, extra)
        for mid, extra in GROQ_MODELS
    )
    return [m for m in configured if not available or m[0] in available]


def fetch_ai_quote(rng=None, history=(), *, exhausted=None, profile=None, svg_out=None):
    rng = rng or random
    skip = exhausted if exhausted is not None else set()
    prof_cfg = PROMPT_PROFILES.get(profile) if profile else None
    wants_svg = (profile == "xkcd_slop" and svg_out is not None)
    candidates = []
    groq_key = (os.environ.get("GROK_API_KEY") or os.environ.get("GROQ_API_KEY") or "").strip()
    openrouter_key = (os.environ.get("OPENROUTER_API_KEY") or "").strip()
    groq_models = []
    if groq_key and ("groq", "*") not in skip:
        groq_models = [m for m in _resolve_groq_models(groq_key) if ("groq", m[0]) not in skip]
        groq_models = rng.sample(groq_models, len(groq_models))
    openrouter_cand = None
    if openrouter_key and ("openrouter", "*") not in skip:
        openrouter_cand = (
            "openrouter", OPENROUTER_URL, openrouter_key, "openrouter/free",
            {"max_tokens": OPENROUTER_MAX_TOKENS, "reasoning": {"effort": "low"}},
        )
    if groq_models and openrouter_cand:
        if rng.random() < GROQ_PRIMARY_WEIGHT:
            candidates = [("groq", GROQ_URL, groq_key, *groq_models[0]), openrouter_cand]
        else:
            candidates = [openrouter_cand, ("groq", GROQ_URL, groq_key, *groq_models[0])]
    elif groq_models:
        candidates = [("groq", GROQ_URL, groq_key, *groq_models[0])]
    elif openrouter_cand:
        candidates = [openrouter_cand]
    candidates += [("groq-fallback", GROQ_URL, groq_key, *model) for model in groq_models[1:]]
    prompt_history = list(history)[-HISTORY_PROMPT_LIMIT:]
    for name, url, key, model, extra in candidates:
        provider_group = "openrouter" if name == "openrouter" else "groq"
        if (provider_group, "*") in skip or (provider_group, model) in skip:
            continue
        try:
            call_extra = dict(extra) if extra else {}
            if wants_svg:
                if provider_group == "openrouter":
                    call_extra["max_tokens"] = max(call_extra.get("max_tokens", OPENROUTER_MAX_TOKENS), 2560)
                else:
                    call_extra["max_completion_tokens"] = max(call_extra.get("max_completion_tokens", 1024), 2048)
                res = call_provider(
                    name, url, key, model, call_extra, prompt_history,
                    system_prompt=prof_cfg["system_prompt"], user_prompt=prof_cfg["user_prompt"],
                    timeout=40, require_svg=True,
                )
                quote, author, safe_svg = res
            elif prof_cfg:
                quote, author = call_provider(
                    name, url, key, model, call_extra, prompt_history,
                    system_prompt=prof_cfg["system_prompt"], user_prompt=prof_cfg["user_prompt"],
                )
                safe_svg = None
            else:
                quote, author = call_provider(name, url, key, model, extra, prompt_history)
                safe_svg = None
            normalized = comparable_quote(quote)
            if any(SequenceMatcher(None, normalized, comparable_quote(old)).ratio() >= 0.86 for old in history):
                raise ValueError("Repeated quote")
            if wants_svg and safe_svg:
                svg_out["svg"] = safe_svg
            return quote, author, True
        except HTTPError as error:
            if error.code == 401:
                skip.add((provider_group, "*"))
            elif error.code in (403, 429):
                # OpenRouter free cap/auth is global; Groq 403 (model permissions) & 429 (quota) are per-model.
                skip.add(("openrouter", "*") if provider_group == "openrouter" else ("groq", model))
            hint = " — key may be expired" if error.code in (401, 403) else ""
            print(f"::warning::AI quote provider {name} ({model}) failed (HTTP {error.code}{hint}).")
        except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError) as error:
            print(f"::warning::AI quote provider {name} ({model}) failed ({type(error).__name__}: {error}).")
    print("::warning::All AI quote providers unavailable; using built-in fallback quote.")
    quote, author = rng.choice(FALLBACK_QUOTES)
    return quote, author, False


def render_quote_svg(quote, author, output_path=Path("images/ai-quote.svg")):
    clean_quote = _safe_slice(_strip_quotes(quote) or FALLBACK_QUOTES[0][0], 260)
    clean_author = _safe_slice(_strip_quotes(author) or FALLBACK_QUOTES[0][1], 100)
    segments = tokenize_quote(clean_quote)
    plain_title = "".join(val for _, val in segments)
    prose_only = "".join(val for is_code, val in segments if not is_code)
    is_rtl = _is_rtl_text(prose_only)
    quote_upright = _needs_upright_font(prose_only)
    author_upright = _needs_upright_font(clean_author)
    joins = []
    lines = _wrap_segments(segments, max_chars=66, joins=joins)
    author_line = _truncate_width(f"- {clean_author}", 58, max_px=584.0, font_px=15.0)
    tall = _has_tall_script(plain_title)
    line_height, start_y, width = (28 if tall else 26 if (is_rtl or quote_upright) else 24), 42, 640
    author_y = start_y + (len(lines) - 1) * line_height + 34
    height = author_y + 24
    elements = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img">',
        f'<title>{escape(plain_title)} — {escape(clean_author)}</title>',
        f'<style>{STYLE}</style>',
        f'<rect class="surface" x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="10"/>',
    ]
    text_x = width - 26 if is_rtl else 26
    dir_attrs = ' direction="rtl" unicode-bidi="embed" text-anchor="start"' if is_rtl else ""
    quote_cls = ' class="upright"' if quote_upright else ""
    open_mark, close_mark = ("”", "“") if is_rtl else ("“", "”")
    for idx, line_tokens in enumerate(lines):
        y, spans = start_y + idx * line_height, []
        if idx == 0:
            spans.append(f'<tspan class="mark">{open_mark}</tspan>')
        for is_code, part in line_tokens:
            if is_code:
                spans.append(f'<tspan class="code">{f"\u2066{escape(part)}\u2069" if is_rtl else escape(part)}</tspan>')
            elif is_rtl and _is_kaomoji_token(part):
                spans.append(f"\u2066{escape(part)}\u2069")
            else:
                spans.append(escape(part))
        if idx == len(lines) - 1:
            spans.append(f'<tspan class="mark">{close_mark}</tspan>')
        marks_px = (12.0 if idx == 0 else 0.0) + (12.0 if idx == len(lines) - 1 else 0.0)
        fit = ' textLength="588" lengthAdjust="spacingAndGlyphs"' if _est_tokens_px(line_tokens) + marks_px > 588 else ""
        join = ' data-join="1"' if idx in joins else ""
        elements.append(f'<text x="{text_x}" y="{y}"{quote_cls}{dir_attrs}{fit}{join}>{"".join(spans)}</text>')
    author_cls = "author upright" if author_upright else "author"
    author_rtl = _is_rtl_text(clean_author)
    author_x, author_anchor = (26, "start") if is_rtl else (width - 26, "end")
    author_dir = ' direction="rtl" unicode-bidi="plaintext"' if author_rtl else ' unicode-bidi="plaintext"'
    if author_rtl and not is_rtl:
        author_anchor, author_x = "start", width - 26
    elif author_rtl and is_rtl:
        author_anchor, author_x = "end", 26
    author_fit = ' textLength="588" lengthAdjust="spacingAndGlyphs"' if _est_line_px(author_line, 15.0) > 592 else ""
    elements.append(f'<text x="{author_x}" y="{author_y}" class="{author_cls}" text-anchor="{author_anchor}"'
                    f'{author_dir}{author_fit}>{escape(author_line)}</text>')
    elements.append("</svg>")
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(("\n".join(elements) + "\n").encode("utf8"))
    return output_path


def _fill_batch_count():
    raw = (os.environ.get("FILL_QUOTES") or "").strip()
    if not raw:
        return 1
    try:
        return max(1, min(MAX_FILL_BATCH, int(raw)))
    except ValueError:
        return 1


def _card_profile(card):
    return card[2].get("profile") if len(card) >= 3 and isinstance(card[2], dict) else None


def _card_svg(card):
    return card[2].get("svg") if len(card) >= 3 and isinstance(card[2], dict) else None


def _style_fallback_candidates(style):
    preferred = [STYLE_FALLBACKS[style]] if style in STYLE_FALLBACKS else []
    rest = [fb for fb in FALLBACK_QUOTES if fb not in preferred]
    return preferred + rest


def _is_qa_quote(text):
    return split_qa_quote(text) is not None


def _is_other_profile(card, want_prof):
    """True when `card` belongs to a different active card's dedicated profile (never steal cross-profile)."""
    prof = _card_profile(card)
    if not (want_prof and prof and prof in PROMPT_PROFILES and prof != want_prof):
        return False
    if prof == "qa_antijoke" and not _is_qa_quote(card[0]):
        return False
    if prof == "xkcd_slop" and not _card_svg(card):
        return False
    return True


def pick_classic_entry(archive, current=None, pinned_keys=(), rng=None, *, classic_fresh=None):
    """Pick a quote strictly for `classic` (`ai-quote.svg`), isolated to `surreal_life` (untagged legacy only as bridge)."""
    if classic_fresh is not None:
        return classic_fresh[0], classic_fresh[1]
    rng = rng or random
    pool = list(archive or ())
    pinned = set(pinned_keys or ())
    shown_key = comparable_quote(current or "")
    want_prof = STYLE_PROFILES.get("classic")
    # Single-entry bootstrap archive (non-QA, non-SVG, not pinned): keep it instead of flashing an "AI failed" fallback.
    if len(pool) == 1 and not _is_qa_quote(pool[0][0]) and not _card_svg(pool[0]) and comparable_quote(pool[0][0]) not in pinned:
        return pool[0][0], pool[0][1]
    for pred in (
        lambda c: not _is_qa_quote(c[0]) and not _card_svg(c) and _card_profile(c) == want_prof and comparable_quote(c[0]) not in pinned and comparable_quote(c[0]) != shown_key,
        lambda c: not _is_qa_quote(c[0]) and not _card_svg(c) and not _is_other_profile(c, want_prof) and comparable_quote(c[0]) not in pinned and comparable_quote(c[0]) != shown_key,
        lambda c: not _is_qa_quote(c[0]) and not _card_svg(c) and _card_profile(c) == want_prof and comparable_quote(c[0]) not in pinned,
        lambda c: not _is_qa_quote(c[0]) and not _card_svg(c) and not _is_other_profile(c, want_prof) and comparable_quote(c[0]) not in pinned,
    ):
        cands = [c for c in pool if pred(c)]
        if cands:
            alt = rng.choice(cands)
            return alt[0], alt[1]
    if "classic" in STYLE_FALLBACKS:
        return STYLE_FALLBACKS["classic"]
    return FALLBACK_QUOTES[0]


def pick_extra_entries(
    archive, primary_quote, count=len(EXTRA_QUOTE_CARDS), previous=None, rng=None,
    *, styles=None, force_fallback=False, pinned=None,
):
    """Pick `count` distinct `(quote, author, ai_svg)` entries strictly isolated to each card's dedicated profile."""
    rng = rng or random
    slot_styles = list(styles) if styles is not None else [s for s, _ in EXTRA_QUOTE_CARDS[:count]]
    while len(slot_styles) < count:
        slot_styles.append("classic")
    pinned_map = dict(pinned or {})
    used = {comparable_quote(primary_quote or "")}
    for pinned_card in pinned_map.values():
        used.add(comparable_quote(pinned_card[0]))
    prev_sets = [
        ({comparable_quote(x) for x in p if x} if isinstance(p, (list, tuple, set, frozenset))
         else ({comparable_quote(p)} if p else set()))
        for p in (previous or ())
    ]
    pool = list(archive or ())
    picked = []
    for idx in range(count):
        style = slot_styles[idx]
        if style in pinned_map:
            card = pinned_map[style]
            picked.append((card[0], card[1], _card_svg(card)))
            continue
        prev_avoid = prev_sets[idx] if idx < len(prev_sets) else set()
        want_prof = STYLE_PROFILES.get(style)
        is_joke = style == "joke"
        is_xkcd = style == "xkcd"
        style_fbs = _style_fallback_candidates(style)
        if force_fallback:
            candidates = [c for c in style_fbs if comparable_quote(c[0]) not in used and comparable_quote(c[0]) not in prev_avoid]
            if not candidates:
                candidates = [c for c in style_fbs if comparable_quote(c[0]) not in used] or style_fbs
            choice = candidates[0] if candidates[0] == STYLE_FALLBACKS.get(style) else rng.choice(candidates)
        else:
            def _own_match(c):
                if is_joke:
                    return _is_qa_quote(c[0])
                if is_xkcd:
                    return not _is_qa_quote(c[0]) and bool(_card_svg(c))
                return not _is_qa_quote(c[0]) and not _card_svg(c) and _card_profile(c) == want_prof

            # 1. Unused, not-previous archive entry strictly matching this card's dedicated profile/format.
            candidates = [
                c for c in pool
                if comparable_quote(c[0]) not in used and comparable_quote(c[0]) not in prev_avoid and _own_match(c)
            ]
            # 2. Unused, not-previous untagged/legacy entry ONLY (never steal another active card's profile!).
            if not candidates:
                candidates = [
                    c for c in pool
                    if comparable_quote(c[0]) not in used and comparable_quote(c[0]) not in prev_avoid
                    and not _is_other_profile(c, want_prof)
                    and (is_joke or not _is_qa_quote(c[0]))
                    and (is_xkcd or not _card_svg(c))
                ]
            # 3. Remaining unused own-profile entry (e.g. brand-new profile with 1 quote) before flashing an "AI failed" fallback.
            if not candidates:
                candidates = [c for c in pool if comparable_quote(c[0]) not in used and _own_match(c)]
            # 4. Unused, not-previous style fallback before repeating an untagged previous quote (Devin PR #102).
            if not candidates:
                candidates = [c for c in style_fbs if comparable_quote(c[0]) not in used and comparable_quote(c[0]) not in prev_avoid]
            # 5. Remaining unused untagged/legacy or fallback entries (still never cross-stealing active profiles).
            if not candidates:
                candidates = [
                    c for c in pool
                    if comparable_quote(c[0]) not in used and not _is_other_profile(c, want_prof)
                    and (is_joke or not _is_qa_quote(c[0]))
                    and (is_xkcd or not _card_svg(c))
                ]
            if not candidates:
                candidates = [c for c in style_fbs if comparable_quote(c[0]) not in used]
            if not candidates:
                candidates = style_fbs or pool
            choice = candidates[0] if (candidates and candidates[0] == STYLE_FALLBACKS.get(style) and candidates[0] not in pool) else rng.choice(candidates)
        picked.append((choice[0], choice[1], _card_svg(choice)))
        used.add(comparable_quote(choice[0]))
    return picked


def pick_extra_quotes(
    archive, primary_quote, count=len(EXTRA_QUOTE_CARDS), previous=None, rng=None,
    *, styles=None, force_fallback=False, pinned=None,
):
    """Pick `count` distinct non-repeating `(quote, author)` pairs for sibling UI cards."""
    return [
        (q, a)
        for q, a, _ in pick_extra_entries(
            archive, primary_quote, count=count, previous=previous, rng=rng,
            styles=styles, force_fallback=force_fallback, pinned=pinned,
        )
    ]


def pick_editorial_slides(
    archive, first_slide, exclude_keys=(), previous_slides=(), count=EDITORIAL_SLIDE_COUNT, rng=None,
    *, force_fallback=False,
):
    """Build up to `count` (5) distinct fresh `world_chaos` slides for the animated `ai-quote-editorial.svg` carousel."""
    rng = rng or random
    slides = [(first_slide[0], first_slide[1])]
    used = {comparable_quote(k) for k in exclude_keys if k} | {comparable_quote(first_slide[0])}
    prev_avoid = {comparable_quote(q) for q in (previous_slides or ()) if q}
    pool = list(archive or ())
    style_fbs = [c for c in _style_fallback_candidates("editorial") if not _is_qa_quote(c[0])]
    want_prof = STYLE_PROFILES.get("editorial")

    while len(slides) < count:
        if force_fallback:
            cands = [c for c in style_fbs if comparable_quote(c[0]) not in used and comparable_quote(c[0]) not in prev_avoid]
            if not cands:
                cands = [c for c in style_fbs if comparable_quote(c[0]) not in used]
        else:
            # 1. Fresh, non-previous `world_chaos` entries.
            cands = [
                c for c in pool
                if comparable_quote(c[0]) not in used and comparable_quote(c[0]) not in prev_avoid
                and not _is_qa_quote(c[0]) and not _card_svg(c) and _card_profile(c) == want_prof
            ]
            # 2. Fresh, non-previous untagged/legacy entries ONLY (never steal other profiles!).
            if not cands:
                cands = [
                    c for c in pool
                    if comparable_quote(c[0]) not in used and comparable_quote(c[0]) not in prev_avoid
                    and not _is_qa_quote(c[0]) and not _card_svg(c) and not _is_other_profile(c, want_prof)
                ]
            # 3. Remaining unused `world_chaos` entries (when 5..9 exist) before flashing "AI failed" slides.
            if not cands:
                cands = [
                    c for c in pool
                    if comparable_quote(c[0]) not in used
                    and not _is_qa_quote(c[0]) and not _card_svg(c) and _card_profile(c) == want_prof
                ]
            # 4. Non-previous Vietnamese style fallbacks.
            if not cands:
                cands = [c for c in style_fbs if comparable_quote(c[0]) not in used and comparable_quote(c[0]) not in prev_avoid]
            # 5. Remaining unused untagged/legacy or fallback slides.
            if not cands:
                cands = [
                    c for c in pool
                    if comparable_quote(c[0]) not in used
                    and not _is_qa_quote(c[0]) and not _card_svg(c) and not _is_other_profile(c, want_prof)
                ]
            if not cands:
                cands = [c for c in style_fbs if comparable_quote(c[0]) not in used]
        if not cands:
            break
        choice = rng.choice(cands)
        slides.append((choice[0], choice[1]))
        used.add(comparable_quote(choice[0]))
    return slides


def _load_prev_status():
    raw = _git_show(STATUS_PATH.as_posix())
    if not raw:
        return {}
    try:
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else {}
    except ValueError:
        return {}


def main():
    archive = load_archive()
    prev_status = _load_prev_status()
    current = card_from_svg(_git_show("images/ai-quote.svg"))
    prev_editorial_slides = []
    prev_extras = []
    for style, path in EXTRA_QUOTE_CARDS:
        raw_prev = _git_show(path.as_posix())
        if style == "editorial":
            prev_editorial_slides = slides_from_svg(raw_prev)
            prev_extras.append(prev_editorial_slides)
        else:
            card = card_from_svg(raw_prev)
            prev_extras.append(card[0] if card else "")
    batch = _fill_batch_count()
    now_utc = datetime.now(timezone.utc)
    last_gen_utc = _last_generated_utc()
    exhausted = set()
    fresh_entries = []
    status_trace = {}
    primary_profile = pick_prompt_profile(archive)
    quote, author, source = choose_quote(
        archive,
        current and current[0],
        force_new=(True if batch > 1 else None),
        now_utc=now_utc,
        last_gen_utc=last_gen_utc,
        exhausted=exhausted,
        profile=primary_profile,
        status_out=status_trace,
        bootstrap_profiles=True,
    )
    if source == "new" and archive:
        fresh_entries.append(archive[-1])
    if batch > 1 and source == "new":
        for _ in range(batch - 1):
            extra_profile = pick_prompt_profile(archive)
            svg_box = {} if extra_profile == "xkcd_slop" else None
            fetch_kw = {"history": [card[0] for card in archive], "exhausted": exhausted, "profile": extra_profile}
            if svg_box is not None:
                fetch_kw["svg_out"] = svg_box
            extra_q, extra_a, from_api = fetch_ai_quote(**fetch_kw)
            if not from_api and extra_profile == "xkcd_slop":
                text_prof = pick_prompt_profile(archive, exclude={"xkcd_slop"})
                if text_prof:
                    svg_box = None
                    extra_profile = text_prof
                    extra_q, extra_a, from_api = fetch_ai_quote(
                        history=[card[0] for card in archive], exhausted=exhausted, profile=text_prof,
                    )
            if not from_api:
                status_trace["api_attempted"] = True
                status_trace["api_ok"] = False
                break
            has_svg = bool(svg_box and svg_box.get("svg"))
            stored_profile = _effective_profile(archive, extra_profile, extra_q, has_svg)
            meta = {"profile": stored_profile} if stored_profile else None
            if has_svg:
                meta = dict(meta or {}, svg=svg_box["svg"])
            entry = (extra_q, extra_a, meta) if meta else (extra_q, extra_a)
            archive.append(entry)
            if len(archive) > MAX_ARCHIVE:
                del archive[:-MAX_ARCHIVE]
            fresh_entries.append(entry)
            quote, author = extra_q, extra_a

    # Pin every freshly generated quote directly onto its exact owning card so profiles never mix.
    pinned = {}
    classic_fresh = None
    for entry in reversed(fresh_entries):
        prof = _card_profile(entry)
        target_style = PROFILE_TO_STYLE.get(prof)
        if _is_qa_quote(entry[0]):
            if "joke" not in pinned:
                pinned["joke"] = entry
        elif _card_svg(entry):
            if "xkcd" not in pinned:
                pinned["xkcd"] = entry
        elif target_style == "classic":
            if classic_fresh is None:
                classic_fresh = entry
        elif target_style and target_style not in ("joke", "xkcd") and len(archive) > 1:
            if target_style not in pinned:
                pinned[target_style] = entry

    # Reserve an eligible AI-drawn comic for xkcd BEFORE classic/text cards can steal its caption (Devin PR #102).
    if "xkcd" not in pinned and source != "fallback" and archive:
        xkcd_idx = next((i for i, (s, _) in enumerate(EXTRA_QUOTE_CARDS) if s == "xkcd"), None)
        prev_xkcd = comparable_quote(prev_extras[xkcd_idx]) if xkcd_idx is not None else ""
        used_pinned = {comparable_quote(c[0]) for c in pinned.values()}
        comic_pool = [
            c for c in archive
            if _card_svg(c) and not _is_qa_quote(c[0])
            and comparable_quote(c[0]) not in used_pinned
            and comparable_quote(c[0]) != prev_xkcd
        ]
        if comic_pool:
            pinned["xkcd"] = random.choice(comic_pool)

    pinned_keys = {comparable_quote(c[0]) for c in pinned.values()}
    if source == "fallback":
        if "classic" in STYLE_FALLBACKS and _is_qa_quote(quote):
            quote, author = STYLE_FALLBACKS["classic"]
    elif archive:
        quote, author = pick_classic_entry(
            archive, current and current[0], pinned_keys=pinned_keys, classic_fresh=classic_fresh,
        )

    stride = 1 if needs_profile_bootstrap(archive) else generate_stride_hours(len(archive))
    print(f"::notice::AI quote: {source} ({len(archive)} archived, stride={stride}h, utc={now_utc.hour:02d}h, batch={batch}).")
    render_quote_svg(quote, author)
    extra_entries = pick_extra_entries(
        archive, quote, count=len(EXTRA_QUOTE_CARDS), previous=prev_extras,
        styles=[s for s, _ in EXTRA_QUOTE_CARDS], force_fallback=(source == "fallback"),
        pinned=pinned,
    )
    all_shown_keys = {comparable_quote(quote)} | {comparable_quote(eq) for eq, _, _ in extra_entries}
    this_mod = sys.modules[__name__]
    for (style, path), (eq, ea, esvg) in zip(EXTRA_QUOTE_CARDS, extra_entries):
        if style == "editorial":
            ed_slides = pick_editorial_slides(
                archive, (eq, ea), exclude_keys=all_shown_keys, previous_slides=prev_editorial_slides,
                count=EDITORIAL_SLIDE_COUNT, force_fallback=(source == "fallback"),
            )
            render_styled_quote_svg(this_mod, eq, ea, style, path, slides=ed_slides)
        else:
            render_styled_quote_svg(this_mod, eq, ea, style, path, ai_svg=esvg)
    ARCHIVE_PATH.parent.mkdir(parents=True, exist_ok=True)
    ARCHIVE_PATH.write_text(json.dumps(archive, ensure_ascii=False, indent=0) + "\n", encoding="utf8")

    # Persist lightweight generation health telemetry so status_card.py catches silent AI API failures even when rotating.
    api_attempted = bool(status_trace.get("api_attempted"))
    api_ok = bool(status_trace.get("api_ok")) if api_attempted else prev_status.get("last_api_ok", True)
    prev_fails = int(prev_status.get("consecutive_api_failures") or 0) if str(prev_status.get("consecutive_api_failures", "0")).isdigit() else 0
    consecutive_fails = (0 if api_ok else prev_fails + 1) if api_attempted else prev_fails
    status_doc = {
        "utc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": source,
        "archive_size": len(archive),
        "stride_hours": stride,
        "api_attempted": api_attempted,
        "last_api_ok": bool(api_ok),
        "consecutive_api_failures": consecutive_fails,
        "last_api_ok_utc": (now_utc.strftime("%Y-%m-%dT%H:%M:%SZ") if (api_attempted and api_ok) else prev_status.get("last_api_ok_utc")),
    }
    STATUS_PATH.write_text(json.dumps(status_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf8")

    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf8") as output:
            print(f"from_api={'true' if source == 'new' else 'false'}", file=output)
            print(f"publish={'false' if source == 'fallback' else 'true'}", file=output)


if __name__ == "__main__":
    main()
