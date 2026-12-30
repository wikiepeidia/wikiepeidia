"""CI-only GitHub API transport, profile/contribution queries, and metrics.yml entrypoint."""

import json
import math
import os
import re
import subprocess
import sys
import time
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

_SCRIPTS = str(Path(__file__).resolve().parents[1])
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

from metrics import core, rank_card  # noqa: E402

_GH_HTTP_STATUS = re.compile(r"\bHTTP\s+(\d{3})\b", re.IGNORECASE)
_GH_STATUS_LINE = re.compile(r"^HTTP/\S+\s+(\d{3})\b", re.IGNORECASE | re.MULTILINE)
_GH_HEADER_RETRY_AFTER = re.compile(r"^retry-after\s*:\s*(.+)$", re.IGNORECASE | re.MULTILINE)
_GH_RETRY_AFTER = re.compile(
    r"\bretry[- ]after[:\s]+(\d+)(?:\s*s(?:ec(?:ond)?s?)?)?\b(?!\s*(?:min|hour|hr|day))",
    re.IGNORECASE,
)
_GH_NO_RETRY_STATUSES = frozenset({400, 401, 403, 404, 405, 410, 422})


def _decode_bytes(raw):
    if not raw:
        return ""
    return raw.decode("utf8", "replace") if isinstance(raw, bytes) else str(raw)


def _split_http_headers(text, pos):
    headers = []
    while text.startswith("HTTP/", pos):
        sep, sep_len = text.find("\r\n\r\n", pos), 4
        lf = text.find("\n\n", pos)
        if lf != -1 and (sep == -1 or lf < sep):
            sep, sep_len = lf, 2
        if sep == -1:
            return "\n".join([*headers, text[pos:]]), len(text)
        headers.append(text[pos:sep])
        pos = sep + sep_len
    return ("\n\n".join(headers) if headers else None), pos


def _parse_gh_output(raw, slurp=False):
    text = _decode_bytes(raw)
    pos, n = 0, len(text)
    while pos < n and text[pos].isspace():
        pos += 1
    if not text.startswith("HTTP/", pos):
        return json.loads(text)
    decoder, pages = json.JSONDecoder(), []
    while pos < n:
        _, pos = _split_http_headers(text, pos)
        while pos < n and text[pos].isspace():
            pos += 1
        if pos >= n:
            break
        page, pos = decoder.raw_decode(text, pos)
        pages.append(page)
        while pos < n and text[pos].isspace():
            pos += 1
    if slurp:
        return pages
    if not pages:
        raise ValueError("gh api returned no JSON payload.")
    return pages[0] if len(pages) == 1 else pages


def _last_http_response(text):
    pos, n = 0, len(text)
    while pos < n and text[pos].isspace():
        pos += 1
    if not text.startswith("HTTP/", pos):
        return "", text
    decoder, last_headers, last_body = json.JSONDecoder(), "", ""
    while pos < n:
        headers, body_start = _split_http_headers(text, pos)
        if headers is None:
            break
        last_headers, pos = headers, body_start
        while pos < n and text[pos].isspace():
            pos += 1
        if pos >= n:
            last_body = ""
            break
        try:
            _, next_pos = decoder.raw_decode(text, pos)
        except ValueError:
            last_body = text[pos:]
            break
        last_body, pos = text[pos:next_pos], next_pos
        while pos < n and text[pos].isspace():
            pos += 1
    return last_headers, last_body


def _parse_retry_after_value(raw_value):
    val = str(raw_value or "").strip()
    if not val:
        return None
    if val.isdigit():
        return int(val)
    try:
        when = parsedate_to_datetime(val)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return max(0, math.ceil((when - datetime.now(timezone.utc)).total_seconds()))


def _gh_failure_info(error):
    output_text, stderr_text = _decode_bytes(error.output), _decode_bytes(error.stderr)
    last_headers, last_body = _last_http_response(output_text)
    header_statuses = _GH_STATUS_LINE.findall(last_headers)
    stderr_statuses = _GH_HTTP_STATUS.findall(stderr_text)
    status = int(header_statuses[-1]) if header_statuses else (int(stderr_statuses[-1]) if stderr_statuses else None)
    retry_after = None
    header_ra = _GH_HEADER_RETRY_AFTER.findall(last_headers)
    if header_ra:
        retry_after = _parse_retry_after_value(header_ra[-1])
    if retry_after is None:
        stderr_ra = _GH_RETRY_AFTER.search(stderr_text)
        if stderr_ra:
            retry_after = int(stderr_ra.group(1))
    diag_lower = f"{stderr_text}\n{last_body}".lower()
    if error.returncode == 4 or "gh auth login" in diag_lower:
        return status, False, None, False
    rate_limited = (status == 429 or "rate limit" in diag_lower or "rate_limited" in diag_lower
                    or (status == 403 and retry_after is not None))
    if rate_limited:
        if retry_after is not None and 0 <= retry_after <= 60:
            return status, True, max(1, retry_after), True
        return status, False, None, True
    if status in _GH_NO_RETRY_STATUSES or (status is not None and 400 <= status < 500 and status != 408):
        return status, False, None, False
    if retry_after is not None:
        return (status, False, None, False) if retry_after > 60 else (status, True, max(1, retry_after), False)
    return status, True, 10, False


