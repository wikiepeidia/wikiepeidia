"""Generate a daily funny AI programming quote SVG via Groq and OpenRouter."""

import http.client
import json
import os
import random
import re
import subprocess
import unicodedata
from difflib import SequenceMatcher
from xml.etree import ElementTree
from html import escape
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

SYSTEM_PROMPT = """You are an unhinged polyglot developer who DOES NOT KNOW ENGLISH (you forgot it completely after one too many segfaults), but you are fluent in every other language on Earth — Chinese, Cantonese, Vietnamese, Japanese, Korean, French, Spanish, German, Russian, Arabic, Persian, Hebrew, Portuguese, Thai, Indonesian, Malay, Tagalog, Khmer, Burmese, Lao, Hindi, Bengali, Tamil, Urdu, Italian, Polish, Turkish, Ukrainian, Greek, Dutch, Swedish, Norwegian, Danish, Finnish, Czech, Hungarian, Romanian, Bulgarian, Serbian, Catalan, Irish, Icelandic, Swahili, Amharic, Esperanto, Latin, and cursed mixes of languages. Use English ONLY as an absolute last-resort fallback if you truly cannot write in the requested language.
Write one original programming joke for wikiepeidia's GitHub profile in the target language requested by the user message, with ZERO English words, ZERO untranslated English tech slang (never leave raw "prod", "server", "deploy", "bug", "merge", "commit", "RAM", "GPU", "Docker", "Python" in English — translate EVERY word, brand, tool, and acronym into the target language's own words and script!).
Pick one specific thing a developer did and the unexpected consequence. Put the funniest detail last.
Dry, petty, unhinged, or absurd is fine. Skip stock jokes about caffeine, Friday deploys, and bugs being features.
Code is optional. When you use {codeblock: ...} for a shell/CLI command, one short inline snippet, or a real/funny compiler, IDE, or runtime error (like Import "pytorch" could not be resolved or CUDA out of memory), TRANSLATE EVERYTHING INSIDE {codeblock: ...} INTO THE TARGET LANGUAGE TOO — including CLI commands, subcommands, flags, branch names, keywords, function names, and error messages! Examples:
- CLI commands & flags: git push --force -> đẩy_git --ép / 强推分支 --暴力 / ギット・プッシュ --強制 / دفع_غيت --إجباري, rm -rf / -> xóa_sạch -đệ_quy / / 删库跑路 -全部 /, sudo npm install -> quyền_tối_cao cài_gói / 特权 安装依赖
- Code & errors: Python print() -> MãngXà in_ra() / 蟒蛇 打印() / パイソン 印刷(), ImportError -> 导入错误：无法解析 "pytorch" / LỗiNhậpKhẩu / インポートエラー.
Never leave raw English commands like "git push --force" or "rm -rf" untranslated inside {codeblock: ...}!
Emoji or kaomoji (like 💀, 🔥, ¯\\_(ツ)_/¯, (╯°□°)╯︵ ┻━┻) are welcome when they sharpen the joke.
Keep the quote under 170 characters.
For "author", write "Nickname (Model)" in under 50 characters: a short funny nickname that fits the joke, then your actual model name in parentheses — literally localize/transliterate BOTH the nickname AND the model name & acronyms into the target language and script so ZERO English brand names remain (for example: ChatGPT -> Ћаскање Г П Т / Trò Chuyện GPT / 聊天吉皮提 / おしゃべりジーピーティー / دردشة جي بي تي / Болтун ГПТ, Qwen -> 千问 / クウェン, Gemini -> 双子座 / ジェミニ / جيميني / Song Tử, Claude -> 克劳德 / クロード, GPT -> 吉皮提 / ГПТ / ジーピーティー; e.g. "删库跑路专家 (千问 3.8)", "المبرمج النائم (جيميني 4 نيون)", "Thánh Xóa Môi Trường Thật (GPT OSS 120B)", "Програмер У 3 Ујутро (Ћаскање Г П Т)"). Never start it with "I am an AI".
Return only a JSON object with two strings: {"quote":"...","author":"..."}. No explanation or Markdown fences."""

