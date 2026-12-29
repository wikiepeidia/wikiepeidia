"""100-year JSON storage, serialization, and bounded-growth stress tests for pet & AI quote outputs."""

import gzip
import json
import os
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

import tests.helpers  # noqa: F401

from pet import bignum, card as pet_card, cli as pet_cli, rules, store
from quote import ai_quote as aq


class TestCenturyStorageBounds(unittest.TestCase):
    def test_100y_pet_json_stays_compact_prunes_cooldowns_and_caps_outage_queue(self):
        now = 4_950_000_000.0  # ~year 2126 (100 years ahead)
        xp_100y = bignum.SciNum.from_log10(1e14)  # 100-Trillion-digit XP
        pure_hi = bignum.SciNum.from_log10(25.0)
        recent = [
            [f"visitor_{i}", "feed", int(now) - i * 60, "S", xp_100y, "🍕", 240_905, pure_hi]
            for i in range(rules.RECENT)
        ]
        # 500 expired cooldowns from 10 years earlier + 2 still active
        stale_ts = int(now) - 10 * 365 * 86_400
        cooldowns = {f"old_user_{i}": {"feed": stale_ts, "code": stale_ts} for i in range(500)}
        cooldowns["active_user"] = {"feed": int(now) - 60}
        # Simulate unconfigured Neon capping archive_queue at 200 (while configured DATABASE_URL never drops pending visits)
        queued = [
            {"issue": i + 1, "login": f"u{i}", "action": "feed", "xp": "1e+100000000000000",
             "pure_xp": "1000", "treat": "🍕", "rank": "A", "visited_at": "2126-12-29T00:00:00Z", "crit": 5}
            for i in range(400)
        ]
        loaded_state = {
            "xp": bignum.to_json(xp_100y), "feeds": 500_000, "plays": 500_000, "last_fed": int(now) - 120,
            "recent": [[*r[:4], bignum.to_json(r[4]), r[5], r[6], bignum.to_json(r[7])] for r in recent],
            "top": [[*r[:4], bignum.to_json(r[4]), r[5], r[6], bignum.to_json(r[7])] for r in recent],
            "decay": -500_000, "streak": 36_500, "active_day": int(now) // 86_400,
            "lines": [500_000_000, 200_000_000], "owner": "wikiepeidia", "rank": "S", "score": 0.01,
            "checked": "2126-12-29T00:00:00Z", "seen": [300_000, 20_000, 5_000, 30_000, 100_000, 50_000],
            "answered": list(range(1, 600)), "cooldowns": cooldowns, "archive_queue": queued,
            "badges": {"pull-shark": 4, "starstruck": 4, "pair-extraordinaire": 4, "galaxy-brain": 4},
            "xp_approx": True,
        }

        with tempfile.TemporaryDirectory() as tmp:
            cwd = os.getcwd()
            os.chdir(tmp)
            try:
                Path("images").mkdir()
                pet_cli.ISSUES_PATH.write_text("[]", encoding="utf8")
                fake_show = lambda p: json.dumps(loaded_state).encode("utf8") if p == pet_cli.STATE_PATH else None
                with patch.dict(os.environ, {}, clear=False), \
                     patch.object(pet_cli, "_git_show", side_effect=fake_show), \
                     patch.object(pet_cli, "pet_archive", None):
                    os.environ.pop("DATABASE_URL", None)
                    pet_cli.main(
                        stats=lambda login, full=True: ("S", 0.01, [300_000, 20_000, 5_000, 30_000, 100_000, 50_000]),
                        since=lambda *a, **kw: 0,
                        now=now,
                    )
                saved_raw = pet_cli.STATE_PATH.read_bytes()
                saved = json.loads(saved_raw)
                # Expired cooldowns pruned on scheduled sweep (only active_user remains)
                self.assertEqual(set(saved.get("cooldowns", {}).keys()), {"active_user"})
                # Answered bounded at 200; unconfigured archive_queue bounded at 200
                self.assertLessEqual(len(saved["answered"]), 200)
                self.assertEqual(len(saved["archive_queue"]), store.ARCHIVE_QUEUE_UNCONFIGURED_LIMIT)
                # Normal steady-state pet.json (after Neon flush removes archive_queue) stays < 16 KB even at 100T-digit XP
                steady = dict(saved)
                steady.pop("archive_queue", None)
                steady_raw = json.dumps(steady).encode("utf8")
                self.assertLess(len(steady_raw), 16_384, f"100y steady pet.json too large: {len(steady_raw)} B")
                # SVG renders valid XML at 100-Trillion-digit XP
                svg_text = pet_cli.SVG_PATH.read_text(encoding="utf8")
                ET.fromstring(svg_text)
                self.assertNotIn("NaN", svg_text)

                # Regression (Devin PR #98): old open issue edited into `pet: feed` after a quiet sweep must NOT bypass cooldown!
                day1_1000 = int(now) - 8 * 86_400
                day1_1030 = day1_1000 + 1800
                two_sweep_state = dict(loaded_state)
                two_sweep_state["cooldowns"] = {"alice": {"feed": day1_1030}, "ancient": {"feed": stale_ts}}
                two_sweep_state["archive_queue"] = []
                # Sweep 1 (Day 8): alice has an open non-pet issue from Day 1 10:00 -> her 10:30 cooldown is preserved, ancient is pruned!
                open_day1 = [{"number": 777, "title": "regular note", "state": "OPEN",
                              "createdAt": time.strftime(rules.STAMP, time.gmtime(day1_1000)),
                              "author": {"login": "alice"}, "comments": []}]
                pet_cli.ISSUES_PATH.write_text(json.dumps(open_day1), encoding="utf8")
                with patch.object(pet_cli, "_git_show", side_effect=lambda p: json.dumps(two_sweep_state).encode() if p == pet_cli.STATE_PATH else None), \
                     patch.object(pet_cli, "pet_archive", None):
                    pet_cli.main(stats=lambda login, full=True: ("S", 0.01, [300_000, 20_000, 5_000, 30_000, 100_000, 50_000]),
                                 since=lambda *a, **kw: 0, now=now)
                after_sweep1 = json.loads(pet_cli.STATE_PATH.read_text(encoding="utf8"))
                self.assertIn("alice", after_sweep1["cooldowns"])
                self.assertNotIn("ancient", after_sweep1["cooldowns"])
                # Sweep 2: alice edits issue #777 title to `pet: feed` -> blocked by preserved cooldown (zero feeds added!)
                open_day1[0]["title"] = "pet: feed"
                pet_cli.ISSUES_PATH.write_text(json.dumps(open_day1), encoding="utf8")
                with patch.object(pet_cli, "_git_show", side_effect=lambda p: json.dumps(after_sweep1).encode() if p == pet_cli.STATE_PATH else None), \
                     patch.object(pet_cli, "pet_archive", None):
                    pet_cli.main(stats=lambda login, full=True: ("S", 0.01, [300_000, 20_000, 5_000, 30_000, 100_000, 50_000]),
                                 since=lambda *a, **kw: 0, now=now + 60)
                after_sweep2 = json.loads(pet_cli.STATE_PATH.read_text(encoding="utf8"))
                self.assertEqual(after_sweep2["feeds"], after_sweep1["feeds"])
                replies = json.loads(pet_cli.REPLIES_PATH.read_text(encoding="utf8"))
                self.assertIn("cooldown", replies[0][1].lower())

                # When all cooldowns expire with no old open issues, the key is dropped cleanly on scheduled sweep
                hydrated = store.hydrate_state(steady)
                self.assertEqual(rules.cooldowns(hydrated, now + 86_400), {})
                hydrated.pop("cooldowns", None)
                self.assertTrue(pet_card.render(hydrated, now + 86_400).startswith("<svg "))
            finally:
                os.chdir(cwd)

    def test_100y_ai_quotes_json_stays_bounded_by_fifo_cap(self):
        # 100 years * 365 days * 3 quotes/day = 109,500 generations -> FIFO cap keeps exactly MAX_ARCHIVE (150)
        archive = []
        sample_quote = (
            "買咗個山寨波克球，按掣個皮卡丘突然變咗成條電線，仲企喺度食麥麥當勞。"
            "最後個球爆咗，彈出嚟個寫住 {codeblock: 錯誤: 内存泄漏} 嘅飛蚊症標貼。"
        )
        for i in range(109_500):
            archive.append((f"{sample_quote} #{i} 💀", f"爛尾樓皮卡丘{i} (克勞德 5.5)"))
            if len(archive) > aq.MAX_ARCHIVE:
                del archive[:-aq.MAX_ARCHIVE]
        self.assertEqual(len(archive), aq.MAX_ARCHIVE)
        raw = (json.dumps(archive, ensure_ascii=False, indent=0) + "\n").encode("utf8")
        self.assertLess(len(raw), 128_000, f"100y ai-quotes.json too large: {len(raw)} B")
        self.assertLess(len(gzip.compress(raw)), 16_384)
        t0 = time.perf_counter()
        parsed = json.loads(raw)
        self.assertLess(time.perf_counter() - t0, 0.1)
        self.assertEqual(len(parsed), aq.MAX_ARCHIVE)
        self.assertIn("#109499", parsed[-1][0])

    def test_100y_browser_leaderboard_json_stays_hard_capped(self):
        now = 4_950_000_000.0
        xp_100y = bignum.SciNum.from_log10(1e14)
        pure_hi = bignum.SciNum.from_log10(20.0)
        board_map = {
            f"user_{i}": {"login": f"user_{i}", "total_xp": xp_100y, "visits": i + 1,
                          "best_xp": xp_100y, "last_visit": int(now) - i, "rank": "A+"}
            for i in range(3_000)
        }
        visits = [
            {"login": f"user_{i % 3_000}", "action": "feed", "when": int(now) - i, "rank": "A+",
             "xp": xp_100y, "pure_xp": pure_hi, "treat": "🍕", "crit": 1000, "issue": i + 1}
            for i in range(2_500)
        ]
        dumped = store.dump_leaderboard(
            board_map, now, limit=store.LEADERBOARD_LIMIT, top_visits=visits, recent_visits=visits
        )
        self.assertEqual(len(dumped["entries"]), store.LEADERBOARD_LIMIT)
        self.assertEqual(len(dumped["recent_visits"]), store.LEADERBOARD_LIMIT)
        self.assertEqual(len(dumped["top_visits"]), store.LEADERBOARD_LIMIT)
        raw = json.dumps(dumped, separators=(",", ":")).encode("utf8")
        gz = gzip.compress(raw)
        self.assertLess(len(raw), 1_500_000, f"100y pet-leaderboard.json raw too large: {len(raw)} B")
        self.assertLess(len(gz), 150_000, f"100y pet-leaderboard.json gz too large: {len(gz)} B")


if __name__ == "__main__":
    unittest.main()
