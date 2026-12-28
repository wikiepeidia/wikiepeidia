"""CI-only all-repo/all-branch GraphQL code-lines, merged-PRs, Actions passives, badges, and contrib scanner."""

import concurrent.futures
import hashlib
import math
import os
import re
import time
from datetime import date, datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from metrics import core
from metrics import github as gh_api
from pet import rules

LINES_BUDGET = 90
LINES_STOP_AFTER = 20
ACTIONS_BUDGET = 25
ACTIONS_REPO_LIMIT = 15
ACTIONS_CAP_PAGES = 10
ACTIONS_MAX_PAGES = ACTIONS_CAP_PAGES
ACTIONS_MAX_SLICES = 8
ACTIONS_LOOKBACK_PAD = 24 * 3600
CONTRIB_BUDGET = 30
COMMENTS_MAX_PAGES = 50
PUSH_PERMISSIONS = frozenset({"ADMIN", "MAINTAIN", "WRITE"})
CACHE_VERSION = 2
EXTRA_KEYS = (
    "releases", "deployments", "tags", "packages", "milestones", "forks", "watchers",
    "created_repos", "merged_prs", "merged_others_prs", "commit_comments", "discussions",
    "discussion_comments", "issue_comments", "pr_comments", "issue_thread_comments",
    "gists", "gist_comments", "projects_v2", "contributed_repos",
)
EXTRAS_SCHEMA_KEYS = ("created_repos", "pr_comments", "issue_thread_comments")
_ACHIEVEMENT_ANCHOR = re.compile(r"achievement=([a-z0-9-]+)[^>]*>([\s\S]{0,800}?)</a>", re.IGNORECASE)
_ACHIEVEMENT_TIER = re.compile(r"achievement-tier-label[^>]*>\s*[x×](\d+)\s*<", re.IGNORECASE)
_ACHIEVEMENT_MEDAL = re.compile(r"-(bronze|silver|gold)-[0-9a-f]+\.png\b", re.IGNORECASE)
_MEDAL_TIERS = {"bronze": 2, "silver": 3, "gold": 4}

_REPO_NODE_FIELDS = """
  id nameWithOwner viewerPermission stargazerCount pushedAt
  releases { totalCount } deployments { totalCount }
  tags: refs(refPrefix:"refs/tags/") { totalCount }
  packages { totalCount } milestones { totalCount } forks { totalCount } watchers { totalCount }
  mergedPrs: pullRequests(states:MERGED) { totalCount }
  refs(refPrefix:"refs/heads/", first:100) {
    pageInfo { hasNextPage endCursor }
    nodes { name target { ... on Commit { oid } } }
  }"""

VIEWER_REPOS_QUERY = f"""query($cursor:String) {{ viewer {{
  login id
  mergedPrs: pullRequests(states:MERGED) {{ totalCount }}
  commitComments {{ totalCount }} repositoryDiscussions {{ totalCount }}
  repositoryDiscussionComments {{ totalCount }} issueComments {{ totalCount }}
  gists(privacy:ALL) {{ totalCount }} gistComments {{ totalCount }}
  repositoriesContributedTo {{ totalCount }}
  repositories(first:100, after:$cursor, affiliations:[OWNER, COLLABORATOR, ORGANIZATION_MEMBER]) {{
    pageInfo {{ hasNextPage endCursor }}
    nodes {{ {_REPO_NODE_FIELDS} }}
  }}
}} }}"""

VIEWER_PROJECTS_QUERY = "query { viewer { projectsV2 { totalCount } } }"

# Tracks growth in personally owned original (non-fork) repositories (GitHub GraphQL has no creator-filtered totalCount).
VIEWER_CREATED_REPOS_QUERY = "query { viewer { createdRepos: repositories(ownerAffiliations:[OWNER], isFork:false) { totalCount } } }"

VIEWER_PR_COMMENTS_QUERY = """query($cursor:String) { viewer {
  pullRequests(first:100, after:$cursor) {
    pageInfo { hasNextPage endCursor }
    nodes { totalCommentsCount }
  }
} }"""

VIEWER_ISSUE_COMMENTS_QUERY = """query($cursor:String) { viewer {
  issues(first:100, after:$cursor) {
    pageInfo { hasNextPage endCursor }
    nodes { comments { totalCount } }
  }
} }"""

