"""Unit tests for metrics.wakatime_card, metrics.wakatime_archive, and metrics.github."""

import contextlib
import io
import json
import os
import subprocess
import unittest
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from email.message import Message
from email.utils import format_datetime
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from tests.helpers import FakeHTTPResponse, temp_workdir
from metrics import core, github as gh_api, wakatime_archive as wa, wakatime_card as wc


def _day_payload(d, sec, langs=None, projects=None):
    return {
        "range": {"date": d.isoformat()},
        "grand_total": {"total_seconds": sec},
        "languages": langs or [{"name": "Python", "total_seconds": sec}],
        "projects": projects or [{"name": "wikiepeidia", "total_seconds": sec}],
    }


class TestWakaTimeCard(unittest.TestCase):
    def test_duration_scaling_themes_projects_and_spend_vnd(self):
        self.assertEqual(wc.duration(45), "45 sec")
        self.assertEqual(wc.duration(300), "5 min")
        self.assertEqual(wc.duration(7260), "2h 1m")
        self.assertIn("Trillion hrs", wc.duration(10**12 * 3600))

        # Outlier-resistant scaling: 3h & 8h -> 8h cap; 24h glitch with >=5 active days uses P90
        self.assertEqual(wc.waka_activity_scale([3 * 3600, 8 * 3600]), 8 * 3600)
        self.assertEqual(wc.waka_activity_scale([300]), wc.WAKA_MIN_SCALE_SECONDS)
        p90_cap = wc.waka_activity_scale([2 * 3600, 3 * 3600, 4 * 3600, 5 * 3600, 6 * 3600, 999 * 3600])
        self.assertLessEqual(p90_cap, 6 * 3600)
        self.assertEqual(wc.waka_activity_level(0, p90_cap), 0)
        self.assertIn(wc.waka_activity_level(3 * 3600, p90_cap), (1, 2, 3, 4))

        # Pace themes across standby -> flow -> zone -> fire -> overload
        today = date(2026, 12, 20)
        prior = [_day_payload(today - timedelta(days=i), 3600) for i in range(1, 5)]
        for secs, expected in ((0, "standby"), (1000, "standby"), (2500, "flow"), (4000, "zone"), (6000, "fire"), (9000, "overload")):
            self.assertEqual(wc.waka_theme_for([*prior, _day_payload(today, secs)], today), wc.WAKA_THEMES[expected])

        # Public projects filter keeps private project names out
        filtered = wc.public_projects([{"name": "wikiepeidia", "percent": 60}, {"name": "secret-repo", "percent": 40}], {"wikiepeidia"})
        self.assertEqual([r["name"] for r in filtered], ["wikiepeidia", "Other projects"])

        # spend_vnd live + fallback + zero/infinite
        self.assertEqual(wc.spend_vnd(0), "0 VND")
        self.assertEqual(wc.spend_vnd(float("nan")), "0 VND")
        with patch.object(wc, "urlopen", return_value=FakeHTTPResponse({"usd": {"vnd": 25000}})):
            self.assertEqual(wc.spend_vnd(10), "250,000 VND")
        with patch.object(wc, "urlopen", side_effect=URLError("down")), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(wc.spend_vnd(10), "Unavailable")

    def test_render_wakatime_activity_graph_and_auth_denied_guard(self):
        frozen_now = datetime(2026, 12, 20, 12, 0, tzinfo=timezone(timedelta(hours=7)))
        today = frozen_now.date()

        class _FrozenDT(datetime):
            @classmethod
            def now(cls, tz=None):
                return frozen_now

        # 1. Live summaries + archived Neon history draw fading 50-week activity graph
        days = [_day_payload(today - timedelta(days=i), 3600 * (1 + (i % 3))) for i in range(7)]
        recent = {(today - timedelta(days=i)).isoformat(): 4 * 3600 for i in range(30)}
        with temp_workdir(), patch.dict(os.environ, {"WAKATIME_TOKEN": "tok"}), \
             patch.object(wc, "datetime", _FrozenDT), \
             patch.object(wc, "waka_data", side_effect=[{"total_seconds": 999999, "is_up_to_date": True},
                                                        {"total_seconds": 999999, "status": "ok", "languages": [{"name": "Python", "percent": 100}]},
                                                        days]), \
             patch.object(wc.wakatime_archive, "remember", side_effect=lambda l, s, d, o: (l, s)), \
             patch.object(wc.wakatime_archive, "missing_ranges", return_value=[]), \
             patch.object(wc.wakatime_archive, "recent_totals", return_value=recent), \
             contextlib.redirect_stdout(io.StringIO()):
            wc.render_wakatime({"wikiepeidia"})
            svg = Path("images/metrics-wakatime.svg").read_text(encoding="utf8")
            ET.fromstring(svg)
            self.assertIn("waka-scrim", svg)
            self.assertIn('class="waka-today"', svg)
            self.assertIn('class="waka-scan"', svg)
            self.assertIn("waka-scan-grad", svg)

        # 2. CodeRabbit regression: HTTP 401/403 with zero live data must NEVER republish archived Neon heatmap
        err401 = HTTPError("https://wakatime.com/api", 401, "Unauthorized", Message(), None)
        with temp_workdir(), patch.dict(os.environ, {"WAKATIME_TOKEN": "expired"}), \
             patch.object(wc, "datetime", _FrozenDT), \
             patch.object(wc, "waka_data", side_effect=err401), \
             patch.object(wc.wakatime_archive, "remember") as rem, \
             patch.object(wc.wakatime_archive, "recent_totals") as rec, \
             contextlib.redirect_stdout(io.StringIO()):
            wc.render_wakatime()
            rem.assert_not_called()
            rec.assert_not_called()
            svg_401 = Path("images/metrics-wakatime.svg").read_text(encoding="utf8")
            ET.fromstring(svg_401)
            self.assertIn("expired or unauthorized", svg_401)
            self.assertNotIn("waka-scrim", svg_401)

    def test_wakatime_archive_endpoint_remember_and_missing_ranges(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(wa.endpoint())
        with patch.dict(os.environ, {"DATABASE_URL": "postgresql://u:p@evil.example/db"}), contextlib.redirect_stdout(io.StringIO()):
            self.assertIsNone(wa.endpoint())
        with patch.dict(os.environ, {"DATABASE_URL": "postgresql://u:p@ep-cool.ap-southeast-1.aws.neon.tech/neondb"}):
            url, _ = wa.endpoint()
            self.assertEqual(url, "https://api.ap-southeast-1.aws.neon.tech/sql")

        # Incomplete WakaTime all-time falls back to last usable snapshot + highest pending total
        good = json.dumps({"total_seconds": 5000, "status": "ok", "languages": [{"name": "Python", "percent": 100}]})
        old_life = json.dumps({"total_seconds": 5000})
        pend_life = json.dumps({"total_seconds": 6200})
        with patch.object(wa, "query", return_value=[[], [], [], [[old_life, good]], [[pend_life]], [], []]) as qmock, \
             contextlib.redirect_stdout(io.StringIO()):
            life, stats = wa.remember({"total_seconds": 100}, {"status": "pending_update"}, [], 50)
        self.assertEqual(life["total_seconds"], 6200)
        self.assertEqual(stats["languages"][0]["name"], "Python")
        self.assertEqual(qmock.call_args[0][0][-1][0], wa.PRUNE_SNAPSHOTS)
        self.assertIn("DELETE FROM wakatime_snapshots", wa.PRUNE_SNAPSHOTS)
        self.assertIn("ORDER BY fetched_at DESC LIMIT 5", wa.PRUNE_SNAPSHOTS)

        with patch.object(wa, "query", return_value=[[], [], [["2026-12-03"]]]):
            ranges = wa.missing_ranges(date(2026, 12, 1), date(2026, 12, 5))
        self.assertEqual(ranges, [(date(2026, 12, 1), date(2026, 12, 2)), (date(2026, 12, 4), date(2026, 12, 5))])


class TestGitHubTransportAndMain(unittest.TestCase):
    def test_gh_output_parsing_retry_after_and_fail_fast(self):
        raw = b'HTTP/2 200\r\ncontent-type: application/json\r\n\r\n{"ok":1}\nHTTP/2 200\n\n{"ok":2}'
        self.assertEqual(gh_api._parse_gh_output(raw, slurp=True), [{"ok": 1}, {"ok": 2}])
        self.assertEqual(gh_api._parse_gh_output(b'{"plain":true}'), {"plain": True})

        future = format_datetime(datetime.now(timezone.utc) + timedelta(seconds=15), usegmt=True)
        self.assertTrue(1 <= gh_api._parse_retry_after_value(future) <= 20)
        self.assertEqual(gh_api._parse_retry_after_value("42"), 42)

        # 404 fails fast; 429 with short Retry-After retries; 502 retries
        err404 = subprocess.CalledProcessError(1, ["gh"], output=b"HTTP/2 404\r\n\r\n{}", stderr=b"HTTP 404")
        self.assertFalse(gh_api._gh_failure_info(err404)[1])
        err429 = subprocess.CalledProcessError(1, ["gh"], output=b"HTTP/2 429\r\nretry-after: 5\r\n\r\n{}", stderr=b"rate limit")
        self.assertEqual(gh_api._gh_failure_info(err429)[:3], (429, True, 5))
        err502 = subprocess.CalledProcessError(1, ["gh"], output=b"HTTP/2 502\r\n\r\n", stderr=b"HTTP 502")
        self.assertEqual(gh_api._gh_failure_info(err502)[:2], (502, True))

        with patch.object(gh_api.subprocess, "check_output", side_effect=[err502, b'HTTP/2 200\n\n{"ok":true}']), \
             patch.object(gh_api.time, "sleep") as sleep, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(gh_api.gh("user"), {"ok": True})
            sleep.assert_called_once()

    def test_profile_rank_daily_history_and_main(self):
        user = {"createdAt": "2024-01-01T00:00:00Z", "followers": {"totalCount": 10}, "pullRequests": {"totalCount": 5},
                "issues": {"totalCount": 3}, "contributionsCollection": {"totalPullRequestReviewContributions": 4}}
        repos = [[{"stargazers_count": 7, "private": False}, {"stargazers_count": 99, "private": True}]]
        with patch.object(gh_api, "graphql_user", return_value=user), \
             patch.object(gh_api, "commit_count", return_value=120), \
             patch.object(gh_api, "gh", return_value=repos):
            joined, rank, counts = gh_api.profile_rank("alice")
        self.assertEqual(joined, date(2024, 1, 1))
        self.assertEqual(counts, (120, 5, 3, 4, 7, 10))
        self.assertEqual(rank, core.readme_rank(*counts))

        with temp_workdir() as tmp:
            gh_out = tmp / "out.txt"
            with patch.dict(os.environ, {"GITHUB_REPOSITORY_OWNER": "alice", "GITHUB_OUTPUT": str(gh_out), "WAKATIME_TOKEN": ""}), \
                 patch.object(gh_api, "profile_rank", return_value=(date(2024, 1, 1), "B", (100, 10, 5, 2, 10, 5))), \
                 patch.object(gh_api, "daily_history", return_value=({date(2026, 12, 20): 3}, "5", {"demo"})), \
                 contextlib.redirect_stdout(io.StringIO()):
                gh_api.main()
            self.assertIn("repo_count=5", gh_out.read_text(encoding="utf8"))
            self.assertIn('data-num-locale="vi"', Path("images/metrics-activity.svg").read_text(encoding="utf8"))
            self.assertIn('data-num-locale="vi"', Path("images/metrics-wakatime.svg").read_text(encoding="utf8"))


if __name__ == "__main__":
    unittest.main()
