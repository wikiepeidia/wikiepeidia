"""CI-only all-repo, all-branch GitHub GraphQL code-lines scanner (not shipped to the browser preview)."""

import concurrent.futures
import hashlib
import math
import os
import re
import sys
import time
from contextvars import ContextVar
from datetime import date, datetime, timezone
from functools import wraps
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class _Proxy:
    def __init__(self, mapping):
        self._m = mapping

    def __getattr__(self, name):
        return self._m[name]


_CURRENT = ContextVar("_pet_lines_pet", default=None)


def _pet():
    ns = _CURRENT.get()
    if ns is not None:
        return ns
    mod = sys.modules.get("pet")
    if mod is not None:
        return mod
    import pet
    return pet


def _bind_fn(fn, proxy):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        token = _CURRENT.set(proxy)
        try:
            return fn(*args, **kwargs)
        finally:
            _CURRENT.reset(token)
    return wrapped


def bind_exports(namespace, names):
    proxy = _Proxy(namespace)
    g = globals()
    for name in names:
        val = g[name]
        namespace[name] = _bind_fn(val, proxy) if callable(val) else val


LINES_BUDGET = 90  # seconds of GraphQL all-repo/all-branch code-line scanning per run
LINES_STOP_AFTER = 20  # consecutive known commits before stopping incremental branch history walk
ACTIONS_BUDGET = 25  # seconds of REST GitHub Actions workflow-run scanning per run
ACTIONS_REPO_LIMIT = 15  # cap active repos queried for green workflow runs per sweep
ACTIONS_CAP_PAGES = 10  # GitHub REST caps /actions/runs at 1,000 results (10 pages x 100) per query
ACTIONS_MAX_PAGES = ACTIONS_CAP_PAGES
ACTIONS_MAX_SLICES = 8  # backward created=..ISO partitions for >1,000-run bursts (up to 8,000 runs/repo)
ACTIONS_LOOKBACK_PAD = 24 * 3600  # catch long-running jobs created up to 24h before window start
PUSH_PERMISSIONS = frozenset({"ADMIN", "MAINTAIN", "WRITE"})
CACHE_VERSION = 2  # 2: merges have no lines of their own (version 1 counted the merged branch's changes again)
EXTRA_KEYS = (
    "releases", "deployments", "tags", "packages", "milestones", "forks", "watchers",
    "merged_prs", "merged_others_prs", "commit_comments", "discussions", "discussion_comments",
    "issue_comments", "gists", "gist_comments", "projects_v2", "contributed_repos",
)
_ACHIEVEMENT_ANCHOR = re.compile(r"achievement=([a-z0-9-]+)[^>]*>([\s\S]{0,800}?)</a>", re.IGNORECASE)
_ACHIEVEMENT_TIER = re.compile(r"achievement-tier-label[^>]*>\s*[x×](\d+)\s*<", re.IGNORECASE)
_ACHIEVEMENT_MEDAL = re.compile(r"-(bronze|silver|gold)-[0-9a-f]+\.png\b", re.IGNORECASE)
_MEDAL_TIERS = {"bronze": 2, "silver": 3, "gold": 4}


def _cache_hash(text):
    """80-bit privacy-safe digest so private repo/branch names and commit SHAs never leak into pet-output."""
    return hashlib.sha256(text.encode("utf8")).hexdigest()[:20]


VIEWER_REPOS_QUERY = """query($cursor:String) { viewer {
  login id
  mergedPrs: pullRequests(states:MERGED) { totalCount }
  commitComments { totalCount }
  repositoryDiscussions { totalCount }
  repositoryDiscussionComments { totalCount }
  issueComments { totalCount }
  gists(privacy:ALL) { totalCount }
  gistComments { totalCount }
  repositoriesContributedTo { totalCount }
  repositories(first:100, after:$cursor, affiliations:[OWNER, COLLABORATOR, ORGANIZATION_MEMBER]) {
    pageInfo { hasNextPage endCursor }
    nodes {
      id nameWithOwner viewerPermission stargazerCount pushedAt
      releases { totalCount }
      deployments { totalCount }
      tags: refs(refPrefix:"refs/tags/") { totalCount }
      packages { totalCount }
      milestones { totalCount }
      forks { totalCount }
      watchers { totalCount }
      mergedPrs: pullRequests(states:MERGED) { totalCount }
      refs(refPrefix:"refs/heads/", first:100) {
        pageInfo { hasNextPage endCursor }
        nodes { name target { ... on Commit { oid } } }
      }
    }
  }
} }"""