REPO_MERGED_PRS_QUERY = """query($owner:String!, $name:String!, $cursor:String) {
  repository(owner:$owner, name:$name) {
    pullRequests(states:MERGED, first:100, orderBy:{field:UPDATED_AT, direction:DESC}, after:$cursor) {
      pageInfo { hasNextPage endCursor }
      nodes { id mergedAt updatedAt author { login } mergedBy { login } }
    }
  }
}"""

VIEWER_ORGS_QUERY = f"""query($cursor:String) {{ viewer {{
  organizations(first:20, after:$cursor) {{
    pageInfo {{ hasNextPage endCursor }}
    nodes {{ repositories(first:50) {{ nodes {{ {_REPO_NODE_FIELDS} }} }} }}
  }}
}} }}"""

REPO_REFS_QUERY = """query($owner:String!, $name:String!, $after:String) {
  repository(owner:$owner, name:$name) {
    refs(refPrefix:"refs/heads/", first:100, after:$after) {
      pageInfo { hasNextPage endCursor }
      nodes { name target { ... on Commit { oid } } }
    }
  }
}"""

BRANCH_HISTORY_QUERY = """query($owner:String!, $name:String!, $oid:GitObjectID!, $author:ID!, $after:String) {
  repository(owner:$owner, name:$name) {
    object(oid:$oid) {
      ... on Commit {
        history(first:100, after:$after, author:{id:$author}) {
          pageInfo { hasNextPage endCursor }
          nodes { oid additions deletions parents { totalCount } }
        }
      }
    }
  }
}"""

CONTRIB_YEARS_QUERY = """query($login:String!) { user(login:$login) {
  createdAt contributionsCollection { contributionYears }
} }"""

CONTRIB_CALENDAR_QUERY = """query($login:String!, $from:DateTime!, $to:DateTime!) { user(login:$login) {
  contributionsCollection(from:$from, to:$to) {
    contributionCalendar { weeks { contributionDays { date contributionCount } } }
  }
} }"""


def _cache_hash(text):
    return hashlib.sha256(text.encode("utf8")).hexdigest()[:20]


def _sum_viewer_pages(run_gql, query, conn_key, extract, clock, started, budget):
    """Page a viewer GraphQL connection and sum `extract(node)` only when all pages finish cleanly."""
    total, after, cursors = 0, None, set()
    for _ in range(COMMENTS_MAX_PAGES):
        if clock() - started >= budget:
            return None
        data = run_gql(query, *([f"cursor={after}"] if after else []))
        conn = ((data or {}).get("viewer") or {}).get(conn_key)
        if not isinstance(conn, dict):
            return None
        for node in conn.get("nodes") or ():
            if isinstance(node, dict):
                total += rules._clean_count(extract(node))
        page_info = conn.get("pageInfo") or {}
        if not page_info.get("hasNextPage"):
            return total
        after = page_info.get("endCursor")
        if not after or after in cursors:
            return None
        cursors.add(after)
    return None


