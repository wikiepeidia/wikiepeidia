"""Stress / fuzz tests for .github/scripts/ai_quote.py (no network, no git: everything is mocked).

Tests named test_bug_* fail on purpose: each pins a real bug found while stress-testing.
"""

import contextlib
import http.client
import io
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import time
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
from tools import schedule_gate as sg

NS = aq.SVG_NS

# Outlier fragments the fuzzers mix together (no lone surrogates / U+FFFE / U+FFFF: those are pinned as bugs).
FRAGMENTS = [
    "deploy", "prod", "W" * 70, "x" * 500, "  ", "\n", "\t", "<script>", "&amp;", "]]>", '"', "'", "{}", "{0}",
    "{codeblock: rm -rf /}", "{codeblock: () => { return {a: 1}; }}", "`git push -f`", "{codeblock: unclosed",
    "💀", "🔥🚀", "👨‍💻", "👍🏽", "🇻🇳", "删库跑路专家", "日本語テスト", "한국어", "مرحبا بالعالم", "כתבתי קוד",
    "كَتَبْتُ", "​", "‍", "é", "(╯°□°)╯︵ ┻━┻", "¯\\_(ツ)_/¯", "\x00\x07\x1b", "\x7f", "—", "…",
]


def _fuzz_text(rng, max_parts=40):
    return " ".join(rng.choice(FRAGMENTS) for _ in range(rng.randint(0, max_parts)))


def _render(quote, author, tmp, name="card.svg"):
    path = aq.render_quote_svg(quote, author, Path(tmp) / name)
    raw = path.read_bytes()
    return raw, ET.fromstring(raw)


def _chat(content, **extra):
    return {"model": "m/x", "choices": [{"message": {"content": content}, **extra}]}


class _FakeResponse(io.BytesIO):
    def __init__(self, payload=None, raw=None):
        super().__init__(raw if raw is not None else json.dumps(payload).encode("utf8"))

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None


class TestRenderStress(unittest.TestCase):
    def test_fuzzed_outlier_quotes_always_give_valid_bounded_svg(self):
        rng = random.Random(1234)
        with tempfile.TemporaryDirectory() as tmp:
            for i in range(250):
                quote, author = _fuzz_text(rng), _fuzz_text(rng, 8)
                with self.subTest(i=i, quote=quote[:80]):
                    _, root = _render(quote, author, tmp)
                    width, height = int(root.get("width")), int(root.get("height"))
                    self.assertEqual(width, 640)
                    self.assertLessEqual(height, 400)  # 260 codepoints can't need more than ~12 lines
                    self.assertIn(" — ", root.findtext(f"{NS}title"))
                    texts = list(root.iter(f"{NS}text"))
                    self.assertGreaterEqual(len(texts), 2)
                    for text in texts:
                        self.assertLess(int(text.get("y")), height)
                        self.assertIn(int(text.get("x")), (26, 614))
                    self.assertIn("author", texts[-1].get("class"))

    def test_wrapped_lines_stay_within_66_columns(self):
        rng = random.Random(99)
        for i in range(300):
            quote = aq._safe_slice(aq._strip_quotes(_fuzz_text(rng)), 260)
            for line in aq._wrap_segments(aq.tokenize_quote(quote), 66):
                cols = sum(aq._display_width(part) for _, part in line)
                with self.subTest(i=i, line=line):
                    # A line only exceeds 66 columns when it is one unsplittable grapheme chunk.
                    if cols > 66:
                        self.assertEqual(len(line), 1)
                        self.assertEqual(len(aq._graphemes(line[0][1])), 1)

    def test_wrap_never_loses_duplicates_or_reorders_content(self):
        rng = random.Random(7)
        for i in range(400):
            segments = aq.tokenize_quote(_fuzz_text(rng))
            lines = aq._wrap_segments(segments, rng.choice((10, 33, 66)))
            for flag in (True, False):
                want = "".join(re.sub(r"\s", "", v) for c, v in segments if c is flag)
                got = "".join(re.sub(r"\s", "", v) for line in lines for c, v in line if c is flag)
                with self.subTest(i=i, code=flag):
                    self.assertEqual(got, want)

    def test_empty_whitespace_and_huge_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            for quote, author in [("", ""), ("   \n\t ", " \t"), ("x" * 5000, "y" * 5000), ("​", "‍")]:
                with self.subTest(quote=quote[:10]):
                    raw, root = _render(quote, author, tmp)
                    title = root.findtext(f"{NS}title")
                    if not quote.strip():
                        self.assertTrue(title.startswith(aq.FALLBACK_QUOTES[0][0][:20]))
                    if not author.strip():
                        self.assertTrue(title.endswith(aq.FALLBACK_QUOTES[0][1]))
                    self.assertLessEqual(len(title), 260 + 3 + 100)

    def test_markup_and_format_braces_are_inert(self):
        with tempfile.TemporaryDirectory() as tmp:
            quote = 'A ]]> & <b>bold</b> "q" \'s\' {0} {name} %s {codeblock: <![CDATA[x]]>}'
            raw, root = _render(quote, "<i>&amp;</i> {author} (M)", tmp)
            self.assertNotIn(b"<b>", raw)
            self.assertNotIn(b"<![CDATA[", raw)
            self.assertEqual(aq.card_from_svg(raw), (quote, "<i>&amp;</i> {author} (M)"))

    def test_bug_nonchar_fffe_ffff_makes_invalid_svg(self):
        # U+FFFE/U+FFFF are illegal in XML 1.0; _XML_ILLEGAL should strip them so the card still parses.
        with tempfile.TemporaryDirectory() as tmp:
            for ch in ("￾", "￿"):
                with self.subTest(char=hex(ord(ch))):
                    _render(f"Parser ate {ch} the BOM", "Bom (M)", tmp)

    def test_bug_lone_surrogate_crashes_render(self):
        # A half emoji escape from the API ("\ud83d") must be dropped, not crash the UTF-8 write.
        parsed = aq.parse_quote_payload('{"quote": "it broke \\ud83d here", "author": "Half (M)"}')
        with tempfile.TemporaryDirectory() as tmp:
            _render(*parsed, tmp)