# Optional separate query: projectsV2 requires the `read:project` token scope, so querying it independently
# ensures a token with `repo` + `read:org` never loses code-line or other activity XP on a scope error.
VIEWER_PROJECTS_QUERY = """query { viewer { projectsV2 { totalCount } } }"""

# Authoritative per-repo merged-PR scan: catches merge-only PRs (never misses PRs without comments/reviews
# like GitHub Search `involves:`), has zero Search indexing lag, and uses monotonic `updatedAt` watermarks +
# resumable cursors so edited PRs never hide unseen merges and large repos resume cleanly across sweeps.
REPO_MERGED_PRS_QUERY = """query($owner:String!, $name:String!, $cursor:String) {
  repository(owner:$owner, name:$name) {
    pullRequests(states:MERGED, first:100, orderBy:{field:UPDATED_AT, direction:DESC}, after:$cursor) {
      pageInfo { hasNextPage endCursor }
      nodes { id mergedAt updatedAt author { login } mergedBy { login } }
    }
  }
}"""

VIEWER_ORGS_QUERY = """query($cursor:String) { viewer {
  organizations(first:20, after:$cursor) {
    pageInfo { hasNextPage endCursor }
    nodes {
      repositories(first:50) {
        nodes {
          id nameWithOwner viewerPermission stargazerCount pushedAt
          releases { totalCount }
          deployments { totalCount }
          tags: refs(refPrefix:"refs/tags/") { totalCount }
          packages { totalCount }
          milestones { totalCount }
          forks { totalCount }
          watchers { totalCount }
          mergedPrs: pullRequests(states:MERGED) { totalCount }
          refs(refPrefix:"refs/heads/", first:100) {
            pageInfo { hasNextPage endCursor }
            nodes { name target { ... on Commit { oid } } }
          }
        }
      }
    }
  }
} }"""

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