def _fetch_viewer_inventory(login, run_gql, clock, started, budget):
    """List viewer's push-accessible repos (user + orgs) and viewer-level activity counts."""
    repos_by_name, viewer_extras, vid, done, got_viewer_extras = {}, {}, None, True, False
    after, cursors = None, set()
    while True:
        data = run_gql(VIEWER_REPOS_QUERY, *([f"cursor={after}"] if after else []))
        viewer = (data or {}).get("viewer") or {}
        v_login = viewer.get("login") or ""
        if v_login.lower() != login.lower() or not viewer.get("id"):
            print(f"::warning::Skipping all-repo code-lines scan: token viewer '{v_login}' != '{login}'.")
            return None
        vid = viewer["id"]
        if not got_viewer_extras:
            got_viewer_extras = True
            for key, field in (
                ("merged_prs", "mergedPrs"), ("commit_comments", "commitComments"),
                ("discussions", "repositoryDiscussions"), ("discussion_comments", "repositoryDiscussionComments"),
                ("issue_comments", "issueComments"), ("gists", "gists"),
                ("gist_comments", "gistComments"), ("contributed_repos", "repositoriesContributedTo"),
            ):
                node = viewer.get(field)
                if isinstance(node, dict) and node.get("totalCount") is not None:
                    viewer_extras[key] = rules._clean_count(node.get("totalCount"))
            try:
                proj_node = ((run_gql(VIEWER_PROJECTS_QUERY) or {}).get("viewer") or {}).get("projectsV2")
                if isinstance(proj_node, dict) and proj_node.get("totalCount") is not None:
                    viewer_extras["projects_v2"] = rules._clean_count(proj_node.get("totalCount"))
            except Exception as error:
                print(f"::warning::Skipping Projects V2 count ({type(error).__name__}); add read:project scope to include it.")
            try:
                created_node = ((run_gql(VIEWER_CREATED_REPOS_QUERY) or {}).get("viewer") or {}).get("createdRepos")
                if isinstance(created_node, dict) and created_node.get("totalCount") is not None:
                    viewer_extras["created_repos"] = rules._clean_count(created_node.get("totalCount"))
            except Exception as error:
                print(f"::warning::Skipping created_repos count ({type(error).__name__}).")
            for key, query, conn_key, extract in (
                ("pr_comments", VIEWER_PR_COMMENTS_QUERY, "pullRequests", lambda n: n.get("totalCommentsCount")),
                ("issue_thread_comments", VIEWER_ISSUE_COMMENTS_QUERY, "issues", lambda n: (n.get("comments") or {}).get("totalCount")),
            ):
                try:
                    counted = _sum_viewer_pages(run_gql, query, conn_key, extract, clock, started, budget)
                    if counted is not None:
                        viewer_extras[key] = counted
                except Exception as error:
                    print(f"::warning::Skipping {key} count ({type(error).__name__}).")
        conn = viewer.get("repositories") or {}
        for repo in conn.get("nodes") or ():
            if repo and repo.get("viewerPermission") in PUSH_PERMISSIONS:
                repos_by_name.setdefault(repo["nameWithOwner"], repo)
        page_info = conn.get("pageInfo") or {}
        if not page_info.get("hasNextPage"):
            break
        after = page_info.get("endCursor")
        if not after or after in cursors or clock() - started >= budget:
            done = False
            break
        cursors.add(after)
    org_after, org_cursors = None, set()
    while True:
        if clock() - started >= budget:
            done = False
            break
        org_conn = ((run_gql(VIEWER_ORGS_QUERY, *([f"cursor={org_after}"] if org_after else [])) or {}).get("viewer") or {}).get("organizations") or {}
        for org in org_conn.get("nodes") or ():
            for repo in ((org or {}).get("repositories") or {}).get("nodes") or ():
                if repo and repo.get("viewerPermission") in PUSH_PERMISSIONS:
                    repos_by_name.setdefault(repo["nameWithOwner"], repo)
        org_info = org_conn.get("pageInfo") or {}
        if not org_info.get("hasNextPage"):
            break
        org_after = org_info.get("endCursor")
        if not org_after or org_after in org_cursors:
            done = False
            break
        org_cursors.add(org_after)
    return vid, list(repos_by_name.values()), viewer_extras, done