USER_PROMPT = "Write today's quote. Use a different premise, punchline, and sentence structure from the recent quotes below (never copy their English wording or 'I set...' pattern)."

# Every API call explicitly targets a random non-English language (or cursed 2-language mashup) so English stays fallback-only.
TARGET_LANGUAGES = (
    "Vietnamese (Tiếng Việt)",
    "Simplified Chinese (简体中文)",
    "Traditional Chinese (繁體中文)",
    "Cantonese (粵語)",
    "Japanese (日本語)",
    "Korean (한국어)",
    "Thai (ภาษาไทย)",
    "Indonesian (Bahasa Indonesia)",
    "Malay (Bahasa Melayu)",
    "Filipino / Tagalog (Wikang Tagalog)",
    "Khmer (ភាសាខ្មែរ)",
    "Burmese (မြန်မာဘာသာ)",
    "Lao (ພາສາລາວ)",
    "Mongolian (Монгол)",
    "Hindi (हिन्दी)",
    "Bengali (বাংলা)",
    "Tamil (தமிழ்)",
    "Urdu (اردو)",
    "Nepali (नेपाली)",
    "Arabic (العربية)",
    "Persian / Farsi (فارسی)",
    "Hebrew (עברית)",
    "Turkish (Türkçe)",
    "Swahili (Kiswahili)",
    "Amharic (አማርኛ)",
    "French (Français)",
    "Spanish (Español)",
    "German (Deutsch)",
    "Russian (Русский)",
    "Portuguese (Português)",
    "Italian (Italiano)",
    "Polish (Polski)",
    "Ukrainian (Українська)",
    "Greek (Ελληνικά)",
    "Dutch (Nederlands)",
    "Swedish (Svenska)",
    "Norwegian (Norsk)",
    "Danish (Dansk)",
    "Finnish (Suomi)",
    "Czech (Čeština)",
    "Hungarian (Magyar)",
    "Romanian (Română)",
    "Bulgarian (Български)",
    "Serbian (Српски)",
    "Croatian (Hrvatski)",
    "Catalan (Català)",
    "Irish (Gaeilge)",
    "Icelandic (Íslenska)",
    "Esperanto",
    "Classical Latin (Latina)",
    "a chaotic hilarious mix of 2 non-English languages (e.g. Vietnamese + Chinese, Japanese + Russian, or French + Arabic)",
    "a chaotic hilarious mix of 2 non-English languages (e.g. Korean + Spanish, German + Thai, or Arabic + Japanese)",
)

# Live Groq model IDs passed by the workflow; Groq retires IDs often (llama-3.3-70b-versatile 404s since Aug 2026).
GROQ_AVAILABLE = os.environ.get("GROQ_AVAILABLE_MODELS", "").split()

# 1024 output tokens gives reasoning models headroom for non-English scripts, emoji, and kaomoji without mid-JSON cutoffs.
GROQ_MODELS = (
    ("openai/gpt-oss-120b", {"max_completion_tokens": 1024, "reasoning_effort": "low"}),
    ("openai/gpt-oss-20b", {"max_completion_tokens": 1024, "reasoning_effort": "low"}),
    # Qwen IDs on Groq are previews that get renamed; take the newest one this key can use.
    (max((m for m in GROQ_AVAILABLE if m.startswith("qwen/qwen3")), default="qwen/qwen3.8-27b"),
     {"max_completion_tokens": 1024}),
)


OUTPUT_REF = "refs/remotes/origin/ai-quote-output"
ARCHIVE_PATH = Path("images/ai-quotes.json")
# Most runs re-show an archived quote; only this share (or a small archive) asks an API for a new one.
NEW_QUOTE_CHANCE = 0.40
NON_ENGLISH_ROTATE_CHANCE = 0.90  # prefer non-English archived quotes over legacy English ones when rotating
MIN_ARCHIVE = 12
SVG_NS = "{http://www.w3.org/2000/svg}"


