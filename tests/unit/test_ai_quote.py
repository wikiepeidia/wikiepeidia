"""Comprehensive unit tests for .github/scripts/ai_quote.py."""

import contextlib
import io
import json
import os
import random
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.message import Message
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / ".github" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from quote import ai_quote as aq


def _parse_svg(path: Path) -> ET.Element:
    return ET.fromstring(path.read_text(encoding="utf8"))


class _FakeResponse:
    def __init__(self, payload, raw_bytes=None):
        data = raw_bytes if raw_bytes is not None else json.dumps(payload).encode("utf8")
        self._buf = io.BytesIO(data)

    def read(self, *args):
        return self._buf.read(*args)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None


class TestParsingAndObscureOutputs(unittest.TestCase):
    def test_friendly_model_formatting(self):
        self.assertEqual(aq._friendly_model(""), "Mystery Neural Net")
        self.assertEqual(aq._friendly_model("openai/gpt-oss-120b"), "GPT OSS 120B")
        self.assertEqual(aq._friendly_model("meta-llama/llama-3.3-70b-instruct:free"), "Llama 3.3 70B Instruct")
        self.assertEqual(aq._friendly_model("---"), "---")

    def test_prompt_mentions_codeblock_model_reveal_and_repo_owner(self):
        self.assertIn("{codeblock:", aq.SYSTEM_PROMPT)
        self.assertIn("wikiepeidia", aq.SYSTEM_PROMPT)
        self.assertIn("Code is optional", aq.SYSTEM_PROMPT)
        self.assertNotIn("Ћаскање Г П Т", aq.SYSTEM_PROMPT)
        for token in ("DO NOT use English", "completely at random", "Hallucinate freely", "Pokémon",
                      "surrealist memes", "Emoji or kaomoji", "¯\\_(ツ)_/¯", "localized or transliterated"):
            self.assertIn(token, aq.SYSTEM_PROMPT)
        # No hardcoded language/theme/seed rails or brittle English heuristic
        for removed in ("TARGET_LANGUAGES", "CHAOS_THEMES", "SEED_QUOTES", "is_english_quote"):
            self.assertFalse(hasattr(aq, removed), f"{removed} should be removed")
        # Expanded non-Latin scripts (Khmer, Myanmar, Amharic, Persian, Urdu) stay upright
        for sample in ("ភាសាខ្មែរ", "မြန်မာ", "አማርኛ", "فارسی", "اردو"):
            self.assertTrue(aq._needs_upright_font(sample))
        # Reasoning + multilingual + emoji/kaomoji need >= 1024 output tokens to avoid mid-JSON truncation
        for model_id, extra in aq.GROQ_MODELS:
            with self.subTest(model=model_id):
                self.assertGreaterEqual(extra["max_completion_tokens"], 1024)

    def test_wrong_and_malformed_json_rejected_asap(self):
        bad_json_outputs = [
            '{"quote": "truncated',
            '{"quote": "trailing comma", "author": "bot",}',
            '{"wrong_key": "hello", "author": "bot"}',
            '[{"quote": "array instead of object", "author": "bot"}]',
            '{"quote": 12345, "author": "bot"}',
            '{"quote": "", "author": "Bot"}',
            'Here is JSON:\n{"quote": "broken", "author": ',
            '{"quote": "unclosed brace"',
        ]
        for raw in bad_json_outputs:
            with self.subTest(raw=raw):
                self.assertIsNone(aq.parse_quote_payload(raw, "openai/gpt-oss-120b"))

    def test_obscure_ai_outputs_think_tags_fences_and_non_string_author(self):
        # Reasoning <think> block followed by fenced JSON
        raw_think = (
            "<think>Hmm let me craft a funny joke about JS...\n"
            'maybe {"quote": "fake"} inside think!</think>\n'
            "```json\n"
            '{"quote": "{codeblock: 1 + \'1\'} is very funny", "author": "Javascript learner"}\n'
            "```"
        )
        self.assertEqual(
            aq.parse_quote_payload(raw_think, "qwen/qwen3:free"),
            ("{codeblock: 1 + '1'} is very funny", "Javascript learner"),
        )

        # Truncated <think> block with no answer -> None
        self.assertIsNone(aq.parse_quote_payload("<think>still thinking forever..."))

        # Non-string author in JSON falls back cleanly to friendly model alias
        self.assertEqual(
            aq.parse_quote_payload('{"quote": "Shipped at 3AM", "author": ["not", "str"]}', "openai/gpt-oss-120b"),
            ("Shipped at 3AM", "Anonymous Autocomplete (GPT OSS 120B)"),
        )

        # Plain-text response starting with {codeblock: ...} must NOT be misread as JSON
        self.assertEqual(
            aq.parse_quote_payload('"{codeblock: 1+ \'1\'} is very funny" - Javascript learner'),
            ("{codeblock: 1+ '1'} is very funny", "Javascript learner"),
        )

        # Unicode / Vietnamese accents / smart quotes
        self.assertEqual(
            aq.parse_quote_payload('{"quote": "UPDAFRADE TÉT 💀 — it works™", "author": "Sleepy Bot"}'),
            ("UPDAFRADE TÉT 💀 — it works™", "Sleepy Bot"),
        )

    def test_parse_quote_payload_plain_text_and_empty_inputs(self):
        self.assertIsNone(aq.parse_quote_payload(""))
        self.assertIsNone(aq.parse_quote_payload("   \n  "))
        self.assertIsNone(aq.parse_quote_payload('""'))
        self.assertIsNone(aq.parse_quote_payload("```json\n   \n```"))

        self.assertEqual(
            aq.parse_quote_payload("“Never push on Friday.”\n- Hallucinated by Llama 3.3"),
            ("Never push on Friday.", "Hallucinated by Llama 3.3"),
        )
        self.assertEqual(
            aq.parse_quote_payload("Tabs vs spaces ended in YAML.", "meta-llama/llama-3.3-70b-instruct:free"),
            ("Tabs vs spaces ended in YAML.", "Anonymous Autocomplete (Llama 3.3 70B Instruct)"),
        )


