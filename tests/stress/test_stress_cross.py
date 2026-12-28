"""Cross-feature stress tests: pet <-> README rank card, infinite_number, schedule_gate and the workflows.

Tests named test_bug_* fail on purpose: each pins a real bug found while stress-testing.
"""

import contextlib
import importlib.util
import io
import os
import random
import re
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import fnmatch
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = REPO_ROOT / ".github" / "scripts"
WORKFLOWS_DIR = REPO_ROOT / ".github" / "workflows"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import metrics as pa  # noqa: E402
from metrics import infinite_number as inf  # noqa: E402
import pet  # noqa: E402
from tools import schedule_gate as sg  # noqa: E402

GRADES = [grade for _, grade in pa.RANK_LEVELS]  # best (S) first
EXTREMES = [0, 1, 2, 49, 50, 999, 1000, 10**4, 10**6, 10**12, 10**30, 10**300, 2**3000, 2**3001]


def _quiet(fn, *args, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*args, **kwargs)


def _proc(returncode=0, stdout=""):
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr="")


def _load_workflow(path):
    data = yaml.safe_load(path.read_text(encoding="utf8"))
    if True in data and "on" not in data:
        data["on"] = data.pop(True)
    return data


def _gate(workflow):
    """(branch, min_age_seconds) passed to schedule_gate.py in a workflow."""
    for job in workflow["jobs"].values():
        for step in job.get("steps") or []:
            found = re.search(r"schedule_gate\.py\s+(\S+)\s+(\d+)", step.get("run") or "")
            if found:
                return found[1], int(found[2])
    return None


def _cron_period(cron):
    """Seconds between runs of a '<minute> <hour> * * *' cron ('*', '*/n', or evenly-spaced comma hours)."""
    minute, hour, *rest = cron.split()
    assert minute.isdigit() and rest == ["*", "*", "*"], cron
    if hour == "*":
        return 3600
    if hour.startswith("*/"):
        return 3600 * int(hour.removeprefix("*/"))
    hours = sorted(int(h) for h in hour.split(","))
    gaps = [(hours[(i + 1) % len(hours)] - hours[i]) % 24 or 24 for i in range(len(hours))]
    return 3600 * max(gaps)


