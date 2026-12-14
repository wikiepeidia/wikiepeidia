import importlib.util
import json
import os
import re
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / ".github" / "scripts" / "pet.py"
spec = importlib.util.spec_from_file_location("pet", SCRIPT)
pet = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pet)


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
        self.assertEqual(pet.stage(99)[1], "Legacy System")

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
                pet.main()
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
        for xp in (0, 9, 10, state["xp"], 10**12, 10**100):
            state["xp"] = xp
            svg = pet.render(state, 5000 * 60)
            ET.fromstring(svg)
            bar = float(re.search(r'class="bar" x="128" y="76" width="(-?[\d.]+)"', svg)[1])
            self.assertTrue(0 <= bar <= 300, (xp, bar))
        self.assertIn("Legacy System", svg)

    def test_issue_titles_that_are_not_commands(self):
        for title in ("pet", "pets: feed", "my pet: feed", "pet feed", ""):
            self.assertIsNone(pet.COMMAND.match(title), title)
        for title in ("pet: feed", "PET:FEED", "  pet :  play now", "pet: feed 🍖"):
            self.assertIsNotNone(pet.COMMAND.match(title), title)


if __name__ == "__main__":
    unittest.main()