class TestCodeblockTokenizationAndSvg(unittest.TestCase):
    def test_tokenize_quote_codeblock_nested_braces_backticks_and_unclosed(self):
        # User's exact example
        self.assertEqual(
            aq.tokenize_quote("{codeblock: 1+ '1'} is very funny"),
            [(True, "1+ '1'"), (False, " is very funny")],
        )
        # Nested braces inside JS arrow function & object literal
        self.assertEqual(
            aq.tokenize_quote("Try {codeblock: () => { return {a: 1}; }} today"),
            [(False, "Try "), (True, "() => { return {a: 1}; }"), (False, " today")],
        )
        # Mixed backticks and {codeblock: ...}
        self.assertEqual(
            aq.tokenize_quote("`rm -rf` vs {codeblock: git reset --hard}"),
            [(True, "rm -rf"), (False, " vs "), (True, "git reset --hard")],
        )
        # Unclosed {codeblock: and unclosed backtick degrade safely to plain text
        self.assertEqual(
            aq.tokenize_quote("{codeblock: unclosed and `backtick"),
            [(False, "{codeblock: unclosed and `backtick")],
        )
        # Empty text fallback
        self.assertEqual(aq.tokenize_quote(""), [(False, "")])

    def test_render_quote_svg_formats_codeblock_and_escapes_xss(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "images" / "ai-quote.svg"
            aq.render_quote_svg("{codeblock: 1+ '1' & <script>} is very funny", "Javascript learner", out)
            root = _parse_svg(out)
            svg_text = out.read_text(encoding="utf8")

            self.assertNotIn("{codeblock:", svg_text)
            self.assertNotIn("<script>", svg_text)
            self.assertIn('<tspan class="code">1+ &#x27;1&#x27; &amp; &lt;script&gt;</tspan>', svg_text)
            self.assertIn("- Javascript learner", svg_text)
            self.assertEqual(root.find("{http://www.w3.org/2000/svg}title").text, "1+ '1' & <script> is very funny — Javascript learner")

    def test_render_quote_svg_wraps_giant_codeblock_and_long_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "images" / "ai-quote.svg"
            huge_code = "{codeblock: " + ("x" * 150) + "}"
            aq.render_quote_svg(huge_code + " " + ("word " * 50), "Bot " + ("Y" * 100), out)
            root = _parse_svg(out)
            svg_text = out.read_text(encoding="utf8")
            self.assertIn('<tspan class="code">', svg_text)
            self.assertIn("…", svg_text)
            self.assertLessEqual(int(root.attrib["height"]), 220)

    def test_multilingual_arabic_rtl_cjk_cyrillic_eu_and_unicode_outliers(self):
        """Torture-test Arabic RTL, harakat diacritics, CJK, Russian, French/EU, Thai, ZWJ emoji, and control chars."""
        # Prompt font stack covers Arabic, CJK, symbols, and emoji; color emoji precedes Segoe UI Symbol
        self.assertIn("Noto Sans Arabic", aq.STYLE)
        self.assertIn("Microsoft YaHei", aq.STYLE)
        self.assertLess(aq.STYLE.index("Segoe UI Emoji"), aq.STYLE.index("Segoe UI Symbol"))
        self.assertGreater(aq.STYLE.index(".upright"), aq.STYLE.index(".author"))

        # Strip guillemets, CJK corner brackets, and XML-illegal control chars
        self.assertEqual(aq._strip_quotes("«J'ai cassé prod»"), "J'ai cassé prod")
        self.assertEqual(aq._strip_quotes("「删库跑路」"), "删库跑路")
        self.assertEqual(aq._strip_quotes("\x00\x07\x1bHello\x7f"), "Hello")

        # Arabic harakat combining marks have 0 display width and normalize cleanly for dedup
        self.assertEqual(aq.comparable_quote("كَتَبْتُ كُودًا"), aq.comparable_quote("كتبت كودا"))
        self.assertEqual(aq._display_width("كَتَبْتُ"), 4)  # 4 base letters, 4 combining marks = 0 width
        self.assertTrue(aq._needs_upright_font("สวัสดี"))  # Thai upright
        self.assertTrue(aq._needs_upright_font("(╯°□°)╯︵ ┻━┻"))  # box-drawing kaomoji upright
        self.assertFalse(aq._needs_upright_font("Shipped at 3AM 💀🔥"))  # standalone emoji keeps Latin italic
        self.assertFalse(aq._needs_upright_font("Привет, мир!"))  # Cyrillic keeps italic
        # Pure emoji/kaomoji without \w still yields a non-empty comparable_quote key
        self.assertEqual(aq.comparable_quote("💀🔥"), "💀🔥")

        # Grapheme-cluster width and safe slicing: ZWJ emoji, skin-tone modifiers, and flag pairs stay whole
        self.assertEqual(aq._display_width("👨‍💻"), 2)
        self.assertEqual(aq._display_width("👍🏽"), 2)
        self.assertEqual(aq._display_width("🇻🇳"), 2)
        self.assertEqual(aq._safe_slice("a" + "👨‍💻" * 3, 5), "a👨‍💻")  # never cuts mid-ZWJ
        zwj = "👨‍💻👩‍🔬🇻🇳👍🏽" * 15
        chunks = aq._split_wide(zwj, 10)
        for chunk in chunks:
            self.assertFalse(chunk.startswith("\u200d"))
            self.assertFalse(chunk.endswith("\u200d"))

        cases = [
            ("arabic_code", "جربت تشغيل {codeblock: git push --force} على الفرع الرئيسي ¯\\_(ツ)_/¯ 💀", "المبرمج النائم 🔥 (جيميني 4 نيون)", True, True),
            ("arabic_ltr_author", "في النهاية {codeblock: if (x !== y) return null;} والله أعلم", "Debugger (GPT OSS 120B)", True, True),
            ("hebrew_rtl", "מחקתי שורה אחת של {codeblock: z-index: 99999} והאתר נפל.", "המתכנת (Claude Fable 5.2)", True, True),
            ("chinese_wide_author", "「删了一行注释，{codeblock: 无法解析导入 \"pytorch\"} 直接炸了 (づ｡◕‿‿◕｡)づ 💀」", "凌晨三点还在修生产环境架构的资深全栈删库跑路专家兼临时救火队长 (千问 3.8)", False, True),
            ("french_eu", "«J'ai cassé prod — plötzlich ist alles kaputt, ¡qué desastre con {codeblock: rm -rf ./dist}!»", "L'Architecte (Opus 5.5)", False, False),
            ("russian_kaomoji", "Удалил {codeblock: // TODO: не трогать!} (⌐■_■) — сервер ушёл в отпуск ✅", "Тихий Рефакторинг 😎 (Кими К3)", False, True),
            ("english_emoji_italic", "Deleted one helper and three microservices caught fire 💀🔥🚀", "Chaos Gremlin 🫠 (Gemini 4 Neon)", False, False),
            ("ltr_with_rtl_author", "Deployed to prod and prayed for the best.", "المبرمج (Gemini 4 Neon)", False, False),
            ("chaos_control_xss", "\x00\x07\x1bDeploy: 老板说没问题, пока {codeblock: SELECT 1 < 2} не сказал مرحباً!", "<img onerror=1> (Neon)", False, True),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            for slug, quote, author, expect_rtl, expect_upright in cases:
                with self.subTest(case=slug):
                    out = Path(tmp) / f"{slug}.svg"
                    aq.render_quote_svg(quote, author, out)
                    raw = out.read_bytes()
                    _parse_svg(out)  # valid XML 1.0 (no stray control chars or broken escapes)
                    svg_text = raw.decode("utf8")
                    if expect_rtl:
                        self.assertIn('x="614"', svg_text)
                        self.assertIn('direction="rtl" unicode-bidi="embed"', svg_text)
                        self.assertIn('<tspan class="code">\u2066', svg_text)
                        if "¯\\_(ツ)_/¯" in quote:
                            self.assertIn("\u2066¯\\_(ツ)_/¯\u2069", svg_text)
                    else:
                        self.assertIn('x="26"', svg_text)
                    if expect_upright:
                        self.assertIn('class="upright"', svg_text)
                    else:
                        self.assertNotIn('class="upright"', svg_text)
                    recovered = aq.card_from_svg(raw)
                    self.assertIsNotNone(recovered)
                    self.assertNotIn("\u2066", recovered[0])
                    self.assertNotIn("\u2069", recovered[0])
                    self.assertEqual(recovered[1], aq._safe_slice(aq._strip_quotes(author), 100))
                    if "{codeblock:" in quote:
                        self.assertIn("{codeblock:", recovered[0])


class TestProviderCallsAndFailover(unittest.TestCase):
    def test_call_provider_without_extra_payload(self):
        with patch.object(aq, "urlopen", return_value=_FakeResponse({
            "model": "custom/model",
            "choices": [{"message": {"content": '{"quote": "Minimal payload works", "author": "Bot"}'}}],
        })):
            self.assertEqual(aq.call_provider("groq", aq.GROQ_URL, "k", "m"), ("Minimal payload works", "Bot"))

    def test_groq_uses_grok_secret_and_gpt_oss_120b_with_user_agent(self):
        captured = {}

        def fake_urlopen(req, timeout=0):
            captured["url"] = req.full_url
            captured["auth"] = req.get_header("Authorization")
            captured["ua"] = req.get_header("User-agent")
            captured["body"] = json.loads(req.data.decode("utf8"))
            captured["timeout"] = timeout
            return _FakeResponse({
                "model": "openai/gpt-oss-120b",
                "choices": [{"message": {"content": '{"quote": "My weights are heavy.", "author": "I am an AI - GPT OSS 120B"}'}}],
            })

        with patch.dict(os.environ, {"GROK_API_KEY": "gsk_test_key"}, clear=False), \
             patch.object(aq, "urlopen", side_effect=fake_urlopen):
            os.environ.pop("OPENROUTER_API_KEY", None)
            quote, author, from_api = aq.fetch_ai_quote()

        self.assertTrue(from_api)
        self.assertEqual((quote, author), ("My weights are heavy.", "Self-Aware Autocomplete (GPT OSS 120B)"))  # old-style byline fixed
        self.assertEqual(captured["url"], aq.GROQ_URL)
        self.assertEqual(captured["auth"], "Bearer gsk_test_key")
        self.assertTrue(captured["ua"].startswith("wikiepeidia-"))
        self.assertIn(captured["body"]["model"], dict(aq.GROQ_MODELS))
        user_msg = captured["body"]["messages"][1]["content"]
        self.assertIn(aq.USER_PROMPT, user_msg)
        self.assertNotIn("Target language:", user_msg)
        self.assertNotIn("Chaos theme:", user_msg)
        self.assertNotIn("Ћаскање Г П Т", user_msg)
        for key, value in dict(aq.GROQ_MODELS)[captured["body"]["model"]].items():
            self.assertEqual(captured["body"][key], value)
        self.assertEqual(captured["timeout"], 25)

    def test_openrouter_free_headers_and_model_reveal(self):
        captured = {}

        def fake_urlopen(req, timeout=0):
            captured["url"] = req.full_url
            captured["auth"] = req.get_header("Authorization")
            captured["referer"] = req.get_header("Http-referer")
            captured["title"] = req.get_header("X-title")
            captured["body"] = json.loads(req.data.decode("utf8"))
            return _FakeResponse({
                "model": "google/gemma-3-27b-it:free",
                "choices": [{"message": {"content": '{"quote": "Free tokens taste sweetest.", "author": ""}'}}],
            })

        with patch.dict(os.environ, {"OPENROUTER_API_KEY": "sk-or-test"}, clear=False), \
             patch.object(aq, "urlopen", side_effect=fake_urlopen):
            os.environ.pop("GROK_API_KEY", None)
            os.environ.pop("GROQ_API_KEY", None)
            quote, author, from_api = aq.fetch_ai_quote()

        self.assertTrue(from_api)
        self.assertEqual(quote, "Free tokens taste sweetest.")
        self.assertEqual(author, "Anonymous Autocomplete (Gemma 3 27B It)")
        self.assertEqual(captured["url"], aq.OPENROUTER_URL)
        self.assertEqual(captured["auth"], "Bearer sk-or-test")
        self.assertIn("github.com", captured["referer"])
        self.assertEqual(captured["body"]["model"], "openrouter/free")
        self.assertEqual(captured["body"]["reasoning"], {"effort": "low"})
        self.assertEqual(captured["body"]["max_tokens"], aq.OPENROUTER_MAX_TOKENS)

    def test_wrong_json_triggers_immediate_failover_then_fallback(self):
        """Wrong JSON from first provider fails over ASAP; if all return wrong JSON -> from_api=False."""
        class _GroqFirstRng(random.Random):
            def random(self):
                return 0.0  # force Groq primary, OpenRouter second

        bad_json_resp = _FakeResponse({
            "model": "openai/gpt-oss-120b",
            "choices": [{"message": {"content": '{"quote": "broken json missing brace"'}}],
        })
        good_openrouter = _FakeResponse({
            "model": "qwen/qwen3-coder:free",
            "choices": [{"message": {"content": '{"quote": "{codeblock: 1 + \'1\'} works", "author": "Qwen 3 Coder"}'}}],
        })

        with patch.dict(os.environ, {"GROK_API_KEY": "gsk_1", "OPENROUTER_API_KEY": "sk-or-2"}), \
             patch.object(aq, "urlopen", side_effect=[bad_json_resp, good_openrouter]), \
             contextlib.redirect_stdout(io.StringIO()):
            quote, author, from_api = aq.fetch_ai_quote(rng=_GroqFirstRng(0))
        self.assertTrue(from_api)
        self.assertEqual((quote, author), ("{codeblock: 1 + '1'} works", "Qwen 3 Coder"))

        # Now ALL providers output wrong JSON -> must set from_api=False so workflow keeps old image
        all_bad = [
            _FakeResponse({"choices": [{"message": {"content": '{"wrong": "shape"}'}}]}),
            _FakeResponse({"choices": [{"message": {"content": '{"quote": "truncated...'}}]}),
            _FakeResponse({"choices": [{"message": {"content": "<think>cutoff"}}]}),
            _FakeResponse({"model": "x/reasoner:free", "choices": [{"message": {"content": ""}, "finish_reason": "length"}]}),
        ]
        buf = io.StringIO()
        with patch.dict(os.environ, {"GROK_API_KEY": "gsk_1", "OPENROUTER_API_KEY": "sk-or-2"}), \
             patch.object(aq, "urlopen", side_effect=all_bad) as mock_open, \
             contextlib.redirect_stdout(buf):
            quote, author, from_api = aq.fetch_ai_quote(rng=random.Random(0))
        self.assertEqual(mock_open.call_count, len(aq.GROQ_MODELS) + 1)  # every Groq model, then OpenRouter
        self.assertIn("finish_reason=length", buf.getvalue())
        self.assertFalse(from_api)
        self.assertIn((quote, author), aq.FALLBACK_QUOTES)

    def test_failover_when_first_provider_returns_401(self):
        secret1 = "gsk_expired_secret_12345"
        secret2 = "sk-or-working-67890"
        err401 = HTTPError(aq.GROQ_URL, 401, "Unauthorized", Message(), None)
        ok_openrouter = _FakeResponse({
            "model": "qwen/qwen3-coder:free",
            "choices": [{"message": {"content": '{"quote": "Failover saved my README.", "author": "Qwen 3 Coder"}'}}],
        })

        class _GroqFirstRng(random.Random):
            def random(self):
                return 0.0

        buf = io.StringIO()
        with patch.dict(os.environ, {"GROK_API_KEY": secret1, "OPENROUTER_API_KEY": secret2}), \
             patch.object(aq, "urlopen", side_effect=[err401, ok_openrouter]), \
             contextlib.redirect_stdout(buf):
            quote, author, from_api = aq.fetch_ai_quote(rng=_GroqFirstRng(0))

        self.assertTrue(from_api)
        self.assertEqual((quote, author), ("Failover saved my README.", "Qwen 3 Coder"))
        self.assertIn("HTTP 401", buf.getvalue())
        self.assertNotIn(secret1, buf.getvalue())
        self.assertNotIn(secret2, buf.getvalue())

    def test_quota_weighting_lazy_model_discovery_and_exhausted_skip(self):
        # 1. Provider weighting favors Groq (~85%) over OpenRouter (~15%) matching 300:50 free RPD caps
        first_providers = []
        def record_provider(name, url, key, model, extra, hist):
            first_providers.append(name)
            return ("Món Bidoof 💀", "Bếp (Gemini)")

        with patch.dict(os.environ, {"GROK_API_KEY": "gsk_1", "OPENROUTER_API_KEY": "sk-or-2"}, clear=True), \
             patch.object(aq, "call_provider", side_effect=record_provider):
            for seed in range(1000):
                aq.fetch_ai_quote(rng=random.Random(seed))
        groq_share = first_providers.count("groq") / len(first_providers)
        self.assertAlmostEqual(groq_share, aq.GROQ_PRIMARY_WEIGHT, delta=0.04)

        # 2. Lazy Groq /v1/models discovery only fires when generating (cached across calls, zero calls when rotating)
        aq._GROQ_LIVE_CACHE.clear()
        seen_urls = []
        def fake_discover_open(req, timeout=0):
            seen_urls.append(req.full_url)
            if req.full_url == aq.GROQ_MODELS_URL:
                return _FakeResponse({"data": [{"id": "openai/gpt-oss-20b"}, {"id": "qwen/qwen3.9-32b"}]})
            return _FakeResponse({
                "model": "qwen/qwen3.9-32b",
                "choices": [{"message": {"content": '{"quote": "クウェン3.9 💀", "author": "猫 (クウェン)"}'}}],
            })

        with patch.dict(os.environ, {"GROK_API_KEY": "gsk_disc", "GROQ_DISCOVER_MODELS": "1"}, clear=True), \
             patch.object(aq, "GROQ_AVAILABLE", []), \
             patch.object(aq, "urlopen", side_effect=fake_discover_open):
            # Rotation-only run (utc_hour=1 on 60-quote archive with stride=4) makes ZERO HTTP requests
            archive60 = [(f"Câu {i} 💀", f"Bot {i} (M)") for i in range(60)]
            _, _, src = aq.choose_quote(list(archive60), archive60[0][0], random.Random(0), utc_hour=1)
            self.assertEqual(src, "rotated")
            self.assertEqual(seen_urls, [])
            # Two API calls share ONE cached /v1/models lookup
            self.assertTrue(aq.fetch_ai_quote(rng=random.Random(0))[2])
            self.assertTrue(aq.fetch_ai_quote(rng=random.Random(1))[2])
        self.assertEqual(seen_urls.count(aq.GROQ_MODELS_URL), 1)
        self.assertEqual(seen_urls.count(aq.GROQ_URL), 2)
        aq._GROQ_LIVE_CACHE.clear()

        # 3. Intra-batch exhausted tracking skips 429'd OpenRouter and 401'd Groq key on subsequent calls
        exhausted = set()
        err429 = HTTPError(aq.OPENROUTER_URL, 429, "Rate Limited", Message(), None)
        err401 = HTTPError(aq.GROQ_URL, 401, "Unauthorized", Message(), None)
        calls = []
        def fake_batch(name, url, key, model, extra, hist):
            calls.append((name, model))
            if name == "openrouter":
                raise err429
            if model == "openai/gpt-oss-120b":
                return ("Món 1 💀", "Bếp (M)")
            raise err401

        class _OrFirstRng(random.Random):
            def random(self):
                return 0.99  # try OpenRouter first
            def sample(self, pop, k):
                return sorted(pop, key=lambda item: item[0])

        with patch.dict(os.environ, {"GROK_API_KEY": "gsk_1", "OPENROUTER_API_KEY": "sk-or-2"}, clear=True), \
             patch.object(aq, "call_provider", side_effect=fake_batch), \
             contextlib.redirect_stdout(io.StringIO()):
            q1, _, ok1 = aq.fetch_ai_quote(rng=_OrFirstRng(0), exhausted=exhausted)
            self.assertTrue(ok1)
            self.assertEqual(q1, "Món 1 💀")
            self.assertIn(("openrouter", "*"), exhausted)
            # Second call skips already-429'd OpenRouter completely!
            calls.clear()
            _, _, ok2 = aq.fetch_ai_quote(rng=_OrFirstRng(0), exhausted=exhausted)
            self.assertTrue(ok2)
            self.assertNotIn("openrouter", [name for name, _ in calls])

        # 4. Groq HTTP 403 (per-model permission block) must still try remaining Groq models (Devin PR #97)
        err403 = HTTPError(aq.GROQ_URL, 403, "Forbidden", Message(), None)
        groq_calls = []
        def fake_groq_403(name, url, key, model, extra, hist):
            groq_calls.append(model)
            if len(groq_calls) == 1:
                raise err403
            return ("ピカチュウ復活 ⚡", "雷猫 (クウェン)")

        groq_ex = set()
        with patch.dict(os.environ, {"GROK_API_KEY": "gsk_only"}, clear=True), \
             patch.object(aq, "call_provider", side_effect=fake_groq_403), \
             contextlib.redirect_stdout(io.StringIO()):
            q403, _, ok403 = aq.fetch_ai_quote(rng=random.Random(0), exhausted=groq_ex)
        self.assertTrue(ok403)
        self.assertEqual(q403, "ピカチュウ復活 ⚡")
        self.assertEqual(len(groq_calls), 2)
        self.assertNotIn(("groq", "*"), groq_ex)
        self.assertIn(("groq", groq_calls[0]), groq_ex)

    def test_all_failure_modes_degrade_safely_without_leaking_secrets(self):
        secret1 = "gsk_never_leak_groq_key"
        secret2 = "sk-or-never-leak-openrouter-key"
        bad_responses = [
            _FakeResponse(["not-a-dict"]),
            _FakeResponse({"choices": []}),
            _FakeResponse({"choices": [{"message": "not-a-dict"}]}),
            _FakeResponse({"choices": [{"message": {"content": None}}]}),
            HTTPError(aq.GROQ_URL, 429, "Rate Limited", Message(), None),
            URLError("offline"),
            TimeoutError("timeout"),
        ]
        for bad in bad_responses:
            buf = io.StringIO()
            with patch.dict(os.environ, {"GROK_API_KEY": secret1, "OPENROUTER_API_KEY": secret2}), \
                 patch.object(aq, "urlopen", side_effect=[bad] * (len(aq.GROQ_MODELS) + 1)), \
                 contextlib.redirect_stdout(buf):
                quote, author, from_api = aq.fetch_ai_quote(rng=random.Random(0))
            self.assertFalse(from_api)
            self.assertIn((quote, author), aq.FALLBACK_QUOTES)
            self.assertNotIn(secret1, buf.getvalue())
            self.assertNotIn(secret2, buf.getvalue())

    def test_repeat_with_inline_code_and_new_byline_tries_next_model(self):
        old = "The logger wrote its own resignation letter."
        with patch.dict(os.environ, {"GROQ_API_KEY": "test"}, clear=True), patch.object(
            aq, "call_provider", side_effect=[("The {codeblock: logger} wrote its own resignation letter!", "New"),
                                             ("Bidoof nhai mất dây mạng ở tầng ba 💀", "Bidoof (Kimi)")]
        ) as provider:
            self.assertEqual(aq.fetch_ai_quote(history=[old])[0], "Bidoof nhai mất dây mạng ở tầng ba 💀")
            self.assertEqual(provider.call_count, 2)

    def test_groq_skips_models_missing_from_live_list(self):
        listed = ["openai/gpt-oss-20b", "whisper-large-v3"]
        with patch.dict(os.environ, {"GROQ_API_KEY": "test"}, clear=True), \
             patch.object(aq, "GROQ_AVAILABLE", listed), \
             patch.object(aq, "call_provider", side_effect=ValueError("down")) as provider, \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(aq.fetch_ai_quote()[2])
        self.assertEqual([call.args[3] for call in provider.call_args_list], ["openai/gpt-oss-20b"])
        self.assertNotIn("llama-3.3-70b-versatile", dict(aq.GROQ_MODELS))

    def test_missing_or_whitespace_secrets_use_fallback_quote(self):
        with patch.dict(os.environ, {"GROK_API_KEY": "   ", "OPENROUTER_API_KEY": ""}, clear=False), \
             contextlib.redirect_stdout(io.StringIO()):
            os.environ.pop("GROQ_API_KEY", None)
            quote, author, from_api = aq.fetch_ai_quote(rng=random.Random(1))
        self.assertFalse(from_api)
        self.assertIn((quote, author), aq.FALLBACK_QUOTES)


class TestBylineAndRotation(unittest.TestCase):
    def test_prompt_asks_for_nickname_model_never_i_am_an_ai(self):
        self.assertIn('"Nickname (Model)"', aq.SYSTEM_PROMPT)
        self.assertIn('Never start it with "I am an AI"', aq.SYSTEM_PROMPT)
        self.assertNotIn('"I am an AI -', aq.SYSTEM_PROMPT)

    def test_byline_keeps_good_ones_and_fixes_the_rest(self):
        cases = [
            ("Crazy Fallback Neon (Gemini 4 Neon)", "x", "Crazy Fallback Neon (Gemini 4 Neon)"),
            ("", "openai/gpt-oss-20b", "Anonymous Autocomplete (GPT OSS 20B)"),
            ("   ", "", "Anonymous Autocomplete (Mystery Neural Net)"),
            ("I am an AI - GPT OSS 120B", "", "Self-Aware Autocomplete (GPT OSS 120B)"),
            ("i am an ai: Qwen 3", "", "Self-Aware Autocomplete (Qwen 3)"),
            ("I am an AI", "qwen/qwen3-32b", "Self-Aware Autocomplete (Qwen3 32B)"),
            ("I am an AI - The Null Pointer (Kimi K3)", "", "The Null Pointer (Kimi K3)"),  # already has a nickname
            ("I am Groot", "", "I am Groot"),  # only the exact old prefix is rewritten
        ]
        for author, model, expected in cases:
            with self.subTest(author=author):
                self.assertEqual(aq._byline(author, model), expected)

    def test_card_round_trips_back_to_its_quote(self):
        with tempfile.TemporaryDirectory() as tmp:
            for quote, author in [("Plain words only.", "Plain Byline (GPT OSS 120B)"),
                                  ("{codeblock: rm -rf /} was the fastest cleanup in history, said nobody twice.", "Root (Qwen 3)"),
                                  *aq.FALLBACK_QUOTES]:
                path = aq.render_quote_svg(quote, author, Path(tmp) / "card.svg")
                self.assertEqual(aq.card_from_svg(path.read_bytes()), (quote, author))
        self.assertIsNone(aq.card_from_svg(b"<svg"))
        self.assertIsNone(aq.card_from_svg(b'<svg xmlns="http://www.w3.org/2000/svg"><title>no byline</title></svg>'))

    def test_smart_api_budget_and_uniform_random_rotation(self):
        # Deterministic UTC-hour stride tiers: fast bootstrap (<20), tapering to 3 calls/day at full 150 archive
        self.assertEqual(aq.generate_stride_hours(0), 1)
        self.assertEqual(aq.generate_stride_hours(19), 1)
        self.assertEqual(aq.generate_stride_hours(20), 2)
        self.assertEqual(aq.generate_stride_hours(50), 4)
        self.assertEqual(aq.generate_stride_hours(100), 6)
        self.assertEqual(aq.generate_stride_hours(150), aq.API_STRIDE_FLOOR)
        self.assertEqual(aq.api_generate_chance(0), 1.0)
        self.assertEqual(aq.api_generate_chance(20), 0.5)
        self.assertEqual(aq.api_generate_chance(50), 0.25)
        self.assertAlmostEqual(aq.api_generate_chance(100), 1.0 / 6.0)
        self.assertEqual(aq.api_generate_chance(150), aq.API_BUDGET_FLOOR)
        self.assertLess(aq.api_generate_chance(150), aq.api_generate_chance(30))

        # Verify hard daily caps over all 24 UTC hours via utc_hour gating
        for size, expected_calls in ((10, 24), (32, 12), (75, 6), (120, 4), (150, 3)):
            arch = [(f"Archived joke number {n}.", f"Bot {n} (M)") for n in range(size)]
            with patch.object(aq, "fetch_ai_quote", return_value=("Fresh.", "Fresh (M)", True)) as fetch:
                srcs = [aq.choose_quote(list(arch), arch[0][0], random.Random(h), utc_hour=h)[2] for h in range(24)]
            self.assertEqual(srcs.count("new"), expected_calls, f"size={size}")
            self.assertEqual(fetch.call_count, expected_calls, f"size={size}")

        # Same UTC window (e.g. manual default run at 08:25 after 08:11 scheduled gen) must NOT double-generate (Devin PR #97)
        full_arch = [(f"Archived joke number {n}.", f"Bot {n} (M)") for n in range(150)]
        t_0011 = datetime(2026, 12, 29, 0, 11, tzinfo=timezone.utc)
        t_0811 = datetime(2026, 12, 29, 8, 11, tzinfo=timezone.utc)
        t_0825 = datetime(2026, 12, 29, 8, 25, tzinfo=timezone.utc)
        t_0911 = datetime(2026, 12, 29, 9, 11, tzinfo=timezone.utc)
        t_1611 = datetime(2026, 12, 29, 16, 11, tzinfo=timezone.utc)
        with patch.object(aq, "fetch_ai_quote", return_value=("Fresh.", "Fresh (M)", True)) as fetch:
            # Rotation-only hour (09:11) NEVER calls API even if the 08:00 slot was missed (last gen 00:11)
            self.assertEqual(
                aq.choose_quote(list(full_arch), full_arch[0][0], random.Random(0), now_utc=t_0911, last_gen_utc=t_0011)[2],
                "rotated",
            )
            fetch.assert_not_called()
            # Same 8h window [08..15] -> rotates for free (0 API calls)
            self.assertEqual(
                aq.choose_quote(list(full_arch), full_arch[0][0], random.Random(0), now_utc=t_0825, last_gen_utc=t_0811)[2],
                "rotated",
            )
            fetch.assert_not_called()
            # Explicit force_new=True still overrides inside same window
            self.assertEqual(
                aq.choose_quote(list(full_arch), full_arch[0][0], random.Random(0), force_new=True, now_utc=t_0825, last_gen_utc=t_0811)[2],
                "new",
            )
            self.assertEqual(fetch.call_count, 1)
            # Next 8h window [16..23] generates normally
            self.assertEqual(
                aq.choose_quote(list(full_arch), full_arch[0][0], random.Random(0), now_utc=t_1611, last_gen_utc=t_0811)[2],
                "new",
            )
            self.assertEqual(fetch.call_count, 2)

        archive = [(f"Archived joke number {n}.", f"Bot {n} (GPT OSS 120B)") for n in range(30)]
        with patch.object(aq, "fetch_ai_quote", return_value=("Fresh joke.", "Fresh (Kimi K3)", True)) as fetch:
            sources = [aq.choose_quote(list(archive), archive[0][0], random.Random(seed))[2] for seed in range(2000)]
        self.assertEqual(set(sources), {"new", "rotated"})
        self.assertAlmostEqual(sources.count("new") / len(sources), aq.api_generate_chance(len(archive)), delta=0.03)
        self.assertEqual(fetch.call_count, sources.count("new"))  # API calls only when budget decides to generate
        # FORCE_NEW_QUOTE=1 overrides deterministic utc_hour stride on manual dispatch
        with patch.dict(os.environ, {"FORCE_NEW_QUOTE": "1"}), \
             patch.object(aq, "fetch_ai_quote", return_value=("Forced fresh.", "Forced (K3)", True)) as fetch:
            self.assertEqual(aq.choose_quote(list(archive), archive[0][0], random.Random(0), utc_hour=1),
                             ("Forced fresh.", "Forced (K3)", "new"))
            fetch.assert_called_once()
        # A rotation never re-shows the card that's up right now, and picks uniformly across ALL archived languages/entries
        mixed_archive = [
            ("Xóa nhầm prod lúc 3 giờ sáng 💀", "Thánh Xóa (千问 3.8)", {"lang": "Vietnamese (Tiếng Việt)"}),
            ("本番環境で 印刷('助けて') を実行した", "猫エンジニア (クウェン)", {"lang": "Japanese (日本語)"}),
            ("J'ai cassé prod avec Farfetch'd", "Canard (Clôde)"),
            ("Beli boneka Pikachu KW di pasar malam ⚡", "Pikachu (Gemini)"),
        ]
        counts = {c[0]: 0 for c in mixed_archive}
        with patch.object(aq, "fetch_ai_quote") as fetch, patch.object(aq, "MIN_ARCHIVE", 0):
            for seed in range(400):
                rng = random.Random(seed)
                rng.random = lambda: 0.99  # always rotate
                q, _, src = aq.choose_quote(list(mixed_archive), mixed_archive[0][0], rng)
                self.assertEqual(src, "rotated")
                self.assertNotEqual(q, mixed_archive[0][0])
                counts[q] += 1
            fetch.assert_not_called()
        for q in (c[0] for c in mixed_archive[1:]):
            self.assertGreater(counts[q], 90)  # ~133 each out of 400 (uniform pure random, zero regex bias)

        # load_archive preserves every valid 2/3-tuple entry (no brittle language filter) and enforces MAX_ARCHIVE FIFO cap
        raw_saved = json.dumps([
            ["Beli boneka Pikachu di pasar malam. Pas dicas, server kampung kena error, lalu server tetangga ikut mati.", "Pikachu (Gemini)"],
            ["本番環境で 印刷('助けて') を実行した", "猫 (クウェン)", {"lang": "Japanese (日本語)"}],
            ["J'ai cassé le serveur avec {codeblock: git push --force}", "Canard (Claude)"],
        ]).encode("utf8")
        with patch.object(aq, "_git_show", return_value=raw_saved):
            loaded = aq.load_archive()
        self.assertEqual(loaded, [
            ("Beli boneka Pikachu di pasar malam. Pas dicas, server kampung kena error, lalu server tetangga ikut mati.", "Pikachu (Gemini)"),
            ("本番環境で 印刷('助けて') を実行した", "猫 (クウェン)", {"lang": "Japanese (日本語)"}),
            ("J'ai cassé le serveur avec {codeblock: git push --force}", "Canard (Claude)"),
        ])
        oversized = json.dumps([[f"Câu đùa tiếng Việt số {i} 💀", f"Bot {i}"] for i in range(aq.MAX_ARCHIVE + 25)]).encode("utf8")
        with patch.object(aq, "_git_show", return_value=oversized):
            trimmed = aq.load_archive()
        self.assertEqual(len(trimmed), aq.MAX_ARCHIVE)
        self.assertEqual(trimmed[0][0], "Câu đùa tiếng Việt số 25 💀")
        self.assertEqual(trimmed[-1][0], f"Câu đùa tiếng Việt số {aq.MAX_ARCHIVE + 24} 💀")

    def test_new_quotes_are_archived_and_failures_fall_back_to_rotation(self):
        small = [("Only joke.", "Solo (GPT OSS 120B)")]
        archive = list(small)
        with patch.object(aq, "fetch_ai_quote", return_value=("Fresh joke.", "Fresh (Kimi K3)", True)):
            self.assertEqual(aq.choose_quote(archive, None, random.Random(0)), ("Fresh joke.", "Fresh (Kimi K3)", "new"))
        self.assertEqual(archive[-1], ("Fresh joke.", "Fresh (Kimi K3)"))  # under MIN_ARCHIVE: always grows
        fallback = (*aq.FALLBACK_QUOTES[0], False)
        with patch.object(aq, "fetch_ai_quote", return_value=fallback):
            self.assertEqual(aq.choose_quote(list(small), None, random.Random(0))[2], "rotated")  # API down: reuse
            self.assertEqual(aq.choose_quote([], None, random.Random(0))[2], "fallback")  # nothing to reuse

    def test_prompt_shows_last_12_but_repeats_are_checked_against_all(self):
        history = [f"Old joke {n} about a very specific bug." for n in range(100)]
        with patch.dict(os.environ, {"GROQ_API_KEY": "test"}, clear=True), patch.object(
            aq, "call_provider", side_effect=[("Old joke 3 about a very specific bug!", "Copycat (X)"),
                                             ("A brand new idea.", "Original (Y)")]
        ) as provider:
            self.assertEqual(aq.fetch_ai_quote(history=history)[0], "A brand new idea.")
        self.assertEqual(provider.call_args_list[0].args[5], history[-aq.HISTORY_PROMPT_LIMIT:])


class TestMainIntegration(unittest.TestCase):
    def test_main_renders_ai_quote_svg_and_sets_github_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            cwd = os.getcwd()
            os.chdir(tmp)
            gh_out = Path(tmp) / "gh_output.txt"
            try:
                with patch.dict(os.environ, {"GITHUB_OUTPUT": str(gh_out)}), \
                     patch.object(aq, "fetch_ai_quote", return_value=("404 Sleep Not Found", "I am an AI - GPT OSS 120B", True)):
                    aq.main()
                svg_path = Path("images/ai-quote.svg")
                self.assertTrue(svg_path.exists())
                _parse_svg(svg_path)
                for _, extra_path in aq.EXTRA_QUOTE_CARDS:
                    self.assertTrue(extra_path.exists(), f"Missing rendered card {extra_path}")
                    _parse_svg(extra_path)
                svg_text = svg_path.read_text(encoding="utf8")
                self.assertIn("404 Sleep Not Found", svg_text)
                self.assertIn("- I am an AI - GPT OSS 120B", svg_text)
                self.assertEqual(gh_out.read_text(encoding="utf8").split(), ["from_api=true", "publish=true"])
                saved_one = json.loads(Path("images/ai-quotes.json").read_text(encoding="utf8"))
                self.assertEqual(len(saved_one), 1)
                self.assertEqual(saved_one[0][:2], ["404 Sleep Not Found", "I am an AI - GPT OSS 120B"])
                self.assertIn(saved_one[0][2]["profile"], aq.PROMPT_PROFILES)

                gh_out.write_text("", encoding="utf8")
                with patch.dict(os.environ, {"GITHUB_OUTPUT": str(gh_out)}), \
                     patch.object(aq, "fetch_ai_quote", return_value=("{codeblock: 1 + '1'}", "Bot", False)):
                    aq.main()
                # No API quote and nothing archived (no git here): the built-in fallback, which the workflow won't publish
                self.assertEqual(gh_out.read_text(encoding="utf8").split(), ["from_api=false", "publish=false"])
                self.assertIn('<tspan class="code">1 + &#x27;1&#x27;</tspan>', svg_path.read_text(encoding="utf8"))

                # Run with FILL_QUOTES=3 batch backfill (works even without FORCE_NEW_QUOTE on a large archive)
                gh_out.write_text("", encoding="utf8")
                existing = [(f"Câu đùa cũ số {i} 💀", f"Bot {i} (M)") for i in range(40)]
                with patch.dict(os.environ, {"GITHUB_OUTPUT": str(gh_out), "FILL_QUOTES": "3"}, clear=False), \
                     patch.object(aq, "load_archive", return_value=list(existing)), \
                     patch.object(aq, "fetch_ai_quote", side_effect=[
                         ("Món mì Bidoof số 1 💀", "Bếp 1 (Gemini)", True),
                         ("Món mì Bidoof số 2 🔥", "Bếp 2 (Qwen)", True),
                         ("Món mì Bidoof số 3 ⚡", "Bếp 3 (Claude)", True),
                     ]) as batch_fetch:
                    os.environ.pop("FORCE_NEW_QUOTE", None)
                    aq.main()
                self.assertEqual(batch_fetch.call_count, 3)
                saved_batch = json.loads(Path("images/ai-quotes.json").read_text(encoding="utf8"))
                self.assertEqual(len(saved_batch), 43)
                rendered_all = "\n".join(
                    p.read_text(encoding="utf8")
                    for p in (svg_path, *(ep for _, ep in aq.EXTRA_QUOTE_CARDS))
                )
                self.assertIn("Món mì Bidoof số 3", rendered_all)

                # FILL_QUOTES clamps safely to MAX_FILL_BATCH (5) and handles invalid strings
                with patch.dict(os.environ, {"FILL_QUOTES": "99"}):
                    self.assertEqual(aq._fill_batch_count(), aq.MAX_FILL_BATCH)
                with patch.dict(os.environ, {"FILL_QUOTES": "nope"}):
                    self.assertEqual(aq._fill_batch_count(), 1)

                # Run without GITHUB_OUTPUT set
                with patch.dict(os.environ, {}, clear=False), \
                     patch.object(aq, "fetch_ai_quote", return_value=("Local run", "Bot", True)):
                    os.environ.pop("GITHUB_OUTPUT", None)
                    aq.main()

                # Normal 66-char English prose must NEVER be stretched by textLength
                normal_path = aq.render_quote_svg(
                    "I wrote a memo saying 'please ignore warnings', so now every build is quiet—except the audit logs, which shout ‘Ignore’ in 3rd person.",
                    "ChatGPT, the Silent Compiler",
                )
                self.assertNotIn("textLength=", normal_path.read_text(encoding="utf8"))

                # Wide CJK text wraps using double-width glyphs and 66 wide W's shrink via textLength="588"
                wide_path = aq.render_quote_svg("日本語テストと長い文章の折り返し確認テスト" * 3 + " " + ("W" * 66), "Bot")
                wide_svg = wide_path.read_text(encoding="utf8")
                _parse_svg(wide_path)
                self.assertIn('textLength="588" lengthAdjust="spacingAndGlyphs"', wide_svg)
                self.assertGreaterEqual(wide_svg.count('<text x="26"'), 3)

                # Wide Indic/Myanmar complex scripts (Tamil & Burmese) wrap by pixel width so lines never overflow 640px
                tamil_q = (
                    'நான் பீன்ஸை ஆமைச் சாம்பலாக வறுத்து, ராமென் கோழி சாஸில் ஊற்றினேன்; '
                    'அப்போது குளிர்காலக் குரங்கு பீடருக்குப் பதிலாக Wi‑Fi சிக்னல் ஒலித்து, '
                    '"சூப் முட்டி" என்ற பிழை வெளிந்தது {codeblock: பிழை: பீன்ஸ்‑குரங்கு‑சூப்‑அதிகம்} 🦎'
                )
                myanmar_q = (
                    "ကျွန်တော် ကုဒ်တစ်ကြောင်း ဖျက်လိုက်တာနဲ့ ဆာဗာတစ်ခုလုံး ပေါက်ကွဲပြီး "
                    "{codeblock: အမှား: ခေါက်ဆွဲ_ဆာဗာ_မီးလောင်_အမြန်ပြင်} လို့ ပေါ်လာတယ် 🦎"
                )
                for slug, q_text, auth, min_lines in (
                    ("tamil", tamil_q, "அதிர்ஹரசு (ChatGPT‑4)", 4),
                    ("myanmar", myanmar_q, "မြန်မာ ဘော့တ် (ဂျီမီနီ 4)", 3),
                ):
                    with self.subTest(script=slug):
                        p = aq.render_quote_svg(q_text, auth, Path(tmp) / f"{slug}.svg")
                        root = _parse_svg(p)
                        raw = p.read_bytes()
                        self.assertEqual(root.attrib["width"], "640")
                        lines = [el for el in root if el.tag == f"{aq.SVG_NS}text" and "author" not in el.get("class", "")]
                        self.assertGreaterEqual(len(lines), min_lines)  # wrapped tightly by pixel width, never overflowing 640px
                        for ln in lines:
                            txt = "".join(ln.itertext()).strip("“”")
                            if "textLength=" not in ET.tostring(ln, encoding="unicode"):
                                self.assertLessEqual(aq._est_line_px(txt, 16.0), 588.0)
                        self.assertEqual(aq.card_from_svg(raw)[1], auth)
            finally:
                os.chdir(cwd)

    def test_extra_card_styles_non_english_fallbacks_and_distinct_picking(self):
        # All fallbacks + per-style fallbacks are strictly non-English and cover all 7 card styles
        all_styles = ("classic", *(s for s, _ in aq.EXTRA_QUOTE_CARDS))
        self.assertGreaterEqual(len(aq.FALLBACK_QUOTES), len(all_styles))
        for style in all_styles:
            self.assertIn(style, aq.STYLE_FALLBACKS)
            fq, fa = aq.STYLE_FALLBACKS[style]
            self.assertTrue(any(ord(ch) > 127 for ch in fq), f"Style fallback should be non-English: {style}")
            self.assertTrue(fa.strip())
        self.assertIn("||", aq.STYLE_FALLBACKS["joke"][0])
        for q, a in aq.FALLBACK_QUOTES:
            self.assertNotIn("Rate limit reached", q)
            self.assertNotIn("Sometimes the fallback", q)
            self.assertTrue(any(ord(ch) > 127 for ch in q), f"Fallback should be non-English: {q}")
            self.assertTrue(a.strip())

        # 7 specialized per-card prompt profiles stay balanced via weighted pick_prompt_profile and forward custom prompts
        expected_profiles = {"surreal_life", "anime_game_pc", "world_chaos", "fake_wisdom", "pokemon_chaos", "qa_antijoke", "xkcd_slop"}
        self.assertEqual(set(aq.PROMPT_PROFILES), expected_profiles)
        self.assertEqual(set(aq.STYLE_PROFILES.values()), expected_profiles)
        self.assertEqual(len(aq.STYLE_PROFILES), 7)
        skewed = [
            ("Câu 1 💀", "B1", {"profile": "surreal_life"}),
            ("Câu 2 🔥", "B2", {"profile": "anime_game_pc"}),
            ("Câu 3 🌪️", "B3", {"profile": "world_chaos"}),
            ("Câu 4 🌪️", "B4", {"profile": "world_chaos"}),
            ("Câu 5 🦉", "B5", {"profile": "fake_wisdom"}),
            ("Câu 6 ⚡", "B6", {"profile": "pokemon_chaos"}),
            ("Câu 7 🖍️", "B7", {"profile": "xkcd_slop"}),
        ]
        self.assertEqual(aq.pick_prompt_profile(skewed, random.Random(0)), "qa_antijoke")
        self.assertTrue(aq.needs_profile_bootstrap(skewed))
        # When all 7 profiles have 1 entry each, 2x-weighted world_chaos is picked next!
        equal_one = [(f"Câu {i}", f"B{i}", {"profile": p}) for i, p in enumerate(sorted(expected_profiles))]
        self.assertEqual(aq.pick_prompt_profile(equal_one, random.Random(0)), "world_chaos")
        # Bootstrap completes once every profile >= 1 and world_chaos >= 5
        boot_done = list(equal_one) + [(f"WC {i}", "B", {"profile": "world_chaos"}) for i in range(4)]
        self.assertFalse(aq.needs_profile_bootstrap(boot_done))
        seen_prompts = {}
        def fake_prof_call(name, url, key, model, extra, hist, *, system_prompt=None, user_prompt=None):
            seen_prompts["sys"] = system_prompt
            seen_prompts["usr"] = user_prompt
            return ("Tại sao card đồ họa khóc? || Vì thiếu keo tản nhiệt 💀", "Bác Thợ (Song Tử)")
        with patch.dict(os.environ, {"GROK_API_KEY": "gsk_prof"}, clear=True), \
             patch.object(aq, "call_provider", side_effect=fake_prof_call):
            pq, pa, pok = aq.fetch_ai_quote(rng=random.Random(0), profile="qa_antijoke")
        self.assertTrue(pok)
        self.assertIn("||", pq)
        self.assertEqual(seen_prompts["sys"], aq.PROMPT_PROFILES["qa_antijoke"]["system_prompt"])
        self.assertEqual(seen_prompts["usr"], aq.PROMPT_PROFILES["qa_antijoke"]["user_prompt"])

        # xkcd_slop profile: boosts tokens + 40s timeout, rejects missing/unsafe SVG and fails over, stores sanitized SVG
        good_ai_svg = (
            '<g><circle cx="120" cy="40" r="14" fill="none" stroke="#18181b" stroke-width="2"/>'
            '<line x1="120" y1="54" x2="120" y2="96" stroke="#18181b" stroke-width="2"/>'
            '<rect x="260" y="50" width="60" height="54" fill="#ef4444" stroke="#18181b" stroke-width="2"/></g>'
        )
        svg_calls = []
        def fake_xkcd_urlopen(req, timeout=0):
            svg_calls.append((json.loads(req.data.decode("utf8")), timeout))
            if len(svg_calls) == 1:
                return _FakeResponse({
                    "model": "openai/gpt-oss-120b",
                    "choices": [{"message": {"content": json.dumps({"svg": "<script>alert(1)</script>", "quote": "Xấu 💀", "author": "Bot"})}}],
                })
            return _FakeResponse({
                "model": "openai/gpt-oss-20b",
                "choices": [{"message": {"content": json.dumps({"svg": good_ai_svg, "quote": "Máy tính bốc khói thành bếp nướng 🔥", "author": "Họa Sĩ (Song Tử)"})}}],
            })
        svg_box = {}
        with patch.dict(os.environ, {"GROK_API_KEY": "gsk_svg"}, clear=True), \
             patch.object(aq, "urlopen", side_effect=fake_xkcd_urlopen), \
             contextlib.redirect_stdout(io.StringIO()):
            xq, xa, xok = aq.fetch_ai_quote(rng=random.Random(0), profile="xkcd_slop", svg_out=svg_box)
        self.assertTrue(xok)
        self.assertEqual(len(svg_calls), 2)
        self.assertGreaterEqual(svg_calls[0][0]["max_completion_tokens"], 2048)
        self.assertEqual(svg_calls[0][1], 40)
        self.assertIn("<circle", svg_box["svg"])
        self.assertNotIn("<script", svg_box["svg"])

        # sanitize_ai_svg blocks XSS, XXE, url(), <text>, degenerate art, and size bloat
        self.assertIsNone(aq.sanitize_ai_svg("<!DOCTYPE foo><g><circle cx='1' cy='1' r='1'/></g>"))
        self.assertIsNone(aq.sanitize_ai_svg("<g><circle cx='1' cy='1' r='2'/></g>"))  # < 3 shapes
        self.assertIsNone(aq.sanitize_ai_svg("<g><script>alert(1)</script><image href='x'/><text>Hi</text></g>"))
        dirty = (
            '<svg xmlns="http://www.w3.org/2000/svg">'
            '<script>evil()</script><text x="5" y="5">NO ENGLISH</text>'
            '<circle cx="50" cy="50" r="20" fill="url(#p)" stroke="#18181b" onclick="bad()"/>'
            '<rect x="90" y="30" width="40" height="40" fill="#2563eb" transform="translate(10, 5)"/>'
            '<line x1="10" y1="10" x2="90" y2="90" stroke="red" stroke-width="2"/>'
            '</svg>'
        )
        cleaned = aq.sanitize_ai_svg(dirty)
        self.assertIsNotNone(cleaned)
        for forbidden in ("script", "NO ENGLISH", "url(", "onclick", "<svg"):
            self.assertNotIn(forbidden, cleaned)
        self.assertIn('transform="translate(10, 5)"', cleaned)

        # Devin PR #102 #3 & #4: '||' inside {codeblock: ...} or backticks (even unbalanced `{`) stays intact
        code_qa = "¿Por qué falla {codeblock: falso || cierto}? || Porque la luna se ríe."
        self.assertEqual(
            aq.split_qa_quote(code_qa),
            ("¿Por qué falla {codeblock: falso || cierto}?", "Porque la luna se ríe."),
        )
        self.assertIsNone(aq.split_qa_quote("Solo {codeblock: falso || cierto} aquí"))
        brace_qa = "Pourquoi écrire `{` ? || Parce que le serveur aime le suspense 💀"
        self.assertEqual(
            aq.split_qa_quote(brace_qa),
            ("Pourquoi écrire `{` ?", "Parce que le serveur aime le suspense 💀"),
        )
        with tempfile.TemporaryDirectory() as tmp:
            bp = aq.render_styled_quote_svg(aq, brace_qa, "Bot (K)", "joke", Path(tmp) / "brace.svg")
            bt = bp.read_text(encoding="utf8")
            _parse_svg(bp)
            self.assertIn('<tspan class="code">{</tspan>', bt)
            self.assertNotIn("{codeblock:", bt)

        # CodeQL linear transform check: adversarial backtracking input strips bad transform fast without hanging
        cleaned_tx = aq.sanitize_ai_svg(
            '<g><circle cx="1" cy="1" r="1"/><circle cx="2" cy="2" r="1"/>'
            '<rect x="1" y="1" width="5" height="5" transform="scale(' + '\t\t)scale(' * 80 + '"/></g>'
        )
        self.assertIsNotNone(cleaned_tx)
        self.assertNotIn("transform", cleaned_tx)

        # Devin PR #102 🔴 #1: xkcd_slop failing SVG across providers falls back in-run to a text profile instead of stalling
        stall_arch = [
            ("Câu 1 💀", "B1", {"profile": "surreal_life"}),
            ("Câu 2 🔥", "B2", {"profile": "anime_game_pc"}),
            ("Hỏi? || Đáp ⚡", "B3", {"profile": "qa_antijoke"}),
        ]
        seen_profiles = []
        def fake_stall_fetch(rng=None, history=(), *, exhausted=None, profile=None, svg_out=None):
            seen_profiles.append(profile)
            if profile == "xkcd_slop":
                return (*aq.FALLBACK_QUOTES[0], False)
            return ("Câu chữ dự bị sống sót 🔥", "Bot Chữ (K)", True)
        st_trace = {}
        with patch.object(aq, "fetch_ai_quote", side_effect=fake_stall_fetch):
            cq, ca, csrc = aq.choose_quote(stall_arch, None, random.Random(0), force_new=True, profile="xkcd_slop", status_out=st_trace)
        self.assertEqual(csrc, "new")
        self.assertEqual(seen_profiles[0], "xkcd_slop")
        self.assertNotEqual(seen_profiles[1], "xkcd_slop")
        self.assertEqual(stall_arch[-1][2]["profile"], seen_profiles[1])
        self.assertTrue(st_trace["api_attempted"] and st_trace["api_ok"])

        # Devin PR #102 mid-batch failure regression: FILL_QUOTES=3 succeeding on #1 then failing on #2 MUST set last_api_ok=False
        with tempfile.TemporaryDirectory() as tmp:
            cwd = os.getcwd()
            os.chdir(tmp)
            try:
                existing_b = [(f"Câu cũ {i} 💀", f"Bot {i}", {"profile": "surreal_life"}) for i in range(40)]
                with patch.dict(os.environ, {"FILL_QUOTES": "3"}, clear=False), \
                     patch.object(aq, "load_archive", return_value=list(existing_b)), \
                     patch.object(aq, "pick_prompt_profile", return_value="surreal_life"), \
                     patch.object(aq, "fetch_ai_quote", side_effect=[
                         ("Câu mới #1 thành công 🔥", "Bếp 1", True),
                         (*aq.FALLBACK_QUOTES[0], False),
                     ]), \
                     contextlib.redirect_stdout(io.StringIO()):
                    aq.main()
                st_mid = json.loads(Path("images/ai-quote-status.json").read_text(encoding="utf8"))
                self.assertTrue(st_mid["api_attempted"])
                self.assertFalse(st_mid["last_api_ok"])
                self.assertEqual(st_mid["consecutive_api_failures"], 1)
            finally:
                os.chdir(cwd)

        # Devin PR #102 #2 & #3: rotation reserves AI comic BEFORE text cards, and 1-entry fresh comic never duplicates onto classic
        with tempfile.TemporaryDirectory() as tmp:
            cwd = os.getcwd()
            os.chdir(tmp)
            try:
                # 1-entry archive whose sole fresh item is an AI-drawn comic
                def fake_sole_comic(rng=None, history=(), *, exhausted=None, profile=None, svg_out=None):
                    if svg_out is not None:
                        svg_out["svg"] = good_ai_svg
                    return ("Con rồng mở tiệm sửa máy tính 🐉", "Họa Sĩ (K)", True)
                with patch.object(aq, "load_archive", return_value=[]), \
                     patch.object(aq, "pick_prompt_profile", return_value="xkcd_slop"), \
                     patch.object(aq, "fetch_ai_quote", side_effect=fake_sole_comic), \
                     contextlib.redirect_stdout(io.StringIO()):
                    aq.main()
                self.assertEqual(aq.card_from_svg(Path("images/ai-quote-xkcd.svg").read_bytes())[0], "Con rồng mở tiệm sửa máy tính 🐉")
                self.assertEqual(aq.card_from_svg(Path("images/ai-quote.svg").read_bytes()), aq.STYLE_FALLBACKS["classic"])
                saved_sole = json.loads(Path("images/ai-quotes.json").read_text(encoding="utf8"))
                self.assertEqual(len(saved_sole), 1)

                # Rotation with 2 comics A (shown last time) & B + text quotes: B must go to xkcd, not stolen by text cards
                rot_arch = [
                    ("Truyện A 🖍️", "Họa Sĩ A", {"profile": "xkcd_slop", "svg": good_ai_svg}),
                    ("Truyện B 🖍️", "Họa Sĩ B", {"profile": "xkcd_slop", "svg": good_ai_svg}),
                    *[(f"Câu chữ {i} 💀", f"Bot {i}", {"profile": "surreal_life"}) for i in range(60)],
                ]
                prev_a_svg = aq.render_styled_quote_svg(aq, "Truyện A 🖍️", "Họa Sĩ A", "xkcd", Path(tmp) / "prev_a.svg", ai_svg=good_ai_svg).read_bytes()
                prev_st = json.dumps({"last_api_ok": False, "consecutive_api_failures": 2}).encode()
                def fake_rot_show(path, commit=aq.OUTPUT_REF):
                    if path == "images/ai-quote-xkcd.svg":
                        return prev_a_svg
                    if path == "images/ai-quote-status.json":
                        return prev_st
                    return None
                with patch.object(aq, "_git_show", side_effect=fake_rot_show), \
                     patch.object(aq, "load_archive", return_value=list(rot_arch)), \
                     patch.object(aq, "_last_generated_utc", return_value=datetime.now(timezone.utc)), \
                     contextlib.redirect_stdout(io.StringIO()):
                    aq.main()
                xkcd_rot = Path("images/ai-quote-xkcd.svg").read_bytes()
                self.assertEqual(aq.card_from_svg(xkcd_rot)[0], "Truyện B 🖍️")
                self.assertIn('clip-path="url(#xkcd-clip)"', xkcd_rot.decode("utf8"))
                # Rotation-only run preserves previous consecutive_api_failures so status_card.py catches silent outages
                st_out = json.loads(Path("images/ai-quote-status.json").read_text(encoding="utf8"))
                self.assertFalse(st_out["api_attempted"])
                self.assertFalse(st_out["last_api_ok"])
                self.assertEqual(st_out["consecutive_api_failures"], 2)
            finally:
                os.chdir(cwd)

        # load_archive accepts lang, profile, and sanitized svg metadata dicts (dropping malicious svg)
        raw_meta = json.dumps([
            ["Câu 1 💀", "B1", {"profile": "anime_game_pc"}],
            ["Câu 2 🔥", "B2", {"lang": "Japanese", "profile": "surreal_life"}],
            ["Câu 3 🖍️", "B3", {"profile": "xkcd_slop", "svg": good_ai_svg}],
            ["Câu 4 ⚠️", "B4", {"profile": "xkcd_slop", "svg": "<script>bad</script>"}],
        ]).encode("utf8")
        with patch.object(aq, "_git_show", return_value=raw_meta):
            loaded_meta = aq.load_archive()
        self.assertEqual(loaded_meta[0][2], {"profile": "anime_game_pc"})
        self.assertEqual(loaded_meta[1][2], {"lang": "Japanese", "profile": "surreal_life"})
        self.assertIn("<circle", loaded_meta[2][2]["svg"])
        self.assertNotIn("svg", loaded_meta[3][2])

        # Devin PR #102 #1 & #2: newly generated Q&A + AI-drawn xkcd are pinned to their exact cards in main()
        with tempfile.TemporaryDirectory() as tmp:
            cwd = os.getcwd()
            os.chdir(tmp)
            try:
                old_arch = [
                    ("Câu hỏi cũ A? || Đáp án cũ A 💀", "Bot A", {"profile": "qa_antijoke"}),
                    ("Câu lạc đề gắn nhãn sai", "Bot Sai", {"profile": "qa_antijoke"}),
                    ("Câu đời thường 1 🔥", "Bot 1", {"profile": "surreal_life"}),
                    ("Câu game 2 ⚡", "Bot 2", {"profile": "anime_game_pc"}),
                    ("Câu thế giới 3 🐉", "Bot 3", {"profile": "world_chaos"}),
                    ("Câu triết lý 4 🥐", "Bot 4", {"profile": "fake_wisdom"}),
                    ("Câu pokemon 5 🔋", "Bot 5", {"profile": "pokemon_chaos"}),
                ]
                def fake_pin_fetch(rng=None, history=(), *, exhausted=None, profile=None, svg_out=None):
                    if svg_out is not None:
                        svg_out["svg"] = good_ai_svg
                        return ("Tranh AI vẽ mới tinh 🖍️", "Họa Sĩ Mới", True)
                    return ("Câu hỏi mới B? || Đáp án mới B ⚡", "Bot Mới", True)
                with patch.dict(os.environ, {"FILL_QUOTES": "2"}, clear=False), \
                     patch.object(aq, "load_archive", return_value=list(old_arch)), \
                     patch.object(aq, "pick_prompt_profile", side_effect=["qa_antijoke", "xkcd_slop"]), \
                     patch.object(aq, "fetch_ai_quote", side_effect=fake_pin_fetch), \
                     contextlib.redirect_stdout(io.StringIO()):
                    aq.main()
                joke_rec = aq.card_from_svg(Path("images/ai-quote-joke.svg").read_bytes())
                self.assertEqual(joke_rec, ("Câu hỏi mới B? || Đáp án mới B ⚡", "Bot Mới"))
                xkcd_raw = Path("images/ai-quote-xkcd.svg").read_bytes()
                self.assertEqual(aq.card_from_svg(xkcd_raw), ("Tranh AI vẽ mới tinh 🖍️", "Họa Sĩ Mới"))
                self.assertIn('clip-path="url(#xkcd-clip)"', xkcd_raw.decode("utf8"))
                classic_rec = aq.card_from_svg(Path("images/ai-quote.svg").read_bytes())
                self.assertNotIn("||", classic_rec[0])
            finally:
                os.chdir(cwd)

        # Devin PR #102 regression: 3-quote archive rotation must use an unused non-prev fallback instead of repeating B
        small3 = [("Câu A 💀", "Bot A"), ("Câu B 🔥", "Bot B"), ("Câu C ⚡", "Bot C")]
        picked3 = aq.pick_extra_quotes(
            small3, primary_quote="Câu A 💀", count=2, previous=["Câu A 💀", "Câu B 🔥"],
            styles=["editorial", "bracket"], rng=random.Random(0),
        )
        self.assertEqual(picked3[0][0], "Câu C ⚡")
        self.assertNotEqual(picked3[1][0], "Câu B 🔥")
        self.assertEqual(picked3[1], aq.STYLE_FALLBACKS["bracket"])

        # force_fallback=True gives every card its own style-matched non-English AI-down fallback
        fb_picked = aq.pick_extra_quotes(
            [], aq.STYLE_FALLBACKS["classic"][0],
            styles=[s for s, _ in aq.EXTRA_QUOTE_CARDS], force_fallback=True, rng=random.Random(1),
        )
        for (style, _), got in zip(aq.EXTRA_QUOTE_CARDS, fb_picked):
            self.assertEqual(got, aq.STYLE_FALLBACKS[style])

        # Malformed qa_antijoke (missing '||') or xkcd_slop (missing SVG) re-tags to a text profile instead of orphaning
        self.assertNotIn(aq._effective_profile([], "qa_antijoke", "Câu thường không có dấu tách", False, random.Random(0)), ("qa_antijoke", "xkcd_slop"))
        self.assertNotIn(aq._effective_profile([], "xkcd_slop", "Câu chữ không có hình vẽ", False, random.Random(0)), ("qa_antijoke", "xkcd_slop"))
        self.assertEqual(aq._effective_profile([], "qa_antijoke", "Hỏi? || Đáp!", False, random.Random(0)), "qa_antijoke")
        self.assertEqual(aq._effective_profile([], "xkcd_slop", "Có hình", True, random.Random(0)), "xkcd_slop")

        # Strict 7-profile isolation: EVERY card gets ONLY its own dedicated profile (zero cross-profile mixing!)
        typed_archive = [
            ("Tại sao chuột máy tính bỏ chạy? || Vì thấy mèo ngủ trên nguồn điện 💀", "Thánh Đùa (K)", {"profile": "qa_antijoke"}),
            ("Goku quên lưu bài tập trước khi tắt nguồn 🔥", "Chiến Binh (G)", {"profile": "anime_game_pc"}),
            ("Nồi cơm điện bỗng phát nhạc mở màn phim hoạt hình 🍚", "Đầu Bếp (C)", {"profile": "world_chaos"}),
            ("Cắm nhầm dây màn hình vào lò vi sóng 🖥️", "Kỹ Sư (Q)", {"profile": "anime_game_pc"}),
            ("Bidoof mua lại cổ phần tiệm trà sữa 🧋", "Chủ Tịch (M)", {"profile": "pokemon_chaos"}),
            ("Kẻ nào ngủ trưa năm phút sẽ tỉnh dậy vào năm sau 🦉", "Triết Gia (G)", {"profile": "fake_wisdom"}),
            ("Báo thức reo ba lần nhưng tôi tắt bằng giấc mơ 🌙", "Cú Đêm (K)", {"profile": "surreal_life"}),
            ("Tranh người que chiến đấu với máy in 🖍️", "Họa Sĩ (C)", {"profile": "xkcd_slop", "svg": good_ai_svg}),
        ]
        by_q = {c[0]: c[2]["profile"] for c in typed_archive}
        classic_q, _ = aq.pick_classic_entry(typed_archive, rng=random.Random(5))
        self.assertEqual(by_q[classic_q], "surreal_life")
        routed = aq.pick_extra_quotes(typed_archive, classic_q, rng=random.Random(5))
        routed_by_style = dict(zip((s for s, _ in aq.EXTRA_QUOTE_CARDS), routed))
        for s, (rq, _) in routed_by_style.items():
            self.assertEqual(by_q.get(rq), aq.STYLE_PROFILES[s], f"Card {s} leaked wrong profile: {rq}")
            if s == "joke":
                self.assertIn("||", rq)
            else:
                self.assertNotIn("||", rq, f"Non-joke style {s} should avoid raw Q&A '||' quote")

        # Every style renders valid light/dark XML, handles Q&A + RTL + codeblock + XSS + Tamil + 4 xkcd scenes, and round-trips
        samples = [
            *aq.FALLBACK_QUOTES[:4],
            aq.STYLE_FALLBACKS["joke"],
            aq.STYLE_FALLBACKS["xkcd"],
            ("حذفت سطراً فاندلع {codeblock: خطأ < 1 & 2} ¯\\_(ツ)_/¯ 🔥", "المبرمج (جيميني)"),
            ("لماذا هرب الحاسوب؟ || لأنه رأى قطة تنام على اللوحة الأم 🐱", "فكاهي (جيميني)"),
            (code_qa, "Devin QA (K)"),
            ("Cắm nhầm dây nguồn <script>alert(1)</script> làm máy bay cất cánh 💀", "المبرمج RTL"),
            ("நான் பீன்ஸை ஆமைச் சாம்பலாக வறுத்து சூப் முட்டி பிழை வந்தது 🦎", "அதிர்ஹரசு (கணினி)"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            for style in all_styles:
                for idx, (q, a) in enumerate(samples):
                    with self.subTest(style=style, idx=idx):
                        out = Path(tmp) / f"{style}_{idx}.svg"
                        aq.render_styled_quote_svg(aq, q, a, style, out, ai_svg=(good_ai_svg if style == "xkcd" and idx == 0 else None))
                        raw = out.read_bytes()
                        _parse_svg(out)
                        text = raw.decode("utf8")
                        self.assertIn("prefers-color-scheme: dark", text)
                        self.assertNotIn("<script>", text)
                        if style == "joke" and aq.split_qa_quote(q) is not None:
                            self.assertIn('data-part="a"', text)
                        recovered = aq.card_from_svg(raw)
                        self.assertEqual(recovered, (q, a))
            with self.assertRaises(ValueError):
                aq.render_styled_quote_svg(aq, "x", "y", "unknown-style", Path(tmp) / "bad.svg")


if __name__ == "__main__":
    unittest.main()