class TestPetMatchesRankCard(unittest.TestCase):
    def test_pet_stats_grade_and_score_match_the_rank_card(self):
        rng = random.Random(2024)
        for trial in range(300):
            counts = [rng.choice(EXTREMES[:12]) if rng.random() < .5 else rng.randint(0, 10**rng.randint(0, 7))
                      for _ in range(6)]
            commits, prs, issues, reviews, stars, followers = counts
            user = {"createdAt": "2018-09-09T00:00:00Z", "followers": {"totalCount": followers},
                    "pullRequests": {"totalCount": prs}, "issues": {"totalCount": issues},
                    "contributionsCollection": {"totalPullRequestReviewContributions": reviews}}
            repos = [[{"stargazers_count": stars, "private": False}, {"stargazers_count": 10**9, "private": True}]]
            with patch.object(pa.github, "graphql_user", return_value=user), \
                 patch.object(pa.github, "commit_count", return_value=commits), \
                 patch.object(pa.github, "gh", return_value=repos):
                _, card_grade, card_counts = pa.profile_rank("someone")
                grade, score, pet_counts, how = pet.fetch_stats("someone")
            with self.subTest(trial=trial, counts=counts):
                self.assertEqual(how, "full")
                self.assertEqual(pet_counts, list(card_counts))
                self.assertEqual(grade, card_grade)
                self.assertEqual(score, pa.rank_score(*card_counts))  # the top% the card's dial is drawn from

    def test_stress_one_more_of_any_stat_never_lowers_grade_score_or_multiplier(self):
        rng = random.Random(99)
        for trial in range(4000):
            counts = [rng.choice(EXTREMES) if rng.random() < .6 else rng.randint(0, 10**rng.randint(0, 9))
                      for _ in range(6)]
            bumped = list(counts)
            stat = rng.randrange(6)
            bumped[stat] += rng.choice([1, 1, 1, 10, 10**6])
            before, after = pa.rank_score(*counts), pa.rank_score(*bumped)
            with self.subTest(trial=trial, counts=counts, stat=stat):
                self.assertLessEqual(after, before)  # lower is better
                self.assertLessEqual(GRADES.index(pa.readme_rank(*bumped)), GRADES.index(pa.readme_rank(*counts)))
                self.assertGreaterEqual(pet.multiplier(after, bumped), pet.multiplier(before, counts))
                self.assertGreaterEqual(pet.rank_multiplier(after), pet.rank_multiplier(before))
                self.assertGreaterEqual(pet.stats_multiplier(bumped), pet.stats_multiplier(counts))

    def test_stats_multiplier_adds_about_one_per_tenfold_even_past_decimal_range(self):
        # Docstring: "+1 for every 10x more". Exact below 2^3000 units, within log10(2) on the bit-length shortcut.
        for exponent in (3, 6, 12, 30, 100, 300, 899, 900, 1000, 10**4, 10**5):
            low, high = pet.stats_multiplier((10**exponent,) + (0,) * 5), pet.stats_multiplier((10**(exponent + 1),) + (0,) * 5)
            with self.subTest(exponent=exponent):
                self.assertGreater(high, low)
                self.assertAlmostEqual(float(high - low), 1.0, delta=0.31)
                self.assertAlmostEqual(float(low), exponent, delta=0.31)
        # The shortcut kicks in at 2^3000 units and never steps backwards there
        edge = [pet.stats_multiplier((units, 0, 0, 0, 0, 0)) for units in (2**3000 - 1, 2**3000, 2**3000 + 1, 2**3001)]
        self.assertEqual(edge, sorted(edge))

    def test_owner_tile_shows_the_multiplier_main_grew_xp_with(self):
        rng = random.Random(5)
        for trial in range(25):
            counts = [rng.choice(EXTREMES[:11]) for _ in range(6)]
            graded = pa.readme_rank(*counts), pa.rank_score(*counts), counts, "full"
            used = []
            real = pet.multiplier

            def spy(score, seen=()):
                used.append(real(score, seen))
                return used[-1]

            with tempfile.TemporaryDirectory() as tmp, contextlib.chdir(tmp), \
                 patch.object(pet.cli, "subprocess", SimpleNamespace(run=lambda *a, **k: _proc(1, b""))), \
                 patch.object(pet.rules, "multiplier", spy), patch.dict(os.environ, {"GITHUB_REPOSITORY_OWNER": "owner"}):
                _quiet(pet.main, stats=lambda login, full=True: graded, since=lambda *a: 0)
                svg = Path("images/pet.svg").read_text(encoding="utf8")
            tile = re.search(r'>XP multiplier</text>\s*<text class="value"[^>]*>([^<]+)<', svg)[1]
            with self.subTest(trial=trial, counts=counts):
                self.assertEqual(len(set(used)), 1, "grow and render must use one multiplier")
                expected_tile = pa.core._SVG_NUM.sub(lambda m: m.group(1).translate(pa.core._SWAP_SEP),
                                                pet.times(used[0])).replace("&", "&amp;")
                self.assertEqual(tile, expected_tile)

    # The card's "Top X%" must not round onto the next grade's threshold while the grade hasn't flipped
    # (the progress label already refuses to claim 100% early); the pet's reply shows 12.53% for the same stats.
    def test_bug_card_top_percent_rounds_onto_next_grade_threshold(self):
        counts = [3000, 200, 100, 30, 156, 300]  # one star short of A+
        score = pa.rank_score(*counts)
        self.assertEqual(pa.readme_rank(*counts), "A")
        self.assertTrue(12.5 < score < 12.55, score)
        body = []
        _quiet(pa.rank_panel, body, 0, "A", counts)
        shown = re.search(r"Top ([\d.]+)%", " ".join(body))[1]
        self.assertGreater(float(shown), 12.5, f"card shows 'Top {shown}%  ·  A+ at 12.5%' while still A")


def _parse(text):
    """A formatted number back to a Decimal (names up to 10^30000), or None."""
    if re.fullmatch(r"-?[\d,]+", text):
        return Decimal(text.replace(",", ""))
    found = re.fullmatch(r"(-?[\d.]+) (\w+)", text)
    exponent = _NAME_EXPONENT.get(found[2]) if found else None
    return None if exponent is None else Decimal(found[1]).scaleb(exponent)


_NAME_EXPONENT = {inf.get_full_name_from_exponent(e): e for e in range(3, 30_003, 3)}