class TestCardRoundTrip(unittest.TestCase):
    CJK = "我把生产环境的日志级别改成了调试模式结果磁盘满了老板以为服务器在写小说还问我结局是什么"

    def test_fuzzed_round_trip_keeps_quote_identity(self):
        rng = random.Random(5)
        words = ["deploy", "prod", "💀", "{codeblock: npm i}", "`ls`", "مرحبا", "日本", "—", "&", "<x>"]
        with tempfile.TemporaryDirectory() as tmp:
            for i in range(150):
                quote = " ".join(rng.choice(words) for _ in range(rng.randint(1, 30)))
                raw, _ = _render(quote, "Bot (M)", tmp)
                with self.subTest(i=i, quote=quote):
                    recovered = aq.card_from_svg(raw)
                    self.assertEqual(aq.comparable_quote(recovered[0]),
                                     aq.comparable_quote(aq._safe_slice(aq._strip_quotes(quote), 260)))
                    self.assertEqual(recovered[1], "Bot (M)")

    def test_bug_wrapped_card_round_trip_inserts_space(self):
        # Splitting an over-long token across lines must not add a space when the card is read back.
        long_code = "Pasted {codeblock: " + "x" * 100 + "} into prod"
        with tempfile.TemporaryDirectory() as tmp:
            for quote in (self.CJK, long_code):
                with self.subTest(quote=quote[:20]):
                    raw, _ = _render(quote, "Bot (M)", tmp)
                    self.assertEqual(aq.comparable_quote(aq.card_from_svg(raw)[0]), aq.comparable_quote(quote))

    def test_split_words_rejoin_exactly_but_word_boundaries_still_count(self):
        # A card marks lines that carry on a split word or code span, so reading it back restores the exact quote;
        # comparison keys keep spaces, so "a part" and "apart" stay different quotes (Codex, PR #19)
        long_code = "Pasted {codeblock: " + "x" * 100 + "} into prod"
        with tempfile.TemporaryDirectory() as tmp:
            for quote in (self.CJK, long_code, "Supercalifragilistic" * 5 + " is a word"):
                with self.subTest(quote=quote[:20]):
                    raw, _ = _render(quote, "Bot (M)", tmp)
                    self.assertIn(b'data-join="1"', raw)
                    self.assertEqual(aq.card_from_svg(raw)[0], quote)
        self.assertNotEqual(aq.comparable_quote("Deploying a part of prod"), aq.comparable_quote("Deploying apart of prod"))

    def test_bug_rotation_reshows_current_long_cjk_card(self):
        # choose_quote must never re-show the card that's up now, even for unspaced CJK quotes > 33 chars.
        archive = [(self.CJK, "删库 (千问)"), ("Another joke entirely.", "Other (M)")]
        with tempfile.TemporaryDirectory() as tmp:
            raw, _ = _render(*archive[0], tmp)
        current = aq.card_from_svg(raw)[0]
        with patch.object(aq, "fetch_ai_quote") as fetch, patch.object(aq, "MIN_ARCHIVE", 0):
            picks = set()
            for seed in range(40):
                rng = random.Random(seed)
                rng.random = lambda: 0.99  # always rotate
                picks.add(aq.choose_quote(list(archive), current, rng)[0])
            fetch.assert_not_called()
        self.assertEqual(picks, {"Another joke entirely."})

    def test_bug_author_em_dash_lost_on_card_round_trip(self):
        # The title is "<quote> — <author>"; an author containing " — " must survive the archive rebuild.
        with tempfile.TemporaryDirectory() as tmp:
            raw, _ = _render("Hotfix at 3AM.", "Night Shift — The Hotfix (GPT OSS 120B)", tmp)
        self.assertEqual(aq.card_from_svg(raw), ("Hotfix at 3AM.", "Night Shift — The Hotfix (GPT OSS 120B)"))


