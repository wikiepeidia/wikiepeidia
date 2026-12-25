"""Checks every image the README shows from an output branch: it is there, it is a real SVG, and its branch was
updated recently. When GitHub rejects a deploy (issue #46), only that run fails, and the card quietly goes stale."""

import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
IMAGE = re.compile(r"https://raw\.githubusercontent\.com/wikiepeidia/wikiepeidia/([\w.-]+)/([^\s\"'?)]+)")
GATE = re.compile(r"schedule_gate\.py ([\w.-]+) (\d+)")
MIN_LIMIT = 3 * 3600  # an hourly card may miss two runs before it counts as stale


def images(readme):
    """(branch, path) of every image the README loads from this repository's raw files."""
    return sorted(set(IMAGE.findall(readme)))


def limits(workflows):
    """How old each output branch may get: three times the age at which its backup schedule takes over."""
    return {branch: max(3 * int(seconds), MIN_LIMIT) for branch, seconds in GATE.findall(workflows)}


def problems(found, allowed, read, age):
    """What's wrong, as lines to print. read(branch, path) gives the file's bytes or None,
    age(branch) the seconds since the branch's last commit or None if it doesn't exist."""
    out = []
    for branch in sorted({branch for branch, _ in found}):
        seconds = age(branch)
        if seconds is None:
            out.append(f"{branch}: the branch doesn't exist")
        elif branch not in allowed:
            out.append(f"{branch}: no workflow publishes it")
        elif seconds > allowed[branch]:
            out.append(f"{branch}: last updated {seconds // 3600}h ago, more than its {allowed[branch] // 3600}h")
    for branch, path in found:
        if age(branch) is None:
            continue 
        data= read(branch,path)
        if data is None:
            out.append(f"{branch}/{path}: missing")
            continue
        try:
            if ET.fromstring(data).tag != "{http://www.w3.org/2000/svg}svg":
               out.append(f"{branch}/{path}: not an SVG")
        except ET.ParseError as error:
            out.append(f"{branch}/{path}: broken SVG ({error})")
    return out


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True)


def main():
    found = images((ROOT / "README.md").read_text(encoding="utf8"))
    allowed = limits("".join(p.read_text(encoding="utf8") for p in (ROOT / ".github" / "workflows").glob("*.yml")))
    branches = sorted({branch for branch, _ in found})
    for branch in branches:
        git("fetch", "--quiet", "--depth=1", "origin", f"+refs/heads/{branch}:refs/remotes/origin/{branch}")
    now = time.time()

    def age(branch):
        log = git("log", "-1", "--format=%ct", f"refs/remotes/origin/{branch}")
        return int(now - int(log.stdout)) if log.returncode == 0 and log.stdout.strip() else None

    def read(branch, path):
        show = git("show", f"refs/remotes/origin/{branch}:{path}")
        return show.stdout if show.returncode == 0 else None

    wrong = problems(found, allowed, read, age)
    for line in wrong:
        print(f"::error::{line}")
    if not wrong:
        print(f"::notice::All {len(found)} README images on {len(branches)} branches are there and fresh.")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
