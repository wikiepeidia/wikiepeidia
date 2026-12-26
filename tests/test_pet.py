import base64
import importlib.util
import json
import os
import random
import re
import sys
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / ".github" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
SCRIPT = SCRIPTS_DIR / "pet.py"
spec = importlib.util.spec_from_file_location("pet", SCRIPT)
pet = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pet)
import profile_activity as pa  # noqa: E402
from html import escape as escape_xml  # noqa: E402

REAL_ROLL = pet.roll
REAL_ROLL_CRIT = pet.roll_crit
REAL_LEVEL_BONUS = pet.level_bonus
_average = patch.object(pet, "roll", lambda lo, hi, n=1: n * ((lo + hi) // 2))
_no_crit = patch.object(pet, "roll_crit", lambda: (None, 1))
_no_bonus = patch.object(pet, "level_bonus", lambda lv: pet.BONUS_ONE)


def setUpModule():
    # Most tests pin exact XP, so there the dice land on the average, crits stay ×1, and level bonus stays ×1;
    # TestRandomXP, TestLuckyCrits, and TestLevelBonus enable the real functions
    _average.start()
    _no_crit.start()
    _no_bonus.start()


def tearDownModule():
    _no_bonus.stop()
    _no_crit.stop()
    _average.stop()


def new_pet():
    return {"xp": 0, "feeds": 0, "plays": 0, "last_fed": None, "recent": []}


class TestPet(unittest.TestCase):
    def test_first_feed_hatches_the_egg(self):
        state = new_pet()
        reply = pet.apply(state, "alice", "feed", 1000)
        self.assertEqual((state["xp"], state["feeds"], state["last_fed"]), (10, 1, 1000))
        self.assertIn("LEVEL UP", reply)
        self.assertIn("New evolution: Bug!", reply)

    def test_play_gives_less_xp_and_does_not_feed(self):
        state = new_pet()
        reply = pet.apply(state, "bob", "play", 1000)
        self.assertEqual((state["xp"], state["plays"], state["last_fed"]), (5, 1, None))
        self.assertNotIn("LEVEL UP", reply)

    def test_unknown_command_changes_nothing(self):
        state = new_pet()
        self.assertIn("only understands", pet.apply(state, "eve", "pat", 1000))
        self.assertEqual(state, new_pet())

    def test_levels_and_stages(self):
        self.assertEqual([pet.level(xp) for xp in (0, 9, 10, 39, 40, 90, 1000)], [0, 0, 1, 1, 2, 3, 10])
        self.assertEqual(pet.stage(0)[1], "Unhatched Ticket")
        self.assertEqual(pet.stage(6)[1], "Feature")
        self.assertEqual(pet.stage(11)[1], "Legacy System")
        self.assertEqual(pet.stage(24)[1], "Rubber Duck")
        self.assertEqual(pet.stage(29)[1], "Monolith")
        self.assertEqual(pet.stage(59)[1], "Slow Query")
        self.assertEqual(pet.stage(472)[1], "One-Trick Platinum")
        self.assertEqual(pet.stage(1_969)[1], "SAM SunG")
        self.assertEqual(pet.stage(2_000)[1], "Windows 2000 Beta 3")
        self.assertEqual(pet.stage(2_007)[1], "DELL VOSTRO")
        self.assertEqual(pet.stage(5_432)[1], "PostgreSQL")
        self.assertEqual(pet.stage(10_240)[1], "Windows 10 PRO Micro Soft")
        self.assertEqual(pet.stage(22_000)[1], "Windows 11")
        self.assertEqual(pet.stage(192_006)[1], "Roblox Studio")
        self.assertEqual(pet.stage(382_013)[1], "BeamNG.drive")
        self.assertEqual(pet.stage(1_011_984)[1], "METHLAB")
        self.assertEqual(pet.stage(2_132_018)[1], "Bee Swarm Simulator")
        self.assertEqual(pet.stage(812_018)[1], "chuchoagaran")
        self.assertEqual(pet.stage(1_682_017)[1], "howtokillothers")
        self.assertEqual(pet.stage(2_962_021)[1], "GitHub Copilot")
        self.assertEqual(pet.stage(3_042_025)[1], "OpenCode")
        self.assertEqual(pet.stage(3_142_023)[1], "Claude Code")
        self.assertEqual(pet.stage(6_122_023)[1], "Gemini")
        self.assertEqual(pet.stage(26_112_016)[1], "wikiepeidia")
        self.assertEqual(pet.stage(30_112_022)[1], "ChatGPT Codex")
        self.assertEqual(pet.stage(550_000_000_000)[1], "The Infinite Loop")
        self.assertEqual(pet.stage(950_000_000_000)[1], "Heat Death of the Universe")
        # Expanding Infinite Scaled Cycles (12, 24, 48, 96... digits/cycle): zero XP reset, never bypassed by snowballs!
        self.assertEqual((pet.cycle_of(10**12), pet.stage(10**12)[1]), (2, "Bug"))
        self.assertEqual((pet.cycle_of(10**36 - 1), pet.stage(10**36 - 1)[1]), (2, "Heat Death of the Universe"))
        self.assertEqual((pet.cycle_of(10**36), pet.stage(10**36)[1]), (3, "Bug"))
        self.assertEqual((pet.cycle_of(10**84), pet.stage(10**84)[1]), (4, "Bug"))
        self.assertEqual((pet.cycle_of(10**303), pet.stage(10**303)[1]), (5, "Latvija"))
        self.assertEqual((pet.cycle_of(10**9999), pet.stage(10**9999)[1]), (10, "Slovensko"))

    def test_mood_drops_over_time(self):
        state = dict(new_pet(), last_fed=0)
        hours = [pet.mood(state, h * 3600) for h in (1, 10, 30, 100)]
        self.assertEqual(len(set(hours)), 4)
        self.assertIn("Starving", hours[-1])
        self.assertIn("first snack", pet.mood(new_pet(), 0))

    def test_recent_keeps_last_ten(self):
        state = new_pet()
        for i in range(12):
            pet.apply(state, f"user{i}", "feed", i)
        self.assertEqual([r[0] for r in state["recent"]], [f"user{i}" for i in range(11, 1, -1)])

    def test_render_is_valid_svg_with_escaped_names(self):
        state = new_pet()
        pet.apply(state, "<script>", "feed", 0)
        svg = pet.render(state, 0)
        ET.fromstring(svg)
        self.assertIn("&lt;script&gt;", svg)
        self.assertNotIn("<script>", svg)

    def test_main_handles_only_pet_issues(self):
        issues = [
            {"number": 2, "title": "Pet: PLAY", "author": {"login": "bob"}},
            {"number": 1, "title": "pet: feed", "author": {"login": "alice"}},
            {"number": 3, "title": "Real bug report", "author": {"login": "carol"}},
        ]
        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                Path("pet-issues.json").write_text(json.dumps(issues), encoding="utf8")
                pet.main(stats=lambda login, full=True: None)
                replies = json.loads(Path("pet-replies.json").read_text(encoding="utf8"))
                state = json.loads(Path("images/pet.json").read_text(encoding="utf8"))
                ET.fromstring(Path("images/pet.svg").read_text(encoding="utf8"))
            finally:
                os.chdir(cwd)
        self.assertEqual([number for number, _ in replies], [1, 2])
        self.assertEqual((state["xp"], state["feeds"], state["plays"]), (15, 1, 1))

    def test_stress_thousands_of_visits(self):
        import random
        rng = random.Random(7)
        state, last_level, expected_xp, last = new_pet(), 0, 0, {}
        for i in range(5000):
            action = rng.choice(["feed", "play", "pat", "FEED"[:rng.randint(0, 4)]])
            before_lv = pet.level(state["xp"])
            dec_before = pet.current_decay(state, i * 60)
            user = f"user{rng.randrange(50)}"
            pet.apply(state, user, action, i * 60)
            if action in pet.VISIT_XP and i * 60 - last.get((user, action), -3600) >= 3600:  # once an hour each
                last[user, action] = i * 60
                expected_xp += pet.gain(pet.VISIT_XP[action], 1, before_lv, dec_before)
            self.assertGreaterEqual(pet.level(state["xp"]), last_level)
            last_level = pet.level(state["xp"])
        self.assertEqual(state["xp"], expected_xp)
        self.assertEqual(state["decay"], -12)  # 5000 * 60s spans 4 UTC days (baseline + 1d boost -2 + 2d streak -5 + 3d streak -5)
        self.assertEqual(state["streak"], 3)
        self.assertEqual(len(state["recent"]), 10)
        for xp in (0, 9, 10, state["xp"], 10**12, 10 * 950_000_000_000**2, 10**100, 10**700, 10**7000):
            state["xp"] = xp
            svg = pet.render(state, 5000 * 60)
            ET.fromstring(svg)
            bar = float(re.search(r'class="bar" x="128" y="76" width="(-?[\d.]+)"', svg)[1])
            self.assertTrue(0 <= bar <= 300, (xp, bar))
        self.assertIn("★9", svg)  # 10^7000 XP -> lv ~3.16e3499 -> Cycle 9 (Expanding 2x Cycles)
        state["xp"] = 10 * 950_000_000_000**2
        self.assertIn("Heat Death of the Universe", pet.render(state, 5000 * 60))

    def test_issue_titles_that_are_not_commands(self):
        for title in ("pet", "pets: feed", "my pet: feed", "pet feed", ""):
            self.assertIsNone(pet.COMMAND.match(title), title)
        for title in ("pet: feed", "PET:FEED", "  pet :  play now", "pet: feed 🍖"):
            self.assertIsNotNone(pet.COMMAND.match(title), title)


def stats(rank, score, counts=(0, 0, 0, 0, 0, 0)):
    return rank, score, counts


class TestRankXP(unittest.TestCase):
    def test_multiplier_climbs_steeply_with_rank_difficulty(self):
        # Each grade's threshold (top %), from C (100%) to S (1%)
        mults = [pet.multiplier(limit) for limit, _ in reversed(pa.RANK_LEVELS)]
        self.assertEqual(mults, sorted(mults))
        self.assertEqual(len(set(mults)), 9)
        self.assertEqual(pet.multiplier(100), 1)  # C: commit 1 XP, star 10 XP
        self.assertAlmostEqual(float(pet.multiplier(75)), 9.99, places=2)  # B-: about commit 10, star 100
        self.assertEqual(pet.multiplier(50), 256)  # B+
        self.assertEqual(pet.multiplier(25), 65536)  # A
        self.assertEqual(pet.multiplier(1), Decimal(10) ** 16)  # S
        # Each step up pays more than the step below it did (harder grades are rewarded more than linearly)
        ratios = [b / a for a, b in zip(mults, mults[1:])]
        self.assertTrue(all(r > 1 for r in ratios))
        # Any percent counts, not only grade edges; nonsense scores stay finite
        self.assertLess(pet.multiplier(53.3), pet.multiplier(53.2))
        self.assertEqual(pet.multiplier(0), Decimal("1e2416"))
        self.assertEqual(pet.multiplier(-5), pet.multiplier(0))
        self.assertEqual(pet.multiplier(500), 1)

    def test_owner_activity_back_pays_once_then_only_new_activity_counts(self):
        state = new_pet()
        counts = (2453, 35, 21, 60, 17, 2)  # commits, PRs, issues, reviews, stars, followers
        units = 2453 * 1 + 35 * 5 + 21 * 3 + 60 * 3 + 17 * 10 + 2 * 20
        first = int(units * pet.multiplier(100, counts))  # rank C (x1) times log10(10 + 3,081) for the stats
        self.assertEqual(first, int(units * pet.stats_multiplier(counts)))
        self.assertEqual(pet.grow(state, counts, 100), first)
        self.assertEqual(pet.grow(state, counts, 100), 0)  # nothing new
        one_commit = (2454, 35, 21, 60, 17, 2)
        self.assertEqual(pet.grow(state, one_commit, 50), int(256 * pet.stats_multiplier(one_commit)))  # at B+
        one_star = (2454, 35, 21, 60, 18, 2)
        self.assertEqual(pet.grow(state, one_star, 75), int(10 * pet.multiplier(75, one_star)))
        # Unstar then restar: the star count dips and comes back, which earns nothing
        self.assertEqual(pet.grow(state, (2454, 35, 21, 60, 17, 2), 100), 0)
        self.assertEqual(pet.grow(state, one_star, 100), 0)
        self.assertEqual(state["xp"], first + int(256 * pet.stats_multiplier(one_commit))
                         + int(10 * pet.multiplier(75, one_star)))

    def test_new_reviews_pay_even_when_the_rolling_year_total_stays_flat(self):
        state = new_pet()
        counts = (100, 5, 5, 60, 10, 2)
        pet.grow(state, counts, 100)
        before = state["xp"]
        # 4 reviews aged out of the past year and 4 new ones came in: the total stays 60, the new ones still pay
        self.assertEqual(pet.grow(state, counts, 100, new_reviews=4), int(4 * 3 * pet.stats_multiplier(counts)))
        # Unknown (lookup failed): fall back to the total going up
        self.assertEqual(pet.grow(state, (100, 5, 5, 62, 10, 2), 100, new_reviews=None),
                         int(2 * 3 * pet.stats_multiplier((100, 5, 5, 62, 10, 2))))
        # The very first check is back pay from the totals; a since-count there would double count
        fresh = new_pet()
        self.assertEqual(pet.grow(fresh, counts, 100, new_reviews=50), before)
        self.assertEqual(pet.grow(new_pet(), counts, 100, new_reviews=-3), before)  # junk can't subtract XP
        review_page = lambda stamps, more=False, cursor=None: {  # noqa: E731
            "contributionsCollection": {
                "pullRequestReviewContributions": {
                    "pageInfo": {"hasNextPage": more, "endCursor": cursor},
                    "nodes": [{"occurredAt": t} for t in stamps],
                }
            }
        }
        # GitHub's contributionsCollection returns whole UTC days regardless of from/to hours; reviews_since
        # must count only reviews strictly inside the half-open (from, to] window so 2h/3h runs never double-count.
        all_day = [
            "2026-12-14T00:00:00Z",  # exact `from` boundary: already counted in the previous window
            "2026-12-14T02:55:40Z",
            "2026-12-14T03:09:04Z",
            "2026-12-14T06:00:00Z",  # exact `to` boundary: belongs to this window
            "2026-12-14T09:30:00Z",  # later the same day: belongs to a later window
        ]
        with patch.object(pa, "graphql_user", return_value=review_page(all_day)) as q:
            self.assertEqual(pet.reviews_since("me", "2026-12-14T00:00:00Z", "2026-12-14T06:00:00Z"), 3)
            self.assertIn("from=2026-12-14T00:00:00Z", q.call_args.args)
            self.assertIn("to=2026-12-14T06:00:00Z", q.call_args.args)
        # Subsequent windows on the same day and crossing midnight into the next day never re-count those reviews
        with patch.object(pa, "graphql_user", return_value=review_page(all_day)):
            self.assertEqual(pet.reviews_since("me", "2026-12-14T06:00:00Z", "2026-12-14T12:00:00Z"), 1)
            self.assertEqual(pet.reviews_since("me", "2026-12-14T12:00:00Z", "2026-12-14T18:00:00Z"), 0)
            self.assertEqual(pet.reviews_since("me", "2026-12-14T21:00:00Z", "2026-12-15T00:15:00Z"), 0)
        # Pagination across >100 reviews collects every page; an outage on page 2 returns None (no partial count)
        pages = [
            review_page(["2026-12-14T04:00:00Z", "2026-12-14T03:00:00Z"], more=True, cursor="c1"),
            review_page(["2026-12-14T02:00:00Z", "2026-12-13T23:59:59Z"], more=False, cursor=None),
        ]
        with patch.object(pa, "graphql_user", side_effect=pages) as q:
            self.assertEqual(pet.reviews_since("me", "2026-12-14T00:00:00Z", "2026-12-14T06:00:00Z"), 3)
            self.assertEqual(q.call_count, 2)
            self.assertIn("after=c1", q.call_args_list[1].args)
        with patch.object(pa, "graphql_user", side_effect=[pages[0], RuntimeError("502")]):
            self.assertIsNone(pet.reviews_since("me", "2026-12-14T00:00:00Z", "2026-12-14T06:00:00Z"))
        # A retry can cover more than 2,000 reviews. A broken cursor must leave the whole window unpaid.
        stamp = "2026-12-14T04:00:00Z"
        many = [review_page([stamp] * 100, True, f"page{i}") for i in range(20)] + [review_page([stamp])]
        with patch.object(pa, "graphql_user", side_effect=many):
            self.assertEqual(pet.reviews_since("me", "2026-12-14T00:00:00Z", stamp), 2001)
        for cursor in (None, "c1"):
            days = {}
            with patch.object(pa, "graphql_user", side_effect=[pages[0], review_page([stamp], True, cursor)]) as query:
                self.assertIsNone(pet.reviews_since("me", "2026-12-14T00:00:00Z", stamp, by_day=days))
                self.assertEqual(query.call_count, 2)
                self.assertEqual(days, {})
        # Backward or zero-width window returns 0 without touching the API
        with patch.object(pa, "graphql_user", side_effect=AssertionError("must not query")):
            self.assertEqual(pet.reviews_since("me", "2026-12-14T06:00:00Z", "2026-12-14T06:00:00Z"), 0)
            self.assertEqual(pet.reviews_since("me", "2026-12-14T07:00:00Z", "2026-12-14T06:00:00Z"), 0)
        # A gap over a year, an outage, a missing user: None, so grow falls back to the totals
        for failure in (RuntimeError("from and to must be within a year"), TypeError("NoneType")):
            with patch.object(pa, "graphql_user", side_effect=failure):
                self.assertIsNone(pet.reviews_since("me", "2020-01-01T00:00:00Z", "2026-12-14T00:00:00Z"))

    def test_main_asks_for_reviews_since_the_last_check(self):
        asked = []

        def since(login, iso, until):
            asked.append((login, iso))
            self.assertGreaterEqual(until, iso)
            return 7

        owner = (500, 10, 10, 30, 5, 1)
        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                with patch.object(pet.subprocess, "run") as run:
                    run.return_value.returncode = 1  # no saved pet yet: first run back-pays, asks nothing
                    pet.main(stats=lambda login, full=True: ("C", 100.0, owner, "full"), since=since)
                    first = json.loads(Path("images/pet.json").read_text(encoding="utf8"))
                    self.assertEqual(asked, [])
                    self.assertRegex(first["checked"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
                    run.return_value.returncode, run.return_value.stdout = 0, json.dumps(first).encode()
                    pet.main(stats=lambda login, full=True: ("C", 100.0, owner, "full"), since=since)
                    second = json.loads(Path("images/pet.json").read_text(encoding="utf8"))
            finally:
                os.chdir(cwd)
        self.assertEqual(asked, [("wikiepeidia", first["checked"])])
        self.assertEqual(second["xp"] - first["xp"], int(7 * 3 * pet.stats_multiplier(owner)))

    def run_owner(self, saved, stats, since=None, *, now=None, issues=(), badges=None):
        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                with patch.object(pet.subprocess, "run") as run:
                    run.return_value.returncode = 0 if saved else 1
                    run.return_value.stdout = json.dumps(saved or {}).encode()
                    Path("pet-issues.json").write_text(json.dumps(issues), encoding="utf8")
                    pet.main(stats=stats, since=since, now=now, badges=(lambda _: {}) if badges is None else badges)
                return json.loads(Path("images/pet.json").read_text(encoding="utf8"))
            finally:
                os.chdir(cwd)

    def test_delayed_reviews_and_visits_recover_once_per_event_day(self):
        checked = "2026-12-13T23:00:00Z"
        now = pet.stamp_time("2026-12-17T00:15:00Z")
        counts = [0, 0, 0, 3, 0, 0]
        saved = dict(new_pet(), seen=counts, checked=checked, decay=10, active_day=pet.utc_day(pet.stamp_time(checked)))
        stamps = ["2026-12-16T23:58:00Z", "2026-12-16T12:00:00Z", "2026-12-14T23:59:00Z"]
        page = {"pageInfo": {"hasNextPage": False}, "nodes": [{"occurredAt": stamp} for stamp in stamps]}
        issues = [{"number": 1, "author": {"login": "cat"}, "title": "pet: play", "createdAt": "2026-12-15T00:01:00Z"}]
        with patch.object(pa, "graphql_user", return_value={"contributionsCollection": {"pullRequestReviewContributions": page}}):
            result = self.run_owner(saved, lambda login, **kw: stats("C", 100, counts), now=now, issues=issues)
        self.assertEqual(result["decay"], 7)
        self.assertEqual(result["active_day"], pet.utc_day(now) - 1)
        self.assertEqual(result["recent"][0][2], pet.stamp_time(issues[0]["createdAt"]))

    def test_legacy_play_starts_decay_but_a_new_pet_waits(self):
        for plays, day in ((1, 20000), (0, None)):
            result = self.run_owner(dict(new_pet(), plays=plays), lambda login: None, now=20000 * pet.DAY)
            self.assertEqual(result["active_day"], day)

    def test_failed_review_lookup_keeps_the_checkpoint_for_a_retry(self):
        owner = (500, 10, 10, 30, 5, 1)
        full = lambda login, full=True: ("C", 100.0, owner, "full")  # noqa: E731
        first = self.run_owner(None, full, lambda *a: self.fail("first run asks nothing"))
        recent = dict(first, checked=time.strftime(pet.STAMP, time.gmtime(time.time() - 6 * 3600)))
        # Outage: no review XP this run, and the checkpoint stays put so the next run covers the gap
        after_outage = self.run_owner(recent, full, lambda *a: None)
        self.assertEqual((after_outage["checked"], after_outage["xp"]), (recent["checked"], recent["xp"]))
        asked = []
        recovered = self.run_owner(after_outage, full, lambda login, iso, until: asked.append(iso) or 5)
        self.assertEqual(asked, [recent["checked"]])
        self.assertEqual(recovered["xp"] - recent["xp"], int(5 * 3 * pet.stats_multiplier(owner)))
        self.assertNotEqual(recovered["checked"], recent["checked"])
        # Over a year since the last check, or a garbled checkpoint: GitHub can't answer, so fall back and move on
        for stale in ("2020-01-01T00:00:00Z", "not a date"):
            moved = self.run_owner(dict(first, checked=stale), full, lambda *a: None)
            self.assertNotEqual(moved["checked"], stale)

    def test_owner_estimate_saves_real_commits_not_the_scaled_ones(self):
        raw = (100, 3, 2, 1, 4, 5)
        user = {"followers": {"totalCount": 5}, "pullRequests": {"totalCount": 3}, "issues": {"totalCount": 2},
                "contributionsCollection": {"totalCommitContributions": 100, "totalPullRequestReviewContributions": 1},
                "repositories": {"nodes": [{"stargazerCount": 4}]}}
        with patch.object(pa, "profile_rank", side_effect=RuntimeError("504")), \
                patch.object(pa, "graphql_user", return_value=user):
            state = self.run_owner(None, pet.fetch_stats, lambda *a: None)
        self.assertEqual(state["seen"], list(raw))  # 100 commits, not 400
        graded = (400, 3, 2, 1, 4, 5)
        self.assertEqual(state["rank"], pa.readme_rank(*graded))
        units = sum(c * xp for c, xp in zip(raw, pet.ACTIVITY_XP))
        self.assertEqual(state["xp"], int(units * pet.multiplier(pa.rank_score(*graded), raw)))
        # A later full lookup with the real all-time total just pays the difference
        later = self.run_owner(state, lambda login, full=True: ("B", 60.0, (130, 3, 2, 1, 4, 5), "full"), lambda *a: 0)
        self.assertEqual(later["seen"][0], 130)

    def test_visitors_pay_their_own_rank(self):
        state = new_pet()
        reply = pet.apply(state, "legend", "feed", 0, stats("S", 1))
        self.assertEqual(state["xp"], 10 * 10**16)
        self.assertIn("+100 Quadrillion XP", reply)
        self.assertIn("| 🏅 Your multiplier: rank S (top 1.00%) ×10 Quadrillion, contributions ×1.0 | ×10 Quadrillion |", reply)
        self.assertIn("| **Total** | **+100 Quadrillion XP** |", reply)
        self.assertIn("New evolution: Satellite Constellation!", reply)
        state = new_pet()
        reply = pet.apply(state, "newbie", "play", 0, stats("C", 99.9))
        self.assertEqual(state["xp"], 5)
        self.assertRegex(reply, r"Your multiplier: .* \| ×1\.0 \|")
        self.assertNotIn("estimated", reply)
        reply = pet.apply(state, "ghost", "feed", 0, None)  # stats unavailable: base XP, and it says so
        self.assertEqual(state["xp"], 15)
        self.assertIn("couldn't read your GitHub stats", reply)

    def test_main_grows_from_owner_and_scales_each_visitor(self):
        ranks = {"wikiepeidia": stats("B", 53.3, (2453, 35, 21, 60, 17, 2)),
                 "star-dev": stats("A+", 10.0), "fresh": stats("C", 100.0)}
        calls = []

        def fake(login, full=True):
            calls.append(login)
            return ranks.get(login)

        issues = [{"number": n, "title": t, "author": {"login": who}} for n, t, who in
                  [(1, "pet: feed", "star-dev"), (2, "pet: play", "fresh"), (3, "pet: feed", "star-dev"),
                   (4, "pet: feed", "nobody"), (5, "pet: dance", "spammer"), (6, "pet: pat", "spammer")]]
        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                Path("pet-issues.json").write_text(json.dumps(issues), encoding="utf8")
                pet.main(stats=fake)
                replies = dict(json.loads(Path("pet-replies.json").read_text(encoding="utf8")))
                state = json.loads(Path("images/pet.json").read_text(encoding="utf8"))
                svg = Path("images/pet.svg").read_text(encoding="utf8")
                ET.fromstring(svg)
            finally:
                os.chdir(cwd)
        # Each visitor looked up once; invalid commands never cost a lookup but still get an answer
        self.assertEqual(calls, ["wikiepeidia", "star-dev", "fresh", "nobody"])
        self.assertIn("only understands", replies[5])
        self.assertIn("only understands", replies[6])
        units = 2453 + 35 * 5 + 21 * 3 + 60 * 3 + 17 * 10 + 2 * 20
        self.assertIn("you're on cooldown! You can feed it again in 1 hour.", replies[3])  # star-dev's second feed
        expected = (int(units * pet.multiplier(53.3, (2453, 35, 21, 60, 17, 2)))
                    + int(10 * pet.multiplier(10.0)) + 5 + 10)
        self.assertEqual(state["xp"], expected)
        self.assertEqual((state["owner"], state["rank"], state["seen"]), ("wikiepeidia", "B", [2453, 35, 21, 60, 17, 2]))
        self.assertEqual(state["board"], pet.board("B", 53.3, state["seen"], expected, owner_visit=True))  # what the rank page opens with
        self.assertEqual(state["board"]["feed"], "+5 to +15 XP")
        self.assertEqual(state["board"]["counts"], ["2,453", "35", "21", "60", "17", "2"])
        self.assertIn("rank A+", replies[1])
        self.assertIn("couldn't read", replies[4])
        mult = pa._SVG_NUM.sub(lambda m: m.group(1).translate(pa._SWAP_SEP),
                               pet.times(pet.multiplier(53.3, (2453, 35, 21, 60, 17, 2))))
        self.assertIn('<tspan class="owner rank-B">@wikiepeidia</tspan>&#x27;s GitHub activity sets the multiplier', svg)
        x = pet.TILES_X + 10 + 3 * (pet.TILE_W + pet.TILE_GAP)
        self.assertIn(f'class="value" x="{x}" y="{pet.TILES_Y + 37}">{mult}<', svg)  # the XP multiplier tile
        self.assertIn("Last 3 visitors", svg)
        self.assertRegex(svg, r">[\d.]+ XP to level [\d.]+<")

    def test_same_rank_different_stats_get_different_multipliers(self):
        # chuchoagaran's example: two rank-A users, one with 10 thousand commits and one with 100 thousand
        user1 = (10_000, 100, 60, 20, 300, 100)
        user2 = (100_000, 100, 60, 20, 300, 100)
        user3 = (10**9, 100, 60, 20, 300, 100)
        scores = [pa.rank_score(*u) for u in (user1, user2, user3)]
        self.assertEqual([pa.readme_rank(*u) for u in (user1, user2, user3)], ["A", "A", "A"])
        # The rank formula has flattened out: 100 thousand and 1 billion commits score exactly the same...
        self.assertEqual(scores[1], scores[2])
        self.assertEqual(pet.rank_multiplier(scores[1]), pet.rank_multiplier(scores[2]))
        # ...but their multipliers still differ, more commits always paying more
        m1, m2, m3 = (pet.multiplier(score, u) for score, u in zip(scores, (user1, user2, user3)))
        self.assertLess(m1, m2)
        self.assertLess(m2, m3)
        self.assertGreater(m2 / m1, Decimal("1.15"))  # a 10x gap in commits is a visible gap in XP, not a rounding error
        # Feeding: user2 gives more than user1, and both replies explain both parts
        a, b = new_pet(), new_pet()
        reply1 = pet.apply(a, "user1", "feed", 0, ("A", scores[0], user1, "full"))
        reply2 = pet.apply(b, "user2", "feed", 0, ("A", scores[1], user2, "full"))
        self.assertLess(a["xp"], b["xp"])
        self.assertIn("rank A (top 13.37%) ×9.8 Million, contributions ×4.2 | ×41 Million |", reply1)
        self.assertIn("contributions ×5.0 |", reply2)

    def test_stress_more_of_any_stat_never_pays_less(self):
        rng = random.Random(1307)
        for trial in range(3000):
            counts = [rng.choice([0, 1, 7, 50, 999, 10**4, 10**6, 10**12]) for _ in range(6)]
            bumped = list(counts)
            i = rng.randrange(6)
            bumped[i] += rng.choice([1, 10, 10**3, 10**9])
            before = pet.multiplier(pa.rank_score(*counts), counts)
            after = pet.multiplier(pa.rank_score(*bumped), bumped)
            with self.subTest(trial=trial, counts=counts, stat=i):
                self.assertGreater(after, before)
        # Two random users with different stats essentially never tie
        mults = {pet.multiplier(pa.rank_score(*u), u) for u in
                 {tuple(rng.randint(0, 10**6) for _ in range(6)) for _ in range(2000)}}
        self.assertGreater(len(mults), 1990)

    def test_stats_multiplier_shrugs_off_bad_api_values(self):
        self.assertEqual(pet.stats_multiplier(()), 1)
        self.assertEqual(pet.stats_multiplier((0, 0, 0, 0, 0, 0)), 1)
        self.assertEqual(pet.stats_multiplier((None, -5, "x", 3.9, "7", 0)), pet.stats_multiplier((0, 0, 0, 3, 7, 0)))
        self.assertEqual(pet.clean((None, -5, "x", 3.9, "7", 10**400)), [0, 0, 0, 3, 7, 10**400])
        self.assertAlmostEqual(float(pet.stats_multiplier((10**300, 0, 0, 0, 0, 0))), 300.0, places=6)

    def test_stats_fall_back_to_a_quick_estimate_then_to_base_xp(self):
        quick_user = {"followers": {"totalCount": 4}, "pullRequests": {"totalCount": 9}, "issues": {"totalCount": 2},
                      "contributionsCollection": {"totalCommitContributions": 321,
                                                  "totalPullRequestReviewContributions": 5},
                      "repositories": {"nodes": [{"stargazerCount": 30}, {"stargazerCount": 12}]}}
        boom = RuntimeError("504")
        with patch.object(pa, "profile_rank", return_value=(None, "B", (100, 2, 3, 4, 5, 6))) as full, \
                patch.object(pa, "graphql_user") as quick:
            self.assertEqual(pet.fetch_stats("ok"), (pa.readme_rank(100, 2, 3, 4, 5, 6), pa.rank_score(100, 2, 3, 4, 5, 6), [100, 2, 3, 4, 5, 6], "full"))
            quick.assert_not_called()
            full.assert_called_once_with("ok")
        with patch.object(pa, "profile_rank", side_effect=boom), patch.object(pa, "graphql_user", return_value=quick_user):
            # 321 commits this year count as 1,284 when grading (github-stats-extended's default card: last
            # year's commits, median 250), but the activity reported back stays 321: they're real commits
            counts, graded = [321, 9, 2, 5, 42, 4], (321 * 4, 9, 2, 5, 42, 4)
            self.assertEqual(pa.readme_rank(*graded), "B")
            self.assertEqual(pet.fetch_stats("slow"), ("B", pa.rank_score(*graded), counts, "estimate"))
            state = new_pet()
            reply = pet.apply(state, "slow", "feed", 0, pet.fetch_stats("slow"))
            self.assertIn("estimated from a quick lookup", reply)
            self.assertEqual(state["xp"], int(10 * pet.multiplier(pa.rank_score(*graded), counts)))
        # Both lookups fail, or the user doesn't exist (GraphQL gives user: null): base XP, never a crash
        for quick in (boom, TypeError("'NoneType' object is not subscriptable")):
            with patch.object(pa, "profile_rank", side_effect=boom), patch.object(pa, "graphql_user", side_effect=quick):
                self.assertIsNone(pet.fetch_stats("ghost"))
        with patch.object(pa, "profile_rank", side_effect=boom), patch.object(pa, "graphql_user", return_value=None):
            self.assertIsNone(pet.fetch_stats("deleted-user"))
        # The API returns junk counts: cleaned, not crashed
        with patch.object(pa, "profile_rank", return_value=(None, "C", (None, "3", -1, 2.5, 0, None))):
            self.assertEqual(pet.fetch_stats("weird")[2], [0, 3, 0, 2, 0, 0])

    def test_big_sweep_downgrades_lookups_instead_of_timing_out(self):
        # 40 different visitors; every lookup "takes" 10 seconds on a fake clock
        clock = [0.0]
        calls = []

        def slow(login, full=True):
            calls.append((login, full))
            clock[0] += 10
            return ("B", 50.0, (100, 1, 1, 1, 1, 1), "full" if full else "estimate")

        issues = [{"number": n, "title": "pet: feed", "author": {"login": f"user{n}"}} for n in range(1, 41)]
        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                Path("pet-issues.json").write_text(json.dumps(issues), encoding="utf8")
                pet.main(stats=slow, clock=lambda: clock[0])
                replies = dict(json.loads(Path("pet-replies.json").read_text(encoding="utf8")))
            finally:
                os.chdir(cwd)
        modes = [full for login, full in calls if login != "wikiepeidia"]
        # The owner's lookup (10s) counts too: full lookups until 120s, estimates until 240s, then none
        self.assertEqual(modes, [True] * 11 + [False] * 12)
        self.assertEqual(len(replies), 40)  # everyone still gets an answer
        self.assertIn("estimated from a quick lookup", replies[20])
        self.assertIn("couldn't read your GitHub stats", replies[40])
        self.assertEqual(pet.FULL_BUDGET + 120, pet.QUICK_BUDGET)

    def run_main(self, issues, fake):
        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                Path("pet-issues.json").write_text(json.dumps(issues), encoding="utf8")
                pet.main(stats=fake)
                replies = dict(json.loads(Path("pet-replies.json").read_text(encoding="utf8")))
                state = json.loads(Path("images/pet.json").read_text(encoding="utf8"))
                svg = Path("images/pet.svg").read_text(encoding="utf8")
            finally:
                os.chdir(cwd)
        ET.fromstring(svg)
        return replies, state, svg

    def test_ten_visitors_fill_the_card_and_the_eleventh_pushes_the_oldest_out(self):
        long_name = "a" * 39  # GitHub's longest possible login
        logins = [f"dev{i}" for i in range(9)] + [long_name, "late-comer"]
        issues = [{"number": n, "title": "pet: feed" if n % 2 else "pet: play", "author": {"login": who}}
                  for n, who in enumerate(logins, 1)]
        replies, state, svg = self.run_main(issues, lambda login, full=True: None)
        self.assertEqual(len(replies), 11)
        self.assertEqual([r[0] for r in state["recent"]], logins[::-1][:10])  # dev0 dropped off recent
        self.assertIn("🐾 Last 10 visitors</text>", svg)  # no legend: each tile shows what that visitor gave
        self.assertIn("🏆 Top 10 visits</text>", svg)
        recent_svg = re.search(r'<g class="board-page board-recent">(.*?)</g>\s*<g class="board-page board-top">', svg, re.S)[1]
        self.assertNotIn("@dev0<", recent_svg)
        cells = re.findall(r'<text class="muted who" x="(\d+)" y="(\d+)">([^<]+)<tspan x="(\d+)">@([^<]+)</tspan>', recent_svg)
        self.assertTrue(cells[1][4].startswith("aaaa") and cells[1][4].endswith("…") and len(cells[1][4]) < len(long_name))
        self.assertEqual([cells[0][4]] + [c[4] for c in cells[2:]], ["late-comer"] + logins[8:0:-1])
        # A board of five rows of two, newest first; each shows the food (odd issue numbers) or toy that visit gave
        self.assertEqual([(int(x), int(y)) for x, y, _, _, _ in cells],
                         [(35 + (pet.BOARD_W + pet.TILE_GAP) * (i % 2), pet.VISITORS_Y + 27 + 30 * (i // 2)) for i in range(10)])
        self.assertTrue(all(int(name_x) == int(x) + 20 for x, _, _, name_x, _ in cells))
        # Each tile ends with the XP that visit gave and its compact 2-line stacked UTC date (DD/MM over YYYY)
        self.assertEqual(re.findall(r'class="gave diff-add" x="\d+" y="\d+" text-anchor="end">\+([\d,]+) XP<', recent_svg),
                         [f"{entry[4]:,}" for entry in state["recent"]])
        days = re.findall(r'class="muted visit-day" x="\d+" y="\d+" text-anchor="middle">(\d{2}/\d{2})<', recent_svg)
        years = re.findall(r'class="muted visit-year" x="\d+" y="\d+" text-anchor="middle">(\d{4})<', recent_svg)
        self.assertEqual([f"{d}/{y}" for d, y in zip(days, years)], [pet.visit_date(entry[2]) for entry in state["recent"]])
        self.assertEqual([c[2] for c in cells], [entry[5] for entry in state["recent"]])
        self.assertTrue(all(c[2] in (pet.FOODS if n % 2 else pet.SPORTS) for c, n in zip(cells, range(11, 1, -1))))
        # Visits saved before the pet picked foods and toys, or with junk in that place, get the default icons
        # (and legacy visits without measured Pure XP stay in Last visitors without fabricating a Top 10 page)
        old = [["a", "feed", 0, None, 5], ["b", "play", 0, None, 5], ["c", "code", 0, None, 5, "<b>"], ["d", "feed", 0, None, 5, "🍝"]]
        old_svg = pet.render(dict(new_pet(), recent=old), 0)
        self.assertNotIn('<g class="board-page board-top">', old_svg)
        icons = re.findall(r'<text class="muted who" x="\d+" y="\d+">([^<]+)<tspan', old_svg)
        self.assertEqual(icons, ["🍖", "🎾", "🍝", "🍝"])
        # The 39-character login is cut short with "…" instead of running into its neighbour
        self.assertNotIn(long_name, svg)
        for name in ("@" + long_name, "@" + "W" * 39, "@weekend-coder", "@x"):
            self.assertIsNone(pa._fit_width(pet.short(name), 12, 84), name)
        self.assertEqual(pet.short("@x"), "@x")
        self.assertIn("Nobody has visited yet", pet.render(new_pet(), 0))
        one = new_pet()
        pet.apply(one, "solo", "play", 0)
        self.assertIn("🐾 Last 1 visitor</text>", pet.render(one, 0))

    def test_card_height_follows_the_visitor_rows(self):
        # chuchoagaran's issue #11: one visitor left a blank second row at the bottom of the card
        heights = {}
        for n in (0, 1, 4, 5, 6, 10, 12):
            state = new_pet()
            for i in range(n):
                pet.apply(state, f"user{i}", "feed" if i % 2 else "play", i)
            svg = pet.render(state, 100)
            root = ET.fromstring(svg)
            height = int(root.get("height"))
            self.assertEqual(root.get("viewBox"), f"0 0 640 {height}")
            self.assertIn(f'<rect class="surface" x="0.5" y="0.5" width="639" height="{height - 1}" rx="10"/>', svg)
            # Every line sits inside the card with room to breathe, and the last one is near the bottom
            ys = [int(y) for y in re.findall(r'<text[^>]* y="(\d+)"', svg)]
            self.assertLessEqual(max(ys) + 16, height)
            self.assertGreaterEqual(max(ys) + 24, height)
            heights[n] = height
        self.assertEqual(heights[0], pet.VISITORS_Y + 20)  # just the "Nobody has visited yet" line
        self.assertEqual(heights[5], heights[6])  # two to a row
        self.assertEqual(heights[10], heights[12])  # only the last 10 are shown
        self.assertEqual([heights[4] - heights[1], heights[6] - heights[4], heights[10] - heights[6]], [30, 30, 60])
        self.assertLess(heights[0], heights[1])

    def test_logins_take_their_rank_colour(self):
        state = dict(new_pet(), owner="wikiepeidia", rank="B", score=55.0, seen=[2000, 30, 20, 50, 15, 2])
        for user, grade in (("mythic", "S"), ("plat", "B+"), ("newbie", "C")):
            pet.apply(state, user, "feed", 0, (grade, 50.0, (1, 1, 1, 1, 1, 1), "full"))
        pet.apply(state, "ghost", "play", 0, None)  # lookup failed: no rank, no colour
        state["recent"].append(["wikiepeidia", "feed", 0])  # saved before ranks were kept: the owner's is known
        state["recent"].append(["old-friend", "feed", 0])  # ...anyone else's isn't
        svg = pet.render(state, 0)
        ET.fromstring(svg)
        for user, cls in (("mythic", "rank-S"), ("plat", "rank-Bp"), ("newbie", "rank-C"), ("wikiepeidia", "rank-B")):
            self.assertRegex(svg, rf'<tspan x="\d+" class="{cls}">@{user}</tspan>')
        for user in ("ghost", "old-friend"):
            self.assertRegex(svg, rf'<tspan x="\d+">@{user}</tspan>')
        self.assertEqual([entry[3] for entry in state["recent"][:4]], [None, "C", "B+", "S"])
        # What each visit gave, after every multiplier; "–" for visits saved before that was kept
        recent_svg = re.search(r'<g class="board-page board-recent">(.*?)</g>\s*<g class="board-page board-top">', svg, re.S)[1]
        self.assertEqual(re.findall(r'class="gave diff-add"[^>]*>([^<]+)<', recent_svg),
                         [f"+{pet.number(entry[4])} XP" for entry in state["recent"][:4]] + ["–", "–"])
        self.assertTrue(all(entry[4] > 0 for entry in state["recent"][:4]))
        # Emerald (B) is green; every grade has its own colour, readable on the light and the dark card
        self.assertEqual(pet.grade_class("B"), "rank-B")
        self.assertEqual({pet.grade_class(g) for g in pa.RANK_THEMES}, {f"rank-{g.replace('+', 'p').replace('-', 'm')}" for g in pa.RANK_THEMES})
        self.assertEqual(pet.grade_class(None), "")
        self.assertEqual(pet.grade_class("Z"), "")

        def contrast(a, b):
            def lum(c):
                rgb = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
                rgb = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in rgb]
                return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]
            hi, lo = sorted((lum(a), lum(b)), reverse=True)
            return (hi + 0.05) / (lo + 0.05)
        light = dict(re.findall(r"\.(rank-\w+) \{ fill: (#[0-9a-f]{6}); font-weight: 600 \}", pet.RANK_CSS.split("@media")[0]))
        dark = dict(re.findall(r"\.(rank-\w+) \{ fill: (#[0-9a-f]{6}) \}", pet.RANK_CSS.split("@media")[1]))
        self.assertEqual(len(light), 9)
        self.assertEqual(len(set(light.values())), 9)
        self.assertEqual(light["rank-B"], "#166534")  # emerald green
        for cls in light:
            self.assertGreaterEqual(contrast(light[cls], "#ffffff"), 4.5, cls)
            self.assertGreaterEqual(contrast(dark[cls], "#0d1117"), 4.5, cls)

    def test_total_xp_and_level_xp_are_shown_apart(self):
        def text(xp, y, x=None):
            svg = pet.render(dict(new_pet(), xp=xp, feeds=3, plays=12), 0)
            where = f'x="{x}" y="{y}"' if x is not None else f'y="{y}"'
            return re.search(where + r'[^>]*>([^<]*)<', svg)[1]
        tile = lambda i: pet.TILES_X + 10 + (pet.TILE_W + pet.TILE_GAP) * i  # noqa: E731
        # The bar's label is what's left of this level, the line under it is progress inside the level,
        # and the tiles hold the totals: Total XP farmed, fed, played, multiplier
        self.assertEqual(text(1_846_901, 86, 440), "2,099 XP to level 430")
        self.assertEqual(text(1_846_901, 106), "Level 429 progress: 6,491 / 8,590 XP")
        self.assertEqual([text(1_846_901, pet.TILES_Y + 37, tile(i)) for i in range(5)], ["1,846,901", "3", "12", "×1.0", "×1.000"])
        self.assertEqual([text(0, pet.TILES_Y + 17, tile(i)) for i in range(5)],
                         ["Total XP farmed", "🍖 Fed", "🎾 Played", "XP multiplier", "Level bonus"])
        self.assertEqual((text(0, 86, 440), text(0, 106)), ("10 XP to level 1", "Level 0 progress: 0 / 10 XP"))
        # Exact up to 10^12, then readable names; what's left is always there (Codex: 10^12 still has 1,479,840)
        self.assertEqual(text(10**12, 86, 440), "1,479,840 XP to level 316,228")
        self.assertEqual(text(10**12, pet.TILES_Y + 37, tile(0)), "1 Trillion")
        # Levels stay unabbreviated up to 1 Billion so exact birthdate milestones print verbatim
        self.assertEqual(text(10**18, 86, 440), "6,218,062,890 XP to level 316,227,767")
        self.assertEqual(text(10**20, 86, 440), "52,596,309,210 XP to the next level")
        self.assertTrue(text(10 * (10**3003) ** 2, 86, 440).endswith("XP to the next level"))
        for xp in (10**30, 10**700, 10 * (10**3003) ** 2 - 1):
            self.assertRegex(text(xp, 86, 440), r"^\S.* XP to ")

    def test_stat_tiles_sit_in_the_right_column_and_fit(self):
        svg = pet.render(dict(new_pet(), xp=10**12 - 1, feeds=10**9, plays=10**15, owner="x", score=1e-200,
                              seen=[10**30] * 6), 0)
        tiles = [tuple(map(float, t)) for t in
                 re.findall(r'<rect class="tile" x="([\d.]+)" y="([\d.]+)" width="(\d+)" height="(\d+)"', svg)]
        self.assertEqual(len(tiles), 5)
        self.assertEqual(tiles[0][0], 26.5)  # lined up with the divider and the visitor grid below
        self.assertLessEqual(tiles[-1][0] + tiles[-1][2], 614.5)  # inside the divider's right end
        self.assertGreaterEqual(tiles[0][1], 122)  # under the pet emoji and the progress line at y=106
        for (x, _, w, _), nxt in zip(tiles, tiles[1:]):
            self.assertEqual(nxt[0] - (x + w), pet.TILE_GAP + 1)
        # Huge values are squeezed into their tile, never spilling into the next one
        for _, fit in re.findall(rf'<text class="value" x="(\d+)" y="{pet.TILES_Y + 37}"(?: textLength="(\d+)")?', svg):
            if fit:
                self.assertLessEqual(int(fit), pet.TILE_W - 20)
        self.assertIn(".tile { fill: #161b22; stroke: #30363d }", pet.STYLE)  # its own dark step, not a flip

    def test_bar_measures_this_level_so_a_near_total_can_still_be_75_percent(self):
        # The live card at level 429: 99.9% of the total looks almost done, but the level spans
        # 1,840,410..1,849,000 (8,590 XP) and 6,491 of it is done: 75%, with 2,099 to go
        svg = pet.render(dict(new_pet(), xp=1_846_901), 0)
        self.assertIn('width="227" height="10" rx="5"', svg)  # 6,491 / 8,590 = 75.6% of the 300px bar
        self.assertIn(">2,099 XP to level 430<", svg)
        self.assertIn(">Level 429 progress: 6,491 / 8,590 XP<", svg)

    def test_stress_bar_percent_and_xp_to_go_agree_with_the_level_maths(self):
        rng = random.Random(429)
        # 69 is level 2 (40..90), 58% done: float maths used to say 57
        cases = [0, 9, 10, 39, 40, 69, 1_840_410, 1_848_999, 1_849_000, 99_999_999_999]
        cases += [rng.randrange(10**rng.randint(1, 11)) for _ in range(400)]
        cases += [10 * rng.randrange(1, 300_000) ** 2 + d for d in (-1, 0, 1) for _ in range(100)]
        for xp in cases:
            with self.subTest(xp=xp):
                lv = pet.level(xp)
                low, high = 10 * lv * lv, 10 * (lv + 1) ** 2
                self.assertTrue(low <= xp < high)
                svg = pet.render(dict(new_pet(), xp=xp), 0)
                as_int = lambda v: int(v.replace(",", ""))  # noqa: E731
                left = as_int(re.search(r">([\d,]+) XP to level ", svg)[1])
                into, span = map(as_int, re.search(r">Level [\d,]+ progress: ([\d,]+) / ([\d,]+) XP<", svg).groups())
                total = as_int(re.search(rf'class="value" x="{pet.TILES_X + 10}" y="{pet.TILES_Y + 37}"[^>]*>([\d,]+)<', svg)[1])
                self.assertEqual((total, into, span, into + left), (xp, xp - low, high - low, high - low))
                self.assertGreater(left, 0)
                width = int(re.search(r'<rect class="bar" x="128" y="76" width="(\d+)"', svg)[1])
                self.assertEqual(width, round(300 * (xp - low) / (high - low)))

    def test_card_explainer_lines_read_without_squeezing(self):
        state = dict(new_pet(), owner="wikiepeidia", rank="B", score=52.85, seen=[2453, 35, 21, 60, 17, 2])
        svg = pet.render(state, 0)
        self.assertIn('<tspan class="owner rank-B">@wikiepeidia</tspan>&#x27;s GitHub activity sets the multiplier; '
                      "visitors bring their own rank<", svg)
        for y in (86, 106, pet.TILES_Y + 17, pet.TILES_Y + 37, pet.DECAY_Y + 19, pet.LINES_Y + 19, pet.GROWS_Y):
            self.assertNotRegex(svg, rf'y="{y}" textLength')  # fits at full size, nothing crushed
        self.assertNotIn("per commit, PR, star", svg)
        self.assertNotIn("rank B =", svg)  # the multiplier moves with every stat; the grade alone misleads
        self.assertIn(".owner { fill: #0969da", pet.STYLE)  # the owner stands out, in both themes
        self.assertIn(".owner { fill: #4493f8 }", pet.STYLE)
        self.assertNotIn("owner", pet.render(new_pet(), 0).split("</style>")[1])  # no owner yet: plain line

    def test_stress_play_pays_half_a_feed_at_every_multiplier(self):
        rng = random.Random(2026)
        grades = [1, 12.5, 25, 37.5, 50, 62.5, 75, 87.5, 100]  # S through C, plus random scores between
        for trial in range(2000):
            score = rng.choice(grades) if trial % 3 else rng.uniform(0.5, 100)
            counts = tuple(rng.choice([0, 3, 40, 900, 10**5, 10**9]) for _ in range(6))
            who = ("X", score, counts, rng.choice(["full", "estimate"]))
            mult = pet.multiplier(score, counts)
            fed, played = dict(new_pet(), last_fed=123), dict(new_pet(), last_fed=123)
            feed_reply = pet.apply(fed, "u", "feed", 999, who)
            play_reply = pet.apply(played, "u", "play", 999, who)
            self.assertEqual(fed["xp"], int(10 * mult))
            self.assertEqual(played["xp"], int(5 * mult))
            self.assertLessEqual(abs(2 * played["xp"] - fed["xp"]), 1)  # half, give or take rounding
            self.assertEqual((played["last_fed"], played["plays"], played["feeds"]), (123, 1, 0))  # play isn't food
            self.assertEqual(pet.hunger(played, 999), pet.hunger(dict(new_pet(), last_fed=123), 999))
            for reply in (feed_reply, play_reply):
                self.assertIn(f"| {pet.times(mult)} |", reply)
                self.assertEqual("estimated from a quick lookup" in reply, who[3] == "estimate")
            self.assertTrue(play_reply.startswith("🎾 Boing! +" + pet.number(played["xp"]) + " XP."))

    def test_play_and_feed_sounds_rotate(self):
        state = new_pet()
        plays = [pet.apply(state, "kid", "play", t * 3600).split("!")[0] for t in range(10)]
        feeds = [pet.apply(state, "chef", "feed", t * 3600).split("!")[0] for t in range(10)]
        self.assertEqual(plays[:5], pet.SOUNDS["play"])
        self.assertEqual(feeds[:5], pet.SOUNDS["feed"])
        self.assertEqual(plays[5:], plays[:5])  # and wrap around
        self.assertFalse(set(plays) & set(feeds))

    def test_stress_random_sweeps_of_ten_visitors_add_up(self):
        rng = random.Random(42)
        for sweep in range(60):
            people = {f"v{i}": tuple(rng.choice([0, 1, 30, 500, 10**4, 10**7]) for _ in range(6)) for i in range(10)}
            people["wikiepeidia"] = (2453, 35, 21, 60, 17, 2)
            down = set(rng.sample(sorted(people)[:-1], 2))  # two visitors whose stats lookup fails

            def fake(login, full=True):
                if login in down:
                    return None
                counts = people[login]
                return pa.readme_rank(*counts), pa.rank_score(*counts), counts, "full" if full else "estimate"

            issues = [{"number": n, "title": f"pet: {rng.choice(['feed', 'play', 'PLAY', 'Feed', 'nap'])}",
                       "author": {"login": f"v{rng.randrange(10)}"}} for n in range(1, rng.randint(1, 40))]
            replies, state, svg = self.run_main(issues, fake)
            expected, feeds, plays, valid = 0, 0, 0, []
            for issue in issues:
                action = issue["title"][5:].lower()
                login = issue["author"]["login"]
                if action not in pet.VISIT_XP or (login, action) in {(who, what) for who, what in valid}:
                    continue  # not a command, or the same visitor again within the hour: no XP
                valid.append((login, action))
                mult = 1 if login in down else pet.multiplier(pa.rank_score(*people[login]), people[login])
                expected += int(pet.VISIT_XP[action] * mult)
                feeds, plays = feeds + (action == "feed"), plays + (action == "play")
            owner = people["wikiepeidia"]
            units = sum(c * xp for c, xp in zip(owner, pet.ACTIVITY_XP))
            expected += int(units * pet.multiplier(pa.rank_score(*owner), owner))
            self.assertEqual((state["xp"], state["feeds"], state["plays"]), (expected, feeds, plays))
            self.assertEqual(len(replies), len(issues))
            self.assertEqual([r[0] for r in state["recent"]], [who for who, _ in valid][::-1][:10])
            recent_match = re.search(r'<g class="board-page board-recent">(.*?)</g>\s*<g class="board-page board-top">', svg, re.S)
            recent_svg = recent_match[1] if recent_match else svg
            self.assertEqual(recent_svg.count('<text class="muted who"'), min(10, len(valid)))

    def test_every_stage_has_its_own_four_moods(self):
        self.assertEqual(set(pet.LOOKS), {name for _, _, name in pet.STAGES})
        all_moods = [m for _, moods in pet.LOOKS.values() for m in moods]
        self.assertEqual(len(all_moods), 4 * len(pet.STAGES))
        self.assertEqual(len(set(all_moods)), len(all_moods))  # no stage reuses another's line
        for name, (colour, moods) in pet.LOOKS.items():
            self.assertRegex(colour, r"^#[0-9a-f]{6}$", name)
            for text in moods:
                self.assertIsNone(pa._fit_width(text, 15, 490), text)  # fits the card unsqueezed

    def test_mood_follows_the_stage_and_the_hunger(self):
        now = 10**6
        seen = []
        for lv, emoji, name in pet.STAGES:
            for tier, hours in enumerate((1, 10, 30, 100)):
                state = dict(new_pet(), xp=10 * lv * lv, last_fed=now - hours * 3600)
                self.assertEqual(pet.hunger(state, now), tier)
                svg = pet.render(state, now)
                ET.fromstring(svg)
                self.assertIn(escape_xml(pet.LOOKS[name][1][tier]), svg)
                seen.append(pet.mood(state, now))
        self.assertEqual(len(set(seen)), 4 * len(pet.STAGES))
        self.assertNotIn("Full and smug", pet.mood(dict(new_pet(), xp=10 * 10**12, last_fed=now), now))
        self.assertEqual(pet.mood(dict(new_pet(), xp=10**9), now), "Waiting for its first snack")

    def test_the_higher_the_stage_the_fancier_the_bar(self):
        now = 10**6
        marks = {"gradient": None, "gloss": 'class="gloss"', "shimmer": 'class="move shine"',
                 "glow": 'filter="url(#glow)"', "pulse": 'class="move pulse"', "rainbow": 'class="move rain"'}
        fanciness = []
        for i, (lv, emoji, name) in enumerate(pet.STAGES):
            state = dict(new_pet(), xp=10 * lv * lv + 10 * (2 * lv + 1) // 2, last_fed=now)  # half way
            svg = pet.render(state, now)
            ET.fromstring(svg)
            stops = re.findall(r'<stop offset="[\d.]+" stop-color="(#[0-9a-f]{6})"/>', svg)
            unlocked = {fx for fx, at in pet.BAR_FX.items() if lv >= at}
            nxt = pet.STAGES[min(i + 1, len(pet.STAGES) - 1)][2]
            if "rainbow" in unlocked:
                self.assertEqual(stops, list(pet.RAINBOW), name)
                self.assertEqual(svg.count("✨"), 3)
            elif "gradient" in unlocked:
                self.assertEqual(stops, [pet.LOOKS[name][0], pet.LOOKS[nxt][0]], name)  # fades toward the next stage
            else:
                self.assertEqual(stops, [pet.LOOKS[name][0]] * 2, name)  # a flat bar in its own colour
            for fx, mark in marks.items():
                if mark:
                    self.assertEqual(mark in svg, fx in unlocked, (name, fx))
            fanciness.append(len(unlocked))
        self.assertEqual(fanciness, sorted(fanciness))  # never less fancy as it grows
        self.assertEqual((fanciness[0], fanciness[-1]), (0, len(pet.BAR_FX)))
        # Reachable stages already show it off: the Monolith has a gloss, a Microservice Swarm shimmers
        self.assertIn('class="gloss"', pet.render(dict(new_pet(), xp=10 * 25 ** 2), now))
        self.assertIn('class="move shine"', pet.render(dict(new_pet(), xp=10 * 100 ** 2), now))

    def test_fancy_bar_respects_reduced_motion_hunger_and_tiny_widths(self):
        now = 10**6
        self.assertIn("@media (prefers-reduced-motion: reduce) { .move { animation: none } }", pet.STYLE)
        self.assertNotIn(".bar {", pet.STYLE)  # CSS would override the gradient
        top = 10 * pet.STAGES[-1][0] ** 2
        # A hungrier pet has a dimmer bar, effects and all; one that was never fed sits in the middle
        glows = []
        for hours in (1, 10, 30, 100):
            svg = pet.render(dict(new_pet(), xp=top, last_fed=now - hours * 3600), now)
            glows.append(float(re.search(r'<g class="meter" opacity="([\d.]+)">', svg)[1]))
        self.assertEqual(glows, sorted(glows, reverse=True))
        self.assertEqual(len(set(glows)), 4)
        svg = pet.render(dict(new_pet(), xp=top), now)
        self.assertEqual(float(re.search(r'<g class="meter" opacity="([\d.]+)">', svg)[1]), 0.6)
        # Right after a level up the bar is nearly empty: no sparkles floating off it, everything still clipped
        svg = pet.render(dict(new_pet(), xp=top, last_fed=now), now)
        self.assertNotIn("✨", svg)
        self.assertRegex(svg, r'<clipPath id="fill"><rect x="128" y="76" width="0" ')
        for frac in (0, .1, .5, .99):
            lv = 10**3003
            xp = 10 * lv * lv + 10 * (2 * lv + 1) * int(frac * 100) // 100
            svg = pet.render(dict(new_pet(), xp=xp, last_fed=now), now)
            ET.fromstring(svg)
            for x in re.findall(r'class="move spark" x="(\d+)"', svg):
                self.assertTrue(128 <= int(x) <= 428 - 5, x)

    # One-call estimates of real accounts (last year's commits, top 100 repos' stars), December 2026, raw:
    # quick_counts scales the commits the way github-stats-extended's default card does
    TOP_ACCOUNTS = {
        "chuchoagaran": (18, 0, 0, 12, 0, 1), "wikiepeidia": (2050, 39, 24, 60, 19, 2),
        "ruanyf": (429, 14, 90, 0, 225728, 88215), "karpathy": (233, 79, 39, 0, 514656, 237673),
        "torvalds": (3903, 87, 10, 2, 271690, 334819), "yyx990803": (1323, 292, 475, 10, 16390, 111774),
        "antfu": (3194, 2199, 647, 587, 64466, 41008), "sindresorhus": (5586, 2581, 4718, 76, 1000193, 85806),
        "kentcdodds": (7800, 6261, 2118, 103, 49806, 35963),
    }

    @staticmethod
    def scaled(counts):
        return (pet.YEAR_COMMITS_SCALE * counts[0], *counts[1:])

    def owner_level(self, counts):
        units = sum(c * xp for c, xp in zip(counts, pet.ACTIVITY_XP))
        return pet.level(int(units * pet.multiplier(pa.rank_score(*self.scaled(counts)), counts)))

    def test_real_accounts_spread_across_the_realistic_stages(self):
        found = {login: (pet.cycle_of(self.owner_level(c)), pet.stage(self.owner_level(c))[1])
                 for login, c in self.TOP_ACCOUNTS.items()}
        expect = {"chuchoagaran": (1, "Copy-Paste Parrot"), "wikiepeidia": (1, "GitHub Rank B+"),
                  "ruanyf": (1, "Open Source Shark"), "karpathy": (1, "BeamNG.drive"),
                  "torvalds": (1, "Bee Swarm Simulator"), "yyx990803": (1, "سوريا"),
                  "antfu": (2, "Open Source Shark"), "sindresorhus": (2, "Polska"),
                  "kentcdodds": (2, "Dependency Kraken")}
        self.assertEqual(found, expect)
        # The busiest real account sits cleanly in Cycle 2 (10^12..10^36) without jumping straight to Cycle 3
        best = max(self.TOP_ACCOUNTS.values(), key=self.owner_level)
        top = self.scaled(best)
        xp = 10 * self.owner_level(best) ** 2 + 100 * int(10 * pet.multiplier(pa.rank_score(*top), best))
        self.assertEqual(pet.cycle_of(pet.level(xp)), 2)
        self.assertLess(pet.level(xp), 10**36)

    def test_icon_stages_show_their_icon(self):
        self.assertLessEqual(set(pet.ICONS), {name for _, _, name in pet.STAGES})
        for lv, emoji, name in pet.STAGES:
            with self.subTest(name=name):
                svg = pet.render(dict(new_pet(), xp=10 * lv * lv), 0)
                pictures = re.findall(r'<image class="pet"[^>]* href="data:image/(svg\+xml|png);base64,([^"]+)"/>', svg)
                source = pet.ICONS.get(name, "")
                self.assertEqual(len(pictures), bool(source) and not source.startswith("rank:"))
                self.assertEqual(f">{emoji}</text>" in svg, not source)
                for kind, data in pictures:
                    data = base64.b64decode(data, validate=True)
                    self.assertLess(len(data), 20_000)
                    if kind == "png":
                        self.assertTrue(data.startswith(b"\x89PNG"))
                        continue
                    root = ET.fromstring(data)  # and it loads nothing, which an <img> on GitHub would block
                    self.assertTrue(root.tag.endswith("svg") and root.get("viewBox"))
                    links = [value for e in root.iter() for key, value in e.attrib.items() if key.endswith("href")]
                    self.assertTrue(all(link.startswith("#") for link in links), links)

    def test_missing_icon_falls_back_to_the_emoji(self):
        with patch.dict(pet.ICONS, {"Claude Code": "deleted.svg", "Git": "devicon:gone"}):
            for lv, emoji in ((3_142_023, "👾"), (150, "🌿")):
                svg = pet.render(dict(new_pet(), xp=10 * lv * lv), 0)
                self.assertNotIn("<image", svg)
                self.assertIn(f">{emoji}</text>", svg)

    def test_every_readme_rank_is_a_pet(self):
        grades = {name: source[5:] for name, source in pet.ICONS.items() if source.startswith("rank:")}
        self.assertEqual(list(grades.values()), [*pa.RANK_THEMES, "S★"])  # in order, worst to best
        for i, (name, grade) in enumerate(grades.items()):
            lv = next(lv for lv, _, stage in pet.STAGES if stage == name)
            with self.subTest(grade=grade):
                svg = pet.render(dict(new_pet(), xp=10 * lv * lv), 0)
                ET.fromstring(svg)
                letter = grade.rstrip("★")
                self.assertIn(f'<text class="pet-grade {pet.grade_class(letter)}" x="68"', svg)
                self.assertIn(f'text-anchor="middle">{letter}</text>', svg)
                self.assertEqual(svg.count(' opacity=".2"/>'), max(0, 8 - i))  # the grades still above it
                self.assertEqual("★</text>" in svg, grade == "S★")
                self.assertNotIn('class="pet"', svg)

    def test_no_big_gaps_between_stages_people_can_reach(self):
        # Every single one of the 305 stages fits cleanly under the 1T Cycle span with <= 3x max step ratio
        reachable = [lv for lv, _, _ in pet.STAGES if lv < pet.CYCLE_SPAN]
        for low, high in zip(reachable[1:], reachable[2:]):
            self.assertLessEqual(high / low, 3.0, (low, high))
        self.assertEqual((len(reachable), len(pet.STAGES)), (305, 305))

    def test_stages_are_ordered_and_distinct(self):
        levels = [lv for lv, _, _ in pet.STAGES]
        self.assertEqual(levels, sorted(levels))
        self.assertEqual(len({emoji for _, emoji, _ in pet.STAGES}), len(pet.STAGES))
        self.assertEqual(len({name for _, _, name in pet.STAGES}), len(pet.STAGES))
        for lv, emoji, name in pet.STAGES:
            self.assertEqual(pet.stage(lv), (emoji, name))

    def test_stress_level_999_centillion_and_beyond(self):
        lv = 999 * 10**303
        cases = [
            (10 * lv * lv, "999 Centillion", "Omniscient Linter", "★5"),
            (10 * (10**3003) ** 2, "1 Millillion", "Samoa", "★8"),
            (10 * (5 * 10**3003) ** 2 + 7, "5 Millillion", "Samoa", "★8"),
            (10 * (10**33) ** 2, "1 Decillion", "Soomaaliya", "★2"),
        ]
        for xp, level_text, name, badge in cases:
            with self.subTest(level=level_text):
                state = dict(new_pet(), xp=xp, owner="wikiepeidia", rank="S", score=0.5)
                svg = pet.render(state, 0)
                root = ET.fromstring(svg)
                self.assertIn(f"{name} · level {level_text}", svg)
                self.assertIn(f">{badge}</text>", svg)
                self.assertIn(f"({badge}), level {level_text}", root.findtext("{http://www.w3.org/2000/svg}title"))
                bar = float(re.search(r'class="bar" x="128" y="76" width="([\d.]+)"', svg)[1])
                self.assertTrue(0 <= bar <= 300)
                self.assertIn(" XP to the next level<", svg)
                json.loads(json.dumps(state))  # thousands-of-digit XP still saves
        # An S-rank owner with absurd stats: the multiplier and XP stay exact integers and the card still draws
        state = new_pet()
        counts = (10**50, 10**40, 10**30, 10**20, 10**60, 10**12)
        gained = pet.grow(state, counts, 1e-200)
        units = sum(c * xp for c, xp in zip(counts, pet.ACTIVITY_XP))
        self.assertEqual(gained, int(units * pet.multiplier(1e-200, counts)))
        self.assertEqual(len(str(gained)), 1679)  # (10^202)^8 x ~10^61 x log10(~10^61) = ~10^1678.8
        self.assertEqual(json.loads(json.dumps(state))["xp"], state["xp"])
        ET.fromstring(pet.render(dict(state, owner="x", rank="S", score=1e-200), 0))

    def test_stress_random_owner_runs_never_lose_xp(self):
        rng = random.Random(2409)
        state, counts = new_pet(), [0] * 6
        last = 0
        for run in range(2000):
            counts = [max(0, c + rng.randint(-3, 20) * 10 ** rng.randint(0, 3)) for c in counts]
            score = rng.choice([100, 87.5, 62.5, 50, 25, 12.5, 1, 1e-9, rng.uniform(0.01, 100)])
            gained = pet.grow(state, counts, score)
            self.assertGreaterEqual(gained, 0)
            self.assertEqual(state["xp"], last + gained)
            last = state["xp"]
            self.assertEqual(state["seen"], [max(a, b) for a, b in zip(state["seen"], counts)])
        ET.fromstring(pet.render(dict(state, owner="x", rank="S", score=1e-9), 0))


class TestRandomXP(unittest.TestCase):
    """Base XP is rolled like math.random(lo, hi) in a simulator game."""

    def setUp(self):
        real = patch.object(pet, "roll", REAL_ROLL)
        real.start()
        self.addCleanup(real.stop)
        random.seed(423)

    def test_ranges_sit_on_the_old_fixed_xp_and_never_roll_zero(self):
        # The old fixed amounts, so the level pace stays about the same; nothing ever rolls 0
        self.assertEqual(pet.VISIT_XP, {"feed": 10, "play": 5})
        self.assertEqual(pet.ACTIVITY_XP, (1, 5, 3, 3, 10, 20))
        self.assertEqual(pet.ACTIVITY_ROLL[0], (1, 2))  # a commit
        for lo, hi in [*pet.VISIT_ROLL.values(), *pet.ACTIVITY_ROLL, pet.CODE_ROLL, pet.ACTION_RUN_ROLL,
                       pet.EXTRA_ACTIVITY_ROLL, *pet.EXTRA_ACTIVITY_ROLLS.values()]:
            self.assertTrue(1 <= lo < hi, (lo, hi))
        # Every single one of the 16 extra GitHub activity keys has an explicit effort-calibrated random XP range,
        # and painful ships (releases, packages, deployments) strictly out-earn cheap comments!
        self.assertEqual(set(pet.EXTRA_ACTIVITY_ROLLS), set(pet.EXTRA_KEYS))
        self.assertGreater(pet.EXTRA_ACTIVITY_ROLLS["releases"][0], pet.EXTRA_ACTIVITY_ROLLS["issue_comments"][1])
        self.assertGreater(pet.EXTRA_ACTIVITY_ROLLS["deployments"][0], pet.EXTRA_ACTIVITY_ROLLS["commit_comments"][1])
        self.assertGreater(pet.EXTRA_ACTIVITY_ROLLS["packages"][0], pet.EXTRA_ACTIVITY_ROLLS["discussion_comments"][1])
        # Per-type dict payout in grow_extras rolls each category's own range (with crits disabled for deterministic bounds)
        with patch.object(pet, "roll_crit", return_value=(None, 1)):
            day0 = 20_000 * 86400
            st_rel = dict(new_pet(), xp=10_000, owner="wikiepeidia", rank="B+", score=45.0, seen=[100, 5, 2, 1, 1, 1])
            st_cmt = dict(st_rel)
            rel_xp = pet.grow_extras(st_rel, {"releases": 1}, 45.0, now=day0)
            cmt_xp = pet.grow_extras(st_cmt, {"issue_comments": 1}, 45.0, now=day0)
            self.assertGreater(rel_xp, cmt_xp)

    def test_every_roll_stays_in_range_and_every_face_comes_up(self):
        for lo, hi in [*pet.VISIT_ROLL.values(), *pet.ACTIVITY_ROLL]:
            with self.subTest(range=(lo, hi)):
                rolls = [pet.roll(lo, hi) for _ in range(3000)]
                self.assertEqual(set(rolls), set(range(lo, hi + 1)))  # min, max and everything between
                self.assertAlmostEqual(sum(rolls) / len(rolls), (lo + hi) / 2, delta=(hi - lo) / 20)

    def test_many_units_roll_up_to_the_cap_then_pay_the_average(self):
        self.assertEqual(pet.roll(5, 15, 0), 0)
        for n in (1, 7, pet.ROLLS, pet.ROLLS + 1, 123_456, 10**30):
            with self.subTest(n=n):
                rolled, rest = min(n, pet.ROLLS), n - min(n, pet.ROLLS)
                got = pet.roll(1, 39, n)
                self.assertGreaterEqual(got, rolled * 1 + rest * 20)
                self.assertLessEqual(got, rolled * 39 + rest * 20)
                self.assertGreaterEqual(pet.roll(1, 2, n), n)  # every commit pays at least 1
        # A thousand dice land close to their average: a big first check isn't a lottery
        self.assertAlmostEqual(pet.roll(1, 39, 10**6) / 10**6, 20, delta=0.05)

    def test_code_rolls_one_to_three_xp_for_every_line(self):
        self.assertEqual(pet.CODE_ROLL, (1, 3))
        totals = []
        for _ in range(200):
            state = new_pet()
            reply = pet.apply(state, "alice", "code", 50, None, 990)
            totals.append(state["xp"])
            self.assertIn(f"| 🍝 You fed the pet 990 lines of code (1–3 XP a line) | {state['xp']:,} XP |", reply)
        self.assertTrue(all(990 <= xp <= 2970 for xp in totals))  # 1 to 3 for each line
        self.assertGreater(len(set(totals)), 20)  # each line rolls, so the total changes from visit to visit
        self.assertAlmostEqual(sum(totals) / len(totals) / 990, 2, delta=0.02)
        # With the same dice, one more line can only add, past the thousand dice too
        for code in (0, 999, pet.ROLLS, 8_000_000):
            random.seed(code)
            less = pet.roll(*pet.CODE_ROLL, code)
            random.seed(code)
            self.assertGreater(pet.roll(*pet.CODE_ROLL, code + 1), less)

    def test_visits_pay_a_roll_times_the_visitor_multiplier(self):
        state, total, luck = new_pet(), 0, set()
        for i in range(600):
            action = "feed" if i % 3 else "play"
            who = stats("S", 1) if i % 2 else None
            before = state["xp"]
            reply = pet.apply(state, f"user{i}", action, i, who)
            base = int(re.search(r"You (?:fed|played) .*? \| (\d+) XP \|", reply)[1])
            lo, hi = pet.VISIT_ROLL[action]
            self.assertTrue(lo <= base <= hi, reply)
            mult = pet.multiplier(1, (0,) * 6) if who else 1
            self.assertEqual(state["xp"] - before, int(base * mult))
            self.assertIn(f"+{pet.number(int(base * mult))} XP", reply)
            self.assertIn(f"({lo}–{hi} XP a {action})", reply)
            self.assertEqual("🎰 Max roll!" in reply, base == hi)
            self.assertEqual("🥲 Min roll." in reply, base == lo)
            luck.add(base - lo if base in (lo, hi) else None)
            total += int(base * mult)
        self.assertEqual(state["xp"], total)
        self.assertEqual((state["feeds"], state["plays"]), (400, 200))
        self.assertEqual(luck, {None, 0, 10, 8})  # min and max of both a feed and a play: the giggles do happen

    def test_two_identical_visits_can_pay_differently(self):
        gains = set()
        for _ in range(50):
            state = new_pet()
            pet.apply(state, "alice", "feed", 0)
            gains.add(state["xp"])
        self.assertGreater(len(gains), 5)
        self.assertTrue(gains <= set(range(5, 16)))

    def test_owner_activity_rolls_per_commit_pr_and_star(self):
        counts = (10, 3, 2, 4, 5, 1)
        lows = sum(c * lo for c, (lo, _) in zip(counts, pet.ACTIVITY_ROLL))
        highs = sum(c * hi for c, (_, hi) in zip(counts, pet.ACTIVITY_ROLL))
        results = set()
        for _ in range(200):
            state = new_pet()
            gained = pet.grow(state, counts, 100)  # rank C: ×1 for the rank
            mult = pet.stats_multiplier(counts)
            self.assertTrue(int(lows * mult) <= gained <= int(highs * mult), gained)
            self.assertEqual(state["seen"], list(counts))
            results.add(gained)
            self.assertEqual(pet.grow(state, counts, 100), 0)  # nothing new: no free rolls
        self.assertGreater(len(results), 20)
        # A single commit rolls 1 or 2: never 0
        state = new_pet()
        pet.grow(state, counts, 100)
        one_more = (11, 3, 2, 4, 5, 1)
        seen = {pet.grow(dict(state, seen=list(counts)), one_more, 100) for _ in range(200)}
        self.assertEqual(seen, {int(r * pet.stats_multiplier(one_more)) for r in (1, 2)})
        self.assertNotIn(0, seen)

    def test_seeded_runs_repeat_exactly(self):
        def run():
            random.seed(7)
            state = new_pet()
            pet.grow(state, (2454, 35, 21, 60, 17, 2), 3)
            for i in range(30):
                pet.apply(state, f"v{i}", "play" if i % 2 else "feed", i, stats("B", 30))
            return state["xp"]
        self.assertEqual(run(), run())


class TestLevelBonus(unittest.TestCase):
    """Higher levels and unlocked evolutions pay a compounding bonus: (1 + lv/1,000 + lv²/10^10) × 1.05^stage_index."""

    def setUp(self):
        real = patch.object(pet, "level_bonus", REAL_LEVEL_BONUS)
        real.start()
        self.addCleanup(real.stop)

    def test_bonus_hits_the_numbers_asked_for(self):
        # Evolution Mastery (×1.05^stage_index) compounds smoothly on top of the quadratic level curve
        for lv, text in ((0, "×1.000"), (1, "×1.051"), (429, "×6.485"), (430, "×6.489"), (1_000, "×12.163"),
                         (4_141, "×75.27"), (9_999, "×177.64"), (10**6, "×33,499.49"), (10**6 + 1, "×33,499.53"),
                         (10**9, "×93,502,505,383"), (10**9 + 1, "×93,502,505,570"), (10**12, "×276.4 Quintillion")):
            with self.subTest(lv=lv):
                self.assertEqual(pet.bonus_text(lv), text)
        self.assertEqual(pet.level_bonus(0), pet.BONUS_ONE)
        # Never shrinks as the level climbs, and stays an exact int even at astronomic levels
        levels = [0, 1, 2, 429, 430, 10**6, 10**9, 10**30, 10**3000]
        bonuses = [pet.level_bonus(lv) for lv in levels]
        self.assertEqual(bonuses, sorted(bonuses))
        self.assertTrue(all(type(b) is int for b in bonuses))
        self.assertTrue(pet.bonus_text(10**3000).startswith("×"))

    def test_every_level_up_shows_a_bigger_bonus(self):
        # Level N+1 must never show the same or smaller bonus as level N, including across every evolution boundary
        def shown(text):
            return float(text[1:].replace(",", ""))
        rng = random.Random(123)
        levels = list(range(0, 3000)) + [rng.randrange(10**rng.randint(3, 10)) for _ in range(3000)]
        levels += [s[0] + d for s in pet.STAGES if s[0] < 10**11 for d in (-2, -1, 0, 1) if s[0] + d >= 0]
        for lv in sorted(set(levels)):
            a, b = pet.bonus_text(lv), pet.bonus_text(lv + 1)
            if pet.level_bonus(lv + 1) >= 10**12 * pet.BONUS_ONE:
                continue  # named numbers, checked below
            with self.subTest(lv=lv):
                self.assertNotEqual(a, b)
                self.assertLess(shown(a), shown(b))
        # Past ×10^12 the card names the number, while the underlying exact integer still grows every level
        du = 123 * 10**39
        for lv in (10**11, du, du + 1, 10**100, 10**3000):
            with self.subTest(lv=lv):
                self.assertGreaterEqual(pet.level_bonus(lv + 1) - pet.level_bonus(lv), pet.BONUS_ONE // 1000)
        self.assertEqual(pet.bonus_text(du), "×4.2 Quinvigintillion")

    def test_visits_pay_the_bonus_of_the_level_before_the_visit(self):
        state = dict(new_pet(), xp=1_846_901)  # level 429 (One-Trick Platinum)
        reply = pet.apply(state, "alice", "feed", 0)  # rolls the average, 10, with no stats (×1)
        expected_gain = 10 * pet.level_bonus(429) // pet.BONUS_ONE
        self.assertEqual(state["xp"], 1_846_901 + expected_gain)
        self.assertIn(f"+{expected_gain} XP", reply)
        self.assertIn("| 🐾 Pet level 429 bonus | ×6.485 |", reply)
        # A rank-S visitor at level 1 billion: the roll × their multiplier × ~8.56 Billion
        state = dict(new_pet(), xp=10 * 10**18)
        pet.apply(state, "legend", "play", 0, stats("S", 1))
        self.assertEqual(state["xp"] - 10 * 10**18, int(5 * pet.multiplier(1)) * pet.level_bonus(10**9) // pet.BONUS_ONE)

    def test_owner_activity_pays_the_bonus_too(self):
        counts = (10, 0, 0, 0, 0, 0)
        low, high = new_pet(), dict(new_pet(), xp=10 * 10**12)  # level 0 and level a million
        a, b = pet.grow(low, counts, 100), pet.grow(high, counts, 100)
        self.assertEqual(b, a * pet.level_bonus(10**6) // pet.BONUS_ONE)
        self.assertEqual(pet.bonus_text(10**6), "×33,499.49")

    def test_card_shows_the_level_bonus_tile(self):
        svg = pet.render(dict(new_pet(), xp=1_846_901), 0)
        x = pet.TILES_X + 10 + 4 * (pet.TILE_W + pet.TILE_GAP)
        self.assertIn(f'<text class="key" x="{x}" y="{pet.TILES_Y + 17}">Level bonus<', svg)
        self.assertIn(f'<text class="value" x="{x}" y="{pet.TILES_Y + 37}">×6.485<', svg)

    def test_stress_the_bonus_never_breaks_growth(self):
        # Hundreds of visits and checks from level 0 upward: XP only rises, every gain is at least
        # the gain without the bonus, and the card keeps rendering
        rng = random.Random(7)
        state = new_pet()
        for i in range(400):
            before = state["xp"]
            lv = pet.level(before)
            who = rng.choice([None, stats("C", 90), stats("A", 8), stats("S", 0.5)])
            pet.apply(state, f"v{i}", rng.choice(["feed", "play"]), i, who)
            gained = state["xp"] - before
            self.assertGreaterEqual(gained, int(pet.VISIT_XP["play"] * (pet.multiplier(who[1], who[2]) if who else 1)))
            self.assertGreaterEqual(pet.level(state["xp"]), lv)
        svg = pet.render(state, 0)
        ET.fromstring(svg)
        self.assertIn("Level bonus", svg)


    def test_stress_giant_numbers_stay_inside_their_boxes(self):
        # 100 Quintillion, 10^99,384 and 10^1,000,000 XP, with every count as silly, and ten long-named visitors (dated & undated)
        dated_ts = pet.stamp_time("2026-10-25T12:00:00Z")
        crowd = [[f"a-very-long-visitor-name-{i}", ("feed", "play")[i % 2], dated_ts if i % 2 else 0, "S", 7 * 10 ** (i * 700)] for i in range(10)]
        cases = [(0, 0, ()), (69, 1, crowd[:1]), (1_846_901, 1, crowd[:2]), (10**20, 10**9, crowd),
                 (10**99384, 10**30, crowd), (10**10**6, 10**10**6, crowd)]
        px = {38: 18, 62: 15, 106: 12, pet.TILES_Y + 17: 11, pet.TILES_Y + 37: 16,
              pet.DECAY_Y + 19: 14, pet.LINES_Y + 19: 14, pet.LINES_Y + 35: 12}
        for xp, count, recent in cases:
            with self.subTest(xp=f"10^{len(str(xp)) - 1}"):
                svg = pet.render(dict(new_pet(), xp=xp, feeds=count, plays=count, owner="wikiepeidia", score=1e-9,
                                      seen=[count] * 6, lines=[count, count], recent=[list(r) for r in recent]), 0)
                ET.fromstring(svg)
                # Centred on the 26..110 left column and the title-to-progress block (y 24..110)
                x, y = (26 + 110) // 2, (24 + 110) // 2
                self.assertTrue(f'<text class="pet" x="{x}" y="{y}" text-anchor="middle" dominant-baseline="central">' in svg or
                                f'<image class="pet" x="{x - 34}" y="{y - 34}" width="68" height="68" ' in svg)
                tiles = [26 + 10 + i * (pet.TILE_W + pet.TILE_GAP) for i in range(5)]
                for attrs, inner in re.findall(r'<text class="(?!pet|move)([^>]*)>(.*?)</text>', svg):
                    x, y = (int(re.search(rf'{a}="(\d+)"', attrs)[1]) for a in "xy")
                    if "who" in attrs:  # visitor cell: the name starts at the tspan and stops before the XP
                        x = int(re.search(r'<tspan x="(\d+)"', inner)[1])
                        text, size = re.sub(r'.*<tspan x="\d+"[^>]*>(.*)</tspan>.*', r'\1', inner), 12
                        room = pet.BOARD_W - 29 - 4 - pet.GAVE_W - 10  # undated chips can use up to 110px
                    elif "gave" in attrs:  # the XP at the right end of a visitor's tile (104px dated, 136px undated)
                        text, size, room = re.sub("<[^>]+>", "", inner), 12, pet.GAVE_W + 32
                    elif "visit-day" in attrs:
                        text, size, room = re.sub("<[^>]+>", "", inner), 8.5, pet.DATE_W
                    elif "visit-year" in attrs:
                        text, size, room = re.sub("<[^>]+>", "", inner), 7.5, pet.DATE_W
                    elif "board-hint" in attrs:
                        text, size, room = re.sub("<[^>]+>", "", inner), 11, 160
                    elif "cycle-txt" in attrs:
                        text, size, room = re.sub("<[^>]+>", "", inner), 11, 102
                    else:
                        text, size = re.sub("<[^>]+>", "", inner), px.get(y, 13)
                        if y == pet.DECAY_Y + 19:
                            room = (pet.DECAY_WIDTH - 28) // 2  # label and status can each use half
                        elif y == pet.LINES_Y + 19:
                            room = 160 if 'text-anchor="end"' not in attrs else pet.DECAY_WIDTH - 20 - 170
                        elif y == pet.LINES_Y + 35:
                            room = 285 if 'text-anchor="end"' not in attrs else 270
                        else:
                            room = (x + pet.TILE_W - 20 if x in tiles else 614 if x in (26, 440) else 618) - x
                    text = text.replace("&#x27;", "'").replace("&amp;", "&")
                    fit = re.search(r'textLength="(\d+)"', attrs)
                    with self.subTest(text=text[:40]):
                        if fit:
                            self.assertLessEqual(int(fit[1]), room)
                        else:
                            self.assertIsNone(pa._fit_width(text, size, room))
                self.assertLess(len(re.sub('href="[^"]+"', '', svg)), 25_000)  # without the stage's icon (Recent + Top 10 boards)

    def test_stats_multiplier_survives_counts_past_decimal_range(self):
        # Decimal overflows at 10^1,000,000; past ~10^900 the log comes from the bit length instead
        for digits in (899, 905, 99_384, 10**6):
            with self.subTest(digits=digits):
                self.assertAlmostEqual(float(pet.stats_multiplier([10**digits] + [0] * 5)), digits, delta=1)


class TestPetDecay(unittest.TestCase):
    """Pet decay & boost: -0.1 XP multiplier per idle UTC day (×1.0 down to ×0.0), +0.1 per active UTC day (×1.1+ boost)."""

    DAY = 86400

    def test_idle_days_reduce_multiplier_by_one_tenth_per_day_down_to_zero(self):
        day0 = 20_000 * self.DAY + 12 * 3600
        state = new_pet()
        pet.apply(state, "alice", "feed", day0)
        self.assertEqual(pet.current_decay(state, day0), 0)
        self.assertEqual(pet.decay_text(0), "×1.0")
        # Next UTC day (day 1) is still in progress: no completed idle day yet
        self.assertEqual(pet.current_decay(state, day0 + self.DAY), 0)
        # AFK 1 full day (day 1 missed) -> on day 2 multiplier is ×0.9
        self.assertEqual(pet.current_decay(state, day0 + 2 * self.DAY), 1)
        self.assertEqual(pet.decay_text(1), "×0.9")
        # AFK 3 full days -> on day 4 multiplier is ×0.7
        self.assertEqual(pet.current_decay(state, day0 + 4 * self.DAY), 3)
        self.assertEqual(pet.decay_text(3), "×0.7")
        # AFK 10+ full days -> capped at ×0.0 (dormant), never negative
        self.assertEqual(pet.current_decay(state, day0 + 11 * self.DAY), 10)
        self.assertEqual(pet.current_decay(state, day0 + 500 * self.DAY), 10)
        self.assertEqual(pet.decay_text(10), "×0.0")

    def test_consecutive_pet_streak_accelerates_and_afk_drops_gently(self):
        start = 20_000 * self.DAY + 3600
        # Scenario A: Day 0 baseline -> Day 1 Boost (×1.21) -> Day 2 2d Pet Streak (×1.95) -> Day 3 AFK drops gently to ×1.77 Boost!
        state = new_pet()
        counts = [100, 5, 5, 5, 5, 1]
        pet.grow(state, counts, 50, now=start)
        self.assertEqual((pet.current_decay(state, start), pet.current_streak(state, start)), (0, 0))
        counts[0] += 1
        pet.grow(state, counts, 50, now=start + self.DAY)
        self.assertEqual((state["decay"], state["streak"]), (-2, 1))
        self.assertEqual(pet.decay_text(state["decay"]), "×1.21")
        counts[0] += 1
        pet.grow(state, counts, 50, now=start + 2 * self.DAY)
        self.assertEqual((state["decay"], state["streak"]), (-7, 2))
        self.assertEqual(pet.decay_text(state["decay"]), "×1.95")
        # Still alive next day (Day 3 in progress, 0 completed idle days)
        self.assertEqual(pet.current_streak(state, start + 3 * self.DAY), 2)
        # Forgot Day 3 -> on Day 4 (1 full idle day): streak resets to 0, multiplier drops gently -1 power to ×1.77!
        self.assertEqual(pet.current_decay(state, start + 4 * self.DAY), -6)
        self.assertEqual(pet.decay_text(-6), "×1.77")
        self.assertEqual(pet.current_streak(state, start + 4 * self.DAY), 0)

        # Scenario B: Day 1 (×1.21 Boost) -> Day 2 AFK (×1.10) -> Day 3 back (×1.33 Boost) -> Day 4 2d Pet Streak (×2.14)!
        st_b = new_pet()
        cb = [100, 5, 5, 5, 5, 1]
        pet.grow(st_b, cb, 50, now=start)
        cb[0] += 1
        pet.grow(st_b, cb, 50, now=start + self.DAY)  # Day 1 -> ×1.21, streak=1
        self.assertEqual((st_b["decay"], st_b["streak"]), (-2, 1))
        # Day 2 AFK: checked on Day 3 before activity -> ×1.10, streak=0
        self.assertEqual(pet.current_decay(st_b, start + 3 * self.DAY), -1)
        self.assertEqual(pet.decay_text(-1), "×1.10")
        self.assertEqual(pet.current_streak(st_b, start + 3 * self.DAY), 0)
        cb[0] += 1
        pet.grow(st_b, cb, 50, now=start + 3 * self.DAY)  # Day 3 back -> ×1.33, streak=1 (Boost)
        self.assertEqual((st_b["decay"], st_b["streak"]), (-3, 1))
        self.assertEqual(pet.decay_text(st_b["decay"]), "×1.33")
        cb[0] += 1
        pet.grow(st_b, cb, 50, now=start + 4 * self.DAY)  # Day 4 consecutive -> ×2.14, streak=2 (2d Pet Streak!)
        self.assertEqual((st_b["decay"], st_b["streak"]), (-8, 2))
        self.assertEqual(pet.decay_text(st_b["decay"]), "×2.14")

        # 14 consecutive active days -> 14d Pet Streak (×593), then long AFK crosses smoothly through ×1.0 into ×0.0 Dormant!
        st_c = new_pet()
        cc = [100, 5, 5, 5, 5, 1]
        pet.grow(st_c, cc, 50, now=start)
        for day in range(1, 15):
            cc[0] += 1
            now = start + day * self.DAY
            self.assertGreater(pet.grow(st_c, cc, 50, now=now), 0)
        self.assertEqual((st_c["decay"], st_c["streak"]), (-67, 14))
        self.assertEqual(pet.decay_text(st_c["decay"]), "×593")
        self.assertEqual(pet.current_decay(st_c, start + 82 * self.DAY), 0)    # 67 idle days -> ×1.0
        self.assertEqual(pet.current_streak(st_c, start + 82 * self.DAY), 0)
        self.assertEqual(pet.current_decay(st_c, start + 83 * self.DAY), 1)    # 68 idle days -> ×0.9
        self.assertEqual(pet.current_decay(st_c, start + 92 * self.DAY), 10)   # 77 idle days -> ×0.0 Dormant!
        self.assertEqual(pet.decay_text(10), "×0.0")

        # Devin Review regression: legacy boosted pet.json without a 'streak' key seeds streak=1 on hydrate,
        # so next-day activity earns +5 (2d Pet Streak) while a missed day still resets streak to 0 and gives +2.
        legacy = {"xp": 10_000, "decay": -4, "active_day": start // self.DAY}
        next_day = pet.hydrate_state(legacy)
        self.assertEqual(next_day["streak"], 1)
        pet.record_activity(next_day, start + self.DAY)
        self.assertEqual((next_day["decay"], next_day["streak"]), (-9, 2))  # ×2.36 2d Pet Streak!
        missed_day = pet.hydrate_state(legacy)
        pet.record_activity(missed_day, start + 2 * self.DAY)
        self.assertEqual((missed_day["decay"], missed_day["streak"]), (-5, 1))  # 1 idle day -> -3, then +2 Boost -> -5!

    def test_boost_milestone_colours_replies_and_wcag_contrast(self):
        day0 = 20_000 * self.DAY
        who = stats("B+", 50.0, (2000, 30, 20, 40, 15, 2))
        state = dict(new_pet(), xp=1_846_901, owner="wikiepeidia", rank="B+", score=47.12,
                     seen=[2635, 64, 29, 60, 21, 2], decay=0, streak=0, active_day=day0 // self.DAY)
        # Active on day 1 activates 1-day Boost: pays ×1.0 today, moves to ×1.21 (streak 1)
        r1 = pet.apply(state, "alice", "feed", day0 + self.DAY, who)
        self.assertIn("×1.21", r1)
        self.assertEqual((state["decay"], state["streak"]), (-2, 1))
        # Second visit on day 1 pays ×1.21 and notes already boosted today
        before_xp = state["xp"]
        r2 = pet.apply(state, "bob", "feed", day0 + self.DAY + 3600, who)
        self.assertEqual(state["xp"] - before_xp, pet.gain(10, pet.multiplier(who[1], who[2]), pet.level(before_xp), -2))
        self.assertIn("already boosted today", r2)
        self.assertEqual((state["decay"], state["streak"]), (-2, 1))
        # Active on day 2 pays ×1.21 and ignites 2d Pet Streak at ×1.95!
        r3 = pet.apply(state, "carol", "feed", day0 + 2 * self.DAY, who)
        self.assertIn("2d Pet Streak", r3)
        self.assertIn("×1.95", r3)
        self.assertEqual((state["decay"], state["streak"]), (-7, 2))

        # 1-day Boost (streak < 2) shows crisp blue 'Pet boost' with 'Boost' label; 2d+ shows special '🔥 Pet streak' tiers!
        for power, streak, heading, tone, status, expect_fx in (
            (2, 1, "Pet boost", "boost-1", "×1.21 · Boost", ()),
            (6, 0, "Pet boost", "boost-1", "×1.77 · Boost", ()),
            (7, 2, "🔥 Pet streak", "streak-1", "×1.95 · 2d Pet Streak", ("boost-grad", 'class="gloss"')),
            (22, 5, "🔥 Pet streak", "streak-2", "×8.14 · 5d Pet Streak", ("boost-grad", 'class="gloss"')),
            (47, 10, "🔥 Pet streak", "streak-3", "×88.20 · 10d Pet Streak", ("boost-grad", "boost-shine")),
            (147, 30, "🔥 Pet streak", "streak-4", "×1.2 Million · 30d Pet Streak", ("boost-grad", "boost-shine")),
            (342, 69, "🔥 Pet streak", "streak-5", "×143.3 Trillion · 69d Pet Streak", ("boost-grad", "boost-shine", "boost-glow")),
            (497, 100, "🔥 Pet streak", "streak-6", "×373.4 Quintillion · 100d Pet Streak", ("boost-grad", "boost-shine", "boost-glow")),
            (1822, 365, "🔥 Pet streak", "streak-7", "×2.6 Quattuorvigintillion · 365d Pet Streak", ("boost-grad", "boost-shine", "boost-glow")),
            (4997, 1_000, "🔥 Pet streak", "streak-8", "×690.6 Septensexagintillion · 1,000d Pet Streak", ("boost-rain", "move rain")),
            (5 * 10**6, 1_000_000, "🔥 Pet streak", "streak-9", "· 1 Million-d Pet Streak", ("boost-rain", "boost-glow", "move pulse")),
            (5 * 10**14, 10**14, "🔥 Pet streak", "streak-9", "· 100 Trillion-d Pet Streak", ("boost-rain", "move pulse")),
            (5 * 999 * 10**304, 999 * 10**304, "🔥 Pet streak", "streak-9", "· 10 Uncentillion-d Pet Streak", ("boost-rain", "move pulse")),
            (5 * 999 * 10**3004, 999 * 10**3004, "🔥 Pet streak", "streak-9", "· 10 Millimillion-d Pet Streak", ("boost-rain", "move pulse")),
        ):
            with self.subTest(power=power, streak=streak):
                svg = pet.render(dict(state, decay=-power, streak=streak, active_day=day0 // self.DAY), day0)
                ET.fromstring(svg)
                self.assertIn(heading, svg)
                self.assertNotIn("% boost", svg)
                self.assertNotIn("1w Streak", svg)
                self.assertIn(f'class="decay-fill {tone}"', svg)
                self.assertIn(status, svg)
                for marker in expect_fx:
                    self.assertIn(marker, svg)
                # Every boost/streak stage renders a full-width bar
                els = list(map(ET.fromstring, pet.decay_meter(-power, streak)))
                track = next(el for el in els if el.get("class") == "track")
                fill = next(el for el in els if el.get("class") == f"decay-fill {tone}")
                self.assertEqual(fill.get("width"), track.get("width"))

    def test_infinite_trillion_and_millillion_day_streak_scales_xp_and_serializes(self):
        day0 = 20_000 * self.DAY
        who = stats("B+", 50.0, (2000, 30, 20, 40, 15, 2))
        for streak_days in (100, 1_000, 10**14, 999 * 10**304, 999 * 10**3004):
            power = 5 * streak_days
            expected_label = pet.decay_text(-power)
            with self.subTest(streak_days=streak_days):
                state = dict(new_pet(), xp=1_846_901, owner="wikiepeidia", rank="B+", score=47.12,
                             seen=[2635, 64, 29, 60, 21, 2], decay=-power, streak=streak_days, active_day=day0 // self.DAY)
                self.assertEqual(pet.decay_text(pet.current_decay(state, day0)), expected_label)
                self.assertEqual(pet.current_streak(state, day0), streak_days)
                board = pet.board("B+", 47.12, state["seen"], state["xp"], decay_pct=-power)
                self.assertEqual(board["decay"], expected_label)
                xp_before = state["xp"]
                reply = pet.apply(state, "alice", "feed", day0 + self.DAY, who)
                self.assertGreater(state["xp"], xp_before)
                self.assertEqual(state["decay"], -(power + pet.STREAK_STEP))
                self.assertEqual(state["streak"], streak_days + 1)
                self.assertIn(expected_label, reply)
                # Round-trip JSON + SVG stays valid even for 100 Trillion & Millillion-day Pet Streaks
                reloaded = json.loads(json.dumps(state))
                self.assertEqual(reloaded["streak"], streak_days + 1)
                ET.fromstring(pet.render(reloaded, day0 + self.DAY))

    def test_pre_midnight_commit_and_post_midnight_visit_credit_both_days(self):
        # CodeRabbit finding: owner commits at 23:55 UTC (day 1), visitor feeds at 00:05 UTC (day 2),
        # and the workflow runs at 01:00 UTC (day 2). Both UTC days must be credited in order.
        day0 = 20_000 * self.DAY
        saved = dict(new_pet(), xp=50_000, owner="wikiepeidia", rank="B+", score=47.12,
                     checked=time.strftime(pet.STAMP, time.gmtime(day0 + self.DAY + 22 * 3600)),
                     seen=[100, 5, 5, 5, 5, 1], decay=5, active_day=day0 // self.DAY)
        day1_iso = time.strftime("%Y-%m-%d", time.gmtime(day0 + self.DAY))
        run_now = day0 + 2 * self.DAY + 3600  # 01:00Z on day 2
        visit_iso = time.strftime(pet.STAMP, time.gmtime(day0 + 2 * self.DAY + 300))  # 00:05Z on day 2
        issues = [{"number": 9, "title": "pet: feed", "author": {"login": "alice"}, "createdAt": visit_iso}]
        gql = {"contributionsCollection": {
            "contributionCalendar": {"weeks": [{"contributionDays": [{"date": day1_iso, "contributionCount": 1}]}]},
            "pullRequestReviewContributions": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []},
        }}
        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                Path("pet-issues.json").write_text(json.dumps(issues), encoding="utf8")
                with patch.object(pet.subprocess, "run") as run, patch.object(pa, "graphql_user", return_value=gql):
                    run.return_value.returncode, run.return_value.stdout = 0, json.dumps(saved).encode()
                    pet.main(stats=lambda login, full=True: ("B+", 47.12, [101, 5, 5, 5, 5, 1], "full"), now=run_now)
                out = json.loads(Path("images/pet.json").read_text(encoding="utf8"))
            finally:
                os.chdir(cwd)
        # Started at decay=5 on day 0 -> day 1 commit recovered 5->4 -> day 2 visit recovered 4->3 (two recoveries!)
        self.assertEqual(out["decay"], 3)
        self.assertEqual(out["active_day"], day0 // self.DAY + 2)

    def test_three_idle_days_scale_xp_to_70_percent_and_take_three_active_days_to_recover(self):
        day0 = 20_000 * self.DAY
        state = new_pet()
        who = stats("B+", 50.0, (2000, 30, 20, 40, 15, 2))
        mult = pet.multiplier(who[1], who[2])
        pet.apply(state, "owner", "feed", day0, who)
        # AFK 3 full days (days 1..3 missed): on day 4 decay is 3 steps (×0.7)
        day4 = day0 + 4 * self.DAY
        before_xp = state["xp"]
        reply = pet.apply(state, "helper", "feed", day4, who)
        self.assertEqual(state["xp"] - before_xp, pet.gain(10, mult, pet.level(before_xp), 3))
        self.assertIn("×0.7", reply)
        self.assertIn("×0.8", reply)
        self.assertEqual(pet.current_decay(state, day4), 2)
        # Spamming more visits on the same UTC day pays ×0.8 but does NOT recover a second +0.1
        before_xp2 = state["xp"]
        reply2 = pet.apply(state, "helper2", "play", day4 + 3600, who)
        self.assertEqual(state["xp"] - before_xp2, pet.gain(5, mult, pet.level(before_xp2), 2))
        self.assertEqual(pet.current_decay(state, day4 + 3600), 2)
        self.assertIn("already recovered +0.1 today", reply2)
        # Recovering the remaining 0.2 requires 2 more distinct active UTC days (3 active days total)
        for step in range(1, 3):
            now = day4 + step * self.DAY
            expected_before = 2 - (step - 1)
            self.assertEqual(pet.current_decay(state, now), expected_before)
            pet.apply(state, f"friend{step}", "feed", now, who)
            self.assertEqual(pet.current_decay(state, now), expected_before - 1)
        self.assertEqual(pet.current_decay(state, day4 + 2 * self.DAY), 0)

    def test_partial_recovery_then_afk_again_accumulates_accurately(self):
        day0 = 20_000 * self.DAY
        state = new_pet()
        pet.apply(state, "a", "feed", day0)
        # AFK 5 days -> ×0.5; active 2 days -> ×0.7 (decay=3)
        pet.apply(state, "a", "feed", day0 + 6 * self.DAY)
        pet.apply(state, "a", "feed", day0 + 7 * self.DAY)
        self.assertEqual(pet.current_decay(state, day0 + 7 * self.DAY), 3)
        # AFK 3 full days (days 8, 9, 10 missed) -> on day 11 decay is 3 + 3 = 6 (×0.4)
        self.assertEqual(pet.current_decay(state, day0 + 11 * self.DAY), 6)

    def test_ten_idle_days_pays_zero_xp_and_reopens_the_pet(self):
        day0 = 20_000 * self.DAY
        state = new_pet()
        who = stats("S", 1.0, (5000, 100, 50, 100, 500, 100))
        pet.apply(state, "legend", "feed", day0, who)
        xp_before = state["xp"]
        lv_before = pet.level(xp_before)
        day11 = day0 + 11 * self.DAY
        self.assertEqual(pet.current_decay(state, day11), 10)
        # Invalid command must NOT reopen the dormant pet
        pet.apply(state, "troll", "dance", day11, who)
        self.assertEqual(pet.current_decay(state, day11), 10)
        # First real visit pays strictly 0 XP (never loses XP/levels) and reopens at ×0.1
        reply = pet.apply(state, "rescuer", "feed", day11, who)
        self.assertEqual(state["xp"], xp_before)
        self.assertEqual(pet.level(state["xp"]), lv_before)
        self.assertEqual(state["feeds"], 2)
        self.assertEqual(pet.current_decay(state, day11), 9)
        self.assertIn("+0 XP", reply)
        self.assertIn("reopened", reply.lower())
        self.assertIn("×0.1", reply)
        # A second visit later that same day gets ×0.1 XP (reopened!) and doesn't double-recover
        reply2 = pet.apply(state, "visitor2", "feed", day11 + 7200, who)
        self.assertGreater(state["xp"], xp_before)
        self.assertEqual(pet.current_decay(state, day11 + 7200), 9)
        self.assertIn("×0.1", reply2)

    def test_owner_commit_also_reopens_dormant_pet_with_zero_xp(self):
        day0 = 20_000 * self.DAY
        state = new_pet()
        counts = [100, 5, 5, 5, 5, 1]
        pet.grow(state, counts, 50, now=day0)
        xp_before = state["xp"]
        day15 = day0 + 15 * self.DAY
        # No new owner activity -> stays dormant
        self.assertEqual(pet.grow(state, counts, 50, now=day15), 0)
        self.assertEqual(pet.current_decay(state, day15), 10)
        # One new commit -> pays 0 XP at ×0.0, reopens pet to ×0.1
        counts[0] += 1
        self.assertEqual(pet.grow(state, counts, 50, now=day15), 0)
        self.assertEqual(state["xp"], xp_before)
        self.assertEqual(pet.current_decay(state, day15), 9)
        # Next day commit -> earns ×0.1 XP and recovers to ×0.2
        counts[0] += 1
        gained = pet.grow(state, counts, 50, now=day15 + self.DAY)
        self.assertGreater(gained, 0)
        self.assertEqual(pet.current_decay(state, day15 + self.DAY), 8)

    def test_board_includes_decay_and_scales_xp_ranges(self):
        counts = (2635, 64, 29, 60, 21, 2)
        full = pet.board("B+", 47.12, counts, 2_331_802, decay_pct=0)
        decayed = pet.board("B+", 47.12, counts, 2_331_802, decay_pct=3)
        dormant = pet.board("B+", 47.12, counts, 2_331_802, decay_pct=10)
        self.assertEqual(full["decay"], "×1.0")
        self.assertEqual(decayed["decay"], "×0.7")
        self.assertEqual(dormant["decay"], "×0.0")
        self.assertEqual(dormant["feed"], "+0 to +0 XP")
        self.assertEqual(dormant["play"], "+0 to +0 XP")
        self.assertEqual(full["multiplier"], decayed["multiplier"])
        low_full = int(re.sub(r"\D", "", full["feed"].split(" to ")[0]))
        low_dec = int(re.sub(r"\D", "", decayed["feed"].split(" to ")[0]))
        self.assertLess(low_dec, low_full)

    def test_main_migrates_legacy_state_smoothly_and_is_idempotent_across_idle_runs(self):
        day0 = 20_000 * self.DAY
        legacy = {"xp": 2_331_802, "feeds": 1, "plays": 1, "last_fed": day0,
                  "recent": [["wikiepeidia", "feed", day0, "B+"]], "owner": "wikiepeidia",
                  "rank": "B+", "score": 47.12, "checked": "2026-12-17T09:15:26Z",
                  "seen": [2635, 64, 29, 60, 21, 2], "answered": []}
        same_stats = lambda login, full=True: ("B+", 47.12, [2635, 64, 29, 60, 21, 2], "full")  # noqa: E731
        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                with patch.object(pet.subprocess, "run") as run:
                    run.return_value.returncode, run.return_value.stdout = 0, json.dumps(legacy).encode()
                    pet.main(stats=same_stats, since=lambda *a: 0, now=day0)
                    migrated = json.loads(Path("images/pet.json").read_text(encoding="utf8"))
                    self.assertEqual(migrated["decay"], 0)
                    self.assertEqual(migrated["active_day"], day0 // self.DAY)
                    self.assertEqual(migrated["board"]["decay"], "×1.0")
                    # Jump 4 days ahead (3 completed idle days) with no activity, run twice -> both show ×0.7, never double-decay
                    run.return_value.stdout = json.dumps(migrated).encode()
                    pet.main(stats=same_stats, since=lambda *a: 0, now=day0 + 4 * self.DAY)
                    idle1 = json.loads(Path("images/pet.json").read_text(encoding="utf8"))
                    svg1 = Path("images/pet.svg").read_text(encoding="utf8")
                    run.return_value.stdout = json.dumps(idle1).encode()
                    pet.main(stats=same_stats, since=lambda *a: 0, now=day0 + 4 * self.DAY + 6 * 3600)
                    idle2 = json.loads(Path("images/pet.json").read_text(encoding="utf8"))
            finally:
                os.chdir(cwd)
        self.assertEqual(idle1["board"]["decay"], "×0.7")
        self.assertEqual(idle2["board"]["decay"], "×0.7")
        self.assertIn("×0,7 · 3 days to ×1,0", svg1)

    def test_decay_meter_spans_the_tiles_at_every_step(self):
        for decay in range(pet.DECAY_MAX + 1):
            strip, label, status, track, fill = map(ET.fromstring, pet.decay_meter(decay))
            left, width = int(track.get("x")), int(track.get("width"))
            self.assertEqual(left, pet.TILES_X + 10)
            self.assertEqual(left + width, pet.TILES_X + 5 * pet.TILE_W + 4 * pet.TILE_GAP - 10)
            self.assertEqual(label.get("x"), track.get("x"))
            self.assertEqual(status.get("text-anchor"), "end")
            self.assertEqual(int(status.get("x")), left + width)
            self.assertEqual(label.get("y"), status.get("y"))
            self.assertGreaterEqual(int(track.get("y")) - int(label.get("y")), 8)
            self.assertLess(int(track.get("y")) + int(track.get("height")), float(strip.get("y")) + int(strip.get("height")))
            for attr in ("x", "y", "height"):
                self.assertEqual(fill.get(attr), track.get(attr))
            self.assertAlmostEqual(int(fill.get("width")), width * (pet.DECAY_MAX - decay) / pet.DECAY_MAX, delta=0.5)

    def test_decay_meter_renders_all_states_and_passes_wcag_contrast(self):
        import colorsys
        day0 = 20_000 * self.DAY
        cases = [
            (0, "decay-0", "×1.0 · Full XP"),
            (1, "decay-1", "×0.9 · 1 day to ×1.0"),
            (3, "decay-3", "×0.7 · 3 days to ×1.0"),
            (5, "decay-5", "×0.5 · 5 days to ×1.0"),
            (8, "decay-8", "×0.2 · 8 days to ×1.0"),
            (10, "decay-10", "×0.0 · Dormant (feed to reopen)"),
        ]
        for idle_days, tone, text in cases:
            with self.subTest(idle_days=idle_days):
                state = dict(new_pet(), xp=1_846_901, owner="wikiepeidia", rank="B+", score=47.12,
                             seen=[2635, 64, 29, 60, 21, 2], decay=0, active_day=day0 // self.DAY)
                now = day0 + (idle_days + 1 if idle_days else 0) * self.DAY
                svg = pet.render(state, now)
                ET.fromstring(svg)
                self.assertIn("Pet decay", svg)
                self.assertIn(f'class="decay-fill {tone}"', svg)
                self.assertIn(text, svg)

        def contrast(a, b):
            def lum(c):
                rgb = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
                rgb = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in rgb]
                return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]
            hi, lo = sorted((lum(a), lum(b)), reverse=True)
            return (hi + 0.05) / (lo + 0.05)

        def red_distance(hex_color):
            # Hue distance from pure red (0 deg) wrapped around 360: green (~130) -> amber (~35) -> red (~0).
            h = colorsys.rgb_to_hsv(*(int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)))[0] * 360
            return h if h <= 180 else h - 360

        light_css, dark_css = pet.STYLE.split("@media (prefers-color-scheme: dark)")
        decay_classes = [f"decay-{i}" for i in range(pet.DECAY_MAX + 1)]
        streak_classes = [cls for _, cls, _ in pet.STREAK_TIERS]
        for cls in (*decay_classes, "boost-1", *streak_classes):
            light_fg = re.search(rf"\.{cls} \{{ fill: (#[0-9a-f]{{6}}) \}}", light_css)[1]
            dark_fg = re.search(rf"\.{cls} \{{ fill: (#[0-9a-f]{{6}}) \}}", dark_css)[1]
            self.assertGreaterEqual(contrast(light_fg, "#f6f8fa"), 4.5, cls)
            self.assertGreaterEqual(contrast(dark_fg, "#161b22"), 4.5, cls)
        # Decay hues march smoothly from green (0) toward pure red (10) in both light and dark mode
        for mode, css in (("light", light_css), ("dark", dark_css)):
            hues = [red_distance(re.search(rf"\.{cls} \{{ fill: (#[0-9a-f]{{6}}) \}}", css)[1]) for cls in decay_classes]
            self.assertEqual(hues, sorted(hues, reverse=True), f"{mode} decay hues must step smoothly toward red: {hues}")

    def test_same_day_late_commit_does_not_falsely_credit_next_utc_day(self):
        day10 = 20_000
        day11 = day10 + 1
        checked = time.strftime(pet.STAMP, time.gmtime(day10 * self.DAY + 21 * 3600))
        run_now = day11 * self.DAY + 300
        cal10 = time.strftime("%Y-%m-%d", time.gmtime(day10 * self.DAY))
        cal11 = time.strftime("%Y-%m-%d", time.gmtime(day11 * self.DAY))
        seed = {
            "xp": 1000, "feeds": 1, "plays": 0, "last_fed": day10 * self.DAY, "recent": [],
            "owner": "wikiepeidia", "rank": "B", "score": 50.0,
            "seen": [10, 0, 0, 0, 0, 0], "checked": checked,
            "decay": 0, "active_day": day10, "answered": [],
        }
        gql_response = {
            "contributionsCollection": {
                "contributionCalendar": {"weeks": [{"contributionDays": [
                    {"date": cal10, "contributionCount": 2},
                    {"date": cal11, "contributionCount": 0},
                ]}]},
                "pullRequestReviewContributions": {
                    "pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": [],
                },
            }
        }
        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                with patch.object(pet.subprocess, "run") as run, \
                     patch.object(pet.pa, "graphql_user", return_value=gql_response):
                    run.return_value.returncode, run.return_value.stdout = 0, json.dumps(seed).encode()
                    pet.main(stats=lambda login, full=True: ("B", 50.0, [11, 0, 0, 0, 0, 0], "full"), now=run_now)
                    saved = json.loads(Path("images/pet.json").read_text(encoding="utf8"))
            finally:
                os.chdir(cwd)
        self.assertGreater(saved["xp"], seed["xp"])
        self.assertEqual(saved["decay"], 0)
        self.assertEqual(saved["active_day"], day10)


class TestPetCodeLines(unittest.TestCase):
    """Code lines bonus: 1 + ((added + removed) / 1,000,000)^1.5 across all push-accessible repos and branches."""

    DAY = 86400

    def test_lines_bonus_formula_formatting_and_xp_scaling(self):
        cases = [
            ([0, 0], "×1.00"),
            ([50_000, 0], "×1.01"),
            ([100_000, 0], "×1.03"),
            ([500_000, 500_000], "×2.00"),
            ([6_520_490, 2_179_800], "×26.66"),
            ([6_541_174, 2_182_221], "×26.76"),
            ([6_786_379, 0], "×18.68"),
            ([8_000_000, 7_000_000], "×59.09"),
            ([10_000_000, 9_000_000], "×83.82"),
            ([100_000_000, 0], "×1,001"),
            ([10**9, 0], "×31,624"),
            ([10**15, 0], "×31.6 Trillion"),
            ([999 * 10**3009, 0], "×998.5 Milliunquingentillion"),
        ]
        for lines, expected in cases:
            with self.subTest(lines=lines):
                self.assertEqual(pet.lines_bonus_text(lines), expected)
        # XP scales with super-linear lines_bonus_num, while dormant (×0.0) STILL pays strictly 0 XP
        counts = (2647, 70, 30, 64, 21, 2)
        mult = pet.multiplier(46.18, counts)
        expected_ratio = pet.lines_bonus_num([6_520_490, 2_179_800]) / pet.LINES_ONE
        base_gain = pet.gain(10, mult, 500, decay_pct=-2, lines=[0, 0])
        big_gain = pet.gain(10, mult, 500, decay_pct=-2, lines=[6_520_490, 2_179_800])
        self.assertAlmostEqual(big_gain / base_gain, expected_ratio, delta=0.005)
        self.assertEqual(pet.gain(10, mult, 500, decay_pct=pet.DECAY_MAX, lines=[10**18, 10**18]), 0)
        # apply() scales XP and mentions code lines in the reply
        day0 = 20_000 * self.DAY
        who = stats("B+", 46.18, counts)
        s0 = dict(new_pet(), xp=2_500_000, lines=[0, 0])
        s1 = dict(new_pet(), xp=2_500_000, lines=[6_520_490, 2_179_800])
        r0 = pet.apply(s0, "alice", "feed", day0, who)
        r1 = pet.apply(s1, "alice", "feed", day0, who)
        self.assertNotIn("Code lines", r0)
        self.assertIn("| 📝 Code lines (8.7 Million changed) | ×26.66 |", r1)
        self.assertAlmostEqual((s1["xp"] - 2_500_000) / (s0["xp"] - 2_500_000), expected_ratio, delta=0.005)
        # board() exposes lines_bonus and scales feed/play ranges
        b0 = pet.board("B+", 46.18, counts, 2_500_000, decay_pct=-2, lines=[0, 0])
        b1 = pet.board("B+", 46.18, counts, 2_500_000, decay_pct=-2, lines=[6_520_490, 2_179_800])
        self.assertEqual(b0["lines_bonus"], "×1.00")
        self.assertEqual(b1["lines_bonus"], "×26.66")
        self.assertEqual(b0["multiplier"], b1["multiplier"])
        low0 = int(re.sub(r"\D", "", b0["feed"].split(" to ")[0]))
        low1 = int(re.sub(r"\D", "", b1["feed"].split(" to ")[0]))
        self.assertAlmostEqual(low1 / low0, expected_ratio, delta=0.005)

    def test_lines_meter_geometry_diff_bar_and_wcag_contrast(self):
        track = pet.DECAY_WIDTH - 20
        for lines, expected_add_w, expected_del_w, expected_ratio, expected_total in (
            ([0, 0], None, None, "lines-r0", "Total lines modified: 0 lines"),
            ([1, 0], track, 0, "lines-r5", "Total lines modified: 1 line"),
            ([900, 100], round(track * 0.9), track - round(track * 0.9), "lines-r5", "Total lines modified: 1,000 lines"),
            ([6_541_297, 2_182_243], round(track * 6_541_297 / 8_723_540), track - round(track * 6_541_297 / 8_723_540),
             "lines-r4", "Total lines modified: 8,723,540 lines"),
            ([500, 500], round(track / 2), track - round(track / 2), "lines-r3", "Total lines modified: 1,000 lines"),
            ([300, 700], round(track * 0.3), track - round(track * 0.3), "lines-r2", "Total lines modified: 1,000 lines"),
            ([100, 900], round(track * 0.1), track - round(track * 0.1), "lines-r1", "Total lines modified: 1,000 lines"),
            ([0, 500], 0, track, "lines-r1", "Total lines modified: 500 lines"),
            ([10**12, 1], track - 2, 2, "lines-r5", "Total lines modified: 1 Trillion lines"),  # tiny minority still gets 2px sliver
            ([1, 10**12], 2, track - 2, "lines-r1", "Total lines modified: 1 Trillion lines"),
            ([10**1000, 3 * 10**1000], round(track / 4), track - round(track / 4), "lines-r2", None),  # exact int ratio
        ):
            with self.subTest(lines=lines):
                svg = pet.render(dict(new_pet(), xp=2_500_000, owner="wikiepeidia", rank="B+", score=46.18, lines=lines), 0)
                root = ET.fromstring(svg)
                self.assertIn("Code lines", svg)
                self.assertIn(f"{pet.lines_bonus_text(lines)} · Code bonus", svg)
                self.assertIn(f'class="lines-status lines-accent {expected_ratio}"', svg)
                if expected_total is not None:
                    self.assertIn(expected_total, svg)
                bar_group = next((el for el in root.iter() if "lines-bar" in (el.get("class") or "").split()), None)
                if expected_add_w is None:
                    self.assertIsNone(bar_group)
                    self.assertIn("No code lines counted yet", svg)
                else:
                    self.assertIsNotNone(bar_group)
                    self.assertIn(expected_ratio, bar_group.get("class").split())
                    rects = {r.get("class"): int(r.get("width")) for r in bar_group}
                    self.assertEqual(rects.get("diff-add", 0), expected_add_w)
                    self.assertEqual(rects.get("diff-del", 0), expected_del_w)
                    self.assertEqual(sum(rects.values()), track)

        def contrast(a, b):
            def lum(c):
                rgb = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
                rgb = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in rgb]
                return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]
            hi, lo = sorted((lum(a), lum(b)), reverse=True)
            return (hi + 0.05) / (lo + 0.05)

        light_css, dark_css = pet.STYLE.split("@media (prefers-color-scheme: dark)")
        for cls in ("lines-r0", "lines-r1", "lines-r2", "lines-r3", "lines-r4", "lines-r5"):
            light_fg = re.search(rf"\.{cls} \{{ fill: (#[0-9a-f]{{6}}) \}}", light_css)[1]
            dark_fg = re.search(rf"\.{cls} \{{ fill: (#[0-9a-f]{{6}}) \}}", dark_css)[1]
            self.assertGreaterEqual(contrast(light_fg, "#f6f8fa"), 4.5, cls)
            self.assertGreaterEqual(contrast(dark_fg, "#161b22"), 4.5, cls)
        for cls in ("lines-r1", "lines-r2", "lines-r3", "lines-r4", "lines-r5"):
            for seg in ("diff-add", "diff-del"):
                light_fg = re.search(rf"\.{cls} \.{seg} \{{ fill: (#[0-9a-f]{{6}}) \}}", light_css)[1]
                dark_fg = re.search(rf"\.{cls} \.{seg} \{{ fill: (#[0-9a-f]{{6}}) \}}", dark_css)[1]
                self.assertGreaterEqual(contrast(light_fg, "#f6f8fa"), 4.5, f"{cls} {seg}")
                self.assertGreaterEqual(contrast(dark_fg, "#161b22"), 4.5, f"{cls} {seg}")

    def test_fetch_code_lines_all_repos_branches_dedup_privacy_and_incremental_cache(self):
        # Includes public, private, collaborator, org repos (ignores READ-only), multi-branch pagination,
        # shared commits across branches & forks, and merge-interleaved commits on incremental updates.
        history = {
            ("wikiepeidia/pub", "tip-pub-main"): [{"oid": "c1", "additions": 100, "deletions": 20}, {"oid": "c0", "additions": 50, "deletions": 10}],
            ("wikiepeidia/pub", "tip-pub-feat"): [{"oid": "c2", "additions": 40, "deletions": 5}, {"oid": "c0", "additions": 50, "deletions": 10}],
            ("wikiepeidia/secret-private", "tip-priv-main"): [{"oid": "p1", "additions": 300, "deletions": 70}],
            ("my-org/org-push", "tip-org-main"): [{"oid": "o1", "additions": 200, "deletions": 30}, {"oid": "c1", "additions": 100, "deletions": 20}],
        }
        pub_tip = "tip-pub-main"
        hist_calls = []

        def fake_gql(query, *variables):
            args = dict(v.split("=", 1) for v in variables)
            if "affiliations:[OWNER" in query:
                return {"viewer": {
                    "login": "wikiepeidia", "id": "VID_1",
                    "repositories": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": [
                        {"nameWithOwner": "wikiepeidia/pub", "viewerPermission": "ADMIN", "stargazerCount": 5,
                         "refs": {"pageInfo": {"hasNextPage": True, "endCursor": "ref-p2"},
                                  "nodes": [{"name": "main", "target": {"oid": pub_tip}}]}},
                        {"nameWithOwner": "wikiepeidia/secret-private", "viewerPermission": "ADMIN", "stargazerCount": 2,
                         "refs": {"pageInfo": {"hasNextPage": False, "endCursor": None},
                                  "nodes": [{"name": "secret-branch", "target": {"oid": "tip-priv-main"}}]}},
                    ]},
                }}
            if "organizations(first:20" in query:
                return {"viewer": {
                    "organizations": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": [{"repositories": {"nodes": [
                        {"nameWithOwner": "my-org/org-push", "viewerPermission": "WRITE", "stargazerCount": 4,
                         "refs": {"pageInfo": {"hasNextPage": False, "endCursor": None},
                                  "nodes": [{"name": "main", "target": {"oid": "tip-org-main"}}]}},
                        {"nameWithOwner": "my-org/org-readonly", "viewerPermission": "READ", "stargazerCount": 99,
                         "refs": {"pageInfo": {"hasNextPage": False, "endCursor": None},
                                  "nodes": [{"name": "main", "target": {"oid": "tip-ro"}}]}},
                    ]}}]},
                }}
            if "refs(refPrefix:" in query:
                return {"repository": {"refs": {"pageInfo": {"hasNextPage": False, "endCursor": None},
                                                "nodes": [{"name": "feat", "target": {"oid": "tip-pub-feat"}}]}}}
            repo_key = (f"{args['owner']}/{args['name']}", args["oid"])
            hist_calls.append(repo_key)
            return {"repository": {"object": {"history": {
                "pageInfo": {"hasNextPage": False, "endCursor": None},
                "nodes": history[repo_key],
            }}}}

        lines1, cache1 = pet.fetch_code_lines("wikiepeidia", None, graphql=fake_gql)
        # Unique commits: c0(50,10) + c1(100,20) + c2(40,5) + p1(300,70) + o1(200,30) = (690, 135)
        self.assertEqual(lines1, [690, 135])
        # Stars across push-accessible repos only (5 pub + 2 private + 4 org-push = 11; 99 READ-only ignored)
        self.assertEqual(cache1["stars"], 11)
        self.assertEqual(len(cache1["oids"]), 5)
        # Privacy: no private repo name, branch name, or raw commit SHA may appear in the published cache
        dumped = json.dumps(cache1)
        for secret in ("secret-private", "secret-branch", "tip-priv-main", "p1", "my-org/org-push"):
            self.assertNotIn(secret, dumped)

        # Incremental run with no branch changes makes ZERO history calls
        hist_calls.clear()
        lines2, cache2 = pet.fetch_code_lines("wikiepeidia", cache1, graphql=fake_gql)
        self.assertEqual(lines2, [690, 135])
        self.assertEqual(hist_calls, [])

        # Merge push on wikiepeidia/pub:main interleaves an older commit behind known c1 -> must still be counted!
        pub_tip = "tip-pub-merged"
        history[("wikiepeidia/pub", "tip-pub-merged")] = [
            {"oid": "m1", "additions": 10, "deletions": 2},
            {"oid": "c1", "additions": 100, "deletions": 20},  # already seen!
            {"oid": "old-branch-commit", "additions": 25, "deletions": 3},  # interleaved older commit!
            {"oid": "c0", "additions": 50, "deletions": 10},
        ]
        lines3, _ = pet.fetch_code_lines("wikiepeidia", cache2, graphql=fake_gql)
        self.assertEqual(lines3, [725, 140])
        self.assertEqual(hist_calls, [("wikiepeidia/pub", "tip-pub-merged")])

        # Token belonging to a different user safely aborts and returns None
        wrong_viewer = lambda q, *v: {"viewer": {"login": "other-bot", "id": "X"}}  # noqa: E731
        self.assertIsNone(pet.fetch_code_lines("wikiepeidia", cache2, graphql=wrong_viewer))

    def test_main_updates_lines_monotonically_and_preserves_cache_on_api_failure(self):
        day0 = 20_000 * self.DAY
        same_stats = lambda login, full=True: ("B+", 46.18, [2647, 70, 30, 64, 21, 2], "full")  # noqa: E731
        saved_state = dict(new_pet(), xp=2_500_000, owner="wikiepeidia", rank="B+", score=46.18,
                           seen=[2647, 70, 30, 64, 21, 2], decay=0, active_day=day0 // self.DAY,
                           lines=[500_000, 100_000])
        saved_cache = {"version": 1, "owner": "wikiepeidia", "added": 500_000, "removed": 100_000, "tips": {"a": "b"}, "oids": ["x"]}
        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                def fake_git(cmd, **kw):
                    out = pet.subprocess.CompletedProcess(cmd, 0, b"", b"")
                    if cmd[:2] == ["git", "show"] and cmd[2].endswith("pet.json"):
                        out.stdout = json.dumps(saved_state).encode()
                    elif cmd[:2] == ["git", "show"] and cmd[2].endswith("pet-lines-cache.json"):
                        out.stdout = json.dumps(saved_cache).encode()
                    else:
                        out.returncode = 1
                    return out

                # 1) Smaller returned lines (e.g. deleted branch) never shrink state["lines"]
                with patch.object(pet.subprocess, "run", side_effect=fake_git):
                    pet.main(stats=same_stats, since=lambda *a: 0, now=day0,
                             lines=lambda owner, cache: ([400_000, 200_000], dict(saved_cache, added=400_000, removed=200_000)))
                    st1 = json.loads(Path("images/pet.json").read_text(encoding="utf8"))
                    self.assertEqual(st1["lines"], [500_000, 200_000])
                    self.assertEqual(st1["board"]["lines_bonus"], "×1.59")
                    self.assertTrue(Path("images/pet-lines-cache.json").exists())
                    svg1 = Path("images/pet.svg").read_text(encoding="utf8")
                    self.assertIn('data-num-locale="vi"', svg1)
                    self.assertIn("×1,59 · Code bonus", svg1)
                    self.assertIn("+500.000 added", svg1)
                    self.assertIn("−200.000 removed", svg1)

                # 2) Transient API failure (lines returns None) preserves existing cache on disk
                Path("images/pet-lines-cache.json").unlink()
                with patch.object(pet.subprocess, "run", side_effect=fake_git):
                    pet.main(stats=same_stats, since=lambda *a: 0, now=day0, lines=lambda owner, cache: None)
                    st2 = json.loads(Path("images/pet.json").read_text(encoding="utf8"))
                    cache2 = json.loads(Path("images/pet-lines-cache.json").read_text(encoding="utf8"))
                    self.assertEqual(st2["lines"], [500_000, 100_000])
                    self.assertEqual(cache2, saved_cache)

                # 3) Pushing new lines on a non-default branch (no public commit count delta) advances Pet Boost;
                #    whereas an initial 0 -> 8.7M cold backfill after idle days does NOT falsely credit today.
                prev_day_state = dict(saved_state, decay=0, active_day=day0 // self.DAY - 1, lines=[8_000_000, 7_000_000])
                def fake_git_branch(cmd, **kw):
                    out = pet.subprocess.CompletedProcess(cmd, 0, b"", b"")
                    if cmd[:2] == ["git", "show"] and cmd[2].endswith("pet.json"):
                        out.stdout = json.dumps(prev_day_state).encode()
                    else:
                        out.returncode = 1
                    return out
                with patch.object(pet.subprocess, "run", side_effect=fake_git_branch):
                    pet.main(stats=same_stats, since=lambda *a: 0, now=day0,
                             lines=lambda owner, cache: ([10_000_000, 9_000_000], saved_cache))
                    st3 = json.loads(Path("images/pet.json").read_text(encoding="utf8"))
                    self.assertEqual(st3["lines"], [10_000_000, 9_000_000])
                    self.assertEqual(st3["board"]["lines_bonus"], "×83.82")
                    self.assertEqual(st3["decay"], -2)
                    self.assertEqual(st3["streak"], 1)
                    self.assertEqual(st3["active_day"], day0 // self.DAY)

                idle_backfill_state = dict(saved_state, decay=0, active_day=day0 // self.DAY - 4, lines=[0, 0])
                def fake_git_backfill(cmd, **kw):
                    out = pet.subprocess.CompletedProcess(cmd, 0, b"", b"")
                    if cmd[:2] == ["git", "show"] and cmd[2].endswith("pet.json"):
                        out.stdout = json.dumps(idle_backfill_state).encode()
                    else:
                        out.returncode = 1
                    return out
                with patch.object(pet.subprocess, "run", side_effect=fake_git_backfill):
                    pet.main(stats=same_stats, since=lambda *a: 0, now=day0,
                             lines=lambda owner, cache: ([8_000_000, 7_000_000], saved_cache))
                    st4 = json.loads(Path("images/pet.json").read_text(encoding="utf8"))
                    self.assertEqual(st4["board"]["lines_bonus"], "×59.09")
                    self.assertEqual(st4["board"]["decay"], "×0.7")  # still decayed 3 idle days, backfill didn't cheat
                    self.assertEqual(st4["active_day"], day0 // self.DAY - 4)

                # 4) All-branch commits (len(oids)) and all-push-repo stars (cache["stars"]) feed the Pet's XP & seen
                rich_cache = dict(saved_cache, stars=27, oids=[f"h{i}" for i in range(3214)])
                with patch.object(pet.subprocess, "run", side_effect=fake_git):
                    pet.main(stats=same_stats, since=lambda *a: 0, now=day0,
                             lines=lambda owner, cache: ([6_551_230, 2_203_624], rich_cache))
                    st5 = json.loads(Path("images/pet.json").read_text(encoding="utf8"))
                    self.assertEqual(st5["seen"][0], 3214)
                    self.assertEqual(st5["seen"][4], 27)
                    self.assertGreater(st5["xp"], saved_state["xp"])
                    self.assertAlmostEqual(st5["score"], pa.rank_score(3214, 70, 30, 64, 27, 2))
            finally:
                os.chdir(cwd)



class TestPetEatsCode(unittest.TestCase):
    """`pet: code` feeds the pet the visitor's code: 1–3 XP rolled for every line they changed, in place of the roll."""

    def test_code_lines_reads_prs_and_own_repo_commits(self):
        def head(oid):
            return {"nodes": [{"commit": {"oid": oid}}]}
        prs = {"data": {"user": {"id": "U1", "pullRequests": {"nodes": [
            {"additions": 10, "deletions": 5, "createdAt": "2026-12-01T00:00:00Z"}, None,
            {"additions": -3, "deletions": True}, {"additions": "7", "createdAt": 7},  # junk counts as 0 and dates as ""
            {"additions": 500, "deletions": 0, "repository": {"isPrivate": True}},  # private: never in a public reply
            {"additions": 60, "merged": True, "commits": head("c1"), "createdAt": "D1"},  # merged: c1 was read below
            {"additions": 50, "merged": True, "mergeCommit": {"oid": "c3"}, "commits": head("x"), "createdAt": "B2"},  # squash
            {"additions": 8, "merged": False, "commits": head("c1"), "createdAt": "D3"},  # not merged yet
            {"additions": 4, "merged": True, "commits": head("old"), "mergeCommit": None, "createdAt": "D4"}]}}}}  # not read
        repos = {"data": {"user": {"repositories": {"nodes": [
            {"nameWithOwner": "alice/app", "defaultBranchRef": {"target": {"history": {"nodes": [
                {"oid": "c1", "additions": 100, "deletions": 1, "committedDate": "C1", "parents": {"totalCount": 1}},
                {"oid": "c2", "additions": 900, "deletions": 900, "parents": {"totalCount": 2}},  # a merge: someone else's lines
                {"oid": "c3", "additions": 50, "deletions": 0, "committedDate": "C3", "parents": {"totalCount": 1}},
                {"additions": 3, "deletions": 0, "committedDate": "C4", "parents": {"totalCount": 0}}]}}}},  # the first commit
            {"defaultBranchRef": None}, None, {"defaultBranchRef": {"target": {}}},
            {"defaultBranchRef": {"target": {"history": None}}}]}}}}
        calls = []

        def gh(*args, attempts=3):
            calls.append((args, attempts))
            return prs if "pullRequests" in args[2] else repos
        with patch.object(pa, "gh", gh):
            # c1 and c3 carry the two merged PRs' lines (c3 is a squash); the open one and the one never read count
            self.assertEqual(pet.code_lines("alice"), 101 + 50 + 3 + 15 + 7 + 8 + 4)  # junk counts as 0, never a crash
        self.assertEqual([attempts for _, attempts in calls], [1, 1])  # one try each: no 10 s retry waits
        self.assertIn("id=U1", calls[1][0])  # the commits are the visitor's own, by their user id
        self.assertIn("privacy: PUBLIC", pet.REPO_CODE_QUERY)

        def failing(part):
            def gh(*args, attempts=3):
                if part in args[2]:
                    raise RuntimeError("502")
                return prs if "pullRequests" in args[2] else repos
            return gh
        with patch("builtins.print"):
            with patch.object(pa, "gh", failing("repositories")):
                self.assertEqual(pet.code_lines("heavy"), 15 + 7 + 60 + 50 + 8 + 4)  # commits timed out: every public PR counts
            with patch.object(pa, "gh", failing("pullRequests")):
                self.assertIsNone(pet.code_lines("down"))
            with patch.object(pa, "gh", lambda *a, **k: {"data": {"user": None}}):
                self.assertIsNone(pet.code_lines("ghost"))
        giant = {"data": {"user": {"id": "U", "pullRequests": {"nodes": [{"additions": 10**4000, "deletions": 10**4000}]}}}}
        none = {"data": {"user": {"repositories": {"nodes": []}}}}
        with patch.object(pa, "gh", lambda *a, **k: giant if "pullRequests" in a[2] else none):
            self.assertEqual(pet.code_lines("giant"), 2 * 10**4000)

    def test_code_feeds_its_lines_instead_of_a_roll(self):
        counts = (10, 2, 1, 0, 3, 4)
        score = pa.rank_score(*counts)
        mult = pet.multiplier(score, counts)
        who = ("C", score, counts, "full")
        # Every line rolls 1–3 XP; here the dice land on the average, 2 (TestRandomXP rolls them for real)
        for code, row in ((990, "| 🍝 You fed the pet 990 lines of code (1–3 XP a line) | 1,980 XP |"),
                          (1_000_000, "| 🍝 You fed the pet 1 Million lines of code (1–3 XP a line) | 2 Million XP |"),
                          (10**3003, "| 🍝 You fed the pet 1 Millillion lines of code (1–3 XP a line) | 2 Millillion XP |"),
                          (0, "| 🍝 I found no public code of yours for the pet to eat yet | 0 XP |")):
            with self.subTest(row=row):
                state = dict(new_pet(), last_fed=1)
                reply = pet.apply(state, "alice", "code", 50, who, code)
                self.assertEqual(state["xp"], int(2 * code * mult))  # the lines get every multiplier a roll would
                self.assertIn(f"| 🧾 How your visit added up | |\n|:--|--:|\n{row}\n| 🏅", reply)  # in the roll's place
                self.assertIn(f"| **Total** | **+{pet.number(state['xp'])} XP** |", reply)
                self.assertEqual((state["feeds"], state["plays"], state["last_fed"]), (1, 0, 50))  # code is food too
                self.assertEqual(state["recent"][0][1:2] + state["recent"][0][4:6], ["code", state["xp"], "🍝"])
                self.assertEqual(state["recent"][0][7], state["xp"])
                self.assertTrue(reply.startswith(pet.SOUNDS["code"][0] + "! +"))
        # Code always feeds all of it, once a day: 8 Million lines, then a cooldown, then 8.1 Million the next day
        state, day = new_pet(), int(pet.stamp_time("2026-12-01T00:00:00Z"))
        self.assertIn("| 🍝 You fed the pet 8 Million lines of code (1–3 XP a line) | 16 Million XP |",
                      pet.apply(state, "Alice", "code", day, who, 8_000_000))
        xp = state["xp"]
        self.assertEqual(pet.apply(state, "alice", "code", day + 23 * 3600 + 59, who, 8_100_000),
                         "⏳ @alice, you're on cooldown! You can feed it your code again in 1 hour. "
                         "No XP this time: open a new issue then.")
        self.assertEqual((state["xp"], state["feeds"]), (xp, 1))  # nothing paid, nothing counted
        self.assertIn("| 🍝 You fed the pet 8.1 Million lines of code (1–3 XP a line) | 16.2 Million XP |",
                      pet.apply(state, "alice", "code", day + pet.DAY, who, 8_100_000))
        self.assertEqual(state["cooldowns"], {"alice": {"code": day + pet.DAY}})
        # Feeds and plays have their own hour, and everyone has their own clock
        self.assertIn("| 🍽️ You fed the pet ", pet.apply(state, "alice", "feed", day + pet.DAY, who))
        self.assertIn("| 🤸 You played ", pet.apply(state, "alice", "play", day + pet.DAY, who))
        self.assertIn("in 23 minutes.", pet.apply(state, "alice", "feed", day + pet.DAY + 37 * 60, who))
        # A late, older visit (a closed issue the next run finds) keeps everyone's clocks: bob plays at 11:50, carol's
        # feed from 11:30 turns up, and bob's 12:10 play is still too soon. His own late visits within an hour are too.
        late, noon = new_pet(), day + 12 * 3600
        self.assertIn("| 🤸 You played ", pet.apply(late, "bob", "play", noon - 600, who))
        self.assertIn("| 🍽️ You fed the pet ", pet.apply(late, "carol", "feed", noon - 1800, who))
        self.assertIn("again in 40 minutes.", pet.apply(late, "bob", "play", noon + 600, who))
        self.assertIn("again in 1 hour 20 minutes.", pet.apply(late, "bob", "play", noon - 1800, who))
        self.assertIn("| 🤸 You played ", pet.apply(late, "bob", "play", noon - 4200, who))  # 70 minutes before: fine
        self.assertEqual(late["cooldowns"], {"bob": {"play": noon - 600}, "carol": {"feed": noon - 1800}})
        self.assertIn("in 1 minute.", pet.apply(state, "ALICE", "play", day + pet.DAY + 3599, who))
        self.assertIn("| 🍽️ You fed the pet ", pet.apply(state, "bob", "feed", day + pet.DAY + 60, who))
        self.assertIn("| 🍽️ You fed the pet ", pet.apply(state, "alice", "feed", day + pet.DAY + 3600, who))
        # An hour later the old ones are forgotten, and anything odd in pet.json counts as no cooldown
        pet.cooldowns(state, day + 3 * pet.DAY)
        self.assertEqual(state["cooldowns"], {})
        for junk in (None, [], {"alice": 5}, {"alice": {"feed": "x", "dance": day, "play": float(day)}}, {"alice": {"feed": 10**400}}):
            self.assertIn("| 🍽️ You fed the pet ", pet.apply(dict(state, cooldowns=junk), "alice", "feed", day + 0.5, who))
        self.assertEqual([pet.wait_text(s) for s in (1, 60, 61, 3600, 23 * 3600 + 12 * 60, pet.DAY)],
                         ["1 minute", "1 minute", "2 minutes", "1 hour", "23 hours 12 minutes", "24 hours"])
        # No code from GitHub: a snack instead, so the visit still counts, and the code can be tried again right away
        state = new_pet()
        reply = pet.apply(state, "alice", "code", 0, who, None)
        self.assertIn("| 🤷 GitHub didn't share your code this time, so the pet had a snack instead. You fed the pet ", reply)
        self.assertEqual((state["xp"], state["cooldowns"]), (int(10 * mult), {}))
        # The other two roll, with a random food or toy
        fed, played = new_pet(), new_pet()
        food = re.search(r"\| 🍽️ You fed the pet (\S+) \(5–15 XP a feed\) \| 10 XP \|", pet.apply(fed, "a", "feed", 0, who))[1]
        toy = re.search(r"\| 🤸 You played (\S+) with the pet \(1–9 XP a play\) \| 5 XP \|", pet.apply(played, "a", "play", 0, who))[1]
        self.assertIn(food, pet.FOODS)
        self.assertIn(toy, pet.SPORTS)
        self.assertEqual((fed["xp"], played["xp"]), (int(10 * mult), int(5 * mult)))

    def test_titles_that_feed_code(self):
        for title, read in (("code", ("code", "")), ("feed code", ("code", "")), ("Feed my codelines", ("code", "")),
                            ("💻", ("code", "")), ("🧑\u200d💻 please", ("code", "")), ("lines", ("code", "")),
                            ("cod", ("code", "cod")), ("don't code", (None, "don t code")), ("🍩", ("feed", "")),
                            ("🏓", ("play", "")), ("cho ăn", ("feed", "")), ("feed", ("feed", "")), ("play", ("play", ""))):
            with self.subTest(title=title):
                self.assertEqual(pet.read_command(title), read)
        self.assertTrue(all(pet.read_command(food)[0] == "feed" for food in pet.FOODS))
        self.assertTrue(all(pet.read_command(toy)[0] == "play" for toy in pet.SPORTS))

    def test_a_dormant_pet_pays_nothing_even_for_code(self):
        state = dict(new_pet(), xp=1000, decay=pet.DECAY_MAX, active_day=0)
        reply = pet.apply(state, "alice", "code", 20 * pet.DAY, ("C", 100.0, (0,) * 6, "full"), 1234)
        self.assertEqual(state["xp"], 1000)
        self.assertIn("so this visit paid 0 XP", reply)

    def test_more_code_never_pays_less(self):
        rng = random.Random(49)
        for _ in range(300):
            state = dict(new_pet(), xp=rng.choice([0, 10**6, 10**40]), decay=rng.randint(-50, pet.DECAY_MAX - 1), active_day=5)
            code = rng.choice([0, 1, 99, 10**6, 10**50])
            stats = ("B", rng.uniform(1, 100), tuple(rng.choice([0, 7, 10**4]) for _ in range(6)), "full")
            less, more = json.loads(json.dumps(state)), json.loads(json.dumps(state))
            pet.apply(less, "a", "code", 6 * pet.DAY, stats, code)
            pet.apply(more, "a", "code", 6 * pet.DAY, stats, code + 1)
            self.assertGreaterEqual(more["xp"], less["xp"])

    def test_scanner_gives_merges_no_lines_and_says_when_it_is_done(self):
        def gql(tips, merge_lines=1000, cut=False):
            clock = [0.0]

            def fake(query, *variables):
                if cut:
                    clock[0] += 100  # the second call is past the 90 s budget
                if "affiliations:[OWNER" in query:
                    return {"viewer": {"login": "me", "id": "V", "repositories": {
                        "pageInfo": {"hasNextPage": False}, "nodes": [
                            {"nameWithOwner": "me/app", "viewerPermission": "ADMIN", "stargazerCount": 0,
                             "refs": {"pageInfo": {"hasNextPage": False},
                                      "nodes": [{"name": f"b{i}", "target": {"oid": tip}} for i, tip in enumerate(tips)]}}]}}}
                if "organizations(first:20" in query:
                    return {"viewer": {"organizations": {"pageInfo": {"hasNextPage": False}, "nodes": []}}}
                return {"repository": {"object": {"history": {"pageInfo": {"hasNextPage": False}, "nodes": [
                    {"oid": "merge", "additions": merge_lines, "deletions": merge_lines, "parents": {"totalCount": 2}},
                    {"oid": "mine", "additions": 30, "deletions": 4, "parents": {"totalCount": 1}}]}}}}
            return fake, lambda: clock[0]
        fake, clock = gql(["t1"])
        lines, cache = pet.fetch_code_lines("me", None, graphql=fake, clock=clock)
        self.assertEqual((lines, len(cache["oids"]), cache["done"], cache["version"]), ([30, 4], 2, True, 2))  # a merge is a commit
        fake, clock = gql(["t1", "t2"], cut=True)
        _, cut_cache = pet.fetch_code_lines("me", None, graphql=fake, clock=clock)
        self.assertFalse(cut_cache["done"])
        # A branch cut short is kept out of the cache: saved as known, its first 20 commits would end the next walk
        # before the pages it never read (110 commits: 100 on the first page, then the time ran out)
        def long_branch(budget_calls):
            calls = [0]

            def fake(query, *variables):
                if "history(" not in query:
                    return gql(["tip"])[0](query, *variables)
                calls[0] += 1
                page = 1 if any(variable.startswith("after=") for variable in variables) else 0
                return {"repository": {"object": {"history": {
                    "pageInfo": {"hasNextPage": page == 0, "endCursor": "p2"},
                    "nodes": [{"oid": f"c{n}", "additions": 1, "deletions": 0, "parents": {"totalCount": 1}}
                              for n in range(page * 100, min(110, page * 100 + 100))]}}}}
            return fake, lambda: 100.0 if calls[0] >= budget_calls else 0.0
        fake, clock = long_branch(1)
        lines, cut_cache = pet.fetch_code_lines("me", None, graphql=fake, clock=clock)
        self.assertEqual((lines, cut_cache["done"], cut_cache["oids"], cut_cache["tips"]), ([0, 0], False, [], {}))
        fake, clock = long_branch(99)
        lines, cache_110 = pet.fetch_code_lines("me", cut_cache, graphql=fake, clock=clock)
        self.assertEqual((lines, cache_110["done"], len(cache_110["oids"])), ([110, 0], True, 110))
        # A version 1 cache counted merges: it's thrown away and everything counted again
        old = dict(cache, version=1, added=99_999, removed=99_999)
        self.assertEqual(pet.fetch_code_lines("me", old, graphql=gql(["t1"])[0])[0], [30, 4])

    def test_finished_recount_replaces_the_inflated_total_once(self):
        cache = {"version": 2, "owner": "wikiepeidia", "tips": {}, "oids": []}
        same_stats = lambda login, full=True: ("B+", 46.18, [2647, 70, 30, 64, 21, 2], "full")  # noqa: E731
        saved = dict(new_pet(), xp=100, owner="wikiepeidia", rank="B+", score=46.18, seen=[2647, 70, 30, 64, 21, 2],
                     lines=[6_578_940, 2_197_020])  # version 1's total, merges included

        def run(state, lines, done):
            def git(cmd, **kw):
                if cmd[:2] == ["git", "show"] and cmd[2].endswith("pet.json"):
                    return pet.subprocess.CompletedProcess(cmd, 0, json.dumps(state).encode(), b"")
                return pet.subprocess.CompletedProcess(cmd, 128, b"", b"")
            cwd = os.getcwd()
            with tempfile.TemporaryDirectory() as tmp:
                os.chdir(tmp)
                try:
                    with patch.object(pet.subprocess, "run", git), patch("builtins.print"):
                        pet.main(stats=same_stats, since=lambda *a: 0, lines=lambda owner, old: (lines, dict(cache, done=done)))
                    return json.loads(Path("images/pet.json").read_text(encoding="utf8"))
                finally:
                    os.chdir(cwd)
        halfway = run(saved, [1_000_000, 500_000], done=False)
        self.assertEqual(halfway["lines"], [6_578_940, 2_197_020])  # a recount still under way changes nothing
        done = run(halfway, [4_654_833, 2_157_834], done=True)
        self.assertEqual((done["lines"], done["lines_version"]), ([4_654_833, 2_157_834], 2))  # merges gone, once
        again = run(done, [4_000_000, 2_000_000], done=True)
        self.assertEqual(again["lines"], [4_654_833, 2_157_834])  # then never lower again (a deleted branch keeps its lines)


class TestVisitDatesTopLeaderboardOwnerAndArchive(unittest.TestCase):
    DAY = pet.DAY

    def test_owner_visits_pay_raw_roll_only_without_multipliers(self):
        day0 = pet.stamp_time("2026-10-25T12:00:00Z")
        owner_stats = ("S", 0.5, (50_000, 1_000, 500, 500, 10_000, 5_000), "full")
        visitor_stats = ("B+", 45.0, (2_000, 50, 20, 40, 20, 5), "full")
        state = dict(new_pet(), xp=10 * 2_000**2, owner="wikiepeidia", rank="S", score=0.5,
                     decay=-10, active_day=pet.utc_day(day0), lines=[6_000_000, 2_000_000])
        xp0 = state["xp"]

        # Owner feed: raw feed roll (10 under average roll patch), ZERO multipliers!
        r_feed = pet.apply(state, "wikiepeidia", "feed", day0, owner_stats)
        self.assertEqual(state["xp"] - xp0, 10)
        self.assertIn("Owner's own visit: raw roll only", r_feed)
        self.assertIn("+10 XP", r_feed)

        # Owner play: raw play roll (5 under average roll patch), ZERO multipliers!
        xp1 = state["xp"]
        r_play = pet.apply(state, "wikiepeidia", "play", day0 + 10, owner_stats)
        self.assertEqual(state["xp"] - xp1, 5)
        self.assertIn("+5 XP", r_play)

        # Owner pet: code with 1,000,000 lines -> 2,000,000 XP (1-3 XP/line avg = 2), ZERO multipliers!
        xp2 = state["xp"]
        r_code = pet.apply(state, "wikiepeidia", "code", day0 + 20, owner_stats, code=1_000_000)
        self.assertEqual(state["xp"] - xp2, 2_000_000)
        self.assertIn("+2 Million XP", r_code)
        self.assertIn("Owner's own visit: raw roll only", r_code)

        # Owner still hits cooldown on repeat feed within 1 hour
        r_cool = pet.apply(state, "wikiepeidia", "feed", day0 + 60, owner_stats)
        self.assertIn("on cooldown", r_cool)
        self.assertEqual(state["xp"] - xp2, 2_000_000)

        # Normal visitor still receives every multiplier right after the owner!
        xp3 = state["xp"]
        r_vis = pet.apply(state, "alice", "feed", day0 + 30, visitor_stats)
        self.assertGreater(state["xp"] - xp3, 10_000)
        self.assertNotIn("Owner's own visit", r_vis)

        # Dormant pet (×0.0): owner feed STILL pays 0 XP and reopens pet at ×0.1
        dormant = dict(new_pet(), xp=10_000, owner="wikiepeidia", decay=0, active_day=pet.utc_day(day0) - 11)
        r_dorm = pet.apply(dormant, "wikiepeidia", "feed", day0, owner_stats)
        self.assertEqual(dormant["xp"], 10_000)
        self.assertEqual(dormant["decay"], pet.DECAY_MAX - 1)
        self.assertIn("Dormant", r_dorm)

    def test_visit_dates_render_and_handle_invalid_timestamps(self):
        ts = pet.stamp_time("2026-10-25T15:30:00Z")
        self.assertEqual(pet.visit_date(ts), "25/10/2026")
        for junk in (0, -100, None, "2026-10-25", True, float("nan"), float("inf"), 10**20):
            self.assertEqual(pet.visit_date(junk), "", repr(junk))

        # Widest chip: 39-char login + 999 Quinmillillion XP + DD/MM/YYYY date stays cleanly inside BOARD_W
        long_login = "w" * 39
        big_xp = 999 * 10**15_003
        state = dict(new_pet(), xp=10_000,
                     recent=[[long_login, "code", ts, "S", big_xp, "🍝"],
                             ["legacy-junk", "feed", "not-a-timestamp", None, 42, "🍕"]])
        svg = pet.render(state, ts)
        ET.fromstring(svg)
        self.assertIn(">25/10<", svg)
        self.assertIn(">2026<", svg)
        self.assertNotIn("1970", svg)
        self.assertIn("+999 Quinmillillion XP", svg)
        self.assertNotIn(long_login, svg)

    def test_top_ten_ties_eviction_giant_xp_and_exclusions(self):
        t0 = pet.stamp_time("2026-10-25T12:00:00Z")
        state = dict(new_pet(), xp=10_000, owner="wikiepeidia")
        # Two tied visits: earlier visit stays above later visit
        pet.apply(state, "early", "feed", t0)
        pet.apply(state, "later", "feed", t0 + 10)
        self.assertEqual([r[0] for r in state["top"]], ["early", "later"])
        # Cooldown reply never enters top
        pet.apply(state, "early", "feed", t0 + 60)
        self.assertEqual(len(state["top"]), 2)
        # Fallback snack (pet: code with code=None) pays XP into recent, but NEVER enters top
        pet.apply(state, "snacker", "code", t0 + 20, ("S", 0.5, (1000, 100, 50, 50, 500, 100), "full"), code=None)
        self.assertEqual(state["recent"][0][0], "snacker")
        self.assertNotIn("snacker", [r[0] for r in state["top"]])
        # Fill past 10 with ascending XP + giant Femtillion visit: 11th drops smallest, giant sorts first!
        for i in range(12):
            pet.apply(state, f"v{i}", "code", t0 + 100 + i, code=100 + i * 50)
        pet.record_top(state, ["titan", "code", t0 + 500, "S", 999 * 10**15_003, "🍝", 1, 999 * 10**15_003])
        pet.record_top(state, ["micro", "code", t0 + 501, "S", 10**3003, "🍝", 1, 10**3003])
        self.assertEqual(len(state["top"]), 10)
        self.assertEqual([r[0] for r in state["top"][:2]], ["titan", "micro"])
        xps = [r[4] for r in state["top"]]
        self.assertEqual(xps, sorted(xps, reverse=True))
        # Card renders both crossfading pages in the same height and includes reduced-motion fallback
        svg = pet.render(state, t0 + 600)
        ET.fromstring(svg)
        self.assertIn("Last 10 visitors", svg)
        self.assertIn("🏆 Top 10 visits", svg)
        self.assertIn("Top 10 on the website", svg)
        self.assertIn("🥇", svg)
        self.assertIn("#10", svg)
        self.assertEqual(int(ET.fromstring(svg).get("height")), pet.VISITORS_Y + pet.BOARD_ROW * 5 + 20)

    def test_leaderboard_5000_visitors_caps_at_1000_and_reruns_never_double_count(self):
        t0 = pet.stamp_time("2026-12-20T12:00:00Z")
        board_map = pet.load_leaderboard()
        # 5,000 unique visitors + giant XP + repeat visits
        for i in range(5_000):
            xp = (i + 1) * 100 if i < 4_998 else (10**500 if i == 4_998 else 999 * 10**15_003)
            pet.record_leaderboard(board_map, f"dev{i}", xp, t0 + i, "S" if i >= 4_998 else "B")
        pet.record_leaderboard(board_map, "dev0", 999_999_999, t0 + 9999, "A+")  # boosts dev0 into top 3!
        dumped = pet.dump_leaderboard(board_map, t0 + 10_000)
        self.assertEqual(len(dumped["entries"]), 1_000)
        self.assertEqual(dumped["total_visitors"], 1_000)
        self.assertEqual([e["login"] for e in dumped["entries"][:3]], ["dev4999", "dev4998", "dev0"])
        self.assertEqual(dumped["entries"][0]["total_xp"], str(999 * 10**15_003))
        self.assertEqual(dumped["entries"][0]["total_xp_text"], "999 Quinmillillion")
        self.assertEqual(dumped["entries"][2]["visits"], 2)
        self.assertEqual(dumped["entries"][2]["rank"], "A+")
        # Round-trip through JSON text preserves exact huge ints and sort order
        reloaded = pet.load_leaderboard(json.dumps(dumped))
        self.assertEqual(pet.dump_leaderboard(reloaded, t0 + 10_000), dumped)

        # End-to-end pet.main(): owner gets raw roll, visitor gets multipliers, rerun never double-counts
        issues = [
            {"number": 10, "title": "pet: feed", "author": {"login": "alice"}, "createdAt": "2026-12-20T10:00:00Z"},
            {"number": 11, "title": "pet: feed", "author": {"login": "wikiepeidia"}, "createdAt": "2026-12-20T10:05:00Z"},
            {"number": 12, "title": "pet: feed", "author": {"login": "alice"}, "createdAt": "2026-12-20T10:10:00Z"},  # cooldown!
        ]
        owner_s = ("B+", 45.0, [3000, 50, 20, 50, 20, 5], "full")
        alice_s = ("A", 20.0, [5000, 100, 50, 80, 100, 50], "full")
        fake_stats = lambda login, full=True: owner_s if login == "wikiepeidia" else alice_s  # noqa: E731
        saved = {}

        def fake_git(cmd, **kw):
            if cmd[:2] == ["git", "show"]:
                key = cmd[2].split(":", 1)[1]
                if key in saved:
                    return pet.subprocess.CompletedProcess(cmd, 0, saved[key], b"")
            return pet.subprocess.CompletedProcess(cmd, 128, b"", b"")

        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                Path("pet-issues.json").write_text(json.dumps(issues), encoding="utf8")
                with patch.object(pet.subprocess, "run", fake_git), patch("builtins.print"), \
                     patch.object(pet, "pet_archive", None), \
                     patch.dict(os.environ, {"GITHUB_REPOSITORY_OWNER": "wikiepeidia"}):
                    pet.main(stats=fake_stats, since=lambda *a: 0, now=t0)
                    st1 = json.loads(Path("images/pet.json").read_text(encoding="utf8"))
                    lb1 = json.loads(Path("images/pet-leaderboard.json").read_text(encoding="utf8"))
                    saved["images/pet.json"] = Path("images/pet.json").read_bytes()
                    saved["images/pet-leaderboard.json"] = Path("images/pet-leaderboard.json").read_bytes()
                    # Re-run with the exact same open issues: answered list prevents double counting!
                    pet.main(stats=fake_stats, since=lambda *a: 0, now=t0 + 120)
                    lb2 = json.loads(Path("images/pet-leaderboard.json").read_text(encoding="utf8"))
            finally:
                os.chdir(cwd)
        by_user = {e["login"]: e for e in lb1["entries"]}
        self.assertEqual(set(by_user), {"alice", "wikiepeidia"})
        self.assertEqual(by_user["alice"]["visits"], 1)  # cooldown #12 excluded!
        self.assertEqual(by_user["wikiepeidia"]["total_xp"], "10")  # owner raw roll only!
        self.assertGreater(int(by_user["alice"]["total_xp"]), 10_000)
        self.assertEqual(lb2["entries"], lb1["entries"])  # rerun did NOT double-count!
        self.assertEqual(st1["top"][0][0], "alice")
        self.assertEqual(st1["board"]["feed"], "+5 to +15 XP")  # owner board shows raw roll only
        self.assertEqual(lb1["top_visits"][0]["login"], "alice")

    def test_leaderboard_preserves_visitors_below_public_cutoff_across_runs(self):
        # Regression test: visitors dropped from the capped public pet-leaderboard.json keep their history in
        # pet-leaderboard-all.json and can climb back into the public snapshot on a later visit.
        t0 = pet.stamp_time("2026-12-20T12:00:00Z")
        saved = {}

        def fake_git(cmd, **kw):
            if cmd[:2] == ["git", "show"]:
                key = cmd[2].split(":", 1)[1]
                if key in saved:
                    return pet.subprocess.CompletedProcess(cmd, 0, saved[key], b"")
            return pet.subprocess.CompletedProcess(cmd, 128, b"", b"")

        run1_issues = [
            {"number": 1, "title": "pet: code", "author": {"login": "bob"}, "createdAt": "2026-12-20T10:00:00Z"},
            {"number": 2, "title": "pet: code", "author": {"login": "carol"}, "createdAt": "2026-12-20T10:05:00Z"},
            {"number": 3, "title": "pet: code", "author": {"login": "alice"}, "createdAt": "2026-12-20T10:10:00Z"},
        ]
        run1_lines = {"bob": 500, "carol": 450, "alice": 250}  # avg 2 XP/line -> 1000, 900, 500 XP
        run2_issues = [
            {"number": 4, "title": "pet: code", "author": {"login": "alice"}, "createdAt": "2026-12-21T11:00:00Z"},
        ]
        run2_lines = {"alice": 300}  # +600 XP -> 500 + 600 = 1,100 XP (beats bob ONLY if run 1 history was kept!)

        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                with patch.object(pet, "LEADERBOARD_LIMIT", 2), patch.object(pet.subprocess, "run", fake_git), \
                     patch("builtins.print"), patch.object(pet, "pet_archive", None), \
                     patch.dict(os.environ, {"GITHUB_REPOSITORY_OWNER": "owner"}):
                    Path("pet-issues.json").write_text(json.dumps(run1_issues), encoding="utf8")
                    pet.main(stats=lambda login, full=True: None, code=lambda login: run1_lines[login], since=lambda *a: 0, now=t0)
                    pub1 = json.loads(Path("images/pet-leaderboard.json").read_text(encoding="utf8"))
                    all1 = json.loads(Path("images/pet-leaderboard-all.json").read_text(encoding="utf8"))
                    self.assertEqual([e["login"] for e in pub1["entries"]], ["bob", "carol"])  # alice excluded from public cap
                    self.assertEqual([e["login"] for e in all1["entries"]], ["bob", "carol", "alice"])
                    for rel in ("images/pet.json", "images/pet-leaderboard.json", "images/pet-leaderboard-all.json"):
                        saved[rel] = Path(rel).read_bytes()

                    Path("pet-issues.json").write_text(json.dumps(run2_issues), encoding="utf8")
                    pet.main(stats=lambda login, full=True: None, code=lambda login: run2_lines[login], since=lambda *a: 0, now=t0 + 90_000)
                    pub2 = json.loads(Path("images/pet-leaderboard.json").read_text(encoding="utf8"))
            finally:
                os.chdir(cwd)
        self.assertEqual([e["login"] for e in pub2["entries"]], ["alice", "bob"])
        self.assertEqual(int(pub2["entries"][0]["total_xp"]), 1100)
        self.assertEqual(pub2["entries"][0]["visits"], 2)
        self.assertEqual(int(pub2["entries"][0]["best_xp"]), 600)

    def test_archive_outbox_never_writes_pre_publish_and_retries_after_neon_outage(self):
        import pet_archive
        t0 = pet.stamp_time("2026-12-20T12:00:00Z")
        saved, sent_batches = {}, []
        neon_up = [False]

        def fake_record(batch):
            sent_batches.append((neon_up[0], list(batch)))
            return neon_up[0]

        def fake_git(cmd, **kw):
            if cmd[:2] == ["git", "show"]:
                key = cmd[2].split(":", 1)[1]
                if key in saved:
                    return pet.subprocess.CompletedProcess(cmd, 0, saved[key], b"")
            return pet.subprocess.CompletedProcess(cmd, 128, b"", b"")

        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                Path("pet-issues.json").write_text(json.dumps([
                    {"number": 42, "title": "pet: feed", "author": {"login": "alice"}, "createdAt": "2026-12-20T10:00:00Z"},
                ]), encoding="utf8")
                with patch.object(pet.subprocess, "run", fake_git), patch("builtins.print"), \
                     patch.object(pet_archive, "record_visits", side_effect=fake_record), \
                     patch.object(pet, "pet_archive", pet_archive), \
                     patch.dict(os.environ, {"GITHUB_REPOSITORY_OWNER": "owner", "DATABASE_URL": "postgres://fake"}):
                    # Run 1: pet.main() enqueues visit #42 in pet.json WITHOUT calling Neon pre-publish
                    pet.main(stats=lambda login, full=True: None, since=lambda *a: 0, now=t0)
                    self.assertEqual(sent_batches, [])
                    st1 = json.loads(Path("images/pet.json").read_text(encoding="utf8"))
                    self.assertEqual([v["issue"] for v in st1["archive_queue"]], [42])
                    # Simulate Publish pet card succeeding, then post-publish flush failing (Neon down)
                    saved["images/pet.json"] = Path("images/pet.json").read_bytes()
                    self.assertFalse(pet_archive.flush_queue("images/pet.json"))
                    self.assertEqual(len(sent_batches), 1)
                    # Run 2: Neon recovers -> pet.main() replays committed queue from pet.json and clears it!
                    neon_up[0] = True
                    Path("pet-issues.json").write_text("[]", encoding="utf8")
                    pet.main(stats=lambda login, full=True: None, since=lambda *a: 0, now=t0 + 600)
                    st2 = json.loads(Path("images/pet.json").read_text(encoding="utf8"))
            finally:
                os.chdir(cwd)
        self.assertEqual(len(sent_batches), 2)
        self.assertTrue(sent_batches[1][0])
        self.assertEqual([v["issue"] for v in sent_batches[1][1]], [42])
        self.assertNotIn("archive_queue", st2)

    def test_pet_archive_records_and_rebuilds_safely(self):
        import pet_archive
        # No DATABASE_URL -> silent no-op
        with patch.dict(os.environ, {"DATABASE_URL": ""}, clear=False):
            self.assertFalse(pet_archive.record_visits([{"issue": 1, "login": "alice", "action": "feed",
                                                         "xp": "999", "treat": "🍕", "rank": "B", "visited_at": "2026-12-20T12:00:00Z"}]))
            self.assertIsNone(pet_archive.load_all_visits())
        # With mocked wakatime_archive.query -> sends schema + upsert and parses load_all_visits
        captured = []
        with patch.object(pet_archive.wakatime_archive, "query", side_effect=lambda stmts: (captured.append(stmts), [[] for _ in stmts])[1]), \
             patch("builtins.print"):
            ok = pet_archive.record_visits([{"issue": 51, "login": "alice", "action": "code",
                                             "xp": str(10**500), "treat": "🍝", "rank": "S", "visited_at": "2026-12-20T12:00:00Z"}])
        self.assertTrue(ok)
        self.assertEqual(len(captured), 1)
        self.assertIn("ON CONFLICT (issue_number) DO NOTHING", captured[0][-1][0])
        self.assertIn(str(10**500), captured[0][-1][1][0])

        rows = [["alice", str(10**500), "2026-12-20 12:00:00+00", "S"], ["bad", "not-int", "2026-12-20 12:00:00+00", None]]
        with patch.object(pet_archive.wakatime_archive, "query", return_value=[[], [], rows]):
            loaded = pet_archive.load_all_visits()
        self.assertEqual(loaded, [("alice", 10**500, pet.stamp_time("2026-12-20T12:00:00Z"), "S")])

        # load_recent_visits & load_top_visits query Neon with exact length-first decimal ordering,
        # keep 0-XP, fallback-snack, and legacy unmeasured visits in Latest, and exclude all three from Highest Pure XP
        visit_rows = [
            ["41", "hinatanguyen", "feed", "989", "🍕", "C", "2026-12-19 13:12:09+00", "1", "989"],
            ["14", "chuchoagaran", "play", "21", "🎾", "C", "2026-12-14 12:14:04+00", "1", "21"],
            ["99", "giant", "code", str(999 * 10**15_003), "🍝", "S", "2026-12-20 10:00:00+00", "1", str(999 * 10**15_003)],
            ["100", "zero-coder", "code", "0", "🍝", "C", "2026-12-20 11:00:00+00", "1", "0"],
            ["101", "snacker", "code", "5000", "🍕", "A", "2026-12-20 11:30:00+00", "1", "5000"],
            ["102", "legacy-boosted", "feed", "9000000", "🍕", "C", "2026-12-18 11:30:00+00", "1", None],
        ]
        sqls = []
        with patch.object(pet_archive.wakatime_archive, "query", side_effect=lambda stmts: (sqls.append(stmts), [[], [], visit_rows])[1]):
            recent = pet_archive.load_recent_visits(1000)
            top = pet_archive.load_top_visits(1000)
        self.assertIn("WHERE xp ~ '^(0|[1-9][0-9]*)$'", sqls[0][-1][0])
        self.assertIn("ORDER BY visited_at DESC, issue_number DESC", sqls[0][-1][0])
        self.assertEqual(sqls[0][-1][1], ["1000"])
        self.assertIn("WHERE xp ~ '^[1-9][0-9]*$'", sqls[1][-1][0])
        self.assertIn("AND pure_xp ~ '^[1-9][0-9]*$'", sqls[1][-1][0])
        self.assertIn("AND NOT (action = 'code' AND treat <> '' AND treat <> '🍝')", sqls[1][-1][0])
        self.assertIn("ORDER BY length(pure_xp) DESC, pure_xp DESC,", sqls[1][-1][0])
        self.assertIn("length(xp) DESC, xp DESC,", sqls[1][-1][0])
        self.assertEqual(sqls[1][-1][1], ["1000"])
        self.assertEqual([v["login"] for v in recent],
                         ["hinatanguyen", "chuchoagaran", "giant", "zero-coder", "snacker", "legacy-boosted"])
        self.assertEqual(recent[3]["xp"], 0)
        self.assertIsNone(recent[5]["pure_xp"])
        self.assertEqual([v["login"] for v in top], ["hinatanguyen", "chuchoagaran", "giant"])
        self.assertEqual(top[2]["xp"], 999 * 10**15_003)

    def test_recent_and_top_visits_cap_at_1000_and_merge_neon_without_duplicates(self):
        t0 = pet.stamp_time("2026-12-20T00:00:00Z")
        board_map = pet.load_leaderboard()
        many = [
            {"issue": i + 1, "login": f"dev-{i}", "action": "feed" if i % 2 == 0 else "code",
             "when": t0 + i * 60, "rank": "S" if i == 10 else "B+",
             "xp": 999 * 10**303 if i == 10 else (i + 1) * 100,
             "pure_xp": 999 * 10**303 if i == 10 else (i + 1) * 100,
             "treat": "🍕" if i % 2 == 0 else "🍝"}
            for i in range(1250)
        ]
        # Duplicate of issue 11 without issue number (e.g. from pet.json state["recent"]) must merge into 1 entry
        dup = ["dev-10", "feed", t0 + 10 * 60, None, 999 * 10**303, ""]
        merged = pet.merge_visits(many, [dup])
        self.assertEqual(len(merged), 1250)
        dumped = pet.dump_leaderboard(board_map, t0 + 999_999, limit=1000, top_visits=merged, recent_visits=merged)
        self.assertEqual(dumped["version"], 2)
        self.assertEqual(len(dumped["recent_visits"]), 1000)
        self.assertEqual(len(dumped["top_visits"]), 1000)
        self.assertEqual(dumped["recent_visits"][0]["login"], "dev-1249")
        self.assertEqual(dumped["top_visits"][0]["login"], "dev-10")
        self.assertEqual(dumped["top_visits"][0]["xp_text"], "999 Centillion")
        self.assertEqual(dumped["top_visits"][0]["rank"], "S")

    def test_fallback_snack_zero_xp_and_disjoint_migration_without_neon(self):
        # Devin Review regressions:
        # 1. Fallback snacks (pet: code with code=None) stay in Latest across publish+reload, never enter Highest XP.
        # 2. Zero-XP visits (pet: code with 0 public lines) enter Latest + archive queue, never Highest XP or totals.
        # 3. Disjoint legacy pet.json recent (10 low plays) + top (10 older high feeds) without Neon populate both lists.
        t0 = pet.stamp_time("2026-12-20T12:00:00Z")
        old_top = [[f"whale-{i}", "feed", t0 - 200_000 + i * 60, "A+", 50_000 + i * 100, "🍕", 1, 50_000 + i * 100] for i in range(10)]
        old_recent = [[f"player-{i}", "play", t0 - 10_000 + i * 60, "B", 10 + i, "🎾", 1, 10 + i] for i in range(10)]
        # Also test that a fallback snack saved in legacy recent never leaks into top_visits on migration
        old_state = dict(new_pet(), xp=1_000_000, feeds=10, plays=10, last_fed=t0 - 10_000, recent=old_recent, top=old_top)
        saved = {"images/pet.json": json.dumps(old_state).encode("utf8")}

        def fake_git(cmd, **kw):
            if cmd[:2] == ["git", "show"]:
                key = cmd[2].split(":", 1)[1]
                if key in saved:
                    return pet.subprocess.CompletedProcess(cmd, 0, saved[key], b"")
            return pet.subprocess.CompletedProcess(cmd, 128, b"", b"")

        # Run 1: upgrade from legacy pet.json + process a fallback snack AND a 0-XP code visit
        issues = [
            {"number": 70, "title": "pet: code", "author": {"login": "snacker"}, "createdAt": "2026-12-20T11:50:00Z"},
            {"number": 71, "title": "pet: code", "author": {"login": "newcomer"}, "createdAt": "2026-12-20T11:55:00Z"},
        ]
        codes = {"snacker": None, "newcomer": 0}
        high_stats = ("S", 0.5, [1000, 100, 50, 50, 500, 100], "full")

        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                Path("pet-issues.json").write_text(json.dumps(issues), encoding="utf8")
                with patch.object(pet.subprocess, "run", fake_git), patch("builtins.print"), \
                     patch.object(pet, "pet_archive", None), \
                     patch.dict(os.environ, {"GITHUB_REPOSITORY_OWNER": "owner"}):
                    pet.main(stats=lambda login, full=True: high_stats, code=lambda login: codes[login], since=lambda *a: 0, now=t0)
                    st1 = json.loads(Path("images/pet.json").read_text(encoding="utf8"))
                    lb1 = json.loads(Path("images/pet-leaderboard.json").read_text(encoding="utf8"))
                    for rel in ("images/pet.json", "images/pet-leaderboard.json", "images/pet-leaderboard-all.json"):
                        saved[rel] = Path(rel).read_bytes()
                    # Run 2: reload from published git snapshots with no new issues — both visits survive accurately
                    Path("pet-issues.json").write_text("[]", encoding="utf8")
                    pet.main(stats=lambda login, full=True: high_stats, code=lambda login: 0, since=lambda *a: 0, now=t0 + 600)
                    lb2 = json.loads(Path("images/pet-leaderboard.json").read_text(encoding="utf8"))
            finally:
                os.chdir(cwd)

        # Latest has all 22 visits: newcomer (0 XP) first, then snacker, then 10 recent plays, then 10 older high feeds!
        recent_logins = [r["login"] for r in lb1["recent_visits"]]
        self.assertEqual(len(recent_logins), 22)
        self.assertEqual(recent_logins[0], "newcomer")
        self.assertEqual(lb1["recent_visits"][0]["xp"], "0")
        self.assertEqual(recent_logins[1], "snacker")
        self.assertIn("whale-0", recent_logins)
        self.assertIn("player-0", recent_logins)
        # Highest XP has the 20 eligible visits (10 whales + 10 players), NEVER snacker or newcomer!
        top_logins = [r["login"] for r in lb1["top_visits"]]
        self.assertEqual(len(top_logins), 20)
        self.assertEqual(top_logins[0], "whale-9")
        self.assertIn("player-9", top_logins)
        self.assertNotIn("snacker", top_logins)
        self.assertNotIn("newcomer", top_logins)
        # Zero-XP newcomer stays out of cumulative entries, but IS queued for Neon archive so Latest reloads it
        self.assertNotIn("newcomer", [e["login"] for e in lb1["entries"]])
        self.assertEqual([(q["issue"], q["login"], q["xp"]) for q in st1["archive_queue"]],
                         [(70, "snacker", lb1["recent_visits"][1]["xp"]), (71, "newcomer", "0")])
        # Reload preserves exact Latest and Highest XP lists
        self.assertEqual([r["login"] for r in lb2["recent_visits"]], recent_logins)
        self.assertEqual([r["login"] for r in lb2["top_visits"]], top_logins)


class TestLuckyCritsAndActionPassives(unittest.TestCase):
    """Lucky crit/jackpot rolls and multi-workflow GitHub Actions passive XP."""

    DAY = 86400

    def test_roll_crit_tiers_thresholds_and_distribution(self):
        with patch.object(pet, "roll_crit", REAL_ROLL_CRIT):
            with patch.object(pet.random, "random", return_value=0.00005):
                self.assertEqual(pet.roll_crit(), ("🌌 Secret Ultra Lucky!", 240905))
            with patch.object(pet.random, "random", return_value=0.0005):
                self.assertEqual(pet.roll_crit(), ("🌈 Mythic Jackpot!", 1000))
            with patch.object(pet.random, "random", return_value=0.005):
                self.assertEqual(pet.roll_crit(), ("💥 Mega Crit!", 50))
            with patch.object(pet.random, "random", return_value=0.05):
                self.assertEqual(pet.roll_crit(), ("⚡ Lucky Crit!", 5))
            with patch.object(pet.random, "random", return_value=0.5):
                self.assertEqual(pet.roll_crit(), (None, 1))
            # Empirical distribution check across 50,000 rolls (covers 0.01% secret tier too!)
            rng = random.Random(2026)
            with patch.object(pet.random, "random", rng.random):
                counts = {1: 0, 5: 0, 50: 0, 1000: 0, 240905: 0}
                for _ in range(50_000):
                    _, mult = pet.roll_crit()
                    counts[mult] += 1
            self.assertGreater(counts[5], 4000)
            self.assertGreater(counts[50], 350)
            self.assertGreaterEqual(counts[1000], 25)
            self.assertGreaterEqual(counts[240905], 1)

    def test_visitor_crit_multiplies_xp_while_owner_and_dormant_never_crit(self):
        day0 = 20_000 * self.DAY
        who = stats("B+", 45.0, (3000, 50, 20, 50, 20, 5))
        # Visitor lands a Mega Crit (×50)
        s_norm = dict(new_pet(), xp=10_000, owner="wikiepeidia")
        s_crit = dict(new_pet(), xp=10_000, owner="wikiepeidia")
        pet.apply(s_norm, "alice", "feed", day0, who)
        with patch.object(pet, "roll_crit", return_value=("💥 Mega Crit!", 50)):
            reply = pet.apply(s_crit, "alice", "feed", day0, who)
        self.assertEqual(s_crit["xp"] - 10_000, 50 * (s_norm["xp"] - 10_000))
        self.assertIn("💥 Mega Crit!", reply)
        self.assertIn("| 💥 Mega Crit! Lucky roll! | ×50 |", reply)
        # crit=False (used by browser preview) stays deterministic even when roll_crit would trigger
        s_prev = dict(new_pet(), xp=10_000, owner="wikiepeidia")
        with patch.object(pet, "roll_crit", return_value=("🌈 Mythic Jackpot!", 1000)):
            pet.apply(s_prev, "alice", "feed", day0, who, crit=False)
        self.assertEqual(s_prev["xp"], s_norm["xp"])
        # Owner's own visit stays raw roll only (no crit!), and dormant pet stays 0 XP even on Mythic roll
        s_owner = dict(new_pet(), xp=10_000, owner="wikiepeidia")
        s_dorm = dict(new_pet(), xp=10_000, owner="wikiepeidia", decay=0, active_day=day0 // self.DAY - 11)
        with patch.object(pet, "roll_crit", return_value=("🌈 Mythic Jackpot!", 1000)):
            r_owner = pet.apply(s_owner, "wikiepeidia", "feed", day0, who)
            r_dorm = pet.apply(s_dorm, "alice", "feed", day0, who)
        self.assertEqual(s_owner["xp"], 10_010)
        self.assertNotIn("Mythic Jackpot", r_owner)
        self.assertEqual(s_dorm["xp"], 10_000)
        self.assertNotIn("Mythic Jackpot", r_dorm)

    def test_fetch_action_runs_counts_pet_yml_filters_failures_window_and_deduplicates(self):
        since = "2026-12-21T06:00:00Z"
        until = "2026-12-21T12:00:00Z"
        # Page 1 has 100 entries including pet.yml (now counted!) and an older completion (05:55);
        # page 2 has a long-running job that finished at 11:00!
        page1 = [
            {"id": 1, "path": ".github/workflows/ai-quote.yml", "conclusion": "success", "updated_at": "2026-12-21T11:30:00Z"},
            {"id": 2, "path": ".github/workflows/metrics.yml", "conclusion": "success", "updated_at": "2026-12-21T10:00:00Z"},
            {"id": 3, "path": ".github/workflows/pet.yml", "conclusion": "success", "updated_at": "2026-12-21T09:30:00Z"},  # self included!
            {"id": 30, "path": ".github/workflows/pet.yml@main", "conclusion": "success", "updated_at": "2026-12-21T09:35:00Z"},  # @ref self included!
            {"id": 4, "path": ".github/workflows/snake.yml", "conclusion": "failure", "updated_at": "2026-12-21T09:00:00Z"},  # failed excluded!
            {"id": 5, "path": ".github/workflows/pages.yml", "conclusion": "success", "updated_at": "2026-12-21T06:00:00Z"},  # <= since excluded!
            {"id": 6, "path": "dynamic/github-code-scanning/codeql", "conclusion": "success", "updated_at": "2026-12-21T12:00:00Z"},  # == until included!
        ] + [
            {"id": 1000 + i, "path": ".github/workflows/ai-quote.yml", "conclusion": "success", "updated_at": "2026-12-21T05:55:00Z"}
            for i in range(93)  # fills page 1 to 100 rows with out-of-window completions
        ]
        page2 = [
            {"id": 7, "path": ".github/workflows/slow-build.yml", "conclusion": "success", "updated_at": "2026-12-21T11:00:00Z"},  # late completion on page 2!
            {"id": 1, "path": ".github/workflows/ai-quote.yml", "conclusion": "success", "updated_at": "2026-12-21T11:30:00Z"},  # pagination-shift dup ID
        ]
        responses = {
            "repos/wikiepeidia/wikiepeidia/actions/runs?status=completed&per_page=100&page=1": {"workflow_runs": page1},
            "repos/wikiepeidia/wikiepeidia/actions/runs?status=completed&per_page=100&page=2": {"workflow_runs": page2},
            "repos/wikiepeidia/other-repo/actions/runs?status=completed&per_page=100&page=1": {
                "workflow_runs": [
                    {"id": 20, "path": ".github/workflows/ci.yml", "conclusion": "success", "updated_at": "2026-12-21T08:00:00Z"},
                ]
            },
        }
        days = {}
        count = pet.fetch_action_runs(
            "wikiepeidia", since, until,
            repos=["wikiepeidia/other-repo"],
            api=lambda path: responses[path],
            by_day=days,
        )
        # Counts #1 (ai-quote), #2 (metrics), #3 (pet.yml), #30 (pet.yml@main), #6 (codeql), #7 (page-2 slow-build), #20 (other-repo ci) = 7 runs
        self.assertEqual(count, 7)
        self.assertEqual(sum(days.values()), 7)
        # Without per-repo checkpoints, ANY failed repo (primary OR secondary) returns None so a shared window never skips runs
        self.assertIsNone(pet.fetch_action_runs("wikiepeidia", since, until, repos=[], api=lambda path: (_ for _ in ()).throw(RuntimeError("down"))))
        self.assertIsNone(pet.fetch_action_runs(
            "wikiepeidia", since, until,
            repos=["wikiepeidia/other-repo"],
            api=lambda path: (_ for _ in ()).throw(RuntimeError("502")) if "other-repo" in path else responses[path],
        ))
        # With opaque per-repo checkpoints: healthy primary pays & advances to 12:00, failed secondary pays 0 & stays at 06:00,
        # then next sweep at 18:00 recovers secondary's missed 08:00 run without double-counting primary!
        checkpoints = {}
        c1 = pet.fetch_action_runs(
            "wikiepeidia", since, until,
            repos=["wikiepeidia/other-repo"],
            api=lambda path: (_ for _ in ()).throw(RuntimeError("502")) if "other-repo" in path else responses[path],
            checkpoints=checkpoints,
        )
        self.assertEqual(c1, 6)  # only primary's 6 runs paid (including pet.yml)
        self.assertNotIn("other-repo", json.dumps(checkpoints))  # opaque hashed keys only!
        later = "2026-12-21T18:00:00Z"
        c2 = pet.fetch_action_runs(
            "wikiepeidia", until, later,
            repos=["wikiepeidia/other-repo"],
            api=lambda path: responses[path],
            checkpoints=checkpoints,
        )
        self.assertEqual(c2, 1)  # recovers secondary's missed 08:00 run (#20); primary's 06:00-12:00 runs are NOT double-counted!
        self.assertEqual(checkpoints, {})  # caught-up sparse retry map clears completely!
        # Budget cutoff mid-pagination pays 0 partial results and preserves the retry checkpoint
        ticks = iter([0.0, 0.0, 100.0])  # page 1 runs, page 2 exceeds budget
        cp_budget = {}
        self.assertIsNone(pet.fetch_action_runs(
            "wikiepeidia", since, until, repos=[],
            api=lambda path: responses[path],
            clock=lambda: next(ticks, 100.0),
            budget=10.0,
            checkpoints=cp_budget,
        ))
        # Devin Review regression: a repo failing past its 7-day checkpoint keeps its 7d-clamped retry window
        # instead of getting dropped by cleanup, so recovery still pays eligible runs inside the last 7 days!
        dec14_noon = "2026-12-14T12:00:00Z"
        dec21_18 = "2026-12-21T18:00:00Z"
        dec22_00 = "2026-12-22T00:00:00Z"
        other_key = pet._cache_hash("wikiepeidia:actions:wikiepeidia/other-repo")
        aged_cp = {other_key: dec14_noon}
        aged_responses = {
            "repos/wikiepeidia/wikiepeidia/actions/runs?status=completed&per_page=100&page=1": {"workflow_runs": []},
            "repos/wikiepeidia/other-repo/actions/runs?status=completed&per_page=100&page=1": {
                "workflow_runs": [
                    {"id": 99, "path": ".github/workflows/ci.yml", "conclusion": "success", "updated_at": "2026-12-20T15:00:00Z"},
                ]
            },
        }
        r_fail = pet.fetch_action_runs(
            "wikiepeidia", dec21_18, dec21_18,
            repos=["wikiepeidia/other-repo"],
            api=lambda path: (_ for _ in ()).throw(RuntimeError("502")) if "other-repo" in path else aged_responses[path],
            checkpoints=aged_cp,
        )
        self.assertEqual(r_fail, 0)
        self.assertEqual(aged_cp.get(other_key), "2026-12-14T18:00:00Z")  # clamped to 7d, NOT deleted!
        r_rec = pet.fetch_action_runs(
            "wikiepeidia", dec21_18, dec22_00,
            repos=["wikiepeidia/other-repo"],
            api=lambda path: aged_responses[path],
            checkpoints=aged_cp,
        )
        self.assertEqual(r_rec, 1)  # recovers Dec 20 run #99 cleanly!
        self.assertEqual(aged_cp, {})
        # Zero-width window returns 0 without API calls
        self.assertEqual(pet.fetch_action_runs("wikiepeidia", until, since, repos=[], api=lambda path: 1 / 0), 0)

    def test_action_passives_farm_xp_and_crit_without_preventing_pet_decay(self):
        day0 = 20_000 * self.DAY
        # Active pet earns passive Actions XP (including crits!) WITHOUT touching active_day/decay or exposing a public run counter
        state = dict(new_pet(), xp=100_000, owner="wikiepeidia", rank="B+", score=45.0,
                     seen=[3000, 50, 20, 50, 20, 5], decay=0, active_day=day0 // self.DAY)
        with patch.object(pet, "roll_crit", return_value=("⚡ Lucky Crit!", 5)):
            gained, label, mult = pet.grow_actions(state, 10, 45.0, now=day0 + self.DAY)
        self.assertGreater(gained, 0)
        self.assertEqual((label, mult), ("⚡ Lucky Crit!", 5))
        self.assertNotIn("actions_runs", state)
        # active_day did NOT advance, so going AFK 11 days still decays the pet to ×0.0 Dormant!
        self.assertEqual(state["active_day"], day0 // self.DAY)
        self.assertEqual(pet.current_decay(state, day0 + 11 * self.DAY), pet.DECAY_MAX)
        dormant_gain, _, _ = pet.grow_actions(state, 50, 45.0, now=day0 + 11 * self.DAY)
        self.assertEqual(dormant_gain, 0)

    def test_main_runs_action_passives_and_retries_checkpoint_on_api_failure(self):
        day0 = 20_000 * self.DAY
        checked = time.strftime(pet.STAMP, time.gmtime(day0 - 3 * 3600))
        saved_state = dict(new_pet(), xp=100_000, owner="wikiepeidia", rank="B+", score=45.0,
                           seen=[3000, 50, 20, 50, 20, 5], checked=checked, decay=-4, active_day=day0 // self.DAY)
        same_stats = lambda login, full=True: ("B+", 45.0, [3000, 50, 20, 50, 20, 5], "full")  # noqa: E731
        calls = []
        git_state = [json.dumps(saved_state).encode()]
        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                def fake_git(cmd, **kw):
                    if cmd[:2] == ["git", "show"] and cmd[2].endswith("pet.json"):
                        return pet.subprocess.CompletedProcess(cmd, 0, git_state[0], b"")
                    return pet.subprocess.CompletedProcess(cmd, 128, b"", b"")

                # 1) First rollout scan fails -> checked advances to day0, BUT actions_checked is persisted at `checked`!
                with patch.object(pet.subprocess, "run", side_effect=fake_git), patch("builtins.print"):
                    pet.main(stats=same_stats, since=lambda *a: 0, now=day0,
                             actions=lambda owner, s, u: (calls.append((s, u)), None)[1])
                    st_fail = json.loads(Path("images/pet.json").read_text(encoding="utf8"))
                self.assertEqual(st_fail["xp"], 100_000)
                self.assertEqual(st_fail["checked"], time.strftime(pet.STAMP, time.gmtime(day0)))
                self.assertEqual(st_fail["actions_checked"], checked)
                self.assertEqual(calls[0][0], checked)

                # 2) Next run 3h later loads st_fail -> scans from preserved `checked` (NOT day0!) and pays passive XP!
                git_state[0] = Path("images/pet.json").read_bytes()
                later = day0 + 3 * 3600
                with patch.object(pet.subprocess, "run", side_effect=fake_git), patch("builtins.print"):
                    pet.main(stats=same_stats, since=lambda *a: 0, now=later,
                             actions=lambda owner, s, u: (calls.append((s, u)), 8)[1])
                    st_ok = json.loads(Path("images/pet.json").read_text(encoding="utf8"))
            finally:
                os.chdir(cwd)
        self.assertEqual(calls[1], (checked, time.strftime(pet.STAMP, time.gmtime(later))))
        self.assertGreater(st_ok["xp"], 100_000)
        self.assertNotIn("actions_runs", st_ok)
        self.assertEqual(st_ok["actions_checked"], time.strftime(pet.STAMP, time.gmtime(later)))
        self.assertEqual(st_ok["decay"], -4)  # passive Actions runs never fake an active streak day!


class TestIdlerFullMode58(unittest.TestCase):
    """Issue #58: full GitHub activity XP, badges boost, secret ×240,905 crit, crit colors, and birthdate stages."""

    DAY = 86400

    def run_owner(self, saved, stats, since=None, *, now=None, issues=(), badges=None):
        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                with patch.object(pet.subprocess, "run") as run:
                    run.return_value.returncode = 0 if saved else 1
                    run.return_value.stdout = json.dumps(saved or {}).encode()
                    Path("pet-issues.json").write_text(json.dumps(issues), encoding="utf8")
                    pet.main(stats=stats, since=since, now=now, badges=(lambda _: {}) if badges is None else badges)
                return json.loads(Path("images/pet.json").read_text(encoding="utf8"))
            finally:
                os.chdir(cwd)

    def test_birthdate_ai_and_roblox_stages_render_exact_levels_and_icons(self):
        milestones = [
            (812_018, "812,018", "chuchoagaran", "png"),
            (1_682_017, "1,682,017", "howtokillothers", "png"),
            (2_962_021, "2,962,021", "GitHub Copilot", "svg+xml"),
            (3_042_025, "3,042,025", "OpenCode", "svg+xml"),
            (3_142_023, "3,142,023", "Claude Code", "svg+xml"),
            (6_122_023, "6,122,023", "Gemini", "svg+xml"),
            (26_112_016, "26,112,016", "wikiepeidia", "png"),
            (30_112_022, "30,112,022", "ChatGPT Codex", "svg+xml"),
        ]
        for lv, label, name, kind in milestones:
            with self.subTest(name=name):
                self.assertEqual(pet.stage(lv)[1], name)
                svg = pet.render(dict(new_pet(), xp=10 * lv * lv), 0)
                ET.fromstring(svg)
                self.assertIn(f"{name} · level {label}", svg)
                self.assertIn(f"href=\"data:image/{kind};base64,", svg)

    def test_secret_ultra_lucky_crit_and_card_crit_colors_and_archive_roundtrip(self):
        import pet_archive
        day0 = 20_000 * self.DAY
        who = stats("B+", 45.0, (3000, 50, 20, 50, 20, 5))
        state = dict(new_pet(), xp=10_000, owner="wikiepeidia")
        tiers = [
            ("lucky_dev", "⚡ Lucky Crit!", 5, "lucky"),
            ("mega_dev", "💥 Mega Crit!", 50, "mega"),
            ("mythic_dev", "🌈 Mythic Jackpot!", 1000, "mythic"),
            ("ultra_dev", "🌌 Secret Ultra Lucky!", 240905, "ultra"),
        ]
        for i, (login, label, mult, style) in enumerate(tiers):
            self.assertEqual(pet.crit_style(mult), style)
            with patch.object(pet, "roll_crit", return_value=(label, mult)):
                reply = pet.apply(state, login, "feed", day0 + i * 60, who)
            self.assertIn(label, reply)
            self.assertIn(f"×{mult:,}", reply)
            self.assertEqual(state["recent"][0][6], mult)
        svg = pet.render(state, day0 + 600)
        ET.fromstring(svg)
        for style in ("lucky", "mega", "mythic", "ultra"):
            self.assertIn(f"crit-{style}", svg)
            self.assertIn(f"tile-{style}", svg)
        self.assertIn('id="ultra-stroke"', svg)
        self.assertIn("ultra-star", svg)
        # Normal non-crit visits keep crit=1, stay plain diff-add, and never emit crit/ultra defs
        plain_state = dict(new_pet(), xp=10_000, owner="wikiepeidia")
        pet.apply(plain_state, "plain_dev", "feed", day0 + 900, who)
        self.assertEqual(pet._clean_crit(plain_state["recent"][0][6] if len(plain_state["recent"][0]) > 6 else 1), 1)
        self.assertEqual(pet.crit_style(1), "")
        plain_svg = pet.render(plain_state, day0 + 900)
        plain_body = plain_svg.split("</style>", 1)[1]
        for token in ("tile-lucky", "tile-mega", "tile-mythic", "tile-ultra", 'id="ultra-stroke"', "ultra-star"):
            self.assertNotIn(token, plain_body)
        # Neon pet_archive carries the `crit` column cleanly through schema, upsert, and loaders
        schema_sql = "\n".join(pet_archive.SCHEMA)
        self.assertIn("crit integer NOT NULL DEFAULT 1", schema_sql)
        self.assertIn("ADD COLUMN IF NOT EXISTS crit", schema_sql)
        rows = [(42, "ultra_dev", "feed", "99999999", "🍕", "B+", "2026-12-22T00:00:00Z", 240905)]
        parsed = pet_archive._rows_to_visits(rows)
        self.assertEqual(parsed[0]["crit"], 240905)
        self.assertEqual(parsed[0]["login"], "ultra_dev")

    def test_github_badges_fetch_boost_card_and_30_day_public_sponsor_expiry(self):
        class FakeResp:
            def __init__(self, body, status=200):
                self.body, self.status = body.encode("utf8"), status
            def read(self):
                return self.body
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False

        html_with_sponsor = """<html><body>
          <a href="/wikiepeidia?achievement=pair-extraordinaire&amp;tab=achievements"><span class="achievement-tier-label">x2</span></a>
          <a href="/wikiepeidia?achievement=pull-shark&amp;tab=achievements"><span class="achievement-tier-label">x2</span></a>
          <a href="/wikiepeidia?achievement=quickdraw&amp;tab=achievements"></a>
          <a href="/wikiepeidia?achievement=yolo&amp;tab=achievements"></a>
          <a href="/wikiepeidia?achievement=public-sponsor&amp;tab=achievements"></a>
          <a href="/wikiepeidia?achievement=pair-extraordinaire&amp;tab=achievements"><span class="achievement-tier-label">x2</span></a>
        </body></html>"""
        html_expired = html_with_sponsor.replace("public-sponsor", "gone-placeholder").replace('?achievement=gone-placeholder&amp;tab=achievements', '')
        got = pet.fetch_badges("wikiepeidia", opener=lambda req, timeout=15: FakeResp(html_with_sponsor))
        self.assertEqual(got, {"pair-extraordinaire": 2, "pull-shark": 2, "quickdraw": 1, "yolo": 1, "public-sponsor": 1})
        # Exact integer bonus: 1.00 + 3.00 (pair x2) + 4.00 (pull-shark x2) + 0.25 (quickdraw) + 0.25 (yolo) + 2.50 (sponsor) = ×11.00
        self.assertEqual(pet.badges_bonus_num(got), 1100)
        self.assertEqual(pet.badges_bonus_text(got), "×11.00")
        # Permanent-only (after 30-day Public Sponsor expires): ×8.50
        expired = pet.fetch_badges("wikiepeidia", opener=lambda req, timeout=15: FakeResp(html_expired))
        self.assertEqual(expired, {"pair-extraordinaire": 2, "pull-shark": 2, "quickdraw": 1, "yolo": 1})
        self.assertEqual(pet.badges_bonus_text(expired), "×8.50")
        # Difficulty-calibrated tier jumps (Pull Shark 2/16/128/1024 -> +1/+4/+16/+64x, Starstruck Gold 4096 stars -> +200x, Mars -> +100x)
        self.assertEqual(pet.badges_bonus_text({"pull-shark": 1}), "×2.00")
        self.assertEqual(pet.badges_bonus_text({"pull-shark": 2}), "×5.00")
        self.assertEqual(pet.badges_bonus_text({"pull-shark": 3}), "×17.00")
        self.assertEqual(pet.badges_bonus_text({"pull-shark": 4}), "×65.00")
        self.assertEqual(pet.badges_bonus_text({"starstruck": 4}), "×201.00")
        self.assertEqual(pet.badges_bonus_text({"mars-2020-contributor": 1}), "×101.00")
        html_medals = """<html><body>
          <a href="/pro?achievement=pull-shark&amp;tab=achievements"><img src="/assets/pull-shark-silver-a1b2c3d4.png"/></a>
          <a href="/pro?achievement=starstruck&amp;tab=achievements"><img src="/assets/starstruck-gold-a35e077693cc.png"/></a>
        </body></html>"""
        self.assertEqual(pet.fetch_badges("pro", opener=lambda req, timeout=15: FakeResp(html_medals)),
                         {"pull-shark": 3, "starstruck": 4})
        # Outage (HTTP 503), network error, unexpected HTML, or malformed login returns None (preserve cached!)
        self.assertIsNone(pet.fetch_badges("wikiepeidia", opener=lambda req, timeout=15: FakeResp("down", 503)))
        self.assertIsNone(pet.fetch_badges("wikiepeidia", opener=lambda req, timeout=15: (_ for _ in ()).throw(TimeoutError())))
        self.assertIsNone(pet.fetch_badges("wikiepeidia", opener=lambda req, timeout=15: FakeResp("<html>rate limit</html>")))
        self.assertIsNone(pet.fetch_badges("bad/login?x=1"))
        # Valid HTTP 200 achievements page with zero badges returns {}
        self.assertEqual(pet.fetch_badges("newbie", opener=lambda req, timeout=15: FakeResp("<html>?tab=achievements none</html>")), {})

        # Lifecycle in pet.main(): Day 0 earns sponsor (×11.00), Day 15 outage preserves ×11.00,
        # Day 31 sponsor expires cleanly -> ×8.50 without losing any XP!
        day0 = 20_000 * self.DAY
        owner_stats = lambda login, full=True: ("B+", 45.0, [3000, 50, 20, 50, 20, 5], "full")  # noqa: E731
        st0 = self.run_owner(None, owner_stats, lambda *a: 0, now=day0, badges=lambda _: got)
        self.assertEqual(st0["badges"], got)
        self.assertEqual(st0["board"]["badges_bonus"], "×11.00")
        st_outage = self.run_owner(st0, owner_stats, lambda *a: 0, now=day0 + 15 * self.DAY, badges=lambda _: None)
        self.assertEqual(st_outage["badges"], got)  # outage preserved cached badges!
        st_exp = self.run_owner(st_outage, owner_stats, lambda *a: 0, now=day0 + 31 * self.DAY, badges=lambda _: expired)
        self.assertEqual(st_exp["badges"], expired)
        self.assertEqual(st_exp["board"]["badges_bonus"], "×8.50")
        self.assertEqual(st_exp["xp"], st0["xp"])
        svg = pet.render(st_exp, day0 + 31 * self.DAY)
        ET.fromstring(svg)
        # GitHub badges boost folds directly into the XP multiplier tile (no separate card strip)
        expected_mult = pet.times(pet.multiplier(st_exp["score"], st_exp["seen"]) * 850 / 100)
        self.assertIn(f">{expected_mult}<", svg)
        self.assertNotIn("GitHub badges", svg)
        self.assertNotIn("badges-strip", svg)

    def test_extra_github_activities_survive_stats_failure_and_never_fake_streak(self):
        day0 = 20_000 * self.DAY
        # 1) Untimestamped extra activities pay XP at current_decay without advancing active_day/decay:
        #    a 23:55 UTC Monday release picked up at 00:23 UTC Tuesday never fakes a Tuesday streak day,
        #    and a dormant pet stays dormant (0 XP).
        dormant = dict(new_pet(), xp=10_000, owner="wikiepeidia", rank="B+", score=45.0,
                       seen=[100, 5, 2, 1, 1, 1], decay=0, active_day=day0 // self.DAY - 11)
        self.assertEqual(pet.grow_extras(dormant, 50, 45.0, now=day0), 0)
        self.assertEqual(pet.current_decay(dormant, day0), pet.DECAY_MAX)
        active = dict(new_pet(), xp=10_000, owner="wikiepeidia", rank="B+", score=45.0,
                      seen=[100, 5, 2, 1, 1, 1], decay=-3, active_day=day0 // self.DAY)
        gained = pet.grow_extras(active, 12, 45.0, now=day0 + self.DAY + 23 * 60)
        self.assertGreater(gained, 0)
        self.assertEqual((active["decay"], active["active_day"]), (-3, day0 // self.DAY))

        # 2) Devin Review regression (Thread #2): when owner stats fail (`mine is None`), the published cache
        #    keeps the previous settled `extras_count` so recovery on the next sweep still pays the unpaid delta!
        saved_pet = dict(active, checked=time.strftime(pet.STAMP, time.gmtime(day0)))
        saved_cache = {"version": 2, "done": True, "owner": "wikiepeidia", "added": 100, "removed": 20, "stars": 1,
                       "extras_count": 10, "tips": {}, "oids": []}
        bumped_cache = dict(saved_cache, extras_count=11)
        owner_stats = lambda login, full=True: ("B+", 45.0, [100, 5, 2, 1, 1, 1], "full")  # noqa: E731
        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                stored = {"pet": json.dumps(saved_pet).encode(), "cache": json.dumps(saved_cache).encode()}

                def fake_git(cmd, **kw):
                    if cmd[:2] == ["git", "show"] and cmd[2].endswith("pet.json"):
                        return pet.subprocess.CompletedProcess(cmd, 0, stored["pet"], b"")
                    if cmd[:2] == ["git", "show"] and cmd[2].endswith("pet-lines-cache.json"):
                        return pet.subprocess.CompletedProcess(cmd, 0, stored["cache"], b"")
                    return pet.subprocess.CompletedProcess(cmd, 128, b"", b"")

                # Sweep A: stats(owner) fails -> 0 XP paid AND cache keeps settled baseline 10 (NOT 11!)
                base_xp = active["xp"]
                with patch.object(pet.subprocess, "run", side_effect=fake_git), patch("builtins.print"):
                    pet.main(stats=lambda *a, **kw: None, since=lambda *a: 0, now=day0 + 3600,
                             lines=lambda owner, prev: ([100, 20], dict(bumped_cache)), actions=lambda *a: 0, badges=lambda _: {})
                st_fail = json.loads(Path("images/pet.json").read_text(encoding="utf8"))
                cache_fail = json.loads(Path("images/pet-lines-cache.json").read_text(encoding="utf8"))
                self.assertEqual(st_fail["xp"], base_xp)
                self.assertEqual(cache_fail["extras_count"], 10)
                self.assertNotIn("releases", json.dumps(cache_fail))
                self.assertNotIn("deployments", json.dumps(cache_fail))

                # Sweep B: stats(owner) recovers with unchanged total 11 -> pays delta 11 - 10 = 1 and settles 11!
                stored["pet"] = Path("images/pet.json").read_bytes()
                stored["cache"] = Path("images/pet-lines-cache.json").read_bytes()
                with patch.object(pet.subprocess, "run", side_effect=fake_git), patch("builtins.print"):
                    pet.main(stats=owner_stats, since=lambda *a: 0, now=day0 + 7200,
                             lines=lambda owner, prev: ([100, 20], dict(bumped_cache)), actions=lambda *a: 0, badges=lambda _: {})
                st_ok = json.loads(Path("images/pet.json").read_text(encoding="utf8"))
                cache_ok = json.loads(Path("images/pet-lines-cache.json").read_text(encoding="utf8"))
                self.assertGreater(st_ok["xp"], base_xp)
                self.assertEqual(cache_ok["extras_count"], 11)

                # Sweep C: repeat with 11 -> pays 0 XP (no double-pay)
                stored["pet"] = Path("images/pet.json").read_bytes()
                stored["cache"] = Path("images/pet-lines-cache.json").read_bytes()
                with patch.object(pet.subprocess, "run", side_effect=fake_git), patch("builtins.print"):
                    pet.main(stats=owner_stats, since=lambda *a: 0, now=day0 + 10800,
                             lines=lambda owner, prev: ([100, 20], dict(bumped_cache)), actions=lambda *a: 0, badges=lambda _: {})
                st_again = json.loads(Path("images/pet.json").read_text(encoding="utf8"))
                self.assertEqual(st_again["xp"], st_ok["xp"])
            finally:
                os.chdir(cwd)

    def test_deleted_release_never_cancels_new_comment_with_private_neon_baselines(self):
        # Devin Review Thread #5 regression: deleting 1 release (10->9) while posting 1 new PR/issue comment (20->21)
        # keeps the raw sum at 30, yet private per-category Neon baselines still award XP for the new comment without
        # leaking any category breakdown into public images/pet-lines-cache.json!
        import pet_archive
        day0 = 20_000 * self.DAY
        saved_pet = dict(new_pet(), xp=50_000, owner="wikiepeidia", rank="B+", score=45.0,
                         seen=[100, 5, 2, 1, 1, 1], decay=-2, active_day=day0 // self.DAY,
                         checked=time.strftime(pet.STAMP, time.gmtime(day0)))
        saved_cache = {"version": 2, "done": True, "owner": "wikiepeidia", "added": 100, "removed": 20, "stars": 1,
                       "extras_count": 30, "tips": {}, "oids": []}
        neon_store = {"releases": 10, "issue_comments": 20, "deployments": 0, "tags": 0, "packages": 0,
                      "milestones": 0, "forks": 0, "watchers": 0, "merged_prs": 0, "commit_comments": 0,
                      "discussions": 0, "discussion_comments": 0, "gists": 0, "gist_comments": 0,
                      "projects_v2": 0, "contributed_repos": 0}
        # Live scan: 1 release deleted (10->9), 1 new PR/issue comment (20->21), 2 new PR preview deployments (0->2),
        # 1 new tag (0->1), 1 new merged PR (0->1) -> independent positive deltas = 0 + 1 + 2 + 1 + 1 = 5!
        def fake_gql(query, *variables):
            if "organizations(" in query:
                return {"viewer": {"organizations": {"pageInfo": {"hasNextPage": False}, "nodes": []}}}
            if "viewer {" in query:
                return {
                    "viewer": {
                        "id": "VID", "login": "wikiepeidia",
                        "mergedPrs": {"totalCount": 1}, "commitComments": {"totalCount": 0},
                        "repositoryDiscussions": {"totalCount": 0}, "repositoryDiscussionComments": {"totalCount": 0},
                        "issueComments": {"totalCount": 21}, "gists": {"totalCount": 0}, "gistComments": {"totalCount": 0},
                        "projectsV2": {"totalCount": 0}, "repositoriesContributedTo": {"totalCount": 0},
                        "repositories": {"pageInfo": {"hasNextPage": False}, "nodes": [{
                            "nameWithOwner": "wikiepeidia/wikiepeidia", "viewerPermission": "ADMIN",
                            "stargazerCount": 1, "pushedAt": "2026-12-22T00:00:00Z",
                            "releases": {"totalCount": 9}, "deployments": {"totalCount": 2},
                            "tags": {"totalCount": 1}, "packages": {"totalCount": 0},
                            "milestones": {"totalCount": 0}, "forks": {"totalCount": 0}, "watchers": {"totalCount": 0},
                            "refs": {"pageInfo": {"hasNextPage": False}, "nodes": []},
                        }]},
                    }
                }
            return {"repository": {"object": {"history": {"pageInfo": {"hasNextPage": False}, "nodes": []}}}}

        owner_stats = lambda login, full=True: ("B+", 45.0, [100, 5, 2, 1, 1, 1], "full")  # noqa: E731
        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                def fake_git(cmd, **kw):
                    if cmd[:2] == ["git", "show"] and cmd[2].endswith("pet.json"):
                        return pet.subprocess.CompletedProcess(cmd, 0, json.dumps(saved_pet).encode(), b"")
                    if cmd[:2] == ["git", "show"] and cmd[2].endswith("pet-lines-cache.json"):
                        return pet.subprocess.CompletedProcess(cmd, 0, json.dumps(saved_cache).encode(), b"")
                    return pet.subprocess.CompletedProcess(cmd, 128, b"", b"")

                orig_fetch = pet.fetch_code_lines

                def wrapped_fetch(owner, prev, *, repo_out=None, extras_out=None):
                    return orig_fetch(owner, prev, graphql=fake_gql, repo_out=repo_out, extras_out=extras_out)

                with patch.object(pet.subprocess, "run", side_effect=fake_git), \
                        patch.object(pet, "fetch_code_lines", wrapped_fetch), \
                        patch.object(pet_archive, "load_baselines", return_value=dict(neon_store)), \
                        patch.object(pet_archive, "load_recent_visits", return_value=None), \
                        patch.object(pet_archive, "load_top_visits", return_value=None), \
                        patch("builtins.print"):
                    pet.main(stats=owner_stats, since=lambda *a: 0, now=day0 + 3600,
                             lines=wrapped_fetch, actions=lambda *a: 0, badges=lambda _: {})
                st = json.loads(Path("images/pet.json").read_text(encoding="utf8"))
                pub_cache = Path("images/pet-lines-cache.json").read_text(encoding="utf8")
                priv_baselines = json.loads(Path("pet-baselines.json").read_text(encoding="utf8"))
            finally:
                os.chdir(cwd)
        # Paid effort-weighted per-type deltas (1 comment=3 + 2 deployments=40 + 1 tag=8 + 1 merged PR=13 = 64 units)
        # even though releases dropped 10->9!
        expected_xp = 50_000 + pet.gain(3 + 2 * 20 + 8 + 13, pet.multiplier(45.0, [100, 5, 2, 1, 1, 1]), pet.level(50_000), -2, [100, 20])
        self.assertEqual(st["xp"], expected_xp)
        self.assertEqual(priv_baselines["releases"], 10)  # monotonic high-water mark preserved!
        self.assertEqual(priv_baselines["issue_comments"], 21)
        self.assertEqual(priv_baselines["deployments"], 2)
        self.assertEqual(priv_baselines["tags"], 1)
        self.assertEqual(priv_baselines["merged_prs"], 1)
        self.assertNotIn("releases", pub_cache)
        self.assertNotIn("deployments", pub_cache)
        self.assertNotIn("merged_prs", pub_cache)
        # Verify workflow flushes pet-baselines.json to Neon after publish and never copies it into publish/
        workflow = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "pet.yml").read_text(encoding="utf8")
        self.assertIn("--baselines pet-baselines.json", workflow)
        self.assertNotIn("cp pet-baselines.json", workflow)
        self.assertIn("CREATE TABLE IF NOT EXISTS pet_baselines", "\n".join(pet_archive.SCHEMA))

    def test_handmade_meme_logo_stages_render_compact_png_icons(self):
        memes = [
            (1_969, "SAM SunG"), (1_984, "D E LL"), (1_985, "TOSHIBA Leading Inovation"),
            (1_986, "GIGA BYTE"), (1_996, "SONY VAIO"), (1_998, "VMware VM"),
            (1_999, "Windows NT 5.0"), (2_000, "Windows 2000 Beta 3"), (2_002, "HP Compaq"),
            (2_007, "DELL VOSTRO"), (2_020, "MSI pc+laptop c- 2020"),
            (10_240, "Windows 10 PRO Micro Soft"), (1_011_984, "METHLAB"),
        ]
        for lv, name in memes:
            with self.subTest(name=name):
                self.assertEqual(pet.stage(lv)[1], name)
                svg = pet.render(dict(new_pet(), xp=10 * lv * lv), 0)
                ET.fromstring(svg)
                self.assertIn(f"{name} · level {pet.level_number(lv)}", svg)
                m = re.search(r'<image class="pet"[^>]* href="data:image/png;base64,([^"]+)"/>', svg)
                self.assertIsNotNone(m)
                self.assertLess(len(base64.b64decode(m[1])), 5_000)

    def test_missing_read_project_scope_never_blocks_code_lines_or_extras(self):
        # Devin Review Thread #6 regression: a token lacking `read:project` raises on VIEWER_PROJECTS_QUERY,
        # yet code lines and all other 15 GitHub/PR activity counters still succeed cleanly!
        def gql_without_project_scope(query, *variables):
            if "projectsV2" in query:
                raise RuntimeError("Your token has not been granted the required scopes (read:project)")
            if "organizations(" in query:
                return {"viewer": {"organizations": {"pageInfo": {"hasNextPage": False}, "nodes": []}}}
            if "viewer {" in query:
                return {
                    "viewer": {
                        "id": "VID", "login": "wikiepeidia",
                        "mergedPrs": {"totalCount": 12}, "commitComments": {"totalCount": 2},
                        "repositoryDiscussions": {"totalCount": 3}, "repositoryDiscussionComments": {"totalCount": 4},
                        "issueComments": {"totalCount": 25}, "gists": {"totalCount": 1}, "gistComments": {"totalCount": 0},
                        "repositoriesContributedTo": {"totalCount": 7},
                        "repositories": {"pageInfo": {"hasNextPage": False}, "nodes": [{
                            "nameWithOwner": "wikiepeidia/wikiepeidia", "viewerPermission": "ADMIN",
                            "stargazerCount": 10, "pushedAt": "2026-12-22T00:00:00Z",
                            "releases": {"totalCount": 2}, "deployments": {"totalCount": 8},
                            "tags": {"totalCount": 5}, "packages": {"totalCount": 1},
                            "milestones": {"totalCount": 0}, "forks": {"totalCount": 1}, "watchers": {"totalCount": 2},
                            "refs": {"pageInfo": {"hasNextPage": False}, "nodes": [{"name": "main", "target": {"oid": "tip1"}}]},
                        }]},
                    }
                }
            return {"repository": {"object": {"history": {"pageInfo": {"hasNextPage": False}, "nodes": [
                {"oid": "c1", "additions": 400, "deletions": 50, "parents": {"totalCount": 1}},
            ]}}}}

        extras_out = {}
        with patch("builtins.print"):
            lines_pair, cache = pet.fetch_code_lines("wikiepeidia", None, graphql=gql_without_project_scope, extras_out=extras_out)
        self.assertEqual(lines_pair, [400, 50])
        self.assertEqual(extras_out["projects_v2"], 0)
        self.assertEqual(extras_out["merged_prs"], 12)
        self.assertEqual(extras_out["deployments"], 8)
        self.assertEqual(extras_out["tags"], 5)
        self.assertEqual(cache["extras_count"], sum(extras_out.values()))

    def test_code_feeding_is_classified_as_fed_and_updates_last_fed(self):
        state = new_pet()
        reply = pet.apply(state, "alice", "code", 123456, stats("B+", 45.0), 500)
        self.assertEqual((state["feeds"], state["plays"]), (1, 0))
        self.assertEqual(state["last_fed"], 123456)
        self.assertEqual(state["recent"][0][1], "code")
        self.assertEqual(state["recent"][0][5], "🍝")
        self.assertIn("🍝 You fed the pet 500 lines of code", reply)


class TestContribDrivenPetBoost(unittest.TestCase):
    """Background contribution-momentum Pet boost growth (streak, record-breaking, 365d avg, 30d heatmap)."""

    DAY = 86400

    def test_contribution_metrics_tracks_streak_record_margin_30d_and_avg_365(self):
        from datetime import date, timedelta
        joined = date(2026, 1, 1)
        # Old record: 16 days (Jan 1..Jan 16)
        history = {joined + timedelta(days=i): 5 for i in range(16)}
        # New active run: starting Feb 1
        run2 = date(2026, 2, 1)
        for i in range(10):
            history[run2 + timedelta(days=i)] = 10
        # 10/16: chasing old 16d record
        m10 = pa.contribution_metrics(history, joined, run2 + timedelta(days=9))
        self.assertEqual((m10["current"], m10["longest"], m10["prev_longest"], m10["record"]), (10, 16, 16, False))
        # 16/16: tied old record (not strictly beaten yet)
        for i in range(10, 16):
            history[run2 + timedelta(days=i)] = 10
        m16 = pa.contribution_metrics(history, joined, run2 + timedelta(days=15))
        self.assertEqual((m16["current"], m16["longest"], m16["prev_longest"], m16["record"]), (16, 16, 16, False))
        # 17/16: beat record! prev_longest stays 16
        history[run2 + timedelta(days=16)] = 12
        m17 = pa.contribution_metrics(history, joined, run2 + timedelta(days=16))
        self.assertEqual((m17["current"], m17["longest"], m17["prev_longest"], m17["record"]), (17, 17, 16, True))
        # Next morning (day 18, 0 commits so far today): yesterday's record run and prev_longest=16 stay intact!
        m17_morning = pa.contribution_metrics(history, joined, run2 + timedelta(days=17))
        self.assertEqual((m17_morning["current"], m17_morning["longest"], m17_morning["prev_longest"], m17_morning["record"]),
                         (17, 17, 16, True))
        # Missed all of day 18 -> day 19 morning resets current to 0 and locks prev_longest=17
        m_missed = pa.contribution_metrics(history, joined, run2 + timedelta(days=18))
        self.assertEqual((m_missed["current"], m_missed["longest"], m_missed["prev_longest"], m_missed["record"]),
                         (0, 17, 17, False))
        # Huge & corrupt values never crash (overflow-safe)
        huge_m = pa.contribution_metrics({joined: 10**500, joined + timedelta(days=1): True}, joined, joined + timedelta(days=1))
        self.assertEqual(huge_m["total"], 10**500)
        self.assertGreater(huge_m["avg_365"], 0)
        self.assertGreater(pet.contrib_boost_bonus(huge_m), 0)
        self.assertLessEqual(pet.contrib_boost_bonus(huge_m), pet.MAX_CONTRIB_BOOST_BONUS)

    def test_contrib_boost_bonus_scales_monotonically_across_all_four_signals(self):
        base = {"current": 0, "longest": 0, "prev_longest": 0, "record": False, "active_30": 0, "sum_30": 0, "avg_365": 0.0}
        self.assertEqual(pet.contrib_boost_bonus(base), 0)
        self.assertEqual(pet.contrib_boost_bonus(None), 0)

        # 1. Longer contribution streak rises monotonically
        streak_vals = [pet.contrib_boost_bonus(dict(base, current=d, longest=1000, prev_longest=1000))
                       for d in (0, 2, 4, 10, 16, 30, 100, 365)]
        self.assertEqual(streak_vals, sorted(streak_vals))
        self.assertLess(streak_vals[0], streak_vals[-1])

        # 2. Record chase -> tie -> beat -> continuing past old 16d record rises monotonically
        rec_seq = [
            dict(base, current=5, longest=16, prev_longest=16, record=False),   # <50%
            dict(base, current=10, longest=16, prev_longest=16, record=False),  # >=50% chase
            dict(base, current=16, longest=16, prev_longest=16, record=False),  # tied
            dict(base, current=17, longest=17, prev_longest=16, record=True),   # beat by 1d
            dict(base, current=20, longest=20, prev_longest=16, record=True),   # beat by 4d
            dict(base, current=25, longest=25, prev_longest=16, record=True),   # beat by 9d
            dict(base, current=41, longest=41, prev_longest=16, record=True),   # beat by 25d
        ]
        rec_vals = [pet.contrib_boost_bonus(m) for m in rec_seq]
        self.assertEqual(rec_vals, sorted(rec_vals))
        for prev, nxt in zip(rec_vals, rec_vals[1:]):
            self.assertLess(prev, nxt)

        # 3. Rolling 365-day daily average rises monotonically
        avg_vals = [pet.contrib_boost_bonus(dict(base, avg_365=v)) for v in (0.5, 1.5, 4.0, 7.82, 20.0, 64.0)]
        self.assertEqual(avg_vals, sorted(avg_vals))
        for prev, nxt in zip(avg_vals, avg_vals[1:]):
            self.assertLess(prev, nxt)

        # 4. Last 30-day heatmap consistency + intensity rise monotonically
        act_vals = [pet.contrib_boost_bonus(dict(base, active_30=a)) for a in (5, 12, 22, 27, 30)]
        self.assertEqual(act_vals, sorted(act_vals))
        for prev, nxt in zip(act_vals, act_vals[1:]):
            self.assertLess(prev, nxt)
        heat_vals = [pet.contrib_boost_bonus(dict(base, sum_30=s)) for s in (60, 150, 300, 600, 1200)]
        self.assertEqual(heat_vals, sorted(heat_vals))
        for prev, nxt in zip(heat_vals, heat_vals[1:]):
            self.assertLess(prev, nxt)

        # Realistic @wikiepeidia snapshot (10/16 streak, 27/30 INFERNO with dark squares, 7.82/day avg)
        wiki = {"current": 10, "longest": 16, "prev_longest": 16, "record": False,
                "active_30": 27, "sum_30": 250, "heat_darkness_30": 60, "heat_type": "INFERNO", "avg_365": 7.82}
        self.assertEqual(pet.contrib_boost_bonus(wiki), 24)  # 6 (streak) + 3 (50%+ chase) + 3 (avg) + 5 (INFERNO) + 5 (darkness) + 2 (volume)
        # 0/16 -> normal 0 bonus; 3/16 < 10/16 < 16/16 << 17/17 (record breaker jumps sharply!)
        s0 = pet.contrib_boost_bonus(dict(base, current=0, longest=16, prev_longest=16))
        s3 = pet.contrib_boost_bonus(dict(base, current=3, longest=16, prev_longest=16))
        s10 = pet.contrib_boost_bonus(dict(base, current=10, longest=16, prev_longest=16))
        s16 = pet.contrib_boost_bonus(dict(base, current=16, longest=16, prev_longest=16))
        s17 = pet.contrib_boost_bonus(dict(base, current=17, longest=17, prev_longest=16, record=True))
        self.assertEqual(s0, 0)
        self.assertLess(s0, s3)
        self.assertLess(s3, s10)
        self.assertLess(s10, s16)
        self.assertGreaterEqual(s17 - s16, 5)  # beating 16/16 -> 17/17 surges strongly!
        # Darker 5-level heatmap squares beat lighter squares with the same active days & volume
        pale = pet.contrib_boost_bonus(dict(base, active_30=27, sum_30=250, heat_type="INFERNO", heat_darkness_30=27))
        dark = pet.contrib_boost_bonus(dict(base, active_30=27, sum_30=250, heat_type="INFERNO", heat_darkness_30=96))
        self.assertLess(pale, dark)

        # Corrupt / hostile inputs never crash and stay in [0, MAX_CONTRIB_BOOST_BONUS]
        for bad in (
            {"current": True, "longest": "nope", "avg_365": float("nan"), "sum_30": -50, "active_30": 999},
            {"current": 10**50, "longest": 10**50, "prev_longest": 1, "record": True, "avg_365": float("inf"), "sum_30": 10**500},
            {"avg_365": Decimal("1e999"), "current": -10, "active_30": False},
        ):
            val = pet.contrib_boost_bonus(bad)
            self.assertGreaterEqual(val, 0)
            self.assertLessEqual(val, pet.MAX_CONTRIB_BOOST_BONUS)

    def test_record_activity_applies_contrib_bonus_without_cluttering_boost_bar(self):
        day0 = 20_000 * self.DAY
        # Decay recovery stays strictly +0.1/day even with a high contribution bonus
        decayed = dict(new_pet(), decay=5, active_day=day0 // self.DAY)
        pet.record_activity(decayed, day0 + self.DAY, boost_bonus=15)
        self.assertEqual((decayed["decay"], decayed["streak"]), (4, 0))

        # Active boost & consecutive Pet Streak scale up cleanly in the background
        st = dict(new_pet(), decay=0, active_day=day0 // self.DAY)
        pet.record_activity(st, day0 + self.DAY, boost_bonus=12)
        self.assertEqual((st["decay"], st["streak"]), (-(pet.BOOST_STEP + 6), 1))
        # Repeat same UTC day never double-steps
        pet.record_activity(st, day0 + self.DAY + 3600, boost_bonus=12)
        self.assertEqual((st["decay"], st["streak"]), (-(pet.BOOST_STEP + 6), 1))
        # Consecutive day unlocks full STREAK_STEP + bonus
        pet.record_activity(st, day0 + 2 * self.DAY, boost_bonus=12)
        self.assertEqual((st["decay"], st["streak"]), (-(pet.BOOST_STEP + 6 + pet.STREAK_STEP + 12), 2))

        # SVG Pet boost / Pet streak strip stays visually uncluttered (no extra text added!)
        svg = pet.render(st, day0 + 2 * self.DAY)
        ET.fromstring(svg)
        self.assertIn("Pet streak", svg)
        self.assertIn("2d Pet Streak", svg)
        for forbidden in ("avg", "30d", "heatmap", "INFERNO", "record", "momentum"):
            self.assertNotIn(forbidden, svg)

    def test_fetch_contrib_history_filters_years_and_fails_cleanly(self):
        from datetime import date
        calls = []

        def fake_gql(query, *variables):
            calls.append(variables)
            if "contributionYears" in query:
                return {"createdAt": "2024-06-15T00:00:00Z", "contributionsCollection": {"contributionYears": [2026, 2024]}}
            frm = dict(v.split("=", 1) for v in variables)["from"][:10]
            yr = int(frm[:4])
            # Include out-of-range week-padding days that must be ignored
            return {"contributionsCollection": {"contributionCalendar": {"weeks": [{"contributionDays": [
                {"date": f"{yr - 1}-12-31", "contributionCount": 99},
                {"date": f"{yr}-06-15", "contributionCount": 7},
                {"date": f"{yr + 1}-01-01", "contributionCount": 88},
            ]}]}}}

        got = pet.fetch_contrib_history("wikiepeidia", date(2026, 12, 23), graphql=fake_gql)
        self.assertIsNotNone(got)
        history, joined = got
        self.assertEqual(joined, date(2024, 6, 15))
        # Queries 2026, 2025 (last-year 365d coverage), and 2024 (active year)
        self.assertEqual(len(calls), 4)  # 1 meta + 3 years
        self.assertEqual(history[date(2026, 6, 15)], 7)
        self.assertEqual(history[date(2024, 6, 15)], 7)
        self.assertNotIn(date(2023, 12, 31), history)
        self.assertNotIn(date(2027, 1, 1), history)

        # Partial year failure returns None (never returns partial history that could fake a record break)
        def fail_old_year(query, *variables):
            if "contributionYears" in query:
                return {"createdAt": "2024-01-01T00:00:00Z", "contributionsCollection": {"contributionYears": [2026, 2024]}}
            if any("2024-" in v for v in variables):
                raise RuntimeError("502")
            return {"contributionsCollection": {"contributionCalendar": {"weeks": []}}}

        with patch("builtins.print"):
            self.assertIsNone(pet.fetch_contrib_history("wikiepeidia", date(2026, 12, 23), graphql=fail_old_year))
            self.assertIsNone(pet.fetch_contrib_history("wikiepeidia", date(2026, 12, 23),
                                                        graphql=fake_gql, budget=0.0, clock=lambda: 10.0))

    def test_main_uses_contrib_momentum_without_leaking_calendar_into_pet_json(self):
        from datetime import date, datetime, timedelta, timezone
        day0 = 20_000 * self.DAY
        d0 = datetime.fromtimestamp(day0, timezone.utc).date()
        joined = d0 - timedelta(days=60)
        # Old 10d record + active 12d record-breaking run with high 30d activity and daily avg
        history = {joined + timedelta(days=i): 4 for i in range(10)}
        for i in range(12):
            history[d0 - timedelta(days=11 - i)] = 15
        history[d0 + timedelta(days=1)] = 15

        saved = dict(new_pet(), xp=100_000, owner="wikiepeidia", rank="B+", score=45.0,
                     seen=[100, 10, 5, 10, 5, 2], decay=-2, streak=1, active_day=day0 // self.DAY,
                     checked=time.strftime(pet.STAMP, time.gmtime(day0)))
        next_day = day0 + self.DAY
        next_stats = lambda login, full=True: ("B+", 45.0, [105, 10, 5, 10, 5, 2], "full")  # noqa: E731
        expected_bonus = pet.contrib_boost_bonus(pa.contribution_metrics(history, joined, d0 + timedelta(days=1)))
        self.assertGreater(expected_bonus, 0)

        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                def fake_git(cmd, **kw):
                    if cmd[:2] == ["git", "show"] and cmd[2].endswith("pet.json"):
                        return pet.subprocess.CompletedProcess(cmd, 0, json.dumps(saved).encode(), b"")
                    return pet.subprocess.CompletedProcess(cmd, 128, b"", b"")

                with patch.object(pet.subprocess, "run", side_effect=fake_git), patch("builtins.print"):
                    pet.main(stats=next_stats, since=lambda *a: 0, now=next_day,
                             contrib=lambda owner, today: (history, joined))
                st = json.loads(Path("images/pet.json").read_text(encoding="utf8"))
                raw_json = Path("images/pet.json").read_text(encoding="utf8")

                # Error in contrib reader degrades gracefully to standard STREAK_STEP without failing the sweep
                with patch.object(pet.subprocess, "run", side_effect=fake_git), patch("builtins.print"):
                    pet.main(stats=next_stats, since=lambda *a: 0, now=next_day,
                             contrib=lambda owner, today: (_ for _ in ()).throw(RuntimeError("timeout")))
                st_fallback = json.loads(Path("images/pet.json").read_text(encoding="utf8"))
            finally:
                os.chdir(cwd)

        self.assertEqual(st["streak"], 2)
        self.assertEqual(st["decay"], -(2 + pet.STREAK_STEP + expected_bonus))
        self.assertEqual(st_fallback["decay"], -(2 + pet.STREAK_STEP))
        # No raw private contribution stats leak into public pet.json
        for leak in ("avg_365", "active_30", "sum_30", "prev_longest", "contrib"):
            self.assertNotIn(leak, raw_json)

    def test_early_feed_reconciles_same_day_boost_when_owner_contributes_later(self):
        # Devin Review regression: a morning visitor feed before the owner's first commit of the day
        # must reconcile the higher momentum bonus on the afternoon sweep (never locking in a lower boost
        # and never double-applying the base STREAK_STEP / BOOST_STEP).
        from datetime import datetime, timedelta, timezone
        day0 = 20_000 * self.DAY
        d0 = datetime.fromtimestamp(day0, timezone.utc).date()
        d1 = d0 + timedelta(days=1)
        joined = d0 - timedelta(days=10)
        # Morning on d1: owner contributed yesterday (d0) only -> 1-day streak so far (bonus=1)
        morning_hist = {d0: 1}
        # Afternoon on d1: owner commits today -> 2-day record streak (current=2, longest=2, record=True -> bonus=4)
        afternoon_hist = {d0: 1, d1: 2}
        morning_bonus = pet.contrib_boost_bonus(pa.contribution_metrics(morning_hist, joined, d1))
        after_bonus = pet.contrib_boost_bonus(pa.contribution_metrics(afternoon_hist, joined, d1))
        self.assertLess(morning_bonus, after_bonus)

        saved = dict(new_pet(), xp=100_000, owner="wikiepeidia", rank="B+", score=45.0,
                     seen=[100, 10, 5, 10, 5, 2], decay=-2, streak=1, active_day=day0 // self.DAY,
                     checked=time.strftime(pet.STAMP, time.gmtime(day0)))
        morning_ts = day0 + self.DAY + 3600
        afternoon_ts = day0 + self.DAY + 6 * 3600
        feed_issue = {"number": 77, "title": "pet: feed", "author": {"login": "alice"},
                      "createdAt": time.strftime(pet.STAMP, time.gmtime(morning_ts)), "state": "OPEN"}

        def stats_before(login, full=True):
            return ("B+", 45.0, [100, 10, 5, 10, 5, 2], "full")

        def stats_after(login, full=True):
            if login == "wikiepeidia":
                return ("B+", 45.0, [102, 10, 5, 10, 5, 2], "full")
            return ("B+", 45.0, [100, 10, 5, 10, 5, 2], "full")

        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                # Path A: two sweeps (morning feed before commit, then afternoon commit)
                stored = [json.dumps(saved).encode()]

                def fake_git(cmd, **kw):
                    if cmd[:2] == ["git", "show"] and cmd[2].endswith("pet.json"):
                        return pet.subprocess.CompletedProcess(cmd, 0, stored[0], b"")
                    return pet.subprocess.CompletedProcess(cmd, 128, b"", b"")

                Path("pet-issues.json").write_text(json.dumps([feed_issue]), encoding="utf8")
                with patch.object(pet.subprocess, "run", side_effect=fake_git), patch("builtins.print"):
                    pet.main(stats=stats_before, since=lambda *a: 0, now=morning_ts,
                             contrib=lambda o, t: (morning_hist, joined))
                st_morning = json.loads(Path("images/pet.json").read_text(encoding="utf8"))
                self.assertEqual((st_morning["decay"], st_morning["streak"], st_morning["day_bonus"]),
                                 (-(2 + pet.STREAK_STEP + morning_bonus), 2, morning_bonus))

                stored[0] = Path("images/pet.json").read_bytes()
                Path("pet-issues.json").write_text("[]", encoding="utf8")
                with patch.object(pet.subprocess, "run", side_effect=fake_git), patch("builtins.print"):
                    pet.main(stats=stats_after, since=lambda *a: 0, now=afternoon_ts,
                             contrib=lambda o, t: (afternoon_hist, joined))
                st_two_sweeps = json.loads(Path("images/pet.json").read_text(encoding="utf8"))

                # Third sweep same day with unchanged afternoon_hist (and one with failed contrib=None) is a strict no-op
                stored[0] = Path("images/pet.json").read_bytes()
                with patch.object(pet.subprocess, "run", side_effect=fake_git), patch("builtins.print"):
                    pet.main(stats=stats_after, since=lambda *a: 0, now=afternoon_ts + 3600,
                             contrib=lambda o, t: (afternoon_hist, joined))
                st_repeat = json.loads(Path("images/pet.json").read_text(encoding="utf8"))
                stored[0] = Path("images/pet.json").read_bytes()
                with patch.object(pet.subprocess, "run", side_effect=fake_git), patch("builtins.print"):
                    pet.main(stats=stats_after, since=lambda *a: 0, now=afternoon_ts + 7200,
                             contrib=lambda o, t: None)
                st_outage = json.loads(Path("images/pet.json").read_text(encoding="utf8"))

                # Path B: single sweep after both events already happened
                stored[0] = json.dumps(saved).encode()
                Path("pet-issues.json").write_text(json.dumps([feed_issue]), encoding="utf8")
                with patch.object(pet.subprocess, "run", side_effect=fake_git), patch("builtins.print"):
                    pet.main(stats=stats_after, since=lambda *a: 0, now=afternoon_ts,
                             contrib=lambda o, t: (afternoon_hist, joined))
                st_single_sweep = json.loads(Path("images/pet.json").read_text(encoding="utf8"))
            finally:
                os.chdir(cwd)

        # Both orderings finish on the EXACT same boost power and streak!
        expected_decay = -(2 + pet.STREAK_STEP + after_bonus)
        self.assertEqual(st_two_sweeps["decay"], expected_decay)
        self.assertEqual(st_single_sweep["decay"], expected_decay)
        self.assertEqual(st_two_sweeps["streak"], st_single_sweep["streak"])
        self.assertEqual(st_repeat["decay"], expected_decay)
        self.assertEqual(st_outage["decay"], expected_decay)

        # Same-day reconciliation also works for 1-day Boost (bonus // 2), never touches decay recovery,
        # and ignores legacy states without `day_bonus`
        boost1 = dict(new_pet(), decay=0, active_day=day0 // self.DAY)
        pet.record_activity(boost1, day0 + self.DAY, boost_bonus=0)
        self.assertEqual((boost1["decay"], boost1["streak"], boost1["day_bonus"]), (-pet.BOOST_STEP, 1, 0))
        pet.record_activity(boost1, day0 + self.DAY + 3600, boost_bonus=12)
        self.assertEqual((boost1["decay"], boost1["streak"], boost1["day_bonus"]), (-(pet.BOOST_STEP + 6), 1, 6))
        # Decay recovery day never gets topped up
        rec = dict(new_pet(), decay=2, active_day=day0 // self.DAY)
        pet.record_activity(rec, day0 + self.DAY, boost_bonus=0)
        self.assertNotIn("day_bonus", rec)
        pet.record_activity(rec, day0 + self.DAY + 3600, boost_bonus=12)
        self.assertEqual(rec["decay"], 1)
        # Legacy state without `day_bonus` is not double-topped on the same day
        legacy = dict(new_pet(), decay=-7, streak=2, active_day=day0 // self.DAY)
        pet.record_activity(legacy, day0 + 3600, boost_bonus=12)
        self.assertEqual(legacy["decay"], -7)


class TestIssue63Revamp(unittest.TestCase):
    """Issue #63: merged-others PRs, Pure XP fair leaderboard, styled level-up callout, and 197 world countries."""

    DAY = 86400

    def test_merging_others_prs_counts_extra_xp_and_real_activity_day(self):
        day0 = 20_000 * self.DAY
        merged_iso = time.strftime(pet.STAMP, time.gmtime(day0 + self.DAY - 600))  # 23:50 UTC on day 0
        # Direct repo pullRequests(states: MERGED) scan catches merge-only PRs (no comment/review/involves)
        repo_name = ["org/team-repo"]
        pr_pages = {
            None: {
                "pageInfo": {"hasNextPage": False, "endCursor": None},
                "nodes": [
                    {"id": "PR_1", "mergedAt": merged_iso, "updatedAt": merged_iso, "author": {"login": "teammate"}, "mergedBy": {"login": "wikiepeidia"}},
                    {"id": "PR_2", "mergedAt": merged_iso, "updatedAt": merged_iso, "author": {"login": "dependabot"}, "mergedBy": {"login": "wikiepeidia"}},
                    {"id": "PR_3", "mergedAt": merged_iso, "updatedAt": merged_iso, "author": {"login": "wikiepeidia"}, "mergedBy": {"login": "wikiepeidia"}},  # own PR
                    {"id": "PR_4", "mergedAt": merged_iso, "updatedAt": merged_iso, "author": {"login": "teammate"}, "mergedBy": {"login": "someone_else"}},
                ],
            }
        }

        def fake_gql(query, *variables):
            if query == pet.REPO_MERGED_PRS_QUERY:
                cur = next((v.split("=", 1)[1] for v in variables if v.startswith("cursor=")), None)
                return {"repository": {"pullRequests": pr_pages[cur]}}
            if "projectsV2" in query:
                return {"viewer": {"projectsV2": {"totalCount": 0}}}
            if "organizations(" in query:
                return {"viewer": {"organizations": {"pageInfo": {"hasNextPage": False}, "nodes": []}}}
            if "viewer {" in query:
                return {"viewer": {
                    "id": "VID", "login": "wikiepeidia",
                    "mergedPrs": {"totalCount": 5}, "commitComments": {"totalCount": 0},
                    "repositoryDiscussions": {"totalCount": 0}, "repositoryDiscussionComments": {"totalCount": 0},
                    "issueComments": {"totalCount": 0}, "gists": {"totalCount": 0}, "gistComments": {"totalCount": 0},
                    "repositoriesContributedTo": {"totalCount": 1},
                    "repositories": {"pageInfo": {"hasNextPage": False}, "nodes": [{
                        "id": "R_TEAM_1", "nameWithOwner": repo_name[0], "viewerPermission": "WRITE", "stargazerCount": 0,
                        "pushedAt": merged_iso, "mergedPrs": {"totalCount": 4},
                        "releases": {"totalCount": 0}, "deployments": {"totalCount": 0},
                        "tags": {"totalCount": 0}, "packages": {"totalCount": 0}, "milestones": {"totalCount": 0},
                        "forks": {"totalCount": 0}, "watchers": {"totalCount": 0},
                        "refs": {"pageInfo": {"hasNextPage": False}, "nodes": []},
                    }]},
                }}
            return {}

        extras, merged_stamps, merged_state = {}, [], {}
        with patch("builtins.print"):
            lines_pair, cache = pet.fetch_code_lines(
                "wikiepeidia", None, graphql=fake_gql, extras_out=extras,
                merged_others_out=merged_stamps, merged_state=merged_state,
            )
        self.assertEqual(lines_pair, [0, 0])
        self.assertEqual(extras["merged_others_prs"], 2)  # excludes own PR and someone_else!
        self.assertEqual(len(merged_state["oids"]), 2)
        self.assertEqual(len(merged_stamps), 2)
        self.assertEqual(cache["extras_count"], 8)  # 5 merged_prs + 1 contributed_repos + 2 merged_others_prs
        # Privacy check (Devin Review SEC): public cache MUST NOT expose `merged_oids`, `merged_done`, PR IDs, or repo names!
        pub_json = json.dumps(cache)
        self.assertNotIn("merged_oids", cache)
        self.assertNotIn("merged_done", cache)
        self.assertNotIn("PR_1", pub_json)
        self.assertNotIn("team-repo", pub_json)

        # Devin Review regression #4 (Repo rename): renaming `org/team-repo` -> `org/renamed-repo` must NOT duplicate PRs!
        repo_name[0] = "org/renamed-repo"
        extras_ren, stamps_ren = {}, []
        with patch("builtins.print"):
            pet.fetch_code_lines("wikiepeidia", cache, graphql=fake_gql, extras_out=extras_ren,
                                 merged_others_out=stamps_ren, merged_state=merged_state)
        self.assertEqual(extras_ren["merged_others_prs"], 2)
        self.assertEqual(stamps_ren, [])

        # Devin Review regression #1 (Edited PRs above unseen merge): 25 older cached PRs updated AFTER a new unseen merge
        # MUST NOT hide the unseen merge via any known-ID streak — monotonic `updatedAt < since` scans all of them!
        late_merge_day1 = day0 + 2 * self.DAY - 600  # Day 1 23:50 UTC
        late_iso = time.strftime(pet.STAMP, time.gmtime(late_merge_day1))
        edited_iso = time.strftime(pet.STAMP, time.gmtime(late_merge_day1 + 120))
        edited_cached = [
            {"id": f"PR_OLD_{i}", "mergedAt": merged_iso, "updatedAt": edited_iso,
             "author": {"login": "teammate"}, "mergedBy": {"login": "wikiepeidia"}}
            for i in range(25)
        ]
        # Seed those 25 older PR IDs into merged_state first so they are cached, then place them ABOVE PR_LATE!
        for n in edited_cached:
            merged_state["oids"].append(pet._cache_hash(f"mpr:{n['id']}"))
        pr_pages[None] = {
            "pageInfo": {"hasNextPage": False, "endCursor": None},
            "nodes": edited_cached + [
                {"id": "PR_LATE", "mergedAt": late_iso, "updatedAt": late_iso,
                 "author": {"login": "teammate"}, "mergedBy": {"login": "wikiepeidia"}},
            ] + pr_pages[None]["nodes"],
        }
        extras2, stamps2 = {}, []
        with patch("builtins.print"):
            _, cache2 = pet.fetch_code_lines(
                "wikiepeidia", cache, graphql=fake_gql, extras_out=extras2,
                merged_others_out=stamps2, merged_state=merged_state,
            )
        self.assertEqual(extras2["merged_others_prs"], 28)  # 2 + 25 + PR_LATE
        self.assertEqual(len(stamps2), 1)
        self.assertEqual((stamps2[0][1], stamps2[0][2]), (late_iso, True))

        # Devin Review regression #2 (Resumable backfill across sweep budget): page 1 cut short by budget resumes at page 2!
        paged_state = {}
        t_p1 = time.strftime(pet.STAMP, time.gmtime(day0 + 3 * self.DAY))
        t_p2 = time.strftime(pet.STAMP, time.gmtime(day0 - 10 * self.DAY))
        pr_pages.clear()
        pr_pages[None] = {
            "pageInfo": {"hasNextPage": True, "endCursor": "CUR_P2"},
            "nodes": [{"id": "PR_P1", "mergedAt": t_p1, "updatedAt": t_p1, "author": {"login": "teammate"}, "mergedBy": {"login": "wikiepeidia"}}],
        }
        pr_pages["CUR_P2"] = {
            "pageInfo": {"hasNextPage": False, "endCursor": None},
            "nodes": [{"id": "PR_P2", "mergedAt": t_p2, "updatedAt": t_p2, "author": {"login": "teammate"}, "mergedBy": {"login": "wikiepeidia"}}],
        }
        ticks = iter([0.0, 0.1, 0.2, 0.3, 999.0, 999.0, 999.0])  # exhaust budget right after page 1
        ex_p1 = {}
        with patch("builtins.print"):
            pet.fetch_code_lines("wikiepeidia", None, graphql=fake_gql, clock=lambda: next(ticks, 999.0),
                                 budget=10.0, extras_out=ex_p1, merged_state=paged_state)
        self.assertEqual(ex_p1["merged_others_prs"], 1)
        repo_slot = next(iter(paged_state["repos"].values()))
        self.assertFalse(repo_slot["done"])
        self.assertEqual(repo_slot["cursor"], "CUR_P2")
        # Next sweep with a bounded clock still advances backfill (min_pages=1) even when recent check hits budget edge!
        ex_p2 = {}
        ticks_p2 = iter([0.0, 0.1, 0.2, 0.3, 10.5, 10.6, 10.7, 10.8])  # budget=10.0 hit right after recent page 1
        with patch("builtins.print"):
            pet.fetch_code_lines("wikiepeidia", None, graphql=fake_gql, clock=lambda: next(ticks_p2, 11.0),
                                 budget=10.0, extras_out=ex_p2, merged_state=paged_state)
        self.assertEqual(ex_p2["merged_others_prs"], 2)
        repo_slot2 = next(iter(paged_state["repos"].values()))
        self.assertTrue(repo_slot2["done"])
        self.assertIsNone(repo_slot2["cursor"])

        # Devin Review regression (PRRT_kwDOQZnrXM7I7luy): during an active backfill with 10s left, a 2-page recent scan
        # taking 5s + 2s MUST NOT be cut off at 40% (4s) — it finishes recent page 2 so yesterday's merge is never lost!
        devin_state = {
            "owner": "wikiepeidia",
            "oids": [],
            "repos": {pet._cache_hash("repo:R_MERGE_1"): {"since": t_p2, "cursor": "CUR_OLD", "done": False}},
        }
        t_rec1 = time.strftime(pet.STAMP, time.gmtime(day0 + 5 * self.DAY))
        t_rec2 = time.strftime(pet.STAMP, time.gmtime(day0 + 4 * self.DAY))
        pr_pages.clear()
        pr_pages[None] = {
            "pageInfo": {"hasNextPage": True, "endCursor": "CUR_REC2"},
            "nodes": [{"id": "PR_EDITED_OLD", "mergedAt": t_p2, "updatedAt": t_rec1, "author": {"login": "wikiepeidia"}, "mergedBy": {"login": "wikiepeidia"}}],
        }
        pr_pages["CUR_REC2"] = {
            "pageInfo": {"hasNextPage": True, "endCursor": "CUR_OLD"},
            "nodes": [{"id": "PR_YESTERDAY_MERGE", "mergedAt": t_rec2, "updatedAt": t_rec2, "author": {"login": "teammate"}, "mergedBy": {"login": "wikiepeidia"}},
                      {"id": "PR_BOUNDARY", "mergedAt": t_p2, "updatedAt": time.strftime(pet.STAMP, time.gmtime(day0 - 11 * self.DAY)), "author": {"login": "wikiepeidia"}, "mergedBy": {"login": "wikiepeidia"}}],
        }
        pr_pages["CUR_OLD"] = {
            "pageInfo": {"hasNextPage": False, "endCursor": None},
            "nodes": [{"id": "PR_ANCIENT", "mergedAt": t_p2, "updatedAt": t_p2, "author": {"login": "teammate"}, "mergedBy": {"login": "wikiepeidia"}}],
        }
        # Start=0, repo/branch checks at 0..0.5, recent page 1 completes at t=5.0 (> 40% of 10s!), page 2 at t=7.0 (< 10s!)
        devin_clock = [0.0]

        def step_gql(query, *variables):
            res = fake_gql(query, *variables)
            if query == pet.REPO_MERGED_PRS_QUERY:
                var_map = dict(v.split("=", 1) for v in variables if "=" in v)
                devin_clock[0] += 5.0 if "cursor" not in var_map else 2.0
            return res

        ex_devin, stamps_devin = {}, []
        with patch("builtins.print"):
            pet.fetch_code_lines("wikiepeidia", None, graphql=step_gql, clock=lambda: devin_clock[0],
                                 budget=10.0, extras_out=ex_devin, merged_others_out=stamps_devin, merged_state=devin_state)
        self.assertIn(pet._cache_hash("mpr:PR_YESTERDAY_MERGE"), devin_state["oids"])
        self.assertEqual(ex_devin["merged_others_prs"], 2)  # both yesterday's recent merge AND ancient backfill found!

        # End-to-end pet.main(): late-discovered merge (23:50 Day 1, discovered Day 2 after prev_checked=23:55 Day 1)
        # STILL credits Day 1 so the streak never breaks!
        def fake_fetch_lines(login, prev_cache, *, repo_out=None, extras_out=None, merged_others_out=None, merged_state=None):
            if extras_out is not None:
                extras_out["merged_others_prs"] = 3
            if merged_others_out is not None:
                merged_others_out.append((stamps2[0][0], late_iso, True))
            if isinstance(merged_state, dict):
                merged_state.update({"owner": login.lower(), "oids": [stamps2[0][0]], "repos": {}})
            return [100, 50], cache2

        saved = dict(new_pet(), xp=100_000, owner="wikiepeidia", rank="B+", score=45.0,
                     seen=[100, 10, 5, 10, 5, 2],
                     checked=time.strftime(pet.STAMP, time.gmtime(day0 + 2 * self.DAY - 300)),  # 23:55 Day 1 > 23:50!
                     decay=-2, streak=1, active_day=day0 // self.DAY, lines=[100, 50], lines_version=2)
        with tempfile.TemporaryDirectory() as tmp:
            cwd = os.getcwd()
            os.chdir(tmp)
            try:
                Path("pet-issues.json").write_text("[]", encoding="utf8")

                def git_show(cmd, **kwargs):
                    target = cmd[-1].split(":", 1)[1]
                    blob = {pet.STATE_PATH.as_posix(): json.dumps(saved),
                            pet.LINES_CACHE_PATH.as_posix(): json.dumps(cache)}.get(target)
                    return pet.subprocess.CompletedProcess(cmd, 0 if blob else 128, (blob or "").encode(), b"")

                import pet_archive
                with patch.object(pet.subprocess, "run", git_show), patch.object(pet, "fetch_code_lines", fake_fetch_lines), \
                        patch.object(pet_archive, "load_state", return_value={}), \
                        patch.object(pet_archive, "load_baselines", return_value=None), \
                        patch.object(pet_archive, "load_recent_visits", return_value=None), \
                        patch.object(pet_archive, "load_top_visits", return_value=None), \
                        patch.object(pet_archive, "load_all_visits", return_value=None), \
                        patch("builtins.print"), \
                        patch.dict(os.environ, {"GITHUB_REPOSITORY_OWNER": "wikiepeidia"}):
                    pet.main(stats=lambda login, full=True: stats("B+", 45.0, (100, 10, 5, 10, 5, 2)),
                             since=lambda *a: 0, now=day0 + 2 * self.DAY + 3 * 3600,  # Day 2 03:00 UTC
                             lines=fake_fetch_lines, actions=lambda *a: None, badges=lambda *a: None, contrib=lambda *a: None)
                out = json.loads(Path(pet.STATE_PATH).read_text(encoding="utf8"))
                self.assertTrue(Path(pet.MERGED_STATE_PATH).exists())

                # Regression (Devin Review): if load_state("merged_others") fails (returns None), pet.main()
                # MUST NOT stage a replacement snapshot — even if a stale file existed and save_state would succeed!
                seen_ms_arg = []

                def track_lines(login, prev_cache, *, repo_out=None, extras_out=None, merged_others_out=None, merged_state=None):
                    seen_ms_arg.append(merged_state)
                    return fake_fetch_lines(login, prev_cache, repo_out=repo_out, extras_out=extras_out,
                                            merged_others_out=merged_others_out, merged_state=merged_state)

                with patch.object(pet.subprocess, "run", git_show), patch.object(pet, "fetch_code_lines", track_lines), \
                        patch.object(pet_archive, "load_state", return_value=None), \
                        patch.object(pet_archive, "load_baselines", return_value=None), \
                        patch.object(pet_archive, "load_recent_visits", return_value=None), \
                        patch.object(pet_archive, "load_top_visits", return_value=None), \
                        patch.object(pet_archive, "load_all_visits", return_value=None), \
                        patch.object(pet_archive, "save_state", return_value=True) as mock_save_state, \
                        patch("builtins.print"), \
                        patch.dict(os.environ, {"GITHUB_REPOSITORY_OWNER": "wikiepeidia"}):
                    pet.main(stats=lambda login, full=True: stats("B+", 45.0, (100, 10, 5, 10, 5, 2)),
                             since=lambda *a: 0, now=day0 + 2 * self.DAY + 3 * 3600,
                             lines=track_lines, actions=lambda *a: None, badges=lambda *a: None, contrib=lambda *a: None)
                    self.assertEqual(seen_ms_arg, [None])
                    self.assertFalse(Path(pet.MERGED_STATE_PATH).exists())
                    self.assertFalse(pet_archive.flush_state("merged_others", pet.MERGED_STATE_PATH))
                    mock_save_state.assert_not_called()

                # Regression (CodeRabbit PRRT_kwDOQZnrXM7I7Jki): if stats(owner) fails (returns None), pet.main()
                # MUST NOT stage pet-merged-state.json so discovered merges stay retryable on the next healthy sweep!
                with patch.object(pet.subprocess, "run", git_show), patch.object(pet, "fetch_code_lines", fake_fetch_lines), \
                        patch.object(pet_archive, "load_state", return_value={}), \
                        patch.object(pet_archive, "load_baselines", return_value=None), \
                        patch.object(pet_archive, "load_recent_visits", return_value=None), \
                        patch.object(pet_archive, "load_top_visits", return_value=None), \
                        patch.object(pet_archive, "load_all_visits", return_value=None), \
                        patch("builtins.print"), \
                        patch.dict(os.environ, {"GITHUB_REPOSITORY_OWNER": "wikiepeidia"}):
                    pet.main(stats=lambda login, full=True: None,
                             since=lambda *a: 0, now=day0 + 2 * self.DAY + 3 * 3600,
                             lines=fake_fetch_lines, actions=lambda *a: None, badges=lambda *a: None, contrib=lambda *a: None)
                    self.assertFalse(Path(pet.MERGED_STATE_PATH).exists())
            finally:
                os.chdir(cwd)
        self.assertEqual(out["active_day"], (day0 + self.DAY) // self.DAY)
        self.assertEqual(out["streak"], 2)
        self.assertLess(out["decay"], saved["decay"])
        self.assertGreater(out["xp"], saved["xp"])

    def test_pure_xp_keeps_rank_s_above_inflated_rank_b_on_leaderboard_and_top10(self):
        import pet_archive
        day0 = 20_000 * self.DAY
        rank_s = stats("S", 0.5, (50_000, 1_000, 500, 500, 50_000, 10_000))
        rank_b = stats("B", 55.0, (200, 5, 2, 1, 2, 1))
        # Day 1: Rank S visits when pet is brand-new (level 0, x1.0 boost, 0 lines)
        state = dict(new_pet(), xp=10, owner="wikiepeidia", decay=0, active_day=day0 // self.DAY)
        with patch.object(pet, "roll", return_value=10):
            pet.apply(state, "legend_s", "feed", day0, rank_s, crit=False)
        # Day 100: Pet has exploded to level 1 Quadrillion with giant boost + code lines + badges -> Rank B visits
        state.update(xp=10 * ((10**15) ** 2), decay=-120, streak=10, active_day=day0 // self.DAY + 1,
                     lines=[50_000_000, 50_000_000], badges={"starstruck": 4})
        with patch.object(pet, "level_bonus", REAL_LEVEL_BONUS), patch.object(pet, "roll", return_value=10):
            reply_b = pet.apply(state, "late_b", "feed", day0 + self.DAY + 60, rank_b, crit=False)
        # Late Rank B gave way more inflated Pet XP than Rank S, YET Rank S still dominates Pure XP #1!
        s_entry = next(e for e in state["recent"] if e[0] == "legend_s")
        b_entry = next(e for e in state["recent"] if e[0] == "late_b")
        self.assertEqual(len(s_entry), 8)  # explicit pure_xp persisted even when pure_xp == gained
        self.assertGreater(b_entry[4], s_entry[4])  # inflated pet XP is bigger for late Rank B
        self.assertGreater(pet._entry_pure_xp(s_entry), pet._entry_pure_xp(b_entry))  # Pure XP keeps Rank S #1!
        self.assertEqual(state["top"][0][0], "legend_s")
        self.assertEqual(state["top"][1][0], "late_b")
        self.assertIn("Pure XP", reply_b)
        # Devin Review regression: a legacy pre-Pure-XP visit with boosted Pet XP (missing pure_xp) MUST stay
        # visible in recent_visits (without a fabricated pure_xp field) and NEVER enter top_visits or outrank Pure XP!
        legacy_boosted = ["old_boosted", "feed", day0 - 3600, "C", 900_000_000_000, "🍕"]
        pet.record_top(state, legacy_boosted)
        self.assertNotIn("old_boosted", [r[0] for r in state["top"]])
        dumped = pet.dump_leaderboard({}, day0 + self.DAY + 60,
                                      top_visits=state["top"] + [legacy_boosted],
                                      recent_visits=state["recent"] + [legacy_boosted])
        self.assertEqual([v["login"] for v in dumped["top_visits"]], ["legend_s", "late_b"])
        self.assertIn("pure_xp", dumped["top_visits"][0])
        self.assertIn("pure_xp_text", dumped["top_visits"][0])
        legacy_recent = next(v for v in dumped["recent_visits"] if v["login"] == "old_boosted")
        self.assertNotIn("pure_xp", legacy_recent)
        self.assertNotIn("pure_xp_text", legacy_recent)
        self.assertIn("ADD COLUMN IF NOT EXISTS pure_xp text", "\n".join(pet_archive.SCHEMA))
        # SVG renders cleanly with Top 10 showing Pure XP
        svg = pet.render(state, day0 + self.DAY + 60)
        ET.fromstring(svg)

    def test_level_up_comment_uses_styled_tip_callout_with_delta_levels(self):
        state = dict(new_pet(), xp=0, owner="wikiepeidia")
        who = stats("A", 15.0, (5_000, 100, 50, 50, 200, 50))
        reply = pet.apply(state, "alice", "feed", 20_000 * self.DAY, who, crit=False)
        lv = pet.level(state["xp"])
        self.assertIn("The card on the profile updates in a minute.\n\n> [!TIP]\n> **⬆️ LEVEL UP!**", reply)
        self.assertIn(f"by **+{pet.level_number(lv)} levels**", reply)
        self.assertIn(f"current pet level is **{pet.level_number(lv)}**", reply)
        self.assertIn("✨ **New evolution:", reply)
        # No level up -> no [!TIP] callout
        big = dict(new_pet(), xp=10 * (1000 ** 2), owner="wikiepeidia")
        small_reply = pet.apply(big, "wikiepeidia", "play", 20_000 * self.DAY, owner="wikiepeidia", crit=False)
        self.assertNotIn("> [!TIP]", small_reply)
        self.assertNotIn("LEVEL UP", small_reply)

    def test_world_country_stages_cover_195_plus_countries_with_flags_and_native_flag(self):
        self.assertGreaterEqual(len(pet.NATIVE_STAGES), 195)
        # All 197 world countries use lightweight native flag emojis (zero bloated SVG flag assets)
        self.assertFalse((SCRIPTS_DIR / "flags.json").exists())
        self.assertFalse(any(str(v).startswith("flag:") for v in pet.ICONS.values()))
        # Favorite countries sit right after ChatGPT Codex (30,112,022)
        self.assertEqual(pet.stage(35_000_000), ("🇻🇳", "Việt Nam"))
        self.assertEqual(pet.stage(40_000_000), ("🇸🇦", "السعودية"))
        self.assertEqual(pet.stage(45_000_000), ("🇦🇷", "Argentina"))
        # Strictly ascending levels (< 1T) and valid lightweight emoji SVG with translate="no" across Cycle 1, 2 & 8
        levels = [s[0] for s in pet.STAGES]
        self.assertEqual(levels, sorted(set(levels)))
        self.assertLess(levels[-1], pet.CYCLE_SPAN)
        for sample_lv in (35_000_000, 40_000_000, 45_000_000, 50_000_000, 55_000_000, 927_000_000_000, 10**33, 10**3003):
            lv_state = dict(new_pet(), xp=10 * sample_lv * sample_lv, last_fed=1_700_000_000)
            svg = pet.render(lv_state, 1_700_000_100)
            ET.fromstring(svg)
            self.assertIn('translate="no"', svg)
            self.assertNotIn('<image class="pet"', svg)
            self.assertIn(f">{pet.stage(sample_lv)[0]}</text>", svg)

    def test_infinite_scaled_cycles_1t_progression_ascension_and_extremes(self):
        # Expanding 2x Cycles: Cycle 1 = 0..<10^12, Cycle 2 = 10^12..<10^36 (24d), Cycle 3 = 10^36..<10^84 (48d),
        # Cycle 4 = 10^84..<10^180 (96d), ..., Cycle c spans 12*2^(c-1) digits across all 304 active stages.
        self.assertEqual(pet.stage_cycle(-5), (1, 0))
        self.assertEqual(pet.stage_cycle(0), (1, 0))
        self.assertEqual(pet.stage_cycle(1), (1, 1))
        self.assertEqual(pet.stage_cycle(950_000_000_000), (1, 304))
        self.assertEqual(pet.stage_cycle(10**12 - 1), (1, 304))
        self.assertEqual(pet.stage_index(10**12 - 1), 304)
        self.assertEqual(pet.cycle_badge(10**12 - 1), "")
        # Exact transition at 1 Trillion -> Cycle 2 Bug ★2 (zero XP reset, strictly monotonic stage_index!)
        self.assertEqual(pet.stage_cycle(10**12), (2, 1))
        self.assertEqual(pet.stage(10**12)[1], "Bug")
        self.assertEqual(pet.stage_index(10**12), 305)
        self.assertEqual(pet.cycle_badge(10**12), "★2")
        self.assertEqual(pet.stage_cycle(10**36 - 1), (2, 304))
        self.assertEqual(pet.stage_index(10**36 - 1), 608)
        self.assertEqual(pet.stage_cycle(10**36), (3, 1))
        self.assertEqual(pet.stage_index(10**36), 609)
        self.assertEqual(pet.cycle_badge(10**36), "★3")
        self.assertEqual(pet.stage_cycle(10**84 - 1), (3, 304))
        self.assertEqual(pet.stage_cycle(10**84), (4, 1))
        self.assertEqual(pet.cycle_badge(10**84), "★4")
        # CodeRabbit: a 128-bit prefix must not read 10**12276 as 12275.99… (Cycle 10); exact at razor-thin boundaries
        self.assertEqual(pet.cycle_of(10**12276 - 1), 10)
        self.assertEqual(pet.stage_cycle(10**12276), (11, 1))
        self.assertEqual(pet.stage_cycle(10**12276 + 1), (11, 1))

        # Strict monotonicity of stage_index and level_bonus across Cycle boundaries & astronomic levels
        checkpoints = [0, 1, 950_000_000_000, 10**12 - 1, 10**12, 10**24, 10**36 - 1, 10**36,
                       10**84 - 1, 10**84, 10**180, 10**372, 10**3003, 10**9999, 10**100_000]
        indices = [pet.stage_index(lv) for lv in checkpoints]
        self.assertEqual(indices, sorted(indices))
        self.assertGreater(indices[-1], 3_900)
        with patch.object(pet, "level_bonus", REAL_LEVEL_BONUS):
            bonuses = [pet.level_bonus(lv) for lv in checkpoints[:-1]]  # up to 10^9999 exact fast ints
            self.assertEqual(bonuses, sorted(bonuses))
            self.assertTrue(all(bonuses[i] < bonuses[i + 1] for i in range(len(bonuses) - 1)))

        # All 4 Cycle pill visual tiers (★2 Gold, ★4 Amethyst, ★6 Crimson, ★8+ Cosmic Prismatic) render cleanly
        for c, cls, expect_prism in ((2, "cycle-1-bg", False), (4, "cycle-2-bg", False),
                                     (6, "cycle-3-bg", False), (8, "cycle-4-bg", True),
                                     (10, "cycle-4-bg", True)):
            end_exp = 12 * ((1 << c) - 1)
            lv = 10 ** end_exp - 1  # Heat Death of the Universe (longest stage name) at end of Cycle c!
            svg = pet.render(dict(new_pet(), xp=10 * lv * lv, last_fed=1_700_000_000), 1_700_000_100)
            ET.fromstring(svg)
            self.assertIn(cls, svg)
            self.assertIn(f">★{c}</text>", svg)
            self.assertEqual('id="cycle-prism"' in svg, expect_prism)
        # Million-cycle badge uses readable formatting (★1.5 Million) without crashing
        with patch.object(pet, "cycle_of", return_value=1_500_000):
            self.assertEqual(pet.cycle_badge(10**12), "★1.5 Million")
            parts, pill_w = pet.cycle_pill(10**12)
            self.assertGreaterEqual(pill_w, 40)
            self.assertIn("★1.5 Million", "".join(parts))

        # Visit reply celebrates Cycle Ascension when crossing 1T from Cycle 1 Heat Death -> Cycle 2 Bug ★2
        before_lv = 10**12 - 1
        asc_state = dict(new_pet(), xp=10 * before_lv * before_lv, owner="wikiepeidia")
        with patch.object(pet, "level_bonus", REAL_LEVEL_BONUS), patch.object(pet, "roll", return_value=10):
            reply = pet.apply(asc_state, "legend", "feed", 20_000 * self.DAY, stats("S", 1.0), crit=False)
        self.assertGreaterEqual(pet.cycle_of(pet.level(asc_state["xp"])), 2)
        self.assertIn("Ascended to Cycle 2 (★2)", reply)
        self.assertIn("★2", reply)


if __name__ == "__main__":
    unittest.main()