def fetch_code_lines(login, cache=None, *, graphql=None, clock=time.monotonic, budget=LINES_BUDGET,
                     repo_out=None, extras_out=None, merged_others_out=None, merged_state=None):
    """Count total lines added & removed by `login` across every push-accessible repo (public, private, collaborator,
    org) and every branch, deduplicating commits by OID and caching privacy-safe SHA-256 hashes incrementally.
    Returns ([added, removed], updated_cache), or None if the token cannot read `login`'s viewer inventory.
    The cache says "done" when every branch tip is counted, so a total built from scratch is complete."""
    p = _pet()
    started = clock()
    run_gql = graphql or (lambda query, *variables: p.pa.gh(
        "graphql", "-f", f"query={query}", *(arg for var in variables for arg in ("-f", var)), attempts=2
    )["data"])
    done = True  # nothing was cut short by the time budget or a failed read
    try:
        repos_by_name = {}
        viewer_extras = {}
        vid, after, cursors = None, None, set()
        while True:
            data = run_gql(VIEWER_REPOS_QUERY, *([f"cursor={after}"] if after else []))
            viewer = (data or {}).get("viewer") or {}
            v_login = viewer.get("login") or ""
            if v_login.lower() != login.lower() or not viewer.get("id"):
                print(f"::warning::Skipping all-repo code-lines scan: token viewer '{v_login}' != '{login}'.")
                return None
            vid = viewer["id"]
            if not viewer_extras:
                for key, field in (
                    ("merged_prs", "mergedPrs"),
                    ("commit_comments", "commitComments"),
                    ("discussions", "repositoryDiscussions"),
                    ("discussion_comments", "repositoryDiscussionComments"),
                    ("issue_comments", "issueComments"),
                    ("gists", "gists"),
                    ("gist_comments", "gistComments"),
                    ("contributed_repos", "repositoriesContributedTo"),
                ):
                    node = viewer.get(field)
                    if isinstance(node, dict) and node.get("totalCount") is not None:
                        viewer_extras[key] = p._clean_count(node.get("totalCount"))
                # Projects V2 requires `read:project`; keep it optional so missing scope never blocks the scan.
                try:
                    proj_data = run_gql(VIEWER_PROJECTS_QUERY)
                    proj_node = ((proj_data or {}).get("viewer") or {}).get("projectsV2")
                    if isinstance(proj_node, dict) and proj_node.get("totalCount") is not None:
                        viewer_extras["projects_v2"] = p._clean_count(proj_node.get("totalCount"))
                except Exception as error:
                    print(f"::warning::Skipping Projects V2 count ({type(error).__name__}); add read:project scope to include it.")
            conn = viewer.get("repositories") or {}
            for repo in conn.get("nodes") or ():
                if repo and repo.get("viewerPermission") in PUSH_PERMISSIONS:
                    repos_by_name.setdefault(repo["nameWithOwner"], repo)
            page_info = conn.get("pageInfo") or {}
            if not page_info.get("hasNextPage"):
                break
            after = page_info.get("endCursor")
            if not after or after in cursors or clock() - started >= budget:
                done = False  # more repositories were left unlisted
                break
            cursors.add(after)
        # Also sweep organization repositories separately to stay well below GitHub's 500k GraphQL node cap.
        org_after, org_cursors = None, set()
        while True:
            if clock() - started >= budget:
                done = False
                break
            org_data = run_gql(VIEWER_ORGS_QUERY, *([f"cursor={org_after}"] if org_after else []))
            org_conn = ((org_data or {}).get("viewer") or {}).get("organizations") or {}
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
    except Exception as error:
        print(f"::warning::Couldn't list @{login}'s repositories for code lines ({type(error).__name__}).")
        return None

    fresh = isinstance(cache, dict) and cache.get("version") == CACHE_VERSION and (cache.get("owner") or "").lower() == login.lower()
    added, removed = p._clean_lines([cache.get("added", 0), cache.get("removed", 0)]) if fresh else [0, 0]
    known_tips = dict(cache.get("tips") or {}) if fresh else {}
    seen_hashes = set(cache.get("oids") or ()) if fresh else set()
    # Private resumable merged-PR state (stored in private Neon `pet_state`, NEVER in public pet-lines-cache.json).
    m_fresh = isinstance(merged_state, dict) and (merged_state.get("owner") or "").lower() == login.lower()
    had_merged_cache = m_fresh and isinstance(merged_state.get("oids"), list)
    known_merged_oids = set(merged_state.get("oids") or ()) if had_merged_cache else set()
    known_merged_repos = {
        str(k): dict(v) for k, v in (merged_state.get("repos") or {}).items()
        if isinstance(k, str) and isinstance(v, dict)
    } if m_fresh and isinstance(merged_state.get("repos"), dict) else {}

    def scan_repo(repo):
        """(new commits, branch tips counted, commits done, new merged-other PRs, repo merged-PR state entry)"""
        if clock() - started >= budget:
            return {}, {}, False, {}, None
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

        # Group changed branches by tip OID so identical tips are scanned once.
        by_tip = {}
        for ref in branches:
            if not ref:
                continue
            tip_oid = (ref.get("target") or {}).get("oid")
            if not tip_oid:
                continue
            branch_key = _cache_hash(f"{login.lower()}:{full_name}:{ref.get('name', '')}")
            tip_hash = _cache_hash(tip_oid)
            if known_tips.get(branch_key) == tip_hash:
                continue
            by_tip.setdefault(tip_oid, []).append((branch_key, tip_hash))

        found_oids, completed_tips = {}, {}
        for tip_oid, branch_entries in by_tip.items():
            if clock() - started >= budget:
                whole = False
                break
            # Kept only if the branch is read to its end: a cut walk saved as known would end the next one early
            after_c, c_cursors, consecutive, finished, tip_oids = None, set(), 0, True, {}
            while True:
                if clock() - started >= budget:
                    finished = False
                    break
                vars_c = [f"owner={r_owner}", f"name={r_name}", f"oid={tip_oid}", f"author={vid}"]
                if after_c:
                    vars_c.append(f"after={after_c}")
                try:
                    obj = (run_gql(BRANCH_HISTORY_QUERY, *vars_c).get("repository") or {}).get("object") or {}
                except Exception as error:
                    print(f"::warning::Couldn't read commit history for a branch ({type(error).__name__}).")
                    finished = False
                    break
                hist = obj.get("history")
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
                    # A merge's lines are the other branch's changes (often someone else's PR): it counts as a
                    # commit, with no lines of its own
                    merge = ((commit.get("parents") or {}).get("totalCount") or 0) > 1
                    c_add, c_del = (0, 0) if merge else p._clean_lines([commit.get("additions", 0), commit.get("deletions", 0)])
                    tip_oids[oid_h] = (c_add, c_del)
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
        # Scan merged PRs authored by OTHER people that `login` merged directly via repository.pullRequests.
        # - Keyed solely by stable PR node ID hash (rename-safe: renaming/transferring a repo never repays XP).
        # - Uses monotonic `updatedAt < since` boundary (edited PRs never hide unseen merges below them).
        # - Resumes historical backfill via per-repo `cursor` so large repos finish across sweeps instead of restarting.
        found_merged, repo_m_update = {}, None
        if p._clean_count((repo.get("mergedPrs") or {}).get("totalCount")) > 0:
            repo_key = _cache_hash(f"repo:{repo['id']}") if repo.get("id") else _cache_hash(f"repo:{full_name}")
            prev_rm = known_merged_repos.get(repo_key) or {}
            prev_since = prev_rm.get("since") if isinstance(prev_rm.get("since"), str) else None
            prev_cursor = prev_rm.get("cursor") if isinstance(prev_rm.get("cursor"), str) else None
            prev_done = bool(prev_rm.get("done"))

            def pull_pages(start_cursor, stop_before_iso, *, min_pages=0, stop_cursor=None):
                """Paginate merged PRs from `start_cursor`; returns (finished, next_cursor, top_updated_at).
                `min_pages` guarantees forward progress when a prior phase finished right at the budget edge;
                `stop_cursor` stops Phase 1 cleanly once it meets Phase 2's saved backfill cursor."""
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
                # Phase 1: always scan recent merges above `prev_since` with full remaining budget so a recent
                # merge on page 2 is never skipped while time remains (protecting same/prior-day Pet streak).
                ok_recent, _, top_upd = pull_pages(None, prev_since, stop_cursor=prev_cursor)
                if ok_recent and top_upd and top_upd > new_since:
                    new_since = top_upd
                # Phase 2: once recent merges are caught up, advance at least 1 backfill page so repeated
                # bounded sweeps never starve `prev_cursor` by only repeating page 1.
                if ok_recent:
                    ok_back, cur_back, _ = pull_pages(prev_cursor, None, min_pages=1)
                    if ok_back:
                        new_done, new_cursor = True, None
                    else:
                        new_cursor = cur_back
            else:
                # Initial scan: walk from the top and save `top_upd` + resumable `cur_back` if cut short by budget.
                ok_full, cur_back, top_upd = pull_pages(None, None)
                if top_upd and (not new_since or top_upd > new_since):
                    new_since = top_upd
                if ok_full:
                    new_done, new_cursor = True, None
                else:
                    new_cursor = cur_back
            repo_m_update = (repo_key, {"since": new_since, "cursor": new_cursor, "done": new_done})
        return found_oids, completed_tips, whole, found_merged, repo_m_update

    repos = list(repos_by_name.values())
    if isinstance(repo_out, list):
        active = sorted(repos, key=lambda r: r.get("pushedAt") or "", reverse=True)
        repo_out[:] = [r["nameWithOwner"] for r in active[:ACTIONS_REPO_LIMIT] if r.get("nameWithOwner")]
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
        merged_state.update({
            "owner": login.lower(),
            "oids": sorted(known_merged_oids),
            "repos": known_merged_repos,
        })
    if known_merged_oids or any(p._clean_count((r.get("mergedPrs") or {}).get("totalCount")) > 0 for r in repos) or had_merged_cache:
        viewer_extras["merged_others_prs"] = len(known_merged_oids)

    total_stars = sum(p._clean_count(r.get("stargazerCount")) for r in repos)
    # Build per-category activity counts in memory (for private Neon high-water-mark tracking), while
    # folding them into one aggregate `extras_count` in the public cache so private repo counts never leak by type.
    per_type = {
        "releases": sum(p._clean_count((r.get("releases") or {}).get("totalCount")) for r in repos),
        "deployments": sum(p._clean_count((r.get("deployments") or {}).get("totalCount")) for r in repos),
        "tags": sum(p._clean_count((r.get("tags") or {}).get("totalCount")) for r in repos),
        "packages": sum(p._clean_count((r.get("packages") or {}).get("totalCount")) for r in repos),
        "milestones": sum(p._clean_count((r.get("milestones") or {}).get("totalCount")) for r in repos),
        "forks": sum(p._clean_count((r.get("forks") or {}).get("totalCount")) for r in repos),
        "watchers": sum(p._clean_count((r.get("watchers") or {}).get("totalCount")) for r in repos),
        **viewer_extras,
    }
    if isinstance(extras_out, dict):
        extras_out.clear()
        extras_out.update({k: p._clean_count(per_type.get(k)) for k in EXTRA_KEYS})
    if fresh and "extras_count" in cache:
        prev_extras_count = p._clean_count(cache.get("extras_count"))
    elif fresh and isinstance(cache.get("extras"), dict):
        prev_extras_count = sum(p._clean_count(cache["extras"].get(k)) for k in EXTRA_KEYS)
    else:
        prev_extras_count = 0
    scanned_extras_count = sum(p._clean_count(per_type.get(k)) for k in EXTRA_KEYS)
    updated = {
        "version": CACHE_VERSION,
        "done": done,
        "owner": login.lower(),
        "added": added,
        "removed": removed,
        "stars": total_stars,
        "extras_count": max(prev_extras_count, scanned_extras_count),
        "tips": known_tips,
        "oids": sorted(seen_hashes),
    }
    return [added, removed], updated


