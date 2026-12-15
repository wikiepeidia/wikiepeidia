"""Tests for .github/scripts/wakatime_archive.py (Neon over HTTP, mocked)."""

import contextlib
import io
import json
import os
import sys
import unittest
from datetime import date
from email.message import Message
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / ".github" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import wakatime_archive as wa

DSN = "postgresql://owner:s3cret-pass@ep-cool-123-pooler.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"


class _Neon:
    """Stand-in for Neon's HTTP SQL endpoint: records requests, answers each batch with canned rows."""

    def __init__(self, *row_sets):
        self.requests, self.row_sets = [], list(row_sets)

    def __call__(self, request, timeout=0):
        body = json.loads(request.data)
        self.requests.append((request, body))
        rows = self.row_sets.pop(0) if self.row_sets else {}
        payload = {"results": [{"rows": rows.get(i, [])} for i in range(len(body["queries"]))]}
        return io.BytesIO(json.dumps(payload).encode())


class TestArchive(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"DATABASE_URL": DSN})
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_endpoint_only_for_neon_hosts(self):
        self.assertEqual(wa.endpoint(), ("https://api.ap-southeast-1.aws.neon.tech/sql", DSN))
        with patch.dict(os.environ, {"DATABASE_URL": ""}):
            self.assertIsNone(wa.endpoint())
        log = io.StringIO()
        with patch.dict(os.environ, {"DATABASE_URL": "postgresql://u:p@evil.example.com/db"}), \
             patch.object(wa, "urlopen") as sent, contextlib.redirect_stdout(log):
            self.assertIsNone(wa.query([("SELECT 1", [])]))
        sent.assert_not_called()  # the password never leaves for a non-Neon host
        self.assertIn("not a Neon connection string", log.getvalue())

    def test_remember_saves_days_and_snapshot_in_one_transaction(self):
        neon = _Neon()
        lifetime = {"total_seconds": 436_000, "is_up_to_date": True}
        stats = {"status": "ok", "is_up_to_date": True, "total_seconds": 436_000}
        days = [{"range": {"date": "2026-12-01"}, "grand_total": {"total_seconds": 3600}}]
        with patch.object(wa, "urlopen", side_effect=neon), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(wa.remember(lifetime, stats, days, observed=48_000), (lifetime, stats))
        (request, body), = neon.requests
        self.assertEqual(request.full_url, "https://api.ap-southeast-1.aws.neon.tech/sql")
        self.assertEqual(request.get_header("Neon-connection-string"), DSN)
        sql = [q["query"] for q in body["queries"]]
        self.assertTrue(all("CREATE TABLE IF NOT EXISTS" in s for s in sql[:2]))
        self.assertEqual(json.loads(body["queries"][2]["params"][0]), days)
        self.assertIn("SELECT", sql[3])  # read the last good snapshot before writing this one
        self.assertEqual(body["queries"][-1]["params"][0], "true")

    def test_incomplete_all_time_falls_back_to_the_last_good_snapshot(self):
        good_lifetime = {"total_seconds": 436_000}
        good_stats = {"status": "ok", "total_seconds": 436_000, "best_day": {"date": "2026-08-27"}}
        neon = _Neon({3: [[json.dumps(good_lifetime), json.dumps(good_stats)]]})
        half = {"status": "pending_update", "is_up_to_date": False, "total_seconds": 40_000}
        log = io.StringIO()
        with patch.object(wa, "urlopen", side_effect=neon), contextlib.redirect_stdout(log):
            result = wa.remember({"total_seconds": 40_000}, half, [], observed=48_000)
        self.assertEqual(result, (good_lifetime, good_stats))
        self.assertEqual(neon.requests[0][1]["queries"][-1]["params"][0], "false")  # stored, but marked incomplete
        self.assertIn("last complete snapshot", log.getvalue())
        # With nothing good on record yet, keep what WakaTime sent
        with patch.object(wa, "urlopen", side_effect=_Neon()), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(wa.remember({}, half, [], observed=48_000), ({}, half))

    def test_incomplete_all_time_never_drops_below_an_earlier_incomplete_total(self):
        # Usable 1000h, then incomplete 1200h, then incomplete 1100h: the card must stay at 1200h
        good, good_stats = {"total_seconds": 1000 * 3600}, {"status": "ok", "total_seconds": 1000 * 3600}
        pending, half = {"total_seconds": 1200 * 3600}, {"status": "pending_update", "is_up_to_date": False}
        rows = {3: [[json.dumps(good), json.dumps(good_stats)]], 4: [[json.dumps(pending)]]}
        neon = _Neon(rows)
        with patch.object(wa, "urlopen", side_effect=neon), contextlib.redirect_stdout(io.StringIO()):
            result = wa.remember({"total_seconds": 1100 * 3600}, half, [], observed=0)
        self.assertEqual(result, (pending, good_stats))  # the lifetime may come from an incomplete answer, stats never
        sql = [q["query"] for q in neon.requests[0][1]["queries"]]
        self.assertIn("NOT usable", sql[4])
        self.assertTrue(sql[5].startswith("INSERT"))  # read before today's snapshot is written
        # No usable snapshot yet: still keep the biggest incomplete lifetime, with today's stats
        with patch.object(wa, "urlopen", side_effect=_Neon({4: rows[4]})), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(wa.remember({"total_seconds": 1100 * 3600}, half, [], 0), (pending, half))
        # A usable answer is WakaTime's own recalculation: it wins even below an earlier incomplete total
        ok = {"status": "ok", "is_up_to_date": True, "total_seconds": 1100 * 3600}
        with patch.object(wa, "urlopen", side_effect=_Neon(rows)), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(wa.remember({"total_seconds": 1100 * 3600}, ok, [], 0), ({"total_seconds": 1100 * 3600}, ok))

    def test_database_errors_never_break_the_card_or_leak_the_password(self):
        log = io.StringIO()
        failure = HTTPError(wa.endpoint()[0], 400, "Bad Request", Message(),
                            io.BytesIO(b'{"message": "password authentication failed"}'))
        stats = {"status": "ok", "total_seconds": 1}
        with patch.object(wa, "urlopen", side_effect=failure), contextlib.redirect_stdout(log):
            self.assertEqual(wa.remember({}, stats, [], 0), ({}, stats))
        self.assertIn("HTTP 400", log.getvalue())
        self.assertNotIn("s3cret-pass", log.getvalue())

    def test_missing_ranges_groups_gaps_into_capped_chunks(self):
        stored = [[d] for d in ("2026-01-03", "2026-01-04")]
        with patch.object(wa, "urlopen", side_effect=_Neon({2: stored})):
            ranges = wa.missing_ranges(date(2026, 1, 1), date(2026, 3, 1), limit=3, span=30)
        self.assertEqual(ranges, [(date(2026, 1, 1), date(2026, 1, 2)), (date(2026, 1, 5), date(2026, 2, 3)),
                                  (date(2026, 2, 4), date(2026, 3, 1))])
        with patch.object(wa, "urlopen", side_effect=_Neon({2: [[f"2026-01-0{i}"] for i in range(1, 4)]})):
            self.assertEqual(wa.missing_ranges(date(2026, 1, 1), date(2026, 1, 3)), [])  # nothing left to fetch
        with patch.dict(os.environ, {"DATABASE_URL": ""}):
            self.assertEqual(wa.missing_ranges(date(2026, 1, 1), date(2026, 1, 3)), [])  # no database: no backfill


if __name__ == "__main__":
    unittest.main()
