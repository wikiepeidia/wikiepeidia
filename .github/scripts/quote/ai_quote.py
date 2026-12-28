"""Generate a daily funny AI programming quote SVG via Groq and OpenRouter."""

import http.client
import json
import os
import random
import re
import subprocess
import sys
import unicodedata
from difflib import SequenceMatcher
from html import escape
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from xml.etree import ElementTree

_SCRIPTS = Path(__file__).resolve().parents[1]
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

_CFG = json.loads((_SCRIPTS / "data" / "quote-config.json").read_text(encoding="utf8"))
SYSTEM_PROMPT = _CFG["system_prompt"]
USER_PROMPT = _CFG["user_prompt"]
TARGET_LANGUAGES = tuple(_CFG["target_languages"])
FALLBACK_QUOTES = [tuple(q) for q in _CFG["fallback_quotes"]]
_ENGLISH_EVIDENCE_WORDS = frozenset(_CFG["english_evidence_words"])
_ASCII_WORDS_BY_LANGUAGE = {
    lang.lower(): frozenset(words) - _ENGLISH_EVIDENCE_WORDS
    for lang, words in _CFG["ascii_words_by_language"].items()
}
_ASCII_NON_ENGLISH_WORDS = frozenset().union(*_ASCII_WORDS_BY_LANGUAGE.values())
_QUOTE_PAIRS = tuple(tuple(p) for p in _CFG["quote_pairs"])

GROQ_AVAILABLE = os.environ.get("GROQ_AVAILABLE_MODELS", "").split()
GROQ_MODELS = (
    ("openai/gpt-oss-120b", {"max_completion_tokens": 1024, "reasoning_effort": "low"}),
    ("openai/gpt-oss-20b", {"max_completion_tokens": 1024, "reasoning_effort": "low"}),
    (max((m for m in GROQ_AVAILABLE if m.startswith("qwen/qwen3")), default="qwen/qwen3.8-27b"),
     {"max_completion_tokens": 1024}),
)

OUTPUT_REF = "refs/remotes/origin/ai-quote-output"
ARCHIVE_PATH = Path("images/ai-quotes.json")
NEW_QUOTE_CHANCE = 0.40
NON_ENGLISH_ROTATE_CHANCE = 0.90
MIN_ARCHIVE = 12
SVG_NS = "{http://www.w3.org/2000/svg}"

STYLE = """
text { font: italic 16px -apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans', 'Noto Sans Arabic', Tahoma, 'PingFang SC', 'Microsoft YaHei', 'Noto Sans CJK SC', 'Noto Sans JP', 'Malgun Gothic', 'Apple Color Emoji', 'Segoe UI Emoji', 'Noto Color Emoji', 'Segoe UI Symbol', 'Apple Symbols', 'Noto Sans Symbols 2', sans-serif; fill: #1f2328 }
.surface { fill: #ffffff; stroke: #d1d9e0; stroke-width: 1 }
.mark { font: normal 700 22px Georgia, 'Times New Roman', serif; fill: #2563eb }
.code { font: normal 600 14.5px ui-monospace, 'Cascadia Code', Consolas, 'Liberation Mono', monospace; fill: #b45309 }
.author { font: italic 15px -apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans', 'Noto Sans Arabic', Tahoma, 'PingFang SC', 'Microsoft YaHei', 'Noto Sans CJK SC', 'Noto Sans JP', 'Malgun Gothic', 'Apple Color Emoji', 'Segoe UI Emoji', 'Noto Color Emoji', 'Segoe UI Symbol', 'Apple Symbols', 'Noto Sans Symbols 2', sans-serif; fill: #2563eb }
.upright { font-style: normal }
@media (prefers-color-scheme: dark) {
  text { fill: #e6edf3 }
  .surface { fill: #0d1117; stroke: #30363d }
  .mark, .author { fill: #58a6ff }
  .code { fill: #ffa657 }
}
"""

