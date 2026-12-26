"""Comprehensive unit tests for .github/scripts/profile_activity.py."""

import colorsys
import contextlib
import http.server
import io
import json
import math
import os
import random
import re
import shutil
import sys
import tempfile
import threading
import unittest
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from email.message import Message
from email.utils import format_datetime
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / ".github" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import profile_activity as pa


def _parse_svg(path: Path) -> ET.Element:
    """Assert the SVG is well-formed XML and return its root element."""
    return ET.fromstring(path.read_text(encoding="utf8"))


class _FakeHTTPResponse:
    def __init__(self, body_bytes: bytes):
        self._buf = io.BytesIO(body_bytes)

    def read(self, *args):
        return self._buf.read(*args)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None


def _json_response(obj) -> _FakeHTTPResponse:
    return _FakeHTTPResponse(json.dumps(obj).encode("utf8"))


# Commits, PRs, issues, reviews, stars and followers of the busiest people (and bots) on GitHub, December 2026
HEAVYWEIGHTS = {
    "flaviomartil": (2189, 1952, 44, 239, 448, 136),
    "chenrui333": (1327422, 61361, 2830, 20499, 270, 941),
    "bfoley13": (645, 52623, 7, 287, 6, 9),
    "fabaff": (1634213, 26097, 1001, 2645, 1137, 777),
    "bdraco": (993930, 26830, 1823, 11323, 187, 2251),
    "p-linnane": (429224, 20195, 148, 7512, 6, 183),
    "kim-em": (101931, 33701, 12640, 11418, 556, 708),
    "vkameswaran": (286, 20574, 15, 5431, 4, 20),
    "shuyangzhou": (60023, 18338, 0, 29, 21, 62),
    "suzuki-shunsuke": (57189, 16797, 2844, 151, 4687, 626),
    "chenjiahan": (82417, 16600, 442, 2960, 1517, 1862),
    "wilkinsona": (3537623, 405, 14243, 59, 219, 2333),
    "yegor256": (89651, 4504, 12858, 14990, 9118, 5351),
    "andrew": (79720, 4082, 10569, 1572, 2501, 3708),
    "hadley": (146869, 4967, 8226, 382, 20618, 26845),
    "JoshuaKGoldberg": (22211, 8278, 8553, 1957, 8419, 3001),
    "bpasero": (1427147, 4440, 7387, 1219, 154, 3078),
    "simonw": (68035, 2108, 7558, 120, 67823, 18393),
    "sijie": (18296, 1448, 6655, 191, 66, 546),
    "frenck": (529327, 17448, 2069, 19800, 11766, 5267),
    "krehel": (370293, 12113, 11, 33695, 26, 48),
    "vinayakkulkarni": (31930, 1825, 305, 3430, 1507, 687),
    "cpanato": (82309, 8464, 469, 6022, 316, 509),
    "khipp": (260202, 4775, 10, 14844, 0, 66),
    "sindresorhus": (239062, 2571, 4620, 135, 1091322, 84790),
    "jwasham": (235935, 6, 11, 0, 381066, 27399),
    "getify": (151679, 101, 860, 3, 216490, 45505),
    "donnemartin": (136177, 459, 264, 11, 481501, 24904),
    "CyC2018": (372813, 121, 12, 1, 186825, 14725),
    "justjavac": (210691, 1946, 159, 34, 203258, 17299),
    "torvalds": (461936627, 87, 10, 3, 270717, 333995),
    "trekhleb": (136443, 70, 102, 1, 258561, 18147),
    "996icu": (44300, 1, 0, 0, 277219, 8662),
    "claude": (54146774, 14, 12, 0, 0, 276818),
    "karpathy": (176930, 79, 39, 2, 515187, 238065),
    "gustavoguanabara": (11303, 1, 8, 0, 31083, 118774),
    "yyx990803": (1210129, 292, 473, 17, 16835, 110752),
    "gaearon": (1154238, 3716, 1806, 86, 47467, 92751),
    "ruanyf": (63709, 14, 91, 0, 225947, 88224),
    "peng-zhihui": (12, 4, 5, 0, 87000, 87830),
    "bradtraversy": (67574, 238, 2, 6, 185853, 76795),
    "BrewTestBot": (5698444, 271648, 403, 0, 0, 499),
    "renovate-bot": (14200891, 206932, 40, 0, 362, 2658),
    "anuraghazra": (52058, 864, 181, 139, 84018, 14994),
}