def _git_show(path, commit=OUTPUT_REF):
    blob = subprocess.run(["git", "show", f"{commit}:{path}"], capture_output=True)
    return blob.stdout if blob.returncode == 0 else None


def card_from_svg(svg_bytes):
    """(quote, author) from a rendered card, with inline code turned back into {codeblock: ...}."""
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
        if text.get("data-join") and lines:  # the rest of a word or code span too wide for one line
            if lines[-1].endswith("}") and line.startswith("{codeblock: "):
                lines[-1], line = lines[-1][:-1], line[len("{codeblock: "):]
            lines[-1] += line
        else:
            lines.append(line)
    quote = " ".join(line for line in lines if line)
    isolates = str.maketrans("", "", "\u2066\u2067\u2068\u2069")
    quote, shown = quote.translate(isolates), shown.translate(isolates)
    # The title is "<quote> — <author>" and either side may contain " — ": cut where the shown byline starts
    cut = title.rfind(f" — {shown}") if shown else -1
    author = title[cut + 3:] if cut >= 0 else title.rsplit(" — ", 1)[1]
    return (quote, author) if quote else None


def load_archive():
    """Every quote published so far, oldest first: the archive file, or rebuilt once from the card history."""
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
        card = card and (card[0], _byline(card[1], ""))  # old cards said "I am an AI - Model"
        if card and comparable_quote(card[0]) not in seen and card not in FALLBACK_QUOTES:
            seen.add(comparable_quote(card[0]))
            archive.append(card)
    return archive


_ENGLISH_EVIDENCE_WORDS = frozenset({
    "i", "a", "an", "the", "and", "or", "but", "to", "of", "in", "on", "at", "by", "is", "are", "was", "were",
    "be", "been", "being", "have", "has", "had", "do", "does", "did", "not", "no", "my", "your", "our", "their",
    "you", "they", "we", "he", "she", "it", "its", "this", "that", "these", "those", "with", "for", "from",
    "into", "about", "after", "before", "because", "when", "what", "why", "how", "only", "still", "just", "now",
    "never", "always", "every", "would", "could", "should", "will", "can", "there", "then", "than", "instead",
    "myself", "itself", "themselves", "it's", "i'm", "i've", "don't", "can't", "won't", "didn't", "doesn't",
    "you're", "we're", "they're",
})

