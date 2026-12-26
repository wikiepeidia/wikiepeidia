"""CI-only GitHub API lookups for the README pet (visitor/owner rank, visitor code lines, and review windows)."""

import calendar
import math
import time

from metrics import core
from metrics import github as gh_api
from pet import rules

YEAR_COMMITS_SCALE = 4

QUICK_QUERY = """query($login:String!) { user(login:$login) {
  followers { totalCount } pullRequests { totalCount } issues { totalCount }
  contributionsCollection { totalCommitContributions totalPullRequestReviewContributions }
  repositories(ownerAffiliations: OWNER, privacy: PUBLIC, first: 100, orderBy: {field: STARGAZERS, direction: DESC}) {
    nodes { stargazerCount } } } }"""

PR_CODE_QUERY = """query($login:String!) { user(login:$login) { id
  pullRequests(last: 100) { nodes { additions deletions merged mergeCommit { oid }
    commits(last: 1) { nodes { commit { oid } } } repository { isPrivate } } } } }"""

REPO_CODE_QUERY = """query($login:String!, $id:ID!) { user(login:$login) {
  repositories(ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC, first: 10, orderBy: {field: PUSHED_AT, direction: DESC}) {
    nodes { nameWithOwner defaultBranchRef { target { ... on Commit { history(first: 50, author: {id: $id}) {
      nodes { oid additions deletions parents { totalCount } } } } } } } } } }"""

SINCE_QUERY = """query($login:String!, $from:DateTime!, $to:DateTime!, $after:String) { user(login:$login) {
  contributionsCollection(from: $from, to: $to) {
    contributionCalendar { weeks { contributionDays { date contributionCount } } }
    pullRequestReviewContributions(first: 100, after: $after) {
      pageInfo { hasNextPage endCursor }
      nodes { occurredAt }
    }
  } } }"""


def quick_counts(login):
    user = gh_api.graphql_user(login, QUICK_QUERY)
    year = user["contributionsCollection"]
    return (year["totalCommitContributions"], user["pullRequests"]["totalCount"], user["issues"]["totalCount"],
            year["totalPullRequestReviewContributions"],
            sum(repo["stargazerCount"] for repo in user["repositories"]["nodes"]), user["followers"]["totalCount"])


def code_lines(login):
    """Public lines changed by a visitor (last 100 PRs + last 50 commits on 10 recent non-fork public repos)."""
    def ask(query, *variables):
        fields = [arg for variable in (f"login={login}", *variables) for arg in ("-f", variable)]
        return gh_api.gh("graphql", "-f", f"query={query}", *fields, attempts=1)["data"]["user"]
    try:
        user = ask(PR_CODE_QUERY)
        prs = user["pullRequests"]["nodes"]
    except Exception as error:
        print(f"::warning::Couldn't read @{login}'s code ({type(error).__name__}).")
        return None
    try:
        repos = [repo for repo in ask(REPO_CODE_QUERY, f"id={user['id']}")["repositories"]["nodes"] if isinstance(repo, dict)]
    except Exception as error:
        print(f"::warning::Only @{login}'s PRs count as code this time ({type(error).__name__}).")
        repos = []
    commits = [node for repo in repos for node in (((repo.get("defaultBranchRef") or {}).get("target") or {}).get("history")
                                                   or {}).get("nodes") or [] if isinstance(node, dict)]
    read = {node.get("oid") for node in commits} - {None}
    prs = [pr for pr in prs or [] if isinstance(pr, dict) and (pr.get("repository") or {}).get("isPrivate") is not True]

    def landed(pr):
        heads = (((node or {}).get("commit") or {}).get("oid") for node in (pr.get("commits") or {}).get("nodes") or [])
        return pr.get("merged") is True and not read.isdisjoint({(pr.get("mergeCommit") or {}).get("oid"), *heads})

    found = [node for node in commits if ((node.get("parents") or {}).get("totalCount") or 0) < 2]
    return sum(rules.lines_total([node.get("additions"), node.get("deletions")]) for node in found + [pr for pr in prs if not landed(pr)])


def fetch_stats(login, full=True):
    reads = (("full", lambda: gh_api.profile_rank(login)[2], 1), ("estimate", lambda: quick_counts(login), YEAR_COMMITS_SCALE))
    for how, read, scale in reads if full else reads[1:]:
        try:
            counts = rules.clean(read())
        except Exception as error:
            print(f"::warning::Couldn't read @{login}'s GitHub stats ({how}: {type(error).__name__}).")
            continue
        graded = (scale * counts[0], *counts[1:])
        return core.readme_rank(*graded), core.rank_score(*graded), counts, how
    return None


def _calendar_days(calendar_data, start_day, end_day):
    out = set()
    for week in (calendar_data or {}).get("weeks") or ():
        for entry in week.get("contributionDays") or ():
            if (entry.get("contributionCount") or 0) > 0:
                try:
                    day = calendar.timegm(time.strptime(entry["date"], "%Y-%m-%d")) // rules.DAY
                except (KeyError, TypeError, ValueError):
                    continue
                if start_day <= day <= end_day:
                    out.add(day)
    return out


def reviews_since(login, iso, until, *, by_day=None, active_days=None):
    start, end = rules.stamp_time(iso), rules.stamp_time(until)
    if start == -math.inf or end == -math.inf:
        return None
    if end <= start:
        return 0
    try:
        days, cal_days, cursors, after = {}, set(), set(), None
        while True:
            variables = [f"from={iso}", f"to={until}"] + ([f"after={after}"] if after else [])
            coll = gh_api.graphql_user(login, SINCE_QUERY, *variables)["contributionsCollection"]
            if after is None and active_days is not None:
                cal_days = _calendar_days(coll.get("contributionCalendar"), rules.utc_day(start), rules.utc_day(end))
            conn = coll["pullRequestReviewContributions"]
            for node in conn["nodes"]:
                stamp = rules.stamp_time(node.get("occurredAt")) if node else -math.inf
                if start < stamp <= end:
                    day = rules.utc_day(stamp)
                    days[day] = days.get(day, 0) + 1
            page_info = conn["pageInfo"]
            if page_info["hasNextPage"] is False:
                if by_day is not None:
                    by_day.update(days)
                if active_days is not None:
                    active_days.update(cal_days)
                return sum(days.values())
            after = page_info.get("endCursor")
            if not after or after in cursors:
                return None
            cursors.add(after)
    except Exception as error:
        print(f"::warning::Couldn't count @{login}'s new reviews ({type(error).__name__}).")
        return None
