"""Stress tests for the metrics cards: rank, streak, WakaTime card, archive and repository stats.

Everything is mocked (no network, no database). Tests named test_bug_* fail on purpose until the bug is fixed.
"""

import contextlib
import io
import json
import os
import random
import re
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = ROOT / ".github" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import metrics as pa  # noqa: E402
from metrics import wakatime_archive as wa  # noqa: E402
from tools import repository_stats as rs  # noqa: E402

SVG = "{http://www.w3.org/2000/svg}"
TODAY_VN = datetime.now(timezone(timedelta(hours=7))).date()


def _texts(svg_text):
    return ["".join(node.itertext()) for node in ET.fromstring(svg_text).iter(SVG + "text")]


class _InTempDir(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._cwd = os.getcwd()
        os.chdir(self._tmp.name)
        Path("images").mkdir()
        # No database, no currency API, never the real WakaTime.
        for target in (patch.object(wa, "query", return_value=None),
                       patch.object(pa.wakatime_card, "urlopen", side_effect=URLError("offline")),
                       patch.dict(os.environ, {"WAKATIME_TOKEN": "tok"})):
            target.start()
            self.addCleanup(target.stop)

    def tearDown(self):
        os.chdir(self._cwd)
        self._tmp.cleanup()

    def render_waka(self, lifetime, stats, days, public_repos=frozenset()):
        """Render the WakaTime card from canned endpoint payloads (an Exception payload makes that call fail)."""
        def fake(endpoint, token):
            payload = {"all_time_since_today": lifetime, "stats/all_time": stats,
                       "summaries": days}[endpoint.split("?")[0]]
            if isinstance(payload, Exception):
                raise payload
            return json.loads(json.dumps(payload))
        log = io.StringIO()
        with patch.object(pa.wakatime_card, "waka_data", fake), contextlib.redirect_stdout(log):
            pa.render_wakatime(public_repos)
        svg_text = Path("images/metrics-wakatime.svg").read_text(encoding="utf8")
        return svg_text, _texts(svg_text), log.getvalue()

    def render_streak(self, history, joined, today, rank="B", counts=None):
        with contextlib.redirect_stdout(io.StringIO()):
            pa.render_rank_streak(history, joined, today, rank, counts)
        svg_text = Path("images/metrics-activity.svg").read_text(encoding="utf8")
        return svg_text, _texts(svg_text)


def _day(day, seconds, **extra):
    return {"range": {"date": day.isoformat()}, "grand_total": {"total_seconds": seconds}, **extra}


class TestRankStress(unittest.TestCase):
    def test_one_more_of_anything_never_hurts_score_or_grade(self):
        grades = [grade for _, grade in pa.RANK_LEVELS]  # best first
        rng = random.Random(7)
        magnitudes = [0, 1, 9, 50, 999, 10**4, 10**6, 10**15, 10**30, 10**3000]
        # Deep 100,000-trial monotonicity sweep runs in tests/rust/; keep a fast Python check here.
        for _ in range(40):
            counts = [rng.choice(magnitudes) + rng.randrange(0, 3) for _ in range(6)]
            score, grade = pa.rank_score(*counts), pa.readme_rank(*counts)
            self.assertTrue(0 <= score <= 100, counts)
            for i in range(6):
                for extra in (1, 10**rng.randrange(1, 40)):
                    bumped = counts[:]
                    bumped[i] += extra
                    self.assertLessEqual(pa.rank_score(*bumped), score, (counts, i, extra))
                    self.assertLessEqual(grades.index(pa.readme_rank(*bumped)), grades.index(grade))

    def test_zero_negative_and_astronomical_counts(self):
        self.assertEqual((pa.rank_score(0, 0, 0, 0, 0, 0), pa.readme_rank(0, 0, 0, 0, 0, 0)), (100.0, "C"))
        self.assertEqual(pa.rank_score(-5, -1, -10**30, -1, -1, -1), 100.0)  # negatives clamp to zero
        top = pa.rank_score(*(10**3000,) * 6)
        self.assertAlmostEqual(top, 0.0, places=9)
        self.assertEqual(pa.readme_rank(*(10**3000,) * 6), "S")

    def test_grade_boundaries_are_inclusive_like_upstream(self):
        for limit, grade in pa.RANK_LEVELS:
            with patch.object(pa.core, "rank_score", return_value=limit):
                self.assertEqual(pa.readme_rank(0, 0, 0, 0, 0, 0), grade)
        with patch.object(pa.core, "rank_score", return_value=12.500001):
            self.assertEqual(pa.readme_rank(0, 0, 0, 0, 0, 0), "A")

    def test_rank_needs_is_the_exact_minimum_for_random_profiles(self):
        rng = random.Random(11)
        # Deep 10,000-trial exact-minimum sweep runs in tests/rust/; keep a fast Python check here.
        for _ in range(25):
            counts = tuple(rng.choice([0, 3, 40, 700, 5000]) for _ in range(6))
            target = rng.choice([1, 12.5, 25, 37.5, 50, 62.5, 75, 87.5])
            for i in range(6):
                need = pa.rank_needs(counts, i, target)
                score_with = lambda extra: pa.rank_score(*(c + extra if j == i else c for j, c in enumerate(counts)))
                if need is None:
                    self.assertGreater(score_with(10**40), target)
                else:
                    self.assertLessEqual(score_with(need), target)
                    if need:
                        self.assertGreater(score_with(need - 1), target)

    def test_bug_rank_dial_caption_rounds_onto_next_grade_threshold(self):
        # A- at 25.002 must not read "Top 25.0% · A at 25%": the shown share should stay above the threshold.
        counts = (0, 300, 100, 50, 200, 100)
        self.assertEqual(pa.readme_rank(*counts), "A-")
        body = []
        with contextlib.redirect_stdout(io.StringIO()):
            pa.rank_panel(body, 196, "A-", counts)
        caption = next(text for part in body for text in re.findall(r">(Top [^<]*)</text>", part))
        self.assertGreater(float(re.match(r"Top ([\d.]+)%", caption)[1]), 25, caption)


class TestNumberFormattingBoundaries(unittest.TestCase):
    def test_million_and_carry_boundaries(self):
        cases = {999_999: "999,999", 1_000_000: "1 Million", 999_949_999: "999.9 Million",
                 999_950_000: "1 Billion", -1_500_000: "-1.5 Million", 10**3003: "1 Millillion"}
        for value, text in cases.items():
            self.assertEqual(pa.compact_number(value, threshold=1_000_000), text)
        self.assertEqual(pa.compact_number(99_999_999_999), "99,999,999,999")
        self.assertEqual(pa.compact_number(100_000_000_000), "100 Billion")

    def test_duration_boundaries_and_junk(self):
        cases = {0: "0 sec", 59.9: "59 sec", 60: "1 min", 3599: "59 min", 3600: "1h 0m",
                 10**12: "277,777,777h 46m", 3600 * 10**9: "1 Billion hrs", -5: "0 sec",
                 None: "0 sec", float("nan"): "0 sec", float("inf"): "0 sec", "123": "0 sec", True: "0 sec"}
        for seconds, text in cases.items():
            self.assertEqual(pa.duration(seconds), text, seconds)


class TestStreakStress(_InTempDir):
    @staticmethod
    def brute(history, joined, today):
        """Current streak survives a quiet today; longest is the longest run of active days."""
        days = [joined + timedelta(days=i) for i in range((today - joined).days + 1)]
        active = [bool(history.get(day)) for day in days]
        longest = run = 0
        for flag in active:
            run = run + 1 if flag else 0
            longest = max(longest, run)
        end = len(active) - (0 if active and active[-1] else 1)
        current = 0
        while end - 1 - current >= 0 and active[end - 1 - current]:
            current += 1
        return current, longest

    def test_leap_day_and_new_year_runs_match_brute_force(self):
        cases = [
            # streak straddling 29 Feb 2024 and continuing today
            (date(2023, 12, 1), date(2024, 3, 2), [date(2024, 2, 27) + timedelta(days=i) for i in range(5)]),
            # New Year's Eve into New Year's Day, today quiet (run ended yesterday)
            (date(2025, 6, 1), date(2026, 1, 2), [date(2025, 12, 30) + timedelta(days=i) for i in range(3)]),
            # joined today, contributed today
            (date(2026, 3, 1), date(2026, 3, 1), [date(2026, 3, 1)]),
            # joined today, nothing yet
            (date(2026, 3, 1), date(2026, 3, 1), []),
        ]
        for joined, today, active in cases:
            history = {day: 3 for day in reversed(active)}  # insertion order must not matter
            history[joined - timedelta(days=1)] = 99  # before joining: ignored
            history[today + timedelta(days=1)] = 99  # future: ignored
            svg_text, texts = self.render_streak(history, joined, today)
            current, longest = self.brute(history, joined, today)
            fmt = lambda n: f"{n:,} day" if n == 1 else f"{n:,} days"
            idx = texts.index("Current")
            self.assertEqual(texts[idx + 1], fmt(current), (joined, today))
            self.assertEqual(texts[idx + 3], fmt(longest), (joined, today))

    def test_quiet_today_keeps_streak_but_quiet_yesterday_breaks_it(self):
        today = date(2026, 12, 15)
        alive = {today - timedelta(days=i): 1 for i in range(1, 4)}
        texts = self.render_streak(alive, date(2026, 1, 1), today)[1]
        self.assertEqual(texts[texts.index("Current") + 1], "3 days")
        broken = {today - timedelta(days=i): 1 for i in range(2, 5)}
        texts = self.render_streak(broken, date(2026, 1, 1), today)[1]
        self.assertEqual(texts[texts.index("Current") + 1], "0 days")
        self.assertIn("On ice. Commit something", texts)

    def test_daily_history_year_padding_never_overwrites_real_days(self):
        # Each year's calendar arrives in whole weeks, so it also lists the neighbouring year's days as 0.
        def calendar(start, end):
            first = start - timedelta(days=start.weekday() + 1)
            days = [first + timedelta(days=i) for i in range((end - first).days + 7)]
            return [{"contributionDays": [{"date": d.isoformat(), "contributionCount": 5 if start <= d <= end else 0}
                                          for d in days]}]

        def fake_user(owner, query, *variables):
            start = date.fromisoformat(variables[0][5:15])
            end = date.fromisoformat(variables[1][3:13])
            empty = []
            return {"contributionsCollection": {"commits": empty, "issues": empty, "prs": empty, "reviews": empty,
                                                "created": {"nodes": [], "pageInfo": {"hasNextPage": False}},
                                                "contributionCalendar": {"weeks": calendar(start, end)}}}

        with patch.object(pa.github, "graphql_user", side_effect=fake_user):
            history, repos, names = pa.daily_history("me", date(2023, 12, 20), date(2024, 3, 1))
        self.assertEqual(min(history), date(2023, 12, 20))
        self.assertEqual(max(history), date(2024, 3, 1))
        self.assertTrue(all(count == 5 for count in history.values()))
        self.assertIn(date(2024, 2, 29), history)
        self.assertEqual((repos, names), ("0", set()))

    def test_every_grade_with_extreme_counts_renders_valid_themed_svg(self):
        today = date(2026, 12, 15)
        joined = date(2016, 2, 29)
        history = {joined + timedelta(days=i): 10**300 for i in range(0, (today - joined).days + 1, 2)}
        profiles = [(0,) * 6, (10**3000,) * 6, (5, 0, 0, 0, 0, 10**30), (2395, 18, 20, 52, 10, 2)]
        for counts in profiles:
            rank = pa.readme_rank(*counts)
            svg_text, texts = self.render_streak(history, joined, today, rank, counts)
            root = ET.fromstring(svg_text)
            self.assertIn("@media (prefers-color-scheme: dark)", svg_text)
            ids = [node.get("id") for node in root.iter() if node.get("id")]
            self.assertEqual(len(ids), len(set(ids)), ids)
            self.assertTrue(any(text.startswith("Grade ") for text in texts))
            self.assertNotIn("nan", svg_text.lower().replace("nanillion", ""))


class TestWakaTimeStress(_InTempDir):
    def test_hostile_names_and_100_languages_stay_escaped_and_fitted(self):
        langs = [{"name": f'<lang{i} & "q" \'s\'>', "total_seconds": 1000 - i} for i in range(100)]
        langs.append({"name": "Other", "total_seconds": 5000})
        days = [_day(TODAY_VN - timedelta(days=i), 3600 * (i + 1), languages=langs,
                     projects=[{"name": "a&b", "total_seconds": 10}]) for i in range(7)]
        svg_text, texts, _ = self.render_waka({}, {}, days, public_repos={"a&b"})
        ET.fromstring(svg_text)
        self.assertIn("@media (prefers-color-scheme: dark)", svg_text)
        self.assertIn("&lt;lang0 &amp; &quot;q&quot;", svg_text)
        self.assertIn("a&b", texts)
        names = [text for text in texts if text.startswith("<lang") or text == "Other"]
        self.assertEqual(len(names), 6)
        self.assertEqual(names[-1], "Other")  # catch-all last, even when it is the biggest
        self.assertTrue(all(len(name) <= 24 for name in names))

    def test_null_fields_and_the_real_none_status_log_still_render(self):
        days = [{"range": {"date": TODAY_VN.isoformat()}, "grand_total": {"total_seconds": None}},
                {"range": {"date": "bad"}, "grand_total": None}, "junk", None]
        svg_text, texts, log = self.render_waka({"is_up_to_date": None}, {"status": None, "percent_calculated": None}, days)
        ET.fromstring(svg_text)
        self.assertIn("since_today 0 sec (up to date: None)", log)
        self.assertIn("Waiting for recorded coding activity.", texts)

    def test_all_time_smaller_than_last_7_days_says_or_more(self):
        days = [_day(TODAY_VN - timedelta(days=i), 7200) for i in range(7)]
        texts = self.render_waka({"total_seconds": 60}, {"status": "ok", "total_seconds": 60,
                                                         "languages": [{"name": "Py", "percent": 100}]}, days)[1]
        self.assertIn("14h 0m or more tracked", texts)

    def test_trillion_second_lifetime_fits_the_banner(self):
        svg_text, texts, _ = self.render_waka({"total_seconds": 10**12}, {"status": "ok", "total_seconds": 10**12,
                                              "languages": [{"name": "Py", "percent": 100}]}, [])
        self.assertIn("277,777,777h 46m tracked", texts)
        hero = next(node for node in ET.fromstring(svg_text).iter(SVG + "text") if node.get("class") == "hero")
        self.assertIsNone(hero.get("textLength"))  # 24 chars fit 444px without squashing

    def test_bug_wakatime_waiting_message_contradicts_tracked_banner(self):
        # A known lifetime (stats endpoint down, quiet week) must not also claim nothing was recorded.
        texts = self.render_waka({"total_seconds": 360_000, "is_up_to_date": True}, KeyError("data"), [])[1]
        self.assertIn("100h 0m tracked", texts)
        self.assertNotIn("Waiting for recorded coding activity.", texts)

    def test_bug_wakatime_null_best_day_seconds_crashes_render(self):
        # A best_day with null total_seconds must be treated as unknown, not crash the whole metrics job.
        stats = {"status": "ok", "total_seconds": 50_000, "languages": [{"name": "Py", "percent": 100}],
                 "best_day": {"date": None, "text": None, "total_seconds": None}}
        texts = self.render_waka({"total_seconds": 50_000}, stats, [_day(TODAY_VN, 600)])[1]
        self.assertIn("13h 53m tracked", texts)

    def test_bug_wakatime_unusable_cached_best_day_hides_recent_record(self):
        # A cached best day without a finite total (or none at all) must give way to the last 7 days' best.
        record = TODAY_VN - timedelta(days=2)
        days = [_day(record, 7200), _day(TODAY_VN, 600)]
        for cached in ({"date": None, "text": None, "total_seconds": None},
                       {"date": "2026-06-01", "text": "5h 0m", "total_seconds": None},
                       {"date": None, "text": None, "total_seconds": float("nan")},
                       {"date": None, "text": None, "total_seconds": "18000"},
                       {}, None, "missing"):
            with self.subTest(cached=cached):
                stats = {"status": "ok", "total_seconds": 50_000, "languages": [{"name": "Py", "percent": 100}]}
                if cached != "missing":
                    stats["best_day"] = cached
                texts = self.render_waka({"total_seconds": 50_000}, stats, days)[1]
                self.assertIn("Best day", texts)
                self.assertIn(f"{record:%d/%m/%Y}", texts)
                self.assertIn("2h 0m", texts)


class TestArchiveStress(unittest.TestCase):
    def test_remember_is_idempotent_upsert(self):
        calls = []
        days = [_day(date(2026, 12, 1), 60)]
        with patch.object(wa, "query", side_effect=lambda s: calls.append(s) or [[], [], [], [], []]), \
                contextlib.redirect_stdout(io.StringIO()):
            first = wa.remember({"total_seconds": 60}, {"status": "ok", "total_seconds": 60}, days, 60)
            second = wa.remember({"total_seconds": 60}, {"status": "ok", "total_seconds": 60}, days, 60)
        self.assertEqual(first, second)
        self.assertEqual(calls[0], calls[1])
        self.assertIn("ON CONFLICT (day) DO UPDATE", calls[0][len(wa.SCHEMA)][0])

    def test_missing_ranges_across_leap_day_and_span_caps(self):
        def ranges(first, last, stored, **kw):
            rows = [[d.isoformat()] for d in stored]
            with patch.object(wa, "query", return_value=[[], [], rows]):
                return wa.missing_ranges(first, last, **kw)
        d0 = date(2024, 2, 27)
        self.assertEqual(ranges(d0, d0 + timedelta(days=4), [date(2024, 2, 29)]),
                         [(d0, date(2024, 2, 28)), (date(2024, 3, 1), date(2024, 3, 2))])
        self.assertEqual(ranges(d0, d0, []), [(d0, d0)])
        self.assertEqual(ranges(d0, d0, [d0]), [])
        chunks = ranges(d0, d0 + timedelta(days=400), [], limit=4, span=30)
        self.assertEqual(len(chunks), 4)
        self.assertTrue(all((end - start).days == 29 for start, end in chunks))
        self.assertTrue(all(b[0] == a[1] + timedelta(days=1) for a, b in zip(chunks, chunks[1:])))

    def test_bug_archive_fallback_discards_fresher_since_today_total(self):
        # Falling back to the last good snapshot must not lower a fresher, larger since_today total.
        snapshot = [[json.dumps({"total_seconds": 900 * 3600}), json.dumps({"status": "ok", "total_seconds": 900 * 3600})]]
        with patch.object(wa, "query", return_value=[[], [], [], snapshot, []]), contextlib.redirect_stdout(io.StringIO()):
            lifetime, _ = wa.remember({"total_seconds": 1000 * 3600, "is_up_to_date": True},
                                      {"status": "pending_update", "is_up_to_date": False}, [], 0)
        self.assertGreaterEqual(lifetime["total_seconds"], 1000 * 3600)

    def test_wakatime_activity_graph_scaling_3h_to_8h_and_extreme_outliers(self):
        from metrics import wakatime_card as wc
        from decimal import Decimal

        # 1) Dynamic scaling: Day 1 (3h) -> scales against 4h floor; Day 2 (today=8h, yesterday=3h) -> rescales to 8h!
        cap_day1 = wc.waka_activity_scale([3 * 3600])
        self.assertEqual(cap_day1, 4 * 3600)
        self.assertEqual(wc.waka_activity_level(3 * 3600, cap_day1), 4)

        cap_day2 = wc.waka_activity_scale([3 * 3600, 8 * 3600])
        self.assertEqual(cap_day2, 8 * 3600)
        self.assertEqual(wc.waka_activity_level(1 * 3600, cap_day2), 1)
        self.assertEqual(wc.waka_activity_level(3 * 3600, cap_day2), 2)
        self.assertEqual(wc.waka_activity_level(5 * 3600, cap_day2), 3)
        self.assertEqual(wc.waka_activity_level(8 * 3600, cap_day2), 4)

        # 2) Anti-cheese floor: 20 tiny 10-minute sessions stay dim level 1 (never pretend to be 8h marathons)
        cap_tiny = wc.waka_activity_scale([600] * 20)
        self.assertEqual(cap_tiny, 4 * 3600)
        self.assertEqual(wc.waka_activity_level(600, cap_tiny), 1)

        # 3) Outlier immunity (P90 + 24h cap): one 24h marathon + one corrupted 10^400s glitch MUST NOT crush 3h-8h days!
        normal_60 = [((i % 8) + 1) * 3600 for i in range(60)]  # 1h..8h evenly spread
        polluted = normal_60 + [24 * 3600, 500 * 3600, 10**400, Decimal("1e500"), float("inf"), float("nan"), -9999, None, True, "bad"]
        cap_robust = wc.waka_activity_scale(polluted)
        self.assertLessEqual(cap_robust, 8 * 3600)
        self.assertGreaterEqual(wc.waka_activity_level(3 * 3600, cap_robust), 2)
        self.assertEqual(wc.waka_activity_level(8 * 3600, cap_robust), 4)
        self.assertEqual(wc.waka_activity_level(10**400, cap_robust), 4)
        self.assertEqual(wc.waka_activity_level(Decimal("1e500"), cap_robust), 4)
        self.assertEqual(wc.waka_activity_level(-5000, cap_robust), 0)
        self.assertEqual(wc.waka_activity_level(float("nan"), cap_robust), 0)
        self.assertEqual(wc.waka_activity_level(float("inf"), cap_robust), 0)
        self.assertEqual(wc.waka_activity_level(True, cap_robust), 0)

        # 4) waka_theme_for handles huge ints, Decimals, NaN, Inf, negatives, subnormals, and corrupted prior spikes
        d = date(2024, 2, 29)  # leap day!
        for weird_today, expected in (
            (10**400, wc.WAKA_THEMES["overload"]),
            (Decimal("1e500"), wc.WAKA_THEMES["overload"]),
            (0, wc.WAKA_THEMES["standby"]),
            (-3600, wc.WAKA_THEMES["standby"]),
            (float("nan"), wc.WAKA_THEMES["standby"]),
            (float("inf"), wc.WAKA_THEMES["standby"]),
        ):
            days = [{"range": {"date": (d - timedelta(days=i)).isoformat()},
                     "grand_total": {"total_seconds": weird_today if i == 0 else 7200}}
                    for i in range(6, -1, -1)]
            self.assertEqual(wc.waka_theme_for(days, d), expected)
        # Corrupted 500h / 10^400 prior-day spike caps at 24h so 12h today stays flow (not crushed to standby)
        spiked_prior = [
            {"range": {"date": (d - timedelta(days=1)).isoformat()}, "grand_total": {"total_seconds": 10**400}},
            {"range": {"date": d.isoformat()}, "grand_total": {"total_seconds": 12 * 3600}},
        ]
        self.assertEqual(wc.waka_theme_for(spiked_prior, d), wc.WAKA_THEMES["flow"])
        # Subnormal prior (1e-320) vs 1h today never overflows float division -> overload
        subnormal_prior = [
            {"range": {"date": (d - timedelta(days=1)).isoformat()}, "grand_total": {"total_seconds": 1e-320}},
            {"range": {"date": d.isoformat()}, "grand_total": {"total_seconds": 3600}},
        ]
        self.assertEqual(wc.waka_theme_for(subnormal_prior, d), wc.WAKA_THEMES["overload"])

        # 5) Full graph & banner render across leap day, future dates, malformed keys, and 10^400/NaN/Inf values
        messy_history = {
            d.isoformat(): 8 * 3600,
            (d - timedelta(days=1)).isoformat(): 3 * 3600,
            (d - timedelta(days=2)).isoformat(): 10**400,
            (d - timedelta(days=3)).isoformat(): Decimal("1e500"),
            (d - timedelta(days=4)).isoformat(): float("nan"),
            (d - timedelta(days=5)).isoformat(): float("inf"),
            (d - timedelta(days=6)).isoformat(): -7200,
            (d + timedelta(days=3)).isoformat(): 99_999,  # future date ignored
            "not-a-date": 12_345,
            "1990-01-01": 12_345,
        }
        banner_parts = wc.waka_banner("WAKATIME  ·  ALL TIME", "482h 30m tracked",
                                      daily_seconds=messy_history, today=d, theme=wc.WAKA_THEMES["fire"])
        svg_doc = f'<svg xmlns="http://www.w3.org/2000/svg" width="480" height="120">{"".join(banner_parts)}</svg>'
        root = ET.fromstring(svg_doc)
        self.assertNotRegex(svg_doc, r"(?i)\b(?:nan|inf|infinity)\b")
        # Rightmost week (col 49 of 50) ends cleanly on Thursday (leap day 2024-02-29: Sun=0..Thu=4 -> 5 cells in col 49)
        self.assertEqual(len([el for el in root.iter(SVG + "rect") if el.get("rx") == "1.8"]), 49 * 7 + 5)
        # Left-to-right fade: leftmost column behind the WakaTime text is faint, monotonically brightening toward the right
        col_ops = [float(el.get("opacity")) for el in root.iter(SVG + "g") if el.get("opacity")]
        self.assertEqual(len(col_ops), 49)
        self.assertLess(col_ops[0], 0.15)
        self.assertGreater(col_ops[-1], 0.90)
        self.assertEqual(col_ops, sorted(col_ops))

        # Out-of-window / invalid-only history does NOT render an empty grid or squeeze hero text
        out_of_window = {"1990-01-01": 9999, "not-a-date": 9999, (d + timedelta(days=5)).isoformat(): 9999}
        self.assertEqual(wc.waka_activity_graph(out_of_window, d, wc.WAKA_THEMES["flow"]), "")
        no_grid_banner = "".join(wc.waka_banner("WAKATIME  ·  ALL TIME", "482h 30m tracked",
                                                daily_seconds=out_of_window, today=d, theme=wc.WAKA_THEMES["flow"]))
        self.assertNotIn('rx="1.8"', no_grid_banner)

        # 6) recent_totals rejects Infinity, NaN, negative, None, and garbage from Neon cleanly
        bad_rows = [
            ["2026-12-20", "10800"], ["2026-12-21", "28800.5"], ["2026-12-22", "1.44e+04"],
            ["2026-12-23", "Infinity"], ["2026-12-24", "NaN"], ["2026-12-25", "-500"],
            ["2026-12-26", None], ["2026-12-27", "corrupt"], ["2026-12-28", "1e999"],
        ]
        with patch.object(wa, "query", return_value=[[], [], bad_rows]):
            parsed = wa.recent_totals(140, date(2026, 12, 28))
        self.assertEqual(parsed, {"2026-12-20": 10800.0, "2026-12-21": 28800.5, "2026-12-22": 14400.0})


class TestRepositoryStatsAndWorkflow(unittest.TestCase):
    def test_stats_with_empty_pages_and_unknown_licenses(self):
        node = lambda spdx, rel=0, dep=0: {"releases": {"totalCount": rel}, "deployments": {"totalCount": dep},
                                           "licenseInfo": None if spdx is None else {"spdxId": spdx}}
        pages = [{"data": {"user": {"repositories": {"nodes": []}}}},
                 {"data": {"user": {"repositories": {"nodes": [node(None, 2), node("NOASSERTION", 0, 3),
                                                                node("", 1), node("Other")]}}}}]
        self.assertEqual(rs.compute_stats(pages), {"releases": 3, "deployments": 3, "license": None})

    def test_workflow_reruns_when_any_imported_script_changes(self):
        workflow = (ROOT / ".github" / "workflows" / "metrics.yml").read_text(encoding="utf8")
        for pat in ("metrics/**", "tools/repository_stats.py", "data/streak-copy.json", "data/card-themes.json"):
            self.assertIn(f".github/scripts/{pat}", workflow)
        self.assertTrue((SCRIPTS_DIR / "tools" / "schedule_gate.py").exists())


if __name__ == "__main__":
    unittest.main()