def _scan_repo_commits(repo, login, vid, known_tips, seen_hashes, run_gql, clock, started, budget):
    full_name = repo["nameWithOwner"]
    r_owner, r_name = full_name.split("/", 1)
    refs_conn = repo.get("refs") or {}
    branches = list(refs_conn.get("nodes") or ())
    ref_info = refs_conn.get("pageInfo") or {}
    ref_after, ref_cursors = ref_info.get("endCursor") if ref_info.get("hasNextPage") else None, set()
    whole = not ref_info.get("hasNextPage") or bool(ref_after)
    while ref_after and ref_after not in ref_cursors:
        if clock() - started >= budget:
            whole = False
            break
        ref_cursors.add(ref_after)
        try:
            more = (run_gql(REPO_REFS_QUERY, f"owner={r_owner}", f"name={r_name}", f"after={ref_after}")
                    .get("repository") or {}).get("refs") or {}
        except Exception as error:
            print(f"::warning::Couldn't list extra branches for a repository ({type(error).__name__}).")
            whole = False
            break
        branches.extend(more.get("nodes") or ())
        more_info = more.get("pageInfo") or {}
        ref_after = more_info.get("endCursor") if more_info.get("hasNextPage") else None

    by_tip = {}
    for ref in branches:
        tip_oid = ((ref or {}).get("target") or {}).get("oid")
        if not tip_oid:
            continue
        branch_key = _cache_hash(f"{login.lower()}:{full_name}:{ref.get('name', '')}")
        tip_hash = _cache_hash(tip_oid)
        if known_tips.get(branch_key) != tip_hash:
            by_tip.setdefault(tip_oid, []).append((branch_key, tip_hash))

    found_oids, completed_tips = {}, {}
    for tip_oid, branch_entries in by_tip.items():
        if clock() - started >= budget:
            whole = False
            break
        after_c, c_cursors, consecutive, finished, tip_oids = None, set(), 0, True, {}
        while True:
            if clock() - started >= budget:
                finished = False
                break
            vars_c = [f"owner={r_owner}", f"name={r_name}", f"oid={tip_oid}", f"author={vid}"] + ([f"after={after_c}"] if after_c else [])
            try:
                hist = ((run_gql(BRANCH_HISTORY_QUERY, *vars_c).get("repository") or {}).get("object") or {}).get("history")
            except Exception as error:
                print(f"::warning::Couldn't read commit history for a branch ({type(error).__name__}).")
                finished = False
                break
            if not hist:
                break
            for commit in hist.get("nodes") or ():
                if not commit or not commit.get("oid"):
                    continue
                oid_h = _cache_hash(commit["oid"])
                if oid_h in seen_hashes or oid_h in found_oids or oid_h in tip_oids:
                    consecutive += 1
                    if consecutive >= LINES_STOP_AFTER:
                        break
                    continue
                consecutive = 0
                merge = ((commit.get("parents") or {}).get("totalCount") or 0) > 1
                tip_oids[oid_h] = (0, 0) if merge else tuple(rules._clean_lines([commit.get("additions", 0), commit.get("deletions", 0)]))
            if consecutive >= LINES_STOP_AFTER:
                break
            p_info = hist.get("pageInfo") or {}
            if not p_info.get("hasNextPage"):
                break
            after_c = p_info.get("endCursor")
            if not after_c or after_c in c_cursors:
                finished = False
                break
            c_cursors.add(after_c)
        if finished:
            found_oids.update(tip_oids)
            for branch_key, tip_hash in branch_entries:
                completed_tips[branch_key] = tip_hash
        whole = whole and finished
    return found_oids, completed_tips, whole


