"""Unit tests for site/preview.py, tools/build_site.py, translations.json, brand/counter JS, and details command."""

import contextlib
import html
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from tests.helpers import REPO_ROOT, SITE_DIR, temp_workdir
import metrics as pa
import pet
import preview
from tools import build_site

COUNTS = [2560, 40, 20, 65, 12, 30]
TODAY = date(2026, 12, 15)
PET_NOW = pet.stamp_time(f"{TODAY}T12:00:00Z")
DAYS = [[str(TODAY - timedelta(n)), n % 7] for n in range(400)]
STREAK_LINES = ["First commit loading...", "Day 1 again. {n} to go", *pa.MILESTONES.values(), *pa.LAST_DAYS.values(),
                *(line for table in (pa.RECORD_RUN, pa.CHASE, pa.QUIET) for _, line in table)]


def asked(**changes):
    return {"login": "octocat", "created_at": "2024-01-25T18:44:36Z", "today": str(TODAY), "counts": COUNTS, "days": DAYS,
            "commits_refused": False, "commits_partial": False, "others_partial": False, "hidden": False,
            "stars_partial": False, "pet": None} | changes


class TestPreviewAndBuild(unittest.TestCase):
    def _preview(self, **changes):
        with temp_workdir(), contextlib.redirect_stdout(io.StringIO()):
            return json.loads(preview.preview(json.dumps(asked(**changes))))

    def test_ladders_card_parity_and_feed_xp_bounds(self):
        ladder = preview.ladders("+1.3 Centillion XP, 7 Novemnonagintanongentillion, 999 Femtillion, 2 Unmicrillion")
        self.assertNotIn("Unmicrillion", ladder)
        self.assertEqual(ladder["Centillion"][:4] + ladder["Centillion"][-1:], ["Million", "Billion", "Trillion", "Quadrillion", "Centillion"])
        for name, steps in ladder.items():
            self.assertEqual(steps[-1], name)
            self.assertLessEqual(len(steps), 26)

        with temp_workdir(), contextlib.redirect_stdout(io.StringIO()):
            result = json.loads(preview.preview(json.dumps(asked())))
            pa.render_rank_streak({date.fromisoformat(d): c for d, c in DAYS}, date(2024, 1, 25), TODAY, pa.readme_rank(*COUNTS), tuple(COUNTS))
            self.assertEqual(result["card"], Path("images", "metrics-activity.svg").read_text(encoding="utf8"))
            self.assertEqual(result["rank"], pa.readme_rank(*COUNTS))
            ET.fromstring(result["pet"])
            self.assertIn("octocat", result["pet"])

        score = pa.rank_score(*COUNTS)
        state = json.loads(json.dumps(pet.NEW_PET)) | {"xp": 5000}
        res = self._preview(pet=json.dumps(state))
        self.assertEqual(res["multiplier"], pet.times(pet.multiplier(score, COUNTS)))
        low, high = (int(re.sub(r"\D", "", part)) for part in res["feed"].split(" to "))
        crit_mults = (1, *(m for _, _, m in pet.CRIT_TIERS))
        for _ in range(30):
            fed = json.loads(json.dumps(state))
            pet.apply(fed, "octocat", "feed", time.time(), (pa.readme_rank(*COUNTS), score, COUNTS, "full"), crit=False)
            self.assertTrue(low <= fed["xp"] - state["xp"] <= high)
            fed2 = json.loads(json.dumps(state))
            pet.apply(fed2, "octocat", "feed", time.time(), (pa.readme_rank(*COUNTS), score, COUNTS, "full"))
            self.assertTrue(any(low * m <= fed2["xp"] - state["xp"] <= high * m for m in crit_mults))

    def test_preview_edge_cases_and_floor_xp(self):
        # Future days ignored; partial commits capped; missing calendar handled; brand-new empty account works
        ahead = [[str(TODAY + timedelta(n)), 0] for n in range(1, 17)]
        self.assertEqual(self._preview(days=DAYS + ahead)["card"], self._preview()["card"])
        capped = self._preview(counts=[484_000_000, *COUNTS[1:]], commits_partial=True)
        self.assertEqual(capped["counts"][0], f"{sum(c for _, c in DAYS):,}")
        no_cal = self._preview(days=None)
        self.assertIn("Didn&#x27;t load. Try again", no_cal["card"])
        self.assertEqual(self._preview(created_at=f"{TODAY}T00:00:00Z", counts=[0] * 6, days=[[str(TODAY), 0]])["rank"], "C")

        # Commits refused fallback only when other counts are present
        refused = self._preview(counts=[None, *COUNTS[1:]], commits_refused=True, pet=json.dumps(pet.NEW_PET))
        self.assertEqual(refused["counts"][0], f"{sum(c for _, c in DAYS) - sum(COUNTS[1:4]):,}")
        partial_refused = self._preview(counts=[None, 40, None, 65, 12, 30], commits_refused=True, pet=json.dumps(pet.NEW_PET))
        self.assertIsNone(partial_refused["counts"][0])

        # Missing any single count -> Rank unknown, conservative lower bounds never round upward
        for gone in (0, 2, 5):
            with self.subTest(gone=gone):
                res = self._preview(counts=[None if i == gone else c for i, c in enumerate(COUNTS)])
                self.assertIn("Rank unknown", res["card"])
                self.assertNotIn("octocat", res["pet"])
                self.assertTrue(res["feed"].startswith("at least +"))

        for raw, expected in ((0, "0"), (999_999, "999,999"), (1_000_000, "1 Million"),
                              (1_157_520, "1.1 Million"), (1_199_999, "1.1 Million"), (999_999_999, "999.9 Million")):
            self.assertEqual(preview._floor_xp(raw), expected)

    @patch("preview.time.time", return_value=PET_NOW)
    def test_preview_owner_decay_boost_and_meter_sync(self, _clock):
        today_day = pet.utc_day(PET_NOW)
        owner_state = json.loads(json.dumps(pet.NEW_PET)) | {"xp": 100_000_000, "owner": "wikiepeidia", "rank": "B+", "score": 45.0,
                                                              "lines": [6_000_000, 2_000_000], "decay": -5, "active_day": today_day}
        res_owner = self._preview(login="wikiepeidia", pet=json.dumps(owner_state))
        self.assertEqual((res_owner["feed"], res_owner["play"], res_owner["code"]),
                         ("+5 to +15 XP", "+1 to +9 XP", "Up to +3,000 XP / 1K lines"))

        for decay, streak, expect_text in ((0, 0, "×1.0"), (-7, 2, "×1.82"), (3, 0, "×0.7"), (10, 0, "×0.0")):
            state = dict(pet.NEW_PET, xp=5000, decay=decay, streak=streak, active_day=today_day - 1)
            res = self._preview(pet=json.dumps(state))
            card = ET.fromstring(res["pet"])
            status = next(el for el in card if el.get("class", "").startswith("decay-status "))
            self.assertEqual(status.text.split(" · ")[0], res["decay"])
            self.assertEqual(res["decay"], expect_text)
        # Devin Review regression: preview flags pre-scaling total multiplier & note consistently for full and partial stats
        hi_pet = json.dumps(dict(pet.NEW_PET, xp=10**80, decay=-114, streak=6, active_day=today_day,
                                 lines=[4_673_302, 2_161_847], badges={"pull-shark": 2}))
        res_full_damped = self._preview(login="visitor", counts=[10000, 500, 50, 50, 200, 200], pet=hi_pet)
        res_part_damped = self._preview(login="hidden", counts=[10000, None, 50, 50, 200, 200], pet=hi_pet)
        self.assertTrue(res_full_damped["damped"])
        self.assertTrue(res_part_damped["damped"])
        self.assertTrue(any("pre-scaling" in n for n in res_full_damped["notes"]))
        self.assertTrue(any("pre-scaling" in n for n in res_part_damped["notes"]))
        self.assertFalse(res_owner["damped"])

    def test_build_site_bundle_isolation_and_offline_manifest(self):
        with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryDirectory() as workdir:
            build_site.build(folder)
            py_root = Path(folder, "py")
            shipped = {p.relative_to(py_root).as_posix() for p in py_root.rglob("*") if p.is_file()}
            script = Path(folder, "app.js").read_text(encoding="utf8")
            modules = set(json.loads(re.search(r"const MODULES = (\[.*?\]);", script, re.S)[1].replace(",\n]", "\n]")))
            self.assertEqual(modules, shipped)
            # Zero CI-only modules or raw devicons.json (inlined into pet-stages.json) shipped to visitors' browsers
            for forbidden in ("metrics/github.py", "metrics/wakatime_card.py", "metrics/wakatime_archive.py",
                              "pet/github.py", "pet/lines.py", "pet/archive.py", "pet/cli.py", "data/devicons.json"):
                self.assertNotIn(forbidden, shipped)

            packed_obj = json.loads((py_root / "data" / "pet-stages.json").read_text(encoding="utf8"))
            self.assertIn("license", packed_obj)
            packed_core = packed_obj["stages"]
            packed_countries = json.loads((py_root / "data" / "pet-countries.json").read_text(encoding="utf8"))["stages"]
            self.assertEqual(len(packed_core) + len(packed_countries), len(pet.STAGES))
            for stage in packed_core:
                self.assertTrue(stage.get("icon", "data:").startswith(("data:", "rank:")), stage["name"])
            for c in packed_countries:
                self.assertNotIn("icon", c)

            # Offline service worker manifest covers every built static asset
            kept = set(json.loads(re.search(r"const FILES = (\[.*?\]);", Path(folder, "sw.js").read_text(encoding="utf8"), re.S)[1].replace(",\n]", "\n]")))
            files = {p.name for p in Path(folder).iterdir() if p.is_file()} | {"leaderboard/"} | {
                f"fonts/{f.name}" for f in (Path(folder) / "fonts").glob("*.woff2")}
            self.assertEqual(kept - {"./"}, files - {"index.html", "sw.js"})

            for route in ("index.html", "details.html", "leaderboard/index.html"):
                self.assertRegex((SITE_DIR / route).read_text(encoding="utf8"), r'Content-Security-Policy"[^>]*font-src \'self\'')

            # Isolated subprocess simulating Pyodide (ONLY _site/py on sys.path)
            code = (
                f"import json, sys, xml.etree.ElementTree as ET; "
                f"sys.path[:] = [{str(py_root)!r}] + [p for p in sys.path if '.github' not in p and p != '']; "
                "import preview, metrics as pa, pet; "
                "assert pa.wakatime_archive is None and pa.github is None and pet.lines is None and pet.cli is None; "
                f"out = json.loads(preview.preview({json.dumps(asked())!r})); "
                "ET.fromstring(out['card']); ET.fromstring(out['pet']); assert out['rank'] and out['multiplier']"
            )
            env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
            proc = subprocess.run([sys.executable, "-I", "-c", code], cwd=workdir, env=env, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)

    def test_emoji_fonts_last_and_brand_counter_js_regressions(self):
        fonts = re.search(r"font: 15px ([^;]+);", pet.STYLE)[1]
        self.assertLess(fonts.index("sans-serif"), fonts.index("Emoji"))
        # CodeRabbit regressions: userSpaceOnUse on Conqueror prism gradient, counter missing stays true until 200
        brand_js = (SITE_DIR / "brand.js").read_text(encoding="utf8")
        self.assertIn('id="bg-prism" gradientUnits="userSpaceOnUse"', brand_js)
        self.assertIn("login", brand_js)
        counter_js = (SITE_DIR / "counter.js").read_text(encoding="utf8")
        self.assertNotIn("missing = false; subscribe", counter_js)


