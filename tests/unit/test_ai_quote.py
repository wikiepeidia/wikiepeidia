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
        self.assertIn("Code is completely optional", aq.SYSTEM_PROMPT)
        self.assertNotIn("Ћаскање Г П Т", aq.SYSTEM_PROMPT)
        for token in ("ultra-surrealist shitpost", "Pokémon", "hardware", "last-resort fallback",
                      "Emoji or kaomoji", "¯\\_(ツ)_/¯", "localize or transliterate BOTH"):
            self.assertIn(token, aq.SYSTEM_PROMPT)
        self.assertGreaterEqual(len(aq.TARGET_LANGUAGES), 50)
        self.assertGreaterEqual(len(aq.CHAOS_THEMES), 8)
        self.assertTrue(all("polyglot" not in lang.lower() and "mix of" not in lang.lower() for lang in aq.TARGET_LANGUAGES))
        self.assertTrue(all("English (" not in lang for lang in aq.TARGET_LANGUAGES))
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
        self.assertIn("Target language:", user_msg)
        self.assertIn("Chaos theme:", user_msg)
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
        self.assertGreaterEqual(captured["body"]["max_tokens"], 4096)

    def test_wrong_json_triggers_immediate_failover_then_fallback(self):
        """Wrong JSON from first provider fails over ASAP; if all return wrong JSON -> from_api=False."""
        class _NoShuffleRng(random.Random):
            def shuffle(self, x):
                x.sort(key=lambda item: item[0])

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
            quote, author, from_api = aq.fetch_ai_quote(rng=_NoShuffleRng(0))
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

        class _NoShuffleRng(random.Random):
            def shuffle(self, x):
                x.sort(key=lambda item: item[0])

        buf = io.StringIO()
        with patch.dict(os.environ, {"GROK_API_KEY": secret1, "OPENROUTER_API_KEY": secret2}), \
             patch.object(aq, "urlopen", side_effect=[err401, ok_openrouter]), \
             contextlib.redirect_stdout(buf):
            quote, author, from_api = aq.fetch_ai_quote(rng=_NoShuffleRng(0))

        self.assertTrue(from_api)
        self.assertEqual((quote, author), ("Failover saved my README.", "Qwen 3 Coder"))
        self.assertIn("HTTP 401", buf.getvalue())
        self.assertNotIn(secret1, buf.getvalue())
        self.assertNotIn(secret2, buf.getvalue())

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

    def test_english_api_reply_fails_over_to_non_english_candidate(self):
        with patch.dict(os.environ, {"GROQ_API_KEY": "test"}, clear=True), patch.object(
            aq, "call_provider", side_effect=[
                ("I set the config flag to true in production and now the server cries.", "Old Bot (GPT)"),
                ("ピカチュウがサーバーの電源を引っこ抜いた ⚡", "雷猫 (クウェン)"),
            ]
        ) as provider, contextlib.redirect_stdout(io.StringIO()):
            q, a, from_api = aq.fetch_ai_quote()
        self.assertTrue(from_api)
        self.assertEqual((q, a), ("ピカチュウがサーバーの電源を引っこ抜いた ⚡", "雷猫 (クウェン)"))
        self.assertEqual(provider.call_count, 2)
        # If every candidate replies in English, keep the first English reply as last-resort fallback
        with patch.dict(os.environ, {"GROQ_API_KEY": "test"}, clear=True), \
             patch.object(aq, "GROQ_AVAILABLE", ["openai/gpt-oss-20b"]), \
             patch.object(aq, "call_provider", return_value=(
                 "I set the config flag to true in production and now the server cries.", "Old Bot (GPT)"
             )), contextlib.redirect_stdout(io.StringIO()):
            q, a, from_api = aq.fetch_ai_quote()
        self.assertTrue(from_api)
        self.assertEqual(a, "Old Bot (GPT)")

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
        # Smart adaptive API budget: fills archive quickly (100% < 20, 70% < 50), then tapers as archive grows
        self.assertEqual(aq.api_generate_chance(0), 1.0)
        self.assertEqual(aq.api_generate_chance(19), 1.0)
        self.assertEqual(aq.api_generate_chance(20), 0.70)
        self.assertEqual(aq.api_generate_chance(50), 0.45)
        self.assertEqual(aq.api_generate_chance(90), 0.25)
        self.assertEqual(aq.api_generate_chance(200), aq.API_BUDGET_FLOOR)
        self.assertLess(aq.api_generate_chance(200), aq.api_generate_chance(30))

        archive = [(f"Archived joke number {n}.", f"Bot {n} (GPT OSS 120B)") for n in range(30)]
        with patch.object(aq, "fetch_ai_quote", return_value=("Fresh joke.", "Fresh (Kimi K3)", True)) as fetch:
            sources = [aq.choose_quote(list(archive), archive[0][0], random.Random(seed))[2] for seed in range(2000)]
        self.assertEqual(set(sources), {"new", "rotated"})
        self.assertAlmostEqual(sources.count("new") / len(sources), aq.api_generate_chance(len(archive)), delta=0.03)
        self.assertEqual(fetch.call_count, sources.count("new"))  # API calls only when budget decides to generate
        # FORCE_NEW_QUOTE=1 overrides smart budgeting on manual dispatch
        with patch.dict(os.environ, {"FORCE_NEW_QUOTE": "1"}), \
             patch.object(aq, "fetch_ai_quote", return_value=("Forced fresh.", "Forced (K3)", True)) as fetch:
            rng = random.Random(0)
            rng.random = lambda: 0.99
            self.assertEqual(aq.choose_quote(list(archive), archive[0][0], rng), ("Forced fresh.", "Forced (K3)", "new"))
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

        # load_archive purges legacy English entries, keeps non-English 2/3-tuples, and enforces MAX_ARCHIVE FIFO cap
        raw_saved = json.dumps([
            ["I set a global MAX_WORKERS; pods keep spawning themselves, memory dies.", "Old EN"],
            ["In production, bugs are just features that got lost on the way to the coffee machine.", "Old EN 2"],
            ["本番環境で 印刷('助けて') を実行した", "猫 (クウェン)", {"lang": "Japanese (日本語)"}],
            ["J'ai cassé le serveur avec {codeblock: git push --force}", "Canard (Claude)"],
            ["Pila monstrosa falsa in furnum proiecta est; Magikarp exiit clamans 💀", "Magikarp (Gemini)"],
        ]).encode("utf8")
        with patch.object(aq, "_git_show", return_value=raw_saved):
            loaded = aq.load_archive()
        self.assertEqual(loaded, [
            ("本番環境で 印刷('助けて') を実行した", "猫 (クウェン)", {"lang": "Japanese (日本語)"}),
            ("J'ai cassé le serveur avec {codeblock: git push --force}", "Canard (Claude)"),
            ("Pila monstrosa falsa in furnum proiecta est; Magikarp exiit clamans 💀", "Magikarp (Gemini)"),
        ])
        oversized = [(f"Câu đùa tiếng Việt số {i} 💀", f"Bot {i}") for i in range(aq.MAX_ARCHIVE + 25)]
        pruned = aq.prune_archive(oversized)
        self.assertEqual(len(pruned), aq.MAX_ARCHIVE)
        self.assertEqual(pruned[0][0], f"Câu đùa tiếng Việt số 25 💀")
        self.assertEqual(pruned[-1][0], f"Câu đùa tiếng Việt số {aq.MAX_ARCHIVE + 24} 💀")

    def test_pokemon_seed_quotes_render_and_join_the_rotation_pool(self):
        self.assertGreaterEqual(len(aq.SEED_QUOTES), 30)
        self.assertEqual(len({aq.comparable_quote(q) for q, _ in aq.SEED_QUOTES}), len(aq.SEED_QUOTES))
        with tempfile.TemporaryDirectory() as tmp:
            for n, (quote, author) in enumerate(aq.SEED_QUOTES):
                self.assertFalse(aq.is_english_quote(quote), f"Seed quote must not be English: {quote!r}")
                self.assertLessEqual(len(quote), 260)
                self.assertLessEqual(len(author), 100)
                self.assertRegex(author, r"\(.+\)$")
                path = aq.render_quote_svg(quote, author, Path(tmp) / f"{n}.svg")
                self.assertEqual(aq.card_from_svg(path.read_bytes()), (quote, author))
        archive = [("Archived only joke.", "Bot (GPT OSS 120B)")]
        seen = set()
        for seed in range(300):
            rng = random.Random(seed)
            rng.random = lambda: 0.99  # always rotate
            quote, _, src = aq.choose_quote(list(archive), archive[0][0], rng, seeds=aq.SEED_QUOTES)
            self.assertEqual(src, "rotated")
            self.assertNotEqual(quote, archive[0][0])
            seen.add(quote)
        self.assertGreater(len(seen), 25)  # seeds mix into rotation without being archived
        self.assertEqual(len(archive), 1)
        # Empty archive + API down still falls back (publish=false), seeds never mask an outage
        with patch.object(aq, "fetch_ai_quote", return_value=(*aq.FALLBACK_QUOTES[0], False)):
            self.assertEqual(aq.choose_quote([], None, random.Random(0), seeds=aq.SEED_QUOTES)[2], "fallback")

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

    def test_prompt_shows_last_24_but_repeats_are_checked_against_all(self):
        history = [f"Old joke {n} about a very specific bug." for n in range(100)]
        with patch.dict(os.environ, {"GROQ_API_KEY": "test"}, clear=True), patch.object(
            aq, "call_provider", side_effect=[("Old joke 3 about a very specific bug!", "Copycat (X)"),
                                             ("A brand new idea.", "Original (Y)")]
        ) as provider:
            self.assertEqual(aq.fetch_ai_quote(history=history)[0], "A brand new idea.")
        self.assertEqual(provider.call_args_list[0].args[5], history[-24:])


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
                svg_text = svg_path.read_text(encoding="utf8")
                self.assertIn("404 Sleep Not Found", svg_text)
                self.assertIn("- I am an AI - GPT OSS 120B", svg_text)
                self.assertEqual(gh_out.read_text(encoding="utf8").split(), ["from_api=true", "publish=true"])
                self.assertEqual(json.loads(Path("images/ai-quotes.json").read_text(encoding="utf8")),
                                 [["404 Sleep Not Found", "I am an AI - GPT OSS 120B"]])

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
                self.assertIn("Món mì Bidoof số 3", svg_path.read_text(encoding="utf8"))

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


if __name__ == "__main__":
    unittest.main()