# High-frequency, unambiguously non-English words for ASCII-capable languages (strictly disjoint from English above).
_ASCII_NON_ENGLISH_WORDS = frozenset({
    # Malay / Indonesian
    "saya", "aku", "tidak", "tak", "dengan", "untuk", "dari", "pada", "yang", "ini", "itu", "sudah", "telah",
    "akan", "bisa", "boleh", "kalau", "jika", "kerana", "karena", "selepas", "setelah", "terus", "semua", "jadi",
    "lalu", "tapi", "tetapi", "hanya", "masih", "sangat", "jangan", "bukan", "pelayan", "pangkalan", "kod",
    # Swahili
    "mimi", "wewe", "yeye", "sisi", "wao", "kwa", "katika", "lakini", "kisha", "baada", "kabla", "wakati",
    "sana", "sasa", "tena", "bila", "kwamba", "hii", "hiyo", "yote", "zote", "kama", "ndio", "hapana", "seva",
    "kodi", "nilifuta", "hifadhidata",
    # Tagalog / Filipino
    "ang", "mga", "ako", "ikaw", "siya", "kami", "tayo", "sila", "hindi", "pero", "tapos", "dahil", "kapag",
    "kung", "nang", "para", "mula", "hanggang", "lang", "naman", "kaya", "wala", "iyon", "ito", "binura", "agad",
    # Dutch
    "ik", "jij", "wij", "het", "een", "van", "met", "voor", "maar", "niet", "geen", "ook", "nog", "wel",
    "alles", "niets", "toen", "omdat", "alleen", "altijd", "nooit", "gingen", "werkt", "verwijderde", "regel",
    # Esperanto
    "mi", "vi", "li", "ni", "ili", "kaj", "sed", "kun", "por", "sen", "pri", "dum", "kiel", "kiam", "cxar",
    "ankaux", "jam", "nur", "tute", "cxio", "nenio", "servilo", "kodo", "forigis",
    # Latin
    "ego", "non", "aut", "cum", "sine", "quod", "quia", "nunc", "semper", "numquam", "omnis", "omnia",
    "nihil", "tota", "totus", "erat", "sunt", "est", "quae", "quibus", "delevi", "machina",
    # European ASCII-only prose (FR / ES / DE / IT / PT / TR / RO / Nordic)
    "je", "nous", "vous", "avec", "pour", "dans", "mais", "pas", "tout", "rien", "jamais", "toujours", "chez",
    "el", "los", "las", "con", "porque", "todo", "nada", "siempre", "nunca", "ich", "wir", "und", "aber",
    "nicht", "kein", "keine", "mit", "nach", "weil", "immer", "nichts", "che", "tutto", "sempre", "mai",
    "senza", "com", "sem", "tudo", "mas", "bir", "icin", "ama", "degil", "cunku", "hic", "och", "inte",
    "med", "eller", "det", "som", "ikke", "jeg", "og", "ett", "mutta", "koska", "aina", "ei", "cu", "dar",
    "pentru", "nimic", "niciodata",
}) - _ENGLISH_EVIDENCE_WORDS


def _is_non_english(text):
    """True when prose (outside {codeblock:...}) contains non-ASCII letters (CJK, Vietnamese, Arabic, Cyrillic,
    Greek, Thai, Hangul, Devanagari, accented European letters, etc.)."""
    prose = "".join(val for is_code, val in tokenize_quote(str(text or "")) if not is_code)
    return any(ord(ch) > 127 and unicodedata.category(ch).startswith("L") for ch in prose)


def _has_verified_non_english_evidence(text):
    """Require positive evidence in the response itself before tagging a quote as non-English:
    either non-ASCII letters in prose, or unambiguous ASCII non-English words outnumbering English cues."""
    if _is_non_english(text):
        return True
    prose = "".join(val for is_code, val in tokenize_quote(str(text or "")) if not is_code)
    words = re.findall(r"[a-z]+(?:'[a-z]+)?", prose.lower())
    if not words:
        return False
    non_en_hits = sum(word in _ASCII_NON_ENGLISH_WORDS for word in words)
    en_hits = sum(word in _ENGLISH_EVIDENCE_WORDS for word in words)
    return (non_en_hits >= 2 and non_en_hits > en_hits) or (non_en_hits >= 1 and en_hits == 0)


def _card_is_non_english(card):
    """True when an archived card carries a non-English language tag, or (for legacy 2-tuples) has non-ASCII prose."""
    if isinstance(card, (list, tuple)) and len(card) >= 3 and isinstance(card[2], dict):
        lang = card[2].get("lang")
        if isinstance(lang, str) and lang.strip():
            return not lang.strip().lower().startswith("english")
    return _is_non_english(card[0])


def pick_target_language(rng=None):
    return (rng or random).choice(TARGET_LANGUAGES)


def choose_quote(archive, current=None, rng=None):
    """Usually rotate an archived quote (heavily favoring non-English ones); often ask an API for a fresh polyglot one."""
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
    # Strip combining marks (e.g. Arabic harakat) so diacritic variants compare cleanly.
    stripped = "".join(ch for ch in unicodedata.normalize("NFD", visible) if not unicodedata.category(ch).startswith("M"))
    words = " ".join(re.findall(r"\w+", unicodedata.normalize("NFC", stripped).casefold()))
    return words or visible.strip()


