"""Parallel test runner: Python unit tests by default (~1-2s); add --stress, --browser, --rust, or --all (CI).

Examples:
  python tests/fast.py                  # fast Python unit tests only (tests/unit/)
  python tests/fast.py --all            # full suite: unit + stress + browser + rust
  python tests/fast.py --stress         # unit + stress + rust
  python tests/fast.py --rust           # unit + rust
  python tests/fast.py --only rust      # only Rust unit + multithreaded stress tests
  python tests/fast.py --only browser   # only Playwright browser tests
  python tests/fast.py gauge pet        # substring filter (unit first; falls back to all Python tiers)
"""

import contextlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from io import StringIO
from pathlib import Path

TESTS = Path(__file__).resolve().parent
REPO_ROOT = TESTS.parent
PY_TIERS = ("unit", "stress", "browser")
TIERS = (*PY_TIERS, "rust")
RUST_MANIFEST = REPO_ROOT / "rust" / "Cargo.toml"
_RUST_PASSED_RE = re.compile(r"test result: ok\. (\d+) passed;")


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


def run_rust(words=()):
    """Run the zero-dependency Rust unit + multithreaded stress crate via `cargo test --release`."""
    cargo = shutil.which("cargo")
    if not cargo:
        return 0, 0.0, "cargo not found on PATH; install Rust or omit --rust/--stress/--all."
    t0 = time.monotonic()
    cmd = [cargo, "test", "--release", "--manifest-path", str(RUST_MANIFEST)]
    if words:
        cmd.append("--")
        # Cargo's test filter is case-sensitive, while all Rust test identifiers are snake_case.
        cmd.extend(word.lower() for word in words)
    proc = subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True, encoding="utf-8", errors="replace")
    spent = time.monotonic() - t0
    passed = sum(int(m) for m in _RUST_PASSED_RE.findall(proc.stdout))
    if proc.returncode != 0:
        detail = "\n".join(part for part in (proc.stdout.strip(), proc.stderr.strip()) if part)
        return passed, spent, f"Rust test suite failed (exit {proc.returncode}):\n{detail}"
    return passed, spent, ""


def discover_tiers(tiers):
    loader, names, errors = unittest.TestLoader(), [], []
    for tier in tiers:
        if tier not in PY_TIERS:
            continue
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
            for t in ("stress", "rust"):
                if t not in tiers:
                    tiers.append(t)
        elif arg == "--rust":
            if "rust" not in tiers:
                tiers.append("rust")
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


_WASM_TEST_MARKERS = (
    ".browser.",
    "test_build_site_bundle_isolation_and_offline_manifest",
    "test_wasm_engine_matches_python_preview_parity",
)


def _needs_wasm_prebuild(test_names):
    return any(marker in name for name in test_names for marker in _WASM_TEST_MARKERS)


def _build_browser_site(stack):
    """Build `_site` once for all Playwright workers so each Chromium worker skips redundant disk copies."""
    for p in (str(REPO_ROOT), str(TESTS)):
        if p not in sys.path:
            sys.path.insert(0, p)
    from tests.browser.harness import prepare_site

    site_dir = stack.enter_context(tempfile.TemporaryDirectory())
    prepare_site(site_dir)
    old = os.environ.get("WIKIEPEIDIA_TEST_SITE")
    os.environ["WIKIEPEIDIA_TEST_SITE"] = site_dir
    stack.callback(
        lambda: os.environ.pop("WIKIEPEIDIA_TEST_SITE", None)
        if old is None
        else os.environ.__setitem__("WIKIEPEIDIA_TEST_SITE", old)
    )


