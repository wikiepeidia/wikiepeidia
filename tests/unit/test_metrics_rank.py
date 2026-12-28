"""Unit tests for metrics.core and metrics.rank_card: rank math, streak metrics, WCAG contrast, and SVG rendering."""

import contextlib
import io
import math
import re
import unittest
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from tests.helpers import temp_workdir
import metrics as pa
from metrics import core, rank_card


def _lum(hex_c):
    rgb = [int(hex_c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    rgb = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def _contrast(a, b):
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


class TestRankMathAndFormatting(unittest.TestCase):
    def test_formatting_helpers_and_svg_number_localization(self):
        self.assertEqual(core.clipped("abcdef", 4), "abc…")
        self.assertEqual(core.clipped("abcd", 4), "abcd")
        self.assertEqual(core.shown_top(25.002, 25), 25.1)
        self.assertEqual(core.shown_top(25.4, 25), 25.4)
        self.assertEqual(core.compact_number(99_999_999_999), "99,999,999,999")
        self.assertEqual(core.compact_number(10**12), "1 Trillion")
        self.assertEqual(core._finite_number(float("nan"), -1), -1)
        self.assertEqual(core._finite_number(True, -1), -1)
        self.assertEqual(core._finite_number(Decimal("1e500")), Decimal("1e500"))
        self.assertEqual(core._safe_sum([Decimal("1e1000"), Decimal("1e1000")]), Decimal("2e1000"))

        raw = ('<svg width="480" viewBox="0 0 480 200"><style>.x{opacity:0.5}</style>'
               '<title>Rank ×1,234.5</title><text x="12.5" y="20">1,234,567 · ×9.72 · @user.1.2 · v1.2.3</text></svg>')
        loc = core.localize_svg_numbers(raw)
        self.assertIn('data-num-locale="vi"', loc)
        self.assertIn("1.234.567", loc)
        self.assertIn("×9,72", loc)
        self.assertIn("×1.234,5", loc)
        self.assertIn('x="12.5"', loc)
        self.assertIn("opacity:0.5", loc)
        self.assertIn("v1.2.3", loc)

    def test_rank_score_grades_needs_mix_and_side_quest(self):
        # Monotonicity, negative clamping, overflow safety past 10^308
        self.assertEqual(core.readme_rank(0, 0, 0, 0, 0, 0), "C")
        self.assertAlmostEqual(core.rank_score(-5, -1, 0, 0, -2, 0), 100.0)
        self.assertEqual(core.readme_rank(10**500, 10**500, 10**500, 10**500, 10**500, 10**500), "S")
        self.assertLess(core.rank_score(1000, 50, 25, 2, 50, 10), core.rank_score(0, 0, 0, 0, 0, 0))

        # Exact 37.5% cutoff: 3.0 + (4*550/600 + 50/60) = 7.5 -> 37.5% -> A- (roadmap targets A, never A-)
        exact_aminus = (1000, 50, 0, 2, 550, 50)
        self.assertEqual(core.rank_score(*exact_aminus), 37.5)
        self.assertEqual(core.readme_rank(*exact_aminus), "A-")
        self.assertEqual(core.rank_needs(exact_aminus, 4, 37.5), 0)
        body = []
        _, note = rank_card.rank_panel(body, 114, "A-", exact_aminus)
        self.assertIn("to A", note)
        self.assertNotIn("to A-", note)
        self.assertIn("A-", "\n".join(body))

        # rank_needs hits target exactly and returns None when impossible
        counts = (200, 5, 3, 2, 10, 5)
        target = 50.0
        for idx in range(6):
            need = core.rank_needs(counts, idx, target)
            if need is not None:
                bumped = [c + (need if i == idx else 0) for i, c in enumerate(counts)]
                self.assertLessEqual(core.rank_score(*bumped), target)
                if need > 0:
                    less = [c + (need - 1 if i == idx else 0) for i, c in enumerate(counts)]
                    self.assertGreater(core.rank_score(*less), target)
        self.assertIsNone(core.rank_needs((0, 0, 0, 0, 0, 0), 2, 1.0))  # issues alone can't hit S

        # rank_mix reaches Top 0.00% cleanly when no single stat can
        near_s = (10000, 500, 200, 100, 5000, 1000)
        mixed = core.rank_mix(near_s, core.TOP_ZERO)
        self.assertTrue(any(mixed))
        self.assertLessEqual(core.rank_score(*(c + (m or 0) for c, m in zip(near_s, mixed))), core.TOP_ZERO)

        # side_quest offers a multi-stat alternative when some stats are stuck alone
        alone = [core.rank_needs(counts, i, 25.0) for i in range(6)]
        quest = core.side_quest(counts, 25.0, alone)
        if quest:
            self.assertGreater(len(quest), 1)
            self.assertLessEqual(core.rank_score(*(c + quest.get(i, 0) for i, c in enumerate(counts))), 25.0)

        # Smooth side_quest never bounces commits/PRs/issues/stars upward during monotonic Grade A- progress
        a_minus_seq = (
            (2859, 98, 36, 131, 37, 3),
            (2864, 100, 37, 131, 37, 3),
            (2869, 101, 39, 131, 37, 3),
            (2873, 102, 40, 131, 37, 3),
            (2879, 102, 40, 131, 37, 3),
            (2881, 103, 41, 131, 37, 3),
            (2886, 104, 41, 131, 37, 3),
        )
        prev_q = None
        for step_counts in a_minus_seq:
            step_alone = [core.rank_needs(step_counts, i, 25.0) for i in range(6)]
            step_q = core.side_quest(step_counts, 25.0, step_alone)
            self.assertGreater(len(step_q), 1)
            self.assertLessEqual(core.rank_score(*(c + step_q.get(i, 0) for i, c in enumerate(step_counts))), 25.0)
            if prev_q is not None:
                self.assertEqual(set(step_q), set(prev_q))
                for idx in step_q:
                    self.assertLessEqual(step_q[idx], prev_q[idx], f"stat {idx} bounced upward at {step_counts}")
            prev_q = step_q

        # Devin Review regression: side_quest never includes a redundant task whose omission still hits target
        dev_counts = (344, 10, 1, 1, 4, 30)
        dev_alone = [core.rank_needs(dev_counts, i, 75.0) for i in range(6)]
        dev_q = core.side_quest(dev_counts, 75.0, dev_alone)
        self.assertGreater(len(dev_q), 1)
        self.assertLessEqual(core.rank_score(*(c + dev_q.get(i, 0) for i, c in enumerate(dev_counts))), 75.0)
        for omit in dev_q:
            without = {k: v for k, v in dev_q.items() if k != omit}
            self.assertGreater(core.rank_score(*(c + without.get(i, 0) for i, c in enumerate(dev_counts))), 75.0)

        # CodeRabbit regression: star-only progress (901 -> 902 stars at target 25.0) decreases star suggestion
        cr_901 = (200, 30, 100, 100, 901, 1000)
        cr_902 = (200, 30, 100, 100, 902, 1000)
        q_901 = core.side_quest(cr_901, 25.0, [core.rank_needs(cr_901, i, 25.0) for i in range(6)])
        q_902 = core.side_quest(cr_902, 25.0, [core.rank_needs(cr_902, i, 25.0) for i in range(6)])
        self.assertEqual((q_901[1], q_901[2]), (q_902[1], q_902[2]))
        self.assertLess(q_902[4], q_901[4])

        # Devin Review regressions: pre-prune candidate ranking & static trim order prevent follower jumps (111->112 and 3->4)
        f_111 = (1345, 54, 43, 12, 258, 111)
        f_112 = (1345, 54, 43, 12, 258, 112)
        q_111 = core.side_quest(f_111, 25.0, [core.rank_needs(f_111, i, 25.0) for i in range(6)])
        q_112 = core.side_quest(f_112, 25.0, [core.rank_needs(f_112, i, 25.0) for i in range(6)])
        self.assertLessEqual(core.rank_score(*(c + q_112.get(i, 0) for i, c in enumerate(f_112))), 25.0)
        self.assertLessEqual(q_112.get(5, 0), q_111.get(5, 0))

        f_3 = (13, 9, 0, 2, 12, 3)
        f_4 = (13, 9, 0, 2, 12, 4)
        q_3 = core.side_quest(f_3, 75.0, [core.rank_needs(f_3, i, 75.0) for i in range(6)])
        q_4 = core.side_quest(f_4, 75.0, [core.rank_needs(f_4, i, 75.0) for i in range(6)])
        self.assertLessEqual(core.rank_score(*(c + q_4.get(i, 0) for i, c in enumerate(f_4))), 75.0)
        self.assertLessEqual(q_4.get(5, 0), q_3.get(5, 0))

        # Devin Review regressions: pushed trim fallback preserves A+ side quest & actual post-prune coverage avoids B+ star jumps
        ap_counts = (8030, 82, 24, 49, 2265, 2934)
        ap_alone = [core.rank_needs(ap_counts, i, 12.5) for i in range(6)]
        ap_q = core.side_quest(ap_counts, 12.5, ap_alone)
        self.assertGreater(len(ap_q), 1)
        self.assertLessEqual(core.rank_score(*(c + ap_q.get(i, 0) for i, c in enumerate(ap_counts))), 12.5)
        for idx, amount in ap_q.items():
            if ap_alone[idx] is not None and ap_alone[idx] <= core.MOST_OF_ANYTHING:
                self.assertLessEqual(amount, 0.95 * ap_alone[idx])

        bp_52 = (1131, 5, 52, 1, 269, 81)
        bp_53 = (1131, 5, 53, 1, 269, 81)
        q_52 = core.side_quest(bp_52, 37.5, [core.rank_needs(bp_52, i, 37.5) for i in range(6)])
        q_53 = core.side_quest(bp_53, 37.5, [core.rank_needs(bp_53, i, 37.5) for i in range(6)])
        self.assertEqual(set(q_52), set(q_53))
        self.assertLessEqual(q_53[4], q_52[4])
        self.assertLessEqual(core.rank_score(*(c + q_53.get(i, 0) for i, c in enumerate(bp_53))), 37.5)

        # Devin Review regression: fixed-order trim first on pushed ties keeps followers decreasing (1516->1517 at B)
        bm_1516 = (232, 24, 123, 0, 24, 1516)
        bm_1517 = (232, 24, 123, 0, 24, 1517)
        q_1516 = core.side_quest(bm_1516, 62.5, [core.rank_needs(bm_1516, i, 62.5) for i in range(6)])
        q_1517 = core.side_quest(bm_1517, 62.5, [core.rank_needs(bm_1517, i, 62.5) for i in range(6)])
        self.assertLessEqual(core.rank_score(*(c + q_1516.get(i, 0) for i, c in enumerate(bm_1516))), 62.5)
        self.assertLessEqual(core.rank_score(*(c + q_1517.get(i, 0) for i, c in enumerate(bm_1517))), 62.5)
        self.assertLess(q_1517[5], q_1516[5])

    def test_contribution_metrics_and_streak_status_pills(self):
        today = date(2026, 12, 20)
        joined = date(2026, 1, 1)
        hist = {today - timedelta(days=i): 3 for i in range(10)}
        hist[today - timedelta(days=20)] = 2
        m = core.contribution_metrics(hist, joined, today)
        self.assertEqual((m["current"], m["longest"], m["record"], m["active_30"]), (10, 10, True, 11))
        self.assertEqual(len(m["counts_30"]), 30)
        self.assertEqual(m["heat_type"], core.heat_palette(11)[1])

        # Huge counts never overflow avg_365
        huge = core.contribution_metrics({today: 10**400}, joined, today)
        self.assertTrue(math.isfinite(huge["avg_365"]))

        # Every streak status branch
        self.assertEqual(rank_card.streak_status(0, 0, False, None), rank_card.FIRST_COMMIT)
        self.assertTrue(rank_card.streak_status(0, 5, False, 3))
        self.assertIn("14", rank_card.streak_status(0, 5, False, 14))
        self.assertEqual(rank_card.streak_status(7, 7, True, 0), rank_card.MILESTONES[7])
        self.assertTrue(rank_card.streak_status(20, 20, True, 0))
        self.assertIn("30", rank_card.streak_status(1, 30, False, 0))
        self.assertEqual(rank_card.streak_status(9, 10, False, 0), rank_card.LAST_DAYS[2])
        self.assertTrue(rank_card.streak_status(5, 20, False, 0))


class TestRankStreakCardRendering(unittest.TestCase):
    def test_wcag_contrast_across_all_rank_and_pace_themes(self):
        for grade, (grad, dark_acc, light_badge, _) in rank_card.RANK_THEMES.items():
            with self.subTest(grade=grade):
                self.assertGreaterEqual(_contrast("#ffffff", grad[0]), 4.5)
                self.assertGreaterEqual(_contrast(light_badge, "#f6f8fa"), 4.5)
                self.assertGreaterEqual(_contrast(dark_acc, "#161b22"), 4.5)
        for _, light, dark in rank_card.PACE:
            self.assertGreaterEqual(_contrast(light, "#f7faf9"), 4.5)
            self.assertGreaterEqual(_contrast(dark, "#0d1318"), 4.5)

    def test_render_normal_unknown_missing_history_and_summit_cards(self):
        today, joined = date(2026, 12, 20), date(2024, 1, 1)
        hist = {today - timedelta(days=i): (i % 5) + 1 for i in range(45)}

        with temp_workdir(), contextlib.redirect_stdout(io.StringIO()):
            # Standard B+ card with gloss/shimmer + rainbow on record streak
            counts = (2560, 40, 20, 65, 12, 30)
            rank_card.render_rank_streak(hist, joined, today, core.readme_rank(*counts), counts)
            svg = Path("images/metrics-activity.svg").read_text(encoding="utf8")
            ET.fromstring(svg)
            self.assertIn('class="streak-flow"', svg)
            self.assertIn('class="streak-wave"', svg)
            self.assertIn('class="rank-scan"', svg)
            self.assertIn('class="rank-tip"', svg)
            self.assertIn('class="fx heat-glint"', svg)
            self.assertIn('strip-accent-line heat-today', svg)
            self.assertIn("@keyframes heat-glint", svg)
            self.assertIn("@keyframes heat-breathe", svg)
            # Devin Review regression: active heatmap data tiles keep solid legend fills (never animated opacity)
            self.assertNotIn("heat-cell", svg)
            self.assertIn("bar-gloss", svg)
            self.assertIn("Best streak", svg)

            # Empty heatmap days stay static track (no heat-glint overlay on zero-contribution days)
            rank_card.render_rank_streak({today - timedelta(days=35): 1}, joined, today, "C", (20, 0, 1, 0, 0, 0))
            svg_quiet = Path("images/metrics-activity.svg").read_text(encoding="utf8")
            ET.fromstring(svg_quiet)
            self.assertNotIn('class="fx heat-glint"', svg_quiet)
            self.assertIn('strip-accent-line heat-today', svg_quiet)

            # High-grade card with a multi-stat quest renders cascading quest-ping mini-bars
            q_counts = (5000, 150, 80, 120, 80, 40)
            rank_card.render_rank_streak(hist, joined, today, core.readme_rank(*q_counts), q_counts)
            svg_q = Path("images/metrics-activity.svg").read_text(encoding="utf8")
            ET.fromstring(svg_q)
            self.assertIn('class="quest-ping"', svg_q)

            # Unknown rank (partial counts)
            rank_card.render_rank_streak(hist, joined, today, None, (100, None, 5, 2, 1, 0))
            svg_unk = Path("images/metrics-activity.svg").read_text(encoding="utf8")
            ET.fromstring(svg_unk)
            self.assertIn("Rank unknown", svg_unk)

            # Missing daily history still renders rank card
            rank_card.render_rank_streak(None, joined, today, "A", counts)
            svg_nohist = Path("images/metrics-activity.svg").read_text(encoding="utf8")
            ET.fromstring(svg_nohist)
            self.assertIn("Didn&#x27;t load. Try again", svg_nohist)

            # Conqueror S★ summit card
            god = (10**9, 10**9, 10**9, 10**9, 10**9, 10**9)
            self.assertTrue(rank_card.conquered("S", god))
            self.assertEqual(rank_card.tier("S", god), rank_card.CONQUEROR)
            rank_card.render_rank_streak(hist, joined, today, "S", god)
            svg_s = Path("images/metrics-activity.svg").read_text(encoding="utf8")
            ET.fromstring(svg_s)
            self.assertIn("Top 0.00% reached", svg_s)
            self.assertIn("999 Femtillion", svg_s)
            self.assertIn("rb-clip", svg_s)
            self.assertIn("#ffe45e", svg_s)

    def test_esports_rank_crest_stat_ratios_and_progressive_tiers(self):
        # Stat ratios follow calculateRank curves cleanly, clamp huge ints & ignore bool/None/negatives
        ratios = rank_card.rank_stat_ratios((1000, 50, 25, 2, 50, 10))
        for r in ratios:
            self.assertAlmostEqual(r, 0.5, places=6)
        self.assertEqual(rank_card.rank_stat_ratios((10**500,) * 6), [1.0] * 6)
        self.assertEqual(rank_card.rank_stat_ratios((None, True, -5, 0, 0, 0)), [None, None, 0.0, 0.0, 0.0, 0.0])
        self.assertEqual(rank_card.rank_stat_ratios(None, summit=True), [1.0] * 6)

        today, joined = date(2026, 12, 26), date(2022, 1, 1)
        hist = {today - timedelta(days=i): (i % 7) + 1 for i in range(60)}

        # Distinct stat profiles produce distinct crystal polygon shapes at the same grade
        c_commit_heavy = (4000, 10, 5, 50, 5, 10)
        c_star_heavy = (200, 5, 5, 2, 180, 100)
        self.assertNotEqual(
            rank_card.rank_stat_crystal(c_commit_heavy, ("#111", "#222", "#333", "#444"), "#fff", "#0ff", "#0ff", 2),
            rank_card.rank_stat_crystal(c_star_heavy, ("#111", "#222", "#333", "#444"), "#fff", "#0ff", "#0ff", 2),
        )

        # Every rank tier renders valid XML with progressive Esports Crest upgrades & lite motion from Unknown/C -> S★
        tier_cases = (
            (None, (100, None, 5, 2, 1, 0), ("rb-clip", 'stroke-dasharray="4 3"'), ("url(#rb-aura)", 'class="rb-chev"', 'class="rb-orbit"', 'class="rb-sheen"')),
            ("C", (20, 0, 1, 0, 0, 0), ("rb-clip", "url(#rb-aura)", 'class="rb-chev"', 'class="rb-breathe"'), ("url(#rb-glow)", 'class="rb-orbit"', 'class="rb-sheen"')),
            ("B+", (3200, 48, 28, 70, 22, 40), ("url(#rb-aura)", "url(#rb-edge)", 'class="rb-chev"', 'class="rb-breathe"'), ("url(#rb-glow)", 'class="rb-orbit"', 'class="rb-sheen"')),
            ("A-", (3200, 75, 40, 120, 45, 50), ("url(#rb-aura2)", 'class="rb-twinkle"', 'class="rb-orbit"', "url(#rb-glow)"), ('class="rb-sheen"', 'class="rb-halo"')),
            ("A+", (6000, 180, 90, 250, 220, 180), ('class="rb-sheen"', 'class="rb-orbit"', 'rotate(-17'), ("rotate(19", 'class="rb-halo"')),
            ("S", (30000, 800, 400, 800, 6000, 2500), ("#00e5ff", "rotate(-19", "rotate(19", 'class="rb-sheen"', 'class="rb-orbit"'), ("Top 0.00% reached", 'class="rb-halo"')),
            ("S", (10**9, 10**9, 10**9, 10**9, 10**9, 10**9), ("url(#prism)", "#ffe45e", 'class="rb-sheen"', 'class="rb-orbit"', 'class="rb-halo"', "Top 0.00% reached"), ()),
        )
        with temp_workdir(), contextlib.redirect_stdout(io.StringIO()):
            for grade, counts, must_have, must_not_have in tier_cases:
                with self.subTest(grade=grade, conquered=rank_card.conquered(grade, counts)):
                    rank_card.render_rank_streak(hist, joined, today, grade, counts)
                    svg = Path("images/metrics-activity.svg").read_text(encoding="utf8")
                    ET.fromstring(svg)
                    self.assertIn("prefers-reduced-motion: reduce", svg)
                    for token in must_have:
                        self.assertIn(token, svg)
                    for token in must_not_have:
                        self.assertNotIn(token, svg)


if __name__ == "__main__":
    unittest.main()
