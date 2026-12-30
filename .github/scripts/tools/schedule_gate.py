"""Skip GitHub Actions backup `schedule` runs when an output branch was recently updated,
and gate post-CI `workflow_run` checks so healthy scheduled generators don't spam status commits."""

import json
import os
import subprocess
import sys
import time

ALWAYS_POST_CI_WORKFLOWS = frozenset({"Rank preview page"})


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


def should_run_workflow(
    branch,
    min_age_seconds,
    event_name=None,
    now=None,
    run_fn=subprocess.run,
    *,
    workflow_name=None,
    workflow_conclusion=None,
):
    event = event_name if event_name is not None else os.environ.get("GITHUB_EVENT_NAME", "")
    if event == "workflow_run":
        wf_name = (os.environ.get("WORKFLOW_RUN_NAME", "") if workflow_name is None else str(workflow_name)).strip()
        concl = (os.environ.get("WORKFLOW_RUN_CONCLUSION", "") if workflow_conclusion is None else str(workflow_conclusion)).strip().lower()
        if concl in ("skipped", "cancelled"):
            print(f"::notice::Skipping post-CI check: {wf_name or 'workflow'} ended with {concl}.")
            return False
        if concl in ("failure", "timed_out"):
            print(f"::notice::Running immediate post-CI alert: {wf_name or 'workflow'} ended with {concl}.")
            return True
        if wf_name in ALWAYS_POST_CI_WORKFLOWS:
            print(f"::notice::Running post-CI check right after {wf_name} ({concl or 'completed'}).")
            return True
        if wf_name == "Generate AI quote" and ai_telemetry_has_error(run_fn=run_fn):
            print("::notice::Running immediate post-AI alert: ai-quote-status.json reports an AI API failure.")
            return True
        if branch_status_is_healthy(branch, run_fn=run_fn):
            print(f"::notice::Skipping post-CI check: {wf_name or 'workflow'} succeeded and {branch} is already healthy.")
            return False
        print(f"::notice::Running post-CI recovery check: {wf_name or 'workflow'} succeeded while {branch} had an active error.")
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
