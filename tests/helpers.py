"""Shared test paths, sys.path bootstrap, and lightweight HTTP/workdir helpers."""

import contextlib
import io
import json
import os
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / ".github" / "scripts"
SITE_DIR = REPO_ROOT / "site"
WORKFLOWS_DIR = REPO_ROOT / ".github" / "workflows"
TESTS_DIR = Path(__file__).resolve().parent

for _p in (str(SCRIPTS_DIR), str(SITE_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)


class FakeHTTPResponse:
    def __init__(self, payload, status=200):
        self._raw = payload.encode("utf8") if isinstance(payload, str) else json.dumps(payload).encode("utf8")
        self.status = status

    def read(self):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


@contextlib.contextmanager
def temp_workdir():
    """Run inside a clean temporary directory with an `images/` subdir and restore cwd on exit."""
    prev = os.getcwd()
    with tempfile.TemporaryDirectory() as folder:
        os.chdir(folder)
        os.mkdir("images")
        try:
            yield Path(folder)
        finally:
            os.chdir(prev)


@contextlib.contextmanager
def quiet():
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        yield buf
