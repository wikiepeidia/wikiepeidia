"""Records real GitHub answers for tests/test_real_life.py. Run from the repo root, logged in to gh as the owner:

    python tests/real_life_testing/record.py

Only public data is kept: the owner's repository list is cut to the public ANSER repo, a private PR keeps its lines but
not its name, and people are kept by login only."""

import json
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / ".github" / "scripts"))
import pet  # noqa: E402

pa = pet.pa
OWNER, REPO = "wikiepeidia", "ANSER-Logistics/ANSER-logistics-body"
VISITORS = ["hinatanguyen", "chuchoagaran", "wikiepeidia", "sindresorhus", "gaearon"]
BEFORE = "000a2d1"  # the pet-output commit at 09:42Z on Dec 20, just before the ANSER burst (merges 10:01-11:01Z)
REPO_QUERY = """query($owner:String!, $name:String!) { repository(owner:$owner, name:$name) {
  nameWithOwner isPrivate viewerPermission stargazerCount
  refs(refPrefix:"refs/heads/", first:100) { pageInfo { hasNextPage endCursor } nodes { name target { ... on Commit { oid } } } } } }"""
# Visits from the same people during the burst, on top of the repo's real ones (#6, #14, #41)
BURST = [(9001, "hinatanguyen", "pet: code", "10:05"), (9002, "chuchoagaran", "pet: 🍩", "10:12"),
         (9003, "wikiepeidia", "pet: feed my codelines", "10:20"), (9004, "sindresorhus", "pet: play", "10:31"),
         (9005, "gaearon", "pet: code", "10:33"), (9006, "hinatanguyen", "pet: code", "10:40"),
         (9007, "chuchoagaran", "pet: cod", "10:41"), (9008, "sindresorhus", "Pet: plya", "10:50"),
         (9009, "gaearon", "pet: dance", "10:52"), (9010, "hinatanguyen", "pet: feed", "10:58", "CLOSED")]


def gql(query, *variables):
    return pa.gh("graphql", "-f", f"query={query}", *(arg for variable in variables for arg in ("-f", variable)))["data"]


def save(name, data):
    (HERE / name).write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf8")


def owner_scan():
    """The owner's code-lines scan with the repository list cut to ANSER, every answer as GitHub gave it."""
    viewer = gql("query { viewer { login id } }")["viewer"]
    repo = gql(REPO_QUERY, *(f"{key}={value}" for key, value in zip(("owner", "name"), REPO.split("/"))))["repository"]
    assert repo.pop("isPrivate") is False, "only a public repo may be recorded"
    listing = {"viewer": {**viewer, "repositories": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": [repo]}}}
    orgs = {"viewer": {"organizations": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []}}}
    calls = []

    def graphql(query, *variables):
        if query in (pet.VIEWER_REPOS_QUERY, pet.VIEWER_ORGS_QUERY):
            return listing if query == pet.VIEWER_REPOS_QUERY else orgs
        data = gql(query, *variables)
        calls.append({"query": "refs" if query == pet.REPO_REFS_QUERY else "history", "variables": list(variables), "data": data})
        return data
    lines, _ = pet.fetch_code_lines(OWNER, None, graphql=graphql, budget=900)
    # Checked a second way: the REST commit list of master, and each burst commit's own stats
    master, page = [], 1
    while page == 1 or len(master) == 100 * (page - 1):
        master += pa.gh(f"repos/{REPO}/commits?author={OWNER}&sha=master&per_page=100&page={page}")
        page += 1
    burst = [pa.gh(f"repos/{REPO}/commits/{commit['sha']}") for commit in master
             if commit["commit"]["committer"]["date"] >= "2026-12-20T00:00:00Z"]
    return {"listing": listing, "orgs": orgs, "calls": calls, "lines": lines,
            "master": [{"oid": c["sha"], "date": c["commit"]["committer"]["date"], "merge": len(c["parents"]) > 1} for c in master],
            "burst": [{"oid": c["sha"], "date": c["commit"]["committer"]["date"], "merge": len(c["parents"]) > 1,
                       "additions": c["stats"]["additions"], "deletions": c["stats"]["deletions"]} for c in burst]}


def visitor(login):
    """A visitor's stats the way the rank card works them out, and the two GraphQL answers their code comes from."""
    calls, real = [], pa.gh

    def gh(*args, attempts=3):
        kind = "prs" if "pullRequests" in args[2] else "repos"
        try:
            answer = real(*args, attempts=attempts)
        except subprocess.CalledProcessError:
            calls.append({"query": kind, "error": True})
            raise
        for pr in ((((answer.get("data") or {}).get("user") or {}).get("pullRequests") or {}).get("nodes") or []):
            if (pr.get("repository") or {}).get("isPrivate") is not False:
                pr.update(repository={"isPrivate": True, "nameWithOwner": "private/hidden"}, mergeCommit=None, commits=None)
        calls.append({"query": kind, "answer": answer})
        return answer
    with patch.object(pa, "gh", gh):
        code = pet.code_lines(login)
    return {"stats": pet.fetch_stats(login), "code": code, "calls": calls}


def main():
    now = int(time.time())
    before = json.loads(subprocess.check_output(["git", "show", f"{BEFORE}:images/pet.json"]))
    issues = json.loads(subprocess.check_output(
        ["gh", "issue", "list", "--repo", "wikiepeidia/wikiepeidia", "--state", "all", "--limit", "100", "--search",
         "pet in:title", "--json", "number,title,author,createdAt,state,comments", "--jq",
         "map(.author |= {login} | .comments |= map({author: (.author | {login})}))"]))
    issues += [{"number": n, "title": title, "author": {"login": who}, "createdAt": f"2026-12-20T{at}:00Z", "state": state[0] if state else "OPEN"}
               for n, who, title, at, *state in BURST]
    visitors = {login: visitor(login) for login in VISITORS}
    reviews = pet.reviews_since(OWNER, before["checked"], time.strftime(pet.STAMP, time.gmtime(now)))
    save("pet-before-burst.json", before)
    save("issues.json", issues)
    save("visitors.json", {"now": now, "reviews": reviews, "visitors": visitors})
    save("owner-anser.json", owner_scan())
    print("Recorded", {login: sum(lines for _, lines in v["code"] or []) for login, v in visitors.items()}, "reviews", reviews)


if __name__ == "__main__":
    main()