def _scan_repo_merged_prs(repo, login, known_merged_oids, known_merged_repos, run_gql, clock, started, budget):
    if rules._clean_count((repo.get("mergedPrs") or {}).get("totalCount")) <= 0:
        return {}, None
    full_name = repo["nameWithOwner"]
    r_owner, r_name = full_name.split("/", 1)
    repo_key = _cache_hash(f"repo:{repo['id']}") if repo.get("id") else _cache_hash(f"repo:{full_name}")
    prev_rm = known_merged_repos.get(repo_key) or {}
    prev_since = prev_rm.get("since") if isinstance(prev_rm.get("since"), str) else None
    prev_cursor = prev_rm.get("cursor") if isinstance(prev_rm.get("cursor"), str) else None
    prev_done = bool(prev_rm.get("done"))
    found_merged = {}

    def pull_pages(start_cursor, stop_before_iso, *, min_pages=0, stop_cursor=None):
        cur, seen_c, top_upd, fetched = start_cursor, set(), None, 0
        while True:
            if fetched >= min_pages and clock() - started >= budget:
                return False, cur, top_upd
            pr_vars = [f"owner={r_owner}", f"name={r_name}"] + ([f"cursor={cur}"] if cur else [])
            try:
                pr_conn = ((run_gql(REPO_MERGED_PRS_QUERY, *pr_vars) or {}).get("repository") or {}).get("pullRequests") or {}
            except Exception as error:
                print(f"::warning::Skipping merged-PR scan for one repository ({type(error).__name__}).")
                return False, cur, top_upd
            fetched += 1
            hit_boundary = False
            for node in pr_conn.get("nodes") or ():
                if not isinstance(node, dict):
                    continue
                upd = node.get("updatedAt") if isinstance(node.get("updatedAt"), str) else ""
                if top_upd is None and upd:
                    top_upd = upd
                if stop_before_iso and upd and upd < stop_before_iso:
                    hit_boundary = True
                    break
                pr_id = node.get("id")
                if not pr_id:
                    continue
                by = (node.get("mergedBy") or {}).get("login") or ""
                author = (node.get("author") or {}).get("login") or ""
                if by.lower() == login.lower() and author.lower() != login.lower():
                    pr_h = _cache_hash(f"mpr:{pr_id}")
                    if pr_h not in known_merged_oids:
                        found_merged[pr_h] = node.get("mergedAt") if isinstance(node.get("mergedAt"), str) else ""
            if hit_boundary:
                return True, None, top_upd
            pr_info = pr_conn.get("pageInfo") or {}
            if not pr_info.get("hasNextPage"):
                return True, None, top_upd
            nxt = pr_info.get("endCursor")
            if stop_cursor and nxt == stop_cursor:
                return True, None, top_upd
            if not nxt or nxt in seen_c:
                return False, cur, top_upd
            seen_c.add(nxt)
            cur = nxt

    new_since, new_cursor, new_done = prev_since, prev_cursor, prev_done
    if prev_done:
        ok_recent, _, top_upd = pull_pages(None, prev_since, stop_cursor=prev_cursor)
        if ok_recent and top_upd and (not new_since or top_upd > new_since):
            new_since = top_upd
    elif prev_since and prev_cursor:
        ok_recent, _, top_upd = pull_pages(None, prev_since, stop_cursor=prev_cursor)
        if ok_recent and top_upd and top_upd > new_since:
            new_since = top_upd
        if ok_recent:
            ok_back, cur_back, _ = pull_pages(prev_cursor, None, min_pages=1)
            new_done, new_cursor = (True, None) if ok_back else (False, cur_back)
    else:
        ok_full, cur_back, top_upd = pull_pages(None, None)
        if top_upd and (not new_since or top_upd > new_since):
            new_since = top_upd
        new_done, new_cursor = (True, None) if ok_full else (False, cur_back)
    return found_merged, (repo_key, {"since": new_since, "cursor": new_cursor, "done": new_done})


