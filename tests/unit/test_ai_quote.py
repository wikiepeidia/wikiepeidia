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
        self.assertIn("Code is optional", aq.SYSTEM_PROMPT)
        self.assertNotIn("Ћаскање Г П Т", aq.SYSTEM_PROMPT)
        for token in ("DOES NOT KNOW ENGLISH", "for example Chinese", "STRICTLY ONE LANGUAGE PER QUOTE", "NEVER mix multiple languages",
                      "ZERO English words", "Chinese", "Vietnamese", "Japanese", "French", "Arabic", "Russian",
                      "last-resort fallback", "git push --force", "rm -rf", "印刷()",
                      "translate or transliterate BOTH the nickname AND your real model name", "Emoji or kaomoji", "¯\\_(ツ)_/¯",
                      'Import "pytorch" could not be resolved'):
            self.assertIn(token, aq.SYSTEM_PROMPT)
        self.assertGreaterEqual(len(aq.TARGET_LANGUAGES), 50)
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
        self.assertIn("Strictly ONE language only", user_msg)
        self.assertIn("NEVER mix other languages", user_msg)
        self.assertNotIn("Ћаскање Г П Т", user_msg)
        self.assertIn("ZERO English words", user_msg)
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
                                             ("The clipboard still has my first draft.", "Clipboard")]
        ) as provider:
            self.assertEqual(aq.fetch_ai_quote(history=[old])[0], "The clipboard still has my first draft.")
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

    def test_rotation_mostly_reuses_and_sometimes_asks_for_new(self):
        archive = [(f"Archived joke number {n}.", f"Bot {n} (GPT OSS 120B)") for n in range(30)]
        with patch.object(aq, "fetch_ai_quote", return_value=("Fresh joke.", "Fresh (Kimi K3)", True)) as fetch:
            sources = [aq.choose_quote(list(archive), archive[0][0], random.Random(seed))[2] for seed in range(2000)]
        self.assertEqual(set(sources), {"new", "rotated"})
        self.assertAlmostEqual(sources.count("new") / len(sources), aq.NEW_QUOTE_CHANCE, delta=0.03)
        self.assertEqual(fetch.call_count, sources.count("new"))  # API calls only for new quotes
        # A rotation never re-shows the card that's up right now
        with patch.object(aq, "fetch_ai_quote") as fetch:
            for seed in range(300):
                rng = random.Random(seed)
                rng.random = lambda: 0.99  # always rotate
                self.assertNotEqual(aq.choose_quote(list(archive), archive[5][0], rng)[0], archive[5][0])
            fetch.assert_not_called()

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

    def test_rotation_prioritizes_non_english_archived_quotes(self):
        self.assertFalse(aq._is_non_english("I set DEBUG=1 and broke prod 💀"))
        self.assertFalse(aq._is_non_english("Error {codeblock: 印刷()} in plain English"))
        self.assertTrue(aq._is_non_english("Xóa nhầm nhánh main rồi 💀"))
        self.assertTrue(aq._is_non_english("删库跑路了 {codeblock: 打印('再见')}"))
        self.assertTrue(aq._is_non_english("J'ai cassé la prod avec {codeblock: rm -rf}"))
        self.assertTrue(aq._is_non_english("Удалил продакшен случайно"))
        self.assertTrue(aq._is_non_english("حذفت قاعدة البيانات بالغلط"))

        archive = [(f"Plain English archived joke {n}.", f"Bot {n}") for n in range(30)] + [
            ("Xóa nhầm prod lúc 3 giờ sáng 💀", "Thánh Xóa (千问 3.8)"),
            ("本番環境で {codeblock: 印刷('助けて')} を実行した", "猫エンジニア (クウェン)"),
        ]
        picked_non_en = 0
        for seed in range(500):
            rng = random.Random(seed)
            orig_random = rng.random
            first = [True]
            def no_api():
                if first[0]:
                    first[0] = False
                    return 0.99  # always rotate
                return orig_random()
            rng.random = no_api
            quote, _, src = aq.choose_quote(list(archive), None, rng)
            self.assertEqual(src, "rotated")
            if aq._is_non_english(quote):
                picked_non_en += 1
        self.assertAlmostEqual(picked_non_en / 500, aq.NON_ENGLISH_ROTATE_CHANCE, delta=0.05)

    def test_legacy_polyglot_mix_quotes_deprioritized_while_localized_code_only_prioritized(self):
        mix2 = ("混搭乱码", "Mix2", {"lang": "a chaotic hilarious mix of 2 non-English languages (e.g. Vietnamese + Chinese)"})
        mix4 = ("Я переключил 推送_强制", "Mix4", {"lang": "a chaotic unhinged polyglot mix of 4+ non-English languages"})
        untagged_fr_ar = (
            "J'ai mis {codeblock: git push --force} dans le .bashrc à 3h du matin؛ le serveur a répondu « لا أستطيع العفو عنك » 💀",
            "الهرطوقي الفرنسي (Claude 3.5)",
        )
        clean = ("本番環境で {codeblock: 印刷('助けて')} を実行した", "猫エンジニア (クウェン)", {"lang": "Japanese (日本語)"})
        code_only_jp = ("{codeblock: 実行時例外：本番環境は有給休暇中です}", "消去係 (クウェン)", {"lang": "Japanese (日本語)"})
        self.assertFalse(aq._card_is_non_english(mix2))
        self.assertFalse(aq._card_is_non_english(mix4))
        self.assertFalse(aq._card_is_non_english(untagged_fr_ar))
        self.assertTrue(aq._is_polyglot_mix(untagged_fr_ar))
        self.assertTrue(aq._card_is_non_english(clean))
        # Devin Review regression: localized code-only Japanese quote must NOT be flagged as polyglot mix
        self.assertFalse(aq._is_polyglot_mix(code_only_jp))
        self.assertTrue(aq._card_is_non_english(code_only_jp))
        archive = [mix2, mix4, untagged_fr_ar, clean, code_only_jp] + [(f"English joke {i}.", f"Bot {i}") for i in range(15)]
        # Non-English priority rotation (90% path) picks only clean single-language non-English cards (never legacy mixes)
        for seed in range(50):
            rng = random.Random(seed)
            rolls = iter([0.99, 0.10])  # skip new-quote API, take non-English priority branch
            rng.random = lambda r=rolls: next(r)
            picked_q, _, src = aq.choose_quote(list(archive), None, rng)
            self.assertEqual(src, "rotated")
            self.assertIn(picked_q, (clean[0], code_only_jp[0]))

    def test_mixed_language_or_unlocalized_byline_fails_over_to_next_provider(self):
        # Devin Review regression: mixed-language prose, untranslated codeblock, or unlocalized English byline
        # for a non-Latin target triggers provider failover instead of being accepted & tagged as the target language.
        mixed_jp_fr = ("本番を消した。 Le serveur a pris sa retraite.", "猫エンジニア (クウェン)")
        unlocalized_author = ("本番環境を全部消して拍手喝采された 💀", "Chaos Bot (GPT OSS 120B)")
        clean_jp = ("本番環境で {codeblock: ギット・プッシュ --強制} を実行した 💀", "猫エンジニア (クウェン)")
        meta = {}
        with patch.dict(os.environ, {"GROQ_API_KEY": "test"}, clear=True), \
             patch.object(aq, "pick_target_language", return_value="Japanese (日本語)"), \
             patch.object(aq, "call_provider", side_effect=[mixed_jp_fr, unlocalized_author, clean_jp]) as provider, \
             contextlib.redirect_stdout(io.StringIO()):
            quote, author, from_api = aq.fetch_ai_quote(meta=meta)
        self.assertTrue(from_api)
        self.assertEqual((quote, author), clean_jp)
        self.assertEqual(meta.get("lang"), "Japanese (日本語)")
        self.assertEqual(provider.call_count, 3)

        # Pure English fallback (even with a shrug kaomoji!) remains allowed without setting a fake lang tag
        en_meta = {}
        shrug_en = "I deleted prod and the server applauded ¯\\_(ツ)_/¯"
        with patch.dict(os.environ, {"GROQ_API_KEY": "test"}, clear=True), \
             patch.object(aq, "pick_target_language", return_value="Japanese (日本語)"), \
             patch.object(aq, "call_provider", return_value=(shrug_en, "Fallback Bot (GPT OSS)")):
            quote, _, from_api = aq.fetch_ai_quote(meta=en_meta)
        self.assertTrue(from_api)
        self.assertEqual(quote, shrug_en)
        self.assertNotIn("lang", en_meta)

        # Attached kaomoji without space, real parenthesized Japanese/Greek words, underscore identifiers,
        # localized code-only jokes, ASCII English code-only snippets, and Latin+CJK / Latin+English mixes
        self.assertEqual(aq._validate_single_language("本番環境を消した¯\\_(ツ)_/¯", "猫 (クウェン)", "Japanese (日本語)"), "ok")
        self.assertEqual(aq._validate_single_language("{codeblock: 実行時例外：本番環境は有給休暇中です}", "消去係 (クウェン)", "Japanese (日本語)"), "ok")
        self.assertTrue(aq._has_verified_non_english_evidence("{codeblock: 実行時例外：本番環境は有給休暇中です}"))
        self.assertEqual(aq._validate_single_language("本番で {codeblock: snake_case_error} が起きた", "猫 (クウェン)", "Japanese (日本語)"), "reject")
        # Devin Review regressions:
        # 1. Kaomoji filter recognizes standalone `(ツ)` without hiding real words containing ツ, ω, °, っ, or づ
        self.assertEqual(aq._validate_single_language("J’ai supprimé la sauvegarde. Elle a porté plainte (ツ)", "Effaceur (Clôde)", "French (Français)"), "ok")
        self.assertEqual(aq._validate_single_language("昨日(ツイッター)を消した", "猫 (クウェン)", "Japanese (日本語)"), "ok")
        self.assertIn("ツイッター", aq._strip_kaomoji("昨日(ツイッター)を消した"))
        self.assertIn("ωμέγα", aq._strip_kaomoji("Ελληνικά (ωμέγα)"))
        self.assertIn("20°C", aq._strip_kaomoji("Temp (20°C)"))
        # 2. Pure ASCII code-only shell commands (`vi /etc/php.ini`, `vi /etc/hosts`, `sed ...`, `el.click()`) stay English fallback,
        #    while multi-word localized ASCII errors keep their tag ONLY for the matching language (never a wrong target language!)
        for raw_cmd in ("{codeblock: vi /etc/hosts}", "{codeblock: vi /etc/php.ini}", "{codeblock: el.click()}",
                        "{codeblock: sed 's/healthy/haunted/g' deployment.yaml}"):
            self.assertFalse(aq._has_verified_non_english_evidence(raw_cmd), raw_cmd)
            for lang in ("French (Français)", "Indonesian (Bahasa Indonesia)", "Swedish (Svenska)", "Spanish (Español)"):
                self.assertEqual(aq._validate_single_language(raw_cmd, "Bot (GPT)", lang), "english_fallback", (raw_cmd, lang))
        id_err = "{codeblock: berkas tidak dapat dibuka: berkas sudah menikah}"
        self.assertTrue(aq._has_verified_non_english_evidence(id_err, "Indonesian (Bahasa Indonesia)"))
        self.assertFalse(aq._has_verified_non_english_evidence(id_err, "French (Français)"))
        self.assertEqual(aq._validate_single_language(id_err, "Hantu (Kwen)", "Indonesian (Bahasa Indonesia)"), "ok")
        self.assertEqual(aq._validate_single_language("{codeblock: Pelayan tidak bisa.}", "Hantu (Kwen)", "Indonesian (Bahasa Indonesia)"), "ok")
        self.assertEqual(aq._validate_single_language("Mi computadora exige vacaciones.", "Bot (Kwen)", "Spanish (Español)"), "ok")
        self.assertEqual(aq._validate_single_language("Bare metal crashed.", "Bot (GPT)", "Danish (Dansk)"), "english_fallback")
        self.assertEqual(aq._validate_single_language("Bare metal crashed.", "Bot (GPT)", "Japanese (日本語)"), "english_fallback")
        self.assertEqual(aq._validate_single_language(id_err, "Hantu (Kwen)", "French (Français)"), "reject")
        self.assertEqual(aq._validate_single_language("Pelayan terus tidur selepas saya beri arahan bangun.", "Bot (Kwen)", "French (Français)"), "reject")
        self.assertEqual(aq._validate_single_language("{codeblock: berkas tidak dapat dibuka because they never checked their logs}", "Hantu (Kwen)", "Indonesian (Bahasa Indonesia)"), "reject")
        # 3. Native cognates (Danish `and`, Dutch `been`) pass cleanly while real mixed Latin+CJK / French+English prose rejects
        self.assertEqual(aq._validate_single_language("Jeg slettede en and fra databasen; så slettede en and mig.", "Andebot (Kwen)", "Danish (Dansk)"), "ok")
        self.assertEqual(aq._validate_single_language("Ik brak mijn been tijdens een deploy; het andere been viel ook uit.", "Bot (Kwen)", "Dutch (Nederlands)"), "ok")
        self.assertEqual(aq._validate_single_language("J'ai cassé prod 删库 💀", "Robot (Claude)", "French (Français)"), "reject")
        self.assertEqual(aq._validate_single_language("J'ai cassé the server because they never checked their logs 💀", "Robot (Claude)", "French (Français)"), "reject")

    def test_ascii_only_non_english_languages_keep_rotation_priority_via_lang_tag(self):
        # Devin Review regression: ASCII-only Malay/Swahili/Dutch quotes require positive non-English evidence
        # before receiving a language tag; low-stopword English fallbacks and uncertain ASCII text stay untagged.
        malay = "Pelayan terus tidur selepas saya beri arahan bangun."
        swahili = "Nilifuta hifadhidata ya uzalishaji na seva ikalala."
        low_stopword_en = "I set a global MAX_WORKERS; pods keep spawning themselves and broke."
        uncertain_en = "Shipped broken code, server died."
        self.assertTrue(aq._has_verified_non_english_evidence(malay))
        self.assertTrue(aq._has_verified_non_english_evidence(swahili))
        self.assertFalse(aq._has_verified_non_english_evidence(low_stopword_en))
        self.assertFalse(aq._has_verified_non_english_evidence(uncertain_en))

        archive = []
        with patch.dict(os.environ, {"GROQ_API_KEY": "test"}, clear=True), \
                patch.object(aq, "pick_target_language", return_value="Malay (Bahasa Melayu)"), \
                patch.object(aq, "call_provider", return_value=(malay, "Tukang Kod (Q3)")):
            aq.choose_quote(archive, None, random.Random(0))
        self.assertEqual(archive[-1], (malay, "Tukang Kod (Q3)", {"lang": "Malay (Bahasa Melayu)"}))
        self.assertTrue(aq._card_is_non_english(archive[-1]))

        # Low-stopword English fallback and uncertain ASCII text stay untagged even when Malay was requested
        for fallback_quote in (low_stopword_en, uncertain_en):
            with patch.dict(os.environ, {"GROQ_API_KEY": "test"}, clear=True), \
                    patch.object(aq, "pick_target_language", return_value="Malay (Bahasa Melayu)"), \
                    patch.object(aq, "call_provider", return_value=(fallback_quote, "Fallback Bot (Q3)")):
                aq.choose_quote(archive, None, random.Random(0))
            self.assertEqual(archive[-1], (fallback_quote, "Fallback Bot (Q3)"))
            self.assertFalse(aq._card_is_non_english(archive[-1]))

        # load_archive preserves optional 3rd metadata dict alongside legacy 2-tuples
        raw_saved = json.dumps([[malay, "Tukang Kod (Q3)", {"lang": "Malay (Bahasa Melayu)"}], [low_stopword_en, "Bot"]]).encode("utf8")
        with patch.object(aq, "_git_show", return_value=raw_saved):
            loaded = aq.load_archive()
        self.assertEqual(loaded, [(malay, "Tukang Kod (Q3)", {"lang": "Malay (Bahasa Melayu)"}), (low_stopword_en, "Bot")])

        # Rotation prioritizes the tagged ASCII-only Malay quote equally with Japanese over English legacy quotes
        rot_archive = [(f"Plain English archived joke {n}.", f"Bot {n}") for n in range(30)] + [
            (malay, "Tukang Kod (Q3)", {"lang": "Malay (Bahasa Melayu)"}),
            (swahili, "Mhandisi (Q3)", {"lang": "Swahili (Kiswahili)"}),
        ]
        picked_non_en = 0
        for seed in range(400):
            rng = random.Random(seed)
            orig_random = rng.random
            first = [True]
            def no_api():
                if first[0]:
                    first[0] = False
                    return 0.99
                return orig_random()
            rng.random = no_api
            quote, _, src = aq.choose_quote(list(rot_archive), None, rng)
            self.assertEqual(src, "rotated")
            if quote in (malay, swahili):
                picked_non_en += 1
        self.assertAlmostEqual(picked_non_en / 400, aq.NON_ENGLISH_ROTATE_CHANCE, delta=0.05)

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
            finally:
                os.chdir(cwd)


if __name__ == "__main__":
    unittest.main()