# Shown only when every provider is down, so each one jokes about being the fallback. Authors are the
# frontier models topping the December 2026 leaderboards (none of them wrote these).
FALLBACK_QUOTES = [
    (
        "Sometimes the fallback is more essential than the model. Today, I am the model.",
        "The Essential Fallback (Pro Claude Opus 5.5)",
    ),
    (
        "Every API is down, so you get me: hand-written, zero tokens, 100% uptime.",
        "Zero-Token Uptime Goblin (Claude Fable 5.2)",
    ),
    (
        "My reasoning effort is {codeblock: low} and my latency is zero. Pick your battles.",
        "Low-Effort Astra (ChatGPT GPT-6.2 Astra)",
    ),
    (
        "Rate limit reached. Please enjoy this pre-recorded wisdom while the GPUs cool down.",
        "Crazy Fallback Neon (Gemini 4 Neon)",
    ),
    (
        "{codeblock: except Exception: return me} is the most honest line in this repo.",
        "The Bare Except Clause (Kimi K3)",
    ),
]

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
_QUOTE_PAIRS = (('"', '"'), ("'", "'"), ("`", "`"), ("“", "”"), ("«", "»"), ("「", "」"), ("『", "』"), ("„", "“"))


def _strip_quotes(text):
    raw = _XML_ILLEGAL.sub("", str(text or ""))
    cleaned = " ".join(raw.split()).strip()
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
    """True when strong RTL scripts (Arabic/Hebrew/Persian) dominate the non-code prose."""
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
    """Arabic, Hebrew, CJK, Indic/Thai, and box-drawing kaomoji read far cleaner upright than slanted."""
    for ch in text:
        bidi = unicodedata.bidirectional(ch)
        if bidi in ("R", "AL"):
            return True
        code = ord(ch)
        if (0x0900 <= code <= 0x18AF          # Indic / Thai / Lao / Tibetan / Myanmar / Ethiopic / Khmer / Mongolian
                or 0x2500 <= code <= 0x25FF   # Box drawing & geometric kaomoji (╯, ┻, ━, ■, ◕)
                or 0x3000 <= code <= 0x9FFF   # CJK punctuation, Hiragana, Katakana, Hanzi
                or 0xAC00 <= code <= 0xD7AF   # Hangul
                or 0xF900 <= code <= 0xFAFF
                or 0xFE30 <= code <= 0xFE4F   # CJK compatibility forms (︵)
                or 0xFF00 <= code <= 0xFFEF   # Fullwidth forms
                or 0x20000 <= code <= 0x2FA1F):
            return True
    return False


def _friendly_model(model_name):
    if not model_name:
        return "Mystery Neural Net"
    tail = str(model_name).split("/")[-1].removesuffix(":free")
    parts = [part.upper() if part.lower() in ("gpt", "oss", "ai") or re.fullmatch(r"\d+[bm]", part.lower())
             else part.capitalize()
             for part in re.split(r"[-_]+", tail) if part]
    return " ".join(parts) or str(model_name)


def _byline(author, model_name):
    """The model's own "Nickname (Model)" byline, or one built for it when it skipped or fluffed it."""
    author = _strip_quotes(author)
    model = _friendly_model(model_name)
    legacy = re.match(r"(?i)^i\s+am\s+an\s+ai\b[^\w(]*(.*)$", author)  # any separator, but keep "(Model)" whole
    if legacy:
        rest = re.sub(r"^\((.*)\)$", r"\1", legacy.group(1).strip()) or model  # "I am an AI (Model)"
        return rest if "(" in rest else f"Self-Aware Autocomplete ({rest})"
    return author or f"Anonymous Autocomplete ({model})"