_XML_ILLEGAL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff\ufffe\uffff]")
_KAOMOJI_SPAN = re.compile(
    r"¯\\_\([^)]{1,8}\)_/¯"
    r"|\(ツ\)"
    r"|\([^)\s]{1,12}\)[╯ﾉ]\s*︵\s*[┻┬][━─][┻┬]"
    r"|(?:[ʕっづ]\s*)?\([^)\s]{0,8}[◕□■ᴥ‿⌐┻━╯][^)\s]{0,8}\)[ʔづﾉ╯]*"
    r"|ʕ[^)\s]{1,8}ʔ"
)
_STRICT_ENGLISH_WORDS = frozenset({
    "the", "that", "this", "with", "they", "their", "would", "could", "should",
    "because", "instead", "never", "always", "every", "about", "after", "before", "your", "which", "where",
    "when", "while", "into", "other", "there", "these", "those",
    "doesn't", "don't", "didn't", "won't", "can't", "it's", "i'm", "i've", "you're", "we're", "they're",
})
_NARROW_CHARS = frozenset("ilI1|.,;:'!` ()[]{}/\\-tfjr")
_WIDE_CHARS = frozenset("MWmw@%&")


def _git_show(path, commit=OUTPUT_REF):
    blob = subprocess.run(["git", "show", f"{commit}:{path}"], capture_output=True)
    return blob.stdout if blob.returncode == 0 else None


def card_from_svg(svg_bytes):
    try:
        root = ElementTree.fromstring(svg_bytes)
    except (ElementTree.ParseError, TypeError):
        return None
    title = root.findtext(f"{SVG_NS}title") or ""
    if " — " not in title:
        return None
    lines, shown = [], ""
    for text in root.iter(f"{SVG_NS}text"):
        if "author" in (text.get("class") or "").split():
            shown = "".join(text.itertext()).strip().removeprefix("- ").rstrip("…")
            continue
        parts = [text.text or ""]
        for span in text:
            if span.get("class") == "code":
                parts.append("{codeblock: " + (span.text or "") + "}")
            elif span.get("class") != "mark":
                parts.append(span.text or "")
            parts.append(span.tail or "")
        line = "".join(parts).strip()
        if text.get("data-join") and lines:
            if lines[-1].endswith("}") and line.startswith("{codeblock: "):
                lines[-1], line = lines[-1][:-1], line[len("{codeblock: "):]
            lines[-1] += line
        else:
            lines.append(line)
    quote = " ".join(line for line in lines if line)
    isolates = str.maketrans("", "", "\u2066\u2067\u2068\u2069")
    quote, shown = quote.translate(isolates), shown.translate(isolates)
    cut = title.rfind(f" — {shown}") if shown else -1
    author = title[cut + 3:] if cut >= 0 else title.rsplit(" — ", 1)[1]
    return (quote, author) if quote else None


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
                    if not isinstance(meta, dict) or not isinstance(meta.get("lang"), str) or not meta["lang"].strip():
                        raise ValueError("Invalid archive metadata")
                    out.append((q, a, {"lang": meta["lang"].strip()}))
                else:
                    out.append((q, a))
            return out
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
    return archive


def _strip_kaomoji(text):
    return _KAOMOJI_SPAN.sub(" ", str(text or ""))


def _prose_only(text):
    return _strip_kaomoji("".join(val for is_code, val in tokenize_quote(str(text or "")) if not is_code))


def _prose_or_code(text):
    prose = _prose_only(text)
    if any(unicodedata.category(ch).startswith("L") for ch in prose):
        return prose
    return _strip_kaomoji("".join(val for _, val in tokenize_quote(str(text or ""))))


def _is_non_english(text):
    sample = _prose_or_code(text)
    return any(ord(ch) > 127 and unicodedata.category(ch).startswith("L") for ch in sample)


def _code_natural_words(text):
    """Extract plain natural-language ASCII words from code-only text, skipping paths, extensions, flags, and identifiers."""
    words = []
    for raw in re.split(r"\s+", str(text or "").strip()):
        tok = raw.strip("\"'`()[]{}:;,!?").rstrip(".")
        if tok and re.fullmatch(r"[A-Za-z]+(?:'[A-Za-z]+)?", tok):
            words.append(tok.lower())
    return words


def _ascii_words_for_language(target_language):
    if not isinstance(target_language, str) or not target_language.strip():
        return _ASCII_NON_ENGLISH_WORDS
    head = target_language.split("(", 1)[0].strip().lower()
    for part in (head, *(p.strip() for p in head.split("/"))):
        if part in _ASCII_WORDS_BY_LANGUAGE:
            return _ASCII_WORDS_BY_LANGUAGE[part]
    return _ASCII_NON_ENGLISH_WORDS


