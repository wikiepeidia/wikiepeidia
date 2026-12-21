"""Unit tests for .github/scripts/schedule_gate.py."""

import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / ".github" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import schedule_gate as sg


def _proc(returncode=0, stdout=""):
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr="")


class TestScheduleGate(unittest.TestCase):
    def test_non_schedule_events_always_run(self):
        called = False

        def fail_if_called(*args, **kwargs):
            nonlocal called
            called = True
            return _proc()

        for event in ("workflow_dispatch", "push", ""):
            self.assertTrue(sg.should_run_workflow("metrics-output", 7200, event_name=event, run_fn=fail_if_called))
        self.assertFalse(called)

    def test_schedule_skips_when_output_branch_is_fresh(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            run = sg.should_run_workflow(
                "metrics-output",
                7200,
                event_name="schedule",
                now=1_700_003_600,
                run_fn=lambda cmd, **kw: _proc(0, "1700000000\n") if "log" in cmd else _proc(0),
            )
        self.assertFalse(run)
        self.assertIn("Skipping GitHub schedule fallback", buf.getvalue())

    def test_schedule_runs_when_output_branch_is_stale(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            run = sg.should_run_workflow(
                "metrics-output",
                7200,
                event_name="schedule",
                now=1_700_010_000,
                run_fn=lambda cmd, **kw: _proc(0, "1700000000\n") if "log" in cmd else _proc(0),
            )
        self.assertTrue(run)
        self.assertIn("Running GitHub schedule fallback", buf.getvalue())

    def test_schedule_runs_when_branch_missing_or_git_fails(self):
        # Fetch fails (first-ever run)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertTrue(
                sg.should_run_workflow("ai-quote-output", 3000, event_name="schedule", run_fn=lambda *a, **k: _proc(1))
            )
        self.assertIn("::warning::", buf.getvalue())
        self.assertIn("origin/ai-quote-output", buf.getvalue())
        # Log fails
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertTrue(
                sg.should_run_workflow(
                    "ai-quote-output",
                    3000,
                    event_name="schedule",
                    run_fn=lambda cmd, **kw: _proc(1) if "log" in cmd else _proc(0),
                )
            )
        self.assertIn("::warning::", buf.getvalue())
        # Non-integer timestamp
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertTrue(
                sg.should_run_workflow(
                    "ai-quote-output",
                    3000,
                    event_name="schedule",
                    run_fn=lambda cmd, **kw: _proc(0, "not-a-ts") if "log" in cmd else _proc(0),
                )
            )
        self.assertIn("::warning::", buf.getvalue())

    def test_main_writes_github_output_and_validates_args(self):
        with self.assertRaises(SystemExit):
            sg.main(["only-one-arg"])

        with tempfile.TemporaryDirectory() as tmp:
            gh_out = Path(tmp) / "gh_output.txt"
            with patch.dict(os.environ, {"GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_OUTPUT": str(gh_out)}):
                self.assertEqual(sg.main(["metrics-output", "7200"]), 0)
            self.assertEqual(gh_out.read_text(encoding="utf8").strip(), "should_run=true")

            gh_out.write_text("", encoding="utf8")
            with patch.dict(os.environ, {"GITHUB_EVENT_NAME": "schedule", "GITHUB_OUTPUT": str(gh_out)}), \
                 patch.object(sg, "should_run_workflow", return_value=False):
                self.assertEqual(sg.main(["metrics-output", "7200"]), 0)
            self.assertEqual(gh_out.read_text(encoding="utf8").strip(), "should_run=false")


if __name__ == "__main__":
    unittest.main()