class TestArchive(unittest.TestCase):
    def _load(self, saved, commits=(), cards=None):
        cards = cards or {}

        def fake_show(path, commit=aq.OUTPUT_REF):
            return saved if path == aq.ARCHIVE_PATH.as_posix() else cards.get(commit)

        log = subprocess.CompletedProcess([], 0, stdout="\n".join(commits).encode("ascii"), stderr=b"")
        with patch.object(aq, "_git_show", side_effect=fake_show), \
             patch.object(aq.subprocess, "run", return_value=log), contextlib.redirect_stdout(io.StringIO()) as out:
            return aq.load_archive(), out.getvalue()

    def test_missing_empty_corrupt_and_huge_archives(self):
        self.assertEqual(self._load(None), ([], ""))
        self.assertEqual(self._load(b""), ([], ""))
        self.assertEqual(self._load(b"[]"), ([], ""))
        for bad in (b"{not json", b"\xff\xfe\x00garbage", b"null", b"42", b'[["q", "a", "extra"]]', b'[["only"]]'):
            with self.subTest(bad=bad):
                archive, out = self._load(bad)
                self.assertEqual(archive, [])
                self.assertIn("unreadable", out)
        dupes = json.dumps([["Same.", "A (M)"], ["Same.", "A (M)"]]).encode()
        self.assertEqual(len(self._load(dupes)[0]), 2)  # file is trusted as-is
        huge = json.dumps([[f"Joke {n} 💀 " + "x" * 200, f"Bot {n} (M)"] for n in range(20000)], ensure_ascii=False)
        start = time.perf_counter()
        archive, _ = self._load(huge.encode("utf8"))
        self.assertEqual(len(archive), aq.MAX_ARCHIVE)
        self.assertTrue(archive[0][0].startswith(f"Joke {20000 - aq.MAX_ARCHIVE} "))
        self.assertTrue(archive[-1][0].startswith("Joke 19999 "))
        self.assertLess(time.perf_counter() - start, 3)

    def test_rebuild_from_cards_dedupes_and_skips_fallbacks(self):
        with tempfile.TemporaryDirectory() as tmp:
            cards = {}
            for commit, (quote, author) in {"c1": ("First joke.", "I am an AI - GPT OSS 120B"),
                                            "c2": ("first JOKE!!", "Copy (M)"),
                                            "c3": aq.FALLBACK_QUOTES[2],
                                            "c4": ("Second {codeblock: x = 1} joke.", "Two (M)")}.items():
                cards[commit] = _render(quote, author, tmp)[0]
        archive, _ = self._load(None, ["c1", "c2", "c3", "c4", "gone"], cards)
        self.assertEqual(archive, [("First joke.", "Self-Aware Autocomplete (GPT OSS 120B)"),
                                   ("Second {codeblock: x = 1} joke.", "Two (M)")])