def main(argv):
    began = time.monotonic()
    tiers, words, explicit = parse_args(argv)
    explicit = explicit or any(a in ("--all", "--stress", "--browser", "--rust") for a in argv)
    want_rust = "rust" in tiers
    py_tiers = [t for t in tiers if t in PY_TIERS]

    filtered = []
    if py_tiers:
        names, errors = discover_tiers(py_tiers)
        if errors:
            sys.exit("\n".join(errors))
        filtered = [n for n in names if not words or any(w.lower() in n.lower() for w in words)]
        if words and not filtered and not explicit:
            all_names, all_errors = discover_tiers(PY_TIERS)
            if all_errors:
                sys.exit("\n".join(all_errors))
            filtered = [n for n in all_names if any(w.lower() in n.lower() for w in words)]
            py_tiers = list(PY_TIERS)
            tiers = list(PY_TIERS)

    py_ran, py_skipped, slowest, failed, worker_count = 0, 0, [], [], 0
    rust_ran, rust_spent, rust_err = 0, 0.0, ""

    with contextlib.ExitStack() as stack:
        rust_future = None
        if want_rust:
            rust_pool = stack.enter_context(ThreadPoolExecutor(max_workers=1))
            rust_future = rust_pool.submit(run_rust, words)

        if filtered:
            # Ensure native single-source Rust binary is built once before parallel Python workers start.
            for p in (str(REPO_ROOT), str(TESTS)):
                if p not in sys.path:
                    sys.path.insert(0, p)
            import tests.helpers  # noqa: F401
            from metrics import _rust
            os.environ["WIKIEPEIDIA_RUST_BIN"] = str(_rust.ensure_binary())

            browser_tests = [name for name in filtered if ".browser." in name]
            other = [name for name in filtered if ".browser." not in name]
            if browser_tests:
                _build_browser_site(stack)
            elif _needs_wasm_prebuild(other):
                # Compile WASM once before parallel Python workers invoke build_site.build().
                from tools import build_site
                build_site.ensure_wasm()

            # Fan out each browser test across parallel workers (heaviest first).
            browser_tests.sort(key=lambda n: ("lookup_" not in n and "owner_board" not in n and "dynamic_rank" not in n, n))
            cores = min(os.cpu_count() or 1, max(1, len(browser_tests) + len(other)))
            batches = [[name] for name in browser_tests]
            if other:
                quick_workers = max(1, min(cores, len(other)))
                batches += [other[i::quick_workers] for i in range(quick_workers)]
            batches = [b for b in batches if b]
            worker_count = min(cores, len(batches))

            if len(batches) == 1 and rust_future is None:
                done = [run(batches[0])]
            else:
                with ProcessPoolExecutor(worker_count) as pool:
                    done = list(pool.map(run, batches))
            py_ran = sum(ran for ran, *_ in done)
            py_skipped = sum(skipped for _, skipped, *_ in done)
            slowest = sorted((spent, name) for _, _, times, _ in done for name, spent in times)[:-6:-1]
            failed = [said for *_, said in done if said]

        if rust_future is not None:
            rust_ran, rust_spent, rust_err = rust_future.result()

    if rust_err:
        failed.insert(0, rust_err)
    if not py_ran and not rust_ran and not failed:
        sys.exit("No test matched.")
    if failed:
        print("\n".join(failed), file=sys.stderr)

    label = "+".join(tiers)
    counts = f"{py_ran} Python + {rust_ran} Rust" if (py_tiers and want_rust) else (
        f"{rust_ran} Rust" if want_rust else f"{py_ran}"
    )
    cores_note = f" on {worker_count} cores" if worker_count else ""
    rust_note = f" (rust {rust_spent:.1f} s)" if want_rust else ""
    print(f"Ran {counts} tests [{label}]{cores_note} in {time.monotonic() - began:.1f} s{rust_note}, "
          f"{py_skipped} skipped: {'FAILED' if failed else 'OK'}")
    if slowest:
        print("Slowest:", ", ".join(f"{name.split(' ')[0]} {spent:.1f} s" for spent, name in slowest))
    sys.exit(bool(failed))


if __name__ == "__main__":
    main(sys.argv[1:])
