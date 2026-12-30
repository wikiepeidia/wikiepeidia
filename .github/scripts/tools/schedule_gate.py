"""Skip GitHub Actions backup `schedule` runs when an output branch was recently updated,
and gate post-CI `workflow_run` checks so healthy scheduled generators don't spam status commits."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ALWAYS_POST_CI_WORKFLOWS = frozenset({"Rank preview page"})
POST_CI_WORKFLOW_FILES = frozenset({
    "pages.yml",
    "metrics.yml",
    "pet.yml",
    "snake.yml",
    "ai-quote.yml",
})
_ACTIVE_STATUSES = frozenset({"queued", "in_progress", "waiting", "pending"})
_NON_MAIN_EVENTS = frozenset({"pull_request", "pull_request_target", "merge_group", "issues"})
ACTIVE_RUN_MAX_AGE_SECONDS = 20 * 60


def last_branch_commit_ts(branch, run_fn=subprocess.run):
    fetch = run_fn(["git", "fetch", "--depth=1", "origin", branch], capture_output=True, text=True)
    if fetch.returncode != 0:
        return None
    log = run_fn(["git", "log", "-1", "--format=%ct", "FETCH_HEAD"], capture_output=True, text=True)
    if log.returncode != 0:
        return None
    try:
        return int(log.stdout.strip())
    except ValueError:
        return None


def _read_branch_json(branch, path, run_fn=subprocess.run):
    fetch = run_fn(["git", "fetch", "--depth=1", "origin", branch], capture_output=True, text=True)
    if fetch.returncode != 0:
        return None
    show = run_fn(["git", "show", f"FETCH_HEAD:{path}"], capture_output=True, text=True)
    if show.returncode != 0 or not show.stdout.strip():
        return None
    try:
        doc = json.loads(show.stdout)
        return doc if isinstance(doc, dict) else None
    except ValueError:
        return None


def branch_status_is_healthy(branch, run_fn=subprocess.run):
    """Return True iff `origin/<branch>:images/status.json` exists and reports `ok: true`."""
    doc = _read_branch_json(branch, "images/status.json", run_fn=run_fn)
    return isinstance(doc, dict) and doc.get("ok") is True


def ai_telemetry_has_error(run_fn=subprocess.run):
    """Return True iff `origin/ai-quote-output:images/ai-quote-status.json` reports a silent AI API failure."""
    doc = _read_branch_json("ai-quote-output", "images/ai-quote-status.json", run_fn=run_fn)
    if not isinstance(doc, dict):
        return False
    try:
        fails = int(doc.get("consecutive_api_failures") or 0)
    except (TypeError, ValueError):
        fails = 0
    return doc.get("last_api_ok") is False or fails > 0


def _parse_iso_ts(raw):
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        return datetime.fromisoformat(raw.strip().replace("Z", "+00:00")).astimezone(timezone.utc).timestamp()
    except ValueError:
        return None


def active_main_workflows(
    repo,
    *,
    head_sha=None,
    exclude_run_id=None,
    now=None,
    run_fn=subprocess.run,
):
    """Return names of tracked generator/CI workflows still queued/in-progress on `main` for this push/commit.

    Fail-open (returns `[]`) when `repo`/token is unavailable or the GitHub API fails so checks are never blocked.
    """
    repo_name = str(repo or "").strip()
    if not repo_name or not (os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")):
        return []
    proc = run_fn(
        ["gh", "api", f"repos/{repo_name}/actions/runs?branch=main&per_page=25"],
        capture_output=True, text=True,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        return []
    try:
        payload = json.loads(proc.stdout)
    except ValueError:
        return []
    runs = (payload.get("workflow_runs") or []) if isinstance(payload, dict) else []
    now_ts = time.time() if now is None else float(now)
    target_sha = str(head_sha or "").strip().lower()
    skip_id = str(exclude_run_id or "").strip()
    active = []
    for run in runs:
        if not isinstance(run, dict):
            continue
        if skip_id and str(run.get("id") or "").strip() == skip_id:
            continue
        status = str(run.get("status") or "").strip().lower()
        if status not in _ACTIVE_STATUSES:
            continue
        event = str(run.get("event") or "").strip().lower()
        if event in _NON_MAIN_EVENTS:
            continue
        branch = str(run.get("head_branch") or "").strip()
        if branch and branch != "main":
            continue
        head_repo = run.get("head_repository")
        if isinstance(head_repo, dict):
            full_name = str(head_repo.get("full_name") or "").strip()
            if full_name and full_name.casefold() != repo_name.casefold():
                continue
        wf_file = Path(str(run.get("path") or "")).name
        if wf_file not in POST_CI_WORKFLOW_FILES:
            continue
        if target_sha:
            run_sha = str(run.get("head_sha") or "").strip().lower()
            if run_sha and run_sha != target_sha:
                continue
        created_ts = _parse_iso_ts(run.get("created_at"))
        if created_ts is not None and (now_ts - created_ts) > ACTIVE_RUN_MAX_AGE_SECONDS:
            continue
        label = str(run.get("name") or wf_file).strip()
        if label and label not in active:
            active.append(label)
    return active


def should_run_workflow(
    branch,
    min_age_seconds,
    event_name=None,
    now=None,
    run_fn=subprocess.run,
    *,
    workflow_name=None,
    workflow_conclusion=None,
    workflow_event=None,
    head_sha=None,
    workflow_run_id=None,
    repo=None,
):
    event = event_name if event_name is not None else os.environ.get("GITHUB_EVENT_NAME", "")
    repo_name = os.environ.get("GITHUB_REPOSITORY", "") if repo is None else repo
    if event == "workflow_run":
        wf_name = (os.environ.get("WORKFLOW_RUN_NAME", "") if workflow_name is None else str(workflow_name)).strip()
        concl = (os.environ.get("WORKFLOW_RUN_CONCLUSION", "") if workflow_conclusion is None else str(workflow_conclusion)).strip().lower()
        wf_event = (os.environ.get("WORKFLOW_RUN_EVENT", "") if workflow_event is None else str(workflow_event)).strip().lower()
        sha = (os.environ.get("WORKFLOW_RUN_HEAD_SHA", "") if head_sha is None else str(head_sha)).strip()
        run_id = (os.environ.get("WORKFLOW_RUN_ID", "") if workflow_run_id is None else str(workflow_run_id)).strip()
        if concl in ("skipped", "cancelled"):
            print(f"::notice::Skipping post-CI check: {wf_name or 'workflow'} ended with {concl}.")
            return False
        if concl in ("failure", "timed_out"):
            print(f"::notice::Running immediate post-CI alert: {wf_name or 'workflow'} ended with {concl}.")
            return True
        if branch == "status-output":
            pending = active_main_workflows(repo_name, head_sha=sha, exclude_run_id=run_id, now=now, run_fn=run_fn)
            if pending:
                print(f"::notice::Deferring post-CI check after {wf_name or 'workflow'} until active main workflow(s) complete: {', '.join(pending)}.")
                return False
        if wf_name in ALWAYS_POST_CI_WORKFLOWS or wf_event == "push":
            print(f"::notice::Running post-CI check right after {wf_name or 'workflow'} ({wf_event or 'completed'}/{concl or 'completed'}).")
            return True
        if wf_name == "Generate AI quote" and ai_telemetry_has_error(run_fn=run_fn):
            print("::notice::Running immediate post-AI alert: ai-quote-status.json reports an AI API failure.")
            return True
        if branch_status_is_healthy(branch, run_fn=run_fn):
            print(f"::notice::Skipping post-CI check: {wf_name or 'workflow'} succeeded and {branch} is already healthy.")
            return False
        print(f"::notice::Running post-CI recovery check: {wf_name or 'workflow'} succeeded while {branch} had an active error.")
        return True
    if event == "push" and branch == "status-output":
        sha = (os.environ.get("GITHUB_SHA", "") if head_sha is None else str(head_sha)).strip()
        pending = active_main_workflows(repo_name, head_sha=sha, now=now, run_fn=run_fn)
        if pending:
            print(f"::notice::Deferring push status check until active main workflow(s) complete: {', '.join(pending)}.")
            return False
        return True
    if event != "schedule":
        return True
    last_ts = last_branch_commit_ts(branch, run_fn=run_fn)
    if last_ts is None:
        print(f"::warning::Schedule gate could not read latest commit on origin/{branch}; running fallback workflow.")
        return True
    age = max(0, int((time.time() if now is None else now) - last_ts))
    if age < min_age_seconds:
        print(f"::notice::Skipping GitHub schedule fallback: {branch} was updated {age // 60}m ago (< {min_age_seconds // 60}m).")
        return False
    print(f"::notice::Running GitHub schedule fallback: {branch} is {age // 60}m old (>= {min_age_seconds // 60}m).")
    return True


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        raise SystemExit("Usage: schedule_gate.py <output_branch> <min_age_seconds>")
    run = should_run_workflow(args[0], int(args[1]))
    output_path = os.environ.get("GITHUB_OUTPUT")
    if output_path:
        with open(output_path, "a", encoding="utf8") as output:
            print(f"should_run={'true' if run else 'false'}", file=output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
