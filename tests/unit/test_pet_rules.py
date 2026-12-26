"""Unit tests for pet.stages and pet.rules: stages, Infinite Scaled Cycles, multipliers, crits, decay/boost, commands."""

import json
import unittest
from decimal import Decimal
from unittest.mock import patch

import tests.helpers  # noqa: F401
import pet
from pet import rules, stages


class TestStagesAndInfiniteCycles(unittest.TestCase):
    def test_stages_monotonic_countries_and_birthdates(self):
        self.assertEqual(len(stages.STAGES), 305)
        self.assertEqual(len(stages.NATIVE_STAGES), 197)
        levels = [lv for lv, _, _ in stages.STAGES]
        self.assertEqual(levels, sorted(levels))
        self.assertEqual(len(set(levels)), len(levels))
        by_name = {name: lv for lv, _, name in stages.STAGES}
        for name, expected in (("wikiepeidia", 26112016), ("chuchoagaran", 812018), ("howtokillothers", 1682017),
                               ("ChatGPT Codex", 30112022), ("Claude Code", 3142023), ("METHLAB", 1011984)):
            self.assertEqual(by_name[name], expected)
        # Birthdate levels stay exact digits below 1 Billion
        self.assertEqual(stages.level_number(30112022), "30,112,022")
        self.assertIn("Billion", stages.level_number(10**9))

    def test_expanding_infinite_cycles_and_128bit_boundary_clamp(self):
        self.assertEqual(stages.cycle_of(0), 1)
        self.assertEqual(stages.cycle_of(10**12 - 1), 1)
        self.assertEqual(stages.cycle_badge(10**12 - 1), "")
        # Expanding widths: Cycle 2 = [10^12, 10^36), Cycle 3 = [10^36, 10^84), Cycle 4 = [10^84, 10^180)
        for exp, expected_cycle, expected_badge in ((12, 2, "★2"), (35, 2, "★2"), (36, 3, "★3"),
                                                    (83, 3, "★3"), (84, 4, "★4"), (180, 5, "★5")):
            lv = 10 ** exp
            with self.subTest(exp=exp):
                self.assertEqual(stages.cycle_of(lv), expected_cycle)
                self.assertEqual(stages.cycle_badge(lv), expected_badge)
        # CodeRabbit regression: >40,000-bit exact power-of-10 boundary (Cycle 11 starts at 10^12276)
        c_below, idx_below = stages.stage_cycle(10**12276 - 1)
        c_at, idx_at = stages.stage_cycle(10**12276)
        self.assertEqual((c_below, c_at), (10, 11))
        self.assertGreater(idx_below, 200)
        self.assertEqual(idx_at, 1)
        # Stage index stays strictly non-decreasing across cycle transitions
        self.assertGreater(stages.stage_index(10**12276), stages.stage_index(10**12276 - 1))


