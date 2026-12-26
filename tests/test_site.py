"""The rank preview page: its Python glue on its own, then the built page in a real browser (Playwright).

The browser tests never touch GitHub: its API, the contribution service and the pet's state are all faked.
Only Pyodide comes from its CDN. They are skipped where Playwright isn't installed, except in CI."""

import contextlib
import functools
import html
import http.server
import io
import json
import os
import random
import re
import sys
import tempfile
import threading
import time
import unittest
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.parse import unquote, urlparse

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO_ROOT / ".github" / "scripts"), str(REPO_ROOT / "site")]

import build_site  # noqa: E402
import pet  # noqa: E402
import preview  # noqa: E402
import profile_activity as pa  # noqa: E402

try:
    from playwright.sync_api import Error as PlaywrightError, expect, sync_playwright
    expect.set_options(timeout=20_000)  # every core is busy while the suite runs
except ImportError:
    sync_playwright = None

COUNTS = [2560, 40, 20, 65, 12, 30]
TODAY = date(2026, 12, 15)
PET_NOW = pet.stamp_time(f"{TODAY}T12:00:00Z")
DAYS = [[str(TODAY - timedelta(n)), n % 7] for n in range(400)]


STREAK_LINES = ["First commit loading...", "Day 1 again. {n} to go", *pa.MILESTONES.values(), *pa.LAST_DAYS.values(),
                *(line for table in (pa.RECORD_RUN, pa.CHASE, pa.QUIET) for _, line in table)]


def asked(**changes):
    return {"login": "octocat", "created_at": "2024-01-25T18:44:36Z", "today": str(TODAY), "counts": COUNTS, "days": DAYS,
            "commits_refused": False, "commits_partial": False, "others_partial": False, "hidden": False, "stars_partial": False, "pet": None} | changes


# What the command for more stats prints
MORE = ('{"active":[177,368],"best":[325,"2026-08-27"],"capped":false,"commits":[2131,231],"hidden":0,"issues":[24,0],"login":"octocat",'
        '"merged":[45,51],"pulls":[49,4],"repos":[55,1],"reviews":[60,2]}')