class TestInfiniteNumberStress(unittest.TestCase):
    def test_tier1_names_are_unique_and_roblox_spelled(self):
        names = [inf.get_tier1_name(i) for i in range(1, 1001)]
        self.assertEqual(len(set(names)), 1000)
        self.assertEqual(names[0], "Thousand")
        self.assertTrue(all(name.endswith("illion") for name in names[1:]))
        for must in ("Sexdecillion", "Novemdecillion", "Tresvigintillion", "Trescentillion", "Trecentillion"):
            self.assertIn(must, names)
        for never in ("Sedecillion", "Novendecillion"):
            self.assertNotIn(never, names)
        # Tier 2+: SI prefixes, never Conway -nilli- chaining; every sampled exponent gets its own name
        rng = random.Random(11)
        exponents = {rng.randrange(1001, inf.MAX_NAMED_EXPONENT // 3) * 3 for _ in range(20000)} | {3003, 3_000_003}
        tier2 = {inf.get_full_name_from_exponent(e) for e in exponents}
        self.assertEqual(len(tier2), len(exponents))
        self.assertFalse([n for n in tier2 if re.search(r"(?i)(milli|micro|nano|pico|femto)nilli|millinillion", n)])

    def test_sexdeci_and_novemdeci_at_every_hundred_and_every_tier(self):
        # Roblox spelling everywhere 16 or 19 shows up in a name: 10^51 Sexdecillion, 10^351 Sexdecicentillion,
        # and inside Tier-2+ chunks (116 milli = Sexdecicentimillillion); never Conway's Sedeci-/Novendeci-
        for exponent, name in ((51, "Sexdecillion"), (60, "Novemdecillion"), (351, "Sexdecicentillion"),
                               (360, "Novemdecicentillion"), (651, "Sexdeciducentillion"),
                               (2751, "Sexdecinongentillion"), (2760, "Novemdecinongentillion"),
                               (3 * (116_000 + 1), "Sexdecicentimillillion"),
                               (3 * (919_000 + 1), "Novemdecinongentimillillion"),
                               (3 * (16 * 10**6 + 1), "Sexdecimicrillion")):
            with self.subTest(exponent=exponent):
                self.assertEqual(inf.get_full_name_from_exponent(exponent), name)
        roots = [inf.get_tier1_root(n) for n in range(10, 1000)]
        self.assertEqual(len(set(roots)), 990)
        for n, root in zip(range(10, 1000), roots):
            if n // 10 % 10 == 1 and n % 10 in (6, 9):
                self.assertTrue(root.startswith(("sexdeci", "novemdeci")), (n, root))
        rng = random.Random(16)
        exponents = [3 * (sum(rng.choice((16, 19, 116, 319, 916, 0, 1)) * 1000**t for t in range(6)) + 1) for _ in range(5000)]
        names = {inf.get_full_name_from_exponent(e) for e in exponents if e <= inf.MAX_NAMED_EXPONENT}
        names |= {inf.get_tier1_name(i) for i in range(1, 1001)}
        self.assertFalse([n for n in names if re.search(r"(?i)sedeci|novendeci", n)])
        self.assertIn("Sexdecillion", names)

    def test_idle_game_spelling_like_cookie_clicker_adcap_cash_inc_and_egg_inc(self):
        # Names straight from the games (Cash Inc and Egg Inc screenshots, Cookie Clicker, AdCap) plus every slot
        # where Conway's liaisons used to differ: one prefix per unit, Tres- only before viginti and a bare centi
        for exponent, name in ((69, "Duovigintillion"), (135, "Quattuorquadragintillion"), (249, "Duooctogintillion"),
                               (267, "Octooctogintillion"), (282, "Trenonagintillion"), (285, "Quattuornonagintillion"),
                               (303, "Centillion"), (72, "Tresvigintillion"), (81, "Sexvigintillion"),
                               (84, "Septenvigintillion"), (102, "Tretrigintillion"), (111, "Sextrigintillion"),
                               (120, "Novemtrigintillion"), (132, "Trequadragintillion"), (201, "Sexsexagintillion"),
                               (264, "Septenoctogintillion"), (291, "Sexnonagintillion"), (294, "Septennonagintillion"),
                               (300, "Novemnonagintillion"), (312, "Trescentillion"), (330, "Novemcentillion"),
                               (621, "Sexducentillion"), (903, "Trecentillion"), (912, "Tretrecentillion"),
                               (3000, "Novemnonagintanongentillion"), (3 * (26_000 + 1), "Sexvigintimillillion"),
                               # Tres- before viginti keeps its spelling at every hundred and tier, like Sexdeci-
                               (372, "Tresviginticentillion"), (402, "Tretrigintacentillion"),
                               (3 * (23_000 + 1), "Tresvigintimillillion")):
            with self.subTest(exponent=exponent):
                self.assertEqual(inf.get_full_name_from_exponent(exponent), name)
        units = ("", "un", "duo", "tre", "quattuor", "quin", "sex", "septen", "octo", "novem")
        for n in range(10, 1000):
            self.assertTrue(inf.get_tier1_root(n).startswith(units[n % 10]), n)
        rng = random.Random(26)
        names = {inf.get_tier1_name(i) for i in range(1, 1001)}
        names |= {inf.get_full_name_from_exponent(rng.randrange(1001, inf.MAX_NAMED_EXPONENT // 3) * 3) for _ in range(5000)}
        self.assertFalse([n for n in names if re.search(r"(?i)ses(?!centi)|septem|noven|sedeci|se(?:nonag|ducent|nongent)|septenon|tres(?!vigint|cent|exagint|eptuagint|eptingent|escent)", n)])

    def test_stress_monotonic_and_accurate_across_every_group_boundary(self):
        rng = random.Random(3)
        values = {10**k + d for k in range(1, 3012) for d in (-1, 0, 1)}
        values |= {10**k - 5 * 10**(k - 4) + d for k in range(4, 3012) for d in (-1, 0)}  # the half-up tie at 999.95
        values |= {rng.randint(1, 10**rng.randint(1, 3010)) for _ in range(3000)}
        for threshold in (0, 1_000_000):
            previous = None
            for value in sorted(values):
                text = inf.format_readable(value, threshold=threshold)
                shown = _parse(text)
                with self.subTest(value=value if value < 10**40 else f"~10^{len(str(value)) - 1}", text=text):
                    self.assertIsNotNone(shown)
                    mantissa = re.match(r"[\d.]+(?= )", text)
                    if mantissa:
                        self.assertTrue(1 <= Decimal(mantissa[0]) < 1000)  # never "1000 Million"
                        group = Decimal(10) ** _NAME_EXPONENT[text.split()[1]]
                        self.assertLessEqual(abs(shown - value), group / 20)  # one decimal, half-up
                    if previous is not None:
                        self.assertGreaterEqual(shown, previous)
                previous = shown

    def test_int_decimal_float_and_negative_inputs_agree(self):
        rng = random.Random(8)
        for _ in range(3000):
            value = rng.randint(1, 10**rng.randint(1, 400))
            for threshold in (0, 10**6):
                text = inf.format_readable(value, threshold=threshold)
                self.assertEqual(inf.format_readable(Decimal(value), threshold=threshold), text)
                self.assertEqual(inf.format_readable(-value, threshold=threshold), "-" + text)
            real = rng.uniform(1, 10) * 10.0 ** rng.randint(-3, 300)
            self.assertEqual(inf.format_readable(real, threshold=0), inf.format_readable(Decimal(repr(real)), threshold=0))

    def test_rollovers_at_tier_and_threshold_edges(self):
        fmt = inf.format_readable
        self.assertEqual(fmt(999_999.5, threshold=0), "1 Million")
        self.assertEqual(fmt(Decimal("999999.5"), threshold=0), "1 Million")
        self.assertEqual(fmt(999_949, threshold=0), "999.9 Thousand")
        self.assertEqual(fmt(999_950, threshold=0), "1 Million")
        self.assertEqual(fmt(10**3000, threshold=0), "1 Novemnonagintanongentillion")
        self.assertEqual(fmt(10**3003 - 1, threshold=0), "1 Millillion")
        self.assertEqual(fmt(-(10**3003)), "-1 Millillion")
        self.assertEqual(fmt(10**3003 * 999), "999 Millillion")
        for zero in (0, 0.0, -0.0, Decimal("-0"), Decimal("0E+5000"), Decimal("1e-50")):
            self.assertEqual(fmt(zero, threshold=0), "0")
        self.assertEqual(fmt(10**1_000_000, threshold=0), "10 " + inf.get_full_name_from_exponent(999_999))


class TestScheduleGateEdges(unittest.TestCase):
    def gate(self, last_ts, now, min_age=3000, event="schedule"):
        run_fn = lambda cmd, **kw: _proc(0, f"{last_ts}\n") if "log" in cmd else _proc(0)  # noqa: E731
        return _quiet(sg.should_run_workflow, "ai-quote-output", min_age, event_name=event, now=now, run_fn=run_fn)

    def test_age_boundaries(self):
        self.assertFalse(self.gate(1_000_000, 1_000_000 + 2999))
        self.assertFalse(self.gate(1_000_000, 1_000_000 + 2999.9))  # partial seconds don't count yet
        self.assertTrue(self.gate(1_000_000, 1_000_000 + 3000))
        self.assertTrue(self.gate(0, 10**10))
        self.assertTrue(self.gate(1_000_000, 1_000_000, min_age=0))

    def test_small_clock_skew_reads_as_fresh(self):
        # A branch commit a few minutes "in the future" (runner clock skew) was just made: skip the backup
        self.assertFalse(self.gate(1_000_300, 1_000_000))

    def test_only_schedule_events_consult_git(self):
        def explode(*args, **kwargs):
            raise AssertionError("git must not run for non-schedule events")

        for event in ("workflow_dispatch", "push", "issues", "", "Schedule"):
            self.assertTrue(sg.should_run_workflow("pet-output", 18000, event_name=event, run_fn=explode))
        with patch.dict(os.environ, {"GITHUB_EVENT_NAME": "issues"}):
            self.assertTrue(sg.should_run_workflow("pet-output", 18000, run_fn=explode))

    def test_unreadable_git_answers_fall_back_to_running(self):
        for stdout in ("", "  \n", "12.5\n", "abc", "1700000000 1700000001\n"):
            with self.subTest(stdout=stdout):
                run_fn = lambda cmd, **kw: _proc(0, stdout) if "log" in cmd else _proc(0)  # noqa: E731
                self.assertTrue(sg.should_run_workflow("output", 36000, event_name="schedule", now=1_700_000_100,
                                                       run_fn=run_fn))


class TestWorkflowsCross(unittest.TestCase):
    WORKFLOWS = {path.name: _load_workflow(path) for path in sorted(WORKFLOWS_DIR.glob("*.yml"))}

    def test_gate_guards_the_published_branch_and_never_blocks_its_own_backup(self):
        for name, wf in self.WORKFLOWS.items():
            if "schedule" not in wf["on"]:
                continue
            gate = _gate(wf)
            targets = {(step.get("with") or {}).get("target_branch") for job in wf["jobs"].values()
                       for step in job.get("steps") or []} - {None}
            if not targets:  # publishes nothing (the image check), so a backup run has nothing to skip
                continue
            with self.subTest(workflow=name):
                self.assertIsNotNone(gate)
                branch, min_age = gate
                self.assertEqual(targets, {branch})
                for entry in wf["on"].get("schedule") or []:
                    # A threshold at or past the cron period would let the last backup run skip the next one forever
                    self.assertLess(min_age, _cron_period(entry["cron"]))

    def test_scripts_read_state_from_the_branch_their_workflow_publishes(self):
        for script, workflow in (("pet/cli.py", "pet.yml"), ("quote/ai_quote.py", "ai-quote.yml")):
            ref = re.search(r'OUTPUT_REF = "refs/remotes/origin/([^"]+)"', (SCRIPTS_DIR / script).read_text(encoding="utf8"))[1]
            raw = (WORKFLOWS_DIR / workflow).read_text(encoding="utf8")
            with self.subTest(script=script):
                self.assertEqual(_gate(self.WORKFLOWS[workflow])[0], ref)
                self.assertIn(f"refs/heads/{ref}:refs/remotes/origin/{ref}", raw)

    # Every workflow pushes to an output branch, so overlapping runs (cron-job.org dispatch + GitHub schedule)
    # must queue behind a concurrency group instead of racing to publish
    def test_bug_every_workflow_has_a_concurrency_group(self):
        missing = [name for name, wf in self.WORKFLOWS.items() if not wf.get("concurrency")]
        self.assertEqual(missing, [])

    # A push that changes any script a workflow's renderer imports (directly or transitively) must re-render it.
    def test_bug_push_paths_cover_every_imported_local_script(self):
        pkgs = {p.name for p in SCRIPTS_DIR.iterdir() if p.is_dir() and (p / "__init__.py").exists()}

        def covered(rel_path, patterns):
            for pat in patterns:
                if pat == rel_path or fnmatch.fnmatch(rel_path, pat):
                    return True
                if pat.endswith("/**") and rel_path.startswith(pat[:-2]):
                    return True
            return False

        def walk_imports(rel_py, seen):
            if rel_py in seen:
                return seen
            seen.add(rel_py)
            text = (REPO_ROOT / rel_py).read_text(encoding="utf8")
            for pkg in re.findall(r"^(?:import|from)\s+(\w+)", text, re.M):
                if pkg in pkgs:
                    for sub in (SCRIPTS_DIR / pkg).glob("*.py"):
                        walk_imports(f".github/scripts/{pkg}/{sub.name}", seen)
            return seen

        for name, wf in self.WORKFLOWS.items():
            if "push" not in wf["on"]:
                continue
            patterns = list((wf["on"].get("push") or {}).get("paths") or [])
            scripts = {s for job in wf["jobs"].values() for step in job.get("steps") or []
                       for s in re.findall(r"python3?\s+(\.github/scripts/\S+\.py)", step.get("run") or "")
                       if not s.endswith("schedule_gate.py")}
            needed = set()
            for script in scripts:
                needed |= walk_imports(script, set())
            missing = sorted(rel for rel in needed if not covered(rel, patterns))
            with self.subTest(workflow=name):
                self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()
