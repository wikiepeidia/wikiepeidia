"""Parallel test runner: unit tests by default (~2-4s); add --stress, --browser, or --all (used in CI).

Examples:
  python tests/fast.py                  # fast unit tests only (tests/unit/)
  python tests/fast.py --all            # full suite: unit + stress + browser
  python tests/fast.py --stress         # unit + stress
  python tests/fast.py --only browser   # only Playwright browser tests
  python tests/fast.py gauge pet        # substring filter (unit first; falls back to all tiers if needed)
"""

import os
import sys
import tempfile
import time
import unittest
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from io import StringIO
from pathlib import Path

TESTS = Path(__file__).resolve().parent
REPO_ROOT = TESTS.parent
TIERS = ("unit", "stress", "browser")


def flat(suite):
    return [test for part in suite for test in flat(part)] if isinstance(suite, unittest.TestSuite) else [suite]


def run(names):
    for p in (str(REPO_ROOT), str(TESTS)):
        if p not in sys.path:
            sys.path.insert(0, p)
    said = StringIO()
    with tempfile.TemporaryDirectory() as folder:
        os.chdir(folder)
        os.mkdir("images")
        result = unittest.TextTestRunner(said, buffer=True).run(unittest.defaultTestLoader.loadTestsFromNames(names))
        os.chdir(TESTS)
    return result.testsRun, len(result.skipped), result.collectedDurations, "" if result.wasSuccessful() else said.getvalue()


def discover_tiers(tiers):
    loader, names, errors = unittest.TestLoader(), [], []
    for tier in tiers:
        folder = TESTS / tier
        if not folder.is_dir():
            continue
        suite = loader.discover(str(folder), top_level_dir=str(REPO_ROOT))
        names.extend(test.id() for test in flat(suite))
        errors.extend(loader.errors)
        loader.errors.clear()
    return sorted(names), errors


def parse_args(argv):
    tiers, words, only = ["unit"], [], False
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--all":
            tiers = list(TIERS)
        elif arg == "--stress":
            if "stress" not in tiers:
                tiers.append("stress")
        elif arg == "--browser":
            if "browser" not in tiers:
                tiers.append("browser")
        elif arg == "--only" and i + 1 < len(argv):
            only = True
            tiers = [t for t in argv[i + 1].split(",") if t in TIERS]
            i += 1
        elif arg.startswith("--only="):
            only = True
            tiers = [t for t in arg.split("=", 1)[1].split(",") if t in TIERS]
        else:
            words.append(arg)
        i += 1
    return tiers or ["unit"], words, only


def main(argv):
    began = time.monotonic()
    tiers, words, explicit = parse_args(argv)
    explicit = explicit or any(a in ("--all", "--stress", "--browser") for a in argv)
    names, errors = discover_tiers(tiers)
    if errors:
        sys.exit("\n".join(errors))
    filtered = [n for n in names if not words or any(w.lower() in n.lower() for w in words)]
    # If a user filters by keyword without flags (e.g. `fast.py leaderboard`) and unit has no match, check all tiers.
    if words and not filtered and not explicit:
        all_names, all_errors = discover_tiers(TIERS)
        if all_errors:
            sys.exit("\n".join(all_errors))
        filtered = [n for n in all_names if any(w.lower() in n.lower() for w in words)]
        tiers = list(TIERS)
    if not filtered:
        sys.exit("No test matched.")

    # Group browser tests by test class so each class boots Chromium + Pyodide once per worker.
    browser_by_cls, other = defaultdict(list), []
    for name in filtered:
        if ".browser." in name:
            browser_by_cls[name.rsplit(".", 1)[0]].append(name)
        else:
            other.append(name)
    cores = min(os.cpu_count() or 1, max(1, len(browser_by_cls) + len(other)))
    batches = list(browser_by_cls.values())
    if other:
        quick_workers = max(1, min(cores, len(other)))
        batches += [other[i::quick_workers] for i in range(quick_workers)]
    batches = [b for b in batches if b]

    if len(batches) == 1:
        done = [run(batches[0])]
    else:
        with ProcessPoolExecutor(min(cores, len(batches))) as pool:
            done = list(pool.map(run, batches))
    slowest = sorted((spent, name) for _, _, times, _ in done for name, spent in times)[:-6:-1]
    failed = [said for *_, said in done if said]
    if failed:
        print("\n".join(failed), file=sys.stderr)
    label = "+".join(tiers)
    print(f"Ran {sum(ran for ran, *_ in done)} tests [{label}] on {min(cores, len(batches))} cores in "
          f"{time.monotonic() - began:.1f} s, {sum(skipped for _, skipped, *_ in done)} skipped: "
          f"{'FAILED' if failed else 'OK'}")
    if slowest:
        print("Slowest:", ", ".join(f"{name.split(' ')[0]} {spent:.1f} s" for spent, name in slowest))
    sys.exit(bool(failed))


if __name__ == "__main__":
    main(sys.argv[1:])
