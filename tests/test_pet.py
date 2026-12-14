import importlib.util
import json
import os
import random
import re
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from decimal import Decimal
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / ".github" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
SCRIPT = SCRIPTS_DIR / "pet.py"
spec = importlib.util.spec_from_file_location("pet", SCRIPT)
pet = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pet)
import profile_activity as pa  # noqa: E402


def new_pet():
    return {"xp": 0, "feeds": 0, "plays": 0, "last_fed": None, "recent": []}


class TestPet(unittest.TestCase):
    def test_first_feed_hatches_the_egg(self):
        state = new_pet()
        reply = pet.apply(state, "alice", "feed", 1000)
        self.assertEqual((state["xp"], state["feeds"], state["last_fed"]), (10, 1, 1000))
        self.assertIn("LEVEL UP", reply)
        self.assertIn("evolved into a Bug", reply)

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
        self.assertEqual(pet.stage(24)[1], "Legacy System")
        self.assertEqual(pet.stage(99)[1], "Monolith")
        self.assertEqual(pet.stage(10**303)[1], "The Infinite Loop")
        self.assertEqual(pet.stage(10**9999)[1], "Heat Death of the Universe")

    def test_mood_drops_over_time(self):
        state = dict(new_pet(), last_fed=0)
        hours = [pet.mood(state, h * 3600) for h in (1, 10, 30, 100)]
        self.assertEqual(len(set(hours)), 4)
        self.assertIn("Starving", hours[-1])
        self.assertIn("first snack", pet.mood(new_pet(), 0))

    def test_recent_keeps_last_five(self):
        state = new_pet()
        for i in range(7):
            pet.apply(state, f"user{i}", "feed", i)
        self.assertEqual([r[0] for r in state["recent"]], ["user6", "user5", "user4", "user3", "user2"])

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
                pet.main(stats=lambda login: None)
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
        state, last_level = new_pet(), 0
        for i in range(5000):
            action = rng.choice(["feed", "play", "pat", "FEED"[:rng.randint(0, 4)]])
            pet.apply(state, f"user{rng.randrange(50)}", action, i * 60)
            self.assertGreaterEqual(pet.level(state["xp"]), last_level)
            last_level = pet.level(state["xp"])
        self.assertEqual(state["xp"], 10 * state["feeds"] + 5 * state["plays"])
        self.assertLessEqual(len(state["recent"]), 5)
        for xp in (0, 9, 10, state["xp"], 10**12, 10**100, 10**700, 10**7000):
            state["xp"] = xp
            svg = pet.render(state, 5000 * 60)
            ET.fromstring(svg)
            bar = float(re.search(r'class="bar" x="128" y="76" width="(-?[\d.]+)"', svg)[1])
            self.assertTrue(0 <= bar <= 300, (xp, bar))
        self.assertIn("Heat Death of the Universe", svg)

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
        self.assertEqual(pet.grow(state, counts, 100), units)  # rank C: 1x
        self.assertEqual(pet.grow(state, counts, 100), 0)  # nothing new
        self.assertEqual(pet.grow(state, (2454, 35, 21, 60, 17, 2), 50), 256)  # one commit at B+
        self.assertEqual(pet.grow(state, (2454, 35, 21, 60, 18, 2), 75), int(10 * pet.multiplier(75)))
        # Unstar then restar: the star count dips and comes back, which earns nothing
        self.assertEqual(pet.grow(state, (2454, 35, 21, 60, 17, 2), 100), 0)
        self.assertEqual(pet.grow(state, (2454, 35, 21, 60, 18, 2), 100), 0)
        self.assertEqual(state["xp"], units + 256 + int(10 * pet.multiplier(75)))

    def test_visitors_pay_their_own_rank(self):
        state = new_pet()
        reply = pet.apply(state, "legend", "feed", 0, stats("S", 1))
        self.assertEqual(state["xp"], 10 * 10**16)
        self.assertIn("+100 Quadrillion XP", reply)
        self.assertIn("rank S, top 1.00%, so ×10 Quadrillion", reply)
        self.assertIn("evolved into a Rogue AGI", reply)
        state = new_pet()
        reply = pet.apply(state, "newbie", "play", 0, stats("C", 99.9))
        self.assertEqual(state["xp"], 5)
        self.assertIn("so ×1.0", reply)
        reply = pet.apply(state, "ghost", "feed", 0, None)  # stats unavailable: base XP, and it says so
        self.assertEqual(state["xp"], 15)
        self.assertIn("couldn't read your GitHub stats", reply)

    def test_main_grows_from_owner_and_scales_each_visitor(self):
        ranks = {"wikiepeidia": stats("B", 53.3, (2453, 35, 21, 60, 17, 2)),
                 "star-dev": stats("A+", 10.0), "fresh": stats("C", 100.0)}
        calls = []

        def fake(login):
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
        expected = (int(units * pet.multiplier(53.3)) + 2 * int(10 * pet.multiplier(10.0)) + 5 + 10)
        self.assertEqual(state["xp"], expected)
        self.assertEqual((state["owner"], state["rank"], state["seen"]), ("wikiepeidia", "B", [2453, 35, 21, 60, 17, 2]))
        self.assertIn("rank A+", replies[1])
        self.assertIn("couldn't read", replies[4])
        self.assertIn("Grows with @wikiepeidia&#x27;s GitHub: rank B (top 53.3%)", svg)
        self.assertRegex(svg, r"% to level [\d,]+<")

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
            (10 * lv * lv, "999 Centillion", "The Infinite Loop"),
            (10 * (10**3003) ** 2, "1 Millillion", "Heat Death of the Universe"),
            (10 * (5 * 10**3003) ** 2 + 7, "5 Millillion", "Heat Death of the Universe"),
            (10 * (10**33) ** 2, "1 Decillion", "Black Hole of Tech Debt"),
        ]
        for xp, level_text, name in cases:
            with self.subTest(level=level_text):
                state = dict(new_pet(), xp=xp, owner="wikiepeidia", rank="S", score=0.5)
                svg = pet.render(state, 0)
                root = ET.fromstring(svg)
                self.assertIn(f"{name} · level {level_text}", svg)
                self.assertIn(f"level {level_text}", root.findtext("{http://www.w3.org/2000/svg}title"))
                bar = float(re.search(r'class="bar" x="128" y="76" width="([\d.]+)"', svg)[1])
                self.assertTrue(0 <= bar <= 300)
                self.assertIn("% to the next level<", svg)
                json.loads(json.dumps(state))  # thousands-of-digit XP still saves
        # An S-rank owner with absurd stats: the multiplier and XP stay exact integers and the card still draws
        state = new_pet()
        counts = (10**50, 10**40, 10**30, 10**20, 10**60, 10**12)
        gained = pet.grow(state, counts, 1e-200)
        units = sum(c * xp for c, xp in zip(counts, pet.ACTIVITY_XP))
        self.assertEqual(gained, int(units * pet.multiplier(1e-200)))
        self.assertEqual(len(str(gained)), 1678)  # (10^202)^8 x ~10^61 = ~10^1677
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


if __name__ == "__main__":
    unittest.main()