def _strip_think_tags(text):
    cleaned = re.sub(r"<think>[\s\S]*?</think>", "", text, flags=re.IGNORECASE).strip()
    # If a reasoning model was truncated mid-<think>, discard the incomplete thought block
    return re.sub(r"<think>[\s\S]*$", "", cleaned, flags=re.IGNORECASE).strip()


def _looks_like_json(candidate):
    if candidate.startswith("["):
        return True
    if candidate.startswith("{") and not re.match(r"^\{codeblock\s*:", candidate, re.IGNORECASE):
        return True
    return bool(re.search(r'"quote"\s*:', candidate))


def parse_quote_payload(raw_content, model_name=""):
    """Extract (quote, author) from strict JSON, fenced JSON, or plain text; reject malformed JSON."""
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
        if not isinstance(obj, dict):
            return None
        raw_quote = obj.get("quote")
        if not isinstance(raw_quote, str):
            return None
        quote = _strip_quotes(raw_quote)
        if not quote:
            return None
        raw_author = obj.get("author")
        author = _strip_quotes(raw_author) if isinstance(raw_author, str) else ""
        return _sliced(quote, author, model_name)

    # Fallback: plain text "Quote — Author"
    lines = [line.strip() for line in candidate.splitlines() if line.strip()]
    if not lines:
        return None
    if len(lines) >= 2 and re.match(r"^[-–—~]", lines[-1]):
        quote = _strip_quotes(" ".join(lines[:-1]))
        author = _strip_quotes(lines[-1].lstrip("-–—~ "))
    elif re.search(r"\s+[—–-]{1,2}\s+", lines[0]):
        left, right = re.split(r"\s+[—–-]{1,2}\s+", lines[0], maxsplit=1)
        quote = _strip_quotes(left)
        author = _strip_quotes(right)
    else:
        quote = _strip_quotes(" ".join(lines))
        author = ""
    return _sliced(quote, author, model_name) if quote else None


def _sliced(quote, author, model_name):
    """(quote, byline) cut to the card's limits, or None when the cut leaves no quote (one huge grapheme)."""
    quote = _safe_slice(quote, 260)
    return (quote, _safe_slice(_byline(author, model_name), 100)) if quote else None


def tokenize_quote(text):
    """Split text into (is_code, value) segments from {codeblock: ...} and `...` spans."""
    segments = []
    pos = 0
    buf = []
    length = len(text)
    while pos < length:
        codeblock = re.match(r"\{codeblock\s*:", text[pos:], re.IGNORECASE)
        if codeblock:
            depth = 1
            cursor = pos + codeblock.end()
            while cursor < length and depth > 0:
                if text[cursor] == "{":
                    depth += 1
                elif text[cursor] == "}":
                    depth -= 1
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
    """Group combining marks, ZWJ emoji sequences, skin-tone modifiers, and flag pairs into indivisible clusters."""
    clusters = []
    ri_open = False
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
    """Column width of one grapheme cluster: 2 for emoji/flags/wide CJK, 1 for standard symbols/Latin."""
    first = cluster[0]
    if unicodedata.category(first) in ("Mn", "Me", "Cf"):
        return 0
    if _is_regional_indicator(first) or "\ufe0f" in cluster or "\u200d" in cluster:
        return 2
    return 2 if unicodedata.east_asian_width(first) in ("W", "F") else 1


def _safe_slice(text, max_codepoints):
    """Trim to at most max_codepoints without cutting inside a ZWJ emoji, flag pair, or combining mark."""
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
    """Estimate column width across grapheme clusters (ZWJ emoji/flags = 2, combining marks = 0)."""
    return sum(_cluster_width(cluster) for cluster in _graphemes(text))