def _has_verified_non_english_evidence(text, target_language=None):
    if _is_non_english(text):
        return True
    vocab = _ascii_words_for_language(target_language)
    prose_words = re.findall(r"[a-z]+(?:'[a-z]+)?", _prose_only(text).lower())
    if prose_words:
        non_en_hits = sum(word in vocab for word in prose_words)
        en_hits = sum(word in _ENGLISH_EVIDENCE_WORDS for word in prose_words)
        return (non_en_hits >= 2 and non_en_hits > en_hits) or (non_en_hits >= 1 and en_hits == 0)
    # Code-only ASCII quotes inspect plain natural-language words only (never file paths, extensions, or flags)
    # and require >=2 distinct words in the requested language so commands like `vi /etc/php.ini` stay English fallback.
    code_words = _code_natural_words(_prose_or_code(text))
    non_en_distinct = len({word for word in code_words if word in vocab})
    en_hits = sum(word in _ENGLISH_EVIDENCE_WORDS for word in code_words)
    return non_en_distinct >= 2 and non_en_distinct > en_hits


def _letter_script(ch):
    if not unicodedata.category(ch).startswith("L"):
        return None
    code = ord(ch)
    if code <= 0x024F or 0x1E00 <= code <= 0x1EFF:
        return "LATIN"
    if 0x0370 <= code <= 0x03FF or 0x1F00 <= code <= 0x1FFF:
        return "GREEK"
    if 0x0400 <= code <= 0x052F:
        return "CYRILLIC"
    if 0x0590 <= code <= 0x05FF:
        return "HEBREW"
    if (0x0600 <= code <= 0x06FF or 0x0750 <= code <= 0x077F or 0x08A0 <= code <= 0x08FF
            or 0xFB50 <= code <= 0xFDFF or 0xFE70 <= code <= 0xFEFF):
        return "ARABIC"
    if 0x0900 <= code <= 0x097F:
        return "DEVANAGARI"
    if 0x0980 <= code <= 0x09FF:
        return "BENGALI"
    if 0x0B80 <= code <= 0x0BFF:
        return "TAMIL"
    if 0x0E00 <= code <= 0x0E7F:
        return "THAI"
    if 0x0E80 <= code <= 0x0EFF:
        return "LAO"
    if 0x1000 <= code <= 0x109F:
        return "MYANMAR"
    if 0x1200 <= code <= 0x137F:
        return "ETHIOPIC"
    if 0x1780 <= code <= 0x17FF:
        return "KHMER"
    if 0x3040 <= code <= 0x30FF or 0x31F0 <= code <= 0x31FF:
        return "KANA"
    if 0xAC00 <= code <= 0xD7AF or 0x1100 <= code <= 0x11FF or 0x3130 <= code <= 0x318F:
        return "HANGUL"
    if 0x3400 <= code <= 0x9FFF or 0xF900 <= code <= 0xFAFF or 0x20000 <= code <= 0x2FA1F:
        return "HAN"
    return "OTHER"


def _script_counts(text, *, include_code=False, merge_cjk=True):
    parts = [val for is_code, val in tokenize_quote(str(text or "")) if include_code or not is_code]
    cleaned = _strip_kaomoji(" ".join(parts))
    counts = {}
    for ch in cleaned:
        script = _letter_script(ch)
        if not script:
            continue
        key = "CJK" if (merge_cjk and script in ("HAN", "KANA")) else script
        counts[key] = counts.get(key, 0) + 1
    return counts


def _target_scripts(target_language):
    if not isinstance(target_language, str) or not target_language.strip():
        return {"LATIN"}
    match = re.search(r"\(([^)]+)\)", target_language)
    native = match.group(1) if match else target_language
    scripts = {s for ch in native if (s := _letter_script(ch))}
    if "japanese" in target_language.lower():
        scripts |= {"HAN", "KANA"}
    return scripts or {"LATIN"}


def _foreign_script_limit(script):
    if script in ("HAN", "KANA", "HANGUL"):
        return 1
    return 3 if script == "LATIN" else 2


