"""The pet replayed on real GitHub answers, recorded by tests/real_life_testing/record.py: the owner's Dec 20 burst on
ANSER-Logistics/ANSER-logistics-body (23 commits in an hour, 21 of them merges of other people's PRs and Dependabot's),
real visitors' stats and code, the repo's real pet issues, and the pet as it was just before the burst."""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
REAL = Path(__file__).resolve().parent / "real_life_testing"
SCRIPTS_DIR = ROOT / ".github" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
import metrics as pa  # noqa: E402
import pet  # noqa: E402

OWNER = "wikiepeidia"


def load(name):
    return json.loads((REAL / name).read_text(encoding="utf8"))


SCAN, SEEN, ISSUES, BEFORE = load("owner-anser.json"), load("visitors.json"), load("issues.json"), load("pet-before-burst.json")
ANSWERS = {(call["query"], tuple(call["variables"])): call["data"] for call in SCAN["calls"]}
NODES = [node for call in SCAN["calls"] if call["query"] == "history"
         for node in call["data"]["repository"]["object"]["history"]["nodes"]]
COMMITS = {node["oid"]: node for node in NODES}  # each commit once, though several branches share it


def scan(asked=None):
    """The owner's code-lines reader, answered from the recording"""
    def graphql(query, *variables):
        if query in (pet.VIEWER_REPOS_QUERY, pet.VIEWER_ORGS_QUERY):
            return SCAN["listing"] if query == pet.VIEWER_REPOS_QUERY else SCAN["orgs"]
        if query == pet.VIEWER_PROJECTS_QUERY:
            return {"viewer": {"projectsV2": {"totalCount": 0}}}
        if query == pet.VIEWER_CREATED_REPOS_QUERY:
            return {"viewer": {"createdRepos": {"totalCount": 0}}}
        if query == pet.VIEWER_PR_COMMENTS_QUERY:
            return {"viewer": {"pullRequests": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []}}}
        if query == pet.VIEWER_ISSUE_COMMENTS_QUERY:
            return {"viewer": {"issues": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []}}}
        if query == pet.REPO_MERGED_PRS_QUERY:
            return {"repository": {"pullRequests": {"pageInfo": {"hasNextPage": False}, "nodes": []}}}
        kind = "refs" if query == pet.REPO_REFS_QUERY else "history"
        if asked is not None:
            asked.append(kind)
        return ANSWERS[kind, variables]
    return lambda login, cache: pet.fetch_code_lines(login, cache, graphql=graphql)


def gh(*args, attempts=3):
    """pa.gh for code_lines, answered from the recording"""
    login = next(arg[6:] for arg in args if arg.startswith("login="))
    kind = "prs" if "pullRequests" in args[2] else "repos"
    call = next(call for call in SEEN["visitors"][login]["calls"] if call["query"] == kind)
    if call.get("error"):
        raise subprocess.CalledProcessError(1, "gh")
    return json.loads(json.dumps(call["answer"]))


def stats(login, full=True):
    rank, score, counts, how = SEEN["visitors"][login]["stats"]
    return rank, score, tuple(counts), how


def run(tmp, issues, state, cache=None, asked=None, reviews=SEEN["reviews"]):
    """One pet.py run the way pet.yml makes it, with pet-output holding `state` and `cache`"""
    def git_show(cmd, **kwargs):
        blob = {pet.STATE_PATH.as_posix(): state, pet.LINES_CACHE_PATH.as_posix(): cache}.get(cmd[-1].split(":", 1)[1])
        return subprocess.CompletedProcess(cmd, 0 if blob else 128, (blob or "").encode(), b"")
    cwd = os.getcwd()
    os.chdir(tmp)
    try:
        Path("pet-issues.json").write_text(json.dumps(issues), encoding="utf8")
        with patch.object(pet.cli.subprocess, "run", git_show), patch.object(pa.github, "gh", gh), patch("builtins.print"), \
                patch.dict(os.environ, {"GITHUB_REPOSITORY_OWNER": OWNER}):
            pet.main(stats=stats, clock=lambda: 0.0, since=lambda *a: reviews, now=SEEN["now"],
                     lines=scan(asked), code=pet.code_lines)
        return (Path(pet.STATE_PATH).read_text(encoding="utf8"), dict(json.loads(Path("pet-replies.json").read_text(encoding="utf8"))),
                Path(pet.LINES_CACHE_PATH).read_text(encoding="utf8"), Path("images/pet.svg").read_text(encoding="utf8"))
    finally:
        os.chdir(cwd)


