"""Unit & rollover stress tests for the Hidden-Stats Coding-IDE AI Roast card (`tools/daily_roast.py`)."""

import json
import random
import tempfile
import unittest
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from tests.helpers import REPO_ROOT
from metrics import github as gh_mod, wakatime_card as wc
from tools import daily_roast as dr


class TestDailyRoast(unittest.TestCase):
    def test_readme_placement_under_quotes_and_rank_progress_math(self):
        self.assertAlmostEqual(dr.rank_progress_pct("A-", 34.4), 24.8, places=1)
        self.assertEqual(dr.rank_progress_pct("S", 0.4), 60.0)
        self.assertEqual(dr.rank_progress_pct(None, 50.0), 0.0)

        # daily-roast.svg sits at the bottom of ## Quotes (below ai-quote-xkcd.svg, before ## Pet)!
        readme = (REPO_ROOT / "README.md").read_text(encoding="utf8")
        q_pos = readme.index("## Quotes")
        xkcd_pos = readme.index("ai-quote-output/images/ai-quote-xkcd.svg")
        roast_pos = readme.index("metrics-output/images/daily-roast.svg")
        pet_pos = readme.index("## Pet")
        self.assertLess(q_pos, xkcd_pos)
        self.assertLess(xkcd_pos, roast_pos)
        self.assertLess(roast_pos, pet_pos)

    def test_hidden_stats_diff_wakatime_time_only_midnight_reset_and_coding_svg(self):
        t_day = date(2026, 12, 30)
        t1 = datetime(2026, 12, 30, 9, 0, tzinfo=dr.TZ_VN)
        t2 = datetime(2026, 12, 30, 12, 0, tzinfo=dr.TZ_VN)
        t3 = datetime(2026, 12, 30, 15, 0, tzinfo=dr.TZ_VN)
        t3_fast = datetime(2026, 12, 30, 15, 15, tzinfo=dr.TZ_VN)
        t_next = datetime(2026, 12, 31, 3, 0, tzinfo=dr.TZ_VN)

        giant_xp_1 = "222953557118779124248820233900714299728732093318448995161008" + "0" * 309
        giant_xp_2 = "250000000000000000000000000000000000000000000000000000000000" + "0" * 315

        s1 = dr.build_snapshot(
            ("A-", 34.4), (3100, 120, 40, 130, 30, 5), {t_day: 5}, t_day,
            waka={"today_seconds": 1800},
            pet_state={"xp": giant_xp_1, "lines": [50000, 10000], "feeds": 2, "plays": 1, "streak": 9},
        )
        # Verify WakaTime snapshot is strictly TIME ONLY (no lines/prompts keys!)
        self.assertNotIn("waka_lines", s1)
        self.assertNotIn("waka_prompts", s1)
        self.assertEqual(s1["waka_today_sec"], 1800)

        s2 = dr.build_snapshot(
            ("A", 23.0), (3125, 124, 42, 135, 32, 6), {t_day: 30, t_day - timedelta(days=1): 10}, t_day,
            waka={"today_seconds": 9600},
            pet_state={"xp": giant_xp_2, "lines": [56000, 12000], "feeds": 4, "plays": 2, "streak": 10},
        )
        s3 = dict(s2)

        ai_briefs = []

        def fake_ai(brief, hist):
            ai_briefs.append(dict(brief))
            return (
                f"Cày {{codeblock: git_push}} cháy máy ở cửa sổ {brief['window']} 🔥",
                f"Trình Biên Dịch #{len(ai_briefs)} (Song Tử 4)",
            )

        doc = dr.load_roast_state(None)
        dr.update_roast_state(doc, s1, t1, fetch_fn=fake_ai, rng=random.Random(1))
        self.assertEqual(len(ai_briefs), 1)
        self.assertIn("ZERO CHANGES", ai_briefs[-1]["window_delta"])

        # Active 3h burst with hidden milestones -> fed to AI brief, NEVER dumped as tables on SVG!
        dr.update_roast_state(doc, s2, t2, fetch_fn=fake_ai, rng=random.Random(2))
        self.assertFalse(doc["idle"])
        self.assertIn("Rank A-->A", ai_briefs[-1]["window_delta"])
        self.assertIn("+25 commits", ai_briefs[-1]["window_delta"])
        self.assertIn("+5 reviews", ai_briefs[-1]["window_delta"])
        self.assertIn("WakaTime +2h 10m coding time", ai_briefs[-1]["window_delta"])
        self.assertIn("RANK UP A-->A", " | ".join(doc["milestones"]))
        self.assertIn("CODED 2h+ TODAY", " | ".join(doc["milestones"]))

        # Render coding-IDE SVG and verify clean code-editor chrome + DD-MM-YYYY 24h stamp + clean Ln statusbar (no +07 / hidden-stats text)!
        with tempfile.TemporaryDirectory() as tmp:
            svg_p = dr.render_roast_svg(doc, Path(tmp) / "roast.svg")
            txt = svg_p.read_text(encoding="utf8")
            ET.fromstring(txt)
            for token in ("roast.log", "git:main", "30-12-2026 12:00", "UTF-8 · LF</text>", "git review", "--roast", "@wikiepeidia", "LIVE CODE ROAST",
                          "prefers-color-scheme: dark", "prefers-reduced-motion: reduce"):
                self.assertIn(token, txt)
            for forbidden in ("+07", "hidden stats", "~3h diff", "resets 00:00", "WINDOW (UTC+7)", "PET LV ", "WAKA ", "RANK PROGRESS"):
                self.assertNotIn(forbidden, txt)

            # Live-observed mixed CJK + long English/numeric word must NEVER split mid-word (e.g. "149.3O" / "ctogintillion")!
            jp_doc = {
                "date": "2026-12-30",
                "last_ts": "2026-12-30T16:41:00+07:00",
                "idle": False,
                "roast": [
                    "GitHubで0コミット、0PR、0イシュー、0レビュー。スタックはまるで無人島。WakaTimeは4h49mだが、コードは草を刈るだけ。Petは149.3Octogintillion？それはペットじゃなくて、エラーの山だ。",
                    "Kurohige（ChatGPT-4）",
                ],
            }
            jp_svg = dr.render_roast_svg(jp_doc, Path(tmp) / "jp.svg").read_text(encoding="utf8")
            ET.fromstring(jp_svg)
            jp_body = jp_svg.split("</title>", 1)[1]
            self.assertIn("30-12-2026 16:41", jp_body)
            self.assertNotIn("+07", jp_svg)
            self.assertIn("149.3Octogintillion", jp_body)
            self.assertIn("WakaTime", jp_body)
            self.assertIn("4h49m", jp_body)

        # Idle 3h window -> triggers AFK roast; rapid rerun 15m later AND consecutive AFK run 3h later reuse it (saves free AI quota!)
        dr.update_roast_state(doc, s3, t3, fetch_fn=fake_ai, rng=random.Random(3))
        self.assertTrue(doc["idle"])
        self.assertEqual(len(ai_briefs), 3)
        self.assertIn("ZERO CHANGES", ai_briefs[-1]["window_delta"])
        dr.update_roast_state(doc, s3, t3_fast, fetch_fn=fake_ai, rng=random.Random(4))
        self.assertEqual(len(ai_briefs), 3)
        dr.update_roast_state(doc, s3, t3 + timedelta(hours=3), fetch_fn=fake_ai, rng=random.Random(4))
        self.assertEqual(len(ai_briefs), 3)
        # After 6h consecutive AFK cooldown expires -> generates fresh AFK roast!
        dr.update_roast_state(doc, s3, t3 + timedelta(hours=6), fetch_fn=fake_ai, rng=random.Random(4))
        self.assertEqual(len(ai_briefs), 4)

        # Midnight rollover: resets milestones, keeps prior closing baseline, awards 2h+ coding milestone cleanly!
        s_next = dict(s2, commits=3127, waka_today_sec=7500)
        dr.update_roast_state(doc, s_next, t_next, fetch_fn=fake_ai, rng=random.Random(5))
        self.assertEqual(doc["date"], "2026-12-31")
        self.assertEqual(doc["last_window_delta"]["commits"], 2)
        self.assertEqual(doc["last_window_delta"]["waka_sec"], 7500)
        self.assertIn("CODED 2h+ TODAY", doc["milestones"])

        # Idle window after active earlier window falls back to IDLE_FALLBACK_ROASTS when offline!
        dr.update_roast_state(doc, dict(s_next), datetime(2026, 12, 31, 6, 0, tzinfo=dr.TZ_VN), fetch_fn=lambda b, h: None, rng=random.Random(6))
        self.assertIn(tuple(doc["roast"]), dr.IDLE_FALLBACK_ROASTS)

        # Incomplete/failed GitHub search returns None -> carries forward baseline with 0 phantom delta!
        def fake_incomplete(ep, attempts=3):
            if "search/commits" in ep:
                return {"total_count": 2400, "incomplete_results": True}
            if "is:pr" in ep:
                raise RuntimeError("502")
            return {"total_count": 48, "incomplete_results": False}
        with patch.object(gh_mod, "gh", side_effect=fake_incomplete):
            pub = gh_mod.public_activity_counts("wikiepeidia", stars=31, followers=3, public_reviews=12)
        self.assertEqual(pub, (None, None, 48, 12, 31, 3))
        partial = dr.build_snapshot(("A", 23.0), pub, None, date(2026, 12, 31))
        prev_commits, prev_prs = doc["last"]["commits"], doc["last"]["prs"]
        dr.update_roast_state(doc, partial, datetime(2026, 12, 31, 9, 0, tzinfo=dr.TZ_VN), fetch_fn=fake_ai, rng=random.Random(7))
        self.assertEqual(doc["last_window_delta"]["commits"], 0)
        self.assertEqual(doc["last_window_delta"]["prs"], 0)
        self.assertEqual(doc["last"]["commits"], prev_commits)
        self.assertEqual(doc["last"]["prs"], prev_prs)

        # WakaTime render_wakatime returns strictly TIME ONLY (`today_seconds` + `yesterday_seconds`)!
        fake_now = datetime(2026, 12, 30, 15, 0, tzinfo=dr.TZ_VN)
        days_payload = [
            {"range": {"date": "2026-12-29"}, "grand_total": {"total_seconds": 5400, "ai_additions": 777}},
            {"range": {"date": "2026-12-30"}, "grand_total": {"total_seconds": 3600, "ai_additions": 99999}},
        ]
        with patch.dict("os.environ", {"WAKATIME_TOKEN": "waka_test"}), \
             patch.object(wc, "waka_optional", side_effect=lambda ep, t, d, s=None: days_payload if ep.startswith("summaries") else {"total_seconds": 999999}), \
             patch.object(wc, "wakatime_archive", None), \
             patch.object(wc.core, "save"):
            w_snap = wc.render_wakatime(frozenset(), now=fake_now)
        self.assertEqual(w_snap, {"today_seconds": 3600, "yesterday_seconds": 5400})

        # Individual public review submissions counted via daily_history() (0 extra API calls)
        fake_hist = {
            "contributionsCollection": {
                "commits": [], "issues": [], "prs": [],
                "reviews": [
                    {"repository": {"id": "r1", "name": "pub", "visibility": "PUBLIC"}, "contributions": {"totalCount": 5}},
                    {"repository": {"id": "r2", "name": "priv", "visibility": "PRIVATE"}, "contributions": {"totalCount": 99}},
                ],
                "created": {"nodes": [], "pageInfo": {"hasNextPage": False}},
                "contributionCalendar": {"weeks": [{"contributionDays": [{"date": "2026-12-30", "contributionCount": 2}]}]},
            }
        }
        hist_stats = {}
        with patch.object(gh_mod, "graphql_user", return_value=fake_hist):
            gh_mod.daily_history("wikiepeidia", date(2026, 12, 30), date(2026, 12, 30), stats_out=hist_stats)
        self.assertEqual(hist_stats["public_reviews"], 5)

        # Shared captured_at at 23:59 prevents midnight spillover in main()
        with tempfile.TemporaryDirectory() as tmp_m:
            snap_file = Path(tmp_m) / ".metrics-snapshot.json"
            snap_file.write_text(json.dumps({
                "rank": ["A-", 34.0], "counts": [10, 2, 1, 3, 5, 1], "today": "2026-12-30",
                "captured_at": "2026-12-30T23:59:00+07:00", "streak": 5, "longest_streak": 10,
                "today_contribs": 4, "waka": {"today_seconds": 18000},
            }), encoding="utf8")
            with patch.object(dr, "_git_read_branch_file", return_value=None), \
                 patch.object(dr, "_fetch_roast", return_value=("Đêm khuya cày ác quá!", "Bot")), \
                 patch.object(dr, "SVG_PATH", Path(tmp_m) / "roast.svg"), \
                 patch.object(dr, "JSON_PATH", Path(tmp_m) / "roast.json"):
                dr.main([str(snap_file)])
            saved = json.loads((Path(tmp_m) / "roast.json").read_text(encoding="utf8"))
            self.assertEqual(saved["date"], "2026-12-30")
            self.assertEqual(saved["last_ts"], "2026-12-30T23:59:00+07:00")
            self.assertNotIn("today_contribs", saved["last"])
            self.assertNotIn("today_contribs", saved["day_start"])
            self.assertFalse(snap_file.exists())

    def test_rtl_xss_and_30_day_rollover_stress(self):
        doc = dr.load_roast_state(None)
        rng = random.Random(2026)
        start = datetime(2027, 1, 1, 0, 0, tzinfo=dr.TZ_VN)
        commits = 100
        seen_briefs = []
        with tempfile.TemporaryDirectory() as tmp:
            for step in range(360):  # 45 days × 8 runs/day -> tests 24h, 7d, 30d horizons AND bounded JSON cap!
                now = start + timedelta(hours=step * 3)
                if step % 3 != 0:
                    commits += rng.randint(1, 4)
                snap = dr.build_snapshot(
                    ("A-", max(25.1, 35.0 - step * 0.02)),
                    (commits, 10 + step // 20, 5 + step // 40, 20 + step // 10, 10, 3),
                    {now.date(): step % 15}, now.date(),
                    waka={"today_seconds": (now.hour * 400) if step % 2 else 0},
                    pet_state={"xp": str(10 ** 12 + step * 10 ** 10), "lines": [1000 + step * 25, 0], "feeds": 1, "plays": 1},
                )
                dr.update_roast_state(
                    doc, snap, now,
                    fetch_fn=lambda b, h: (seen_briefs.append(dict(b)), (f"Roast {len(seen_briefs)}", "Bot"))[1],
                    rng=rng,
                )
            self.assertLessEqual(len(doc["hourly_ring"]), dr.MAX_HOURLY_RING)
            self.assertLessEqual(len(doc["daily_history"]), dr.MAX_DAILY_HISTORY)
            self.assertLess(len(json.dumps(doc)), 25_000)
            # Final brief at day 45 has true 24h, 7d, AND 30d comparative diffs populated!
            last_b = seen_briefs[-1]
            self.assertIn("(24h)", last_b["delta_24h"])
            self.assertIn("(7d)", last_b["delta_7d"])
            self.assertIn("(30d)", last_b["delta_30d"])
            self.assertIn("commits", last_b["delta_7d"])
            self.assertIn("commits", last_b["delta_30d"])
            self.assertIn("WakaTime", last_b["delta_30d"])

            doc["roast"] = ["لماذا صفر تغييرات؟ <script>alert(1)</script> {codeblock: خطأ < 2} 💀", "<Bot> (جيميني)"]
            out_svg = dr.render_roast_svg(doc, Path(tmp) / "rtl_xss.svg")
            raw = out_svg.read_text(encoding="utf8")
            ET.fromstring(raw)
            self.assertNotIn("<script>", raw)
            self.assertIn('direction="rtl"', raw)
            self.assertEqual(raw.count('class="tab-icon"'), 1)

    def test_transient_pet_waka_outage_and_active_rapid_rerun_preservation(self):
        t0 = datetime(2026, 12, 30, 9, 0, tzinfo=dr.TZ_VN)
        t1 = datetime(2026, 12, 30, 12, 0, tzinfo=dr.TZ_VN)
        t1_fast = datetime(2026, 12, 30, 12, 15, tzinfo=dr.TZ_VN)
        t2 = datetime(2026, 12, 30, 15, 0, tzinfo=dr.TZ_VN)
        t_next = datetime(2026, 12, 31, 3, 0, tzinfo=dr.TZ_VN)

        base_pet = {"xp": "5000000", "lines": [40000, 10000], "feeds": 5, "plays": 3, "streak": 7}
        s0 = dr.build_snapshot(("A-", 34.0), (100, 10, 5, 10, 20, 4), None, t0.date(), waka={"today_seconds": 3600}, pet_state=base_pet)
        s1 = dr.build_snapshot(("A-", 33.5), (108, 11, 5, 12, 20, 4), None, t1.date(), waka={"today_seconds": 7200}, pet_state={**base_pet, "xp": "5500000"})

        calls = []

        def fake_ai(brief, hist):
            calls.append(dict(brief))
            return (f"Roast #{len(calls)}", "Bot")

        doc = dr.load_roast_state(None)
        dr.update_roast_state(doc, s0, t0, fetch_fn=fake_ai)
        dr.update_roast_state(doc, s1, t1, fetch_fn=fake_ai)
        self.assertFalse(doc["idle"])
        self.assertEqual(doc["last_ts"], t1.isoformat(timespec="seconds"))

        # Rapid rerun 15m later with 0 changes AND transient pet/waka outage must keep idle=False, last_ts, and carry forward pet/waka!
        s_outage = dr.build_snapshot(("A-", 33.5), (108, 11, 5, 12, 20, 4), None, t1_fast.date(), waka={"today_seconds": None}, pet_state=None)
        dr.update_roast_state(doc, s_outage, t1_fast, fetch_fn=fake_ai)
        self.assertEqual(len(calls), 2)
        self.assertFalse(doc["idle"])
        self.assertEqual(doc["last_ts"], t1.isoformat(timespec="seconds"))
        self.assertEqual(doc["last"]["pet_lines"], 50000)
        self.assertEqual(doc["last"]["waka_today_sec"], 7200)

        # Next normal 3h run when pet & WakaTime recover -> exact incremental delta (no phantom +50k lines / +2h spike!)
        s2 = dr.build_snapshot(("A-", 33.5), (108, 11, 5, 12, 20, 4), None, t2.date(), waka={"today_seconds": 9000}, pet_state={**base_pet, "xp": "5500000", "lines": [40100, 10000]})
        dr.update_roast_state(doc, s2, t2, fetch_fn=fake_ai)
        self.assertEqual(doc["last_window_delta"]["pet_lines"], 100)
        self.assertEqual(doc["last_window_delta"]["waka_sec"], 1800)

        # After midnight rollover, missing WakaTime does NOT carry yesterday's 9000s into the new day!
        s_next_outage = dr.build_snapshot(("A-", 33.5), (108, 11, 5, 12, 20, 4), None, t_next.date(), waka={"today_seconds": None}, pet_state=None)
        dr.update_roast_state(doc, s_next_outage, t_next, fetch_fn=fake_ai)
        self.assertIsNone(doc["last"]["waka_today_sec"])
        self.assertEqual(doc["last_window_delta"]["waka_sec"], 0)
        self.assertEqual(doc["last"]["pet_lines"], 50100)

    def test_midnight_waka_recovery_streak_deltas_and_no_private_today_contribs(self):
        # 1. Legacy persisted today_contribs is scrubbed on load & never emitted by build_snapshot.
        legacy = dr.load_roast_state(json.dumps({
            "date": "2026-12-30",
            "day_start": {"commits": 20, "today_contribs": 99},
            "last": {"commits": 20, "today_contribs": 99},
        }))
        self.assertNotIn("today_contribs", legacy["day_start"])
        self.assertNotIn("today_contribs", legacy["last"])

        briefs = []

        def capture_ai(brief, hist):
            briefs.append(dict(brief))
            return (f"Roast {len(briefs)}", "Bot")

        # 2. Cross-midnight rollover: 21:53 (20 commits, 1h waka) -> 22:30 (+1 commit, +30m waka) -> 00:53 (0m today, 1h30m yesterday)
        t_eve = datetime(2026, 12, 30, 21, 53, tzinfo=dr.TZ_VN)
        t_mid = datetime(2026, 12, 31, 0, 53, tzinfo=dr.TZ_VN)
        t_am = datetime(2026, 12, 31, 3, 53, tzinfo=dr.TZ_VN)

        s_eve = dr.build_snapshot(
            ("A-", 34.0), (20, 2, 1, 3, 5, 1), None, t_eve.date(),
            waka={"today_seconds": 3600, "yesterday_seconds": 1200},
            streak_info={"streak": 7, "longest_streak": 20},
        )
        self.assertNotIn("today_contribs", s_eve)
        doc = dr.load_roast_state(None)
        dr.update_roast_state(doc, s_eve, t_eve, fetch_fn=capture_ai)

        s_mid = dr.build_snapshot(
            ("A-", 34.0), (21, 2, 1, 3, 5, 1), None, t_mid.date(),
            waka={"today_seconds": 0, "yesterday_seconds": 5400},
            streak_info={"streak": 7, "longest_streak": 20},
        )
        dr.update_roast_state(doc, s_mid, t_mid, fetch_fn=capture_ai)
        self.assertFalse(doc["idle"])
        self.assertEqual(briefs[-1]["window"], "2026-12-30 21:53 -> 2026-12-31 00:53")
        self.assertEqual(doc["last_window_delta"]["commits"], 1)
        self.assertEqual(doc["last_window_delta"]["waka_sec"], 1800)  # +30m pre-midnight WakaTime recovered!
        self.assertIn("+1 commits", briefs[-1]["window_delta"])
        self.assertIn("WakaTime +30m coding time", briefs[-1]["window_delta"])
        # Yesterday's 22:30 commit does NOT bleed into Dec 31's day_start / TODAY TOTAL!
        self.assertEqual(doc["day_start"]["commits"], 21)

        # 3. Streak broken (7d -> 0d) with 0 commit/waka changes is NOT classified as idle/ZERO CHANGES!
        s_break = dr.build_snapshot(
            ("A-", 34.0), (21, 2, 1, 3, 5, 1), None, t_am.date(),
            waka={"today_seconds": 0, "yesterday_seconds": 5400},
            streak_info={"streak": 0, "longest_streak": 20},
        )
        dr.update_roast_state(doc, s_break, t_am, fetch_fn=capture_ai)
        self.assertFalse(doc["idle"])
        self.assertEqual(doc["last_window_delta"]["streak"], -7)
        self.assertIn("GitHub streak BROKEN (7d->0d)", briefs[-1]["window_delta"])
        self.assertIn("STREAK BROKEN 7d->0d", doc["milestones"])
        self.assertNotIn("ZERO CHANGES", briefs[-1]["window_delta"])

        # 4. Streak extended without beating longest_streak (3d -> 4d, longest=20) is also active!
        s_ext_prev = dict(s_break, streak=3)
        s_ext_cur = dict(s_break, streak=4)
        ext_delta = dr.compute_delta(s_ext_cur, s_ext_prev)
        self.assertEqual(ext_delta["streak"], 1)
        self.assertFalse(dr.is_zero_delta(ext_delta))
        ext_brief = dr._brief_for_ai("2026-12-31", "06:53 -> 09:53", ext_delta, ext_delta, [], s_ext_cur)
        self.assertIn("+1d GitHub streak", ext_brief["window_delta"])


if __name__ == "__main__":
    unittest.main()