class TestTranslationsAndCommand(unittest.TestCase):
    def test_translations_completeness_and_placeholders(self):
        table = json.loads((SITE_DIR / "translations.json").read_text(encoding="utf8"))
        holes = lambda text: sorted(re.findall(r"{\w+}", text))
        for english, others in table.items():
            self.assertEqual(len(others), 4, english)
            for other in others:
                self.assertTrue(other.strip(), english)
                self.assertEqual(holes(other), holes(english), english)
        for _, _, name in pet.STAGES:
            if name not in pet.NATIVE_STAGES:
                self.assertIn(name, table)
                for mood in pet.LOOKS[name][1]:
                    self.assertIn(mood, table)
        for key in ("×{n1} · Boost", "×{n1} · {n2}d Pet Streak", "×{n1} · {n2}-d Pet Streak", "🔥 Pet streak", *STREAK_LINES):
            self.assertIn(key, table)
        preview_src = (SITE_DIR / "preview.py").read_text(encoding="utf8")
        for note in re.findall(r'notes\.append\("(.+)"\)', preview_src):
            self.assertIn(note, table)
        app_src = (SITE_DIR / "app.js").read_text(encoding="utf8")
        for msg in re.findall(r'new Problem\("(.+?)"\)', app_src) + re.findall(r'const OUT = "(.+)";', app_src):
            self.assertIn(msg, table)
        for msg in re.findall(r'say\("(.+?)"', (SITE_DIR / "details.js").read_text(encoding="utf8")):
            self.assertIn(msg, table)
        for rel in ("details.html", "leaderboard/index.html"):
            page = (SITE_DIR / rel).read_text(encoding="utf8")
            part = re.sub(r'<!--.*?-->|<link rel=.icon.*?\n|<code.*?</code>|<option[^>]*translate="no"[^>]*>.*?</option>', "", page, flags=re.S)
            for text in filter(None, (" ".join(p.split()) for p in re.split(r"<[^>]+>", part))):
                if text not in {"#", "–", "← wikiepeidia.github.io"}:
                    self.assertIn(text, table, (rel, text))

    def test_details_command_is_read_only_and_cross_shell_safe(self):
        page = (SITE_DIR / "details.html").read_text(encoding="utf8")
        cmd = html.unescape(re.search(r'<code id="more-command".*?>(.*?)</code>', page, re.S)[1])
        self.assertTrue(cmd.startswith('gh api graphql -f query="{viewer{login '))
        self.assertNotRegex(cmd, r"mutation|token|email|nameWithOwner|\bname\b|\burl\b|\btitle\b")
        self.assertEqual(cmd.count('"'), 4)
        self.assertNotRegex(cmd, r"[$`!%^\\\n]")
        self.assertEqual(cmd.split('"')[::2], ["gh api graphql -f query=", " --jq ", ""])


if __name__ == "__main__":
    unittest.main()