def _validate_single_language(quote, author, target_language):
    """Return 'ok', 'english_fallback', or 'reject' for a provider response against one target language."""
    expected = _target_scripts(target_language)
    q_all = _script_counts(quote, include_code=True, merge_cjk=False)
    a_all = _script_counts(author, include_code=True, merge_cjk=False)
    combined = dict(q_all)
    for script, n in a_all.items():
        combined[script] = combined.get(script, 0) + n
    if expected == {"LATIN"}:
        if any(n >= _foreign_script_limit(script) for script, n in combined.items() if script != "LATIN"):
            return "reject"
        prose_words = re.findall(r"[a-z]+(?:'[a-z]+)?", _prose_only(quote).lower())
        check_words = prose_words if prose_words else _code_natural_words(_prose_or_code(quote))
        if len({w for w in check_words if w in _STRICT_ENGLISH_WORDS}) >= 3 and (
            _is_non_english(quote) or len({w for w in check_words if w in _ASCII_NON_ENGLISH_WORDS}) >= 2
        ):
            return "reject"
        if not _has_verified_non_english_evidence(quote, target_language):
            if len({w for w in check_words if w in _ASCII_NON_ENGLISH_WORDS}) >= 2 and _has_verified_non_english_evidence(quote):
                return "reject"
            return "english_fallback"
        return "ok"
    non_latin_total = sum(n for script, n in combined.items() if script != "LATIN")
    if non_latin_total == 0 and not _has_verified_non_english_evidence(quote):
        return "english_fallback"
    if sum(q_all.get(script, 0) for script in expected) < 3:
        return "reject"
    if any(n >= _foreign_script_limit(script) for script, n in q_all.items() if script not in expected):
        return "reject"
    if any(n >= _foreign_script_limit(script) for script, n in a_all.items() if script not in expected):
        return "reject"
    return "ok"


def _is_polyglot_mix(card):
    if isinstance(card, (list, tuple)) and len(card) >= 3 and isinstance(card[2], dict):
        lang = card[2].get("lang")
        if isinstance(lang, str):
            low = lang.strip().lower()
            if "mix of " in low or "polyglot" in low:
                return True
    quote = card[0] if isinstance(card, (list, tuple)) and card else ""
    prose_counts = _script_counts(quote, include_code=False, merge_cjk=True)
    quote_counts = prose_counts if prose_counts else _script_counts(quote, include_code=True, merge_cjk=True)
    non_latin = {s: n for s, n in quote_counts.items() if s != "LATIN" and n >= 3}
    if len(non_latin) >= 2 or (len(non_latin) >= 1 and quote_counts.get("LATIN", 0) >= 12):
        return True
    if isinstance(card, (list, tuple)) and len(card) >= 2:
        author_counts = _script_counts(card[1], include_code=True, merge_cjk=True)
        if any(n >= 4 and s not in non_latin for s, n in author_counts.items() if s != "LATIN"):
            return True
    return False


def _card_is_non_english(card):
    if _is_polyglot_mix(card):
        return False
    if isinstance(card, (list, tuple)) and len(card) >= 3 and isinstance(card[2], dict):
        lang = card[2].get("lang")
        if isinstance(lang, str) and lang.strip():
            return not lang.strip().lower().startswith("english")
    return _is_non_english(card[0])


def pick_target_language(rng=None):
    return (rng or random).choice(TARGET_LANGUAGES)


def choose_quote(archive, current=None, rng=None):
    rng = rng or random
    if len(archive) < MIN_ARCHIVE or rng.random() < NEW_QUOTE_CHANCE:
        meta = {}
        quote, author, from_api = fetch_ai_quote(rng, history=[card[0] for card in archive], meta=meta)
        if from_api:
            lang = meta.get("lang")
            if isinstance(lang, str) and lang.strip() and _has_verified_non_english_evidence(quote):
                archive.append((quote, author, {"lang": lang.strip()}))
            else:
                archive.append((quote, author))
            return quote, author, "new"
        if not archive:
            return quote, author, "fallback"
    shown = comparable_quote(current or "")
    pool = [card for card in archive if comparable_quote(card[0]) != shown] or archive
    non_en = [card for card in pool if _card_is_non_english(card)]
    if non_en and rng.random() < NON_ENGLISH_ROTATE_CHANCE:
        pool = non_en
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
                cleaned = cleaned[len(left):-len(right)].strip()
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