def gh(*args, attempts=3):
    """Run `gh api --include`; retry transient timeouts/5xx and short Retry-After delays, fail fast on auth/4xx."""
    attempts, slurp = max(1, int(attempts)), "--slurp" in args
    api_args = [arg for arg in args if arg != "--slurp"]
    if "--include" not in api_args and "-i" not in api_args:
        api_args = ["--include", *api_args]
    for attempt in range(attempts):
        try:
            raw = subprocess.check_output(["gh", "api", *api_args], stderr=subprocess.PIPE)
            return _parse_gh_output(raw, slurp=slurp)
        except subprocess.CalledProcessError as error:
            status, retryable, delay, rate_limited = _gh_failure_info(error)
            reason = " ".join(part for part in (
                f"HTTP {status}" if status is not None and status != 200 else "",
                "rate limit" if rate_limited else "",
            ) if part)
            if not retryable or attempt + 1 == attempts:
                if not retryable and attempts > 1:
                    print(f"::warning::gh api failed ({reason or 'non-retryable error'}, not retrying).")
                raise
            detail = f"{reason}, " if reason else ""
            print(f"::warning::gh api failed ({detail}attempt {attempt + 1}/{attempts}); retrying in {delay}s.")
            time.sleep(delay)


def graphql_user(owner, query, *variables):
    fields = [arg for variable in variables for arg in ("-f", variable)]
    payload = gh("graphql", "-f", f"query={query}", "-f", f"login={owner}", *fields)
    return (payload.get("data") or {}).get("user") if isinstance(payload, dict) else None


def commit_count(owner, attempts=3):
    best = 0
    for attempt in range(attempts):
        result = gh(f"search/commits?q=author:{owner}&per_page=1")
        if not result.get("incomplete_results"):
            return result["total_count"]
        best = max(best, result["total_count"])
        if attempt + 1 < attempts:
            time.sleep(5)
    print(f"::warning::GitHub commit search stayed incomplete; rank uses at least {best:,} commits.")
    return best


def profile_rank(owner):
    query = """query($login:String!) { user(login:$login) {
      createdAt followers { totalCount } pullRequests { totalCount } issues { totalCount }
      contributionsCollection { totalPullRequestReviewContributions }
    } }"""
    user = graphql_user(owner, query)
    if not user:
        raise RuntimeError(f"GitHub user {owner!r} not found.")
    commits = commit_count(owner)
    repos = gh("--paginate", "--slurp", f"users/{owner}/repos?type=owner&per_page=100")
    stars = sum(repo["stargazers_count"] for page in repos for repo in page if isinstance(repo, dict) and not repo["private"])
    counts = (commits, user["pullRequests"]["totalCount"], user["issues"]["totalCount"],
              user["contributionsCollection"]["totalPullRequestReviewContributions"], stars, user["followers"]["totalCount"])
    return date.fromisoformat(user["createdAt"][:10]), core.readme_rank(*counts), counts