class TestChooseQuote(unittest.TestCase):
    def test_zero_one_and_many_candidates(self):
        fallback = (*aq.FALLBACK_QUOTES[0], False)
        with patch.object(aq, "fetch_ai_quote", return_value=fallback):
            self.assertEqual(aq.choose_quote([], None, random.Random(0))[2], "fallback")
            self.assertEqual(aq.choose_quote([], "", random.Random(0))[2], "fallback")
            only = [("Lonely joke.", "Solo (M)")]
            self.assertEqual(aq.choose_quote(list(only), "Lonely joke.", random.Random(0)),
                             ("Lonely joke.", "Solo (M)", "rotated"))  # by design: nothing else to show
        archive = [(f"Joke number {n}.", f"B{n} (M)") for n in range(50)]
        with patch.object(aq, "fetch_ai_quote", return_value=fallback):
            for seed in range(300):
                current = archive[seed % 50][0]
                a = aq.choose_quote(list(archive), current, random.Random(seed))
                b = aq.choose_quote(list(archive), current, random.Random(seed))
                self.assertEqual(a, b)  # deterministic for a fixed seed
                self.assertNotEqual(aq.comparable_quote(a[0]), aq.comparable_quote(current))

    def test_new_quote_archived_once_and_not_on_failure(self):
        archive = [(f"Joke {n}.", "B (M)") for n in range(3)]
        with patch.object(aq, "fetch_ai_quote", return_value=("Fresh.", "F (M)", True)):
            aq.choose_quote(archive, None, random.Random(0))
        self.assertEqual(archive.count(("Fresh.", "F (M)")), 1)
        with patch.object(aq, "fetch_ai_quote", return_value=(*aq.FALLBACK_QUOTES[1], False)):
            aq.choose_quote(archive, None, random.Random(0))
        self.assertFalse(set(archive) & set(aq.FALLBACK_QUOTES))

    def test_bug_legacy_byline_with_parens_double_closing(self):
        # "I am an AI (Model)" should become "Self-Aware Autocomplete (Model)", not end in "))".
        self.assertEqual(aq._byline("I am an AI (GPT OSS 120B)", ""), "Self-Aware Autocomplete (GPT OSS 120B)")
        # Codex round 4: any punctuation can separate the legacy prefix from the model, not just dashes and colons
        for author, want in (("I am an AI. GPT-4", "Self-Aware Autocomplete (GPT-4)"),
                             ("I am an AI; Claude", "Self-Aware Autocomplete (Claude)"),
                             ("I am an AI!!! — (Kimi K3)", "Self-Aware Autocomplete (Kimi K3)"),
                             ("I am an AI: The Null Pointer (Kimi K3)", "The Null Pointer (Kimi K3)"),
                             ("I am an AI.", "Self-Aware Autocomplete (Llama 3)")):
            with self.subTest(author=author):
                self.assertEqual(aq._byline(author, "meta/llama-3"), want)


class TestApiResponses(unittest.TestCase):
    ENV = {"GROQ_API_KEY": "k", "OPENROUTER_API_KEY": "k2"}

    def _fetch(self, responses, history=()):
        with patch.dict(os.environ, self.ENV, clear=True), patch.object(aq, "urlopen", side_effect=responses), \
             contextlib.redirect_stdout(io.StringIO()):
            return aq.fetch_ai_quote(random.Random(0), history)

    def test_garbage_shapes_fall_back_without_crashing(self):
        n = len(aq.GROQ_MODELS) + 1
        http = lambda code: HTTPError(aq.GROQ_URL, code, "x", Message(), None)
        shapes = [
            {"error": {"message": "Rate limit reached", "type": "rate_limit"}}, {}, {"choices": None},
            {"choices": {"0": {}}}, {"choices": "abc"}, {"choices": [None]}, {"choices": [{"message": None}]},
            {"choices": [{"message": {"content": [{"type": "text", "text": '{"quote":"x"}'}]}}]},
            _chat('{"quote": null, "author": "x"}'), _chat("```json\n```"), _chat("<think>" + "hmm " * 5000),
            _chat('{"quote": "   ", "author": "x"}'), _chat("[1, 2, 3]"),
        ]
        cases = [[_FakeResponse(s) for _ in range(n)] for s in shapes]
        cases += [[_FakeResponse(raw=b"\xff\xfe not json")] * n, [_FakeResponse(raw=b"")] * n,
                  [http(429)] * n, [http(500)] * n, [http(503)] * n, [URLError("dns")] * n, [TimeoutError()] * n]
        for i, responses in enumerate(cases):
            with self.subTest(i=i):
                quote, author, from_api = self._fetch(responses)
                self.assertFalse(from_api)
                self.assertIn((quote, author), aq.FALLBACK_QUOTES)

    def test_fuzzed_content_never_crashes_and_is_bounded(self):
        rng = random.Random(42)
        for i in range(400):
            content = _fuzz_text(rng, 20)
            if rng.random() < 0.5:
                content = json.dumps({"quote": content, "author": _fuzz_text(rng, 5)}, ensure_ascii=rng.random() < 0.5)
            with self.subTest(i=i):
                parsed = aq.parse_quote_payload(content, "openai/gpt-oss-120b")
                if parsed:
                    self.assertLessEqual(len(parsed[0]), 260)
                    self.assertLessEqual(len(parsed[1]), 100)
                    self.assertTrue(parsed[1])

    def test_bug_transport_errors_crash_instead_of_failover(self):
        # urlopen lets dropped connections / truncated bodies escape unwrapped; they must fail over, not crash.
        for error in (http.client.RemoteDisconnected("closed"), ConnectionResetError(104, "reset"),
                      http.client.IncompleteRead(b"{")):
            with self.subTest(error=type(error).__name__):
                good = _FakeResponse(_chat('{"quote": "Survived the reset.", "author": "S (M)"}'))
                self.assertEqual(self._fetch([error, good])[2], True)

    def test_bug_parse_returns_empty_quote_after_slice(self):
        # A quote whose first grapheme exceeds 260 codepoints must be rejected (None), not returned as "".
        self.assertIsNone(aq.parse_quote_payload(json.dumps({"quote": "a" + "́" * 300, "author": "Z (M)"})))