def parse_quote_payload(raw_content, model_name=""):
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
        return _sliced(quote, author, model_name)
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
    return _sliced(quote, author, model_name) if quote else None


def _sliced(quote, author, model_name):
    quote = _safe_slice(quote, 260)
    return (quote, _safe_slice(_byline(author, model_name), 100)) if quote else None


def tokenize_quote(text):
    segments, pos, buf, length = [], 0, [], len(text)
    while pos < length:
        codeblock = re.match(r"\{codeblock\s*:", text[pos:], re.IGNORECASE)
        if codeblock:
            depth, cursor = 1, pos + codeblock.end()
            while cursor < length and depth > 0:
                depth += (text[cursor] == "{") - (text[cursor] == "}")
                cursor += 1
            if depth == 0:
                inner = " ".join(text[pos + codeblock.end():cursor - 1].split()).strip()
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


def _split_wide(token, max_chars):
    chunks, cur, width = [], [], 0
    for cluster in _graphemes(token):
        w = _cluster_width(cluster)
        if cur and w > 0 and width + w > max_chars:
            chunks.append("".join(cur))
            cur, width = [], 0
        cur.append(cluster)
        width += w
    if cur:
        chunks.append("".join(cur))
    return chunks


def _truncate_width(text, max_cols):
    if _display_width(text) <= max_cols:
        return text
    out, width = [], 0
    for cluster in _graphemes(text):
        w = _cluster_width(cluster)
        if width + w > max_cols - 1 and w > 0:
            break
        out.append(cluster)
        width += w
    return "".join(out).rstrip() + "…"


def _is_kaomoji_token(token):
    if len(token) < 3 or any(unicodedata.bidirectional(ch) in ("R", "AL") for ch in token):
        return False
    return any(ch in "\\_¯╯┻━◕ʕᴥ⌐■" for ch in token)


def _est_line_px(text, font_px=16.0, is_code=False):
    scale, px = font_px / 16.0, 0.0
    for cluster in _graphemes(text):
        w = _cluster_width(cluster)
        if w == 0:
            continue
        first = cluster[0]
        if _is_regional_indicator(first) or "\ufe0f" in cluster or "\u200d" in cluster or ord(first) >= 0x1F000:
            px += 21.5 * scale
        elif w == 2:
            px += 16.0 * scale
        elif is_code:
            px += 8.0 * scale
        elif first == "W":
            px += 14.5 * scale
        elif first in _WIDE_CHARS or 0x2500 <= ord(first) <= 0x25FF:
            px += 12.8 * scale
        elif "A" <= first <= "Z":
            px += 10.2 * scale
        elif first in _NARROW_CHARS:
            px += 4.6 * scale
        else:
            px += 8.2 * scale
    return px


def _est_tokens_px(line_tokens):
    return sum(_est_line_px(part, 16.0, is_code=is_code) for is_code, part in line_tokens)


def _wrap_segments(segments, max_chars=66, joins=None):
    tokens = [(True, value) if is_code else (False, part)
              for is_code, value in segments
              for part in ((value,) if is_code else re.findall(r"\S+|\s+", value))]
    lines, current, line_len = [], [], 0

    def flush():
        nonlocal current, line_len
        while current and not current[-1][0] and not current[-1][1].strip():
            current.pop()
        if current:
            lines.append(current)
        current, line_len = [], 0

    for is_code, token in tokens:
        if not is_code and not token.strip():
            if current and line_len < max_chars:
                current.append((False, " "))
                line_len += 1
            continue
        needed = _display_width(token)
        if needed > max_chars:
            if current:
                flush()
            for n, chunk in enumerate(_split_wide(token, max_chars)):
                if n and joins is not None:
                    joins.append(len(lines))
                lines.append([(is_code, chunk)])
            continue
        if current and line_len + needed > max_chars:
            flush()
        current.append((is_code, token))
        line_len += needed
    flush()
    return lines or [[(False, "")]]


