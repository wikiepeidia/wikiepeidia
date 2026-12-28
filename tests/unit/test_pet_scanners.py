"""Unit tests for pet.github and pet.lines CI scanners (code lines, merged-PR backfill, Actions passives, badges)."""

import contextlib
import io
import unittest
from datetime import date
from unittest.mock import patch
from urllib.error import URLError

from tests.helpers import FakeHTTPResponse
from pet import github as pet_gh, lines as pet_lines, rules


class TestPetGitHubFetchers(unittest.TestCase):
    def test_code_lines_public_dedup_and_stats_fallback(self):
        pr_resp = {"data": {"user": {"id": "U1", "pullRequests": {"nodes": [
            {"additions": 10, "deletions": 2, "merged": True, "mergeCommit": {"oid": "c1"}, "commits": {"nodes": []}, "repository": {"isPrivate": False}},
            {"additions": 50, "deletions": 5, "merged": False, "mergeCommit": None, "commits": {"nodes": []}, "repository": {"isPrivate": False}},
            {"additions": 999, "deletions": 0, "merged": False, "mergeCommit": None, "commits": {"nodes": []}, "repository": {"isPrivate": True}},
        ]}}}}
        repo_resp = {"data": {"user": {"repositories": {"nodes": [{
            "nameWithOwner": "alice/demo",
            "defaultBranchRef": {"target": {"history": {"nodes": [
                {"oid": "c1", "additions": 10, "deletions": 2, "parents": {"totalCount": 1}},
                {"oid": "c2", "additions": 999, "deletions": 999, "parents": {"totalCount": 2}},  # merge commit skipped
            ]}}},
        }]}}}}
        with patch.object(pet_gh.gh_api, "gh", side_effect=[pr_resp, repo_resp]):
            self.assertEqual(pet_gh.code_lines("alice"), 12 + 55)

        # fetch_stats falls back full -> estimate -> None
        q_user = {"followers": {"totalCount": 5}, "pullRequests": {"totalCount": 2}, "issues": {"totalCount": 1},
                  "contributionsCollection": {"totalCommitContributions": 10, "totalPullRequestReviewContributions": 3},
                  "repositories": {"nodes": [{"stargazerCount": 4}]}}
        with patch.object(pet_gh.gh_api, "profile_rank", side_effect=RuntimeError("boom")), \
             patch.object(pet_gh.gh_api, "graphql_user", return_value=q_user), contextlib.redirect_stdout(io.StringIO()):
            rank, score, counts, how = pet_gh.fetch_stats("alice", full=True)
        self.assertEqual((how, counts), ("estimate", [10, 2, 1, 3, 4, 5]))

    def test_reviews_since_half_open_window_and_calendar_days(self):
        coll = {"contributionsCollection": {
            "contributionCalendar": {"weeks": [{"contributionDays": [{"date": "2026-12-19", "contributionCount": 3}]}]},
            "pullRequestReviewContributions": {
                "pageInfo": {"hasNextPage": False, "endCursor": None},
                "nodes": [
                    {"occurredAt": "2026-12-19T10:00:00Z"},  # == start: excluded
                    {"occurredAt": "2026-12-19T12:00:00Z"},  # inside
                    {"occurredAt": "2026-12-20T00:00:00Z"},  # == end: included
                ],
            },
        }}
        by_day, active_days = {}, set()
        with patch.object(pet_gh.gh_api, "graphql_user", return_value=coll):
            n = pet_gh.reviews_since("alice", "2026-12-19T10:00:00Z", "2026-12-20T00:00:00Z",
                                     by_day=by_day, active_days=active_days)
        self.assertEqual(n, 2)
        self.assertEqual(sum(by_day.values()), 2)
        self.assertIn(rules.utc_day(rules.stamp_time("2026-12-19T00:00:00Z")), active_days)