def fetch_badges(login, *, opener=None):
    """Fetch public GitHub profile achievements ({slug: tier}) from github.com/<login>?tab=achievements.
    Returns dict on a valid HTTP 200 achievements page (including {} when none are shown or an ephemeral badge
    such as Public Sponsor has expired), or None on network/HTTP errors so cached badges are preserved."""
    if not isinstance(login, str) or not re.fullmatch(r"[A-Za-z0-9-]+", login.strip()):
        return None
    clean_login = login.strip()
    url = f"https://github.com/{clean_login}?tab=achievements"
    req = Request(url, headers={"User-Agent": "wikiepeidia-readme-pet", "Accept": "text/html"})
    open_fn = opener or urlopen
    try:
        with open_fn(req, timeout=15) as response:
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
        tier_match = _ACHIEVEMENT_TIER.search(inner)
        medal_match = _ACHIEVEMENT_MEDAL.search(inner)
        label_tier = min(100, max(1, int(tier_match.group(1)))) if tier_match else 1
        medal_tier = _MEDAL_TIERS[medal_match.group(1).lower()] if medal_match else 1
        tier = max(label_tier, medal_tier)
        badges[key] = max(badges.get(key, 0), tier)
    if not badges:
        lower = html.lower()
        if "tab=achievements" not in lower and "achievements" not in lower:
            print(f"::warning::Unexpected response while reading @{clean_login}'s GitHub badges; keeping cached badges.")
            return None
    return badges


