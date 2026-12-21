"""Comprehensive unit tests for .github/scripts/repository_stats.py."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / ".github" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import repository_stats as rs


class TestComputeStatsAndMain(unittest.TestCase):
    def _repo(self, releases=0, deployments=0, spdx=None):
        return {
            "releases": {"totalCount": releases},
            "deployments": {"totalCount": deployments},
            "licenseInfo": {"spdxId": spdx} if spdx is not None else None,
        }

    def _pages(self, *node_lists):
        return [{"data": {"user": {"repositories": {"nodes": nodes}}}} for nodes in node_lists]

    def test_license_filtering_and_alphabetical_tie_break(self):
        pages = self._pages([
            self._repo(spdx="MIT", releases=2, deployments=1),
            self._repo(spdx="Apache-2.0", releases=3, deployments=40),
            self._repo(spdx="NOASSERTION"),
            self._repo(spdx="NONE"),
            self._repo(spdx="Other"),
            self._repo(spdx=""),
            self._repo(spdx=None),
        ])
        self.assertEqual(rs.compute_stats(pages), {"releases": 5, "deployments": 41, "license": "Apache-2.0"})

    def test_empty_repos(self):
        self.assertEqual(rs.compute_stats(self._pages([])), {"releases": 0, "deployments": 0, "license": None})

    def test_skips_null_nodes_and_defaults_missing_counts(self):
        pages = self._pages([
            None,
            {"releases": None, "deployments": None, "licenseInfo": {"spdxId": "MIT"}},
            {"releases": {"totalCount": 4}},
            self._repo(releases=2, deployments=5, spdx="MIT"),
        ])
        self.assertEqual(rs.compute_stats(pages), {"releases": 6, "deployments": 5, "license": "MIT"})
        # Single-page dict payloads normalize cleanly too
        self.assertEqual(rs.compute_stats(pages[0]), {"releases": 6, "deployments": 5, "license": "MIT"})

    def test_missing_user_or_malformed_pages_fail_cleanly(self):
        for bad in (
            [],
            [{"data": {"user": None}, "errors": [{"message": "Could not resolve"}]}],
            [{"data": None}],
            [{"data": {"user": {"repositories": None}}}],
            [{"data": {"user": {"repositories": {"nodes": None}}}}],
        ):
            with self.subTest(bad=bad), self.assertRaises(RuntimeError):
                rs.compute_stats(bad)

    def test_150_repos_across_two_graphql_pages(self):
        stats = rs.compute_stats(self._pages(
            [self._repo(releases=1, deployments=2, spdx="MIT") for _ in range(100)],
            [self._repo(releases=1, spdx="GPL-3.0") for _ in range(50)],
        ))
        self.assertEqual(stats, {"releases": 150, "deployments": 200, "license": "MIT"})

    def test_main_writes_stats_json_to_github_output(self):
        pages = self._pages([self._repo(releases=7, deployments=3, spdx="MIT")])
        with tempfile.TemporaryDirectory() as tmp:
            gh_out = Path(tmp) / "gh_out.txt"
            with patch.dict(os.environ, {"GITHUB_REPOSITORY_OWNER": "wikiepeidia", "GITHUB_OUTPUT": str(gh_out)}), \
                 patch.object(rs, "gh", return_value=pages) as gh:
                rs.main()
            line = gh_out.read_text(encoding="utf8").strip()
        self.assertIn("deployments{totalCount}", " ".join(gh.call_args.args))
        self.assertTrue(line.startswith("stats="))
        self.assertEqual(json.loads(line.removeprefix("stats=")), {"releases": 7, "deployments": 3, "license": "MIT"})


if __name__ == "__main__":
    unittest.main()