class TestMainAndGates(unittest.TestCase):
    def _main(self, saved_archive, fetch_result):
        with tempfile.TemporaryDirectory() as tmp:
            cwd = os.getcwd()
            os.chdir(tmp)
            try:
                out = Path(tmp) / "out.txt"
                show = lambda path, commit=aq.OUTPUT_REF: saved_archive if path.endswith(".json") else None
                with patch.dict(os.environ, {"GITHUB_OUTPUT": str(out)}), patch.object(aq, "_git_show", side_effect=show), \
                     patch.object(aq, "fetch_ai_quote", return_value=fetch_result), \
                     contextlib.redirect_stdout(io.StringIO()):
                    aq.main()
                ET.fromstring(Path("images/ai-quote.svg").read_bytes())
                for _, extra_path in aq.EXTRA_QUOTE_CARDS:
                    ET.fromstring(extra_path.read_bytes())
                archive = json.loads(Path("images/ai-quotes.json").read_text(encoding="utf8"))
                return dict(line.split("=") for line in out.read_text().split()), archive
            finally:
                os.chdir(cwd)

    def test_publish_gate_outputs(self):
        down = (*aq.FALLBACK_QUOTES[0], False)
        self.assertEqual(self._main(b"[]", down), ({"from_api": "false", "publish": "false"}, []))
        stored = json.dumps([[f"J {n} 日本 💀 <&>", f"B{n} (M)"] for n in range(15)], ensure_ascii=False).encode()
        outputs, archive = self._main(stored, down)
        self.assertEqual(outputs, {"from_api": "false", "publish": "true"})  # API down, archive rotates
        self.assertEqual(archive, json.loads(stored))  # archive survives untouched and round-trips
        outputs, archive = self._main(b"[]", ("New one.", "N (M)", True))  # small archive always asks the API
        self.assertEqual(outputs, {"from_api": "true", "publish": "true"})
        self.assertEqual(len(archive), 1)
        self.assertEqual(archive[0][:2], ["New one.", "N (M)"])
        self.assertIn(archive[0][2]["profile"], aq.PROMPT_PROFILES)

    def test_schedule_gate_boundaries_for_ai_quote_threshold(self):
        workflow = (SCRIPTS_DIR.parent / "workflows" / "ai-quote.yml").read_text(encoding="utf8")
        min_age = int(re.search(r"schedule_gate\.py ai-quote-output (\d+)", workflow).group(1))
        last = 1_800_000_000  # any UTC instant; the gate only compares epoch seconds
        log = lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, stdout=f"{last}\n" if "log" in cmd else "")
        cases = {last + min_age - 1: False, last + min_age: True, last - 3600: False, last + 3600: True}
        for now, expected in cases.items():
            with self.subTest(age=now - last), contextlib.redirect_stdout(io.StringIO()):
                self.assertIs(sg.should_run_workflow("ai-quote-output", min_age, "schedule", now, log), expected)
        self.assertLess(min_age, 3600)  # hourly cron must not skip its own next run


if __name__ == "__main__":
    unittest.main()