class TestMultipliersCritsDecayAndBoost(unittest.TestCase):
    def test_multipliers_badges_lines_crits_and_pure_gain(self):
        self.assertEqual(rules.rank_multiplier(100), Decimal(1))
        self.assertEqual(rules.rank_multiplier(50), Decimal(256))
        self.assertGreater(rules.stats_multiplier([1000, 10, 5, 5, 50, 20]), Decimal(1))
        self.assertGreater(rules.stats_multiplier([10**1000, 0, 0, 0, 0, 0]), Decimal(100))

        # Evolution mastery caps at EVO_MAX_STAGES so cycles never blow up XP digits
        self.assertGreater(rules.level_bonus(1000), rules.level_bonus(0))
        self.assertEqual(rules.bonus_text(0), "×1.000")

        # GitHub badges tier weighting & formatting
        self.assertEqual(rules.badges_bonus_num({}), rules.BADGE_ONE)
        self.assertEqual(rules.badges_bonus_num({"pull-shark": 1}), 200)
        self.assertEqual(rules.badges_bonus_num({"pull-shark": 4}), 6500)
        self.assertEqual(rules.badges_bonus_num({"starstruck": 4}), 20100)
        self.assertEqual(rules.badges_bonus_num({"future-badge": 2}), 300)
        self.assertEqual(rules.badges_bonus_text({"quickdraw": 1}), "×1.25")

        # Code lines super-linear bonus (exact integer math even at 10^30)
        self.assertEqual(rules.lines_bonus_text([0, 0]), "×1.00")
        self.assertEqual(rules.lines_bonus_text([1_000_000, 0]), "×2.00")
        self.assertGreater(rules.lines_bonus_num([10**30, 0]), rules.LINES_ONE)

        # Crits including Secret Ultra Lucky ×240,905
        for val, style in ((1, ""), (5, "lucky"), (50, "mega"), (1000, "mythic"), (240905, "ultra")):
            self.assertEqual(rules.crit_style(val), style)
        with patch.object(rules.random, "random", return_value=0.00001):
            label, mult = rules.roll_crit()
        self.assertEqual(mult, 240905)
        self.assertIn("Ultra", label)

        # Pure XP excludes level bonus, boost, lines, and badges while still respecting dormancy
        mult = rules.multiplier(25.0, [500, 20, 10, 10, 50, 20])
        g = rules.gain(10, mult, 5000, decay_pct=-10, lines=[5_000_000, 1_000_000], badges={"starstruck": 4})
        p = rules.pure_gain(10, mult, decay_pct=-10)
        self.assertGreater(g, p)
        self.assertEqual(p, rules.pure_gain(10, mult, decay_pct=0))
        self.assertEqual(rules.pure_gain(10, mult, decay_pct=rules.DECAY_MAX), 0)

    def test_decay_boost_pet_streak_and_contrib_momentum(self):
        day0 = 20_000 * rules.DAY
        st = json.loads(json.dumps(rules.NEW_PET))
        # First active day establishes baseline ×1.0
        self.assertEqual(rules.record_activity(st, day0), (0, 0))
        # Next consecutive day enters 1-day Boost (-2 -> ×1.21)
        self.assertEqual(rules.record_activity(st, day0 + rules.DAY), (0, -2))
        self.assertEqual(rules.current_streak(st, day0 + rules.DAY), 1)
        # Third consecutive day surges into 2d Pet Streak (-2 - 5 = -7)
        self.assertEqual(rules.record_activity(st, day0 + 2 * rules.DAY), (-2, -7))
        self.assertEqual(rules.current_streak(st, day0 + 2 * rules.DAY), 2)
        # Same-day top-up applies only positive contrib momentum delta
        before, after = rules.record_activity(st, day0 + 2 * rules.DAY + 3600, boost_bonus=10)
        self.assertEqual((before, after), (-7, -17))
        # Missing 1 full UTC day resets streak to 0 and drops boost by 1 power
        self.assertEqual(rules.current_streak(st, day0 + 4 * rules.DAY), 0)
        self.assertEqual(rules.current_decay(st, day0 + 4 * rules.DAY), -16)
        # Long idle hits dormancy (DECAY_MAX = 10 -> ×0.0); returning activity reopens at 9 (×0.1)
        self.assertEqual(rules.current_decay(st, day0 + 100 * rules.DAY), rules.DECAY_MAX)
        self.assertEqual(rules.decay_text(rules.DECAY_MAX), "×0.0")
        self.assertEqual(rules.record_activity(st, day0 + 100 * rules.DAY), (rules.DECAY_MAX, rules.DECAY_MAX - 1))

        # Contribution momentum scales smoothly with streak length, record beat, average, and 30d heatmap
        b0 = rules.contrib_boost_bonus({"current": 0, "longest": 16, "active_30": 0, "sum_30": 0, "avg_365": 0})
        b_mid = rules.contrib_boost_bonus({"current": 10, "longest": 16, "active_30": 20, "sum_30": 150, "avg_365": 5.0, "heat_type": "on fire"})
        b_rec = rules.contrib_boost_bonus({"current": 25, "longest": 25, "prev_longest": 16, "record": True, "active_30": 30, "sum_30": 900, "avg_365": 20.0, "heat_type": "INFERNO"})
        self.assertEqual(b0, 0)
        self.assertGreater(b_mid, b0)
        self.assertGreater(b_rec, b_mid)
        self.assertLessEqual(b_rec, rules.MAX_CONTRIB_BOOST_BONUS)

    def test_command_parser_cooldowns_board_and_passive_growth(self):
        cases = (
            ("feed", ("feed", "")),
            ("play", ("play", "")),
            ("code", ("code", "")),
            ("feed my codelines", ("code", "")),
            ("cho ăn", ("feed", "")),
            ("cho nó ăn", ("feed", "")),
            ("chơi", ("play", "")),
            ("🍕", ("feed", "")),
            ("⚽", ("play", "")),
            ("💻", ("code", "")),
            ("fed", ("feed", "fed")),
            ("f33d", ("feed", "f33d")),
            ("plya", ("play", "plya")),
            ("don't feed", (None, "don t feed")),
            ("không ăn", (None, "không ăn")),
            ("đừng chơi", (None, "đừng chơi")),
            ("hello @everyone", (None, "hello everyone")),
        )
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assertEqual(rules.read_command(raw), expected)

        self.assertEqual(rules.wait_text(90), "2 minutes")
        self.assertEqual(rules.wait_text(3660), "1 hour 1 minute")

        # board() for visitor vs owner
        b_vis = rules.board("B", 50.0, [200, 10, 5, 5, 10, 5], 5000, decay_pct=0, lines=[1_000_000, 0])
        b_own = rules.board("B", 50.0, [200, 10, 5, 5, 10, 5], 5000, decay_pct=0, lines=[1_000_000, 0], owner_visit=True)
        self.assertEqual(b_own["feed"], "+5 to +15 XP")
        self.assertNotEqual(b_vis["feed"], b_own["feed"])

        # grow / grow_actions / grow_extras
        st = json.loads(json.dumps(rules.NEW_PET))
        with patch.object(rules, "roll_crit", return_value=(None, 1)):
            g1 = rules.grow(st, [10, 1, 0, 0, 0, 0], 50.0, now=20_000 * rules.DAY)
            self.assertGreater(g1, 0)
            self.assertEqual(rules.grow(st, [5, 0, 0, 0, 0, 0], 50.0, now=20_000 * rules.DAY), 0)  # never pays below seen
            a_xp, _, _ = rules.grow_actions(st, 3, 50.0, now=20_000 * rules.DAY)
            e_xp = rules.grow_extras(st, {"releases": 2, "deployments": 1}, 50.0, now=20_000 * rules.DAY)
            self.assertGreater(a_xp, 0)
            self.assertGreater(e_xp, 0)


if __name__ == "__main__":
    unittest.main()
