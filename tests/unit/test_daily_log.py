"""Unit & multi-day rollover stress tests for GitHub Daily Log (`tools/daily_log.py`)."""

import json
import random
import tempfile
import unittest
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from pathlib import Path

from tests.helpers import REPO_ROOT
from tools import daily_log as dl


class TestDailyLog(unittest.TestCase):
    def test_rank_progress_math_and_readme_placement(self):
        # Grade A- (ceiling 37.5, next target 25.0): score 34.4 -> ~24.8% (matches live card!)
        self.assertAlmostEqual(dl.rank_progress_pct("A-", 34.4), 24.8, places=1)
        self.assertEqual(dl.rank_progress_pct("A-", 25.0), 100.0)
        self.assertEqual(dl.rank_progress_pct("S", 0.4), 60.0)
        self.assertEqual(dl.rank_progress_pct("S", 0.0), 100.0)
        self.assertEqual(dl.rank_progress_pct(None, 50.0), 0.0)

        # README places daily-log.svg inside ## GitHub Stats right below Pacman and Activity Graph!
        readme = (REPO_ROOT / "README.md").read_text(encoding="utf8")
        stats_pos = readme.index("## GitHub Stats")
        pac_pos = readme.index("pacman-contribution-graph.svg")
        act_pos = readme.index("Activity Graph")
        log_pos = readme.index("metrics-output/images/daily-log.svg")
        lang_pos = readme.index("## Languages and tools")
        self.assertLess(stats_pos, pac_pos)
        self.assertLess(pac_pos, act_pos)
        self.assertLess(act_pos, log_pos)
        self.assertLess(log_pos, lang_pos)

    def test_3h_deltas_milestones_giant_pet_numbers_and_daily_reset(self):
        t_day = date(2026, 12, 30)
        t1 = datetime(2026, 12, 30, 9, 0, tzinfo=dl.TZ_VN)
        t2 = datetime(2026, 12, 30, 12, 0, tzinfo=dl.TZ_VN)
        t3 = datetime(2026, 12, 30, 15, 0, tzinfo=dl.TZ_VN)
        t3_fast = datetime(2026, 12, 30, 15, 15, tzinfo=dl.TZ_VN)  # rapid manual re-run inside 45m
        t_next = datetime(2026, 12, 31, 3, 0, tzinfo=dl.TZ_VN)     # midnight UTC+7 rollover!

        # Use a realistic giant 369-digit Pet XP to verify zero float overflow!
        giant_xp_1 = "222953557118779124248820233900714299728732093318448995161008" + "0" * 309
        giant_xp_2 = "250000000000000000000000000000000000000000000000000000000000" + "0" * 315

        snap1 = dl.build_snapshot(
            ("A-", 34.4), (3100, 120, 40, 130, 30, 5), {t_day: 5}, t_day,
            waka={"today_seconds": 1800, "ai_lines": 1000, "human_lines": 200, "ai_prompts": 10},
            pet_state={"xp": giant_xp_1, "lines": [50000, 10000], "feeds": 2, "plays": 1, "streak": 9},
        )
        # Window 1 -> 2: big gains + Rank Up A- -> A + WakaTime 2h+ + Code Storm + Star + Pet Cycle/Stage!
        snap2 = dl.build_snapshot(
            ("A", 23.0), (3125, 124, 42, 135, 32, 6), {t_day: 30, t_day - timedelta(days=1): 10}, t_day,
            waka={"today_seconds": 9600, "ai_lines": 5200, "human_lines": 800, "ai_prompts": 45},
            pet_state={"xp": giant_xp_2, "lines": [56000, 12000], "feeds": 4, "plays": 2, "streak": 10},
        )
        # Window 2 -> 3: ZERO changes (slacker / AFK window!)
        snap3 = dict(snap2)
        # Next day 03:00 after midnight reset: +2 commits, +30m WakaTime
        snap_next = dict(snap2, commits=3127, waka_today_sec=1800, waka_lines=6500, waka_ai_lines=5700)

        ai_calls = []

        def fake_ai(summary_vars, hist):
            ai_calls.append(dict(summary_vars))
            return (f"Phản ứng #{len(ai_calls)} cho {summary_vars['window']} 🔥", f"Bình Luận Viên #{len(ai_calls)} (Song Tử)")

        doc = dl.load_daily_log(None)
        dl.update_daily_log(doc, snap1, t1, fetch_fn=fake_ai, rng=random.Random(1))
        self.assertEqual(doc["date"], "2026-12-30")
        self.assertEqual(len(doc["entries"]), 1)
        self.assertEqual(len(ai_calls), 1)
        self.assertIn("ZERO CHANGES", ai_calls[-1]["window_delta"])

        dl.update_daily_log(doc, snap2, t2, fetch_fn=fake_ai, rng=random.Random(2))
        self.assertEqual(len(doc["entries"]), 2)
        self.assertEqual(doc["entries"][-1]["label"], "09:00 → 12:00")
        self.assertEqual(doc["entries"][-1]["delta"]["commits"], 25)
        self.assertEqual(doc["entries"][-1]["delta"]["prs"], 4)
        self.assertEqual(doc["entries"][-1]["delta"]["waka_sec"], 7800)
        self.assertEqual(doc["entries"][-1]["delta"]["pet_lines"], 8000)
        self.assertEqual(doc["entries"][-1]["delta"]["waka_lines"], 4800)
        self.assertEqual(doc["entries"][-1]["delta"]["total_lines"], 12800)
        # Milestones detected!
        ms_joined = " | ".join(doc["milestones"])
        self.assertIn("RANK UP A- → A", ms_joined)
        self.assertIn("CODED 2h+ TODAY", ms_joined)
        self.assertIn("CODE STORM", ms_joined)
        self.assertIn("+2 NEW STARS", ms_joined)

        # Window 2 -> 3: 0 changes -> still logs window + fires unhinged slacker AI reaction!
        dl.update_daily_log(doc, snap3, t3, fetch_fn=fake_ai, rng=random.Random(3))
        self.assertEqual(len(doc["entries"]), 3)
        self.assertTrue(doc["entries"][-1]["idle"])
        self.assertEqual(len(ai_calls), 3)
        self.assertIn("ZERO CHANGES", ai_calls[-1]["window_delta"])

        # Rapid re-run 15m later with identical stats -> merges in place & reuses AI reaction (0 wasted API calls!)
        dl.update_daily_log(doc, snap3, t3_fast, fetch_fn=fake_ai, rng=random.Random(4))
        self.assertEqual(len(doc["entries"]), 3)
        self.assertEqual(doc["entries"][-1]["label"], "12:00 → 15:15")
        self.assertEqual(len(ai_calls), 3)

        # Visitor comments via `log: comment` issue & dispatch workflow: sanitize, rate-limit, reject bots/duplicates!
        ok1, msg1 = dl.add_visitor_comment(
            doc, "Yii-de",
            "Write your comment about today's GitHub Daily Log here:\n\nCày rank A kinh quá bro <b>GG</b> ![x](http://evil) 🔥",
            t3_fast, issue_number=201, title="log: comment",
        )
        self.assertTrue(ok1, msg1)
        self.assertEqual(doc["comments"][-1]["user"], "Yii-de")
        self.assertNotIn("<b>", doc["comments"][-1]["text"])
        self.assertNotIn("http://evil", doc["comments"][-1]["text"])
        self.assertIn("Cày rank A kinh quá bro", doc["comments"][-1]["text"])
        # Exact duplicate rejected; bot rejected; inline title fallback works; max 3/day enforced
        self.assertFalse(dl.add_visitor_comment(doc, "Yii-de", doc["comments"][-1]["text"], t3_fast)[0])
        self.assertFalse(dl.add_visitor_comment(doc, "dependabot[bot]", "hi", t3_fast)[0])
        self.assertTrue(dl.add_visitor_comment(doc, "hinatanguyen", "", t3_fast, title="log: AMD gang checking in 🚀")[0])
        self.assertEqual(doc["comments"][-1]["text"], "AMD gang checking in 🚀")
        self.assertTrue(dl.add_visitor_comment(doc, "Yii-de", "Comment #2", t3_fast)[0])
        self.assertTrue(dl.add_visitor_comment(doc, "Yii-de", "Comment #3", t3_fast)[0])
        self.assertFalse(dl.add_visitor_comment(doc, "Yii-de", "Comment #4 over daily limit", t3_fast)[0])

        # Render SVG: verify AVERAGE COMMENT wall, visitor comments, milestones, zero redundant WAKA/PET/RANK header chips!
        with tempfile.TemporaryDirectory() as tmp:
            svg_p = dl.render_daily_log_svg(doc, Path(tmp) / "daily-log.svg")
            txt = svg_p.read_text(encoding="utf8")
            ET.fromstring(txt)
            for token in ("GITHUB DAILY LOG", "MILESTONES", "RANK UP A- → A", "09:00 → 12:00", "12:00 → 15:15",
                          "0 changes · afk / touching grass", "AVERAGE COMMENT", "@Yii-de", "@hinatanguyen",
                          "prefers-color-scheme: dark", "prefers-reduced-motion: reduce"):
                self.assertIn(token, txt)
            for forbidden in ("AI REACTION", "AI QUOTE", "PET LV ", "WAKA "):
                self.assertNotIn(forbidden, txt)

        # Midnight rollover -> resets entries, milestones & visitor comments cleanly, keeps prior closing snapshot as baseline,
        # AND still awards WakaTime hour milestones even when yesterday already crossed that threshold (Devin PR #106 #3)!
        snap_next_2h = dict(snap_next, waka_today_sec=7500, waka_lines=450, waka_ai_lines=400, waka_human_lines=50)
        dl.update_daily_log(doc, snap_next_2h, t_next, fetch_fn=fake_ai, rng=random.Random(5))
        self.assertEqual(doc["date"], "2026-12-31")
        self.assertEqual(len(doc["entries"]), 1)
        self.assertEqual(doc["comments"], [])
        self.assertEqual(doc["entries"][0]["label"], "00:00 → 03:00")
        self.assertEqual(doc["entries"][0]["delta"]["commits"], 2)
        self.assertEqual(doc["entries"][0]["delta"]["waka_sec"], 7500)
        self.assertEqual(doc["entries"][0]["delta"]["waka_lines"], 450)
        self.assertIn("CODED 2h+ TODAY", doc["milestones"])

        # Devin PR #106 #5: idle window after an active earlier window picks IDLE_FALLBACK_REACTIONS when AI is offline!
        dl.update_daily_log(doc, dict(snap_next_2h), datetime(2026, 12, 31, 6, 0, tzinfo=dl.TZ_VN), fetch_fn=lambda sv, h: None, rng=random.Random(6))
        self.assertIn(tuple(doc["reaction"]), dl.IDLE_FALLBACK_REACTIONS)

        # Devin PR #106 #1 (round 2): incomplete_results or search error returns None (NOT 0) -> carries forward baseline with 0 phantom swing!
        from metrics import github as gh_mod
        from unittest.mock import patch
        def fake_incomplete_gh(ep, attempts=3):
            if "search/commits" in ep:
                return {"total_count": 2400, "incomplete_results": True}
            if "is:pr" in ep:
                raise RuntimeError("transient 502")
            return {"total_count": 48, "incomplete_results": False}
        with patch.object(gh_mod, "gh", side_effect=fake_incomplete_gh):
            partial_pub = gh_mod.public_activity_counts("wikiepeidia", stars=31, followers=3, public_reviews=12)
        self.assertEqual(partial_pub, (None, None, 48, 12, 31, 3))
        partial_snap = dl.build_snapshot(("A", 23.0), partial_pub, None, date(2026, 12, 31))
        before_commits = doc["last"]["commits"]
        before_prs = doc["last"]["prs"]
        dl.update_daily_log(doc, partial_snap, datetime(2026, 12, 31, 9, 0, tzinfo=dl.TZ_VN), fetch_fn=fake_ai, rng=random.Random(7))
        self.assertEqual(doc["entries"][-1]["delta"]["commits"], 0)
        self.assertEqual(doc["entries"][-1]["delta"]["prs"], 0)
        self.assertEqual(doc["last"]["commits"], before_commits)
        self.assertEqual(doc["last"]["prs"], before_prs)

        # Devin PR #106 #4: captured_at at 23:59 files into 23:59's date even if daily_log.main() runs after midnight!
        with tempfile.TemporaryDirectory() as tmp_m:
            snap_file = Path(tmp_m) / ".metrics-snapshot.json"
            snap_file.write_text(json.dumps({
                "rank": ["A-", 34.0],
                "counts": [10, 2, 1, 3, 5, 1],
                "today": "2026-12-30",
                "captured_at": "2026-12-30T23:59:00+07:00",
                "streak": 5,
                "longest_streak": 10,
                "today_contribs": 4,
                "waka": {"today_seconds": 18000, "ai_lines": 500, "human_lines": 100, "ai_prompts": 12},
            }), encoding="utf8")
            with patch.object(dl, "_git_read_branch_file", return_value=None), \
                 patch.object(dl, "_fetch_daily_reaction", return_value=("Đêm khuya!", "Bot")), \
                 patch.object(dl, "SVG_PATH", Path(tmp_m) / "dl.svg"), \
                 patch.object(dl, "JSON_PATH", Path(tmp_m) / "dl.json"):
                dl.main([str(snap_file)])
                # CLI --add-comment works end-to-end too!
                prev_raw = (Path(tmp_m) / "dl.json").read_bytes()
                with patch.object(dl, "_git_read_branch_file", return_value=prev_raw):
                    dl.main(["--add-comment", "--user", "chuchoagaran", "--body", "Ngủ đi bạn ơi 🌙", "--issue", "305"])
            saved_doc = json.loads((Path(tmp_m) / "dl.json").read_text(encoding="utf8"))
            self.assertEqual(saved_doc["comments"][-1]["user"], "chuchoagaran")
            self.assertFalse(snap_file.exists())

        # Devin PR #106 #1 & #2: render_wakatime handles null line counts AND uses strictly today's summary scope!
        from metrics import wakatime_card as wc
        with tempfile.TemporaryDirectory() as tmp_w:
            fake_now = datetime(2026, 12, 30, 15, 0, tzinfo=dl.TZ_VN)
            days_payload = [{
                "range": {"date": "2026-12-30"},
                "grand_total": {
                    "total_seconds": 3600,
                    "ai_additions": None,
                    "ai_deletions": 120,
                    "human_additions": 80,
                    "human_deletions": None,
                    "ai_prompt_events_total": 7,
                },
            }]
            all_time_stats = {"total_seconds": 999999, "ai_additions": 115000, "ai_deletions": 0, "human_additions": 5000, "human_deletions": 0, "ai_prompt_events_total": 2500}
            def fake_waka_opt(ep, token, default, status=None):
                if ep.startswith("summaries"):
                    return days_payload
                if ep == "stats/all_time":
                    return all_time_stats
                return {"total_seconds": 999999}
            with patch.dict("os.environ", {"WAKATIME_TOKEN": "waka_test"}), \
                 patch.object(wc, "waka_optional", side_effect=fake_waka_opt), \
                 patch.object(wc, "wakatime_archive", None), \
                 patch.object(wc.core, "save"):
                w_snap = wc.render_wakatime(frozenset(), now=fake_now)
            self.assertEqual(w_snap["today_seconds"], 3600)
            self.assertEqual(w_snap["ai_lines"], 120)
            self.assertEqual(w_snap["human_lines"], 80)
            self.assertEqual(w_snap["ai_prompts"], 7)

        # Devin PR #106 #2 (round 2): daily_history sums individual public review submissions (counting multiple reviews on same PR)!
        fake_hist_user = {
            "contributionsCollection": {
                "commits": [],
                "issues": [],
                "prs": [],
                "reviews": [
                    {"repository": {"id": "r1", "name": "pub", "visibility": "PUBLIC"}, "contributions": {"totalCount": 5}},
                    {"repository": {"id": "r2", "name": "priv", "visibility": "PRIVATE"}, "contributions": {"totalCount": 99}},
                ],
                "created": {"nodes": [], "pageInfo": {"hasNextPage": False}},
                "contributionCalendar": {"weeks": [{"contributionDays": [{"date": "2026-12-30", "contributionCount": 2}]}]},
            }
        }
        hist_stats = {}
        with patch.object(gh_mod, "graphql_user", return_value=fake_hist_user):
            gh_mod.daily_history("wikiepeidia", date(2026, 12, 30), date(2026, 12, 30), stats_out=hist_stats)
        self.assertEqual(hist_stats["public_reviews"], 5)

        seen_eps = []
        def fake_gh(ep, attempts=3):
            seen_eps.append(ep)
            return {"total_count": 42, "incomplete_results": False}
        with patch.object(gh_mod, "gh", side_effect=fake_gh):
            pub = gh_mod.public_activity_counts("wikiepeidia", stars=31, followers=3, public_reviews=5)
        self.assertEqual(pub, (42, 42, 42, 5, 31, 3))
        self.assertTrue(all("is:public" in ep for ep in seen_eps))

    def test_offline_fallback_rtl_xss_and_30_day_rollover_stress(self):
        doc = dl.load_daily_log(None)
        rng = random.Random(2026)
        start = datetime(2027, 1, 1, 0, 0, tzinfo=dl.TZ_VN)
        commits = 100
        with tempfile.TemporaryDirectory() as tmp:
            # 30 days x 8 three-hour windows = 240 consecutive runs (never exceeds MAX_WINDOWS=8, JSON stays tiny!)
            for step in range(240):
                now = start + timedelta(hours=step * 3)
                if step % 3 != 0:
                    commits += rng.randint(0, 5)
                snap = dl.build_snapshot(
                    ("A-", max(25.1, 35.0 - step * 0.02)),
                    (commits, 10 + step // 20, 5 + step // 40, 20, 10, 3),
                    {now.date(): step % 15},
                    now.date(),
                    waka={"today_seconds": (now.hour * 400) if step % 2 else 0, "ai_lines": step * 50, "human_lines": step * 10, "ai_prompts": step},
                    pet_state={"xp": str(10 ** 12 + step * 10 ** 10), "lines": [1000 + step * 25, 0], "feeds": 1, "plays": 1},
                )
                dl.update_daily_log(doc, snap, now, fetch_fn=lambda sv, h: None, rng=rng)
                self.assertLessEqual(len(doc["entries"]), dl.MAX_WINDOWS)
            self.assertLess(len(json.dumps(doc)), 25_000)

            # Hostile RTL + XSS reaction string renders clean, escaped XML
            doc["reaction"] = ["لماذا صفر تغييرات؟ <script>alert(1)</script> {codeblock: خطأ < 2} 💀", "<Bot> (جيميني)"]
            out_svg = dl.render_daily_log_svg(doc, Path(tmp) / "rtl_xss.svg")
            raw = out_svg.read_text(encoding="utf8")
            ET.fromstring(raw)
            self.assertNotIn("<script>", raw)
            self.assertIn('direction="rtl"', raw)


if __name__ == "__main__":
    unittest.main()