class TestPetLinesAndScanners(unittest.TestCase):
    def test_fetch_code_lines_incremental_privacy_and_merged_prs_backfill_resume(self):
        # Devin + CodeRabbit regressions:
        # 1. Phase 1 must NOT cut off at 40% of budget (skipping recent page 2 merges)
        # 2. Phase 1 stops cleanly at stop_cursor=prev_cursor so Phase 2 always runs min_pages=1 under tight budget
        # 3. Rename-safe PR node ID hashes never leak raw repo/branch/OID strings into public cache
        repo_node = {
            "id": "R_repo1", "nameWithOwner": "org/secret-repo", "viewerPermission": "WRITE",
            "stargazerCount": 5, "pushedAt": "2026-12-20T12:00:00Z",
            "releases": {"totalCount": 1}, "deployments": {"totalCount": 2}, "tags": {"totalCount": 0},
            "packages": {"totalCount": 0}, "milestones": {"totalCount": 0}, "forks": {"totalCount": 0},
            "watchers": {"totalCount": 0}, "mergedPrs": {"totalCount": 3},
            "refs": {"pageInfo": {"hasNextPage": False, "endCursor": None},
                     "nodes": [{"name": "secret-branch", "target": {"oid": "oid-tip-1"}}]},
        }
        pr_pages = {
            None: {"pageInfo": {"hasNextPage": True, "endCursor": "c1"}, "nodes": [
                {"id": "PR_new", "mergedAt": "2026-12-20T11:00:00Z", "updatedAt": "2026-12-20T11:00:00Z",
                 "author": {"login": "teammate"}, "mergedBy": {"login": "alice"}},
            ]},
            "c1": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": [
                {"id": "PR_old", "mergedAt": "2026-11-01T10:00:00Z", "updatedAt": "2026-11-01T10:00:00Z",
                 "author": {"login": "teammate"}, "mergedBy": {"login": "alice"}},
            ]},
        }

        def fake_gql(query, *variables):
            if query == pet_lines.VIEWER_REPOS_QUERY:
                return {"viewer": {"login": "alice", "id": "U1", "mergedPrs": {"totalCount": 1},
                                   "repositories": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": [repo_node]}}}
            if query == pet_lines.VIEWER_PROJECTS_QUERY:
                return {"viewer": {"projectsV2": {"totalCount": 0}}}
            if query == pet_lines.VIEWER_CREATED_REPOS_QUERY:
                return {"viewer": {"createdRepos": {"totalCount": 4}}}
            if query == pet_lines.VIEWER_PR_COMMENTS_QUERY:
                return {"viewer": {"pullRequests": {"pageInfo": {"hasNextPage": False, "endCursor": None},
                                                    "nodes": [{"totalCommentsCount": 86}]}}}
            if query == pet_lines.VIEWER_ISSUE_COMMENTS_QUERY:
                return {"viewer": {"issues": {"pageInfo": {"hasNextPage": False, "endCursor": None},
                                              "nodes": [{"comments": {"totalCount": 4}}]}}}
            if query == pet_lines.VIEWER_ORGS_QUERY:
                return {"viewer": {"organizations": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []}}}
            if query == pet_lines.BRANCH_HISTORY_QUERY:
                return {"repository": {"object": {"history": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": [
                    {"oid": "oid-tip-1", "additions": 100, "deletions": 40, "parents": {"totalCount": 1}},
                    {"oid": "oid-merge", "additions": 500, "deletions": 500, "parents": {"totalCount": 2}},
                ]}}}}
            if query == pet_lines.REPO_MERGED_PRS_QUERY:
                cur = next((v.split("=", 1)[1] for v in variables if v.startswith("cursor=")), None)
                return {"repository": {"pullRequests": pr_pages[cur]}}
            raise AssertionError(query)

        # Sweep with saved cursor='c1' and tight budget: commits complete, Phase 1 stops at endCursor=='c1', Phase 2 runs min_pages=1
        repo_key = pet_lines._cache_hash("repo:R_repo1")
        merged_state = {"owner": "alice", "oids": [], "repos": {repo_key: {"since": "2026-12-20T11:00:00Z", "cursor": "c1", "done": False}}}
        t = [0.0]

        def clock():
            t[0] += 0.35
            return t[0]

        merged_out, extras_out = [], {}
        totals, cache = pet_lines.fetch_code_lines(
            "alice", None, graphql=fake_gql, clock=clock, budget=2.9,
            extras_out=extras_out, merged_others_out=merged_out, merged_state=merged_state,
        )
        self.assertEqual(totals, [100, 40])  # merge commit counted as 0 lines
        self.assertEqual(len(merged_state["oids"]), 2)  # both PR_new and backfilled PR_old captured!
        self.assertTrue(merged_state["repos"][repo_key]["done"])
        self.assertEqual((extras_out["created_repos"], extras_out["pr_comments"], extras_out["issue_thread_comments"]), (4, 86, 4))
        self.assertEqual(cache["extras_schema"], 7)
        # Public cache never leaks private repo/branch/OID names or merged_state
        cache_dump = str(cache)
        for secret in ("secret-repo", "secret-branch", "oid-tip-1", "PR_new"):
            self.assertNotIn(secret, cache_dump)

    def test_thread_comments_pagination_and_partial_cutoff_omission(self):
        pr_pages = {
            None: {"pageInfo": {"hasNextPage": True, "endCursor": "p2"}, "nodes": [{"totalCommentsCount": 86}, {"totalCommentsCount": 4}]},
            "p2": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": [{"totalCommentsCount": 12}]},
        }
        issue_pages = {
            None: {"pageInfo": {"hasNextPage": True, "endCursor": "i2"}, "nodes": [{"comments": {"totalCount": 4}}]},
            "i2": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": [{"comments": {"totalCount": 3}}]},
        }

        def make_gql(cap_prs=False):
            def gql(query, *variables):
                cur = next((v.split("=", 1)[1] for v in variables if v.startswith("cursor=")), None)
                if query == pet_lines.VIEWER_REPOS_QUERY:
                    return {"viewer": {"login": "alice", "id": "U1",
                                       "repositories": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []}}}
                if query == pet_lines.VIEWER_PROJECTS_QUERY:
                    return {"viewer": {"projectsV2": {"totalCount": 0}}}
                if query == pet_lines.VIEWER_CREATED_REPOS_QUERY:
                    return {"viewer": {"createdRepos": {"totalCount": 7}}}
                if query == pet_lines.VIEWER_PR_COMMENTS_QUERY:
                    if cap_prs:
                        return {"viewer": {"pullRequests": {"pageInfo": {"hasNextPage": True, "endCursor": f"loop-{cur or 0}"},
                                                            "nodes": [{"totalCommentsCount": 5}]}}}
                    return {"viewer": {"pullRequests": pr_pages[cur]}}
                if query == pet_lines.VIEWER_ISSUE_COMMENTS_QUERY:
                    return {"viewer": {"issues": issue_pages[cur]}}
                if query == pet_lines.VIEWER_ORGS_QUERY:
                    return {"viewer": {"organizations": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []}}}
                raise AssertionError(query)
            return gql

        extras_ok = {}
        pet_lines.fetch_code_lines("alice", None, graphql=make_gql(cap_prs=False), extras_out=extras_ok)
        self.assertEqual((extras_ok["created_repos"], extras_ok["pr_comments"], extras_ok["issue_thread_comments"]), (7, 102, 7))

        # Incomplete pagination (hits COMMENTS_MAX_PAGES without finishing) omits pr_comments rather than writing a partial/zero count
        extras_cut = {}
        with patch.object(pet_lines, "COMMENTS_MAX_PAGES", 2):
            pet_lines.fetch_code_lines("alice", None, graphql=make_gql(cap_prs=True), extras_out=extras_cut)
        self.assertNotIn("pr_comments", extras_cut)
        self.assertEqual((extras_cut["created_repos"], extras_cut["issue_thread_comments"]), (7, 7))

    def test_fetch_action_runs_badges_and_contrib_history(self):
        # Actions passives with per-repo retry checkpoint
        def fake_api(path):
            if "bad/repo" in path:
                raise RuntimeError("502")
            return {"workflow_runs": [
                {"id": 1, "conclusion": "success", "created_at": "2026-12-20T10:00:00Z", "updated_at": "2026-12-20T10:05:00Z"},
                {"id": 2, "conclusion": "failure", "created_at": "2026-12-20T10:00:00Z", "updated_at": "2026-12-20T10:06:00Z"},
            ]}
        cps = {}
        with contextlib.redirect_stdout(io.StringIO()):
            count = pet_lines.fetch_action_runs("alice", "2026-12-20T09:00:00Z", "2026-12-20T12:00:00Z",
                                                repos=["alice/alice", "bad/repo"], api=fake_api, checkpoints=cps)
        self.assertEqual(count, 1)
        self.assertEqual(len(cps), 1)  # only bad/repo kept retry checkpoint

        # GitHub badges tier/medal parsing + expiry vs network error
        html = ('<a href="?achievement=pull-shark"><span class="achievement-tier-label">x3</span></a>'
                '<a href="?achievement=starstruck"><img src="starstruck-gold-1a2b3c.png"/></a>')
        self.assertEqual(pet_lines.fetch_badges("alice", opener=lambda r, timeout=15: FakeHTTPResponse(html)),
                         {"pull-shark": 3, "starstruck": 4})
        self.assertEqual(pet_lines.fetch_badges("alice", opener=lambda r, timeout=15: FakeHTTPResponse("<div>achievements</div>")), {})
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertIsNone(pet_lines.fetch_badges("alice", opener=lambda r, timeout=15: (_ for _ in ()).throw(URLError("down"))))

        # Contrib history
        def fake_contrib(q, *v):
            if q == pet_lines.CONTRIB_YEARS_QUERY:
                return {"createdAt": "2026-01-01T00:00:00Z", "contributionsCollection": {"contributionYears": [2026]}}
            return {"contributionsCollection": {"contributionCalendar": {"weeks": [
                {"contributionDays": [{"date": "2026-12-20", "contributionCount": 7}]}
            ]}}}
        hist, joined = pet_lines.fetch_contrib_history("alice", date(2026, 12, 20), graphql=fake_contrib)
        self.assertEqual((joined, hist[date(2026, 12, 20)]), (date(2026, 1, 1), 7))


if __name__ == "__main__":
    unittest.main()
