"""The whole suite on every core: python tests/fast.py, or only the tests with a word in their name: python tests/fast.py gauge pet"""

import os
import sys
import tempfile
import time
import unittest
from concurrent.futures import ProcessPoolExecutor
from io import StringIO
from pathlib import Path

TESTS = Path(__file__).resolve().parent


def flat(suite):
    return [test for part in suite for test in flat(part)] if isinstance(suite, unittest.TestSuite) else [suite]


def run(names):
    sys.path.insert(0, str(TESTS))
    said = StringIO()
    with tempfile.TemporaryDirectory() as folder:  # some tests draw into images/, so each process needs its own
        os.chdir(folder)
        os.mkdir("images")
        result = unittest.TextTestRunner(said, buffer=True).run(unittest.defaultTestLoader.loadTestsFromNames(names))
        os.chdir(TESTS)
    return result.testsRun, len(result.skipped), result.collectedDurations, "" if result.wasSuccessful() else said.getvalue()


def main(words):
    began, loader = time.monotonic(), unittest.TestLoader()
    names = sorted(test.id() for test in flat(loader.discover(str(TESTS))))
    if loader.errors:
        sys.exit("\n".join(loader.errors))
    names = [name for name in names if not words or any(word.lower() in name.lower() for word in words)]
    if not names:
        sys.exit("No test has that in its name")
    # The page tests take most of the time, so they go first, a few at a time; the rest fill the cores as they come free
    page, quick = ([name for name in names if ("TestPage" in name) == wanted] for wanted in (True, False))
    cores = min(os.cpu_count() or 1, len(names))
    batches = [page[i::len(page) // 3 + 1] for i in range(len(page) // 3 + 1)] + [quick[i::cores] for i in range(cores)]
    with ProcessPoolExecutor(cores) as pool:
        done = list(pool.map(run, filter(None, batches)))
    slowest = sorted((spent, name) for _, _, times, _ in done for name, spent in times)[:-6:-1]
    failed = [said for *_, said in done if said]
    print("\n".join(failed), file=sys.stderr)
    print(f"Ran {sum(ran for ran, *_ in done)} tests on {cores} cores in {time.monotonic() - began:.0f} s, "
          f"{sum(skipped for _, skipped, *_ in done)} skipped: {'FAILED' if failed else 'OK'}")
    print("Slowest:", ", ".join(f"{name.split(' ')[0]} {spent:.0f} s" for spent, name in slowest))
    sys.exit(bool(failed))


if __name__ == "__main__":
    main(sys.argv[1:])