def call_provider(name, url, api_key, model, extra_payload=None, history=(), target_language=None):
    chosen_lang = target_language or pick_target_language()
    user_content = (
        f"Target language: {chosen_lang}. Strictly ONE language only — write EVERYTHING exclusively in {chosen_lang} and its native script! "
        f"NEVER mix other languages, and leave ZERO English words, slang, env vars, tech acronyms, or error names. "
        f"Translate or transliterate EVERY tech term, {{codeblock: ...}} CLI command/flag/keyword/variable/error, your unhinged nickname, "
        f"AND your own real model name into {chosen_lang} (zero English brands, never copy canned examples)!\n"
        f"{USER_PROMPT}\n"
        f"{json.dumps(list(history), ensure_ascii=False)}"
    )
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user_content}],
        "temperature": 1.0,
    }
    if extra_payload:
        payload.update(extra_payload)
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json", "User-Agent": "wikiepeidia-ai-quote/1.0"}
    if name == "openrouter":
        headers["HTTP-Referer"] = "https://github.com/wikiepeidia/wikiepeidia"
        headers["X-Title"] = "wikiepeidia profile quote"
    request = Request(url, data=json.dumps(payload).encode("utf8"), headers=headers, method="POST")
    with urlopen(request, timeout=25) as response:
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
    parsed = parse_quote_payload(message.get("content") or "", actual_model)
    if not parsed:
        raise ValueError(f"no usable quote from {actual_model} (finish_reason={choices[0].get('finish_reason')})")
    return parsed


def fetch_ai_quote(rng=None, history=(), meta=None):
    rng = rng or random
    candidates = []
    groq_key = (os.environ.get("GROK_API_KEY") or os.environ.get("GROQ_API_KEY") or "").strip()
    openrouter_key = (os.environ.get("OPENROUTER_API_KEY") or "").strip()
    groq_models = [m for m in GROQ_MODELS if not GROQ_AVAILABLE or m[0] in GROQ_AVAILABLE] if groq_key else []
    groq_models = rng.sample(groq_models, len(groq_models))
    if groq_models:
        candidates.append(("groq", GROQ_URL, groq_key, *groq_models[0]))
    if openrouter_key:
        candidates.append(("openrouter", OPENROUTER_URL, openrouter_key, "openrouter/free",
                           {"max_tokens": 4096, "reasoning": {"effort": "low"}}))
    if len(candidates) > 1:
        rng.shuffle(candidates)
    candidates += [("groq-fallback", GROQ_URL, groq_key, *model) for model in groq_models[1:]]
    target_language = pick_target_language(rng)
    for name, url, key, model, extra in candidates:
        try:
            quote, author = call_provider(name, url, key, model, extra, list(history)[-24:], target_language)
            normalized = comparable_quote(quote)
            if any(SequenceMatcher(None, normalized, comparable_quote(old)).ratio() >= 0.86 for old in history):
                raise ValueError("Repeated quote")
            verdict = _validate_single_language(quote, author, target_language)
            if verdict == "reject":
                raise ValueError(f"Mixed or unlocalized language for {target_language}")
            if isinstance(meta, dict) and verdict == "ok":
                meta["lang"] = target_language
            return quote, author, True
        except HTTPError as error:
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
    author_line = _truncate_width(f"- {clean_author}", 58)
    line_height, start_y, width = 26 if (is_rtl or quote_upright) else 24, 42, 640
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
        fit = ' textLength="588" lengthAdjust="spacingAndGlyphs"' if _est_tokens_px(line_tokens) > 592 else ""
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


def main():
    archive = load_archive()
    current = card_from_svg(_git_show("images/ai-quote.svg"))
    quote, author, source = choose_quote(archive, current and current[0])
    print(f"::notice::AI quote: {source} ({len(archive)} archived).")
    render_quote_svg(quote, author)
    ARCHIVE_PATH.parent.mkdir(parents=True, exist_ok=True)
    ARCHIVE_PATH.write_text(json.dumps(archive, ensure_ascii=False, indent=0) + "\n", encoding="utf8")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf8") as output:
            print(f"from_api={'true' if source == 'new' else 'false'}", file=output)
            print(f"publish={'false' if source == 'fallback' else 'true'}", file=output)


if __name__ == "__main__":
    main()