class TestPreview(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(folder.name)

    def preview(self, **changes):
        with contextlib.redirect_stdout(io.StringIO()):
            return json.loads(preview.preview(json.dumps(asked(**changes))))

    def test_names_to_climb_through_end_at_the_real_one(self):
        ladder = preview.ladders("+1.3 Centillion XP, 7 Novemnonagintanongentillion, 999 Femtillion, 2 Unmicrillion")
        self.assertNotIn("Unmicrillion", ladder)  # not on the way: it just stands still
        self.assertEqual(ladder["Centillion"][:4] + ladder["Centillion"][-1:], ["Million", "Billion", "Trillion", "Quadrillion", "Centillion"])
        exponents = {preview.infinite_number.get_full_name_from_exponent(e): e for e in (*range(6, 30_000, 3), *(3 * 1000 ** tier + 3 for tier in range(2, 6)))}
        for name, steps in ladder.items():
            self.assertEqual(steps[-1], name)
            self.assertLessEqual(len(steps), 26)
            self.assertEqual([exponents[step] for step in steps], sorted(exponents[step] for step in steps))

    def test_card_is_the_one_the_readme_gets(self):
        result = self.preview()
        history = {date.fromisoformat(day): count for day, count in DAYS}
        with contextlib.redirect_stdout(io.StringIO()):
            pa.render_rank_streak(history, date(2024, 1, 25), TODAY, pa.readme_rank(*COUNTS), tuple(COUNTS))
        self.assertEqual(result["card"], Path("images", "metrics-activity.svg").read_text(encoding="utf8"))
        self.assertEqual(result["rank"], pa.readme_rank(*COUNTS))

    def test_multiplier_and_xp_match_a_real_feed(self):
        score = pa.rank_score(*COUNTS)
        state = json.loads(json.dumps(pet.NEW_PET)) | {"xp": 5000}
        result = self.preview(pet=json.dumps(state))
        self.assertEqual(result["multiplier"], pet.times(pet.multiplier(score, COUNTS)))
        low, high = (int(re.sub(r"\D", "", part)) for part in result["feed"].split(" to "))
        for _ in range(50):
            fed = json.loads(json.dumps(state))
            pet.apply(fed, "octocat", "feed", time.time(), (pa.readme_rank(*COUNTS), score, COUNTS, "full"), crit=False)
            self.assertTrue(low <= fed["xp"] - state["xp"] <= high, (low, fed["xp"] - state["xp"], high))
        # With lucky crits enabled, every real feed lands in [low, high] × one of the crit multipliers (1, 5, 50, 1000)
        crit_mults = (1, *(mult for _, _, mult in pet.CRIT_TIERS))
        for _ in range(50):
            fed = json.loads(json.dumps(state))
            pet.apply(fed, "octocat", "feed", time.time(), (pa.readme_rank(*COUNTS), score, COUNTS, "full"))
            gained = fed["xp"] - state["xp"]
            self.assertTrue(any(low * m <= gained <= high * m for m in crit_mults), (low, gained, high))

    def test_pet_picture_shows_the_visitor(self):
        picture = self.preview()["pet"]
        ET.fromstring(picture)
        self.assertIn("octocat", picture)

    def test_days_that_have_not_happened_do_not_count(self):
        ahead = [[str(TODAY + timedelta(n)), 0] for n in range(1, 17)]
        self.assertEqual(self.preview(days=DAYS + ahead)["card"], self.preview()["card"])

    def test_nonsense_commit_count_is_capped_at_lifetime_contributions(self):
        result = self.preview(counts=[484_000_000, *COUNTS[1:]], commits_partial=True)
        self.assertEqual(result["counts"][0], f"{sum(count for _, count in DAYS):,}")
        self.assertIn("estimate", result["notes"][0])

    def test_missing_calendar_gives_a_card_without_a_false_streak(self):
        result = self.preview(days=None)
        self.assertIn("Didn&#x27;t load. Try again", result["card"])
        self.assertNotIn(" days", result["card"])
        self.assertEqual(result["rank"], pa.readme_rank(*COUNTS))
        self.assertTrue(any("daily contribution" in note for note in result["notes"]))

    def test_a_missing_count_means_no_rank_and_no_xp(self):
        for gone in range(6):
            with self.subTest(gone=gone):
                result = self.preview(counts=[None if i == gone else count for i, count in enumerate(COUNTS)])
                self.assertLessEqual(set(result), {"login", "card", "pet", "notes", "ladders", "giants", "counts",
                                                        "rank_part", "stats_part", "level_bonus", "multiplier", "total_multiplier",
                                                        "decay", "streak", "lines_bonus", "badges_bonus", "feed", "play", "code"})  # no rank, no tier
                real = self.preview()
                for part in ("rank_part", "stats_part", "multiplier", "total_multiplier"):  # an estimate that's never too high
                    estimate = re.fullmatch(r"at least ×([\d.,]+)", result[part])[1]
                    self.assertLessEqual(float(estimate.replace(",", "")), float(real[part][1:].replace(",", "")), part)
                    self.assertGreaterEqual(float(estimate.replace(",", "")), 1)
                names = {"": 1, "Million": 10**6, "Billion": 10**9, "Trillion": 10**12}
                for part in ("feed", "play", "code"):
                    self.assertTrue(result[part].startswith("at least +"), (part, result[part]))
                    self.assertNotIn("Up to", result[part])
                    least, most = ([float(n.replace(",", "")) * names[name] for n, name in re.findall(r"\+([\d.,]+) ?(\w*illion)?", text)]
                                   for text in (result[part], real[part]))
                    self.assertTrue(all(a <= b for a, b in zip(least, most)), (least, most))
                self.assertEqual(result["counts"], [None if i == gone else f"{count:,}" for i, count in enumerate(COUNTS)])
                self.assertIn("Rank unknown", result["card"])
                self.assertNotIn("octocat", result["pet"])  # nobody fed it
                self.assertEqual([note for note in result["notes"] if "rank" in note or "least" in note], [
                    "GitHub didn't answer for the counts shown as –, so the rank can't be calculated. Try again in a minute.",
                    "The XP only counts the known stats, so it's the least you'd give. The pet is shown as it is now, not fed."])

    @patch("preview.time.time", return_value=PET_NOW)
    def test_partial_preview_lower_bounds_never_round_upward(self, _clock):
        today_day = pet.utc_day(PET_NOW)
        # Level 3,450 with 6.79M pet code lines, neutral decay, and zero known counts:
        # exact minimum code roll is ~1,158,914 XP, which must display as 1.1 Million, never rounded up to 1.2 Million.
        high_pet = json.loads(json.dumps(pet.NEW_PET)) | {
            "xp": 10 * 3450 * 3450,
            "decay": 0,
            "active_day": today_day,
            "lines": [4_648_361, 2_138_018],
        }
        result = self.preview(counts=[None] * 6, pet=json.dumps(high_pet))
        known = [0] * 6
        known_mult = pet.multiplier(pa.rank_score(*known), known)
        lv = pet.level(high_pet["xp"])
        exact_code_min = pet.gain(1000 * pet.CODE_ROLL[0], known_mult, lv, 0, high_pet["lines"])
        self.assertGreater(exact_code_min, 1_150_000)
        self.assertLess(exact_code_min, 1_200_000)
        self.assertEqual(result["code"], "at least +1.1 Million XP / 1K lines")

        names = {"": 1, "Million": 10**6, "Billion": 10**9, "Trillion": 10**12}

        def parse_amounts(text):
            return [float(n.replace(",", "")) * names[unit] for n, unit in re.findall(r"\+([\d.,]+) ?(\w*illion)?", text)]

        self.assertLessEqual(parse_amounts(result["code"])[0], exact_code_min)
        for action, rolls in pet.VISIT_ROLL.items():
            displayed = parse_amounts(result[action])
            exact = [pet.gain(base, known_mult, lv, 0, high_pet["lines"]) for base in rolls]
            self.assertEqual(len(displayed), len(exact))
            for shown, real in zip(displayed, exact):
                self.assertLessEqual(shown, real, (action, result[action], exact))

        # Check rounding-cliff boundaries directly (including right below 1 Billion and 1 Trillion)
        for raw, expected in (
            (0, "0"),
            (999_999, "999,999"),
            (1_000_000, "1 Million"),
            (1_157_520, "1.1 Million"),
            (1_199_999, "1.1 Million"),
            (999_999_999, "999.9 Million"),
            (1_999_999_999, "1.9 Billion"),
            (999_999_999_999, "999.9 Billion"),
        ):
            self.assertEqual(preview._floor_xp(raw), expected)

    def test_commits_are_only_worked_out_when_the_rest_is_known(self):
        refused = {"commits_refused": True, "pet": json.dumps(pet.NEW_PET)}
        result = self.preview(counts=[None, *COUNTS[1:]], **refused)
        self.assertTrue(result["rank"])
        self.assertEqual(result["counts"][0], f"{sum(count for _, count in DAYS) - sum(COUNTS[1:4]):,}")
        result = self.preview(counts=[None, 40, None, 65, 12, 30], **refused)  # the missing issues would count as commits
        self.assertEqual(result["counts"], [None, "40", None, "65", "12", "30"])
        self.assertNotIn("worked out", "".join(result["notes"]))

    def test_brand_new_empty_account(self):
        result = self.preview(created_at=f"{TODAY}T00:00:00Z", counts=[0] * 6, days=[[str(TODAY), 0]])
        ET.fromstring(result["card"])
        self.assertEqual(result["rank"], "C")

    @patch("preview.time.time", return_value=PET_NOW)
    def test_owner_preview_shows_raw_roll_only(self, _clock):
        state = json.loads(json.dumps(pet.NEW_PET)) | {"xp": 100_000_000, "owner": "wikiepeidia", "rank": "B+", "score": 45.0,
                                                        "lines": [6_000_000, 2_000_000], "decay": -5, "active_day": pet.utc_day(PET_NOW)}
        result = self.preview(login="wikiepeidia", pet=json.dumps(state))
        self.assertEqual(result["feed"], "+5 to +15 XP")
        self.assertEqual(result["play"], "+1 to +9 XP")
        self.assertEqual(result["code"], "Up to +3,000 XP / 1K lines")
        self.assertTrue(any("Owner visits pay the raw roll only" in note for note in result["notes"]))

    @patch("preview.time.time", return_value=PET_NOW)
    def test_preview_shows_pet_decay_and_reopens_dormant_pet(self, _clock):
        today_day = pet.utc_day(PET_NOW)
        healthy = json.loads(json.dumps(pet.NEW_PET)) | {"xp": 5000, "decay": 0, "active_day": today_day}
        boosted = json.loads(json.dumps(pet.NEW_PET)) | {"xp": 5000, "decay": -7, "streak": 2, "active_day": today_day - 1}
        decayed = json.loads(json.dumps(pet.NEW_PET)) | {"xp": 5000, "decay": 0, "active_day": today_day - 4}
        dormant = json.loads(json.dumps(pet.NEW_PET)) | {"xp": 5000, "decay": 0, "active_day": today_day - 11}
        res_ok = self.preview(pet=json.dumps(healthy))
        res_boost = self.preview(pet=json.dumps(boosted))
        res_dec = self.preview(pet=json.dumps(decayed))
        res_dorm = self.preview(pet=json.dumps(dormant))
        self.assertEqual(res_ok["decay"], "×1.0")
        self.assertEqual(res_boost["decay"], "×1.95")
        self.assertEqual(res_boost["streak"], 2)
        self.assertEqual(res_dec["decay"], "×0.7")
        self.assertEqual(res_dorm["decay"], "×0.0")
        self.assertEqual((res_dorm["feed"], res_dorm["play"], res_dorm["code"]),
                         ("+0 to +0 XP", "+0 to +0 XP", "Up to +0 XP / 1K lines"))
        self.assertTrue(any("Pet Streak" in note for note in res_boost["notes"]))
        self.assertTrue(any("activity decay" in note for note in res_dec["notes"]))
        self.assertTrue(any("idle for 10 days" in note for note in res_dorm["notes"]))
        # The card previews the resulting XP, but its activity rate must explain the quoted payout.
        self.assertIn("×1.95 · 2d Pet Streak", res_boost["pet"])
        self.assertIn("×0.7 · 3 days to ×1.0", res_dec["pet"])
        self.assertIn("×0.0 · Dormant (feed to reopen)", res_dorm["pet"])
        # Unknown rank still shows the exact pet decay rate and code-lines bonus (not "at least")
        lined = json.loads(json.dumps(pet.NEW_PET)) | {"xp": 5000, "decay": 0, "active_day": today_day - 4, "lines": [6_520_490, 2_179_800]}
        res_unknown = self.preview(counts=[None, *COUNTS[1:]], pet=json.dumps(lined))
        self.assertEqual(res_unknown["decay"], "×0.7")
        self.assertEqual(res_unknown["lines_bonus"], "×26.66")
        self.assertIn("×26.66 · Code bonus", res_unknown["pet"])
        self.assertIn("+6,520,490 added", res_unknown["pet"])
        self.assertIn("−2,179,800 removed", res_unknown["pet"])

    @patch("preview.time.time", return_value=PET_NOW)
    def test_preview_meter_matches_board_across_daily_steps(self, _clock):
        for decay in (*range(10, -12, -1), -39, -89, -989, -9_999_989, -10**16, -999 * 10**3004):
            with self.subTest(decay=decay):
                state = dict(pet.NEW_PET, xp=5000, decay=decay, active_day=pet.utc_day(PET_NOW) - 1)
                result = self.preview(pet=json.dumps(state))
                card = ET.fromstring(result["pet"])
                status = next(el for el in card if el.get("class", "").startswith("decay-status "))
                self.assertEqual(status.text.split(" · ")[0], result["decay"])
                self.assertEqual(result["decay"], pet.decay_text(decay))
                self.assertIn("@octocat", result["pet"])


class TestPetFonts(unittest.TestCase):
    def test_emoji_fonts_come_last(self):
        # They have digits of their own, very wide ones, and Linux without Segoe UI or Noto Sans would use those
        fonts = re.search(r"font: 15px ([^;]+);", pet.STYLE)[1]
        self.assertLess(fonts.index("sans-serif"), fonts.index("Emoji"))


class TestBuild(unittest.TestCase):
    def test_fake_github_only_counts_the_api_hostname(self):
        github = FakeGitHub()
        github.calls = [
            "https://api.github.com/users/octocat",
            "https://evil.example/api.github.com/users/octocat",
            "https://api.github.com.evil.example/users/octocat",
        ]
        self.assertEqual(github.github_calls(), ["https://api.github.com/users/octocat"])

    def test_page_loads_the_modules_the_build_ships(self):
        with tempfile.TemporaryDirectory() as folder:
            build_site.build(folder)
            shipped = {path.name for path in Path(folder, "py").iterdir()}
            packed = json.loads(Path(folder, "py", "pet-stages.json").read_text(encoding="utf8"))
            script = Path(folder, "app.js").read_text(encoding="utf8")
            kept = set(json.loads(re.search(r"const FILES = (\[.*?\]);", Path(folder, "sw.js").read_text(encoding="utf8"), re.S)[1].replace(",\n]", "\n]")))
            files = {path.name for path in Path(folder).iterdir() if path.is_file()}
            if (Path(folder) / "leaderboard" / "index.html").is_file():
                files.add("leaderboard/")
            for font in (Path(folder) / "fonts").glob("*.woff2"):
                files.add(f"fonts/{font.name}")
        self.assertEqual(set(json.loads(re.search(r"const MODULES = (\[.*?\])", script)[1])), shipped)
        self.assertTrue(shipped.isdisjoint({"wakatime_archive.py", "wakatime_card.py", "pet_lines.py", "pet_archive.py"}))
        self.assertIn("streak-copy.json", shipped)
        self.assertIn("MIT License", packed["license"])
        self.assertEqual([stage["name"] for stage in packed["stages"]], [name for _, _, name in pet.STAGES])
        for stage in packed["stages"]:  # the page has no images/, so every picture must travel inside
            self.assertTrue(stage.get("icon", "data:").startswith(("data:", "rank:")), stage["name"])
        for route in ("index.html", "details.html", "leaderboard/index.html"):
            html = (REPO_ROOT / "site" / route).read_text(encoding="utf8")
            self.assertRegex(html, r'Content-Security-Policy"[^>]*font-src \'self\'', route)
        self.assertEqual(kept - {"./"}, files - {"index.html", "sw.js"})  # everything is there offline

    def test_browser_bundle_runs_without_ci_only_modules(self):
        import subprocess
        with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryDirectory() as workdir:
            build_site.build(folder)
            py_dir = str(Path(folder, "py"))
            code = (
                "import json, sys, xml.etree.ElementTree as ET; "
                f"sys.path[:] = [{py_dir!r}] + [p for p in sys.path if '.github' not in p and p != '']; "
                "import preview, profile_activity as pa, pet; "
                "assert pa.wakatime_archive is None; "
                "assert pet.fetch_code_lines is None; "
                f"out = json.loads(preview.preview({json.dumps(asked())!r})); "
                "ET.fromstring(out['card']); ET.fromstring(out['pet']); "
                "assert out['rank'] and out['multiplier']"
            )
            env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
            proc = subprocess.run([sys.executable, "-I", "-c", code], cwd=workdir, env=env, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)


def card_texts(svg):
    """Every piece of text a visitor can read in a card, without what is the same in every language."""
    root = ET.fromstring(svg)
    texts = {piece.strip() for element in root.iter() if element.tag.endswith(("}text", "}tspan"))
             and element.get("translate") != "no"
             for piece in (element.text, element.tail if element.tag.endswith("tspan") else None) if piece and piece.strip()}
    return {text for text in texts if not text.startswith("@") and text not in pa.TIERS and re.search("[A-Za-z]", text)}


class TestTranslations(unittest.TestCase):
    def setUp(self):
        self.table = json.loads((REPO_ROOT / "site" / "translations.json").read_text(encoding="utf8"))

    def test_every_entry_has_four_languages_with_the_same_placeholders(self):
        holes = lambda text: sorted(re.findall(r"{\w+}", text))  # noqa: E731
        for english, others in self.table.items():
            with self.subTest(english=english):
                self.assertEqual(len(others), 4)
                for other in others:
                    self.assertTrue(other.strip())
                    self.assertEqual(holes(other), holes(english))

    def test_every_pet_stage_and_mood_is_translated(self):
        for _, _, name in pet.STAGES:
            if name in pet.NATIVE_STAGES:
                continue  # world country stages keep their authentic native-language names & memes untranslated
            self.assertIn(name, self.table)
            for mood in pet.LOOKS[name][1]:
                self.assertIn(mood, self.table)
        for key in ("×{n1} · Boost", "×{n1} · {n2}d Pet Streak", "×{n1} · {n2}-d Pet Streak", "🔥 Pet streak"):
            self.assertIn(key, self.table)

    def test_every_streak_line_is_translated(self):
        for line in STREAK_LINES:
            self.assertIn(line, self.table)

    def test_every_note_is_translated(self):
        source = (REPO_ROOT / "site" / "preview.py").read_text(encoding="utf8")
        notes = re.findall(r'notes\.append\("(.+)"\)', source)
        self.assertEqual(len(notes), source.count("notes.append("))
        for note in notes:
            self.assertIn(note, self.table)

    def test_every_message_is_translated(self):
        script = (REPO_ROOT / "site" / "app.js").read_text(encoding="utf8")
        for message in re.findall(r'new Problem\("(.+?)"\)', script) + re.findall(r'const OUT = "(.+)";', script):
            self.assertIn(message, self.table)
        more = re.findall(r'say\("(.+?)"', (REPO_ROOT / "site" / "details.js").read_text(encoding="utf8"))
        self.assertEqual(len(more), 3)
        for message in more:
            self.assertIn(message, self.table)

    def test_the_whole_details_page_is_translated(self):
        page = (REPO_ROOT / "site" / "details.html").read_text(encoding="utf8")
        part = re.sub(r"<!--.*?-->|<link rel=.icon.*?\n|<code.*?</code>|<option[^>]*translate=\"no\"[^>]*>.*?</option>", "", page, flags=re.S)
        for text in filter(None, (" ".join(piece.split()) for piece in re.split(r"<[^>]+>", part))):
            self.assertIn(text, self.table)

    def test_the_whole_leaderboard_page_is_translated(self):
        page = (REPO_ROOT / "site" / "leaderboard" / "index.html").read_text(encoding="utf8")
        part = re.sub(r"<!--.*?-->|<link rel=.icon.*?\n|<code.*?</code>|<option[^>]*translate=\"no\"[^>]*>.*?</option>", "", page, flags=re.S)
        skip = {"#", "–", "← wikiepeidia.github.io"}
        for text in filter(None, (" ".join(piece.split()) for piece in re.split(r"<[^>]+>", part))):
            if text in skip:
                continue
            self.assertIn(text, self.table)


class TestCommand(unittest.TestCase):
    """The command people run for more stats: it has to be safe to run, and the same in every terminal."""

    def setUp(self):
        page = (REPO_ROOT / "site" / "details.html").read_text(encoding="utf8")
        self.command = html.unescape(re.search(r'<code id="more-command".*?>(.*?)</code>', page, re.S)[1])

    def test_only_reads_and_never_asks_for_names_or_the_token(self):
        self.assertTrue(self.command.startswith('gh api graphql -f query="{viewer{login '))
        self.assertNotRegex(self.command, r"mutation|token|email|nameWithOwner|\bname\b|\burl\b|\btitle\b")

    def test_is_one_command_in_every_shell(self):
        # Between double quotes, bash, PowerShell and cmd leave everything but these alone
        self.assertEqual(self.command.count('"'), 4)
        self.assertNotRegex(self.command, r"[$`!%^\\\n]")
        outside = self.command.split('"')[::2]
        self.assertEqual(outside, ["gh api graphql -f query=", " --jq ", ""])


class FakeGitHub:
    """Answers every request the page makes; `spend` is what GitHub says is left of each limit."""

    def __init__(self):
        self.calls, self.status, self.headers = [], 200, {}
        self.user = {"login": "octocat", "type": "User", "created_at": "2024-01-25T18:44:36Z", "public_repos": 2, "followers": 30}
        self.left = {"core": 58, "commits": 9, "issues": 7}
        self.xp = 5000
        self.pet_extra = {}
        self.leaderboard = None
        self.search, self.stars = None, [5, 7]
        self.calendar, self.pet, self.commits = True, True, {"total_count": COUNTS[0], "incomplete_results": False}
        self.uses, self.published = None, False  # no counter yet, and none of the README's own cards
        self.partial = False  # issue, PR and review searches that gave up early
        self.offline = ()  # addresses containing one of these don't answer
        self.throttled = None  # an address GitHub answers with "wait 10 minutes"
        self.poison = ""  # extra markup in the published cards
        self.lossy = False  # every address loses its first request
        self.tampered = None  # an address that answers with somebody else's code
        self.stalled = None  # nor does this one, but the connection stays open
        self.refuse_commits = False  # what GitHub's gateway does to some browsers, with a header none of them accepts
        self.slow_years = {}  # year, or "all" for the whole history: how many times it times out first
        self.renamed = {}  # old repository address: who has it now
        self.missing = None  # a user address that isn't anybody's
        self.hiccups = []  # addresses that answer 502, once for every time they're listed
        self.broken = ()  # addresses that always do
        self.top = None  # stars of the most starred repositories, when the search for those answers

    def __call__(self, route):
        url = unquote(route.request.url)
        if any(part in url for part in self.offline):
            return route.abort()
        if self.stalled and self.stalled in url:
            return None
        if self.tampered and self.tampered in url:
            return route.fulfill(headers={"access-control-allow-origin": "*"}, content_type="text/javascript",
                                 body="window.hacked = true; export const loadPyodide = () => { window.hacked = true; };")
        if url.startswith("https://cdn.jsdelivr.net/pyodide/"):  # 6 MB, downloaded once instead of for every test
            copy = Path(tempfile.gettempdir(), "pyodide-for-tests", *url.partition("/pyodide/")[2].split("/"))
            if not copy.exists():
                answer = route.fetch()
                if not answer.ok:
                    return route.fulfill(response=answer)
                copy.parent.mkdir(parents=True, exist_ok=True)
                part = copy.with_name(f"{copy.name}.{os.getpid()}")  # several test runners may get here at once
                part.write_bytes(answer.body())
                part.replace(copy)
            return route.fulfill(path=copy, headers={"access-control-allow-origin": "*"})
        if url.startswith(("http://127.0.0.1", "blob:", "data:")):
            return route.continue_()
        if url.startswith("https://wikiepeidia.github.io/wikiepeidia/"):  # the real address, served from the build
            rel = url.split("?")[0].removeprefix("https://wikiepeidia.github.io/wikiepeidia/") or "index.html"
            if rel.endswith("/"):
                rel += "index.html"
            return route.fulfill(path=Path(self.site, rel))
        if url.startswith("https://github.com/") and ".png" in url:
            return route.fulfill(status=404, body="")
        self.calls.append(url)
        if self.lossy and self.calls.count(url) == 1:
            return route.abort()
        if self.throttled and self.throttled in url:
            return route.fulfill(status=429, headers={"access-control-allow-origin": "*", "access-control-expose-headers": "*",
                                                      "retry-after": "600"}, json={})
        if "abacus" in url:
            if self.uses is None or "/stream/" in url:
                return route.fulfill(status=404, headers={"access-control-allow-origin": "*"}, json={"error": "Key not found"})
            self.uses += "/hit/" in url
            return self.reply(route, {"value": self.uses})
        if url.endswith(".svg"):
            svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="480" height="300"><text y="20">Best streak</text>{self.poison}</svg>'
            return (route.fulfill(headers={"access-control-allow-origin": "*"}, content_type="image/svg+xml", body=svg)
                    if self.published else route.abort())
        if any(part in url for part in self.broken):
            return route.fulfill(status=502, headers={"access-control-allow-origin": "*"}, json={})
        if any(part in url for part in self.hiccups):
            self.hiccups.remove(next(part for part in self.hiccups if part in url))
            return route.fulfill(status=502, headers={"access-control-allow-origin": "*"}, json={})
        if "jogruber" in url:
            asked = url.partition("?y=")[2] or "all"
            if self.slow_years.get(asked):
                self.slow_years[asked] -= 1
                return route.fulfill(status=504, headers={"access-control-allow-origin": "*"}, json={"error": "GitHub: Gateway timeout."})
            today = date.today()
            days = [{"date": str(today - timedelta(n)), "count": n % 7, "level": 1} for n in range(400)]
            days = [day for day in days if asked in ("all", day["date"][:4])]
            return self.reply(route, {"contributions": days}) if self.calendar else route.abort()
        if "pet-leaderboard.json" in url:
            return self.reply(route, self.leaderboard) if self.leaderboard is not None else route.abort()
        if "pet.json" in url:
            state = pet.NEW_PET | {"xp": self.xp} | self.pet_extra
            board = {"board": pet.board("B", 50.0, COUNTS, self.xp, pet.current_decay(state, time.time()), owner_visit=True)} if self.published == "all" else {}
            return self.reply(route, state | board) if self.pet else route.abort()
        if "/search/commits" in url and self.refuse_commits:
            return route.fulfill(status=403, headers={"access-control-allow-origin": "*;"}, json={"message": "Access to this site has been restricted."})
        if "/search/commits" in url:
            return self.reply(route, self.commits | ({"total_count": self.search["commits"]} if self.search else {}), "commits")
        if "/search/issues" in url:
            count = COUNTS[3] if "reviewed-by" in url else COUNTS[1] if "type:pr" in url else COUNTS[2]
            if self.search:
                count = self.search["reviews" if "reviewed-by" in url else "prs" if "type:pr" in url else "issues"]
            return self.reply(route, {"total_count": count, "incomplete_results": self.partial}, "issues")
        if "com/repos/" in url:
            owner = self.renamed.get(url.partition("/repos/")[2])
            return (self.reply(route, {"owner": {"login": owner, "type": "User"}}, "core") if owner else
                    route.fulfill(status=404, headers={"access-control-allow-origin": "*"}, json={}))
        if "/search/repositories" in url:
            return self.reply(route, {"items": [{"id": f"top {i}", "stargazers_count": count} for i, count in enumerate(self.top)]}, "issues") if self.top else route.abort()
        if "/repos" in url:
            page = url.partition("&page=")[2]
            return self.reply(route, [{"id": f"{page} {i}", "stargazers_count": count} for i, count in enumerate(self.stars)], "core")
        if self.missing and url.endswith(self.missing):
            return route.fulfill(status=404, headers={"access-control-allow-origin": "*"}, json={})
        if urlparse(url).hostname == "api.github.com" and urlparse(url).path.startswith("/users/"):
            return self.reply(route, self.user, "core")
        return route.abort()

    def reply(self, route, body, bucket=None):
        headers = {"access-control-allow-origin": "*", "access-control-expose-headers": "*"}
        if bucket:
            headers |= {"x-ratelimit-remaining": str(self.left[bucket]), "x-ratelimit-reset": str(int(time.time()) + 50)}
            headers |= self.headers
        route.fulfill(status=self.status if bucket else 200, headers=headers, json=body)

    def github_calls(self):
        return [url for url in self.calls if urlparse(url).hostname == "api.github.com"]


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        while getattr(self.server, "hang", False):
            time.sleep(.1)
        super().do_GET()

    def log_message(self, *args):
        pass


class TestPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if sync_playwright is None:
            if os.environ.get("CI"):
                raise RuntimeError("Playwright is missing")
            raise unittest.SkipTest("Playwright isn't installed")
        playwright = sync_playwright().start()
        cls.addClassCleanup(playwright.stop)
        for channel in (None, "chrome", "msedge"):
            try:
                cls.browser = playwright.chromium.launch(channel=channel)
                break
            except PlaywrightError:
                continue
        else:
            if os.environ.get("CI"):
                raise RuntimeError("no browser for Playwright")
            raise unittest.SkipTest("no browser for Playwright")
        cls.addClassCleanup(cls.browser.close)
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        build_site.build(folder.name)
        script = Path(folder.name, "app.js")  # nobody needs to sit through the page's patience for a slow GitHub
        # Shorten retry sleeps, keeping the full deadline for browsers on busy CI workers.
        for real, quick in (("await rest(2000)", "await rest(200)"), ("pauses = [500, 2500]", "pauses = [100, 500]")):
            source = script.read_text(encoding="utf8")
            assert real in source, real
            script.write_text(source.replace(real, quick), encoding="utf8")
        cls.site = folder.name
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(QuietHandler, directory=folder.name))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        cls.server = server
        cls.addClassCleanup(server.server_close)
        cls.addClassCleanup(server.shutdown)
        cls.url = f"http://127.0.0.1:{server.server_port}/"

    def setUp(self):
        self.github = FakeGitHub()
        self.github.site = self.site
        self.context = self.new_context("en-US")
        self.page = self.open()

    def new_context(self, locale, offline_copy="block"):
        context = self.browser.new_context(locale=locale, service_workers=offline_copy)
        self.addCleanup(context.close)
        context.route("**/*", self.github)
        return context

    def open(self, query="", context=None):
        page = (context or self.context).new_page()
        page.errors = []
        page.on("pageerror", lambda error: page.errors.append(str(error)))
        page.goto(self.url + query)
        return page

    def wait_until(self, page, condition):
        """Looks every frame. Playwright's wait_for_function does too, but the page's content policy blocks it."""
        page.evaluate(f"""() => new Promise((done, fail) => {{
            setTimeout(() => fail(new Error("never happened")), 90_000);
            const look = () => ({condition}) ? done() : requestAnimationFrame(look);
            look();
        }})""")

    def look_up(self, name):
        self.page.get_by_label("GitHub username").fill(name)
        self.page.get_by_role("button", name="Show my rank").click()

    def test_lookup_draws_the_cards_and_is_remembered(self):
        page = self.page
        self.look_up(" @OctoCat ")
        expect(page.locator("#result")).to_be_visible(timeout=90_000)
        expect(page.locator("#grade")).to_have_text(f"Rank {pa.readme_rank(*COUNTS)}, {pa.TIERS[pa.readme_rank(*COUNTS)]}")
        expected_total = pet.total_multiplier_text(pa.rank_score(*COUNTS), COUNTS, pet.level(self.github.xp))
        expect(page.locator("#level-bonus")).to_have_text(pet.bonus_text(pet.level(self.github.xp)))
        expect(page.locator("#multiplier")).to_have_text(expected_total)
        expect(page.locator("#code")).to_contain_text("(before crits)")
        for picture in ("#card", "#pet"):
            self.assertTrue(page.locator(picture).evaluate("image => image.decode().then(() => image.naturalWidth > 0)"))
        self.assertTrue(page.url.endswith("?user=octocat"))
        expect(page.get_by_role("link", name="Feed the pet")).to_have_attribute("href", re.compile(r"issues/new\?title=pet%3A\+feed"))
        expect(page.get_by_role("link", name="Play with it")).to_have_attribute("href", re.compile(r"issues/new\?title=pet%3A\+play"))
        expect(page.get_by_role("link", name="wikiepeidia.github.io")).to_have_attribute("href", "https://wikiepeidia.github.io/")
        # 7 issue searches left and a lookup takes 3
        expect(page.locator("#quota")).to_contain_text("2 lookups left")

        calls = len(self.github.github_calls())
        page.reload()  # the address now names the user, so it looks itself up, from the saved answer
        expect(page.locator("#result")).to_be_visible(timeout=90_000)
        self.assertEqual(len(self.github.github_calls()), calls)
        self.assertEqual(page.errors, [])

    def test_motion_runs_and_respects_reduced_motion(self):
        moving = "document.getAnimations().length"
        self.look_up("octocat")
        expect(self.page.locator("#paws")).to_be_visible()
        # Looks every frame: expect() can look a second late, when the cards have already landed
        self.wait_until(self.page, f"!document.getElementById('result').hidden && {moving} > 0")
        expect(self.page.locator("#paws")).to_be_hidden()

        calm = self.context.new_page()
        calm.emulate_media(reduced_motion="reduce")
        # Every text the multiplier ever shows: without motion that is the final one, and no counting up to it
        calm.add_init_script("""addEventListener("DOMContentLoaded", () => { window.shown = new Set();
            const multiplier = document.getElementById("multiplier");
            new MutationObserver(() => shown.add(multiplier.textContent)).observe(multiplier, {childList: true, characterData: true, subtree: true}); })""")
        calm.goto(self.url + "?user=octocat")
        expect(calm.locator("#paws")).to_be_visible()
        self.assertEqual(calm.evaluate(moving), 0)
        self.assertEqual(calm.evaluate("getComputedStyle(document.getElementById('result')).transitionDuration"), "0s")
        expect(calm.locator("#result")).to_be_visible(timeout=90_000)
        self.assertEqual(calm.evaluate(moving), 0)
        calm.wait_for_timeout(300)
        self.assertEqual(calm.locator(".dash > div").count(), 0)  # only the cards themselves, no show on top
        self.assertEqual(calm.evaluate("[...shown]"), [pet.total_multiplier_text(pa.rank_score(*COUNTS), COUNTS, pet.level(self.github.xp))])

    def test_a_conquerors_numbers_dance_forever(self):
        self.github.search = {"commits": 239426, "prs": 2582, "issues": 4719, "reviews": 4539}
        self.github.stars, self.github.user["followers"] = [1091240], 84781
        page = self.open("?user=octocat", self.new_context("fr-FR"))
        self.wait_until(page, "document.querySelector('#card ~ div') && !document.querySelector('#pet ~ div')")
        expect(page.locator("#grade")).to_have_text("Rang S, Conquérant")
        rows = page.evaluate("""() => new Promise((done) => {
            const texts = [...document.querySelector("#card ~ div").shadowRoot.querySelectorAll(".dance text")];
            const seen = texts.map(() => ({})), start = performance.now();
            const look = () => {
              texts.forEach((text, i) => { (seen[i][text.textContent] ??= [0, text.getComputedTextLength()])[0] += 1; });
              if (performance.now() - start < 6000) requestAnimationFrame(look); else done(seen);
            };
            look();
        })""")
        names = set()
        for shown, stat in zip(rows, ("étoiles", "PR", "commits", "issues", "revues", "abonnés")):
            self.assertGreater(len(shown), 20)
            for text, (_, width) in shown.items():
                names.add(re.fullmatch(rf"\d{{1,3}} ([A-Z][a-z]+llion) {stat}", text)[1])
                self.assertLessEqual(width, 237, text)  # however long the name, it stays clear of the dial
            rested = max(shown, key=lambda text: shown[text][0])
            self.assertLess(len(rested), 45)  # the one it stays on is short enough to read
        self.assertGreater(max(map(len, names)), 40)
        stars = page.locator("#n-stars").text_content()
        self.assertEqual(re.sub(r"\s", " ", stars), "1 091 240")  # the page's own list keeps the real numbers, and still
        # Looking up someone else ends the party
        self.github.stars = [5]
        page.locator("#user").fill("hubot")
        page.locator("#go").click()
        self.wait_until(page, "!document.querySelector('.dash > div')")
        # Nobody has to watch it
        self.github.stars = [1091240]
        calm = self.context.new_page()
        calm.emulate_media(reduced_motion="reduce")
        calm.goto(self.url + "?user=octocat")
        expect(calm.locator("#grade")).to_have_text("Rank S, Conqueror", timeout=90_000)
        self.assertEqual(calm.locator(".dash > div").count(), 0)
        self.github.calendar = False  # it dances without a streak too
        bare = self.open("?user=octocat")
        self.wait_until(bare, "document.querySelector('#card ~ div')?.shadowRoot.querySelector('.dance')")
        self.assertEqual(page.errors + bare.errors, [])

    def test_gauge_sweeps_and_numbers_roll_to_the_real_ones(self):
        page = self.open(context=self.new_context("zh-CN"))  # its date comes before the count
        page.evaluate("""() => { window.seen = [];
            const look = () => {
              const stages = document.querySelectorAll("#card ~ div"), card = document.getElementById("card");
              if (stages.length) {
                const root = stages[0].shadowRoot, turn = new DOMMatrix(getComputedStyle(root.querySelector(".pointer")).transform);
                const [a, b] = [stages[0], card].map((e) => e.getBoundingClientRect());
                seen.push({ stages: stages.length, covered: !card.complete || Math.abs(a.x - b.x) + Math.abs(a.y - b.y) + Math.abs(a.height - b.height) < 1,
                  turn: Math.atan2(turn.b, turn.a) * 180 / Math.PI, headline: root.querySelector(".name").textContent,
                  multiplier: document.getElementById("multiplier").textContent });
              }
              requestAnimationFrame(look);
            };
            look(); }""")
        page.get_by_label(re.compile("GitHub")).fill("octocat")
        page.locator("#go").click()
        over = "seen.length > 0 && !document.querySelector('#card ~ div')"
        self.wait_until(page, over)
        seen = page.evaluate("seen")
        self.assertTrue(all(frame["covered"] and frame["stages"] == 1 for frame in seen))
        turns = [frame["turn"] for frame in seen]
        self.assertTrue(150 < max(turns) - min(turns) < 181)  # the whole dial, whatever the rank; a busy computer skips a few frames
        self.assertAlmostEqual(turns[-1], 0, delta=2)  # and back to where Python drew the needle
        headlines = [re.search(r"(\S+日).*?([\d,]+)\D*$", frame["headline"]).groups() for frame in seen]
        self.assertEqual(len({day for day, _ in headlines}), 1)
        self.assertGreater(len({count for _, count in headlines}), 5)
        self.assertGreater(len({frame["multiplier"] for frame in seen}), 5)
        expected_total = pet.total_multiplier_text(pa.rank_score(*COUNTS), COUNTS, pet.level(self.github.xp))
        expect(page.locator("#multiplier")).to_have_text(expected_total)
        self.assertEqual(page.locator("#card").evaluate("card => card.style.opacity"), "")

        rolled = "import('./ignition.js').then(({ roll }) => [%s])"
        self.assertEqual(page.evaluate(rolled % "roll('49.5', 1, 0), roll('100.0', 1, 0), roll('100.0', 1, .5), roll('2,752', 0, .15)"),
                         ["99.9", "100.0", "100.0", "0,413"])

        # Two lookups in a row: the first show makes way for the second
        page.evaluate("""() => { seen.length = 0; const form = document.getElementById("lookup");
            form.requestSubmit(); setTimeout(() => form.requestSubmit(), 600); }""")
        page.wait_for_timeout(900)
        self.wait_until(page, over)
        self.assertEqual({frame["stages"] for frame in page.evaluate("seen")}, {1})

        # Simulated busy-CPU stalls (issue #54 CI flake): the needle still settles at 0 deg before the overlay disappears
        page.evaluate("""() => {
            seen.length = 0;
            const stall = (ms) => { const until = performance.now() + ms; while (performance.now() < until) {} };
            document.getElementById("lookup").requestSubmit();
            setTimeout(() => stall(220), 50);
            setTimeout(() => stall(220), 1580);
        }""")
        self.wait_until(page, over)
        stalled_turns = [frame["turn"] for frame in page.evaluate("seen")]
        self.assertGreater(len(stalled_turns), 3)
        self.assertAlmostEqual(stalled_turns[-1], 0, delta=1)
        expect(page.locator("#multiplier")).to_have_text(expected_total)
        self.assertEqual(page.errors, [])

    def test_giant_numbers_climb_through_the_names_and_stay_in_the_pet_card(self):
        self.github.xp = 13 * 10**302
        for width in (1280, 390):
            with self.subTest(width=width):
                page = self.open(context=self.new_context("en-US"))
                page.set_viewport_size({"width": width, "height": 900})
                page.evaluate("""() => { window.seen = []; window.outside = [];
                    const look = () => {
                      const stage = document.querySelector("#pet ~ div");
                      if (stage) {
                        const card = stage.shadowRoot.firstChild, edge = card.getBoundingClientRect().right;
                        seen.push({ total: card.querySelector(".value").textContent, below: document.querySelector("a.button").offsetTop,
                          bar: card.querySelector(".bar").getBoundingClientRect().left - card.querySelector(".track").getBoundingClientRect().left });
                        for (const text of card.querySelectorAll("text")) {
                          const tile = text.matches(".value") && text.previousElementSibling.previousElementSibling.getBoundingClientRect().right;
                          if (text.getBoundingClientRect().right > (tile || edge)) outside.push(text.textContent);
                        }
                      }
                      requestAnimationFrame(look);
                    };
                    look(); }""")
                page.get_by_label("GitHub username").fill("octocat")
                page.locator("#go").click()
                self.wait_until(page, "seen.length > 0 && !document.querySelector('#pet ~ div')")
                seen = page.evaluate("seen")
                names = list(dict.fromkeys(frame["total"].split()[1] for frame in seen))
                self.assertEqual((names[0], names[-1]), ("Million", "Centillion"))
                self.assertGreater(len(names), 8)
                self.assertEqual(page.evaluate("outside"), [])
                self.assertEqual(len({frame["below"] for frame in seen}), 1)  # nothing jumps
                self.assertLess(max(abs(frame["bar"]) for frame in seen), 1)  # and its bar grows from the left end
                self.assertEqual(page.errors, [])

    def paste(self, line, page=None):
        page = page or self.page
        if not page.url.endswith("details.html"):
            page.locator("#more a").click()
        page.locator("#more-line").fill(line)
        page.locator("#more-form button[type=submit]").click()

    def test_more_stats_come_from_the_pasted_line_and_go_nowhere(self):
        self.page.locator("#more a").click()
        expect(self.page.locator("#more-line")).to_be_visible()
        self.github.calls.clear()
        # The way it looks when a narrow terminal broke the line and the command was copied along
        self.paste('gh api graphql -f query="{viewer{login}}" --jq "{login}|tojson"\n' + MORE.replace('"hidden"', '"hid\nden"'))
        text = lambda name: self.page.locator(f"#more-{name}")  # noqa: E731
        expect(text("commits-public")).to_have_text("1,900")
        for name, value in {"login": "@octocat", "commits-private": "231", "issues-private": "0", "merged": "45 / 51",
                            "active": "177 / 368", "best": "325 · Aug 27, 2026", "repos-public": "54", "repos-private": "1"}.items():
            expect(text(name)).to_have_text(value)
        expect(text("scope")).to_be_hidden()
        expect(text("unknown")).to_be_hidden()
        expect(text("capped")).to_be_hidden()
        self.assertEqual(self.github.calls, [])
        stored = self.page.evaluate("JSON.stringify([localStorage, sessionStorage, document.cookie, location.href])")
        self.assertNotIn("octocat", stored)
        self.assertEqual(self.page.errors, [])

    def test_saved_stats_open_without_internet(self):
        for locale, number in (("en-US", "1,900"), ("vi-VN", "1.900")):
            with self.subTest(locale=locale):
                context = self.new_context(locale, "allow")
                page = self.open(context=context)  # one visit while online, and not even to the stats
                page.evaluate("navigator.serviceWorker.ready.then(() => {})")
                context.set_offline(True)
                page.goto(self.url + "?user=octocat")
                expect(page.locator("#status")).to_contain_text("offline" if locale == "en-US" else "ngoại tuyến")
                self.paste(MORE, page)
                expect(page.locator("#more-commits-public")).to_have_text(number)
                page.reload()  # straight to the stats, too
                self.paste(MORE, page)
                expect(page.locator("#more-commits-public")).to_have_text(number)
                self.assertEqual(page.errors, [])
                context.set_offline(False)

    def test_online_pages_are_never_the_old_copy(self):
        context = self.new_context("en-US", "allow")
        page = self.open(context=context)
        page.evaluate("navigator.serviceWorker.ready.then(() => {})")
        page.evaluate("""async () => { const kept = await caches.open("rank-preview");
            await kept.put(location.href, new Response("old", { headers: { "content-type": "text/html" } })); }""")
        page.goto(self.url + "?user=octocat")
        expect(page.locator("h1")).to_have_text("What's your README rank?")
        kept = "caches.open('rank-preview').then((kept) => kept.match('details.html')).then((copy) => Boolean(copy))"
        self.assertTrue(page.evaluate(kept))
        details = Path(self.site, "details.html")
        self.addCleanup(details.write_bytes, details.read_bytes())
        details.unlink()
        page.evaluate("fetch('details.html')")
        self.wait_until(page, f"window.gone || ({kept}.then((there) => {{ window.gone = !there; }}), false)")  # taken down means gone
        self.assertNotIn("octocat", str(page.evaluate("caches.open('rank-preview').then((kept) => kept.keys()).then((all) => all.map((one) => one.url))")))

    def test_hanging_network_falls_back_to_the_kept_copy(self):
        context = self.new_context("en-US", "allow")
        page = self.open(context=context)
        page.evaluate("navigator.serviceWorker.ready.then(() => {})")
        # Connected, but nothing comes: the server takes the request and never answers
        self.server.hang = True
        self.addCleanup(setattr, self.server, "hang", False)
        page.goto(self.url + "details.html")
        self.paste(MORE, page)
        expect(page.locator("#more-commits-public")).to_have_text("1,900", timeout=20_000)

    def test_garbled_lines_never_break_the_details_page(self):
        self.page.locator("#more a").click()
        self.paste(MORE)
        expect(self.page.locator("#more-commits-public")).to_have_text("1,900")
        dice = random.Random(24)
        lines = ["{" * 100_000, '{"' * 100_000, MORE + "x" * 1_000_000, "null", "[]", '{"login":null}', MORE * 2]
        for _ in range(600):
            line = list(MORE)
            for _ in range(dice.randint(1, 4)):
                at = dice.randrange(len(line))
                line[at:at + dice.randint(0, 3)] = dice.choice(["", "0", "9" * 20, "-", '"', "[", "]", "null", ".5", "1e999", "<b>", "\n", "\u202e"])
            lines.append("".join(line))
        shown = self.page.evaluate("""(lines) => lines.map((line) => {
            document.getElementById("more-line").value = line;
            document.getElementById("more-form").requestSubmit();
            const result = document.getElementById("more-result");
            return result.className === "empty" ? null : result.innerText;
        })""", lines)
        self.assertEqual(self.page.errors, [])
        good = [text for text in shown if text]
        self.assertGreater(len(good), 10)
        self.assertGreater(len(shown) - len(good), 100)
        for text in good:
            name, numbers = text.split("\n", 1)
            self.assertNotIn(name, ("@", "@undefined", "@null"))
            self.assertNotRegex(numbers, "NaN|undefined|Invalid|null|-\\d|∞")

    def test_more_stats_admit_when_the_split_is_incomplete(self):
        self.paste(MORE.replace("false", "true"))
        expect(self.page.locator("#more-capped")).to_contain_text("some private work may be counted as public")

    def test_the_browser_keeps_the_details_page_from_sending_anything(self):
        loaded = []
        self.page.locator("#more a").click()
        expect(self.page.locator("#more-line")).to_be_visible()
        self.page.on("request", lambda request: loaded.append(request.url))
        self.page.reload()
        self.assertEqual([url for url in loaded if not url.startswith((self.url, "data:"))], [])  # no outside code
        self.github.calls.clear()
        for leak in ("fetch('https://api.github.com/users/x')", "new Promise((ok, no) => Object.assign(new Image(), { onload: ok, onerror: no, src: 'https://api.github.com/users/x' }))",
                     "import('https://cdn.jsdelivr.net/pyodide/v314.0.8/full/pyodide.mjs')"):
            with self.subTest(leak=leak[:12]):
                self.assertTrue(self.page.evaluate(f"() => {leak}.then(() => false, () => true)"))
        self.assertEqual(self.github.calls, [])

    def test_more_stats_without_private_details_say_what_to_do(self):
        self.paste(re.sub(r"(commits|pulls|reviews)(\":\[\d+),\d+", r"\1\2,0", MORE).replace('"hidden":0', '"hidden":13'))
        expect(self.page.locator("#more-commits-public")).to_have_text("2,131")
        expect(self.page.locator("#more-commits-private")).to_have_text("–")  # not a 0 we can't be sure of
        expect(self.page.locator("#more-hidden")).to_have_text("13")
        expect(self.page.locator("#more-scope")).to_contain_text("gh auth refresh -s read:user")

    def test_more_stats_refuse_anything_else(self):
        status = self.page.locator("#more-status")
        for line in ("hello", "{}", '{"login":"octocat"}', MORE.replace("[2131,231]", "[1,231]"), MORE.replace("2131", '"<img>"'),
                     MORE.replace('"octocat"', '"<b>x</b>"'), MORE.replace("2026-08-27", "soon"), MORE.replace("[45,51]", "[45,51,null]"), MORE.replace("[2131,231]", "[0,2131,231]"),
                     MORE.replace("[45,51]", "[45]"), MORE.replace("[45,51]", '"45"'), MORE.replace("[325", "[-1")):
            with self.subTest(line=line):
                self.paste(line)
                expect(status).to_contain_text("That isn't what the command prints")
                expect(self.page.locator("#more-login")).to_have_text("Your stats show up here")
                expect(self.page.locator("#more-commits-public")).to_have_text("–")  # nothing left of an earlier line
                self.page.locator("#more-line").fill("")
                self.page.evaluate("document.getElementById('more-status').textContent = ''")
        self.assertEqual(self.page.errors, [])

    def test_a_pasted_token_is_thrown_away_at_once(self):
        for token in ("ghp_" + "a1" * 18, "gho_" + "a1" * 18, "github_pat_" + "a1" * 30):
            with self.subTest(token=token[:11]):
                self.paste("", self.page)
                self.page.locator("#more-line").fill(f"my token: {token}")
                expect(self.page.locator("#more-line")).to_have_value("")
                expect(self.page.locator("#more-status")).to_contain_text("Never paste a token into a website")

    def test_asking_an_ai_copies_the_question_with_the_whole_command(self):
        self.page.locator("#more a").click()
        expect(self.page.locator("#more-form button")).to_be_enabled()  # the script is ready
        self.page.evaluate("() => { navigator.clipboard.writeText = async (text) => { window.copied = text; }; window.open = (...asked) => { window.opened = asked; }; }")
        for name, address in (("Ask ChatGPT", "https://chatgpt.com/"), ("Ask Claude", "https://claude.ai/new")):
            with self.subTest(name=name):
                self.page.get_by_role("link", name=name).click()
                expect(self.page.locator("#ask-status")).to_have_text("Copied. Paste it into the chat.")
                self.assertEqual(self.page.evaluate("opened"), [address, "_blank", "noopener"])
                question, command = self.page.evaluate("copied").split("\n\n")
                self.assertTrue(question.startswith("Is this command safe to run?"))
                self.assertEqual(command, self.page.locator("#more-command").text_content())
        self.page.evaluate("() => { navigator.clipboard.writeText = async () => { throw new Error('blocked'); }; }")
        self.page.get_by_role("link", name="Ask Claude").click()
        expect(self.page.locator("#ask-status")).to_contain_text("Your browser blocked copying")

    def test_the_command_is_never_cut_off_and_both_columns_line_up(self):
        for width in (390, 820, 1440):
            for locale in ("en-US", "fr-FR"):
                with self.subTest(width=width, locale=locale):
                    page = self.open("details.html", self.new_context(locale))
                    page.set_viewport_size({"width": width, "height": 900})
                    self.assertTrue(page.locator("#more-command").evaluate("(box) => box.scrollHeight <= box.clientHeight && box.scrollWidth <= box.clientWidth"))
                    self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                    lefts = page.evaluate("""[...document.querySelectorAll("h1, h2, #more-command, #more-line, [type=submit]")]
                        .map((one) => Math.round(one.getBoundingClientRect().left))""")
                    self.assertEqual(len(set(lefts)), 2 if width == 1440 else 1)  # one edge for each column
                    if width == 1440:
                        paste, stats = (page.locator(one).bounding_box()["y"] for one in ("#more-form h2", "#more-login"))
                        self.assertAlmostEqual(paste, stats, delta=1)

    def test_copy_gives_exactly_the_command_on_the_page(self):
        self.page.locator("#more a").click()
        expect(self.page.locator("#more-form button")).to_be_enabled()  # the script is ready
        self.page.evaluate("navigator.clipboard.writeText = async (text) => { window.copied = text; }")
        self.page.locator("#more-copy").click()
        expect(self.page.locator("#more-copy")).to_have_text("Copied")
        self.assertEqual(self.page.evaluate("copied"), self.page.locator("#more-command").text_content())

    def test_more_stats_in_vietnamese_on_a_phone(self):
        page = self.open(context=self.new_context("vi-VN"))
        page.set_viewport_size({"width": 320, "height": 640})
        self.paste(MORE, page)
        expect(page.locator("#more-commits-public")).to_have_text("1.900")
        expect(page.locator("#more-command")).to_contain_text("gh api graphql -f query=")  # never translated
        self.assertEqual(page.evaluate("document.documentElement.scrollWidth"), 320)

    def test_keyboard_only_on_a_phone(self):
        page = self.page
        page.set_viewport_size({"width": 320, "height": 640})
        username = page.get_by_label("GitHub username")
        for _ in range(7):  # brand + language select + 3 primary nav links + intro link + username input
            page.keyboard.press("Tab")
            if username.evaluate("el => el === document.activeElement"):
                break
        expect(username).to_be_focused()
        page.keyboard.type("octocat")
        page.keyboard.press("Enter")
        expect(page.locator("#result")).to_be_visible(timeout=90_000)
        expect(page.locator("#n-commits")).to_have_text(f"{COUNTS[0]:,}")
        self.assertGreater(page.locator("#pet").bounding_box()["y"], page.locator("#card").bounding_box()["y"])  # stacked
        expect(page.locator("#n-stars")).to_have_text("12")
        self.assertEqual(page.evaluate("document.documentElement.scrollWidth"), 320)  # no sideways scrolling

    def test_desktop_puts_both_cards_side_by_side_at_full_size(self):
        self.page.set_viewport_size({"width": 1440, "height": 900})
        self.look_up("octocat")
        expect(self.page.locator("#result")).to_be_visible(timeout=90_000)
        self.wait_until(self.page, "document.getAnimations().length === 0")
        card, pet_card = (self.page.locator(picture).bounding_box() for picture in ("#card", "#pet"))
        self.assertEqual((card["width"], pet_card["width"]), (480, 640))
        self.assertGreaterEqual(pet_card["x"], card["x"] + card["width"])
        self.assertLess(pet_card["y"], card["y"] + card["height"])

    def test_starts_with_the_owners_whole_board_and_spends_no_lookup(self):
        self.github.published = "all"
        for width in (320, 1440):
            with self.subTest(width=width):
                page = self.context.new_page()
                page.set_viewport_size({"width": width, "height": 900})
                page.goto(self.url)
                expect(page.locator("#who")).to_have_text("For example, @wikiepeidia right now")
                expect(page.locator("#grade")).to_have_text("Rank B, Emerald")
                board = pet.board("B", 50.0, COUNTS, self.github.xp, owner_visit=True)
                self.assertEqual(board["feed"], "+5 to +15 XP")
                self.assertEqual(board["code"], "Up to +3,000 XP / 1K lines")
                for cell, text in {"level-bonus": board["level_bonus"], "multiplier": board["total_multiplier"],
                                   "decay": board["decay"], "lines-bonus": board["lines_bonus"],
                                   "feed": board["feed"], "play": board["play"], "code": board["code"],
                                   "n-commits": board["counts"][0], "n-followers": board["counts"][5]}.items():
                    expect(page.locator(f"#{cell}")).to_have_text(text)
                expect(page.locator("#notes")).to_contain_text("Owner visits pay the raw roll only")
                for picture in ("img#card", "img#pet"):
                    self.assertTrue(page.locator(picture).evaluate("image => image.decode().then(() => image.naturalWidth > 0)"))
                self.assertEqual(page.evaluate("document.documentElement.scrollWidth"), width)
        self.assertEqual(self.github.github_calls(), [])  # opening the page asks GitHub's API nothing
        page.get_by_label("GitHub username").fill("octocat")
        page.get_by_role("button", name="Show my rank").click()
        expect(page.locator("#result")).to_have_attribute("aria-busy", "true")
        expect(page.locator("#who")).to_have_text("@octocat", timeout=90_000)

    def test_owners_board_waits_for_its_numbers(self):
        self.github.published = True  # the pet's bot hasn't saved a board yet
        page = self.open()
        expect(page.locator("img#card")).to_be_visible()
        self.assertEqual([page.locator(cell).text_content() for cell in ("#grade", "#level-bonus", "#multiplier", "#decay", "#lines-bonus", "#feed", "#code", "#n-stars")], ["–"] * 8)
        self.assertEqual(page.errors, [])

    def test_failed_lookup_goes_back_to_the_owners_board(self):
        self.github.published = "all"
        example = "For example, @wikiepeidia right now"
        page = self.open()
        expect(page.locator("#who")).to_have_text(example)
        self.github.status = 404
        for before in "the example stays", "somebody's cards make way for it":
            with self.subTest(before):
                page.get_by_label("GitHub username").fill("nobody-here")
                page.get_by_role("button", name="Show my rank").click()
                expect(page.locator("#status")).to_contain_text("No GitHub user has that name")
                expect(page.locator("#who")).to_have_text(example)
                expect(page.locator("#result")).to_be_visible()
                expect(page.locator("#result")).to_have_attribute("aria-busy", "false")
            self.github.status = 200
            page.get_by_label("GitHub username").fill("octocat")
            page.get_by_role("button", name="Show my rank").click()
            expect(page.locator("#who")).to_have_text("@octocat", timeout=90_000)
            self.github.status = 404

    def test_counter_reads_anywhere_but_only_the_real_page_adds(self):
        self.github.uses = 1339
        rolled = """[...document.querySelectorAll(".odo i")].map((strip) => strip.style.getPropertyValue("--n") % 10).join("")"""
        for address, after in ((self.url, "001339"), ("https://wikiepeidia.github.io/wikiepeidia/", "001340")):
            with self.subTest(address=address):
                page = self.open(context=self.new_context("en-US"))
                page.goto(address)
                expect(page.locator("#uses .sr")).to_have_text("Ranks checked here: 1,339")
                page.get_by_label("GitHub username").fill("octocat")
                page.get_by_role("button", name="Show my rank").click()
                expect(page.locator("#result")).to_be_visible(timeout=90_000)
                self.wait_until(page, f"{rolled} === '{after}'")
                page.reload()  # the saved answer isn't a new lookup
                expect(page.locator("#result")).to_be_visible(timeout=90_000)
                self.assertEqual(self.github.uses, int(after))
        self.assertFalse([url for url in self.github.calls if "abacus" in url and "octocat" in url])

    def test_counter_ignores_a_lookup_that_was_never_drawn(self):
        self.github.uses, self.github.offline = 7, ("cdn.jsdelivr.net",)
        self.page.goto("https://wikiepeidia.github.io/wikiepeidia/?user=octocat")
        expect(self.page.locator("#status")).to_contain_text("The card drawer didn't load", timeout=90_000)
        self.assertEqual(self.github.uses, 7)
        self.github.offline = ()
        for _ in "once the cards do appear it counts", "but only once":
            self.page.reload()
            expect(self.page.locator("#uses .sr")).to_have_text("Ranks checked here: 8", timeout=90_000)
            expect(self.page.locator("#result")).to_be_visible(timeout=90_000)
            self.assertEqual(self.github.uses, 8)

    def test_published_cards_cannot_run_code(self):
        self.github.published, self.github.poison = True, '<image href="data:," onerror="window.ran = true"/>'
        page = self.open(context=self.new_context("vi-VN"))
        expect(page.locator("#result")).to_be_visible()
        page.wait_for_timeout(500)
        self.assertIsNone(page.evaluate("window.ran"))

    def test_no_counter_when_its_service_is_down(self):
        self.github.offline = ("abacus",)
        page = self.open()
        self.assertEqual(page.errors, [])
        expect(page.locator("#uses")).to_be_hidden()

    def test_second_person_replaces_the_first(self):
        self.look_up("octocat")
        expect(self.page.locator("#who")).to_have_text("@octocat", timeout=90_000)
        first = self.page.locator("#card").get_attribute("src")
        self.github.user |= {"login": "newbie", "followers": 0}
        self.look_up("newbie")
        expect(self.page.locator("#who")).to_have_text("@newbie", timeout=90_000)
        expect(self.page.locator("#card")).to_have_attribute("alt", re.compile("@newbie"))
        self.assertNotEqual(self.page.locator("#card").get_attribute("src"), first)
        self.assertTrue(self.page.url.endswith("?user=newbie"))

    def test_outages_are_explained_and_a_retry_works(self):
        # The card drawer goes first: any lookup starts loading it, and once loaded it can't be taken offline
        for offline, message in (("cdn.jsdelivr.net", "The card drawer didn't load"), ("api.github.com", "Couldn't reach GitHub")):
            with self.subTest(offline=offline):
                self.github.offline = (offline,)
                self.page.evaluate("sessionStorage.clear()")  # or the second lookup wouldn't ask GitHub
                self.look_up("octocat")
                expect(self.page.locator("#status")).to_contain_text(message, timeout=90_000)
                expect(self.page.locator("#result")).to_be_hidden()
                expect(self.page.locator("#go")).to_be_enabled()
        self.github.offline = ()
        self.page.reload()  # browsers may remember a module that failed to load until the page is reloaded
        self.look_up("octocat")
        expect(self.page.locator("#result")).to_be_visible(timeout=90_000)

    def test_lost_requests_are_sent_once_more(self):
        self.github.lossy = True
        self.look_up("octocat")
        expect(self.page.locator("#n-commits")).to_have_text(f"{COUNTS[0]:,}", timeout=90_000)
        self.assertEqual({self.github.calls.count(url) for url in self.github.github_calls()}, {2})

    def test_a_stalled_request_gives_up(self):
        self.page.add_init_script("""const timeout = AbortSignal.timeout.bind(AbortSignal);
            AbortSignal.timeout = (ms) => timeout(ms / 60);""")
        self.page.reload()
        self.github.stalled = "search/issues"
        self.look_up("octocat")
        expect(self.page.locator("#status")).to_contain_text("Couldn't reach GitHub", timeout=15_000)
        expect(self.page.locator("#go")).to_be_enabled()

    def test_stalled_translations_leave_the_page_in_english(self):
        self.github.stalled = "translations.json"
        context = self.new_context("vi-VN")
        context.add_init_script("""const timeout = AbortSignal.timeout.bind(AbortSignal);
            AbortSignal.timeout = (ms) => timeout(ms / 20);""")
        page = self.open(context=context)
        expect(page.locator("#quota")).to_contain_text("3 lookups left")

    def test_a_slow_card_drawer_gets_all_the_time_it_needs(self):
        # It gives up after 8 seconds of silence here instead of a minute, and the download takes 10
        self.page.add_init_script("""const later = setTimeout, plain = fetch;
            window.setTimeout = (run, ms, ...args) => later(run, ms === 60_000 ? 8000 : ms, ...args);
            window.fetch = async (url, options) => {
              const response = await plain(url, options);
              if (!String(url).includes("python_stdlib")) return response;
              const bytes = new Uint8Array(await response.arrayBuffer()), part = Math.ceil(bytes.length / 12);
              let at = 0;
              return new Response(new ReadableStream({ pull: (out) => new Promise((done) => later(() => {
                if (at < bytes.length) out.enqueue(bytes.slice(at, at += part)); else out.close();
                done();
              }, 800)) }), { headers: { "content-type": "application/zip" } });
            };""")
        self.page.reload()
        self.page.evaluate("""() => { window.bars = [];
            const look = () => { const bar = document.getElementById("load"); if (!bar.hidden) bars.push(bar.value); requestAnimationFrame(look); };
            look(); }""")
        self.look_up("octocat")
        expect(self.page.locator("#result")).to_be_visible(timeout=90_000)
        bars = self.page.evaluate("bars")
        self.assertEqual(bars, sorted(bars))
        self.assertGreater(len(set(bars)), 4)  # it moves
        self.assertAlmostEqual(bars[-1], 1, delta=.01)  # and ends full, so the size in app.js is right
        expect(self.page.locator("#load")).to_be_hidden()

    def test_changed_card_drawer_code_never_runs(self):
        for name in ("pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"):
            with self.subTest(name=name):
                self.github.tampered = f"full/{name}"
                page = self.open("?user=octocat", self.new_context("en-US"))
                expect(page.locator("#status")).to_contain_text("The card drawer didn't load", timeout=60_000)
                self.assertFalse(page.evaluate("'hacked' in window"))
                expect(page.locator("#result")).to_be_hidden()

    def test_a_stalled_card_drawer_gives_up(self):
        self.page.add_init_script("""const later = setTimeout;
            window.setTimeout = (run, ms, ...args) => later(run, ms === 60_000 ? 500 : ms, ...args);""")
        self.page.reload()
        self.github.stalled = "cdn.jsdelivr.net"
        self.look_up("octocat")
        expect(self.page.locator("#status")).to_contain_text("The card drawer didn't load")
        expect(self.page.locator("#go")).to_be_enabled()

    def test_screen_readers_hear_the_result(self):
        self.look_up("octocat")
        expect(self.page.locator("#result")).to_be_visible(timeout=90_000)
        expect(self.page.get_by_role("status")).to_have_text(f"@octocat: {pa.readme_rank(*COUNTS)} · README rank")
        self.assertLessEqual(self.page.locator("#status").bounding_box()["height"], 1)  # but nobody sees it
        self.look_up("not a name")
        expect(self.page.locator("#status")).to_contain_text("GitHub usernames use")
        self.assertGreater(self.page.locator("#status").bounding_box()["height"], 10)

    def test_huge_account_and_missing_pet_are_labelled(self):
        self.github.commits = {"total_count": 484_000_000, "incomplete_results": True}
        self.github.pet, self.github.partial = False, True
        self.look_up("octocat")
        expect(self.page.locator("#notes")).to_contain_text("the commit count is an estimate", timeout=90_000)
        expect(self.page.locator("#notes")).to_contain_text("every PR, issue and review")
        expect(self.page.locator("#notes")).to_contain_text("newly hatched pet")
        expect(self.page.locator("#n-commits")).not_to_have_text("484,000,000")

    def test_the_whole_page_speaks_the_visitors_language(self):
        texts = """[...document.querySelectorAll("main *")].flatMap((e) => [...e.childNodes])
                   .filter((n) => n.nodeType === 3 && !n.parentElement.closest("noscript, code")).map((n) => n.data.trim()).filter(Boolean)"""
        english = set(self.page.evaluate(texts))
        same = {"#", "Rank", "Contributions", "Public", "\n".join("01234567890123456789"), "Commits", "Pull requests", "Issues", "@wikiepeidia", "github-contributions-api", "← wikiepeidia.github.io", "🍖", "🎾", "🍝", "🐾", "·"}
        for locale, button, number in (("vi-VN", "Xem hạng", "2.560"), ("fr-CA", "Voir mon rang", "2\u202f560"),
                                       ("zh-TW", "查看等级", "2,560"), ("pt-BR", "Ver o meu rank", "2560")):
            with self.subTest(locale=locale):
                page = self.open("?user=octocat", self.new_context(locale))
                expect(page.locator("#result")).to_be_visible(timeout=90_000)
                expect(page.locator("#go")).to_have_text(button)
                expect(page.locator("#n-commits")).to_have_text(number)
                self.assertEqual(english & set(page.evaluate(texts)) - same, set())
                self.assertEqual(page.evaluate("document.documentElement.scrollWidth <= innerWidth"), True)
                self.assertEqual(page.errors, [])

    def test_other_languages_get_english(self):
        page = self.open(context=self.new_context("de-DE"))
        expect(page.locator("#go")).to_have_text("Show my rank")
        self.assertEqual(page.locator("html").get_attribute("lang"), "en")

    def test_small_numbers_get_real_names_and_huge_ones_keep_theirs(self):
        numbers = ["×1.3 Million", "+1 Million XP", "2.5 Billion", "3 Trillion", "7.2 Quadrillion", "+999 Millillion", "×889.0", "@user1,234", "9 Sep 2018"]
        for locale, wanted in (
                ("vi-VN", ["×1,3 triệu", "+1 triệu XP", "2,5 tỷ", "3 nghìn tỷ", "7,2 triệu tỷ", "+999 Millillion", "×889,0"]),
                ("fr-FR", ["×1,3 million", "+1 million XP", "2,5 milliards", "3 billions", "7,2 billiards", "+999 Millillion", "×889,0"]),
                ("zh-CN", ["×130万", "+100万 XP", "25亿", "3万亿", "7,200万亿", "+999 Millillion", "×889.0"]),
                ("pt-PT", ["×1,3 milhões", "+1 milhão XP", "2,5 mil milhões", "3 biliões", "7,2 mil biliões", "+999 Millillion", "×889,0"])):
            with self.subTest(locale=locale):
                page = self.open(context=self.new_context(locale))
                found = page.evaluate("async (all) => { const { tr } = await import('./i18n.js'); return all.map(tr); }", numbers)
                self.assertEqual(found[:7], wanted)
                self.assertNotIn("Sep 2018", found[8])

    def test_cards_are_fully_translated_and_still_fit(self):
        cards = []
        with tempfile.TemporaryDirectory() as folder, contextlib.chdir(folder), contextlib.redirect_stdout(io.StringIO()):
            Path("images").mkdir()
            joined = TODAY - timedelta(400)
            # Each grade with another streak: none, in progress, tied, a record, and quiet, busy and burning months
            histories = [{}, {TODAY: 3}, {TODAY - timedelta(n): 1 + n % 5 for n in range(27)},
                         {TODAY - timedelta(n): 2 for n in (*range(1, 4), *range(20, 23))},
                         {TODAY - timedelta(n): 1 for n in (*range(2), *range(40, 60))}]
            growing = [[int(median * 1.3 ** step / 20) for median in (1000, 50, 25, 2, 50, 10)] for step in range(60)]
            levels = list({pa.readme_rank(*counts): counts for counts in growing}.values())
            self.assertEqual({pa.readme_rank(*counts) for counts in levels}, set(pa.TIERS))
            for i in range(45):
                counts = levels[i % 9]
                pa.render_rank_streak(histories[i % 5], joined, TODAY, pa.readme_rank(*counts), counts)
                cards.append(Path("images", "metrics-activity.svg").read_text(encoding="utf8"))
            # S takes a mix, one more stat, or nothing at all (the hidden card)
            for counts in ((52058, 865, 181, 926, 84019, 14993), (1154238, 3716, 1814, 3414, 47467, 92748),
                           (239426, 2582, 4719, 4539, 1091240, 84781)):
                pa.render_rank_streak(histories[1], joined, TODAY, "S", counts)
                cards.append(Path("images", "metrics-activity.svg").read_text(encoding="utf8"))
            # A box of four with two rates, and no daily history
            # Some that are enough alone, or just one, and a quest for the rest
            for counts in ((2189, 1952, 44, 239, 448, 136), (2000, 100, 50, 20, 200, 40), (12_345, None, None, None, 1184, None),
                           (2645, 59, 29, 60, 21, 2), (10, 0, 0, 0, 0, 0), (900, 60, 10, 5, 40, 20)):
                pa.render_rank_streak(None, joined, TODAY, None if None in counts else pa.readme_rank(*counts), counts)
                cards.append(Path("images", "metrics-activity.svg").read_text(encoding="utf8"))
            # Every line of the streak pill, in the pill it gets
            for line in STREAK_LINES:
                with patch.object(pa, "streak_status", return_value=line.format(n="12" if "years" in line else "123")):
                    pa.render_rank_streak(histories[1], joined, TODAY, "B", levels[3])
                cards.append(Path("images", "metrics-activity.svg").read_text(encoding="utf8"))
        now = time.time()
        for start, _, name in pet.STAGES:
            if name in pet.NATIVE_STAGES:
                continue  # native country stages stay untranslated on purpose (verified in test_native_country_stages)
            state = json.loads(json.dumps(pet.NEW_PET)) | {"xp": 10 * start * start, "owner": "octocat", "rank": "B", "score": 50.0}
            pet.apply(state, "octocat", "feed", now, ("B", 50.0, COUNTS, "full"))
            cards += [pet.render(state, now + hours * 3600) for hours in (0, 10, 30, 100)]  # full to starving
        cards.append(pet.render(json.loads(json.dumps(pet.NEW_PET)), now))  # nobody has fed it yet
        # Full 10-visitor Recent + Top 10 crossfade board with dates must translate and fit too
        board_state = json.loads(json.dumps(pet.NEW_PET)) | {"xp": 1_846_901, "owner": "octocat", "rank": "B", "score": 50.0}
        for i in range(10):
            pet.apply(board_state, f"dev{i}", "code", now - (10 - i) * 60, ("S" if i == 0 else "B+", 10.0, COUNTS, "full"), code=100 + i * 50)
        cards.append(pet.render(board_state, now))
        # Every decay & boost meter label must translate and fit too
        for idle_days in (0, 1, 3, 5, 10):
            dec_state = json.loads(json.dumps(pet.NEW_PET)) | {"xp": 1_846_901, "owner": "octocat", "rank": "B", "score": 50.0,
                                                               "last_fed": now, "decay": 0, "active_day": pet.utc_day(now) - (idle_days + 1 if idle_days else 0)}
            cards.append(pet.render(dec_state, now))
        for power, streak in ((2, 1), (6, 0), (7, 2), (22, 5), (47, 10), (147, 30), (342, 69),
                              (497, 100), (1822, 365), (4997, 1_000), (5 * 10**6, 1_000_000), (5 * 10**14, 10**14)):
            boost_state = json.loads(json.dumps(pet.NEW_PET)) | {"xp": 1_846_901, "owner": "octocat", "rank": "B", "score": 50.0,
                                                                 "last_fed": now, "decay": -power, "streak": streak, "active_day": pet.utc_day(now)}
            cards.append(pet.render(boost_state, now))
        for lines in ([0, 0], [1, 0], [900, 100], [6_520_490, 2_179_800], [500, 500], [300, 700], [100, 900],
                      [10**15, 10**15], [999 * 10**3004, 10**3004]):
            lines_state = json.loads(json.dumps(pet.NEW_PET)) | {"xp": 1_846_901, "owner": "octocat", "rank": "B", "score": 50.0,
                                                                 "last_fed": now, "decay": -2, "active_day": pet.utc_day(now), "lines": lines}
            cards.append(pet.render(lines_state, now))
        for badge_map in ({"yolo": 1},
                          {"pair-extraordinaire": 2, "pull-shark": 2, "quickdraw": 1, "yolo": 1},
                          {"pair-extraordinaire": 4, "pull-shark": 4, "starstruck": 4, "galaxy-brain": 4,
                           "public-sponsor": 1, "arctic-code-vault-contributor": 1, "mars-2020-contributor": 1, "yolo": 1}):
            badge_state = json.loads(json.dumps(pet.NEW_PET)) | {"xp": 1_846_901, "owner": "octocat", "rank": "B", "score": 50.0,
                                                                 "last_fed": now, "decay": -2, "active_day": pet.utc_day(now),
                                                                 "lines": [6_520_490, 2_179_800], "badges": badge_map}
            cards.append(pet.render(badge_state, now))
        # Expanding Infinite Scaled Cycles (★2, ★4, ★6, ★8) on long stage names must translate cleanly & never overlap the pill
        for cyc_lv in (10**12, 10**36 - 1, 10**84, 10**372, 10**3060 - 1):
            cyc_state = json.loads(json.dumps(pet.NEW_PET)) | {"xp": 10 * cyc_lv * cyc_lv, "owner": "octocat", "rank": "S", "score": 1.0,
                                                               "last_fed": now, "decay": -2, "active_day": pet.utc_day(now)}
            cards.append(pet.render(cyc_state, now))
        # What app.js itself builds around a name or a number
        spoken = {"@octocat's README rank card: grade B, Emerald", "The README pet after a feed from @octocat: +1 to +2 XP",
                  "@octocat: Rank unknown · README rank", "@octocat's README rank card: rank unknown", "The README pet right now",
                  "@octocat: B · README rank", "Rank B+, Platinum", "+1 to +2 XP", "at least +1 to +2 XP", "at least ×2.2", "Ranks checked here: 1,234",
                  "@wikiepeidia's README rank card", "@wikiepeidia's README pet", "For example, @wikiepeidia right now",
                  "@oldcat doesn't exist any more. GitHub sends its old links to @octocat.",
                  "@octocat is so busy that GitHub needs a while for all those years. Up to a minute…",
                  "Wait 0:25", "1 lookup left. More in 0:25.", "2 lookups left. More in 0:25.",
                  "3 lookups left. GitHub limits how many you get per minute.", "Reading @octocat's public GitHub activity…",
                  "You've used GitHub's free lookups for now. More in 0:25.", "GitHub answered with an error (500). Try again in a minute."}
        texts = sorted(spoken.union(*map(card_texts, cards)))
        read = """async ([texts, cards]) => {
            const { tr, translateCard } = await import("./i18n.js");
            const tight = [];
            for (const card of cards) {
              const root = new DOMParser().parseFromString(translateCard(card), "image/svg+xml").documentElement;
              const probe = document.body.appendChild(document.createElement("div"));
              probe.attachShadow({mode: "open"}).append(root);
              const cpill = root.querySelector(".cycle-pill");
              if (cpill) {
                const nameEl = root.querySelector(".name");
                const ctxt = root.querySelector(".cycle-txt");
                const nr = nameEl.getBoundingClientRect(), pr = cpill.getBoundingClientRect(), tr2 = ctxt.getBoundingClientRect();
                if (nr.right + 4 > pr.left || tr2.left < pr.left + 2 || tr2.right > pr.right - 2) {
                  tight.push(["Cycle pill overlap or overflow", nameEl.textContent, ctxt.textContent]);
                }
              }
              const status = root.querySelector(".decay-status");
              if (status) {
                const label = status.previousElementSibling.getBoundingClientRect();
                const value = status.getBoundingClientRect();
                const track = status.nextElementSibling.getBoundingClientRect();
                if (label.right + 8 > value.left || Math.max(label.bottom, value.bottom) > track.top ||
                    Math.abs(value.right - track.right) > 1 || Math.abs(label.left - track.left) > 1) {
                  tight.push(["Decay meter overlap or misalignment", status.textContent]);
                }
              }
              const lstatus = root.querySelector(".lines-status");
              if (lstatus) {
                const label = lstatus.previousElementSibling.getBoundingClientRect();
                const value = lstatus.getBoundingClientRect();
                const diff = root.querySelector(".lines-diff").getBoundingClientRect();
                const total = root.querySelector(".lines-total").getBoundingClientRect();
                if (label.right + 8 > value.left || diff.right + 8 > total.left ||
                    Math.abs(value.right - total.right) > 1 || Math.abs(label.left - diff.left) > 1) {
                  tight.push(["Code lines strip overlap or misalignment", lstatus.textContent]);
                }
              }
              for (const text of root.querySelectorAll("text[textLength]")) {
                const room = Number(text.getAttribute("textLength"));
                text.removeAttribute("textLength");
                const needed = text.getBoundingClientRect().width;
                if (room / needed < .7) tight.push([text.textContent, Math.round(room), Math.round(needed)]);
              }
              probe.remove();
            }
            return [texts.filter((text) => tr(text) === text), tight];
        }"""
        # The same in that language on purpose: "+12 commits", "999 Millillion", "Top 5.0%", "Bronze", "Bug"…
        same = re.compile(r"\d{2}/\d{2}(/\d{4})?|\d{4}|[+×★]?[\d,.]+( [A-Z][a-z]+llion)?( (PRs?|commits?|issues?|reviews?|XP))?|Top [\d.]+%|Bug|INFERNO|meh|Commits|Issues|Pull requests|"
                          + "|".join(rf"{re.escape(name)}( · level .+)?" for name in pet.ICONS))
        for locale in ("vi-VN", "fr-FR", "zh-CN", "pt-PT"):
            with self.subTest(locale=locale):
                page = self.open(context=self.new_context(locale))
                unchanged, tight = page.evaluate(read, [texts, cards])
                self.assertEqual([text for text in unchanged if not same.fullmatch(text)], [])
                # A bare number, or one with an idle-game name, is squeezed just as hard in English
                own = re.compile(r"[A-Z][a-z]+illion|^[+×]?[\d.,\s]+\D{0,12}$")
                self.assertEqual([entry for entry in tight if not own.search(entry[0])], [])

    def test_pet_shows_its_icon(self):
        self.github.xp = 10 * 3_142_023 ** 2
        self.look_up("octocat")
        expect(self.page.locator("#result")).to_be_visible(timeout=90_000)
        svg = self.page.evaluate("fetch(document.querySelector('#pet').src).then((response) => response.text())")
        self.assertIn('<image class="pet"', svg)

    def test_pet_xp_past_javascripts_numbers(self):
        self.github.xp = 10 ** 400  # JavaScript reads this as Infinity
        self.look_up("octocat")
        expect(self.page.locator("#result")).to_be_visible(timeout=90_000)
        expect(self.page.locator("#feed")).to_contain_text("illion")

    def test_missing_calendar_hides_the_card_but_keeps_the_rank(self):
        self.github.calendar = False
        self.look_up("octocat")
        expect(self.page.locator("#result")).to_be_visible(timeout=90_000)
        expect(self.page.locator("#card")).to_be_visible()
        expect(self.page.locator("#notes")).to_contain_text("daily contribution data didn't load")
        expect(self.page.locator("#grade")).to_contain_text(f"Rank {pa.readme_rank(*COUNTS)},")

    def test_refused_commit_search_never_costs_the_lookup(self):
        self.github.refuse_commits = True
        self.look_up("octocat")
        expect(self.page.locator("#who")).to_have_text("@octocat", timeout=90_000)
        expect(self.page.locator("#card")).to_be_visible()
        expect(self.page.locator("#notes")).to_contain_text("worked out from the daily contributions")
        days = sum(n % 7 for n in range(400))
        expect(self.page.locator("#n-commits")).to_have_text(f"{max(0, days - sum(COUNTS[1:4])):,}")

    def hole(self, gone, *broken):
        self.github.broken = broken
        self.look_up("octocat")
        expect(self.page.locator(f"#n-{gone}")).to_have_text("–", timeout=90_000)
        expect(self.page.locator("#go")).to_be_enabled()
        expect(self.page.locator("#notes")).to_contain_text("GitHub didn't answer for the counts shown as –")
        expect(self.page.locator("#n-followers")).to_have_text("30")
        expect(self.page.locator("#grade")).to_have_text("Rank unknown")  # it would be a guess
        for cell in ("rank-part", "stats-part", "multiplier", "feed", "play"):
            expect(self.page.locator(f"#{cell}")).to_have_text(re.compile(r"^at least [×+]\d"))
        expect(self.page.locator("img#card")).to_have_attribute("alt", "@octocat's README rank card: rank unknown")
        expect(self.page.locator("#pet-title")).to_have_text("Estimate from the known stats")
        expect(self.page.locator("img#pet")).to_have_attribute("alt", "The README pet right now")
        expect(self.page.locator("#status")).to_have_text("@octocat: Rank unknown · README rank")

    # One test for each, so they can run at the same time
    def test_missing_issues_mean_no_rank(self):
        self.hole("issues", "type:issue")

    def test_missing_reviews_mean_no_rank(self):
        self.hole("reviews", "reviewed-by")

    def test_missing_stars_mean_no_rank(self):
        self.hole("stars", "/repos", "search/repositories")

    def test_missing_prs_and_commits_mean_no_rank_until_the_next_try(self):
        self.hole("prs", "author:octocat+type:pr", "search/commits", "jogruber")
        expect(self.page.locator("#n-commits")).to_have_text("–")  # no history to work them out from
        self.github.broken = ()
        self.look_up("octocat")  # a hole isn't kept: the next try asks again
        expect(self.page.locator("#pet-title")).to_have_text("The pet, if you interact with it", timeout=90_000)
        expect(self.page.locator("#n-prs")).to_have_text(f"{COUNTS[1]:,}", timeout=90_000)
        expect(self.page.locator("#notes")).to_be_empty()

    def test_nonsense_commit_count_is_never_shown_without_a_history(self):
        self.github.commits, self.github.calendar = {"total_count": 484_000_000, "incomplete_results": True}, False
        self.look_up("octocat")
        expect(self.page.locator("#n-prs")).to_have_text(f"{COUNTS[1]:,}", timeout=90_000)
        expect(self.page.locator("#n-commits")).to_have_text("–")

    def test_repository_list_that_fails_is_topped_up_with_the_most_starred(self):
        self.github.user["public_repos"], self.github.broken, self.github.top = 250, ("&page=2",), [100, 50]
        self.look_up("octocat")
        expect(self.page.locator("#n-stars")).to_have_text("174", timeout=90_000)  # two lists of 12, and those
        expect(self.page.locator("#notes")).to_have_text("Not every repository could be loaded, so there may be more stars than counted here.")

    def test_half_a_star_count_is_not_passed_off_as_all_of_it(self):
        self.github.user["public_repos"], self.github.broken = 250, ("&page=2",)  # and the search for the most starred fails too
        self.look_up("octocat")
        expect(self.page.locator("#n-stars")).to_have_text("–", timeout=90_000)
        expect(self.page.locator("#grade")).to_have_text("Rank unknown")

    def test_more_than_a_thousand_repositories_still_count_the_most_starred(self):
        self.github.user["public_repos"], self.github.top = 1032, [5000]
        self.look_up("octocat")
        expect(self.page.locator("#n-stars")).to_have_text("5,120", timeout=90_000)
        self.assertEqual(sum("/repos?" in url for url in self.github.calls), 10)

    def test_busy_account_gets_its_history_year_by_year(self):
        this_year = date.today().year
        self.github.slow_years = {"all": 9, str(this_year): 1, str(this_year - 1): 2}
        self.look_up("octocat")
        expect(self.page.locator("#status")).to_contain_text("is so busy")
        expect(self.page.locator("#who")).to_have_text("@octocat", timeout=90_000)
        expect(self.page.locator("#card")).to_be_visible()
        expect(self.page.locator("#notes")).to_be_empty()
        self.assertIn("6 day", self.page.evaluate("fetch(document.querySelector('img#card').src).then((answer) => answer.text())"))  # every 7th day is empty

    def test_history_that_never_came_is_all_the_next_try_asks_for(self):
        self.github.calendar = False
        self.look_up("octocat")
        expect(self.page.locator("#notes")).to_contain_text("daily contribution data didn't load", timeout=90_000)
        calls = len(self.github.github_calls())
        self.github.calendar = True
        self.look_up("octocat")
        expect(self.page.locator("#card")).to_be_visible(timeout=90_000)
        expect(self.page.locator("#notes")).to_be_empty()
        self.assertEqual(len(self.github.github_calls()), calls)  # GitHub already gave the counts

    def test_two_server_errors_in_a_row_are_tried_again(self):
        self.github.hiccups = ["/users/octocat"] * 2 + ["type:pr"] * 2
        self.look_up("octocat")
        expect(self.page.locator("#who")).to_have_text("@octocat", timeout=90_000)
        expect(self.page.locator("#n-stars")).to_have_text("12")

    def test_old_name_of_a_renamed_account_finds_the_new_one(self):
        self.github.renamed = {"oldcat/oldcat.github.io": "octocat"}
        self.github.missing = "/users/oldcat"
        self.look_up("oldcat")
        expect(self.page.locator("#who")).to_have_text("@octocat", timeout=90_000)
        expect(self.page.locator("#notes")).to_have_text("@oldcat doesn't exist any more. GitHub sends its old links to @octocat.")
        self.assertTrue(self.page.url.endswith("?user=octocat"))
        calls = len(self.github.github_calls())
        self.page.reload()  # the address has the new name now, and the answer is saved under both
        expect(self.page.locator("#who")).to_have_text("@octocat", timeout=90_000)
        expect(self.page.locator("#notes")).to_be_empty()
        self.assertEqual(len(self.github.github_calls()), calls)

    def history(self, answer):
        """Every request for the daily history goes to answer(route, year or "", how many came before it)."""
        asked = []
        def handle(route):
            year = route.request.url.partition("?y=")[2]
            asked.append(year)
            answer(route, year, asked.count(year) - 1)
        self.page.route(re.compile("jogruber"), handle)
        return asked

    def test_one_lost_year_is_asked_for_again(self):
        lost = str(date.today().year - 1)
        self.history(lambda route, year, before: route.fulfill(status=504, headers={"access-control-allow-origin": "*"}, json={}) if not year
                     else route.abort("connectionreset") if year == lost and not before else route.fallback())
        self.look_up("octocat")
        expect(self.page.locator("#who")).to_have_text("@octocat", timeout=90_000)
        expect(self.page.locator("#notes")).to_be_empty()

    def test_blocked_history_service_is_asked_once(self):
        asked = self.history(lambda route, year, before: route.abort())  # an ad blocker, say
        self.look_up("octocat")
        expect(self.page.locator("#notes")).to_contain_text("daily contribution data didn't load", timeout=90_000)
        self.assertEqual(asked, [""])

    def test_hanging_history_service_goes_year_by_year(self):
        self.page.add_init_script("const timeout = AbortSignal.timeout.bind(AbortSignal); AbortSignal.timeout = (ms) => timeout(ms / 10);")
        self.page.reload()
        self.history(lambda route, year, before: route.fallback() if year else None)
        self.look_up("octocat")
        expect(self.page.locator("#who")).to_have_text("@octocat", timeout=90_000)
        expect(self.page.locator("#notes")).to_be_empty()

    def test_history_that_cannot_be_complete_any_more_stops_at_once(self):
        self.github.user["created_at"] = "2008-01-01T00:00:00Z"
        # 404: the service will never have them
        asked = self.history(lambda route, year, before: route.fulfill(status=404 if year else 504, headers={"access-control-allow-origin": "*"}, json={}))
        self.look_up("octocat")
        expect(self.page.locator("#notes")).to_contain_text("daily contribution data didn't load", timeout=90_000)
        self.assertLessEqual(len(asked), 5)

    def test_hidden_account_counts_the_same_where_commits_are_refused(self):
        self.github.refuse_commits = True
        self.page.route(re.compile("search/issues"), lambda route: route.fulfill(status=422, headers={"access-control-allow-origin": "*"}, json={}))
        self.look_up("octocat")
        expect(self.page.locator("#n-commits")).to_have_text("–", timeout=90_000)
        expect(self.page.locator("#notes li")).to_have_text([re.compile("^GitHub hides this account from search"), re.compile("^The XP only counts the known stats")])
        expect(self.page.locator("#grade")).to_have_text("Rank unknown")
        calls = len(self.github.github_calls())
        self.look_up("octocat")  # asking again wouldn't help, so it costs nothing
        self.page.wait_for_timeout(1500)
        self.assertEqual(len(self.github.github_calls()), calls)

    def test_only_counts_roll_not_the_date(self):
        self.github.calendar = False
        self.page.evaluate("""() => { window.seen = new Set();
            const look = () => { const line = document.querySelector("#card ~ div")?.shadowRoot.querySelector(".date"); if (line) seen.add(line.textContent); requestAnimationFrame(look); };
            look(); }""")
        self.look_up("octocat")
        self.wait_until(self.page, "window.seen.size")
        self.page.wait_for_timeout(1000)
        self.assertEqual(self.page.evaluate("[...seen]"), ["On GitHub since 25 Jan 2024"])

    def test_millions_of_something_in_french_and_portuguese(self):
        for locale, texts in (("fr-FR", ["+1,2 million d'étoiles", "+12 étoiles"]),
                              ("pt-PT", ["+1,2 milhões de estrelas", "+12 estrelas"])):
            page = self.open(context=self.new_context(locale))
            said = page.evaluate("""async (texts) => { const { tr } = await import("./i18n.js"); return texts.map(tr); }""",
                                 ["+1.2 Million stars", "+12 stars"])
            self.assertEqual([text.replace("\u00a0", " ").replace("\u202f", " ") for text in said], texts)

    def test_bad_names_never_reach_github(self):
        for name in ("<img src=x>", "a/../b", "-dash", "a" * 40, "octo cat", "octo_cat", "đức", "🐾", "@", "a?b=c", "octocat%00", "octocat\u200b"):
            with self.subTest(name=name):
                self.look_up(name)
                expect(self.page.locator("#status")).to_contain_text("letters, numbers and hyphens")
        self.assertEqual(self.github.github_calls(), [])

    def test_unknown_user_after_a_real_one_leaves_nothing_behind(self):
        self.github.uses = 7
        self.look_up("octocat")
        expect(self.page.locator("#result")).to_be_visible(timeout=90_000)
        expect(self.page.locator("#status")).to_contain_text("README rank")
        counted = lambda: sum("abacus" in url and "/stream/" not in url for url in self.github.calls)  # noqa: E731
        before = counted()
        for name in ("nobody-here", "a" * 39, "0"):
            with self.subTest(name=name):
                self.github.status = 404
                self.look_up(name)
                expect(self.page.locator("#status")).to_contain_text("No GitHub user has that name")
                expect(self.page.locator("#result")).to_be_hidden()  # octocat's cards under that message would mislead
                expect(self.page.locator("#go")).to_be_enabled()
        self.assertEqual(counted(), before)  # only real ones count
        self.github.status = 200
        self.look_up("octocat")
        expect(self.page.locator("#result")).to_be_visible()

    def test_unknown_users_and_organizations_are_explained(self):
        self.github.status = 404
        self.look_up("nobody-here")
        expect(self.page.locator("#status")).to_contain_text("No GitHub user has that name")
        self.github.status = 200
        self.github.user["type"] = "Organization"
        self.look_up("github")
        expect(self.page.locator("#status")).to_contain_text("organization")
        expect(self.page.locator("#result")).to_be_hidden()

    def test_timer_blocks_lookups_until_github_allows_more(self):
        page = self.page
        page.clock.install()
        page.reload()
        self.github.status, self.github.headers = 403, {"x-ratelimit-remaining": "0"}
        self.look_up("octocat")
        expect(page.locator("#status")).to_contain_text("Try again when the timer runs out")
        button = page.locator("#go")
        expect(button).to_be_disabled()
        expect(button).to_have_text(re.compile(r"Wait 0:\d\d"))
        expect(page.locator("#quota")).to_contain_text("You've used GitHub's free lookups")

        calls = len(self.github.github_calls())
        page.reload()  # a refresh, another tab or a link straight to a user doesn't get around it
        expect(button).to_be_disabled()
        other = self.open("?user=octocat")
        expect(other.locator("#go")).to_be_disabled()
        expect(other.locator("#status")).to_contain_text("Try again when the timer runs out")
        self.assertEqual(len(self.github.github_calls()), calls)

        page.clock.fast_forward(60_000)
        expect(button).to_be_enabled()
        expect(button).to_have_text("Show my rank")

    def test_timer_starts_when_too_few_searches_are_left(self):
        self.github.left["issues"] = 2  # a lookup takes 3
        self.look_up("octocat")
        expect(self.page.locator("#result")).to_be_visible(timeout=90_000)
        self.page.get_by_label("GitHub username").fill("hubot")
        expect(self.page.locator("#go")).to_have_text(re.compile(r"Wait 0:\d\d"))
        expect(self.page.locator("#go")).to_be_disabled()
        calls = len(self.github.github_calls())
        self.look_up("Octocat")  # already answered, so it's free
        expect(self.page.locator("#status")).to_contain_text("@octocat")
        self.assertEqual(len(self.github.github_calls()), calls)

    def test_account_with_more_repositories_than_requests_left_gets_the_most_starred(self):
        self.github.user["public_repos"], self.github.left["core"], self.github.top = 1000, 9, [300, 20]  # needs 10 more requests
        self.look_up("octocat")
        expect(self.page.locator("#n-stars")).to_have_text("320", timeout=90_000)
        self.assertEqual([url for url in self.github.github_calls() if "/repos?" in url], [])

    def test_github_asking_for_a_pause_sets_the_timer(self):
        self.github.status, self.github.headers = 429, {"retry-after": "600"}
        self.look_up("octocat")
        expect(self.page.locator("#go")).to_have_text(re.compile(r"Wait (10:00|9:5\d)"))

    def test_a_pause_outlasts_parallel_answers(self):
        self.github.throttled = "type:issue"  # the review search after it succeeds
        self.look_up("octocat")
        expect(self.page.locator("#n-issues")).to_have_text("–", timeout=90_000)
        self.page.wait_for_timeout(1500)
        expect(self.page.locator("#go")).to_have_text(re.compile(r"Wait [5-9]:\d\d"))  # minutes, also on a slow machine: the other answer would ask for one at most

    def test_website_board_shows_pet_decay_and_dormant_state(self):
        today_day = pet.utc_day(PET_NOW)
        self.page.clock.set_fixed_time(PET_NOW)
        self.github.pet_extra = {"decay": 0, "active_day": today_day - 4}
        self.look_up("octocat")
        expect(self.page.locator("#result")).to_be_visible(timeout=90_000)
        expect(self.page.locator("#decay")).to_have_text("×0.7")
        expect(self.page.locator("#notes")).to_contain_text("activity decay")

        self.github.pet_extra = {
            "decay": -7, "streak": 2, "active_day": today_day - 1, "lines": [6_520_490, 2_179_800],
            "badges": {"pair-extraordinaire": 2, "pull-shark": 2, "quickdraw": 1, "yolo": 1},
        }
        boost_ctx = self.new_context("en-US")
        boost_ctx.clock.set_fixed_time(PET_NOW)
        boost_page = self.open("?user=octocat", boost_ctx)
        expect(boost_page.locator("#result")).to_be_visible(timeout=90_000)
        expect(boost_page.locator("#decay-label")).to_have_text("🔥 Pet streak")
        expect(boost_page.locator("#decay")).to_have_text("×1.95")
        expect(boost_page.locator("#lines-bonus")).to_have_text("×26.66")
        expect(boost_page.locator("#badges-bonus")).to_have_text("×8.50")
        status = boost_page.locator("#pet").evaluate("""async image => {
            const svg = await (await fetch(image.src)).text();
            const doc = new DOMParser().parseFromString(svg, "image/svg+xml");
            return [
                doc.querySelector(".decay-status").textContent,
                doc.querySelector(".lines-status").textContent,
                doc.querySelector(".badges-status"),
            ];
        }""")
        self.assertEqual(status, ["×1.95 · 2d Pet Streak", "×26.66 · Code bonus", None])
        expect(boost_page.locator("#notes")).to_contain_text("Pet Streak")

        self.github.pet_extra = {"decay": 0, "active_day": today_day - 11, "lines": [6_520_490, 2_179_800]}
        context = self.new_context("vi-VN")
        context.clock.set_fixed_time(PET_NOW)
        page = self.open("?user=octocat", context)
        expect(page.locator("#result")).to_be_visible(timeout=90_000)
        expect(page.locator("#decay-label")).to_have_text("Suy giảm thú cưng")
        expect(page.locator("#decay")).to_have_text("×0,0")
        expect(page.locator("#lines-bonus")).to_have_text("×26,66")
        expect(page.locator("#feed")).to_have_text("+0 đến +0 XP")
        expect(page.locator("#play")).to_have_text("+0 đến +0 XP")
        expect(page.locator("#notes")).to_contain_text("10 ngày")
        self.assertEqual(page.errors + boost_page.errors, [])

    def test_published_readme_cards_normalize_for_every_browser_locale(self):
        state = json.loads(json.dumps(pet.NEW_PET)) | {"xp": 44_755_200, "owner": "wikiepeidia", "rank": "B+", "score": 43.54,
                                                        "seen": [3191, 72, 30, 65, 26, 2], "decay": -2, "lines": [6_541_174, 2_182_221]}
        published_pet = pa.localize_svg_numbers(pet.render(state, PET_NOW))
        self.assertIn("×2.801", published_pet)
        self.assertIn("×1,21 · Boost", published_pet)
        self.assertIn("×26,76 · Code bonus", published_pet)
        for locale, expected in (
            ("en-US", ["×2,801", "×1.21 · Boost", "×26.76 · Code bonus", "+6,541,174 added"]),
            ("vi-VN", ["×2.801", "×1,21 · Tăng tốc", "×26,76 · Thưởng mã", "+6.541.174 thêm"]),
            ("zh-CN", ["×2,801", "×1.21 · 加成", "×26.76 · 代码加成", "+6,541,174 新增"]),
        ):
            with self.subTest(locale=locale):
                page = self.open(context=self.new_context(locale))
                out = page.evaluate("async (svg) => { const { translateCard } = await import('./i18n.js'); return translateCard(svg); }", published_pet)
                for piece in expected:
                    self.assertIn(piece, out)

    def test_leaderboard_paginates_searches_highlights_and_translates(self):
        t0 = pet.stamp_time("2026-10-25T12:00:00Z")
        board_map = pet.load_leaderboard()
        visits = []
        for i in range(120):
            login = "octocat" if i == 14 else f"visitor-{i:03d}"
            xp = 999 * 10**15_003 if i == 0 else (120 - i) * 10_000
            rank = "S" if i == 0 else "A+" if i == 1 else "B+"
            action = ("feed", "play", "code")[i % 3]
            treat = ("🍕", "🎾", "🍝")[i % 3]
            when = t0 + i * 60
            pet.record_leaderboard(board_map, login, xp, when, rank)
            visits.append({"login": login, "action": action, "when": when, "rank": rank, "xp": xp, "pure_xp": xp, "treat": treat})
        # Repeat latest visit from visitor-119 so Latest 3 spotlight proves it deduplicates distinct visitors
        visits.append({"login": "visitor-119", "action": "play", "when": t0 + 9_000, "rank": "B+", "xp": 555, "pure_xp": 555, "treat": "🎾"})
        self.github.leaderboard = pet.dump_leaderboard(board_map, t0 + 9999, top_visits=visits, recent_visits=visits)

        # Main page does NOT fetch pet-leaderboard.json, and links to /leaderboard/
        home = self.open(context=self.new_context("en-US"))
        expect(home.locator("#more-lb")).to_have_attribute("href", "leaderboard/")
        self.assertFalse(any("pet-leaderboard.json" in c for c in self.github.calls))

        # Dedicated /leaderboard/ page opens on Latest 1,000 tab with Latest 3 distinct visitors in spotlight (zero API calls)
        self.github.calls.clear()
        page = self.open("leaderboard/", context=self.new_context("en-US"))
        expect(page.locator("#lb-stats")).to_be_visible()
        expect(page.locator("#lb-stat-count")).to_have_text("121")
        expect(page.locator("#lb-stat-top")).to_have_text("+999 Quinmillillion XP")
        expect(page.locator("#lb-stat-updated")).to_have_text("25/10/2026")
        expect(page.locator("#lb-tab-recent")).to_have_attribute("aria-selected", "true")
        expect(page.locator("#lb-podium")).to_contain_text("Latest 3 visitors")
        expect(page.locator("#lb-podium .lb-pod")).to_have_count(3)
        expect(page.locator("#lb-podium .lb-pod-1")).to_contain_text("@visitor-119")
        expect(page.locator("#lb-podium .lb-pod-1 .lb-latest-tag")).to_have_text("Latest")
        # Distinct latest visitors: #2 is visitor-118 (not a duplicate of visitor-119)
        expect(page.locator("#lb-podium .lb-pod-2")).to_contain_text("@visitor-118")
        expect(page.locator("#lb-podium .lb-pod-3")).to_contain_text("@visitor-117")
        expect(page.locator("#lb-body tr")).to_have_count(50)
        expect(page.locator("#lb-summary")).to_have_text("Showing 1–50 of 121 visits")
        expect(page.locator("#lb-page")).to_have_text("Page 1 of 3")
        expect(page.locator("#lb-body tr").first).to_contain_text("#01")
        expect(page.locator("#lb-body tr").first).to_contain_text("@visitor-119")
        expect(page.locator("#lb-body tr").first).to_contain_text("Played")
        self.assertEqual(self.github.github_calls(), [])

        # Switching to Highest XP tab flips spotlight to Hall of Fame · Top 3 with geometric medals and 50/page pagination
        page.locator("#lb-tab-top").click()
        expect(page.locator("#lb-tab-top")).to_have_attribute("aria-selected", "true")
        expect(page.locator("#lb-podium")).to_contain_text("Hall of Fame · Top 3")
        expect(page.locator("#lb-podium .lb-pod-1")).to_contain_text("@visitor-000")
        expect(page.locator("#lb-body tr").first.locator("svg.medal-1")).to_be_visible()
        expect(page.locator("#lb-body tr").first.locator("th.lb-user a")).to_have_class("lb-user-link rank-S")
        expect(page.locator("#lb-body tr").first.locator("th.lb-user a")).to_have_attribute("href", "../?user=visitor-000")
        expect(page.locator("#lb-body tr").first).to_contain_text("+999 Quinmillillion XP")
        expect(page.locator("#lb-page")).to_have_text("Page 1 of 3")

        # Sort by Oldest hides spotlight and puts oldest visit first; returning to Highest Pure XP restores Hall of Fame
        page.locator("#lb-sort").select_option("oldest")
        expect(page.locator("#lb-podium")).to_be_hidden()
        expect(page.locator("#lb-body tr").first).to_contain_text("@visitor-000")
        page.locator("#lb-sort").select_option("pure")
        expect(page.locator("#lb-podium")).to_be_visible()

        # Rank filter pills keep keyboard focus when toggled twice with Space (Devin Review regression)
        s_pill = page.locator("#lb-ranks button.rank-S")
        s_pill.focus()
        page.keyboard.press("Space")
        expect(s_pill).to_be_focused()
        expect(s_pill).to_have_attribute("aria-pressed", "true")
        expect(page.locator("#lb-body tr")).to_have_count(1)
        expect(page.locator("#lb-body tr").first).to_contain_text("@visitor-000")
        page.keyboard.press("Space")
        expect(s_pill).to_be_focused()
        expect(s_pill).to_have_attribute("aria-pressed", "false")
        expect(page.locator("#lb-body tr")).to_have_count(50)

        # Next page & scrolling
        page.locator("#lb-next").click()
        expect(page.locator("#lb-page")).to_have_text("Page 2 of 3")
        expect(page.locator("#lb-summary")).to_have_text("Showing 51–100 of 121 visits")
        page.locator("#lb-scroll").evaluate("el => { el.scrollTop = 200; }")
        self.assertGreater(page.locator("#lb-scroll").evaluate("el => el.scrollTop"), 0)

        # Search preserves rank #15 for octocat in Highest XP and handles no-match cleanly
        page.locator("#lb-search").fill("octocat")
        expect(page.locator("#lb-body tr")).to_have_count(1)
        expect(page.locator("#lb-body tr").first).to_contain_text("#15")
        expect(page.locator("#lb-body tr").first).to_contain_text("@octocat")
        page.locator("#lb-search").fill("nobody-matches-xyz")
        expect(page.locator("#lb-summary")).to_have_text("No matching visits.")

        # ?user=octocat deep-link on Latest 1,000 jumps directly to page 3 (octocat is index 106 newest-first) and highlights it
        deep = self.open("leaderboard/?user=octocat", context=self.new_context("en-US"))
        expect(deep.locator("#lb-page")).to_have_text("Page 3 of 3")
        expect(deep.locator("#lb-body tr.lb-you")).to_contain_text("@octocat")

        # ?view=top / #top-visits under reduced-motion opens directly on Highest XP tab
        rm_ctx = self.new_context("en-US")
        rm_page = rm_ctx.new_page()
        rm_page.emulate_media(reduced_motion="reduce")
        rm_page.goto(self.url + "leaderboard/?user=octocat#top-visits")
        expect(rm_page.locator("#lb-tab-top")).to_have_attribute("aria-selected", "true")
        expect(rm_page.locator("#lb-podium")).to_contain_text("Hall of Fame · Top 3")
        expect(rm_page.locator("#lb-body tr.lb-you")).to_contain_text("@octocat")

        # Vietnamese locale translates /leaderboard/ chrome & numbers cleanly with no mobile overflow
        vi_ctx = self.new_context("vi-VN")
        vi_page = self.open("leaderboard/", context=vi_ctx)
        vi_page.set_viewport_size({"width": 390, "height": 844})
        expect(vi_page.locator("h1")).to_have_text("Bảng xếp hạng thú cưng")
        expect(vi_page.locator("#lb-tab-recent")).to_have_text("1.000 mới nhất")
        expect(vi_page.locator("#lb-tab-top")).to_have_text("Pure XP cao nhất")
        expect(vi_page.locator("#lb-podium")).to_contain_text("3 khách ghé gần nhất")
        expect(vi_page.locator("#lb-page")).to_have_text("Trang 1/3")

        # Pure XP sub-line appears when boosted Pet XP differs from fair Pure XP, and legacy visits stay labeled honestly
        inflated = {
            "version": 2, "updated": "2026-12-25T00:00:00Z", "total_visitors": 3, "entries": [],
            "recent_visits": [
                {"login": "late_b", "action": "feed", "when": 1_798_000_000, "rank": "B",
                 "xp": "9000000000", "xp_text": "9 Billion", "pure_xp": "300", "pure_xp_text": "300", "treat": "🍕"},
                {"login": "early_s", "action": "feed", "when": 1_797_000_000, "rank": "S",
                 "xp": "5000000", "xp_text": "5 Million", "pure_xp": "5000000", "pure_xp_text": "5 Million", "treat": "🍖"},
                {"login": "old_legacy", "action": "feed", "when": 1_796_000_000, "rank": "C",
                 "xp": "999999999", "xp_text": "999.9 Million", "treat": "🍕"},
            ],
            "top_visits": [
                {"login": "old_legacy", "action": "feed", "when": 1_796_000_000, "rank": "C",
                 "xp": "999999999", "xp_text": "999.9 Million", "treat": "🍕"},
                {"login": "early_s", "action": "feed", "when": 1_797_000_000, "rank": "S",
                 "xp": "5000000", "xp_text": "5 Million", "pure_xp": "5000000", "pure_xp_text": "5 Million", "treat": "🍖"},
                {"login": "late_b", "action": "feed", "when": 1_798_000_000, "rank": "B",
                 "xp": "9000000000", "xp_text": "9 Billion", "pure_xp": "300", "pure_xp_text": "300", "treat": "🍕"},
            ],
        }
        self.github.leaderboard = inflated
        fair_page = self.open("leaderboard/?view=top", context=self.new_context("en-US"))
        # Devin Review regression: even if a legacy snapshot puts an unmeasured visit first in `top_visits`,
        # the browser filters it out of Highest Pure XP & #lb-stat-top while keeping it labeled in Latest 1,000!
        expect(fair_page.locator("#lb-stat-top")).to_have_text("+5 Million XP")
        expect(fair_page.locator("#lb-body tr")).to_have_count(2)
        expect(fair_page.locator("#lb-body tr").first).to_contain_text("@early_s")
        expect(fair_page.locator("#lb-body tr").nth(1)).to_contain_text("+300 XP")
        expect(fair_page.locator("#lb-body tr").nth(1)).to_contain_text("Pet got +9 Billion XP")
        fair_page.locator("#lb-tab-recent").click()
        expect(fair_page.locator("#lb-body tr").nth(2)).to_contain_text("@old_legacy")
        expect(fair_page.locator("#lb-body tr").nth(2)).to_contain_text("Legacy Pet XP")
        # Snapshot whose explicit top_visits contains ONLY unmeasured legacy visits shows "–" for Top Pure XP!
        legacy_only = {
            "version": 2, "updated": "2026-12-25T00:00:00Z", "total_visitors": 1, "entries": [],
            "recent_visits": [{"login": "old_legacy", "action": "feed", "when": 1_796_000_000, "rank": "C", "xp": "989", "xp_text": "989", "treat": ""}],
            "top_visits": [{"login": "old_legacy", "action": "feed", "when": 1_796_000_000, "rank": "C", "xp": "989", "xp_text": "989", "treat": ""}],
        }
        self.github.leaderboard = legacy_only
        leg_page = self.open("leaderboard/?view=top", context=self.new_context("en-US"))
        expect(leg_page.locator("#lb-stat-top")).to_have_text("–")
        expect(leg_page.locator("#lb-podium")).to_be_hidden()
        expect(leg_page.locator("#lb-body tr.empty")).to_have_count(1)
        leg_page.locator("#lb-tab-recent").click()
        expect(leg_page.locator("#lb-body tr")).to_have_count(1)
        expect(leg_page.locator("#lb-body tr").first).to_contain_text("Legacy Pet XP")
        self.assertLessEqual(vi_page.evaluate("document.documentElement.scrollWidth"), 390)

        # Legacy v1 JSON (entries + top_visits, no recent_visits) + single named grade + unranked still works and shows rank filter
        one_grade = pet.load_leaderboard()
        pet.record_leaderboard(one_grade, "ranked-dev", 500, t0 + 120, "C")
        pet.record_leaderboard(one_grade, "unranked-dev", 300, t0 + 60, None)
        self.github.leaderboard = pet.dump_leaderboard(one_grade, t0 + 180)
        one_page = self.open("leaderboard/", context=self.new_context("en-US"))
        expect(one_page.locator("#lb-ranks")).to_be_visible()
        one_page.locator("#lb-ranks button.rank-C").click()
        expect(one_page.locator("#lb-body tr")).to_have_count(1)
        expect(one_page.locator("#lb-body tr").first).to_contain_text("@ranked-dev")

        # Explicit empty top_visits (e.g. only fallback snacks or 0-XP visits so far) is authoritative in the browser
        snack_only = pet.dump_leaderboard(
            pet.load_leaderboard(), t0 + 200,
            recent_visits=[{"login": "snacker", "action": "code", "when": t0 + 200, "rank": "A", "xp": 500, "treat": "🍕"}],
            top_visits=[],
        )
        self.github.leaderboard = snack_only
        snack_page = self.open("leaderboard/", context=self.new_context("en-US"))
        expect(snack_page.locator("#lb-body tr")).to_have_count(1)
        expect(snack_page.locator("#lb-body tr").first).to_contain_text("Fed")  # code feeding is classified as Fed!
        expect(snack_page.locator("#lb-stat-top")).to_have_text("–")
        snack_page.locator("#lb-tab-top").click()
        expect(snack_page.locator("#lb-podium")).to_be_hidden()
        expect(snack_page.locator("#lb-body tr.empty")).to_have_count(1)

        # Top 3 Hall of Fame spotlight and table rows apply crit colors (lucky/mega/mythic/ultra ×240,905) and classify code as Fed
        crit_visits = [
            {"login": "ultra-winner", "action": "code", "when": t0 + 500, "rank": "S", "xp": 9_999_999_999, "pure_xp": 9_999_999_999, "treat": "🍝", "crit": 240905},
            {"login": "mythic-winner", "action": "feed", "when": t0 + 400, "rank": "A+", "xp": 5_000_000, "pure_xp": 5_000_000, "treat": "🍕", "crit": 1000},
            {"login": "lucky-winner", "action": "play", "when": t0 + 300, "rank": "B+", "xp": 50_000, "pure_xp": 50_000, "treat": "🎾", "crit": 5},
            {"login": "mega-winner", "action": "feed", "when": t0 + 200, "rank": "B", "xp": 25_000, "pure_xp": 25_000, "treat": "🍪", "crit": 50},
            {"login": "plain-visitor", "action": "feed", "when": t0 + 100, "rank": "C", "xp": 500, "pure_xp": 500, "treat": "🍖", "crit": 1},
        ]
        self.github.leaderboard = pet.dump_leaderboard(pet.load_leaderboard(), t0 + 600, top_visits=crit_visits, recent_visits=crit_visits)
        crit_page = self.open("leaderboard/?view=top", context=self.new_context("en-US"))
        expect(crit_page.locator("#lb-podium .lb-pod-1")).to_have_class(re.compile(r"lb-pod-crit.*lb-crit-ultra"))
        expect(crit_page.locator("#lb-podium .lb-pod-1 .lb-crit-tag.lb-crit-ultra")).to_have_text("🌌 ×240,905")
        expect(crit_page.locator("#lb-podium .lb-pod-2")).to_have_class(re.compile(r"lb-pod-crit.*lb-crit-mythic"))
        expect(crit_page.locator("#lb-podium .lb-pod-2 .lb-crit-tag.lb-crit-mythic")).to_have_text("🌈 ×1,000")
        expect(crit_page.locator("#lb-podium .lb-pod-3")).to_have_class(re.compile(r"lb-pod-crit.*lb-crit-lucky"))
        expect(crit_page.locator("#lb-podium .lb-pod-3 .lb-crit-tag.lb-crit-lucky")).to_have_text("⚡ ×5")
        expect(crit_page.locator("#lb-body tr").nth(0)).to_have_class(re.compile(r"lb-row-ultra"))
        expect(crit_page.locator("#lb-body tr").nth(0)).to_contain_text("Fed")  # code classified as Fed
        expect(crit_page.locator("#lb-body tr").nth(0).locator("td.lb-xp.lb-crit-ultra")).to_be_visible()
        expect(crit_page.locator("#lb-body tr").nth(3).locator(".lb-crit-tag.lb-crit-mega")).to_have_text("💥 ×50")
        # Non-crit visit stays plain normal row with zero crit classes or crit badge
        expect(crit_page.locator("#lb-body tr").nth(4)).not_to_have_class(re.compile(r"lb-row-ultra"))
        expect(crit_page.locator("#lb-body tr").nth(4).locator("td.lb-xp")).to_have_class("lb-xp")
        expect(crit_page.locator("#lb-body tr").nth(4).locator(".lb-crit-tag")).to_have_count(0)
        vi_crit = self.open("leaderboard/?view=top", context=self.new_context("vi-VN"))
        expect(vi_crit.locator("#lb-podium .lb-pod-1 .lb-crit-tag.lb-crit-ultra")).to_have_text("🌌 ×240.905")

        # Error state when pet-leaderboard.json is unavailable
        self.github.leaderboard = None
        err_page = self.open("leaderboard/", context=self.new_context("en-US"))
        expect(err_page.locator("#lb-empty")).to_be_visible()
        expect(err_page.locator("#lb-empty-text")).to_contain_text("Couldn't load the leaderboard")

        # Older browsers without Element.prototype.ariaLabel (e.g. Firefox 115-118 ESR) still boot cleanly (Devin Review regression)
        self.github.leaderboard = pet.dump_leaderboard(one_grade, t0 + 180)
        legacy_ctx = self.new_context("vi-VN")
        legacy_ctx.add_init_script("delete Element.prototype.ariaLabel;")
        legacy_lb = self.open("leaderboard/", context=legacy_ctx)
        expect(legacy_lb.locator("#lb-body tr")).to_have_count(2)
        expect(legacy_lb.locator("nav.site-nav")).to_have_attribute("aria-label", "Điều hướng chính")
        legacy_home = self.open("", context=legacy_ctx)
        expect(legacy_home.locator("nav.site-nav")).to_have_attribute("aria-label", "Điều hướng chính")
        self.assertEqual(home.errors + page.errors + deep.errors + vi_page.errors + fair_page.errors + one_page.errors + snack_page.errors + crit_page.errors + vi_crit.errors + err_page.errors + legacy_lb.errors + legacy_home.errors, [])

    def test_native_country_stages_stay_untranslated_in_browser(self):
        now = time.time()
        samples = [(35_000_000, "Việt Nam"), (40_000_000, "السعودية"), (45_000_000, "Argentina"), (50_000_000, "日本")]
        cards = []
        for lv, expected_name in samples:
            st = json.loads(json.dumps(pet.NEW_PET)) | {"xp": 10 * lv * lv, "owner": "octocat", "rank": "B", "score": 50.0, "last_fed": now}
            cards.append((expected_name, pet.LOOKS[expected_name][1][0], pet.render(st, now)))
        page = self.open(context=self.new_context("fr-FR"))
        check = """async (cards) => {
            const { translateCard } = await import("./i18n.js");
            return cards.map(([name, mood, svg]) => {
              const out = translateCard(svg);
              return [out.includes(name), out.includes(mood)];
            });
        }"""
        results = page.evaluate(check, cards)
        self.assertEqual(results, [[True, True]] * len(samples))
        self.assertEqual(page.errors, [])

    def test_mobile_ui_stress_across_widths_locales_and_routes(self):
        self.github.published = "all"
        t0 = pet.stamp_time("2026-12-20T18:30:00Z")
        board = pet.load_leaderboard()
        pet.record_leaderboard(board, "the-longest-possible-github-username-39", 999 * 10**15_003, t0, "S")
        pet.record_leaderboard(board, "super-long-name-with-hyphens-and-999999", 999 * 10**303, t0 - 86400, "A+")
        pet.record_leaderboard(board, "octocat", 420_000, t0 - 172800, "B+")
        visits = [
            ["the-longest-possible-github-username-39", "code", t0, "S", 999 * 10**15_003, "🍝", 1, 999 * 10**15_003],
            ["super-long-name-with-hyphens-and-999999", "feed", t0 - 86400, "A+", 999 * 10**303, "🍕", 1, 999 * 10**303],
            ["octocat", "play", t0 - 172800, "B+", 420_000, "🎾", 1, 420_000],
        ]
        self.github.leaderboard = pet.dump_leaderboard(board, t0, top_visits=visits, recent_visits=visits)
        audit = """(width) => {
            const issues = [];
            if (document.documentElement.scrollWidth > width) issues.push(`overflow:${document.documentElement.scrollWidth}>${width}`);
            const links = [...document.querySelectorAll(".site-links a")];
            if (links.length !== 3) issues.push(`nav-links:${links.length}`);
            if (new Set(links.map(a => Math.round(a.getBoundingClientRect().top))).size > 1) issues.push("nav-wrapped");
            for (const a of links) {
                if (a.scrollWidth > a.clientWidth + 2) issues.push(`nav-clip:${a.textContent.trim()}`);
            }
            const scroll = document.querySelector("#lb-scroll");
            if (scroll && !scroll.hidden) {
                const sr = scroll.getBoundingClientRect();
                const row = scroll.querySelector("tbody tr");
                if (row) {
                    for (const cls of ["td.lb-pos", "th.lb-user", "td.lb-rank", "td.lb-xp"]) {
                        const cell = row.querySelector(cls);
                        if (cell && cell.getBoundingClientRect().left >= sr.right - 20) issues.push(`hidden-col:${cls}`);
                    }
                }
                const search = document.querySelector("#lb-search");
                const tabs = document.querySelector("#lb-tabs");
                if (search && search.offsetParent !== null && tabs && Math.abs(search.getBoundingClientRect().left - tabs.getBoundingClientRect().left) > 2) {
                    issues.push("search-not-flush-left");
                }
            }
            const ctaRow = document.querySelector("#pet-dash + .row");
            if (ctaRow && ctaRow.offsetParent !== null && width < 560) {
                const widths = [...ctaRow.querySelectorAll("a.button")].map(b => Math.round(b.getBoundingClientRect().width));
                if (Math.max(...widths) - Math.min(...widths) > 2) issues.push(`uneven-cta:${widths}`);
            }
            return issues;
        }"""
        for width, scheme, locale in ((320, "light", "vi-VN"), (320, "dark", "fr-FR"), (390, "light", "en-US"), (390, "dark", "en-US")):
            with self.subTest(width=width, scheme=scheme, locale=locale):
                ctx = self.new_context(locale)
                page = self.open(context=ctx)
                page.emulate_media(color_scheme=scheme)
                page.set_viewport_size({"width": width, "height": 844})
                expect(page.locator("#result")).to_be_visible()
                # Light-mode top nav uses light warm-paper background, never dark ink
                nav_bg = page.locator(".site-nav").evaluate("el => getComputedStyle(el).backgroundColor")
                if scheme == "light":
                    self.assertEqual(nav_bg, "rgb(255, 253, 248)")
                else:
                    self.assertEqual(nav_bg, "rgb(10, 12, 16)")
                self.assertEqual(page.evaluate(audit, width), [])
                page.goto(self.url + "leaderboard/?user=octocat")
                expect(page.locator("#lb-body tr.lb-you")).to_be_visible()
                self.assertEqual(page.evaluate(audit, width), [])
                page.locator("#lb-tab-top").click()
                expect(page.locator("#lb-body tr")).to_have_count(3)
                self.assertEqual(page.evaluate(audit, width), [])
                page.goto(self.url + "details.html")
                self.paste(MORE, page)
                expect(page.locator("#more-result")).not_to_have_class("empty")
                self.assertEqual(page.evaluate(audit, width), [])
                self.assertEqual(page.errors, [])

    def test_language_switcher_persists_scoped_choice_and_avoids_fouc(self):
        # Seed leaderboard with 65 visits so pagination + filters + search can be verified across live language switches
        t0 = pet.stamp_time("2026-10-25T12:00:00Z")
        board_map = pet.load_leaderboard()
        visits = []
        for i in range(65):
            login = f"visitor-{i:03d}"
            xp = (65 - i) * 1000
            rank = "S" if i < 5 else "B+"
            pet.record_leaderboard(board_map, login, xp, t0 + i * 60, rank)
            visits.append({"login": login, "action": "feed", "when": t0 + i * 60, "rank": rank, "xp": xp, "pure_xp": xp, "treat": "🍕"})
        self.github.leaderboard = pet.dump_leaderboard(board_map, t0 + 9999, top_visits=visits, recent_visits=visits)

        ctx = self.new_context("vi-VN")
        page = self.open(context=ctx)
        # Browser locale vi-VN opens directly in Vietnamese with i18n-loading cleared and Auto selected
        expect(page.locator("h1")).to_have_text("README của bạn hạng gì?")
        self.assertEqual(page.evaluate("document.documentElement.lang"), "vi-VN")
        self.assertFalse(page.evaluate("document.documentElement.classList.contains('i18n-loading')"))
        expect(page.locator("#lang-select")).to_have_value("auto")

        # Switch to French IN PLACE (no reload!) and verify persistence ONLY under repo-scoped key
        page.evaluate("window.__noReload = true")
        # Devin Review regression: invalid username validation feedback survives & translates cleanly
        # BOTH without a prior lookup AND after a prior lookup!
        page.locator("#user").fill("octo_cat")
        page.locator("#go").click()
        expect(page.locator("#status")).to_have_text("Tên người dùng GitHub chỉ gồm chữ cái, số và dấu gạch nối, tối đa 39 ký tự.")
        page.locator("#lang-select").select_option("en")
        expect(page.locator("#status")).to_have_text("GitHub usernames use letters, numbers and hyphens, up to 39 characters.")
        expect(page.locator("#status")).to_have_class("failed")
        page.locator("#user").fill("octocat")
        page.locator("#go").click()
        expect(page.locator("#n-commits")).to_have_text(f"{COUNTS[0]:,}", timeout=90_000)
        page.locator("#user").fill("octo_cat")
        page.locator("#go").click()
        expect(page.locator("#status")).to_have_text("GitHub usernames use letters, numbers and hyphens, up to 39 characters.")
        page.locator("#lang-select").select_option("fr")
        expect(page.locator("h1")).to_have_text("Quel est ton rang README ?")
        expect(page.locator("#status")).to_have_text("Les noms d'utilisateur GitHub utilisent des lettres, des chiffres et des tirets, 39 caractères maximum.")
        expect(page.locator("#status")).to_have_class("failed")
        self.assertTrue(page.evaluate("window.__noReload === true"))
        expect(page.locator("#lang-select")).to_have_value("fr")
        keys = page.evaluate("Object.keys(localStorage)")
        self.assertIn("wikiepeidia-rank-lang", keys)
        for generic in ("lang", "language", "locale"):
            self.assertNotIn(generic, keys)

        # Devin Review regression: Leaderboard keeps active tab, search query, rank filter & page when switching language!
        page.goto(self.url + "leaderboard/")
        expect(page.locator("h1")).to_have_text("Classement de l'animal")
        expect(page.locator("#lb-body tr")).to_have_count(50)
        page.locator("#lb-next").click()
        expect(page.locator("#lb-body tr")).to_have_count(15)
        page.locator("#lb-search").fill("visitor-06")
        expect(page.locator("#lb-body tr")).to_have_count(5)
        page.evaluate("window.__lbNoReload = true")
        page.locator("#lang-select").select_option("en")
        expect(page.locator("h1")).to_have_text("Pet leaderboard")
        self.assertTrue(page.evaluate("window.__lbNoReload === true"))
        expect(page.locator("#lb-search")).to_have_value("visitor-06")
        expect(page.locator("#lb-body tr")).to_have_count(5)

        # Devin Review regression: Detailed stats keeps pasted private stats in memory (never stored!) when switching language!
        page.goto(self.url + "details.html")
        expect(page.locator("h1")).to_have_text("Your detailed stats")
        self.paste(MORE, page)
        expect(page.locator("#more-commits-public")).to_have_text("1,900")
        page.evaluate("window.__detNoReload = true")
        page.locator("#lang-select").select_option("vi")
        expect(page.locator("h1")).to_have_text("Thống kê chi tiết của bạn")
        self.assertTrue(page.evaluate("window.__detNoReload === true"))
        expect(page.locator("#more-commits-public")).to_have_text("1.900")
        expect(page.locator("#more-result")).not_to_have_class("empty")

        # Switch back to Auto -> removes override and restores browser locale (vi-VN) in place
        page.locator("#lang-select").select_option("auto")
        expect(page.locator("h1")).to_have_text("Thống kê chi tiết của bạn")
        expect(page.locator("#lang-select")).to_have_value("auto")
        self.assertIsNone(page.evaluate("localStorage.getItem('wikiepeidia-rank-lang')"))
        self.assertEqual(page.errors, [])

    def test_dynamic_rank_logo_and_favicon_sync_across_users_and_pages(self):
        self.github.published = "all"
        ctx = self.new_context("en-US")
        page = self.open(context=ctx)
        expect(page.locator("#result")).to_be_visible()
        # Initial load syncs both navbar brand SVG and <link rel="icon"> to wikiepeidia's published rank (B)
        expect(page.locator(".site-brand svg.brand-mark")).to_have_attribute("data-rank", "B")
        fav_owner = page.locator('link[rel="icon"]').get_attribute("href")
        self.assertTrue(fav_owner.startswith("data:image/svg+xml,"))
        self.assertIn("%2322c55e", fav_owner)  # B emerald needle

        # Looking up a different user updates BOTH favicon & navbar gauge needle dynamically
        self.github.user = {"login": "conqueror", "type": "User", "created_at": "2014-01-01T00:00:00Z", "public_repos": 2, "followers": 90_000}
        self.github.stars = [600_000, 600_000]
        self.github.search = {"commits": 250_000, "prs": 3_000, "issues": 5_000, "reviews": 5_000}
        page.get_by_label("GitHub username").fill("conqueror")
        page.get_by_role("button", name="Show my rank").click()
        expect(page.locator("#who")).to_have_text("@conqueror", timeout=90_000)
        expect(page.locator(".site-brand svg.brand-mark")).to_have_attribute("data-rank", "S★")
        fav_conq = page.locator('link[rel="icon"]').get_attribute("href")
        self.assertNotEqual(fav_conq, fav_owner)
        self.assertIn("bg-prism", fav_conq)
        self.assertIn("userSpaceOnUse", fav_conq)  # horizontal Conqueror needle stays visible (SVG 1.1 §7.11)
        self.assertIn("%23fde047", fav_conq)  # Conqueror golden crown star

        # CodeRabbit PRRT_kwDOQZnrXM7I7Jkk & PRRT_kwDOQZnrXM7I7Jkn: navigating to /leaderboard/?user=conqueror
        # keeps the live S★ brand even if historical visit logs carry an older grade (B), and XP heading follows sort!
        self.github.leaderboard = {
            "updated": "2026-12-25T12:00:00Z",
            "recent_visits": [{"login": "conqueror", "action": "feed", "xp": "9000000000", "xp_text": "9 Billion",
                               "pure_xp": "300", "pure_xp_text": "300", "rank": "B", "when": 1798200000, "treat": "🍖", "crit": 1}],
            "top_visits": [{"login": "conqueror", "action": "feed", "xp": "9000000000", "xp_text": "9 Billion",
                            "pure_xp": "300", "pure_xp_text": "300", "rank": "B", "when": 1798200000, "treat": "🍖", "crit": 1}],
        }
        page.goto(self.url + "leaderboard/?user=conqueror")
        expect(page.locator("#lb-body tr")).to_have_count(1)
        expect(page.locator(".site-brand svg.brand-mark")).to_have_attribute("data-rank", "S★")
        expect(page.locator("#lb-th-xp")).to_have_text("Pure XP")
        page.locator("#lb-sort").select_option("xp")
        expect(page.locator("#lb-th-xp")).to_have_text("Visit XP")
        page.locator("#lb-sort").select_option("pure")
        expect(page.locator("#lb-th-xp")).to_have_text("Pure XP")

        # Navigating to details.html preserves the synced rank logo & favicon via sessionStorage
        page.goto(self.url + "details.html")
        expect(page.locator(".site-brand svg.brand-mark")).to_have_attribute("data-rank", "S★")
        self.assertIn("%23fde047", page.locator('link[rel="icon"]').get_attribute("href"))

        # Unknown-rank sync resets needle to muted grey resting flat on the left
        unknown_label = page.evaluate("""async () => {
            const { syncBrand } = await import("./brand.js");
            return syncBrand({ rank: null });
        }""")
        self.assertEqual(unknown_label, "?")
        expect(page.locator(".site-brand svg.brand-mark")).to_have_attribute("data-rank", "?")
        self.assertIn("%2394a3b8", page.locator('link[rel="icon"]').get_attribute("href"))
        self.assertEqual(page.errors, [])

    def test_pr22_cross_tab_quota_merge_and_first_hit_counter_stream(self):
        # 1) PR #22 (site/app.js): a tab handling an older response with a higher remaining count MUST NOT clobber
        # a tighter quota written to localStorage by another tab in the same reset window.
        ctx = self.new_context("en-US")
        tab_a = self.open(context=ctx)
        reset_s = int(time.time()) + 50
        self.github.headers = {"x-ratelimit-reset": str(reset_s)}
        # Simulate Tab B having already reduced `issues` remaining to 1 in localStorage while Tab A's search returns 9
        tab_a.evaluate(f"localStorage.setItem('quota', JSON.stringify({{issues: {{left: 1, reset: {reset_s * 1000}}}}}))")
        # Now Tab A runs a lookup whose mocked GitHub responses return higher remaining (left=9 for issues) in the SAME
        # reset window; merged localStorage must stay capped at left=1 (never inflated back to 9).
        tab_a.get_by_label("GitHub username").fill("octocat")
        tab_a.evaluate("document.querySelector('#go').disabled = false")
        tab_a.get_by_role("button", name="Show my rank").click()
        expect(tab_a.locator("#who")).to_have_text("@octocat", timeout=90_000)
        stored_issues_left = tab_a.evaluate("JSON.parse(localStorage.getItem('quota')).issues.left")
        self.assertEqual(stored_issues_left, 1)
        self.github.headers = {}

        # 2) PR #22 (site/counter.js): two tabs open while the counter key doesn't exist yet (404 on /get).
        # When Tab 1 runs the first /hit (creating the key with value=1), BOTH Tab 1 and already-open Tab 2 update
        # and subscribe to /stream/ without reloading!
        ctx2 = self.new_context("en-US")
        self.github.uses = None  # startup /get returns 404
        t1 = self.open(context=ctx2)
        t2 = self.open(context=ctx2)
        t1.goto("https://wikiepeidia.github.io/wikiepeidia/")
        t2.goto("https://wikiepeidia.github.io/wikiepeidia/")
        expect(t1.locator("#uses")).to_be_hidden()
        expect(t2.locator("#uses")).to_be_hidden()
        # Allow /hit/ to create the key on first real lookup (Abacus behavior: 404 on /get, creates key on /hit)
        self.github.uses = 0
        self.github.calls.clear()
        t1.get_by_label("GitHub username").fill("octocat")
        t1.get_by_role("button", name="Show my rank").click()
        expect(t1.locator("#result")).to_be_visible(timeout=90_000)
        expect(t1.locator("#uses .sr")).to_have_text("Ranks checked here: 1", timeout=10_000)
        expect(t2.locator("#uses .sr")).to_have_text("Ranks checked here: 1", timeout=10_000)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and sum("/stream/" in u for u in self.github.calls) < 2:
            t2.wait_for_timeout(50)
        self.assertGreaterEqual(sum("/stream/" in u for u in self.github.calls), 2)  # both Tab 1 and Tab 2 subscribed!
        self.assertEqual(t1.errors, [])
        self.assertEqual(t2.errors, [])


if __name__ == "__main__":
    unittest.main()