def fetch_action_runs(login, since_iso, until_iso, *, repos=None, api=None, clock=time.monotonic,
                      budget=ACTIONS_BUDGET, by_day=None, checkpoints=None):
    """Count successful GitHub Actions workflow runs (including pet.yml itself) completed strictly inside
    each repository's (repo_since, until_iso] window across the owner's profile repo and recently active repos.
    When `checkpoints` (an opaque hashed-key -> ISO dict) is provided, only repositories whose scan completes
    fully pay out and advance their checkpoint; failed or budget-cut repos pay nothing and retry on the next sweep.
    Returns int count (or None if every repo query failed). Never persists repo or workflow names."""
    p = _pet()
    default_start, end = p.stamp_time(since_iso), p.stamp_time(until_iso)
    if default_start == float("-inf") or end == float("-inf"):
        return None
    if end <= default_start and not checkpoints:
        return 0
    started = clock()
    call_api = api or (lambda path: p.pa.gh(path, attempts=1))

    targets = []
    seen_targets = set()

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
        saved_iso = cp_map.get(key)
        ts = p.stamp_time(saved_iso) if saved_iso else default_start
        if not math.isfinite(ts):
            ts = default_start
        if end - ts > 7 * p.DAY:
            ts = end - 7 * p.DAY
        return key, ts

    def scan_repo_runs(full_name):
        """Return (ok, repo_key, repo_start_ts, {run_id: completed_ts}) for one repository.
        GitHub's /actions/runs API caps any single query at 1,000 results (10 pages x 100). When a burst fills
        all 10 pages, partitions backward with `created=..ISO` down to `repo_start - 24h` so bursts past 1,000
        runs are never silently truncated; refuses to advance the checkpoint unless full coverage is established."""
        repo_key, repo_start = repo_window_start(full_name)
        if end <= repo_start:
            return True, repo_key, repo_start, {}
        found = {}
        upper_ts = None
        min_created_stop = repo_start - ACTIONS_LOOKBACK_PAD
        for _ in range(ACTIONS_MAX_SLICES):
            created_param = f"&created=..{time.strftime(p.STAMP, time.gmtime(upper_ts))}" if upper_ts is not None else ""
            slice_oldest = None
            hit_cap = False
            for page in range(1, ACTIONS_CAP_PAGES + 1):
                if clock() - started >= budget:
                    return False, repo_key, repo_start, {}
                try:
                    data = call_api(
                        f"repos/{full_name}/actions/runs?status=completed{created_param}&per_page=100&page={page}"
                    )
                except Exception as error:
                    print(f"::warning::Couldn't read Actions runs for a repository ({type(error).__name__}).")
                    return False, repo_key, repo_start, {}
                runs = (data or {}).get("workflow_runs") if isinstance(data, dict) else None
                if not isinstance(runs, list) or not runs:
                    return True, repo_key, repo_start, found
                for run in runs:
                    if not isinstance(run, dict):
                        continue
                    created_ts = p.stamp_time(run.get("created_at") or run.get("updated_at"))
                    if math.isfinite(created_ts) and (slice_oldest is None or created_ts < slice_oldest):
                        slice_oldest = created_ts
                    if run.get("conclusion") != "success":
                        continue
                    completed_ts = p.stamp_time(run.get("updated_at") or run.get("created_at"))
                    if repo_start < completed_ts <= end:
                        run_id = run.get("id")
                        if run_id is not None:
                            found[run_id] = completed_ts
                if len(runs) < 100:
                    return True, repo_key, repo_start, found
                if page == ACTIONS_CAP_PAGES:
                    hit_cap = True
            if not hit_cap:
                return True, repo_key, repo_start, found
            if slice_oldest is None:
                return False, repo_key, repo_start, {}
            if slice_oldest <= min_created_stop:
                return True, repo_key, repo_start, found
            if upper_ts is not None and slice_oldest >= upper_ts:
                return False, repo_key, repo_start, {}
            upper_ts = slice_oldest
        return False, repo_key, repo_start, {}

    all_found = {}
    any_ok = False
    all_ok = True
    failed_starts = {}
    succeeded_keys = set()
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(6, max(1, len(targets)))) as pool:
        for ok, repo_key, repo_start, repo_runs in pool.map(scan_repo_runs, targets):
            if ok:
                any_ok = True
                all_found.update(repo_runs)
                succeeded_keys.add(repo_key)
            else:
                all_ok = False
                failed_starts[repo_key] = time.strftime(p.STAMP, time.gmtime(repo_start))

    if not any_ok:
        return None
    # When no per-repo checkpoint map is tracked, require every target repo to finish before advancing a shared window.
    if checkpoints is None and not all_ok:
        return None
    if isinstance(checkpoints, dict):
        # Sparse retry map: clear caught-up repos, save each failed repo's effective (7d-clamped) start,
        # and prune only abandoned repos not in this sweep that aged past 7 days.
        for key in succeeded_keys:
            checkpoints.pop(key, None)
        for key, start_iso in failed_starts.items():
            checkpoints[key] = start_iso
        for key in list(checkpoints):
            if key in failed_starts:
                continue
            ts = p.stamp_time(checkpoints[key])
            if not math.isfinite(ts) or end - ts > 7 * p.DAY:
                checkpoints.pop(key, None)
    if by_day is not None:
        for ts in all_found.values():
            day = p.utc_day(ts)
            by_day[day] = by_day.get(day, 0) + 1
    return len(all_found)


