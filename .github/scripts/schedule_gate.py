"""Skip GitHub Actions backup `schedule` runs when an output branch was recently updated.

Primary runs (`workflow_dispatch` from cron-job.org / manual triggers, and `push`)
always execute immediately. When GitHub's native `schedule` fires, this gate checks
the latest commit timestamp on the target output branch: if it is still fresh, the
backup run is skipped cleanly; if the primary cron failed or expired, the backup
automatically takes over.
"""

import os
import subprocess
import sys
import time


def last_branch_commit_ts(branch, run_fn=subprocess.run):
    """Return UNIX timestamp of the latest commit on `origin/<branch>`, or None."""
    fetch = run_fn(
        ["git", "fetch", "--depth=1", "origin", branch],
        capture_output=True,
        text=True,
    )
    if fetch.returncode != 0:
        return None
    log = run_fn(
        ["git", "log", "-1", "--format=%ct", "FETCH_HEAD"],
        capture_output=True,
        text=True,
    )
    if log.returncode != 0:
        return None
    try:
        return int(log.stdout.strip())
    except ValueError:
        return None


def should_run_workflow(branch, min_age_seconds, event_name=None, now=None, run_fn=subprocess.run):
    """Return True if the workflow should execute, False if a recent run already updated `branch`."""
    event = event_name if event_name is not None else os.environ.get("GITHUB_EVENT_NAME", "")
    if event != "schedule":
        return True
    last_ts = last_branch_commit_ts(branch, run_fn=run_fn)
    if last_ts is None:
        print(
            f"::warning::Schedule gate could not read latest commit on origin/{branch}; "
            f"running fallback workflow."
        )
        return True
    current_ts = time.time() if now is None else now
    age = max(0, int(current_ts - last_ts))
    if age < min_age_seconds:
        print(
            f"::notice::Skipping GitHub schedule fallback: {branch} was updated "
            f"{age // 60}m ago (< {min_age_seconds // 60}m)."
        )
        return False
    print(
        f"::notice::Running GitHub schedule fallback: {branch} is "
        f"{age // 60}m old (>= {min_age_seconds // 60}m)."
    )
    return True


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        raise SystemExit("Usage: schedule_gate.py <output_branch> <min_age_seconds>")
    branch = args[0]
    min_age_seconds = int(args[1])
    run = should_run_workflow(branch, min_age_seconds)
    output_path = os.environ.get("GITHUB_OUTPUT")
    if output_path:
        with open(output_path, "a", encoding="utf8") as output:
            print(f"should_run={'true' if run else 'false'}", file=output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