def fetch_code_lines(login, cache=None, *, graphql=None, clock=time.monotonic, budget=LINES_BUDGET,
                     repo_out=None, extras_out=None, merged_others_out=None, merged_state=None):
    started = clock()
    run_gql = graphql or (lambda query, *variables: gh_api.gh(
        "graphql", "-f", f"query={query}", *(arg for var in variables for arg in ("-f", var)), attempts=2
    )["data"])
    try:
        inv = _fetch_viewer_inventory(login, run_gql, clock, started, budget)
    except Exception as error:
        print(f"::warning::Couldn't list @{login}'s repositories for code lines ({type(error).__name__}).")
        return None
    if inv is None:
        return None
    vid, repos, viewer_extras, done = inv

    fresh = isinstance(cache, dict) and cache.get("version") == CACHE_VERSION and (cache.get("owner") or "").lower() == login.lower()
    added, removed = rules._clean_lines([cache.get("added", 0), cache.get("removed", 0)]) if fresh else [0, 0]
    known_tips = dict(cache.get("tips") or {}) if fresh else {}
    seen_hashes = set(cache.get("oids") or ()) if fresh else set()
    m_fresh = isinstance(merged_state, dict) and (merged_state.get("owner") or "").lower() == login.lower()
    had_merged_cache = m_fresh and isinstance(merged_state.get("oids"), list)
    known_merged_oids = set(merged_state.get("oids") or ()) if had_merged_cache else set()
    known_merged_repos = {str(k): dict(v) for k, v in (merged_state.get("repos") or {}).items()
                          if isinstance(k, str) and isinstance(v, dict)} if m_fresh and isinstance(merged_state.get("repos"), dict) else {}

    if isinstance(repo_out, list):
        active = sorted(repos, key=lambda r: r.get("pushedAt") or "", reverse=True)
        repo_out[:] = [r["nameWithOwner"] for r in active[:ACTIONS_REPO_LIMIT] if r.get("nameWithOwner")]

    def scan_repo(repo):
        if clock() - started >= budget:
            return {}, {}, False, {}, None
        found_oids, completed_tips, whole = _scan_repo_commits(repo, login, vid, known_tips, seen_hashes, run_gql, clock, started, budget)
        found_merged, repo_m_update = _scan_repo_merged_prs(repo, login, known_merged_oids, known_merged_repos, run_gql, clock, started, budget)
        return found_oids, completed_tips, whole, found_merged, repo_m_update

    with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, max(1, len(repos)))) as pool:
        for found_oids, completed_tips, whole, found_merged, repo_m_update in pool.map(scan_repo, repos):
            done = done and whole
            for oid_h, (c_add, c_del) in found_oids.items():
                if oid_h not in seen_hashes:
                    seen_hashes.add(oid_h)
                    added += c_add
                    removed += c_del
            known_tips.update(completed_tips)
            for pr_h, merged_iso in found_merged.items():
                if pr_h not in known_merged_oids:
                    known_merged_oids.add(pr_h)
                    if merged_others_out is not None and merged_iso:
                        merged_others_out.append((pr_h, merged_iso, had_merged_cache))
            if repo_m_update is not None:
                known_merged_repos[repo_m_update[0]] = repo_m_update[1]
    if isinstance(merged_state, dict):
        merged_state.clear()
        merged_state.update({"owner": login.lower(), "oids": sorted(known_merged_oids), "repos": known_merged_repos})
    if known_merged_oids or any(rules._clean_count((r.get("mergedPrs") or {}).get("totalCount")) > 0 for r in repos) or had_merged_cache:
        viewer_extras["merged_others_prs"] = len(known_merged_oids)

    total_stars = sum(rules._clean_count(r.get("stargazerCount")) for r in repos)
    per_type = {k: sum(rules._clean_count((r.get(k) or {}).get("totalCount")) for r in repos)
                for k in ("releases", "deployments", "tags", "packages", "milestones", "forks", "watchers")} | viewer_extras
    present_extras = {k: rules._clean_count(per_type[k]) for k in EXTRA_KEYS if k in per_type}
    if isinstance(extras_out, dict):
        extras_out.clear()
        extras_out.update(present_extras)
    prev_extras_count = (rules._clean_count(cache.get("extras_count")) if fresh and "extras_count" in cache
                         else sum(rules._clean_count(cache["extras"].get(k)) for k in EXTRA_KEYS) if fresh and isinstance(cache.get("extras"), dict) else 0)
    prev_schema = rules._clean_count(cache.get("extras_schema")) if fresh else 0
    cur_schema = sum(1 << i for i, k in enumerate(EXTRAS_SCHEMA_KEYS) if k in present_extras)
    updated = {
        "version": CACHE_VERSION, "done": done, "owner": login.lower(), "added": added, "removed": removed,
        "stars": total_stars, "extras_schema": prev_schema | cur_schema,
        "extras_count": max(prev_extras_count, sum(present_extras.values())),
        "tips": known_tips, "oids": sorted(seen_hashes),
    }
    return [added, removed], updated


def fetch_badges(login, *, opener=None):
    if not isinstance(login, str) or not re.fullmatch(r"[A-Za-z0-9-]+", login.strip()):
        return None
    clean_login = login.strip()
    req = Request(f"https://github.com/{clean_login}?tab=achievements",
                  headers={"User-Agent": "wikiepeidia-readme-pet", "Accept": "text/html"})
    try:
        with (opener or urlopen)(req, timeout=15) as response:
            status = getattr(response, "status", 200)
            if status is not None and status != 200:
                print(f"::warning::Couldn't read @{clean_login}'s GitHub badges (HTTP {status}).")
                return None
            html = response.read().decode("utf8", "replace")
    except (HTTPError, URLError, TimeoutError, OSError) as error:
        print(f"::warning::Couldn't read @{clean_login}'s GitHub badges ({type(error).__name__}).")
        return None
    badges = {}
    for slug, inner in _ACHIEVEMENT_ANCHOR.findall(html):
        key = slug.strip().lower()
        if not key:
            continue
        tier_match, medal_match = _ACHIEVEMENT_TIER.search(inner), _ACHIEVEMENT_MEDAL.search(inner)
        tier = max(min(100, max(1, int(tier_match.group(1)))) if tier_match else 1,
                   _MEDAL_TIERS[medal_match.group(1).lower()] if medal_match else 1)
        badges[key] = max(badges.get(key, 0), tier)
    if not badges and "tab=achievements" not in html.lower() and "achievements" not in html.lower():
        print(f"::warning::Unexpected response while reading @{clean_login}'s GitHub badges; keeping cached badges.")
        return None
    return badges