def daily_history(owner, joined, today, *, stats_out=None):
    query = """query($login:String!, $from:DateTime!, $to:DateTime!) {
      user(login:$login) { contributionsCollection(from:$from, to:$to) {
        commits:commitContributionsByRepository(maxRepositories:100){repository{id name visibility}}
        issues:issueContributionsByRepository(maxRepositories:100){repository{id name visibility}}
        prs:pullRequestContributionsByRepository(maxRepositories:100){repository{id name visibility}}
        reviews:pullRequestReviewContributionsByRepository(maxRepositories:100){repository{id name visibility} contributions{totalCount}}
        created:repositoryContributions(first:100){nodes{repository{id name visibility}} pageInfo{hasNextPage}}
        contributionCalendar { weeks { contributionDays { date contributionCount } } }
      } }
    }"""
    history, repositories, capped, reviews_capped, public_reviews = {}, {}, False, False, 0
    for year in range(joined.year, today.year + 1):
        start, end = max(joined, date(year, 1, 1)), min(today, date(year, 12, 31))
        user = graphql_user(owner, query, f"from={start}T00:00:00Z", f"to={end}T23:59:59Z")
        collection = user.get("contributionsCollection") if isinstance(user, dict) else None
        if not isinstance(collection, dict):
            raise RuntimeError(f"GitHub user {owner!r} returned no contribution data for {year}.")
        groups = [collection[key] for key in ("commits", "issues", "prs", "reviews")]
        capped |= any(len(group) == 100 for group in groups) or collection["created"]["pageInfo"]["hasNextPage"]
        reviews_capped |= len(collection["reviews"]) == 100
        for item in collection["reviews"]:
            repo = item.get("repository") if isinstance(item, dict) else None
            if repo and repo.get("visibility") == "PUBLIC":
                public_reviews += int((item.get("contributions") or {}).get("totalCount") or 0)
        for group in [*groups, collection["created"]["nodes"]]:
            repositories.update((item["repository"]["id"], item["repository"]["name"]) for item in group
                                if item["repository"] and item["repository"]["visibility"] == "PUBLIC")
        for week in collection["contributionCalendar"]["weeks"]:
            for day in week["contributionDays"]:
                when = date.fromisoformat(day["date"])
                if start <= when <= end:
                    history[when] = day["contributionCount"]
    if isinstance(stats_out, dict):
        stats_out["public_reviews"] = None if reviews_capped else public_reviews
    return history, f"{len(repositories)}{'+' if capped else ''}", {name.casefold() for name in repositories.values()}


def public_activity_counts(owner, *, stars=0, followers=0, public_reviews=None):
    """Fetch strictly public-repo commit/PR/issue totals; return None (never 0) on errors or incomplete_results."""
    def _search_total(endpoint):
        try:
            res = gh(endpoint, attempts=2)
            if not isinstance(res, dict) or res.get("incomplete_results"):
                return None
            total = res.get("total_count")
            return max(0, int(total)) if isinstance(total, int) and not isinstance(total, bool) else None
        except Exception:
            return None

    return (
        _search_total(f"search/commits?q=author:{owner}+is:public&per_page=1"),
        _search_total(f"search/issues?q=author:{owner}+is:pr+is:public&per_page=1"),
        _search_total(f"search/issues?q=author:{owner}+is:issue+is:public&per_page=1"),
        (max(0, int(public_reviews)) if isinstance(public_reviews, int) and not isinstance(public_reviews, bool) else None),
        max(0, int(stars or 0)),
        max(0, int(followers or 0)),
    )


def main():
    owner = os.environ.get("GITHUB_REPOSITORY_OWNER", "wikiepeidia")
    now_local = datetime.now(timezone(timedelta(hours=7)))
    today = now_local.date()
    joined, rank, counts = profile_rank(owner)
    hist_stats = {}
    try:
        history, repo_count, public_repos = daily_history(owner, joined, today, stats_out=hist_stats)
    except TypeError:
        history, repo_count, public_repos = daily_history(owner, joined, today)
    rank_card.render_rank_streak(history, joined, today, rank, counts)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf8") as output:
            print(f"repo_count={repo_count}", file=output)
            print(f"joined_date={joined:%d/%m/%Y}", file=output)
    from metrics import wakatime_card
    try:
        waka_snap = wakatime_card.render_wakatime(public_repos, now=now_local)
    except TypeError:
        waka_snap = wakatime_card.render_wakatime(public_repos)
    for card in ("metrics-activity.svg", "metrics-wakatime.svg"):
        path = Path("images", card)
        if path.exists():
            path.write_text(core.localize_svg_numbers(path.read_text(encoding="utf8")), encoding="utf8")
    cm = core.contribution_metrics(history, joined, today) if isinstance(history, dict) and joined else {}
    rank_score_val = None
    if counts and all(c is not None for c in counts):
        try:
            rank_score_val = core.rank_score(*counts)
        except Exception:
            rank_score_val = None
    pub_counts = public_activity_counts(
        owner,
        stars=(counts[4] if len(counts) > 4 else 0),
        followers=(counts[5] if len(counts) > 5 else 0),
        public_reviews=hist_stats.get("public_reviews"),
    )
    snap_out = Path("images/.metrics-snapshot.json")
    snap_out.parent.mkdir(parents=True, exist_ok=True)
    snap_out.write_text(json.dumps({
        "rank": [rank, rank_score_val] if isinstance(rank, str) else (list(rank) if isinstance(rank, (list, tuple)) else rank),
        "counts": list(pub_counts),
        "today": today.isoformat(),
        "captured_at": now_local.isoformat(timespec="seconds"),
        "streak": int(cm.get("current") or 0),
        "longest_streak": int(cm.get("longest") or 0),
        "today_contribs": int(history.get(today, 0)) if isinstance(history, dict) else 0,
        "waka": waka_snap,
    }, ensure_ascii=False), encoding="utf8")


if __name__ == "__main__":
    main()