CONTRIB_BUDGET = 30  # seconds of GraphQL contribution-calendar fetching for Pet boost momentum

CONTRIB_YEARS_QUERY = """query($login:String!) { user(login:$login) {
  createdAt
  contributionsCollection { contributionYears }
} }"""

CONTRIB_CALENDAR_QUERY = """query($login:String!, $from:DateTime!, $to:DateTime!) { user(login:$login) {
  contributionsCollection(from:$from, to:$to) {
    contributionCalendar { weeks { contributionDays { date contributionCount } } }
  }
} }"""


def fetch_contrib_history(login, today=None, *, graphql=None, budget=CONTRIB_BUDGET, clock=time.monotonic):
    """Fetch the owner's daily contribution calendar across all active years as (history_dict, joined_date),
    or None on API failure / timeout. Kept strictly in memory (never written to public pet.json) so private
    contribution counts never leak."""
    p = _pet()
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

    run_gql = graphql or (lambda query, *variables: p.pa.graphql_user(login, query, *variables))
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
    years = set()
    for yr in raw_years:
        if isinstance(yr, int) and not isinstance(yr, bool) and joined.year <= yr <= today_date.year:
            years.add(yr)
    years.add(today_date.year)
    if today_date.year - 1 >= joined.year:
        years.add(today_date.year - 1)

    history = {}
    for year in sorted(years, reverse=True):
        if clock() - started >= budget:
            print(f"::warning::Out of time reading @{login}'s contribution calendar for Pet boost.")
            return None
        start = max(joined, date(year, 1, 1))
        end = min(today_date, date(year, 12, 31))
        try:
            user = run_gql(CONTRIB_CALENDAR_QUERY, f"from={start}T00:00:00Z", f"to={end}T23:59:59Z")
        except Exception as error:
            print(f"::warning::Couldn't read @{login}'s contribution calendar for {year} ({type(error).__name__}).")
            return None
        coll = user.get("contributionsCollection") if isinstance(user, dict) else None
        cal = coll.get("contributionCalendar") if isinstance(coll, dict) else None
        if not isinstance(cal, dict):
            return None
        for week in cal.get("weeks") or ():
            if not isinstance(week, dict):
                continue
            for entry in week.get("contributionDays") or ():
                if not isinstance(entry, dict) or not isinstance(entry.get("date"), str):
                    continue
                try:
                    when = date.fromisoformat(entry["date"][:10])
                except ValueError:
                    continue
                if start <= when <= end:
                    history[when] = p.pa._clean_day_count(entry.get("contributionCount", 0))
    return history, joined