def fetch_action_runs(login, since_iso, until_iso, *, repos=None, api=None, clock=time.monotonic,
                      budget=ACTIONS_BUDGET, by_day=None, checkpoints=None):
    default_start, end = rules.stamp_time(since_iso), rules.stamp_time(until_iso)
    if default_start == float("-inf") or end == float("-inf"):
        return None
    if end <= default_start and not checkpoints:
        return 0
    started, call_api = clock(), api or (lambda path: gh_api.gh(path, attempts=1))
    targets, seen_targets = [], set()

    def add_repo(full_name):
        if isinstance(full_name, str) and "/" in full_name:
            key = full_name.strip().lower()
            if key and key not in seen_targets:
                seen_targets.add(key)
                targets.append(full_name.strip())

    env_repo = os.environ.get("GITHUB_REPOSITORY") or ""
    if env_repo.lower().startswith(f"{login.lower()}/"):
        add_repo(env_repo)
    add_repo(f"{login}/{login}")
    if repos is not None:
        for repo in repos:
            if len(targets) >= ACTIONS_REPO_LIMIT:
                break
            add_repo(repo)
    else:
        try:
            listed = call_api(f"users/{login}/repos?sort=pushed&per_page={ACTIONS_REPO_LIMIT}")
            if isinstance(listed, list):
                for item in listed:
                    if len(targets) >= ACTIONS_REPO_LIMIT:
                        break
                    if isinstance(item, dict):
                        add_repo(item.get("full_name"))
        except Exception as error:
            print(f"::warning::Couldn't list @{login}'s repos for Actions passives ({type(error).__name__}).")

    cp_map = checkpoints if isinstance(checkpoints, dict) else {}

    def repo_window_start(full_name):
        key = _cache_hash(f"{login.lower()}:actions:{full_name.lower()}")
        ts = rules.stamp_time(cp_map.get(key)) if cp_map.get(key) else default_start
        if not math.isfinite(ts):
            ts = default_start
        return key, max(ts, end - 7 * rules.DAY)

    def scan_repo_runs(full_name):
        repo_key, repo_start = repo_window_start(full_name)
        if end <= repo_start:
            return True, repo_key, repo_start, {}
        found, upper_ts, min_created_stop = {}, None, repo_start - ACTIONS_LOOKBACK_PAD
        for _ in range(ACTIONS_MAX_SLICES):
            created_param = f"&created=..{time.strftime(rules.STAMP, time.gmtime(upper_ts))}" if upper_ts is not None else ""
            slice_oldest, hit_cap = None, False
            for page in range(1, ACTIONS_CAP_PAGES + 1):
                if clock() - started >= budget:
                    return False, repo_key, repo_start, {}
                try:
                    data = call_api(f"repos/{full_name}/actions/runs?status=completed{created_param}&per_page=100&page={page}")
                except Exception as error:
                    print(f"::warning::Couldn't read Actions runs for a repository ({type(error).__name__}).")
                    return False, repo_key, repo_start, {}
                runs = (data or {}).get("workflow_runs") if isinstance(data, dict) else None
                if not isinstance(runs, list) or not runs:
                    return True, repo_key, repo_start, found
                for run in runs:
                    if not isinstance(run, dict):
                        continue
                    created_ts = rules.stamp_time(run.get("created_at") or run.get("updated_at"))
                    if math.isfinite(created_ts) and (slice_oldest is None or created_ts < slice_oldest):
                        slice_oldest = created_ts
                    if run.get("conclusion") != "success":
                        continue
                    completed_ts = rules.stamp_time(run.get("updated_at") or run.get("created_at"))
                    if repo_start < completed_ts <= end and run.get("id") is not None:
                        found[run["id"]] = completed_ts
                if len(runs) < 100:
                    return True, repo_key, repo_start, found
                if page == ACTIONS_CAP_PAGES:
                    hit_cap = True
            if not hit_cap:
                return True, repo_key, repo_start, found
            if slice_oldest is None or (upper_ts is not None and slice_oldest >= upper_ts):
                return False, repo_key, repo_start, {}
            if slice_oldest <= min_created_stop:
                return True, repo_key, repo_start, found
            upper_ts = slice_oldest
        return False, repo_key, repo_start, {}

    all_found, any_ok, all_ok, failed_starts, succeeded_keys = {}, False, True, {}, set()
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(6, max(1, len(targets)))) as pool:
        for ok, repo_key, repo_start, repo_runs in pool.map(scan_repo_runs, targets):
            if ok:
                any_ok = True
                all_found.update(repo_runs)
                succeeded_keys.add(repo_key)
            else:
                all_ok = False
                failed_starts[repo_key] = time.strftime(rules.STAMP, time.gmtime(repo_start))
    if not any_ok or (checkpoints is None and not all_ok):
        return None
    if isinstance(checkpoints, dict):
        for key in succeeded_keys:
            checkpoints.pop(key, None)
        checkpoints.update(failed_starts)
        for key in list(checkpoints):
            if key not in failed_starts:
                ts = rules.stamp_time(checkpoints[key])
                if not math.isfinite(ts) or end - ts > 7 * rules.DAY:
                    checkpoints.pop(key, None)
    if by_day is not None:
        for ts in all_found.values():
            day = rules.utc_day(ts)
            by_day[day] = by_day.get(day, 0) + 1
    return len(all_found)