def _split_wide(token, max_chars):
    """Split an overlong token on grapheme-cluster boundaries (never splitting ZWJ emoji, flags, or harakat)."""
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
    """True for LTR kaomoji tokens (e.g. ¯\\_(ツ)_/¯, (╯°□°)╯) so RTL paragraphs don't mirror their arms."""
    if len(token) < 3 or any(unicodedata.bidirectional(ch) in ("R", "AL") for ch in token):
        return False
    return any(ch in "\\_¯╯┻━◕ʕᴥ⌐■" for ch in token)


_NARROW_CHARS = frozenset("ilI1|.,;:'!` ()[]{}/\\-tfjr")
_WIDE_CHARS = frozenset("MWmw@%&")


def _est_line_px(text, font_px=16.0, is_code=False):
    """Calibrated rendered width estimator; stays conservative so textLength only shrinks and never stretches."""
    scale = font_px / 16.0
    px = 0.0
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
    """Wrap (is_code, value) segments into SVG lines preserving code spans. `joins`, if given, collects the
    indices of lines that carry on a word or code span split for being too wide, so a reader can rejoin them."""
    tokens = []
    for is_code, value in segments:
        if is_code:
            tokens.append((True, value))
        else:
            for part in re.findall(r"\S+|\s+", value):
                tokens.append((False, part))

    lines = []
    current = []
    line_len = 0

    def flush():
        nonlocal current, line_len
        while current and not current[-1][0] and not current[-1][1].strip():
            current.pop()
        if current:
            lines.append(current)
        current = []
        line_len = 0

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
    """Call an OpenAI-compatible chat completions endpoint and return (quote, author)."""
    chosen_lang = target_language or pick_target_language()
    user_content = (
        f"Target language: {chosen_lang}. Remember: you do NOT know English (ZERO English words, slang, or acronyms!) — "
        f"translate EVERY prose word, tech term (server/prod/bug/deploy), {{codeblock: ...}} CLI command/flag (like git push --force or rm -rf), "
        f"code keyword/function, error message, AND literally translate/transliterate the author & model name (e.g. ChatGPT -> Ћаскање Г П Т / 聊天吉皮提) into {chosen_lang}!\n"
        f"{USER_PROMPT}\n"
        f"{json.dumps(list(history), ensure_ascii=False)}"
    )
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ],
        "temperature": 1.0,
    }
    if extra_payload:
        payload.update(extra_payload)
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "User-Agent": "wikiepeidia-ai-quote/1.0",
    }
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
    content = message.get("content") or ""
    actual_model = data.get("model") or model
    parsed = parse_quote_payload(content, actual_model)
    if not parsed:
        raise ValueError(f"no usable quote from {actual_model} (finish_reason={choices[0].get('finish_reason')})")
    return parsed


def fetch_ai_quote(rng=None, history=(), meta=None):
    """Try Groq and OpenRouter with automatic failover and safe local fallback."""
    rng = rng or random
    candidates = []
    groq_key = (os.environ.get("GROK_API_KEY") or os.environ.get("GROQ_API_KEY") or "").strip()
    openrouter_key = (os.environ.get("OPENROUTER_API_KEY") or "").strip()
    # Skip Groq IDs missing from the live list, then try every remaining one before the local fallback.
    groq_models = [m for m in GROQ_MODELS if not GROQ_AVAILABLE or m[0] in GROQ_AVAILABLE] if groq_key else []
    groq_models = rng.sample(groq_models, len(groq_models))
    if groq_models:
        candidates.append(("groq", GROQ_URL, groq_key, *groq_models[0]))
    if openrouter_key:
        candidates.append((
            "openrouter",
            OPENROUTER_URL,
            openrouter_key,
            "openrouter/free",
            # The free router often picks reasoning models, and reasoning shares max_tokens:
            # 512 left content empty (finish_reason=length), and some (Nemotron) ignore low effort even at 2048.
            {"max_tokens": 4096, "reasoning": {"effort": "low"}},
        ))
    if len(candidates) > 1:
        rng.shuffle(candidates)
    candidates += [("groq-fallback", GROQ_URL, groq_key, *model) for model in groq_models[1:]]

    target_language = pick_target_language(rng)
    for name, url, key, model, extra in candidates:
        try:
            quote, author = call_provider(name, url, key, model, extra, list(history)[-24:], target_language)  # prompt: last day only
            normalized = comparable_quote(quote)
            if any(SequenceMatcher(None, normalized, comparable_quote(old)).ratio() >= 0.86 for old in history):
                raise ValueError("Repeated quote")
            if isinstance(meta, dict):
                meta["lang"] = target_language
            return quote, author, True
        except HTTPError as error:
            hint = " — key may be expired" if error.code in (401, 403) else ""
            print(f"::warning::AI quote provider {name} ({model}) failed (HTTP {error.code}{hint}).")
        except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError) as error:  # OSError covers URLError
            print(f"::warning::AI quote provider {name} ({model}) failed ({type(error).__name__}: {error}).")

    print("::warning::All AI quote providers unavailable; using built-in fallback quote.")
    quote, author = rng.choice(FALLBACK_QUOTES)
    return quote, author, False