class TestRealLife(unittest.TestCase):
    def test_the_burst_counts_commits_not_merges(self):
        asked = []
        lines, cache = scan(asked)(OWNER, None)
        # Every commit once, merges with no lines: the total the scanner recorded, worked out again by hand
        own = [node for node in COMMITS.values() if node["parents"]["totalCount"] < 2]
        self.assertEqual(lines, [sum(node["additions"] for node in own), sum(node["deletions"] for node in own)])
        self.assertEqual(lines, SCAN["lines"])
        self.assertEqual((cache["done"], cache["version"], len(cache["oids"])), (True, 2, len(COMMITS)))
        self.assertEqual(asked.count("history"), len(SCAN["calls"]))
        # GitHub's REST API agrees: every master commit of the owner's was found, merge or not
        self.assertEqual((len(SCAN["master"]), sum(commit["merge"] for commit in SCAN["master"])), (95, 33))
        for commit in SCAN["master"]:
            self.assertEqual(COMMITS[commit["oid"]]["parents"]["totalCount"] > 1, commit["merge"])
        # The burst: 23 commits, but only the 2 that weren't merges are the owner's own lines
        burst = SCAN["burst"]
        self.assertEqual((len(burst), sum(commit["merge"] for commit in burst)), (23, 21))
        for commit in burst:
            node = COMMITS[commit["oid"]]
            self.assertEqual((node["additions"], node["deletions"]), (commit["additions"], commit["deletions"]))
        merged = sum(commit["additions"] + commit["deletions"] for commit in burst if commit["merge"])
        everything = sum(node["additions"] + node["deletions"] for node in COMMITS.values())
        self.assertGreater(merged, 2000)  # what counting merges (cache version 1) would have added for that hour alone
        self.assertEqual(sum(lines) + sum(node["additions"] + node["deletions"] for node in COMMITS.values()
                                          if node["parents"]["totalCount"] > 1), everything)
        # The cache is published on pet-output: hashes only, no repo, branch or commit in the clear
        published = json.dumps(cache)
        for secret in ("ANSER", "master", *list(COMMITS)[:50]):
            self.assertNotIn(secret, published)
        # Nothing changed since: the next run asks for no history at all
        asked.clear()
        self.assertEqual(scan(asked)(OWNER, cache)[0], lines)
        self.assertNotIn("history", asked)

    def test_visitors_code_is_what_github_said(self):
        with patch.object(pa.github, "gh", gh):
            for login, seen in SEEN["visitors"].items():
                with self.subTest(login=login):
                    self.assertEqual(pet.code_lines(login), seen["code"])
        self.assertGreater(SEEN["visitors"]["hinatanguyen"]["code"], 10**6)
        # Only public code was recorded: a private PR isn't in the file at all
        for seen in SEEN["visitors"].values():
            for call in seen["calls"]:
                for pr in call["answer"]["data"]["user"].get("pullRequests", {}).get("nodes", []):
                    self.assertIs(pr["repository"]["isPrivate"], False)

    def test_old_visits_are_never_paid_again(self):
        # The live pet only remembers #41: #6 and #14 were paid before it kept a list, and they're still this week's
        old = [issue for issue in ISSUES if issue["number"] < 9000]
        self.assertEqual(sorted(issue["number"] for issue in old), [6, 14, 41])
        self.assertEqual(BEFORE["answered"], [41])
        with tempfile.TemporaryDirectory() as tmp:
            state, replies, _, _ = run(tmp, old, json.dumps(BEFORE))
            self.assertEqual(replies, {})
            self.assertEqual((json.loads(state)["feeds"], json.loads(state)["plays"]), (BEFORE["feeds"], BEFORE["plays"]))
            # Without the pet's own replies to go by, both would have been paid a second time
            bare = [{key: value for key, value in issue.items() if key != "comments"} for issue in old]
            self.assertEqual(sorted(run(tmp, bare, json.dumps(BEFORE))[1]), [6, 14])

    def test_a_pet_run_right_after_the_burst(self):
        with tempfile.TemporaryDirectory() as tmp:
            saved, replies, cache, svg = run(tmp, ISSUES, json.dumps(BEFORE))
            state = json.loads(saved)
            burst = sorted(issue["number"] for issue in ISSUES if issue["number"] > 9000)
            self.assertEqual(sorted(replies), burst)  # the old visits stay quiet; every new one gets an answer
            code = SEEN["visitors"]["hinatanguyen"]["code"]
            self.assertIn(f"| 🍝 You fed the pet {pet.number(code)} lines of code (1–3 XP a line) |", replies[9001])
            # Back 35 minutes later for more code, and 19 minutes after a play: too soon, so a ping and no XP
            self.assertTrue(replies[9006].startswith("⏳ @hinatanguyen, you're on cooldown! You can feed it your code again "
                                                     "in 23 hours 25 minutes."))
            self.assertTrue(replies[9008].startswith("🤭 Reading `pet: plya` as `pet: play`. ⏳ @sindresorhus, you're on "
                                                     "cooldown! You can play with it again in 41 minutes."))
            self.assertTrue(replies[9007].startswith("🤭 Reading `pet: cod` as `pet: code`."))
            self.assertIn("It only understands `pet: feed`, `pet: play` and `pet: code`", replies[9009])
            self.assertIn("| 🍽️ You fed the pet ", replies[9010])  # closed before the run, and still paid
            # Each clock starts at the visit (a feed and code are separate), and waits for the next run in pet.json
            at = {issue["number"]: int(pet.stamp_time(issue["createdAt"])) for issue in ISSUES}
            self.assertEqual(state["cooldowns"]["hinatanguyen"], {"code": at[9001], "feed": at[9010]})
            self.assertEqual(state["cooldowns"]["sindresorhus"], {"play": at[9004]})
            # 6 feeds (code is food) and 1 play; the two cooldowns and "pet: dance" paid nothing
            self.assertEqual((state["feeds"] - BEFORE["feeds"], state["plays"] - BEFORE["plays"]), (6, 1))
            self.assertEqual(sorted(state["answered"]), sorted([41, *(n for n in burst if n != 9009)]))
            # Each paid visit's receipt is what the board shows, and the XP only grew
            for entry in state["recent"][:7]:
                self.assertIn(entry[5], {*pet.FOODS, *pet.SPORTS, "🍝"})
            gave = [int(entry[4]) for entry in state["recent"][:7]]
            self.assertGreaterEqual(state["xp"] - BEFORE["xp"], sum(gave))
            self.assertGreater(min(gave), 0)
            # A finished version 2 recount replaces the 8.78 Million counted with merges once (here only ANSER's)
            self.assertEqual((state["lines"], state["lines_version"]), (SCAN["lines"], 2))
            ET.fromstring(svg)
            self.assertIn("🐾 Last 10 visitors</text>", svg)
            # The next run: pet.yml closed them all, with the pet's reply on each. Nothing is paid again, and the scanner
            # asks GitHub for no history
            answered = [dict(issue, state="CLOSED", comments=[{"author": {"login": pet.BOT}}]) for issue in ISSUES]
            asked = []
            again, more, _, _ = run(tmp, answered, saved, cache, asked, reviews=0)
            self.assertEqual(more, {})
            self.assertNotIn("history", asked)
            self.assertEqual({key: json.loads(again)[key] for key in ("xp", "feeds", "plays", "cooldowns", "lines")},
                             {key: state[key] for key in ("xp", "feeds", "plays", "cooldowns", "lines")})


if __name__ == "__main__":
    unittest.main()