def fetch_contrib_history(login, today=None, *, graphql=None, budget=CONTRIB_BUDGET, clock=time.monotonic):
    started = clock()
    if today is None:
        today_date = datetime.now(timezone.utc).date()
    elif isinstance(today, datetime):
        today_date = today.date()
    elif isinstance(today, date):
        today_date = today
    else:
        try:
            today_date = datetime.fromtimestamp(int(today), timezone.utc).date()
        except (TypeError, ValueError, OverflowError, OSError):
            return None
    run_gql = graphql or (lambda query, *variables: gh_api.graphql_user(login, query, *variables))
    try:
        meta = run_gql(CONTRIB_YEARS_QUERY)
    except Exception as error:
        print(f"::warning::Couldn't read @{login}'s contribution years for Pet boost ({type(error).__name__}).")
        return None
    if not isinstance(meta, dict) or not isinstance(meta.get("createdAt"), str):
        return None
    try:
        joined = min(today_date, date.fromisoformat(meta["createdAt"][:10]))
    except ValueError:
        return None
    raw_years = ((meta.get("contributionsCollection") or {}).get("contributionYears")
                 if isinstance(meta.get("contributionsCollection"), dict) else None) or ()
    years = {yr for yr in raw_years if isinstance(yr, int) and not isinstance(yr, bool) and joined.year <= yr <= today_date.year}
    years.add(today_date.year)
    if today_date.year - 1 >= joined.year:
        years.add(today_date.year - 1)
    history = {}
    for year in sorted(years, reverse=True):
        if clock() - started >= budget:
            print(f"::warning::Out of time reading @{login}'s contribution calendar for Pet boost.")
            return None
        start, end = max(joined, date(year, 1, 1)), min(today_date, date(year, 12, 31))
        try:
            user = run_gql(CONTRIB_CALENDAR_QUERY, f"from={start}T00:00:00Z", f"to={end}T23:59:59Z")
        except Exception as error:
            print(f"::warning::Couldn't read @{login}'s contribution calendar for {year} ({type(error).__name__}).")
            return None
        cal = (user.get("contributionsCollection") or {}).get("contributionCalendar") if isinstance(user, dict) else None
        if not isinstance(cal, dict):
            return None
        for week in cal.get("weeks") or ():
            for entry in (week or {}).get("contributionDays") or ():
                if isinstance(entry, dict) and isinstance(entry.get("date"), str):
                    try:
                        when = date.fromisoformat(entry["date"][:10])
                    except ValueError:
                        continue
                    if start <= when <= end:
                        history[when] = core._clean_day_count(entry.get("contributionCount", 0))
    return history, joined