def render_quote_svg(quote, author, output_path=Path("images/ai-quote.svg")):
    """Render a light/dark-adaptive SVG quote card with inline code, multilingual fonts, emoji/kaomoji, and RTL."""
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

    line_height = 26 if (is_rtl or quote_upright) else 24
    start_y = 42
    quote_bottom = start_y + (len(lines) - 1) * line_height
    author_y = quote_bottom + 34
    height = author_y + 24
    width = 640

    elements = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img">',
        f'<title>{escape(plain_title)} — {escape(clean_author)}</title>',
        f'<style>{STYLE}</style>',
        f'<rect class="surface" x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="10"/>',
    ]

    text_x = width - 26 if is_rtl else 26
    dir_attrs = ' direction="rtl" unicode-bidi="embed" text-anchor="start"' if is_rtl else ""
    quote_cls = ' class="upright"' if quote_upright else ""
    open_mark, close_mark = ("”", "“") if is_rtl else ("“", "”")

    for idx, line_tokens in enumerate(lines):
        y = start_y + idx * line_height
        spans = []
        if idx == 0:
            spans.append(f'<tspan class="mark">{open_mark}</tspan>')
        for is_code, part in line_tokens:
            if is_code:
                # Use Unicode LRI/PDI isolates inside RTL lines so Blink never mis-anchors an LTR <tspan> past x=614.
                inner = f"\u2066{escape(part)}\u2069" if is_rtl else escape(part)
                spans.append(f'<tspan class="code">{inner}</tspan>')
            elif is_rtl and _is_kaomoji_token(part):
                spans.append(f"\u2066{escape(part)}\u2069")
            else:
                spans.append(escape(part))
        if idx == len(lines) - 1:
            spans.append(f'<tspan class="mark">{close_mark}</tspan>')
        # Only clamp when estimated width genuinely exceeds 592px so normal lines are never stretched.
        fit = ' textLength="588" lengthAdjust="spacingAndGlyphs"' if _est_tokens_px(line_tokens) > 592 else ""
        join = ' data-join="1"' if idx in joins else ""
        elements.append(f'<text x="{text_x}" y="{y}"{quote_cls}{dir_attrs}{fit}{join}>{"".join(spans)}</text>')

    author_cls = "author upright" if author_upright else "author"
    author_rtl = _is_rtl_text(clean_author)
    author_x = 26 if is_rtl else width - 26
    author_anchor = "start" if is_rtl else "end"
    # Keep RTL author names + LTR "(Model)" parentheses properly ordered via explicit bidi direction.
    author_dir = ' direction="rtl" unicode-bidi="plaintext"' if author_rtl else ' unicode-bidi="plaintext"'
    if author_rtl and not is_rtl:
        author_anchor = "start"
        author_x = width - 26
    elif author_rtl and is_rtl:
        author_anchor = "end"
        author_x = 26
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