class TestFormattingAndRank(unittest.TestCase):
    def test_clipped_boundaries(self):
        self.assertEqual(pa.clipped("", 24), "")
        self.assertEqual(pa.clipped("a" * 24, 24), "a" * 24)
        self.assertEqual(pa.clipped("a" * 25, 24), "a" * 23 + "…")

    def test_compact_number_normal_extreme_and_non_finite(self):
        self.assertEqual(pa.compact_number(0), "0")
        self.assertEqual(pa.compact_number(1234.6), "1,235")
        self.assertEqual(pa.compact_number(999_999_999), "999,999,999")
        self.assertEqual(pa.compact_number(99_999_999_999), "99,999,999,999")  # full digits up to 100B
        self.assertEqual(pa.compact_number(100_000_000_000), "100 Billion")
        self.assertEqual(pa.compact_number(999_000_000_000_000), "999 Trillion")
        self.assertEqual(pa.compact_number(5_000_000_000_000_000), "5 Quadrillion")
        self.assertEqual(pa.compact_number(999 * 10**21), "999 Sextillion")
        self.assertEqual(pa.compact_number(600 * 10**303), "600 Centillion")
        self.assertEqual(pa.compact_number(999 * 10**3003), "999 Millillion")
        self.assertEqual(pa.compact_number(2_500_000, threshold=1_000_000), "2.5 Million")
        self.assertEqual(pa.compact_number(1_500, threshold=1_000), "1.5 Thousand")
        # Threshold < 1000 falls through cleanly
        self.assertEqual(pa.compact_number(500, threshold=100), "500")
        self.assertEqual(pa.compact_number(500.4, threshold=100), "500")
        # Non-finite floats never render "nan" or "inf"
        self.assertEqual(pa.compact_number(float("nan")), "0")
        self.assertEqual(pa.compact_number(float("inf")), "0")
        self.assertEqual(pa.compact_number(float("-inf")), "0")

    def test_duration_edge_cases(self):
        self.assertEqual(pa.duration(0), "0 sec")
        self.assertEqual(pa.duration(-50), "0 sec")
        self.assertEqual(pa.duration(59.9), "59 sec")
        self.assertEqual(pa.duration(60), "1 min")
        self.assertEqual(pa.duration(3599), "59 min")
        self.assertEqual(pa.duration(3600), "1h 0m")
        self.assertEqual(pa.duration(3665), "1h 1m")
        self.assertEqual(pa.duration(100_000_000), "27,777h 46m")
        self.assertEqual(pa.duration(999 * 10**12), "277.5 Billion hrs")
        self.assertEqual(pa.duration(float("nan")), "0 sec")
        self.assertEqual(pa.duration(float("inf")), "0 sec")
        self.assertEqual(pa.duration(None), "0 sec")
        self.assertEqual(pa.duration(True), "0 sec")

    def test_rank_matches_upstream_calculate_rank_tests(self):
        # Every case in github-readme-stats tests/calculateRank.test.js, which is archived. Its maintained
        # successor, stats-organization/github-stats-extended (packages/core/tests/calculateRank.test.ts, checked
        # at f4f1bea, Dec 2026), has the same formula, thresholds and cases. Those without all_commits use a
        # commits median of 250; our median is 1000 (include_all_commits), so their commits are scaled by 4.
        cases = [
            ((0, 0, 0, 0, 0, 0), "C", 100),
            ((125 * 4, 25, 10, 5, 25, 5), "B-", 65.02918514848255),
            ((250 * 4, 50, 25, 10, 50, 10), "B+", 46.09375),
            ((1000, 50, 25, 10, 50, 10), "B+", 46.09375),  # the all_commits case, unscaled
            ((500 * 4, 100, 50, 20, 200, 40), "A", 20.841471354166664),
            ((1000 * 4, 200, 100, 40, 800, 160), "A+", 5.575988339442828),
            ((1300 * 4, 1500, 4500, 1000, 600000, 50000), "S", 0.4578556547153667),
        ]
        for counts, grade, percentile in cases:
            with self.subTest(grade=grade):
                self.assertAlmostEqual(pa.rank_score(*counts), percentile, places=9)
                self.assertEqual(pa.readme_rank(*counts), grade)

    def test_rank_needs_finds_the_smallest_step_to_the_next_grade(self):
        counts = (2237, 16, 20, 25, 10, 1)  # the real profile on 1 Dec 2026: B-, score 63.7
        self.assertEqual(pa.readme_rank(*counts), "B-")
        for index in range(6):
            needed = pa.rank_needs(counts, index, 62.5)
            if needed is None:
                continue
            bump = lambda extra: [c + extra if i == index else c for i, c in enumerate(counts)]
            self.assertEqual(pa.readme_rank(*bump(needed)), "B")
            self.assertEqual(pa.readme_rank(*bump(needed - 1)), "B-")
        self.assertEqual(pa.rank_needs(counts, 1, 62.5), 5)  # +5 PRs
        self.assertEqual(pa.rank_needs(counts, 4, 62.5), 3)  # +3 stars
        self.assertIsNone(pa.rank_needs(counts, 3, 1))  # reviews alone can never reach S

    def test_rank_panel_shows_progress_and_what_reaches_the_next_grade(self):
        today = date(2026, 12, 1)
        counts = (2237, 16, 20, 25, 10, 1)
        log = io.StringIO()
        with contextlib.redirect_stdout(log):
            pa.render_rank_streak({today: 3}, date(2018, 9, 9), today, "B-", counts)
        # Each refresh writes all six levers (sorted low -> high, capped last) to the Actions run summary
        self.assertIn("::notice::README rank B-: 90% of the way to B (top 63.70%); "
                      "needs +3 stars or +3 followers or +5 PRs or +11 issues or +601 commits",
                      log.getvalue())
        svg_text = Path("images/metrics-activity.svg").read_text(encoding="utf8")
        root = _parse_svg(Path("images/metrics-activity.svg"))
        self.assertIn("Progress to B", svg_text)
        self.assertIn(">90%<", svg_text)  # (75 - 63.7) / 12.5 of the B- band
        # Progress bar next to 90% uses double-digit offset (x=104, width=172) and themed gradient fill
        self.assertIn('<rect class="bar-track" x="104" y="217" width="172" height="12" rx="6"/>', svg_text)
        self.assertIn('class="bar-fill" x="104" y="217"', svg_text)
        self.assertIn('fill="url(#rank-bar)" clip-path="url(#rank-bar-clip)"', svg_text)
        # All six levers stacked low -> high; actionable levers coloured, capped levers muted
        lines = [(int(y), cls, text) for y, cls, text in re.findall(
            r'<text x="18" y="(\d+)" class="(comparison progress|capped)[^"]*"[^>]*>([^<]+)<', svg_text)]
        self.assertEqual([(cls, text) for _, cls, text in lines], [
            ("comparison progress", "+3 stars"),
            ("comparison progress", "+3 followers"),
            ("comparison progress", "+5 PRs"),
            ("comparison progress", "+11 issues"),
            ("comparison progress", "+601 commits"),
        ])
        self.assertEqual([b - a for (a, _, _), (b, _, _) in zip(lines, lines[1:])], [19] * 4)
        self.assertIn("Any one of these reaches B", svg_text)
        self.assertIn("Top 63.7%  ·  B at 62.5%", svg_text)
        self.assertIn("90% of the way to B", root.findtext("{http://www.w3.org/2000/svg}title"))
        # One slice per grade, C on the left to S on the right, each in its badge colour
        slices = re.findall(r'<path d="M[^"]+" fill="none" stroke="(#[0-9a-f]{6})" stroke-width="(\d+)"/>', svg_text)
        self.assertEqual([colour for colour, _ in slices],
                         [pa.RANK_THEMES[g][3] for g in ("C", "C+", "B-", "B", "B+", "A-", "A", "A+", "S")])
        self.assertEqual([width for _, width in slices].count("12"), 1)  # only the current grade is bold
        # The needle sits inside the B- slice (third of nine), 90% of the way across it (cy = 196 + 112 = 308)
        x2, y2 = map(float, re.search(r'x2="([\d.]+)" y2="([\d.]+)" class="pointer aim-line"', svg_text).groups())
        along = (1 - math.atan2(308 - y2, x2 - 376) / math.pi) * 9
        self.assertAlmostEqual(along, 2 + (75 - pa.rank_score(*counts)) / 12.5, places=1)
        self.assertEqual(root.attrib["height"], "612")  # streak section, 30-day heatmap and footer strip below the panel
        # S: the goal is "Top 0.00%", which one stat rarely reaches, so the bold ones are what it takes together
        s_counts = (52058, 865, 181, 926, 84019, 14993)  # @anuraghazra in December 2026
        with contextlib.redirect_stdout(io.StringIO()) as log:
            pa.render_rank_streak({today: 3}, date(2018, 9, 9), today, "S", s_counts)
        self.assertIn("needs +128 issues and +36,596 followers and +929,200 stars\n", log.getvalue())
        svg_text = Path("images/metrics-activity.svg").read_text(encoding="utf8")
        for text in (">Progress to top 0.00%<", ">92%<", ">Top 0.08%<", ">Quest: do all 3 to reach top 0.00%<"):
            self.assertIn(text, svg_text)
        self.assertEqual(re.findall(r'<text x="(?:18|30)" y="\d+" class="(?:comparison|capped)[^"]*"[^>]*>([^<]+)<', svg_text), ["+128 issues", "+36,596 followers", "+929,200 stars"])
        x2, y2 = map(float, re.search(r'x2="([\d.]+)" y2="([\d.]+)" class="pointer aim-line"', svg_text).groups())
        along = (1 - math.atan2(308 - y2, x2 - 376) / math.pi) * 9
        self.assertAlmostEqual(along, 8 + (1 - pa.rank_score(*s_counts)), places=1)  # inside the S slice

    def test_rank_panel_says_when_no_single_stat_is_enough(self):
        counts = (2000, 100, 50, 20, 200, 40)  # upstream Grade A profile (20.84%); every stat's remaining headroom < gap to A+
        self.assertEqual(pa.readme_rank(*counts), "A")
        self.assertEqual([pa.rank_needs(counts, i, 12.5) for i in range(6)], [None] * 6)
        with contextlib.redirect_stdout(io.StringIO()):
            body = []
            pa.rank_panel(body, 196, "A", counts)
        text = "".join(body)
        self.assertIn(">Quest: do all 3 to reach A+<", text)
        self.assertNotIn("Approaches 0%", text)  # that note is only for S
        # What it asks for is enough, and not a single one could be dropped
        asked = {word: int(amount.replace(",", "")) for amount, word in re.findall(r'class="comparison[^"]*"[^>]*>\+([\d,]+) (\w+)<', text)}
        self.assertGreater(len(asked), 1)
        order = ("commit", "PR", "issue", "review", "star", "follower")
        after = [count + next((amount for word, amount in asked.items() if word.rstrip("s") == name), 0) for name, count in zip(order, counts)]
        self.assertEqual(pa.readme_rank(*after), "A+")
        for i, (now, then) in enumerate(zip(counts, after)):
            if now != then:
                self.assertEqual(pa.readme_rank(*after[:i], now, *after[i + 1:]), "A")

    def test_the_heaviest_accounts_on_github_always_have_a_goal_in_reach(self):
        for login, counts in HEAVYWEIGHTS.items():
            rank = pa.readme_rank(*counts)
            with self.subTest(login=login, rank=rank), contextlib.redirect_stdout(io.StringIO()):
                body = []
                pa.rank_panel(body, 196, rank, counts)
                text = "".join(body)
                if pa.conquered(rank, counts):
                    self.assertEqual(login, "sindresorhus")
                    continue
                goals = re.findall(r'class="comparison[^"]*"[^>]*>\+([\d.,]+( Million)?) \w+<', text)
                self.assertTrue(goals)
                self.assertTrue(all(not million or float(goal.split()[0]) < 2 for goal, million in goals), goals)
                self.assertRegex(text, "Quest: do all| reaches ")
                if login == "gaearon":  # only stars can do it, so the card says only that
                    self.assertEqual(re.findall(r'class="(?:comparison|capped)[^"]*"[^>]*>([^<]+)<', text), ["+358,826 stars"])
                    self.assertIn(">This alone reaches top 0.00%<", text)
                    self.assertNotIn("uest: do all", text)

    def test_every_single_one_counts_on_a_quest_box(self):
        """One more of a stat it asks for takes exactly one off that line."""
        words = ("commits", "PRs", "issues", "reviews", "stars", "followers")
        def lines(counts):
            body = []
            with contextlib.redirect_stdout(io.StringIO()):
                pa.rank_panel(body, 196, "A+", counts)
            text = "".join(body)
            return text, dict(re.findall(r">\+([\d,]+) (\w+)<", text)[i][::-1] for i in range(text.count("comparison progress")))
        counts = HEAVYWEIGHTS["flaviomartil"]
        text, asked = lines(counts)
        self.assertEqual(asked, {"issues": "83", "followers": "188", "commits": "3,870", "stars": "6,060"})
        self.assertEqual(text.count('class="bar-fill progress"'), 4)
        for i, word in enumerate(words):
            if word in asked:
                _, then = lines([count + (i == j) for j, count in enumerate(counts)])
                self.assertEqual(then, asked | {word: f"{int(asked[word].replace(',', '')) - 1:,}"})

    def test_smaller_numbers_are_always_above_bigger_ones(self):
        """By what they're worth, units included: 999 Thousand, 6.3 Million, 79 Quadrillion."""
        sizes = {pa.infinite_number.get_full_name_from_exponent(e): e for e in (*range(6, 13_000, 3), 300_003, *(3 * 1000 ** tier + 3 for tier in range(2, 6)))}
        rng, medians, names = random.Random(31), (1000, 50, 25, 2, 50, 10), set()
        most = (40_000_000, 300_000, 40_000, 40_000, 1_200_000, 400_000)
        profiles = [*HEAVYWEIGHTS.values(), *([round(m * 10 ** rng.uniform(-2, 4)) for m in medians] for _ in range(1500)),
                    *([rng.choice((0, round(10 ** rng.uniform(0, math.log10(top))), top)) for top in most] for _ in range(1500))]
        for counts in profiles:
            rank, body = pa.readme_rank(*counts), []
            if pa.conquered(rank, counts):
                continue
            with contextlib.redirect_stdout(io.StringIO()):
                pa.rank_panel(body, 196, rank, counts)
            lines = [(int(y), kind, text) for y, kind, text in
                     re.findall(r'<text x="(?:18|30)" y="(\d+)" class="(comparison|capped)[^"]*"[^>]*>([^<]+)<', "".join(body))]
            self.assertEqual([y for y, *_ in lines], sorted({y for y, *_ in lines}))  # in the order they are read
            self.assertTrue(lines, counts)  # always something to do, and only that
            self.assertFalse([text for _, kind, text in lines if kind == "capped" or text.startswith("+999 ") and "illion" in text], counts)
            quest = next((int(y) for y in re.findall(r'y="(\d+)" class="meta"[^>]*>Or a quest', "".join(body))), None)
            groups = {}
            for y, kind, text in lines:
                kind = "quest" if kind == "comparison" and quest and y > quest else kind
                number, name = re.fullmatch(r"\+([\d.,]+)(?: ([A-Z][a-z]+llion))? \w+", text).groups()
                value = float(number.replace(",", ""))
                groups.setdefault(kind, []).append((math.log10(value) if value else -1) + (sizes[name] if name else 0))
                names.add(name)
            for kind, values in groups.items():
                self.assertEqual(values, sorted(values), (counts, [text for _, _, text in lines]))
        self.assertLess({None, "Million"}, names)

    def test_no_rank_is_made_up_when_a_count_is_missing(self):
        whole = HEAVYWEIGHTS["donnemartin"]
        for gone in ({0}, {3}, {1, 2, 3}, {4}, set(range(5))):
            for history in (None, {date(2026, 12, 15): 4, date(2026, 12, 16): 2}):
                with self.subTest(gone=gone, history=history), contextlib.redirect_stdout(io.StringIO()) as log:
                    counts = [None if i in gone else count for i, count in enumerate(whole)]
                    pa.render_rank_streak(history, date(2020, 1, 22), date(2026, 12, 16), None, counts)
                    path = Path("images/metrics-activity.svg")
                    _parse_svg(path)
                    text = path.read_text(encoding="utf8")
                    for part in (">Rank can&#x27;t be calculated<", ">GITHUB README RANK  ·  UNKNOWN<", ">Rank unknown<", "README rank ? (unknown)"):
                        self.assertIn(part, text)
                    self.assertNotRegex(text, r"None|Top |Progress|reach|beats|\+\d|999|class=\"pointer|Mythic|Bronze")
                    self.assertEqual(text.count(">–<"), len(gone))
                    self.assertEqual(text.count(f'fill="none" stroke="{pa.OFF}" stroke-width="7"'), 9)  # the dial is off, all grey
                    for i, count in enumerate(whole):
                        (self.assertNotIn if i in gone else self.assertIn)(f">{count:,}<", text)
                    self.assertEqual("6 contributions since" in text, history is not None)  # the streak is real either way

    def test_a_quest_box_fits_the_card_whatever_the_counts(self):
        rng, boxes, sides, sizes = random.Random(29), 0, 0, set()
        extremes = [(10**9, 10**9, 10**9, 0, 10**9, 5), (999 * 10**3003, 10, 10, 1, 10**7, 10**7), (38_665_139, 2085, 95, 15, 97, 36543),
                    (14_200_891, 206_932, 3, 0, 10**6, 10**6), (10**400, 0, 10**400, 0, 10**400, 0), (5000, 400, 30, 10**17, 900, 900), HEAVYWEIGHTS["donnemartin"]]
        for counts in extremes + [[int(median * 10 ** rng.uniform(-2, 5)) for median in (1000, 50, 25, 2, 50, 10)] for _ in range(1500)]:
            body, rank = [], pa.readme_rank(*counts)
            with contextlib.redirect_stdout(io.StringIO()):
                end, _ = pa.rank_panel(body, 196, rank, counts)
            text = "".join(body)
            self.assertNotRegex(text, r"nan|inf\b|e\+\d|10\^|>1 [^<]*\de\d")
            if "uest: do all " not in text:
                continue
            boxes += 1
            side = "Or a quest" in text
            sides += side
            x, y, width, height = map(int, re.search(r'<rect x="(\d+)" y="(\d+)" width="(\d+)" height="(\d+)" rx="10"', text).groups())
            rows = [int(at) for at in re.findall(r'<text x="30" y="(\d+)"', text)]
            alone = [int(at) for at in re.findall(r'<text x="18" y="(\d+)" class="comparison', text)]
            sizes.add(len(rows) - 1)
            self.assertIn(f"uest: do all {len(rows) - 1}", text)
            self.assertEqual(bool(alone), side)
            self.assertNotIn("capped", text)
            self.assertGreaterEqual(end, 196 + 146)  # the next section starts below the dial's caption
            if side:  # the ones that are enough alone, then what that means, then the box
                note = int(re.search(r'y="(\d+)" class="meta"[^>]*>(?:Any one of these|This alone) reaches', text)[1])
                self.assertEqual((note - alone[-1], y - note), (21, 13))
            self.assertTrue(all(y + 14 < at < y + height - 6 for at in rows), rows)
        self.assertGreater(boxes - sides, 100)
        self.assertGreater(sides, 400)
        self.assertLessEqual({2, 3, 4, 5}, sizes)

    def test_a_side_quest_is_enough_and_asks_for_nothing_extra(self):
        """And only a stat that's really no use is left out."""
        rng, medians, quests, left_out = random.Random(33), (1000, 50, 25, 2, 50, 10), 0, 0
        profiles = [tuple(int(m * 10 ** rng.uniform(-2, 3)) for m in medians) for _ in range(2500)]
        profiles += [tuple(rng.choice((0, 1, 5, 40, 700, 10**5, 10**9, 10**400)) for _ in range(6)) for _ in range(1000)]
        for counts in [*profiles, (0,) * 6, *HEAVYWEIGHTS.values()]:
            rank = pa.readme_rank(*counts)
            target = next((limit for limit, _ in reversed(pa.RANK_LEVELS) if limit < pa.rank_score(*counts)), pa.TOP_ZERO)
            if pa.conquered(rank, counts) or pa.rank_score(*counts) <= pa.TOP_ZERO:
                continue
            alone = [pa.rank_needs(counts, i, target) for i in range(6)]
            easy = {i for i, amount in enumerate(alone) if amount is not None and amount <= pa.MOST_OF_ANYTHING}
            if not easy:
                continue
            quest = pa.side_quest(counts, target, alone)
            with_quest = lambda less=None: pa.rank_score(*(count + quest.get(i, 0) - (i == less) for i, count in enumerate(counts)))
            if len(easy) == 6:
                self.assertEqual(quest, {})
            if quest:
                quests += 1
                self.assertGreater(len(quest), 1)
                self.assertLessEqual(with_quest(), target, (counts, quest))
                self.assertLessEqual(max(quest.values()), pa.MOST_OF_ANYTHING)
                self.assertTrue(set(quest) - easy, (counts, quest))
                for i, amount in quest.items():
                    self.assertGreater(with_quest(less=i), target, (counts, quest))  # one less isn't enough
                    if i in easy:
                        self.assertLessEqual(amount, .95 * alone[i], (counts, quest))  # helping is less work than doing it alone
            for i in set(range(6)) - easy - set(quest):
                most = pa.rank_score(*counts) - pa.rank_score(*(10**30 if i == j else count for j, count in enumerate(counts)))
                # Useful but left out: whole steps of the others can already cover its share. Rare, or never with one review to go
                left_out += most >= .05 * (pa.rank_score(*counts) - target) and 1 not in alone
        self.assertGreater(quests, 1500)
        self.assertLess(left_out, quests * .02)

    def test_a_step_closer_never_makes_the_side_quest_a_lot_harder(self):
        """One star more once dropped the stars from the quest, and asked for 1,872 commits instead of 429."""
        def commits(stars=21, followers=2):
            counts = (2645, 59, 29, 60, stars, followers)
            return pa.side_quest(counts, 37.5, [pa.rank_needs(counts, i, 37.5) for i in range(6)]).get(0, 0)
        for walk in ([commits(stars=stars) for stars in range(21, 56)], [commits(followers=n) for n in range(2, 31)]):
            self.assertGreater(min(walk), 0)
            self.assertTrue(all(after <= before * 1.5 for before, after in zip(walk, walk[1:])), walk)
            self.assertLess(max(walk), 450)

    def test_odd_profiles_get_a_real_side_quest_or_none(self):
        for counts, quest in {
                (70, 607, 166, 43, 171, 17): {},  # 152 commits and 3 issues, when 153 commits are enough alone
                (602, 1076, 176, 25, 1276, 71): {2: 48, 0: 107},
                (22445, 0, 527, 0, 0, 0): {},  # exactly on the limit: 28,808 commits that still wouldn't reach it
                (73832, 843, 439, 0, 971, 3): {4: 713, 5: 13},  # stars do help here, with the right helper
                (4537, 50, 5, 2, 1, 3): {0: 562, 1: 6}}.items():
            with self.subTest(counts=counts):
                target = next(limit for limit, _ in reversed(pa.RANK_LEVELS) if limit < pa.rank_score(*counts))
                self.assertEqual(pa.side_quest(counts, target, [pa.rank_needs(counts, i, target) for i in range(6)]), quest)

    def test_the_owners_card_has_a_way_for_everything_but_reviews(self):
        counts, body = (2645, 59, 29, 60, 21, 2), []  # 17 December 2026
        with contextlib.redirect_stdout(io.StringIO()) as log:
            end, _ = pa.rank_panel(body, 196, "B+", counts)
        self.assertIn("needs +56 stars or +201 PRs or (+5 followers and +11 issues and +28 stars and +429 commits)\n", log.getvalue())
        self.assertEqual(re.findall(r'class="(?:meta|comparison progress|capped)" text-anchor="start"[^>]*>([^<]+)<', "".join(body)), [
            "Progress to A-", "+56 stars", "+201 PRs", "Any one of these reaches A-", "Or a quest: do all 4",
            "+5 followers", "+11 issues", "+28 stars", "+429 commits"])  # and nothing about the reviews, which can't help
        for done in ((2645, 59, 29, 60, 77, 2), (2645, 260, 29, 60, 21, 2), (3074, 59, 40, 60, 49, 7)):
            self.assertEqual(pa.readme_rank(*done), "A-")
        self.assertEqual(pa.readme_rank(*counts[:3], 10**9, *counts[4:]), "B+")
        self.assertEqual(end, 196 + 64 + 19 + 21 + 13 + 30 + 4 * 19 + 13)

    def test_a_rounded_goal_is_still_enough(self):
        for counts in ((12428, 530, 1339, 1281, 2491, 30768), (45059, 3712, 260, 31, 7741, 5094)):
            mix = pa.rank_mix(counts, pa.TOP_ZERO)
            shown = [pa.compact_number(more or 0, threshold=1_000_000).replace(",", "") for more in mix]
            done = [count + (round(float(n[:-8]) * 10**6) if n.endswith(" Million") else int(n)) for count, n in zip(counts, shown)]
            self.assertTrue(any("Million" in n for n in shown))
            self.assertEqual(f"{pa.rank_score(*done):.2f}", "0.00")

    def test_card_without_a_history_still_shows_the_rank(self):
        with contextlib.redirect_stdout(io.StringIO()):
            for login, rank in (("flaviomartil", "A+"), ("simonw", "S"), ("sindresorhus", "S")):
                pa.render_rank_streak(None, date(2020, 1, 22), date(2026, 12, 16), rank, HEAVYWEIGHTS[login])
                text = Path("images/metrics-activity.svg").read_text(encoding="utf8")
                _parse_svg(Path("images/metrics-activity.svg"))
                for part in (f">Grade {rank}", ">On GitHub since 22 Jan 2020<", ">Contribution streak<", ">Didn&#x27;t load. Try again<"):
                    self.assertIn(part, text)
                self.assertNotIn("contributions since", text)  # no false zero
                self.assertNotIn("day", text)

    def test_random_stuck_profiles_can_always_do_what_the_card_asks(self):
        rng = random.Random(27)
        stuck = 0
        for _ in range(3000):
            counts = [int(median * 10 ** rng.uniform(-2, 4)) for median in (1000, 50, 25, 2, 50, 10)]
            rank = pa.readme_rank(*counts)
            if rank == "S":
                continue
            target = pa.RANK_LEVELS[[grade for _, grade in pa.RANK_LEVELS].index(rank) - 1][0]
            if min(filter(None, (pa.rank_needs(counts, i, target) for i in range(6))), default=math.inf) <= pa.MOST_OF_ANYTHING:
                continue
            stuck += 1
            mix = pa.rank_mix(counts, target)
            for i, more in enumerate(mix):  # and nothing it doesn't need
                if more and more < 1_000_000:
                    self.assertGreater(pa.rank_score(*(count + (n or 0) - (i == j) for j, (count, n) in enumerate(zip(counts, mix)))), target, counts)
            self.assertTrue(any(mix), counts)
            self.assertLessEqual(pa.rank_score(*(count + (more or 0) for count, more in zip(counts, mix))), target, counts)
        self.assertGreater(stuck, 50)

    def test_rank_progress_rounds_half_up_but_never_shows_100_early(self):
        def shown(score):
            with patch.object(pa, "rank_score", return_value=score), contextlib.redirect_stdout(io.StringIO()):
                body = []
                pa.rank_panel(body, 196, "B-", (0, 0, 0, 0, 0, 0))
            return re.search(r'class="score progress"[^>]*>(\d+)%<', "".join(body)).group(1)

        self.assertEqual(shown(75 - 12.5 * 0.874), "87")  # 87.4% stays 87
        self.assertEqual(shown(75 - 12.5 * 0.875), "88")  # 87.5% rounds up
        self.assertEqual(shown(62.5 + 1e-9), "99")  # a hair short of B still reads 99, not 100

    def test_rank_hint_skips_commits_once_they_are_nearly_maxed(self):
        counts = (2389, 18, 20, 52, 10, 2)  # the real profile on 8 Dec 2026: just reached B, score 62.17
        self.assertEqual(pa.readme_rank(*counts), "B")
        # Commits are past 80% of their 2-point cap, so even a billion more can't reach B+ alone
        self.assertIsNone(pa.rank_needs(counts, 0, 50))
        self.assertGreater(pa.rank_score(10**9, *counts[1:]), 50)
        self.assertEqual(pa.rank_needs(counts, 1, 50), 71)  # +71 PRs
        self.assertEqual(pa.rank_needs(counts, 4, 50), 47)  # +47 stars
        log, body = io.StringIO(), []
        with contextlib.redirect_stdout(log):
            pa.rank_panel(body, 196, "B", counts)
        # Dynamic sort: +47 stars sits above +71 PRs, then the quest
        self.assertIn("README rank B: 3% of the way to B+ (top 62.17%); needs +47 stars or +71 PRs", log.getvalue())
        self.assertIn("needs +47 stars or +71 PRs or (+5 followers and +12 issues and +24 stars and +440 commits)\n", log.getvalue())
        # A- by one stat: only stars. A by one stat: nothing; maxing both PRs and stars does it
        self.assertEqual([pa.rank_needs(counts, i, 37.5) is not None for i in range(6)],
                         [False, False, False, False, True, False])
        self.assertEqual([pa.rank_needs(counts, i, 25) for i in range(6)], [None] * 6)
        self.assertEqual(pa.readme_rank(counts[0], 10**9, *counts[2:4], 10**9, counts[5]), "A")
        self.assertEqual(pa.readme_rank(*counts[:3], 10**9, *counts[4:]), "B")  # reviews are already maxed
        joined = "".join(body)
        # Single-digit 3% progress bar sits at x=84, width=192 with visible minimum sliver (>= 6.0)
        self.assertIn('<rect class="bar-track" x="84" y="217" width="192" height="12" rx="6"/>', joined)
        self.assertLess(joined.index(">+47 stars<"), joined.index(">+71 PRs<"))
        self.assertLess(joined.index(">+71 PRs<"), joined.index(">Or a quest: do all 4<"))
        self.assertNotIn("+999", joined)  # the reviews are no use, but there's a quest to show instead
        self.assertNotIn("+∞", joined)
        self.assertIn(">Any one of these reaches B+<", joined)

    def test_rank_hint_never_asks_for_billions(self):
        # An A+ profile one hair from S: only stars can still close the gap, and it takes 12.2 Billion of them
        counts = (4295, 10**6, 10**6, 10**6, 100, 542)
        self.assertEqual(pa.readme_rank(*counts), "A+")
        needed = pa.rank_needs(counts, 4, 1)
        self.assertEqual(needed, 12_179_758_695)  # far past the old 1,000,000 search cap
        bump = lambda extra: (*counts[:4], counts[4] + extra, counts[5])
        self.assertEqual(pa.readme_rank(*bump(needed)), "S")
        self.assertEqual(pa.readme_rank(*bump(needed - 1)), "A+")
        log, body = io.StringIO(), []
        with contextlib.redirect_stdout(log):
            pa.rank_panel(body, 196, "A+", counts)
        # Billions of stars is no goal, so the card asks for a little of two things instead
        self.assertIn("needs +1,000 commits and +3,777 stars", log.getvalue())
        text = "".join(body)
        self.assertIn(">+3,777 stars<", text)
        self.assertIn(">Quest: do all 2 to reach S<", text)
        self.assertEqual(pa.readme_rank(counts[0] + 1000, *counts[1:4], counts[4] + 3777, counts[5]), "S")

        # Dynamic sort: PRs < stars puts PRs on top, and calculable 79 Quadrillion / 39 Trillion come last; reviews and followers can't help
        # RANK_LEVERS order: (stars, PRs, commits, issues, reviews, followers)
        with patch.object(pa, "rank_needs", side_effect=[49, 12, 39 * 10**12, 79 * 10**15, None, None]), \
             patch.object(pa, "side_quest", return_value={}), contextlib.redirect_stdout(io.StringIO()):
            outlier_body = []
            pa.rank_panel(outlier_body, 196, "B", counts)
        outlier_text = "".join(outlier_body)
        shown = re.findall(r'<text x="18" y="\d+" class="(?:comparison progress|capped)[^"]*"[^>]*>([^<]+)<', outlier_text)
        self.assertEqual(shown, [
            "+12 PRs",
            "+49 stars",
            "+39 Trillion commits",
            "+79 Quadrillion issues",
        ])

    def test_commits_jump_from_infinity_to_a_real_number_as_prs_close_the_gap(self):
        commits, rest = 2389, (20, 52, 10, 2)  # issues, reviews, stars, followers from 8 Dec 2026
        needs = {prs: pa.rank_needs((commits, prs, *rest), 0, 50) for prs in range(18, 120)}
        self.assertIsNone(needs[18])  # today: +∞ commits
        flip = min(prs for prs, amount in needs.items() if amount is not None)
        self.assertIsNone(needs[flip - 1])
        self.assertLess(needs[flip], 60_000)  # no giant number in between: ∞, then tens of thousands at most
        finite = [needs[prs] for prs in range(flip, 120)]
        self.assertEqual(finite, sorted(finite, reverse=True))  # each extra PR only ever lowers it
        self.assertEqual(finite[-1], 0)  # enough PRs reach B+ by themselves

    def test_stat_jump_smoke_tests_ulps_millillion_commits_singular_and_zero_bar(self):
        """Smoke tests for dynamic stat jumps: +1k followers, +100M/+999Mi commits, 12.1B star ULP, and 0% bar."""
        def panel_state(counts):
            rank = pa.readme_rank(*counts)
            body = []
            with contextlib.redirect_stdout(io.StringIO()):
                pa.rank_panel(body, 196, rank, counts)
            svg = "".join(body)
            pct = int(re.search(r'class="score progress"[^>]*>(\d+)%<', svg).group(1))
            fill_w = float(re.search(r'class="bar-fill"[^>]*width="([\d.]+)"', svg).group(1))
            levers = re.findall(r'<text x="18" y="\d+" class="(?:comparison progress|capped)[^"]*"[^>]*>([^<]+)<', svg)
            return rank, pct, fill_w, levers

        # 1) All 6 stats finite -> +5 followers shrinks every lever & grows bar; +1,000 followers promotes B- -> B
        base = (1500, 35, 10, 1, 15, 0)
        r0, p0, w0, l0 = panel_state(base)
        r1, p1, w1, l1 = panel_state((*base[:5], 5))
        r2, p2, w2, l2 = panel_state((*base[:5], 1000))
        self.assertEqual((r0, r1, r2), ("B-", "B-", "B"))
        self.assertLess(p0, p1)
        self.assertLess(w0, w1)
        self.assertEqual(l0[0], "+6 reviews")
        self.assertEqual(l1[0], "+2 reviews")
        self.assertEqual(l2[:2], ["+37 stars", "+66 PRs"])

        # 2) Live B profile + 100M commits OR +999 Millillion commits: no float OverflowError, commits cap at 2/12
        live = (2413, 19, 20, 52, 10, 2)
        _, p_now, w_now, l_now = panel_state(live)
        _, p_100m, w_100m, l_100m = panel_state((live[0] + 100_000_000, *live[1:]))
        _, p_999mi, w_999mi, l_999mi = panel_state((live[0] + 999 * 10**3003, *live[1:]))
        self.assertEqual((p_now, l_now[:2]), (5, ["+45 stars", "+70 PRs"]))
        self.assertEqual((p_100m, l_100m), (30, ["+28 stars", "+44 PRs"]))  # and no commits, which are no use any more
        self.assertEqual((p_999mi, w_999mi, l_999mi), (p_100m, w_100m, l_100m))
        self.assertGreater(w_100m, w_now)
        # 999 Millillion of every stat reaches Grade S cleanly with zero OverflowError
        self.assertEqual(pa.readme_rank(*(999 * 10**3003,) * 6), "S")

        # 3) Live + 68 PRs snaps commits to a small number and uses singular "+1 star", "+1 issue", "+1 follower"
        _, p_68, _, l_68 = panel_state((live[0], live[1] + 68, *live[2:]))
        self.assertEqual(p_68, 99)
        self.assertEqual(l_68[:5], ["+1 star", "+1 issue", "+1 follower", "+2 PRs", "+58 commits"])

        # 4) Huge existing count (12.1B stars) must not stall at 1 ULP and falsely return +999 Centillion
        near_s_12_1b = (4295, 10**6, 10**6, 10**6, 100 + 12_100_000_000, 542)
        self.assertEqual(pa.rank_needs(near_s_12_1b, 4, 1), 79_758_695)
        _, _, _, l_near = panel_state(near_s_12_1b)
        self.assertIn("+79.8 Million stars", l_near)
        self.assertIn("+1 commit", l_near)
        self.assertIn("+1 follower", l_near)

        # 5) Displayed 0% (even when score is 0.2% inside the band) must render an empty 0.0px progress bar
        for score, exp_pct, exp_w in [(62.46, 0, 0.0), (62.37, 1, 6.0)]:
            with patch.object(pa, "rank_score", return_value=score), contextlib.redirect_stdout(io.StringIO()):
                b = []
                pa.rank_panel(b, 196, "B", live)
            svg = "".join(b)
            self.assertEqual(int(re.search(r'class="score progress"[^>]*>(\d+)%<', svg).group(1)), exp_pct)
            self.assertEqual(float(re.search(r'class="bar-fill"[^>]*width="([\d.]+)"', svg).group(1)), exp_w)

    def test_rank_needs_finite_vs_never(self):
        zero = (0,) * 6
        # Stars and followers approach their cap slowly, so the amount can grow without limit...
        tiny = [pa.rank_needs((10**6,) * 4 + (0, 10**18), 4, limit) for limit in (1, 1e-3, 1e-6, 1e-9)]
        self.assertEqual(tiny, sorted(tiny))
        self.assertGreater(tiny[-1], 10**12)  # trillions of stars for the last sliver
        # ...but commits, PRs, issues and reviews halve their remaining gap every median, so they hit
        # the float ceiling quickly: either a modest number or never
        self.assertLess(pa.rank_needs(zero, 0, 100 * (1 - 2 / 12) + 1e-9), 60_000)
        # Floats round 2^-49.5 away, so the full 2 points land at ~49k commits (same as the real card's JS)...
        self.assertLess(pa.rank_needs(zero, 0, 100 * (1 - 2 / 12)), 60_000)
        self.assertIsNone(pa.rank_needs(zero, 0, 100 * (1 - 2 / 12) - 1e-9))  # ...but anything past them: never
        self.assertLess(pa.rank_needs(zero, 1, 100 * (1 - 3 / 12) + 1e-9), 3_000)
        self.assertIsNone(pa.rank_needs(zero, 4, 50))  # stars alone top out at 4 of the 6 points B+ needs
        self.assertIsNone(pa.rank_needs((10**9,) * 6, 4, 0))  # a score of 0 is never reached
        self.assertEqual(pa.rank_needs((-50, -5, -5, -5, -5, -5), 4, 87.5), pa.rank_needs(zero, 4, 87.5) + 5)

    def test_rank_hint_number_format(self):
        fmt = lambda n: pa.compact_number(n, threshold=1_000_000)
        self.assertEqual(fmt(601), "601")
        self.assertEqual(fmt(999_999), "999,999")  # full digits below a million
        self.assertEqual(fmt(1_000_000), "1 Million")
        self.assertEqual(fmt(100 * 10**9), "100 Billion")
        self.assertEqual(fmt(900 * 10**12), "900 Trillion")
        self.assertEqual(fmt(5 * 10**15), "5 Quadrillion")
        self.assertEqual(fmt(819 * 10**18), "819 Quintillion")
        self.assertEqual(fmt(999 * 10**21), "999 Sextillion")
        self.assertEqual(fmt(3 * 10**24), "3 Septillion")
        self.assertEqual(fmt(4 * 10**27), "4 Octillion")
        self.assertEqual(fmt(7 * 10**30), "7 Nonillion")
        self.assertEqual(fmt(2 * 10**33), "2 Decillion")
        self.assertEqual(fmt(10**36), "1 Undecillion")
        self.assertEqual(fmt(600 * 10**303), "600 Centillion")
        self.assertEqual(fmt(999 * 10**3003), "999 Millillion")
        self.assertEqual(fmt(12_179_758_695), "12.2 Billion")

    def test_rank_progress_outliers(self):
        def shown(rank, score):
            with patch.object(pa, "rank_score", return_value=score), contextlib.redirect_stdout(io.StringIO()):
                body = []
                pa.rank_panel(body, 196, rank, (0, 0, 0, 0, 0, 0))
            return int(re.search(r'class="score progress"[^>]*>(\d+)%<', "".join(body)).group(1))

        cases = [
            ("C", 100, 0),            # nothing at all: the very start of C
            ("B", 62.5, 0),           # exactly on the B line counts as B, at 0% of the band
            ("B-", 75, 0),            # exactly on the B- line
            ("B", 62.5 - 1e-9, 0),    # a hair past the line still reads 0%
            ("B", 50 + 1e-9, 99),     # a hair short of B+ reads 99, never 100
            ("B", 50 + 12.5 * 0.5, 50),
            ("B", 50, 99),            # out-of-band scores clamp instead of overflowing
            ("B", 80, 0),
            ("S", 1, 0),              # S runs from 1 toward 0
            ("S", 0.5, 50),
            ("S", 0.005, 99),         # still shows "Top 0.01%"
        ]
        for rank, score, expected in cases:
            with self.subTest(rank=rank, score=score):
                self.assertEqual(shown(rank, score), expected)
        # The grade flips exactly on each line (<=), so a panel never sees a score outside its band
        for limit, grade in pa.RANK_LEVELS:
            with self.subTest(limit=limit), patch.object(pa, "rank_score", return_value=limit):
                self.assertEqual(pa.readme_rank(), grade)

    def test_real_amounts_are_sorted_and_stay_below_a_quintillion(self):
        names = {pa.infinite_number.get_full_name_from_exponent(exponent): exponent for exponent in range(3, 3006, 3)}

        def shown(counts):
            """Every line on the card as the exponent of its size, top to bottom."""
            body, rank = [], pa.readme_rank(*counts)
            with contextlib.redirect_stdout(io.StringIO()):
                pa.rank_panel(body, 196, rank, counts)
            lines = re.findall(r'class="comparison[^"]*" text-anchor="start"[^>]*>\+([\d.,]+)(?: ([A-Z]\w+llion))? ', "".join(body))
            self.assertTrue(lines, counts)
            quest = re.search(r">Or a quest: do all (\d)<", "".join(body))
            if quest:  # sorted on its own, so it's checked on its own
                first = len(lines) - int(quest[1])
                amounts = [int(n.replace(",", "")) for n, _ in lines[first:first + int(quest[1])]]
                self.assertEqual(amounts, sorted(amounts), counts)
                del lines[first:first + int(quest[1])]
            return [names[name] + len(n.split(".")[0]) if name else len(n) for n, name in lines]

        # Stars and followers close in on a limit without ever reaching it, so the biggest real numbers come from
        # profiles where that limit is exactly the next grade. These are tuned to it, then nudged one step at a time.
        rng, medians, biggest = random.Random(3), (1000, 50, 25, 2, 50, 10), 0
        limits = [limit for limit, _ in pa.RANK_LEVELS[:-1]] + [pa.TOP_ZERO]
        profiles = [tuple(rng.choice((0, 1, 5, 40, 700, 10**5, 10**9)) for _ in range(6)) for _ in range(400)]
        while len(profiles) < 1200:
            counts = [int(median * 10 ** rng.uniform(-2, 3)) for median in medians]
            limit, i = rng.choice(limits), rng.choice((4, 5))
            at = lambda other: pa.rank_score(*(10**40 if k == i else other if k == 9 - i else n for k, n in enumerate(counts)))
            if at(0) <= limit or at(10**30) > limit:
                continue
            low, high = 0, 10**30
            while low < high:
                middle = (low + high) // 2
                low, high = (low, middle) if at(middle) <= limit else (middle + 1, high)
            counts[i] = rng.choice((0, 10 ** rng.randrange(12)))
            for nudge in range(3):
                counts[9 - i] = low + nudge
                profiles.append(tuple(counts))
        for counts in profiles:
            if pa.conquered(pa.readme_rank(*counts), counts):
                continue
            real = shown(counts)
            self.assertEqual(real, sorted(real), counts)
            biggest = max([biggest, *real])
        self.assertGreater(biggest, 12)  # the tuning really gets to absurd amounts...
        self.assertLessEqual(biggest, 18)  # ...and they stay under 10^18

    def test_rank_mix_is_just_enough_to_read_top_zero(self):
        rng = random.Random(7)
        for _ in range(150):
            counts = [int(median * 10 ** rng.uniform(0, 5)) for median in (1000, 50, 25, 2, 50, 10)]
            if pa.rank_score(*counts) <= pa.TOP_ZERO:
                continue
            with self.subTest(counts=counts):
                more = [extra or 0 for extra in pa.rank_mix(counts, pa.TOP_ZERO)]
                score = pa.rank_score(*(count + extra for count, extra in zip(counts, more)))
                self.assertEqual(f"{score:.2f}", "0.00")
                self.assertGreater(score, pa.TOP_ZERO * .8)  # nothing much to spare

    def test_a_single_stat_that_reaches_top_zero_is_enough(self):
        body = []
        with contextlib.redirect_stdout(io.StringIO()) as log:
            pa.rank_panel(body, 196, "S", (1154238, 3716, 1814, 3414, 47467, 92748))
        self.assertIn("needs +358,829 stars\n", log.getvalue())
        self.assertRegex("".join(body), r">\+358,829 stars</text><text [^>]*>This alone reaches top 0.00%<")

    def test_every_stat_conquered_unlocks_the_hidden_card(self):
        today = date(2026, 12, 16)

        def card(*counts):
            with contextlib.redirect_stdout(io.StringIO()):
                pa.render_rank_streak({today: 3}, date(2018, 9, 9), today, pa.readme_rank(*counts), counts)
            return _parse_svg(Path("images/metrics-activity.svg")), Path("images/metrics-activity.svg").read_text(encoding="utf8")

        conquered = (239426, 2582, 4719, 4539, 1091240, 84781)  # @sindresorhus in December 2026
        root, svg_text = card(*conquered)
        for text in ("CONQUEROR  ·  EVERY STAT MAXED", "Top 0.00% reached", "100%", "Top 0.00%"):
            self.assertIn(f">{text}<", svg_text)
        self.assertEqual(re.findall(r'class="comparison t\d"[^>]*>([^<]+)<', svg_text),
                         [f"999 Femtillion {stat}" for stat in ("stars", "PRs", "commits", "issues", "reviews", "followers")])
        self.assertEqual(pa.infinite_number.format_readable_sci(999, 3 * 10**15 + 3), "999 Femtillion")  # a real name
        self.assertIn("top 0.00% reached", root.findtext("{http://www.w3.org/2000/svg}title"))
        self.assertIn(">Grade S<tspan class=\"crown\"> ★</tspan><", svg_text)
        self.assertIn("(Conqueror)", svg_text)
        self.assertNotIn("mythic", svg_text.lower())
        self.assertEqual(svg_text.count('<g class="dance">'), 6)
        # Everything that moves waits for someone who doesn't mind; mythic()'s own sweep is tested above
        still, moving = svg_text.split("@media (prefers-reduced-motion: no-preference)")
        self.assertNotIn("animation:", still)
        self.assertEqual(re.findall(r"animation: (\w+)", moving.split("</style>")[0]), ["flow", "comet", "twinkle"])
        ids = re.findall(r' id="([^"]+)"', svg_text)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertLessEqual(set(re.findall(r"url\(#([^)]+)\)", svg_text)), set(ids))
        # It opens exactly when the card starts to read "Top 0.00%", and only then
        need = pa.rank_needs((10**9,) * 4 + (0, 10**9), 4, pa.TOP_ZERO)
        for stars, opened in ((need, True), (need - 1, False)):
            svg_text = card(*(10**9,) * 4, stars, 10**9)[1]
            self.assertEqual(("CONQUEROR" in svg_text, ">Top 0.00%<" in svg_text), (opened, opened))
        self.assertIn("CONQUEROR", card(*(10**3000,) * 6)[1])

    def test_rank_needs_outliers(self):
        zero = (0,) * 6
        self.assertEqual(pa.rank_needs(zero, 4, 100), 0)  # already there: no step needed
        self.assertIsNone(pa.rank_needs(zero, 0, 75))  # commits alone are worth at most 2 of 12 points
        self.assertIsNone(pa.rank_needs((10**9,) * 6, 1, 0))  # a score of 0 is never reached
        needed = pa.rank_needs(zero, 4, 87.5)
        self.assertLessEqual(pa.rank_score(0, 0, 0, 0, needed, 0), 87.5)
        self.assertGreater(pa.rank_score(0, 0, 0, 0, needed - 1, 0), 87.5)

    def test_readme_rank_boundaries_and_extremes(self):
        self.assertEqual(pa.readme_rank(0, 0, 0, 0, 0, 0), "C")
        self.assertEqual(pa.readme_rank(-10, -5, -1, -2, -3, -4), "C")
        huge = 999_000_000_000_000
        self.assertEqual(pa.readme_rank(huge, huge, huge, huge, huge, huge), "S")
        seen = set()
        for scale in (0, 10, 50, 200, 600, 1500, 5000, 50000):
            seen.add(pa.readme_rank(scale, scale // 5, scale // 10, scale // 10, scale // 20, scale // 10))
        self.assertIn("C", seen)
        self.assertIn("S", seen)
        self.assertGreaterEqual(len(seen), 5)

    def test_save_escapes_xml_title(self):
        with tempfile.TemporaryDirectory() as tmp:
            cwd = os.getcwd()
            os.chdir(tmp)
            Path("images").mkdir()
            try:
                pa.save("test.svg", 'Rank <S> & "Quotes"', [], 120)
                root = _parse_svg(Path("images/test.svg"))
                title = root.find("{http://www.w3.org/2000/svg}title")
                self.assertEqual(title.text, 'Rank <S> & "Quotes"')
            finally:
                os.chdir(cwd)


class TestRankStreakRendering(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._cwd = os.getcwd()
        os.chdir(self._tmp.name)
        Path("images").mkdir()

    def tearDown(self):
        os.chdir(self._cwd)
        self._tmp.cleanup()

    def test_all_nine_rank_themes_render_distinct_valid_svgs(self):
        today = date(2026, 4, 6)
        joined = date(2026, 4, 1)
        history = {joined + timedelta(days=i): 3 for i in range(4)}  # a 4-day record, then a fresh 1-day streak
        history[today] = 1
        seen_gradients = set()
        for grade, theme in pa.RANK_THEMES.items():
            gradient, accent, badge, long_col = theme
            pa.render_rank_streak(history, joined, today, grade)
            svg_text = Path("images/metrics-activity.svg").read_text(encoding="utf8")
            _parse_svg(Path("images/metrics-activity.svg"))
            self.assertIn(f"Grade {grade}", svg_text)
            self.assertIn(f"GITHUB README RANK  ·  {pa.TIERS[grade].upper()}", svg_text)
            self.assertIn(gradient[0], svg_text)
            self.assertIn(gradient[1], svg_text)
            self.assertIn(accent, svg_text)
            self.assertIn(f'fill="{badge}"', svg_text)
            self.assertIn(f'fill="{long_col}"', svg_text)  # the record bar wears the tier colour
            seen_gradients.add(gradient)
        self.assertEqual(len(seen_gradients), 9)

    def test_tiers_climb_from_bronze_to_mythic_and_stay_readable(self):
        self.assertEqual([pa.TIERS[g] for g in ("C", "C+", "B-", "B", "B+", "A-", "A", "A+", "S")],
                         ["Bronze", "Gold", "Jade", "Emerald", "Platinum", "Diamond", "Master", "Grandmaster",
                          "Mythic"])
        # Nine clearly different hues, in colour-wheel order so the dial reads as one gradient
        hues = [colorsys.rgb_to_hls(*(int(theme[3][i:i+2], 16) / 255 for i in (1, 3, 5)))[0] * 360
                for theme in pa.RANK_THEMES.values()]
        self.assertEqual(hues, sorted(hues))
        self.assertGreaterEqual(min(b - a for a, b in zip(hues, hues[1:])), 18)
        self.assertEqual(len({theme[3] for theme in pa.RANK_THEMES.values()}), 9)

        def contrast(a, b):
            def luminance(colour):
                rgb = [int(colour[i:i+2], 16) / 255 for i in (1, 3, 5)]
                rgb = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
                return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]
            high, low = sorted((luminance(a), luminance(b)), reverse=True)
            return (high + 0.05) / (low + 0.05)

        grades = list(pa.RANK_THEMES)
        for i, (grade, (gradient, accent, badge, longest)) in enumerate(pa.RANK_THEMES.items()):
            next_grade = grades[i + 1] if i + 1 < len(grades) else grade
            with self.subTest(grade=grade):
                self.assertGreaterEqual(contrast(badge, "#f6f8fa"), 4.5)  # progress text, light card
                self.assertGreaterEqual(contrast("#e3eeff", badge), 4.5)  # grade letter on its active badge
                self.assertGreaterEqual(contrast(accent, "#161b22"), 4.5)  # progress text, dark card
                self.assertGreaterEqual(contrast("#ffffff", gradient[0]), 4.5)  # banner kicker
                self.assertGreaterEqual(contrast("#ffffff", gradient[1]), 3)  # 28px bold "Grade X"
                self.assertGreaterEqual(contrast(longest, "#dce4ed"), 1.5)  # bar stands out from its track
                # Rank progress bar WCAG 2.1 SC 1.4.11 (>= 3.0:1, actually >= 4.5:1) in light and dark modes
                for t in (0.0, 0.5, 1.0):
                    light_fill = pa.mix(badge, pa.RANK_THEMES[next_grade][2], t)
                    dark_fill = pa.mix(accent, pa.RANK_THEMES[next_grade][1], t)
                    self.assertGreaterEqual(contrast(light_fill, "#dce4ed"), 4.5)
                    self.assertGreaterEqual(contrast(light_fill, "#f6f8fa"), 4.5)
                    self.assertGreaterEqual(contrast(dark_fill, "#303b48"), 4.5)
                    self.assertGreaterEqual(contrast(dark_fill, "#161b22"), 4.5)
                # Footer strip icon contrast on recessed strip (light #eef2f6, dark #1d242e)
                self.assertGreaterEqual(contrast(badge, "#eef2f6"), 4.5)
                self.assertGreaterEqual(contrast(accent, "#1d242e"), 4.5)
        # Empty progress bar track border (>= 3.0:1) and redesigned footer strip typography (>= 4.5:1)
        self.assertGreaterEqual(contrast("#7b8794", "#f6f8fa"), 3.0)
        self.assertGreaterEqual(contrast("#6e7b8b", "#161b22"), 3.0)
        self.assertGreaterEqual(contrast("#1f2328", "#eef2f6"), 4.5)
        self.assertGreaterEqual(contrast("#505a66", "#eef2f6"), 4.5)
        self.assertGreaterEqual(contrast("#f0f6fc", "#1d242e"), 4.5)
        self.assertGreaterEqual(contrast("#b2becb", "#1d242e"), 4.5)
        self.assertGreaterEqual(contrast("#59636e", "#f6f8fa"), 4.5)  # .capped light
        self.assertGreaterEqual(contrast("#b2becb", "#161b22"), 4.5)  # .capped dark
        # The hidden card in both themes, also where its pink, blue and violet glows are at their brightest
        for look, text, muted in ((pa.SUMMIT["light"], "#1f2328", "#59636e"), (pa.SUMMIT["dark"], "#f0f6fc", "#b2becb")):
            for glow in (None, "#ff2bd6", "#00d9ff", "#7b2cff"):
                card = pa.mix(look["card"], glow, look["glow"]) if glow else look["card"]
                for colour in (*look["neon"], look["sign"], text, muted):
                    with self.subTest(card=card, colour=colour):
                        self.assertGreaterEqual(contrast(colour, card), 4.5)
            self.assertGreaterEqual(contrast(muted, look["strip"]), 4.5)
            self.assertGreaterEqual(contrast("#e3eeff", look["ink"][0]), 4.5)  # banner kicker
            self.assertGreaterEqual(contrast("#ffffff", look["ink"][1]), 4.5)

    def test_unknown_rank_falls_back_to_jade(self):
        today = date(2026, 4, 6)
        pa.render_rank_streak({today: 1}, today, today, "SSS")
        svg_text = Path("images/metrics-activity.svg").read_text(encoding="utf8")
        _parse_svg(Path("images/metrics-activity.svg"))
        self.assertIn("#1a2e05", svg_text)
        self.assertIn("#4d7c0f", svg_text)
        self.assertIn("UNKNOWN", svg_text)
        self.assertNotIn("sweep", svg_text)

    def test_only_mythic_shines_and_the_shine_respects_reduced_motion(self):
        today = date(2026, 4, 6)
        for grade in pa.RANK_THEMES:
            pa.render_rank_streak({today: 1}, today, today, grade)
            svg_text = Path("images/metrics-activity.svg").read_text(encoding="utf8")
            root = _parse_svg(Path("images/metrics-activity.svg"))
            with self.subTest(grade=grade):
                self.assertEqual('class="sweep"' in svg_text, grade == "S")
                self.assertEqual('stroke="url(#neon)"' in svg_text, grade == "S")
        # S: one animation, switched off for reduced motion, clipped to the card's rounded corners
        self.assertEqual(svg_text.count("animation: sweep"), 1)
        self.assertIn("@media (prefers-reduced-motion: reduce) { .sweep { animation: none; opacity: 0 } }", svg_text)
        self.assertIn(f'<clipPath id="card"><rect width="480" height="{root.attrib["height"]}" rx="14"/>', svg_text)
        self.assertIn("(Mythic)", root.findtext("{http://www.w3.org/2000/svg}title"))

    def test_streak_bars_through_a_record_a_break_and_a_comeback(self):
        today = date(2026, 12, 1)
        gold = pa.RANK_THEMES["B-"][3]

        def bars(streak_days, record_days=12, gap_days=0):
            """A past record of `record_days`, then a current streak of `streak_days` ending today."""
            history = {date(2026, 3, 1) + timedelta(days=i): 1 for i in range(record_days)}
            history.update({today - timedelta(days=gap_days + i): 1 for i in range(streak_days)})
            pa.render_rank_streak(history, date(2026, 1, 1), today, "B-")
            svg_text = Path("images/metrics-activity.svg").read_text(encoding="utf8")
            _parse_svg(Path("images/metrics-activity.svg"))
            return re.findall(r'<rect fill="([^"]+)" x="109"', svg_text), svg_text

        # Day 12 of a 12-day record run: both bars rainbow
        (current, longest), svg_text = bars(12, record_days=0)
        self.assertEqual((current, longest), ("url(#rainbow)", "url(#rainbow)"))
        self.assertEqual(svg_text.count('<linearGradient id="rainbow">'), 1)
        # Next day off: the record keeps 12 in the tier colour, the current streak drops to slate
        self.assertEqual(bars(0, gap_days=2)[0], ["#8995a6", gold])
        # Building back: halfway to the record is halfway from slate to gold
        self.assertEqual(bars(6)[0], [pa.mix("#8995a6", gold, 0.5), gold])
        self.assertEqual(bars(11)[0], [pa.mix("#8995a6", gold, 11 / 12), gold])  # one day short: not yet
        self.assertEqual(bars(12)[0], ["url(#rainbow)", "url(#rainbow)"])  # tying it lights both up again
        self.assertEqual(bars(13)[0], ["url(#rainbow)", "url(#rainbow)"])  # a new record is the longest too
        # Never contributed: no record, no rainbow, empty bars
        (current, longest), svg_text = bars(0, record_days=0)
        self.assertEqual((current, longest), ("#8995a6", gold))
        self.assertNotIn("rainbow", svg_text)
        self.assertEqual(re.findall(r'<rect fill="[^"]+" x="109" y="\d+" width="([\d.]+)"', svg_text), ["0.0", "0.0"])

    def test_streak_header_chip_and_30_day_heatmap(self):
        today = date(2026, 12, 1)

        def card(history):
            with contextlib.redirect_stdout(io.StringIO()):
                pa.render_rank_streak(history, date(2026, 1, 1), today, "B", (2395, 18, 20, 52, 10, 2))
            svg_text = Path("images/metrics-activity.svg").read_text(encoding="utf8")
            _parse_svg(Path("images/metrics-activity.svg"))
            # The chip must stay clear of the "Contribution streak" heading, which ends near x=240
            chip_x = float(re.search(r'<rect class="stat-strip" x="([\d.]+)" y="\d+" width="[\d.]+" height="24"', svg_text)[1])
            self.assertGreaterEqual(chip_x, 245)
            return svg_text

        record = {date(2026, 3, 1) + timedelta(days=i): 1 for i in range(12)}
        svg_text = card({**record, today: 8, today - timedelta(days=1): 2})
        self.assertIn(">11 days to a new record<", svg_text)
        # The heading clears the divider above it by more than the old 5px squeeze
        divider = int(re.search(r'<line x1="18" y1="(\d+)" x2="462" y2="\d+" class="divider"/>', svg_text)[1])
        heading = int(re.search(r'<text x="42" y="(\d+)" class="heading"', svg_text)[1])
        self.assertGreaterEqual(heading - divider - 21, 12)
        # 30 cells in the ember scale (busiest day hottest), 28 empty, today outlined; no GitHub green anywhere
        cells = re.findall(r'<rect x="[\d.]+" y="\d+" width="12" height="12" rx="3" class="([^"]+)"/>', svg_text)
        self.assertEqual(len(cells), 30)
        self.assertEqual(cells[-2:], ["e0", "e3"])
        self.assertEqual(cells.count("track"), 28)
        self.assertNotIn("fill-opacity", svg_text)
        # Legend: quiet, grey for an empty day, four levels, then the palette's word (2 active days is a "meh" month)
        self.assertEqual(re.findall(r'width="10" height="10" rx="2" class="([^"]+)"', svg_text),
                         ["track", "e0", "e1", "e2", "e3"])
        self.assertIn(">quiet<", svg_text)
        self.assertIn(">meh<", svg_text)
        self.assertIn(">2 of 30 days active<", svg_text)
        self.assertEqual(svg_text.count('class="strip-accent-line" stroke-width="1.5"/>'), 1)
        # On a record run the chip celebrates and the flame goes rainbow; with no streak it is cold
        svg_text = card({today - timedelta(days=i): 1 for i in range(13)} | record)
        self.assertIn(">New record!<", svg_text)
        self.assertRegex(svg_text, r'<path transform="[^"]+" fill="url\(#rainbow\)"')
        # Still a new record when today is quiet but the run ended yesterday
        svg_text = card({today - timedelta(days=i): 1 for i in range(1, 14)} | record)
        self.assertIn(">New record!<", svg_text)
        # Matching the old record is a tie, not a new one (the flame still goes rainbow)
        svg_text = card({today - timedelta(days=i): 1 for i in range(12)} | record)
        self.assertIn(">Tied! 1 more day beats it<", svg_text)
        self.assertNotIn("New record", svg_text)
        self.assertRegex(svg_text, r'<path transform="[^"]+" fill="url\(#rainbow\)"')
        # Building up: the flame warms from slate toward the tier colour, same as the current bar
        svg_text = card({today - timedelta(days=i): 1 for i in range(6)} | record)
        warm = pa.mix("#8995a6", pa.RANK_THEMES["B"][3], 6 / 12)
        self.assertIn(f'fill="{warm}" aria-hidden="true"', svg_text)
        svg_text = card(record)
        self.assertIn(">264 days. The repo misses you<", svg_text)
        self.assertRegex(svg_text, r'<path transform="[^"]+" fill="#8995a6"')

    def test_streak_pill_has_a_line_for_every_run_chase_and_silence(self):
        say = pa.streak_status
        for (current, longest, record, quiet), line in {
                (0, 0, False, None): "First commit loading...", (0, 5, False, 2): "On ice. Commit something",
                (0, 5, False, 6): "On ice. Commit something", (0, 5, False, 7): "7 days off. Touching grass?",
                (0, 5, False, 364): "364 days. The repo misses you", (0, 5, False, 365): "1 year off. Send a postcard",
                (0, 5, False, 729): "1 year off. Send a postcard", (0, 5, False, 730): "2 years. Forgot the password?",
                (0, 5, False, 7 * 365): "7 years. Repo in a museum", (0, 5, False, 10 * 366): "10 years. Certified fossil",
                (0, 5, False, 50 * 366): "50 years. Retired with git", (0, 5, False, 100 * 366): "100 years. Git is a myth",
                (1, 1, True, 0): "Day 1. It begins", (1, 1, False, 0): "Tied! 1 more day beats it",
                (29, 29, True, 0): "New record!", (30, 30, True, 0): "30 days! Officially a habit",
                (31, 31, True, 0): "New record! Who are you?", (30, 400, False, 0): "30 days! Officially a habit",
                (1000, 1000, True, 1): "1,000 days! Touch grass", (1, 400, False, 0): "Day 1 again. 400 to go",
                (3, 16, False, 0): "14 days to a new record", (4, 16, False, 0): "Warming up. 13 days to go",
                (8, 16, False, 0): "Over halfway! 9 to go", (12, 16, False, 0): "5 to go. Record sweating",
                (14, 16, False, 0): "3 days left. Record is scared", (15, 16, False, 0): "2 days left. Don't sleep!",
                (16, 16, False, 0): "Tied! 1 more day beats it", (1, 3, False, 0): "Warming up. 3 days to go"}.items():
            with self.subTest(current=current, longest=longest, quiet=quiet):
                self.assertEqual(say(current, longest, record, quiet), line)
        # Nothing it can say is too long for the pill, however long the streak, the chase or the silence
        runs = [*range(1, 800), 1000, 1024, 1337, 2000, 3650, 9999]
        said = {say(0, 5, False, quiet) for quiet in range(0, 300 * 365, 3)} | {say(run, run, True, 0) for run in runs}
        said |= {say(run, best, False, 0) for run in runs[::7] for best in (run, run + 1, run + 2, 2 * run, 3 * run, 5 * run, 9999) if best >= run}
        self.assertLessEqual(max(map(len, said)), 29, max(said, key=len))

    def test_stress_random_histories_match_a_brute_force_streak_count(self):
        import random
        rng = random.Random(2409)
        heights = set()
        for trial in range(300):
            today = date(2026, 12, 14) - timedelta(days=rng.randrange(0, 3000))
            joined = today - timedelta(days=rng.choice([0, 1, 29, 30, 31, 400, 3000]))
            density = rng.random()
            big = rng.choice([1, 50, 10**6, 10**30])
            history = {joined + timedelta(days=i): rng.randint(1, big)
                       for i in range((today - joined).days + 1) if rng.random() < density}
            grade = rng.choice(list(pa.RANK_THEMES))
            pa.render_rank_streak(history, joined, today, grade)
            path = Path("images/metrics-activity.svg")
            svg_text = path.read_text(encoding="utf8")
            root = _parse_svg(path)
            # Brute force: longest run of active days, and the run ending today (or yesterday if today is quiet)
            days = [joined + timedelta(days=i) for i in range((today - joined).days + 1)]
            longest = run = 0
            runs = {}
            for day in days:
                run = run + 1 if history.get(day) else 0
                runs[day] = run
                longest = max(longest, run)
            current = runs.get(today) or runs.get(today - timedelta(days=1), 0)
            with self.subTest(trial=trial, grade=grade):
                self.assertIn(f"current streak {current} days, best {longest} days",
                              root.findtext("{http://www.w3.org/2000/svg}title"))
                cells = re.findall(r'width="12" height="12" rx="3" class="([^"]+)"', svg_text)
                self.assertEqual(len(cells), 30)
                self.assertLessEqual(set(cells), {"track", "e0", "e1", "e2", "e3"})
                window = [today - timedelta(days=29 - i) for i in range(30)]
                self.assertEqual([c != "track" for c in cells], [bool(history.get(d)) for d in window])
                if any(history.get(d) for d in window):
                    self.assertIn("e3", cells)  # the busiest day of the window is always on fire
                _, word, light, dark = pa.heat_palette(sum(bool(history.get(d)) for d in window))
                self.assertIn(pa.heat_style(light, dark), svg_text)
                self.assertIn(f">{word}<", svg_text)
                chip_x = float(re.search(r'class="stat-strip" x="([\d.]+)" y="\d+" width="[\d.]+" height="24"',
                                         svg_text)[1])
                self.assertGreaterEqual(chip_x, 245)
                self.assertNotIn("nan", svg_text.lower().replace("nanillion", ""))
                heights.add(root.attrib["height"])
        self.assertEqual(len(heights), 1)  # without the rank panel the card never changes size

    def test_heat_palettes_heat_up_in_both_themes_and_get_angrier_with_activity(self):
        def luminance(colour):
            rgb = [int(colour[i:i+2], 16) / 255 for i in (1, 3, 5)]
            rgb = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
            return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]

        def saturation(colour):
            return colorsys.rgb_to_hls(*(int(colour[i:i+2], 16) / 255 for i in (1, 3, 5)))[2]

        self.assertEqual([p[0] for p in pa.HEAT_PALETTES], [0, 10, 26])
        for start, word, light, dark in pa.HEAT_PALETTES:
            with self.subTest(palette=word):
                self.assertEqual([luminance(c) for c in light], sorted(map(luminance, light), reverse=True))
                self.assertEqual([luminance(c) for c in dark], sorted(map(luminance, dark)))
                self.assertTrue(set(light + dark).isdisjoint({"#9be9a8", "#40c463", "#30a14e", "#216e39"}))
        # A rare month is dull: every ash colour is far less saturated than any ember or inferno colour
        ash = pa.HEAT_PALETTES[0][2] + pa.HEAT_PALETTES[0][3]
        fiery = [c for p in pa.HEAT_PALETTES[1:] for c in p[2] + p[3]]
        self.assertLess(max(map(saturation, ash)), min(map(saturation, fiery)))
        # Inferno is red: its hottest light-mode level has no green or blue to speak of
        hottest = pa.HEAT_PALETTES[2][2][3]
        self.assertGreater(int(hottest[1:3], 16), 3 * max(int(hottest[3:5], 16), int(hottest[5:7], 16)))

    def test_heatmap_palette_follows_active_days_in_the_last_30(self):
        today = date(2026, 12, 14)
        cases = [(0, "meh"), (1, "meh"), (3, "meh"), (9, "meh"), (10, "on fire"), (18, "on fire"),
                 (25, "on fire"), (26, "INFERNO"), (30, "INFERNO")]
        for active_days, word in cases:
            # Spread the active days across the window; the commit count per day doesn't pick the palette
            history = {today - timedelta(days=d): 1 + d % 7 for d in range(0, 30)[:active_days]}
            pa.render_rank_streak(history, date(2018, 9, 9), today, "B")
            svg_text = Path("images/metrics-activity.svg").read_text(encoding="utf8")
            _parse_svg(Path("images/metrics-activity.svg"))
            _, _, light, dark = next(p for p in pa.HEAT_PALETTES if p[1] == word)
            with self.subTest(active_days=active_days):
                self.assertIn(f">{word}<", svg_text)
                self.assertIn(f">{active_days} of 30 days active<", svg_text)
                self.assertIn(pa.heat_style(light, dark), svg_text)
                self.assertEqual(svg_text.count(".e0 {"), 2)  # exactly one palette: light + dark rules
        # 3 commits on 3 days is a meh month; the same 3 days with 1,000 commits each is still meh
        history = {today - timedelta(days=d): 1000 for d in (0, 7, 14)}
        pa.render_rank_streak(history, date(2018, 9, 9), today, "B")
        self.assertIn(">meh<", Path("images/metrics-activity.svg").read_text(encoding="utf8"))
        # Old activity outside the window doesn't count
        history = {today - timedelta(days=30 + d): 5 for d in range(60)}
        pa.render_rank_streak(history, date(2018, 9, 9), today, "B")
        svg_text = Path("images/metrics-activity.svg").read_text(encoding="utf8")
        self.assertIn(">0 of 30 days active<", svg_text)
        self.assertIn(">meh<", svg_text)

    def test_streak_alive_when_yesterday_active_and_today_zero(self):
        today = date(2026, 4, 10)
        joined = date(2026, 4, 1)
        history = {date(2026, 4, 7): 1, date(2026, 4, 8): 2, date(2026, 4, 9): 3}
        pa.render_rank_streak(history, joined, today, "B-")
        svg_text = Path("images/metrics-activity.svg").read_text(encoding="utf8")
        self.assertIn("current streak 3 days, best 3 days", svg_text)
        self.assertIn("Last 10 days · avg", svg_text)
        self.assertIn('>0.60</tspan><tspan class="stat-unit"> / day</tspan>', svg_text)  # 6 over 10 days since joining
        self.assertIn("07 Apr 2026 – 09 Apr 2026", svg_text)

    def test_daily_average_covers_only_the_last_365_days(self):
        today = date(2026, 11, 29)
        history = {date(2020, 1, 1): 1000, today - timedelta(days=364): 365, today: 365}
        pa.render_rank_streak(history, date(2018, 9, 9), today, "B-")
        svg_text = Path("images/metrics-activity.svg").read_text(encoding="utf8")
        self.assertIn("Last 365 days · avg", svg_text)
        self.assertIn('>2.00</tspan><tspan class="stat-unit"> / day</tspan>', svg_text)  # 2020 spike outside window
        self.assertIn("2.00 contributions a day", svg_text)

    def test_streak_broken_two_days_ago(self):
        today = date(2026, 4, 10)
        joined = date(2026, 4, 1)
        history = {date(2026, 4, 5): 2, date(2026, 4, 6): 2, date(2026, 4, 7): 2}
        pa.render_rank_streak(history, joined, today, "B")
        svg_text = Path("images/metrics-activity.svg").read_text(encoding="utf8")
        self.assertIn("current streak 0 days, best 3 days", svg_text)

    def test_streak_zero_contributions_and_joined_after_today(self):
        today = date(2026, 4, 10)
        pa.render_rank_streak({}, date(2026, 4, 12), today, "C")
        svg_text = Path("images/metrics-activity.svg").read_text(encoding="utf8")
        _parse_svg(Path("images/metrics-activity.svg"))
        self.assertIn("current streak 0 days, best 0 days", svg_text)
        self.assertNotIn("Best streak", svg_text)

    def test_singular_day_label_and_huge_contribution_count(self):
        today = date(2026, 4, 10)
        pa.render_rank_streak({today: 999_000_000_000_000}, today, today, "S")
        svg_text = Path("images/metrics-activity.svg").read_text(encoding="utf8")
        _parse_svg(Path("images/metrics-activity.svg"))
        self.assertIn(">1 day<", svg_text)
        self.assertIn("999,000,000,000,000 contributions", svg_text)
        self.assertIn(">999 Trillion</tspan>", svg_text)

        # Past float64 (600 Centillion contributions + 1,234-day streak): no OverflowError, clean headline
        cent_history = {today - timedelta(days=i): 1 for i in range(1234)}
        cent_history[today] = 600 * 10**303
        pa.render_rank_streak(cent_history, date(2015, 1, 1), today, "A+")
        cent_svg = Path("images/metrics-activity.svg").read_text(encoding="utf8")
        _parse_svg(Path("images/metrics-activity.svg"))
        self.assertIn("600 Centillion contributions since 1 Jan 2015", cent_svg)
        self.assertIn(">1,234 days<", cent_svg)
        self.assertIn(">1.6 Centillion</tspan>", cent_svg)


class TestWakaTimeAPIAndSecrets(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._cwd = os.getcwd()
        os.chdir(self._tmp.name)
        Path("images").mkdir()

    def tearDown(self):
        os.chdir(self._cwd)
        self._tmp.cleanup()

    def test_waka_data_sends_bearer_token_and_extracts_data(self):
        captured = {}

        def fake_urlopen(req, timeout=0):
            captured["url"] = req.full_url
            captured["auth"] = req.get_header("Authorization")
            captured["timeout"] = timeout
            return _json_response({"data": {"total_seconds": 420}})

        with patch.object(pa, "urlopen", side_effect=fake_urlopen):
            res = pa.waka_data("all_time_since_today", "waka_secret_test_value")
        self.assertEqual(res, {"total_seconds": 420})
        self.assertEqual(captured["url"], "https://wakatime.com/api/v1/users/current/all_time_since_today")
        self.assertEqual(captured["auth"], "Bearer waka_secret_test_value")
        self.assertEqual(captured["timeout"], 15)

    def test_expired_wakatime_secret_never_leaks_and_renders_clean_svg(self):
        secret = "waka_super_secret_expired_token_999"
        err401 = HTTPError("https://wakatime.com/api/v1/...", 401, "Unauthorized", Message(), None)
        buf = io.StringIO()
        with patch.dict(os.environ, {"WAKATIME_TOKEN": secret}), \
             patch.object(pa, "urlopen", side_effect=err401), \
             patch.object(pa.wakatime_archive, "recent_totals", return_value={"2026-12-25": 14400.0}) as mock_recent, \
             contextlib.redirect_stdout(buf):
            pa.render_wakatime()

        svg_text = Path("images/metrics-wakatime.svg").read_text(encoding="utf8")
        _parse_svg(Path("images/metrics-wakatime.svg"))
        self.assertIn("WakaTime access expired or unauthorized.", svg_text)
        self.assertNotIn('rx="1.8"', svg_text)  # revoked token must not republish archived Neon heatmap
        mock_recent.assert_not_called()
        self.assertNotIn(secret, svg_text)
        self.assertNotIn(secret, buf.getvalue())
        self.assertIn("HTTP 401", buf.getvalue())
        self.assertIn("token may be expired", buf.getvalue())

    def test_waka_optional_handles_http_500_timeout_corrupt_json_and_null_data(self):
        secret = "waka_never_log_me"
        cases = [
            HTTPError("https://wakatime.com", 500, "Server Error", Message(), None),
            HTTPError("https://wakatime.com", 429, "Too Many Requests", Message(), None),
            URLError("dns failed"),
            TimeoutError("timed out"),
        ]
        for exc in cases:
            buf = io.StringIO()
            with patch.object(pa, "urlopen", side_effect=exc), contextlib.redirect_stdout(buf):
                self.assertEqual(pa.waka_optional("stats/all_time", secret, {}), {})
            self.assertNotIn(secret, buf.getvalue())

        # HTTP 200 with corrupt JSON
        with patch.object(pa, "urlopen", return_value=_FakeHTTPResponse(b"{broken json")), \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(pa.waka_optional("stats/all_time", secret, {}), {})

        # HTTP 200 with missing "data" key
        with patch.object(pa, "urlopen", return_value=_json_response({"error": "rate limit"})), \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(pa.waka_optional("stats/all_time", secret, {}), {})

        # HTTP 200 with {"data": null} -> rejected by type check, never crashes caller with NoneType
        with patch.object(pa, "urlopen", return_value=_json_response({"data": None})), \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(pa.waka_optional("summaries?start=a", secret, []), [])

    def test_render_wakatime_missing_and_whitespace_token(self):
        for val in (None, "", "   \n\t  "):
            with patch.dict(os.environ, {} if val is None else {"WAKATIME_TOKEN": val}, clear=False):
                if val is None:
                    os.environ.pop("WAKATIME_TOKEN", None)
                pa.render_wakatime()
            svg_text = Path("images/metrics-wakatime.svg").read_text(encoding="utf8")
            _parse_svg(Path("images/metrics-wakatime.svg"))
            self.assertIn("Waiting for WakaTime access.", svg_text)

    def test_render_wakatime_zero_activity_with_valid_token(self):
        responses = [_json_response({"data": {"total_seconds": 0}}),
                     _json_response({"data": {}}),
                     _json_response({"data": []})]
        with patch.dict(os.environ, {"WAKATIME_TOKEN": "tok"}), \
             patch.object(pa, "urlopen", side_effect=responses):
            pa.render_wakatime()
        svg_text = Path("images/metrics-wakatime.svg").read_text(encoding="utf8")
        _parse_svg(Path("images/metrics-wakatime.svg"))
        self.assertIn("Waiting for recorded coding activity.", svg_text)

    def test_render_wakatime_lagging_cache_falls_back_to_summaries(self):
        """When recent 7-day summaries exceed stale all_time cache, card shows 'or more tracked'."""
        days_payload = [
            {"range": {"date": "2026-11-26"}, "grand_total": {"total_seconds": 0}},
            {
                "range": {"date": "2026-11-27"},
                "grand_total": {
                    "total_seconds": 7200,
                    "ai_input_tokens": 100,
                    "ai_cached_input_tokens": 50,
                    "ai_output_tokens": 25,
                },
                "languages": [{"name": "Python", "total_seconds": 7200}],
            },
            # Corrupt entry inside summaries list should be safely skipped
            {"range": {"date": "2026-11-28"}, "grand_total": None},
        ]
        responses = [
            _json_response({"data": {"total_seconds": 3600}}),
            _json_response({"data": {"total_seconds": 3600}}),
            _json_response({"data": days_payload}),
        ]
        with patch.dict(os.environ, {"WAKATIME_TOKEN": "tok"}), \
             patch.object(pa, "urlopen", side_effect=responses):
            pa.render_wakatime()
        svg_text = Path("images/metrics-wakatime.svg").read_text(encoding="utf8")
        _parse_svg(Path("images/metrics-wakatime.svg"))
        self.assertIn("2h 0m or more tracked", svg_text)
        self.assertIn("27/11/2026", svg_text)
        self.assertIn("Python", svg_text)

    def test_render_wakatime_aggregate_with_recent_tokens_and_new_best_day(self):
        """Aggregate stats present; recent 7-day summary supplies cached tokens and beats best_day."""
        stats_payload = {
            "total_seconds_including_other_language": 36000,
            "start": "2026-01-01T00:00:00Z",
            "end": "2026-11-27T10:00:00Z",
            "best_day": {"date": "2026-06-01", "text": "1h 0m", "total_seconds": 3600},
            "languages": [{"name": "Python", "percent": 100.0}],
            "ai_input_tokens": 1000,
            "ai_output_tokens": 200,
        }
        days_payload = [{
            "range": {"date": "2026-11-27"},
            "grand_total": {
                "total_seconds": 7200,
                "ai_input_tokens": 400,
                "ai_cached_input_tokens": 100,
                "ai_output_tokens": 50,
            },
        }]
        responses = [
            _json_response({"data": {"total_seconds": 36000}}),
            _json_response({"data": stats_payload}),
            _json_response({"data": days_payload}),
        ]
        with patch.dict(os.environ, {"WAKATIME_TOKEN": "tok"}), \
             patch.object(pa, "urlopen", side_effect=responses):
            pa.render_wakatime()
        svg_text = Path("images/metrics-wakatime.svg").read_text(encoding="utf8")
        _parse_svg(Path("images/metrics-wakatime.svg"))
        self.assertIn("10h 0m tracked<", svg_text)
        self.assertIn("Total tokens · 7 days", svg_text)
        self.assertIn("Output tokens · 7 days", svg_text)
        self.assertIn("27/11/2026", svg_text)
        self.assertIn("2h 0m", svg_text)

    def test_render_wakatime_aggregate_with_malformed_dates_and_no_best_day_overwrite(self):
        stats_payload = {
            "total_seconds": 18000,
            "start": "not-a-date",
            "end": "also-bad",
            "best_day": {"date": "2026-06-01", "text": "5h 0m", "total_seconds": 18000},
            "languages": [{"name": "Rust", "percent": 100.0}],
            "ai_cached_input_tokens": 50,
        }
        days_payload = [{
            "range": {"date": "2026-11-27"},
            "grand_total": {"total_seconds": 600},
        }]
        responses = [
            _json_response({"data": {"total_seconds": 18000}}),
            _json_response({"data": stats_payload}),
            _json_response({"data": days_payload}),
        ]
        with patch.dict(os.environ, {"WAKATIME_TOKEN": "tok"}), \
             patch.object(pa, "urlopen", side_effect=responses):
            pa.render_wakatime()
        svg_text = Path("images/metrics-wakatime.svg").read_text(encoding="utf8")
        _parse_svg(Path("images/metrics-wakatime.svg"))
        self.assertNotIn("Recorded breakdown", svg_text)
        self.assertIn("01/06/2026", svg_text)

    def test_heat_and_progress_colours_shift_and_stay_readable(self):
        def contrast(fg, bg):
            def luminance(colour):
                rgb = [int(colour[i:i+2], 16) / 255 for i in (1, 3, 5)]
                rgb = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
                return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]
            high, low = sorted((luminance(fg), luminance(bg)), reverse=True)
            return (high + 0.05) / (low + 0.05)

        backgrounds = {"light": "#f6f8fa", "dark": "#161b22"}  # the card surface in each theme
        for theme, background in backgrounds.items():
            for start, *text in pa.PACE:
                with self.subTest(theme=theme, start=start):
                    self.assertGreaterEqual(contrast(text[theme == "dark"], background), 4.5)
            for grade, shades in pa.NEEDLE.items():
                with self.subTest(theme=theme, needle=grade):
                    self.assertGreaterEqual(contrast(shades[theme == "dark"], background), 3)
            for shade in pa.NEON[theme]:
                with self.subTest(theme=theme, neon=shade):
                    self.assertGreaterEqual(contrast(shade, background), 3)
        for theme, background in backgrounds.items():  # the overload rainbow must stay readable too
            for shade in pa.RAINBOW[theme]:
                with self.subTest(theme=theme, rainbow=shade):
                    self.assertGreaterEqual(contrast(shade, background), 4.5)
        # Rank progress blends this grade's colour into the next one's, readable in both themes
        ladder = ["C", "C+", "B-", "B", "B+", "A-", "A", "A+", "S"]
        for grade, upcoming in zip(ladder, ladder[1:]):
            for t in (0, 0.5, 1):
                light = pa.mix(pa.RANK_THEMES[grade][2], pa.RANK_THEMES[upcoming][2], t)
                dark = pa.mix(pa.RANK_THEMES[grade][1], pa.RANK_THEMES[upcoming][1], t)
                with self.subTest(grade=grade, t=t):
                    self.assertGreaterEqual(contrast(light, backgrounds["light"]), 4.5)
                    self.assertGreaterEqual(contrast(dark, backgrounds["dark"]), 4.5)

    def test_today_gauge_overload_pins_the_needle_and_says_so(self):
        today = date(2026, 11, 30)
        days = [{"range": {"date": (today - timedelta(days=i)).isoformat()}, "grand_total": {"total_seconds": s}}
                for i, s in [(0, 3 * 3600), (1, 3600)]]
        body = []
        pa.waka_today_gauge(body, 118, days, today)
        text = "".join(body)
        self.assertIn("OVERLOAD  ·  300% of average", text)
        self.assertIn('x2="412.0" y2="176.0" class="heat-line"', text)  # stays pinned at 200%
        # Past 200% text and needle go rainbow; the flat needle needs absolute gradient coordinates
        self.assertIn(".heat { fill: url(#heat-text) }", text)
        self.assertIn('id="heat-needle" gradientUnits="userSpaceOnUse" x1="360" y1="176" x2="412" y2="176"', text)
        body = []
        pa.waka_today_gauge(body, 118, [dict(days[0], grand_total={"total_seconds": 2 * 3600}), days[1]], today)
        self.assertNotIn("OVERLOAD", "".join(body))  # exactly 200% isn't yet, but the rainbow starts there
        self.assertIn("heat-text", "".join(body))

    def test_today_needle_colour_follows_the_percentage(self):
        today = date(2026, 11, 30)
        for seconds, shade in ((0, "#b91c1c"), (990, "#b91c1c"), (994, "#b91c1c"), (1000, "#15803d"), (1490, "#15803d"), (1500, "#1d4ed8"),
                               (1990, "#1d4ed8"), (1996, "url(#heat-text)"), (2000, "url(#heat-text)"), (99_000, "url(#heat-text)")):
            with self.subTest(seconds=seconds):
                body = []
                pa.waka_today_gauge(body, 118, [{"range": {"date": str(today - timedelta(days=back))}, "grand_total": {"total_seconds": spent}}
                                                for back, spent in ((0, seconds), (1, 1000))], today)
                svg = "".join(body)
                self.assertIn(f".heat {{ fill: {shade} }}", svg)
                self.assertIn('r="7" class="heat"', svg)  # the hub too
                strokes = re.findall(r'<line [^>]*stroke="([^"]+)"', svg)  # the dial itself never changes
                self.assertEqual([strokes.count(colour) for colour in ("#8995a6", pa.ABOVE_AVERAGE, pa.REDLINE)], [20, 10, 11])

    def test_the_rank_needle_never_has_its_grades_colour(self):
        def hue(colour):
            return colorsys.rgb_to_hls(*(int(colour[i:i+2], 16) / 255 for i in (1, 3, 5)))[0] * 360
        self.assertEqual([*pa.NEEDLE, "S"], list(pa.RANK_THEMES))
        for grade, shades in pa.NEEDLE.items():
            svg = "".join(pa.grade_dial(376, 308, grade, .5))
            self.assertIn(f".aim {{ fill: {shades[0]} }} .aim-line {{ stroke: {shades[0]} }}", svg)
            self.assertNotIn("hub", svg)  # nothing black left
            for shade in shades:
                apart = abs(hue(shade) - hue(pa.RANK_THEMES[grade][3]))
                self.assertGreater(min(apart, 360 - apart), 12, grade)
        for conquered in (False, True):
            svg = "".join(pa.grade_dial(376, 308, "S", 1, conquered=conquered))
            self.assertIn(".aim-line { stroke: url(#aim-needle) }", svg)
            for neon in (pa.NEON["light"][0], pa.NEON["dark"][0], "drop-shadow"):  # S star only; S is the plain rainbow
                self.assertEqual(f"stop-color: {neon} " in svg or f"{neon}(" in svg, conquered)
            self.assertEqual(pa.RAINBOW["light"][0] in svg, not conquered)
            self.assertIn('id="aim-needle" gradientUnits="userSpaceOnUse" x1="376" y1="308"', svg)

    def test_today_gauge_matches_the_wakatime_dashboard(self):
        today = date(2026, 11, 30)

        def day(d, minutes):
            return {"range": {"date": d.isoformat()}, "grand_total": {"total_seconds": minutes * 60}}

        # The dashboard on 30/11 read: Today 1h 15m, 66% of your daily average, 34% decrease.
        # Its 66% compares with the 4 prior active days (454 min, 1h 53m each); an idle day is skipped.
        prior = [day(today - timedelta(days=i), minutes)
                 for i, minutes in [(1, 65), (2, 80), (3, 249), (4, 60), (5, 0)]]
        body = []
        self.assertEqual(pa.waka_today_gauge(body, 118, prior, today), 118)  # no data for today: no gauge
        pa.waka_today_gauge(body, 118, prior + [day(today, 75)], today, datetime(2026, 11, 30, 20, 35))
        text = "".join(body)
        self.assertIn("30/11/2026  ·  as of 20:35", text)
        self.assertIn(">1h 15m<", text)
        self.assertIn("66% of your daily average", text)
        self.assertIn("↓ 34% decrease", text)
        self.assertIn("Daily average 1h 45m", text)  # (454 + 75) / 5 active days, today included

        # The needle reads the same percentage: 0% left, 100% straight up, 200% (and beyond) right
        needle = 'x2="{}" y2="{}" class="heat-line"'
        for minutes, expected, tip in [(0, "↓ 100% decrease", ("308.0", "176.0")),
                                       (113.5, "At your daily average", ("360.0", "124.0")),
                                       (227, "↑ 100% increase", ("412.0", "176.0")),
                                       (999, "↑ 780% increase", ("412.0", "176.0"))]:
            body = []
            pa.waka_today_gauge(body, 118, prior + [day(today, minutes)], today)
            self.assertIn(expected, "".join(body))
            self.assertIn(needle.format(*tip), "".join(body))
        # Beating the average is the good side: ticks and arc are green from 100% (straight up),
        # then the red redline from 150% to 200%
        body = []
        pa.waka_today_gauge(body, 118, prior + [day(today, 75)], today)
        text = "".join(body)
        self.assertEqual(text.count(f'stroke="{pa.ABOVE_AVERAGE}" stroke-width'), 11)  # 10 ticks for 100%..145%, plus the arc
        self.assertEqual(text.count(f'stroke="{pa.REDLINE}" stroke-width'), 12)  # 11 ticks for 150%..200%, plus the arc
        self.assertIn(f'<path d="M360.0 114.0 A62 62 0 0 1 403.8 132.2" fill="none" stroke="{pa.ABOVE_AVERAGE}"', text)
        self.assertIn(f'<path d="M403.8 132.2 A62 62 0 0 1 422.0 176.0" fill="none" stroke="{pa.REDLINE}"', text)
        # A first active day has nothing to compare with: no dial, no percentage
        body = []
        self.assertEqual(pa.waka_today_gauge(body, 118, [day(today, 30)], today), 178)
        self.assertNotIn("daily average", "".join(body))
        self.assertNotIn("needle", "".join(body))

    def test_weekly_time_banner_and_private_projects_hidden(self):
        stats_payload = {
            "total_seconds": 7200,
            # WakaTime once reported this range although tracking began 26/11
            "start": "2026-10-30T17:00:00Z",
            "end": "2026-11-28T16:59:59Z",
            "languages": [{"name": "Python", "percent": 100.0}],
            "projects": [{"name": "wikiepeidia", "percent": 60.0}, {"name": "secret-client-app", "percent": 25.0},
                         {"name": "ANSER_AI_Logistics", "percent": 10.0}, {"name": "28", "percent": 5.0}],
        }
        days_payload = [
            {"range": {"date": "2026-11-25"}, "grand_total": {"total_seconds": 0}},
            {"range": {"date": "2026-11-26"}, "grand_total": {"total_seconds": 3600}},
            {"range": {"date": "2026-11-28"}, "grand_total": {"total_seconds": 3600}},
        ]
        for lifetime in (7200, 720000):
            with self.subTest(lifetime=lifetime), patch.dict(os.environ, {"WAKATIME_TOKEN": "tok"}), \
                 patch.object(pa, "urlopen", side_effect=[_json_response({"data": {"total_seconds": lifetime}}),
                                                          _json_response({"data": dict(stats_payload)}),
                                                          _json_response({"data": days_payload})]):
                pa.render_wakatime({"wikiepeidia", "anser_ai_logistics"})
            svg_text = Path("images/metrics-wakatime.svg").read_text(encoding="utf8")
            self.assertNotIn("Recorded breakdown", svg_text)
            self.assertIn("WAKATIME  ·  ALL TIME", svg_text)
            self.assertNotIn("JOINED", svg_text.upper())
            self.assertNotIn("Coding time · last 7 days", svg_text)
            self.assertIn("wikiepeidia", svg_text)
            self.assertIn("ANSER_AI_Logistics", svg_text)
            self.assertNotIn("secret-client-app", svg_text)
            self.assertNotIn(">28<", svg_text)
            self.assertIn("Other projects", svg_text)
            self.assertIn(">30%<", svg_text)  # private 25% + local folder 5%

    def test_render_wakatime_uses_the_archive_when_wakatime_is_mid_recalculation(self):
        half = {"status": "pending_update", "is_up_to_date": False, "total_seconds": 600}
        good_stats = {"status": "ok", "total_seconds": 436_000, "languages": [{"name": "Python", "percent": 100.0}],
                      "best_day": {"date": "2026-08-27", "text": "23 hrs 48 mins", "total_seconds": 85_680}}
        days = [{"range": {"date": "2026-12-02"}, "grand_total": {"total_seconds": 3600}}]
        older = [{"range": {"date": "2026-08-27"}, "grand_total": {"total_seconds": 85_680}}]
        with patch.dict(os.environ, {"WAKATIME_TOKEN": "tok"}),              patch.object(pa, "urlopen", side_effect=[_json_response({"data": {"total_seconds": 600}}),
                                                      _json_response({"data": half}), _json_response({"data": days}),
                                                      _json_response({"data": older})]) as api,              patch.object(pa.wakatime_archive, "remember", return_value=({"total_seconds": 436_000}, good_stats)),              patch.object(pa.wakatime_archive, "missing_ranges", return_value=[(date(2026, 8, 1), date(2026, 8, 30))]),              patch.object(pa.wakatime_archive, "store_days") as store,              contextlib.redirect_stdout(io.StringIO()):
            pa.render_wakatime()
        svg_text = Path("images/metrics-wakatime.svg").read_text(encoding="utf8")
        self.assertIn("121h 6m tracked<", svg_text)  # the last complete all-time total, not the half-calculated one
        self.assertIn("27/08/2026", svg_text)
        # Older days are copied into the archive range by range
        self.assertIn("summaries?start=2026-08-01&end=2026-08-30", api.call_args_list[3].args[0].full_url)
        store.assert_called_once_with(older, date(2026, 8, 1), date(2026, 8, 30))

    def test_render_wakatime_aggregate_without_start_end_keeps_rendering(self):
        stats_payload = {
            "total_seconds": 18000,
            "languages": [{"name": "Go", "percent": 100.0}],
        }
        responses = [
            _json_response({"data": {"total_seconds": 18000}}),
            _json_response({"data": stats_payload}),
            _json_response({"data": []}),
        ]
        with patch.dict(os.environ, {"WAKATIME_TOKEN": "tok"}), \
             patch.object(pa, "urlopen", side_effect=responses):
            pa.render_wakatime()
        svg_text = Path("images/metrics-wakatime.svg").read_text(encoding="utf8")
        _parse_svg(Path("images/metrics-wakatime.svg"))
        self.assertIn("Go", svg_text)

    def test_render_wakatime_and_archive_history_degrade_when_archive_unavailable(self):
        stats_payload = {
            "total_seconds": 7200,
            "languages": [{"name": "Python", "percent": 100.0}],
        }
        responses = [
            _json_response({"data": {"total_seconds": 7200}}),
            _json_response({"data": stats_payload}),
            _json_response({"data": []}),
        ]
        with patch.dict(os.environ, {"WAKATIME_TOKEN": "tok"}), \
             patch.object(pa, "wakatime_archive", None), \
             patch.object(pa, "urlopen", side_effect=responses), \
             contextlib.redirect_stdout(io.StringIO()):
            pa.render_wakatime()
            pa.archive_history("tok", date(2026, 12, 2))
        svg_text = Path("images/metrics-wakatime.svg").read_text(encoding="utf8")
        _parse_svg(Path("images/metrics-wakatime.svg"))
        self.assertIn("Python", svg_text)


class TestSummaryStatsAndBreakdownEdgeCases(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._cwd = os.getcwd()
        os.chdir(self._tmp.name)
        Path("images").mkdir()

    def tearDown(self):
        os.chdir(self._cwd)
        self._tmp.cleanup()

    def test_cached_tokens_variants(self):
        self.assertEqual(pa.cached_tokens({"ai_cached_input_tokens": 0}), 0)
        self.assertEqual(pa.cached_tokens({"ai_cached_input_tokens": 999_000_000_000_000}), 999_000_000_000_000)
        self.assertEqual(
            pa.cached_tokens({"ai_model_breakdown": [{"cached_input_tokens": 10}, {"cached_input_tokens": 25}]}),
            35,
        )
        self.assertIsNone(pa.cached_tokens({"ai_model_breakdown": [{"cached_input_tokens": 10}, {}]}))
        self.assertIsNone(pa.cached_tokens({}))

    def test_summary_stats_empty_zero_seconds_and_incomplete_cache(self):
        self.assertEqual(pa.summary_stats([]), {"ai_model_line_changes": {}})
        days = [
            {
                "range": {"date": "2026-11-25"},
                "grand_total": {
                    "total_seconds": 0,
                    "ai_input_tokens": 100,
                    "ai_cached_input_tokens": 20,
                },
                "languages": [{"name": "Python", "total_seconds": 0}],
            },
            {
                "range": {"date": "2026-11-26"},
                "grand_total": {
                    "total_seconds": 0,
                    "ai_input_tokens": 200,
                    # Missing cached tokens -> marks cache_complete = False
                },
            },
            {
                "range": {"date": "2026-11-27"},
                "grand_total": {"total_seconds": 0},
            },
        ]
        stats = pa.summary_stats(days)
        self.assertNotIn("ai_cached_input_tokens", stats)
        self.assertNotIn("languages", stats)
        self.assertNotIn("best_day", stats)
        self.assertEqual(stats["ai_input_tokens"], 300)

    def test_999_trillion_tokens_and_100_projects_render_cleanly(self):
        huge = 999_000_000_000_000
        days = [{
            "range": {"date": "2026-11-27"},
            "grand_total": {
                "total_seconds": 36000,
                "ai_additions": huge,
                "ai_deletions": huge,
                "human_additions": 500,
                "human_deletions": 200,
                "ai_sessions": huge,
                "ai_prompt_events_total": huge,
                "ai_input_tokens": huge,
                "ai_cached_input_tokens": huge,
                "ai_output_tokens": huge,
                "ai_model_total_cost": 50_000_000_000.0,
                "ai_model_line_changes": {f"model-{i:03d}": huge - i for i in range(100)},
            },
            "projects": [{"name": f"project-<special>&-{i:03d}-" + "x" * 30, "total_seconds": 1000 - i}
                         for i in range(100)],
            "languages": [{"name": f"Lang-{i:03d}", "total_seconds": 1000 - i} for i in range(100)],
            "editors": [{"name": f"Editor-{i:03d}", "total_seconds": 1000 - i} for i in range(100)],
            "categories": [{"name": f"Cat-{i:03d}", "total_seconds": 1000 - i} for i in range(100)],
            "operating_systems": [{"name": f"OS-{i:03d}", "total_seconds": 1000 - i} for i in range(100)],
        }]
        stats = pa.summary_stats(days)
        self.assertEqual(len(stats["projects"]), 100)
        body = pa.banner("WAKATIME  ·  ALL TIME", "10h 0m tracked")
        with patch.object(pa, "spend_vnd", return_value="1.3 Quadrillion VND"):
            public = {f"project-<special>&-{i:03d}-".casefold() + "x" * 30 for i in range(10)}
            y = pa.waka_breakdown(body, 118, stats,
                                  public_repos=public)
        pa.save("metrics-wakatime.svg", "WakaTime · stress", body, y + 20)

        svg_path = Path("images/metrics-wakatime.svg")
        root = _parse_svg(svg_path)
        svg_text = svg_path.read_text(encoding="utf8")
        self.assertIn("3 Quadrillion", svg_text)
        self.assertIn("999 Trillion", svg_text)
        self.assertIn("1.3 Quadrillion VND", svg_text)
        self.assertIn('class="meta" text-anchor="start">$50,000,000,000<', svg_text)  # USD as WakaTime reports it
        # Whole dollars with ordinary half-up rounding
        for usd, shown in [(89152.30, "$89,152"), (89152.50, "$89,153"), (2.5, "$3"), (0.49, "$0"), (0.5, "$1")]:
            tiles = []
            with patch.object(pa, "spend_vnd", return_value="x VND"):
                pa.waka_breakdown(tiles, 118, {"ai_model_total_cost": usd})
            self.assertIn(f">{shown}<", "".join(tiles))
        # Best day and spend share the first row; sessions then prompts below
        captions = [c for c in ("Best day", "Estimated AI spend", "AI sessions", "AI prompts") if c in svg_text]
        self.assertEqual(captions, sorted(captions, key=svg_text.index))
        self.assertEqual(captions, ["Best day", "Estimated AI spend", "AI sessions", "AI prompts"])
        self.assertNotIn("999,000,000,000,000", svg_text)
        self.assertIn("project-&lt;special&gt;&amp;-004", svg_text)
        self.assertNotIn("project-&lt;special&gt;&amp;-005", svg_text)
        self.assertIn("Other projects", svg_text)
        self.assertIn("model-004", svg_text)
        self.assertNotIn("model-005", svg_text)
        self.assertLess(int(root.attrib["height"]), 1800)

    def test_waka_extreme_centillion_and_millillion_outliers(self):
        """Outlier test: 600 Centillion VND spend, 999 Sextillion prompts, 999 Millillion tokens."""
        from decimal import Decimal
        # 2.4e301 USD * 25,000 VND/USD = 600e303 = 600 Centillion VND
        with patch.object(pa, "urlopen", side_effect=lambda *a, **kw: _json_response({"usd": {"vnd": 25000}})):
            self.assertEqual(pa.spend_vnd(12.5), "312,500 VND")
            self.assertEqual(pa.spend_vnd(Decimal("2.4e301")), "600 Centillion VND")
            # Past int_max_str_digits (int) and past Decimal default Emax (1e2999999)
            self.assertEqual(pa.spend_vnd(4 * 10**5000), "10 Milliseptensexagintasescentillion VND")
            self.assertEqual(pa.spend_vnd(Decimal("4e2999999")), "10 Micrillion VND")
        self.assertEqual(pa.spend_vnd(float("nan")), "0 VND")
        self.assertEqual(pa.spend_vnd(Decimal("NaN")), "0 VND")
        self.assertEqual(pa.spend_vnd(Decimal(0)), "0 VND")

        stats = {
            "ai_model_total_cost": Decimal("2.4e301"),
            "ai_sessions": 999 * 10**21,
            "ai_prompt_events_total": 600 * 10**303,
            "ai_input_tokens": 333 * 10**3003,
            "ai_cached_input_tokens": 333 * 10**3003,
            "ai_output_tokens": 333 * 10**3003,
            "ai_additions": 600 * 10**303,
            "ai_deletions": 0,
            "human_additions": 100,
            "human_deletions": 0,
        }
        body = pa.banner("WAKATIME  ·  ALL TIME", "999h 0m tracked")
        with patch.object(pa, "urlopen", return_value=_json_response({"usd": {"vnd": 25000}})):
            y = pa.waka_breakdown(body, 118, stats)
        pa.save("metrics-wakatime.svg", "WakaTime · centillion outlier", body, y + 20)
        svg_text = Path("images/metrics-wakatime.svg").read_text(encoding="utf8")
        _parse_svg(Path("images/metrics-wakatime.svg"))
        self.assertIn(">600 Centillion VND<", svg_text)
        self.assertIn(">$24 Novemnonagintillion<", svg_text)
        self.assertIn(">999 Sextillion<", svg_text)
        self.assertIn(">999 Millillion<", svg_text)
        # Bar track shrinks below 145px to leave clean room for "600 Centillion" on the right
        self.assertIn('width="103" height="8"', svg_text)

        # Ultra-long Tier 2 stress test: bars shift left (x=152) and long tiles/levers clamp via textLength
        tier2_stats = {
            "ai_model_total_cost": 5 * 10**15000,
            "ai_sessions": Decimal("1e2999999"),
            "ai_model_line_changes": {
                "tier2-ceiling": Decimal("1e2999999"),
                "gpt-5.4": 5 * 10**15000,
            },
        }
        t2_body = []
        with patch.object(pa, "spend_vnd", return_value="10 Milliseptensexagintasescentillion VND"):
            pa.waka_breakdown(t2_body, 118, tier2_stats)
        t2_svg = "\n".join(t2_body)
        self.assertIn('x="152"', t2_svg)
        self.assertIn('textLength="208" lengthAdjust="spacingAndGlyphs"', t2_svg)
        self.assertIn('textLength="240" lengthAdjust="spacingAndGlyphs"', t2_svg)
        self.assertIn("Novemnonagintanongentimillioctononagintanongentillion", t2_svg)

        rank_body = []
        with patch.object(pa, "rank_needs", side_effect=[5 * 10**15000, Decimal("1e2999999"), 10, None, None, None]):
            pa.rank_panel(rank_body, 196, "A+", (5000, 100, 2, 0, 200, 50))
        rank_svg = "\n".join(rank_body)
        # 47-char lever fits naturally (~250px < 264px) without stretching; 63-char Tier-2 ceiling shrinks to 264px
        self.assertIn('class="comparison progress xtight" text-anchor="start">+5 Quadrimillinovemnonagintanongentillion stars<', rank_svg)
        self.assertIn('textLength="264" lengthAdjust="spacingAndGlyphs">+100 Novemnonagintanongentimillioctononagintanongentillion PRs<', rank_svg)

        # Mega-overload today gauge (1s yesterday vs 10h today = 3.6 Million%) + NaN prior day & Decimal("1e2999999") sums
        today = date(2026, 12, 8)
        mega_days = [
            {"range": {"date": (today - timedelta(days=2)).isoformat()}, "grand_total": {"total_seconds": float("nan")}},
            {"range": {"date": (today - timedelta(days=1)).isoformat()}, "grand_total": {"total_seconds": 1}},
            {"range": {"date": today.isoformat()}, "grand_total": {"total_seconds": 36000}},
        ]
        gauge_body = pa.banner("WAKATIME  ·  ALL TIME", pa.duration(999 * 10**12) + " tracked")
        pa.waka_today_gauge(gauge_body, 118, mega_days, today)
        gauge_svg = "\n".join(gauge_body)
        self.assertIn("277.5 Billion hrs tracked", gauge_svg)
        self.assertIn("OVERLOAD  ·  3.6 Million% of average", gauge_svg)
        self.assertIn('textLength="216" lengthAdjust="spacingAndGlyphs"', gauge_svg)
        self.assertIn("↑ 3.6 Million% increase", gauge_svg)

        nan_dec_stats = {
            "ai_input_tokens": Decimal("1e2999999"),
            "ai_cached_input_tokens": 1,
            "ai_output_tokens": 1,
            "ai_additions": Decimal("1e2999999"),
            "ai_deletions": 1,
            "human_additions": 10,
            "human_deletions": 5,
            "languages": [{"name": "NaNLang", "percent": float("nan")}, {"name": "Python", "percent": 100.0}],
        }
        nan_body = []
        pa.waka_breakdown(nan_body, 118, nan_dec_stats)
        nan_svg = "\n".join(nan_body)
        self.assertNotIn("nan", nan_svg.lower().replace("nanlang", ""))
        self.assertIn(">0%<", nan_svg)
        self.assertIn('width="0.0"', nan_svg)

    def test_other_language_goes_last_after_the_top_five(self):
        names = ["Markdown", "Other", "Python", "JSON", "Git Config", "YAML", "Rust"]
        stats = {"languages": [{"name": n, "percent": 50 - 5 * i} for i, n in enumerate(names)]}
        body = []
        pa.waka_breakdown(body, 118, stats)
        shown = re.findall(r'<text x="16" y="\d+" class="" text-anchor="start">([^<]+)<', "".join(body))
        self.assertEqual(shown, ["Markdown", "Python", "JSON", "Git Config", "YAML", "Other"])

    def test_waka_breakdown_minimal_malformed_best_day_and_bar_clamping(self):
        body = []
        stats = {
            "best_day": {"date": "bad-date", "text": "1h"},
            "ai_prompt_events_total": 7,
            "ai_model_line_changes": {"zero-model": 0},
        }
        y = pa.waka_breakdown(body, 118, stats)
        self.assertGreater(y, 118)
        self.assertNotIn("Best day", "\n".join(body))

        # Unknown bar heading & percent clamping (-50 -> 0.0, 200 -> 145.0)
        bars_body = []
        pa.waka_bars(bars_body, 100, "Custom section", [("Neg", -50, "0%"), ("Over", 200, "200%")])
        joined_bars = "\n".join(bars_body)
        self.assertIn('fill="#8175d6"', joined_bars)
        self.assertIn('width="0.0"', joined_bars)
        self.assertIn('width="145.0"', joined_bars)

    def test_spend_vnd_zero_nonpositive_rate_fallback_and_unavailable(self):
        self.assertEqual(pa.spend_vnd(0), "0 VND")
        # First mirror returns rate <= 0, second mirror returns valid rate
        with patch.object(pa, "urlopen", side_effect=[
            _json_response({"usd": {"vnd": 0}}),
            _json_response({"usd": {"vnd": 25000}}),
        ]):
            self.assertEqual(pa.spend_vnd(2), "50,000 VND")

        with patch.object(pa, "urlopen", side_effect=[URLError("down"), _FakeHTTPResponse(b"not-json")]), \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(pa.spend_vnd(2), "Unavailable")


class TestGitHubQueriesAndMain(unittest.TestCase):
    def test_profile_rank_happy_path_filters_private_stars(self):
        user_payload = {
            "data": {
                "user": {
                    "createdAt": "2018-09-09T12:34:56Z",
                    "followers": {"totalCount": 50},
                    "pullRequests": {"totalCount": 20},
                    "issues": {"totalCount": 15},
                    "contributionsCollection": {"totalPullRequestReviewContributions": 10},
                }
            }
        }
        commits_payload = {"incomplete_results": False, "total_count": 500}
        repos_pages = [[
            {"stargazers_count": 30, "private": False},
            {"stargazers_count": 9999, "private": True},
        ]]
        with patch.object(pa.subprocess, "check_output", side_effect=[
            json.dumps(user_payload).encode(),
            json.dumps(commits_payload).encode(),
            json.dumps(repos_pages).encode(),
        ]):
            joined, rank, counts = pa.profile_rank("wikiepeidia")
        self.assertEqual(joined, date(2018, 9, 9))
        self.assertEqual(counts, (500, 20, 15, 10, 30, 50))  # commits, PRs, issues, reviews, public stars, followers
        self.assertIn(rank, pa.RANK_THEMES)
        # Private 9999 stars must not inflate rank to S
        self.assertNotEqual(rank, "S")

    def test_gh_retries_api_timeouts_then_gives_up(self):
        timeout = pa.subprocess.CalledProcessError(1, ["gh", "api"], stderr=b"gh: HTTP 504: Gateway Timeout\n")
        with patch.object(pa.subprocess, "check_output", side_effect=[timeout, b'{"ok": 1}']) as call, \
             patch.object(pa.time, "sleep") as sleep, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(pa.gh("graphql"), {"ok": 1})
        self.assertEqual(call.call_count, 2)
        sleep.assert_called_once_with(10)
        with patch.object(pa.subprocess, "check_output", side_effect=[timeout] * 3) as call, \
             patch.object(pa.time, "sleep") as sleep, contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(pa.subprocess.CalledProcessError):
                pa.gh("graphql")
        self.assertEqual(call.call_count, 3)
        self.assertEqual(sleep.call_count, 2)

    def test_gh_fails_fast_on_non_retryable_errors_without_leaking_stderr(self):
        cases = (
            b"gh: Bad credentials (HTTP 401)\n",
            b"gh: Resource not accessible (HTTP 403)\n",
            b"gh: API rate limit exceeded (HTTP 403)\n",
            b"gh: Not Found (HTTP 404) https://api.github.com/repos/owner/secret-private-repo\n",
            b"gh: Validation Failed (HTTP 422)\n",
            b"gh: Too Many Requests (HTTP 429)\n",
            b"gh: Too Many Requests (HTTP 429)\nRetry-After: 300\n",
            b"gh: Please retry after 2 minutes (HTTP 429)\n",
            b"gh: API rate limit already exceeded for user ID 123\n",
        )
        for stderr in cases:
            err = pa.subprocess.CalledProcessError(1, ["gh", "api"], stderr=stderr)
            buf = io.StringIO()
            with self.subTest(stderr=stderr), \
                 patch.object(pa.subprocess, "check_output", side_effect=[err, b'{"ok": 1}']) as call, \
                 patch.object(pa.time, "sleep") as sleep, contextlib.redirect_stdout(buf):
                with self.assertRaises(pa.subprocess.CalledProcessError):
                    pa.gh("graphql", attempts=3)
            self.assertEqual(call.call_count, 1)
            sleep.assert_not_called()
            self.assertNotIn("secret-private-repo", buf.getvalue())
            self.assertIn("not retrying", buf.getvalue())

    def test_gh_honors_header_only_retry_after_on_429_403_and_503(self):
        future_http_date = format_datetime(datetime.now(timezone.utc) + timedelta(seconds=12), usegmt=True)
        header_cases = (
            (
                b"HTTP/2.0 429 Too Many Requests\nRetry-After: 7\n\n{\"message\":\"Too Many Requests\"}",
                b"gh: Too Many Requests (HTTP 429)\n",
                7,
            ),
            (
                b"HTTP/2.0 403 Forbidden\nRetry-After: 5\n\n{\"message\":\"You have exceeded a secondary rate limit\"}",
                b"gh: You have exceeded a secondary rate limit (HTTP 403)\n",
                5,
            ),
            (
                b"HTTP/2.0 503 Service Unavailable\nRetry-After: 4\n\n{\"message\":\"Service Unavailable\"}",
                b"gh: Service Unavailable (HTTP 503)\n",
                4,
            ),
            (
                f"HTTP/2.0 429 Too Many Requests\nRetry-After: {future_http_date}\n\n{{\"message\":\"Too Many Requests\"}}".encode(),
                b"gh: Too Many Requests (HTTP 429)\n",
                None,  # dynamic delta <= 15s
            ),
            # Page 1 body contains misleading "Retry-After: 999"; failing page 2 has the real Retry-After: 3 header.
            (
                b"HTTP/2.0 200 OK\n\n[{\"desc\":\"Retry-After: 999\"}]\n"
                b"HTTP/2.0 429 Too Many Requests\nRetry-After: 3\n\n{\"message\":\"Too Many Requests\"}",
                b"gh: Too Many Requests (HTTP 429)\n",
                3,
            ),
        )
        ok_resp = b"HTTP/2.0 200 OK\nContent-Type: application/json\n\n{\"ok\": 1}"
        for output, stderr, expected_delay in header_cases:
            err = pa.subprocess.CalledProcessError(1, ["gh", "api"], output=output, stderr=stderr)
            with self.subTest(stderr=stderr, expected_delay=expected_delay), \
                 patch.object(pa.subprocess, "check_output", side_effect=[err, ok_resp]) as call, \
                 patch.object(pa.time, "sleep") as sleep, contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(pa.gh("graphql", attempts=2), {"ok": 1})
            self.assertEqual(call.call_count, 2)
            self.assertEqual(sleep.call_count, 1)
            actual = sleep.call_args.args[0]
            if expected_delay is not None:
                self.assertEqual(actual, expected_delay)
            else:
                self.assertTrue(1 <= actual <= 15, actual)

        # 503 with Retry-After > 60s fails fast instead of retrying in 10s
        long_503 = pa.subprocess.CalledProcessError(
            1, ["gh", "api"],
            output=b"HTTP/2.0 503 Service Unavailable\nRetry-After: 120\n\n{\"message\":\"Maintenance\"}",
            stderr=b"gh: Maintenance (HTTP 503)\n",
        )
        with patch.object(pa.subprocess, "check_output", side_effect=[long_503, ok_resp]) as call, \
             patch.object(pa.time, "sleep") as sleep, contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(pa.subprocess.CalledProcessError):
                pa.gh("graphql", attempts=3)
        self.assertEqual(call.call_count, 1)
        sleep.assert_not_called()

    def test_gh_parses_included_headers_and_preserves_slurp_pagination(self):
        multi = (
            b"HTTP/2.0 200 OK\r\nContent-Type: application/json\r\n\r\n"
            b"[{\"note\": \"HTTP/1.1 200 OK\\n\\ninside json\"}]\n"
            b"HTTP/2.0 200 OK\r\nContent-Type: application/json\r\n\r\n"
            b"[{\"note\": \"page2\"}]\n"
        )
        with patch.object(pa.subprocess, "check_output", return_value=multi) as call:
            pages = pa.gh("--paginate", "--slurp", "users/wikiepeidia/repos?per_page=100")
        cmd = call.call_args.args[0]
        self.assertIn("--include", cmd)
        self.assertNotIn("--slurp", cmd)
        self.assertEqual(pages, [[{"note": "HTTP/1.1 200 OK\n\ninside json"}], [{"note": "page2"}]])

    @unittest.skipUnless(shutil.which("gh"), "gh CLI required to verify real header-only HTTP responses")
    def test_gh_cli_real_http_headers_and_pagination(self):
        hits = {}

        class FixtureHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send(self, code, payload, extra_headers=()):
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                for k, v in extra_headers:
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(json.dumps(payload).encode())

            def do_GET(self):
                path = self.path.split("?")[0]
                hits[path] = hits.get(path, 0) + 1
                n = hits[path]
                if path == "/429":
                    if n == 1:
                        self._send(429, {"message": "Too Many Requests"}, [("Retry-After", "7")])
                    else:
                        self._send(200, {"recovered": "429"})
                elif path == "/403-rl":
                    if n == 1:
                        self._send(403, {"message": "You have exceeded a secondary rate limit"}, [("Retry-After", "5")])
                    else:
                        self._send(200, {"recovered": "403"})
                elif path == "/503":
                    if n == 1:
                        self._send(503, {"message": "Service Unavailable"}, [("Retry-After", "4")])
                    else:
                        self._send(200, {"recovered": "503"})
                elif path == "/403-perm":
                    self._send(403, {"message": "Resource not accessible by integration"})
                elif path == "/page1":
                    self._send(
                        200,
                        [{"page": 1, "note": "Retry-After: 999"}],
                        [("Link", f'<http://127.0.0.1:{self.server.server_port}/page2>; rel="next"')],
                    )
                elif path == "/page2":
                    if n == 1:
                        self._send(429, {"message": "Too Many Requests"}, [("Retry-After", "3")])
                    else:
                        self._send(200, [{"page": 2}])
                else:
                    self._send(404, {"message": "Not Found"})

        server = http.server.HTTPServer(("127.0.0.1", 0), FixtureHandler)
        port = server.server_port
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with patch.dict(os.environ, {"GH_TOKEN": "test-token"}), \
                 patch.object(pa.time, "sleep") as sleep, \
                 contextlib.redirect_stdout(io.StringIO()):
                for route, expected_delay, expected in (
                    ("/429", 7, {"recovered": "429"}),
                    ("/403-rl", 5, {"recovered": "403"}),
                    ("/503", 4, {"recovered": "503"}),
                ):
                    sleep.reset_mock()
                    self.assertEqual(pa.gh(f"http://127.0.0.1:{port}{route}", attempts=2), expected)
                    sleep.assert_called_once_with(expected_delay)

                sleep.reset_mock()
                with self.assertRaises(pa.subprocess.CalledProcessError):
                    pa.gh(f"http://127.0.0.1:{port}/403-perm", attempts=3)
                self.assertEqual(hits["/403-perm"], 1)
                sleep.assert_not_called()

                sleep.reset_mock()
                pages = pa.gh("--paginate", "--slurp", f"http://127.0.0.1:{port}/page1", attempts=2)
                self.assertEqual(pages, [[{"page": 1, "note": "Retry-After: 999"}], [{"page": 2}]])
                sleep.assert_called_once_with(3)
        finally:
            server.shutdown()
            server.server_close()

    def test_null_user_payloads_fail_cleanly_in_profile_rank_and_daily_history(self):
        with patch.object(pa.subprocess, "check_output", return_value=b'{"data": null}'):
            self.assertIsNone(pa.graphql_user("ghost", "query{}"))
        with patch.object(pa, "graphql_user", return_value=None):
            with self.assertRaises(RuntimeError):
                pa.profile_rank("ghost")
            with self.assertRaises(RuntimeError):
                pa.daily_history("ghost", date(2026, 1, 1), date(2026, 1, 2))

    def test_profile_rank_retries_incomplete_commit_search(self):
        user_payload = {
            "data": {
                "user": {
                    "createdAt": "2018-09-09T00:00:00Z",
                    "followers": {"totalCount": 10},
                    "pullRequests": {"totalCount": 5},
                    "issues": {"totalCount": 5},
                    "contributionsCollection": {"totalPullRequestReviewContributions": 2},
                }
            }
        }

        def search(total, incomplete):
            return json.dumps({"incomplete_results": incomplete, "total_count": total}).encode()

        cases = [
            ([search(100, True), search(500, False)], 500, False),  # recovers on retry
            ([search(100, True), search(300, True), search(200, True)], 300, True),  # best partial count
        ]
        for searches, expected, warns in cases:
            buf = io.StringIO()
            with self.subTest(expected=expected), \
                 patch.object(pa.subprocess, "check_output",
                              side_effect=[json.dumps(user_payload).encode(), *searches, b"[[]]"]), \
                 patch.object(pa.time, "sleep") as sleep, \
                 patch.object(pa, "readme_rank", wraps=pa.readme_rank) as rank, \
                 contextlib.redirect_stdout(buf):
                pa.profile_rank("wikiepeidia")
            self.assertEqual(rank.call_args.args[0], expected)
            self.assertEqual(sleep.call_count, len(searches) - 1)
            self.assertEqual("stayed incomplete" in buf.getvalue(), warns)

    def test_daily_history_multi_year_filtering_and_capping(self):
        commit_repos = [{"repository": {"id": f"r{i}", "name": f"Repo{i}", "visibility": "PUBLIC"}} for i in range(100)]
        year1 = {
            "data": {
                "user": {
                    "contributionsCollection": {
                        "commits": commit_repos,
                        "issues": [
                            {"repository": {"id": "priv1", "name": "secret", "visibility": "PRIVATE"}},
                            {"repository": None},
                        ],
                        "prs": [],
                        "reviews": [],
                        "created": {"nodes": [], "pageInfo": {"hasNextPage": False}},
                        "contributionCalendar": {
                            "weeks": [{
                                "contributionDays": [
                                    # Out-of-range date before joined must be ignored
                                    {"date": "2025-12-30", "contributionCount": 99},
                                    {"date": "2025-12-31", "contributionCount": 4},
                                ]
                            }]
                        },
                    }
                }
            }
        }
        year2 = {
            "data": {
                "user": {
                    "contributionsCollection": {
                        "commits": [],
                        "issues": [],
                        "prs": [],
                        "reviews": [],
                        "created": {"nodes": [{"repository": {"id": "r100", "name": "Repo100", "visibility": "PUBLIC"}}],
                                    "pageInfo": {"hasNextPage": False}},
                        "contributionCalendar": {
                            "weeks": [{
                                "contributionDays": [
                                    {"date": "2026-01-01", "contributionCount": 2},
                                    {"date": "2026-01-03", "contributionCount": 99},
                                ]
                            }]
                        },
                    }
                }
            }
        }
        with patch.object(pa.subprocess, "check_output", side_effect=[
            json.dumps(year1).encode(),
            json.dumps(year2).encode(),
        ]):
            history, repo_count, public = pa.daily_history("wikiepeidia", date(2025, 12, 31), date(2026, 1, 2))
        self.assertEqual(repo_count, "101+")
        self.assertEqual(public, {f"repo{i}" for i in range(101)})  # casefolded, private "secret" excluded
        self.assertEqual(history, {date(2025, 12, 31): 4, date(2026, 1, 1): 2})

    def test_main_writes_both_svgs_and_optional_github_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            cwd = os.getcwd()
            os.chdir(tmp)
            Path("images").mkdir()
            gh_out = Path(tmp) / "gh_output.txt"
            try:
                # Run 1: with GITHUB_OUTPUT set
                with patch.dict(os.environ, {"GITHUB_REPOSITORY_OWNER": "wikiepeidia", "GITHUB_OUTPUT": str(gh_out)}, clear=False), \
                     patch.object(pa, "profile_rank", return_value=(date(2026, 1, 1), "A", (2000, 100, 50, 20, 200, 40))), \
                     patch.object(pa, "daily_history", return_value=({date(2026, 1, 1): 5}, "12", {"wikiepeidia"})):
                    os.environ.pop("WAKATIME_TOKEN", None)
                    pa.main()
                self.assertEqual(gh_out.read_text(encoding="utf8").strip(), "repo_count=12\njoined_date=01/01/2026")
                _parse_svg(Path("images/metrics-activity.svg"))
                _parse_svg(Path("images/metrics-wakatime.svg"))

                # Run 2: without GITHUB_OUTPUT set
                with patch.dict(os.environ, {"GITHUB_REPOSITORY_OWNER": "wikiepeidia"}, clear=False), \
                     patch.object(pa, "profile_rank", return_value=(date(2026, 1, 1), "S", (5200, 1500, 4500, 1000, 600000, 50000))), \
                     patch.object(pa, "daily_history", return_value=({date(2026, 1, 1): 5}, "12", {"wikiepeidia"})):
                    os.environ.pop("GITHUB_OUTPUT", None)
                    os.environ.pop("WAKATIME_TOKEN", None)
                    pa.main()
                _parse_svg(Path("images/metrics-activity.svg"))
            finally:
                os.chdir(cwd)

    def test_localize_svg_numbers_swaps_thousands_and_decimals_safely(self):
        sample = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 380.5">'
            '<title>README pet: PostgreSQL, level 2,115. Activity multiplier ×1.2.</title>'
            '<style>.x { stroke-width: 1.5 }</style>'
            '<rect x="26.5" y="180.5" width="586.0" height="45"/>'
            '<text x="36" y="163">×2,801</text>'
            '<text x="512" y="163">×3.115</text>'
            '<text x="603" y="199">×1.2 · Boost</text>'
            '<text x="603" y="252">×9.72 · Code bonus</text>'
            '<text x="36" y="268"><tspan>+6,541,174 added</tspan> · <tspan>−2,182,221 removed</tspan></text>'
            '<text x="603" y="268">8,723,395 lines</text>'
            '<text x="26" y="290">Top 46.2% · 2,861 contributions since 9 Sep 2018 · 6.51 / day · $89,600 · 1.5 Million</text>'
            '<text x="26" y="310">v3.12.1 on 127.0.0.1 in 2026</text>'
            '<text x="26" y="330"><tspan>@user1,234</tspan></text>'
            '</svg>'
        )
        out = pa.localize_svg_numbers(sample)
        ET.fromstring(out)
        self.assertIn('data-num-locale="vi"', out)
        # Coordinates and CSS remain untouched
        self.assertIn('viewBox="0 0 640 380.5"', out)
        self.assertIn('stroke-width: 1.5', out)
        self.assertIn('x="26.5" y="180.5" width="586.0"', out)
        # Visible numbers use '.' for thousands and ',' for decimals (including before sentence periods)
        for want in ("level 2.115.", "×1,2.", "×2.801", "×3,115", "×1,2 · Boost", "×9,72 · Code bonus",
                     "+6.541.174 added", "−2.182.221 removed", "8.723.395 lines",
                     "Top 46,2%", "2.861 contributions since 9 Sep 2018", "6,51 / day", "$89.600", "1,5 Million"):
            self.assertIn(want, out)
        # Semver, IP, plain year, and @handle stay untouched
        self.assertIn("v3.12.1 on 127.0.0.1 in 2026", out)
        self.assertIn("@user1,234", out)

    def test_wakatime_distinct_theme_and_rank_streak_bar_animations(self):
        with tempfile.TemporaryDirectory() as tmp:
            cwd = os.getcwd()
            os.chdir(tmp)
            Path("images").mkdir()
            try:
                # 1) README Rank & Contribution Streak cards include animated gloss/shimmer + reduced-motion guard
                joined = date(2025, 1, 1)
                today = date(2026, 12, 25)
                hist = {today - timedelta(days=i): 5 for i in range(17)}
                pa.render_rank_streak(hist, joined, today, "B+", (3500, 95, 32, 120, 35, 3))
                rank_svg = Path("images/metrics-activity.svg").read_text(encoding="utf8")
                _parse_svg(Path("images/metrics-activity.svg"))
                self.assertIn('class="bar-shine"', rank_svg)
                self.assertIn('class="streak-flow"', rank_svg)
                self.assertIn("prefers-reduced-motion: reduce", rank_svg)

                # 2) WakaTime dynamically draws a GitHub-style 20-week coding contribution graph & pace-reactive theme
                import wakatime_card, wakatime_archive
                with patch.dict(os.environ, {}, clear=False):
                    os.environ.pop("WAKATIME_TOKEN", None)
                    pa.render_wakatime()
                standby_svg = Path("images/metrics-wakatime.svg").read_text(encoding="utf8")
                _parse_svg(Path("images/metrics-wakatime.svg"))
                self.assertIn(wakatime_card.WAKA_THEMES["standby"]["gradient"][0], standby_svg)
                self.assertNotIn("M335 85 L403 17", standby_svg)  # no borrowed mountain peaks

                # Pace-driven theme shifts cleanly across standby -> flow -> zone -> fire -> overload
                prior_avg = 10_000
                for today_sec, want_key in ((0, "standby"), (7_000, "flow"), (12_000, "zone"),
                                            (16_000, "fire"), (22_000, "overload")):
                    sample_days = [
                        {"range": {"date": (today - timedelta(days=i)).isoformat()},
                         "grand_total": {"total_seconds": today_sec if i == 0 else prior_avg}}
                        for i in range(6, -1, -1)
                    ]
                    self.assertEqual(wakatime_card.waka_theme_for(sample_days, today), wakatime_card.WAKA_THEMES[want_key])

                # Live render with Neon daily history draws full-width fading 50-week heatmap + pulsing today cell
                fake_hist = {(today - timedelta(days=i)).isoformat(): (3600 * (1 + (i % 7))) for i in range(355) if i % 5 != 0}
                fire_days = [
                    {"range": {"date": (today - timedelta(days=i)).isoformat()},
                     "grand_total": {"total_seconds": 24_000 if i == 0 else 14_400}}
                    for i in range(6, -1, -1)
                ]
                class FrozenDatetime(datetime):  # render_wakatime reads the live Vietnam date: freeze it to the fixture day
                    @classmethod
                    def now(cls, tz=None):
                        return cls(2026, 12, 25, 21, 6, tzinfo=tz)

                with patch.dict(os.environ, {"WAKATIME_TOKEN": "demo"}, clear=False), \
                     patch.object(wakatime_card, "datetime", FrozenDatetime), \
                     patch.object(pa, "waka_data", side_effect=lambda ep, tok: (
                         {"total_seconds": 3600 * 482, "is_up_to_date": True} if ep == "all_time_since_today"
                         else {"total_seconds": 3600 * 482, "languages": [{"name": "Python", "percent": 100}]} if ep == "stats/all_time"
                         else fire_days
                     )), \
                     patch.object(pa.wakatime_archive, "remember", side_effect=lambda l, s, d, o: (l, s)), \
                     patch.object(pa.wakatime_archive, "missing_ranges", return_value=[]), \
                     patch.object(pa.wakatime_archive, "recent_totals", return_value=fake_hist):
                    pa.render_wakatime()
                fire_svg = Path("images/metrics-wakatime.svg").read_text(encoding="utf8")
                _parse_svg(Path("images/metrics-wakatime.svg"))
                self.assertIn(wakatime_card.WAKA_THEMES["fire"]["gradient"][0], fire_svg)
                self.assertIn('class="waka-today"', fire_svg)
                self.assertIn(wakatime_card.WAKA_THEMES["fire"]["levels"][3], fire_svg)
                self.assertIn('x="16.0"', fire_svg)  # stretches all the way to the left edge of the WakaTime text
                self.assertIn('opacity="0.09"', fire_svg)  # faint left edge -> full brightness on the right
                self.assertGreaterEqual(fire_svg.count('rx="1.8"'), 340)  # full 50-week edge-to-edge contribution grid

                # wakatime_archive.recent_totals parses Neon rows safely and returns {} when unavailable
                with patch.object(wakatime_archive, "query", return_value=[[], [], [["2026-12-24", "7200"], ["2026-12-25", "18000"], ["bad", "nope"]]]):
                    self.assertEqual(wakatime_archive.recent_totals(140, today), {"2026-12-24": 7200.0, "2026-12-25": 18000.0})
                with patch.object(wakatime_archive, "query", return_value=None):
                    self.assertEqual(wakatime_archive.recent_totals(140, today), {})
            finally:
                os.chdir(cwd)


if __name__ == "__main__":
    unittest.main()
