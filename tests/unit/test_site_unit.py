"""Unit tests for site/preview.py, tools/build_site.py, translations.json, brand/counter JS, and details command."""

import contextlib
import html
import io
import json
import os
import re
import shutil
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
        with tempfile.TemporaryDirectory() as folder:
            stale_py = Path(folder) / "py" / "stale.py"
            stale_py.parent.mkdir(parents=True, exist_ok=True)
            stale_py.write_text("# obsolete pyodide artifact\n", encoding="utf8")
            build_site.build(folder)
            site_root = Path(folder)
            self.assertFalse((site_root / "py").exists())
            wasm_file = site_root / "wasm" / "rank_engine.wasm"
            self.assertTrue(wasm_file.is_file())
            wasm_bytes = wasm_file.read_bytes()
            self.assertEqual(wasm_bytes[:4], b"\x00asm")
            self.assertLess(len(wasm_bytes), 1_000_000)

            # Zero Python files or raw devicons.json shipped to visitors' browsers
            all_built = {p.relative_to(site_root).as_posix() for p in site_root.rglob("*") if p.is_file()}
            self.assertEqual([p for p in all_built if p.endswith(".py")], [])
            self.assertNotIn("data/devicons.json", all_built)

            data_root = site_root / "data"
            shipped_data = {f"data/{p.name}" for p in data_root.iterdir() if p.is_file()}
            engine_js = (site_root / "wasm-engine.js").read_text(encoding="utf8")
            declared_data = set(json.loads(re.search(r"export const DATA_FILES = (\[.*?\]);", engine_js, re.S)[1].replace(",\n]", "\n]")))
            self.assertEqual(declared_data, shipped_data)

            packed_obj = json.loads((data_root / "pet-stages.json").read_text(encoding="utf8"))
            self.assertIn("license", packed_obj)
            packed_core = packed_obj["stages"]
            packed_countries = json.loads((data_root / "pet-countries.json").read_text(encoding="utf8"))["stages"]
            self.assertEqual(len(packed_core) + len(packed_countries), len(pet.STAGES))
            for stage in packed_core:
                self.assertTrue(stage.get("icon", "data:").startswith(("data:", "rank:")), stage["name"])
            for c in packed_countries:
                self.assertNotIn("icon", c)

            # Offline service worker manifest covers every built static asset (including WASM & data JSONs)
            kept = set(json.loads(re.search(r"const FILES = (\[.*?\]);", Path(folder, "sw.js").read_text(encoding="utf8"), re.S)[1].replace(",\n]", "\n]")))
            files = {p.name for p in site_root.iterdir() if p.is_file()} | {"leaderboard/"} | {
                f"fonts/{f.name}" for f in (site_root / "fonts").glob("*.woff2")} | {"wasm/rank_engine.wasm"} | shipped_data
            self.assertEqual(kept - {"./"}, files - {"index.html", "sw.js"})

            for route in ("index.html", "details.html", "leaderboard/index.html"):
                csp = (SITE_DIR / route).read_text(encoding="utf8")
                self.assertRegex(csp, r'Content-Security-Policy"[^>]*font-src \'self\'')
                self.assertNotIn("cdn.jsdelivr.net", csp)

    @unittest.skipUnless(shutil.which("node"), "Node.js required to execute compiled WASM module")
    @patch("preview.time.time", return_value=PET_NOW)
    def test_wasm_engine_matches_python_preview_parity(self, _clock):
        today_day = pet.utc_day(PET_NOW)
        cases = {
            "normal": asked(pet=json.dumps(dict(pet.NEW_PET, xp=5000, owner="wikiepeidia", rank="B+", score=45.0,
                                                last_fed=PET_NOW - 7200, decay=0, active_day=today_day))),
            "conqueror": asked(login="conqueror", created_at="2014-01-01T00:00:00Z",
                               counts=[250_000, 3_000, 5_000, 5_000, 1_200_000, 90_000],
                               pet=json.dumps(dict(pet.NEW_PET, xp=10 * (26_112_016 ** 2), decay=-7, streak=2,
                                                   active_day=today_day, last_fed=PET_NOW - 100))),
            "unknown_missing_pr": asked(counts=[2560, None, 20, 65, 12, 30],
                                        pet=json.dumps(dict(pet.NEW_PET, xp=5000, last_fed=PET_NOW - 100))),
            "commits_refused": asked(counts=[None, *COUNTS[1:]], commits_refused=True, pet=json.dumps(pet.NEW_PET)),
            "commits_partial": asked(counts=[484_000_000, *COUNTS[1:]], commits_partial=True, pet=json.dumps(pet.NEW_PET)),
            "missing_calendar": asked(days=None, pet=json.dumps(pet.NEW_PET)),
            "owner_visit": asked(login="wikiepeidia",
                                 pet=json.dumps(dict(pet.NEW_PET, xp=100_000_000, owner="wikiepeidia", rank="B+",
                                                     score=45.0, lines=[6_000_000, 2_000_000], decay=-5, active_day=today_day))),
            "dormant_png": asked(login="dormantdev",
                                 pet=json.dumps(dict(pet.NEW_PET, xp=10 * (26_112_016 ** 2), decay=10, streak=0,
                                                     active_day=today_day - 15, last_fed=PET_NOW - 86400 * 5))),
            "giant_damped_streak": asked(login="visitor", counts=[10_000, 500, 50, 50, 200, 200],
                                         pet=json.dumps(dict(pet.NEW_PET, xp=10**80, decay=-114, streak=6,
                                                             active_day=today_day, lines=[4_673_302, 2_161_847],
                                                             badges={"pull-shark": 2}, last_fed=PET_NOW - 300))),
            "native_country": asked(login="dev",
                                    pet=json.dumps(dict(pet.NEW_PET, xp=10 * (35_000_000 ** 2), decay=10,
                                                        active_day=today_day - 15, last_fed=PET_NOW - 300))),
            "exact_1e25_halfway": asked(counts=[2560, None, 20, 65, 12, 30],
                                        pet=json.dumps(dict(pet.NEW_PET, xp=10**25 + 10**13, last_fed=PET_NOW - 100))),
            "live_367_digit_exact": asked(counts=[2560, None, 20, 65, 12, 30],
                                          pet=json.dumps(dict(pet.NEW_PET, xp=int("5" + "3" * 366), last_fed=PET_NOW - 100))),
            "ranked_damped_367_digit_feed": asked(
                login="visitor",
                counts=[1800, 140, 45, 220, 25, 18],
                pet=json.dumps(dict(pet.NEW_PET, xp=int("5" + "3" * 366), owner="wikiepeidia", rank="A-",
                                    score=35.967, last_fed=PET_NOW - 100, active_day=today_day)),
            ),
            "exact_37_5_cutoff": asked(
                login="cutoff",
                counts=[1000, 50, 0, 2, 550, 50],
                pet=json.dumps(dict(pet.NEW_PET, xp=5000, last_fed=PET_NOW - 100)),
            ),
            "fractional_low_rank_high_pet": asked(login="newbie", counts=[1, 0, 0, 0, 0, 0],
                                                  pet=json.dumps(dict(pet.NEW_PET, xp=10**80, decay=0,
                                                                      active_day=today_day, last_fed=PET_NOW - 100))),
            "sci_truncation_9_9e0": asked(counts=[2560, None, 20, 65, 12, 30],
                                          pet='{"xp":9.9e0,"feeds":1,"plays":0,"last_fed":null,"recent":[]}'),
            "legacy_dormant_zero_xp": asked(counts=[2560, None, 20, 65, 12, 30],
                                            pet=json.dumps(dict(pet.NEW_PET, xp=5000, last_fed=PET_NOW - 100,
                                                                recent=[["sleepy", "feed", PET_NOW - 100, "B", 0, "🍖"]]))),
        }

        with tempfile.TemporaryDirectory() as folder:
            build_site.build(folder)
            node_script = r"""
const fs = require("fs");
const path = require("path");
const [siteDir, reqPath, nowSecsStr] = process.argv.slice(1);
const wasmBytes = fs.readFileSync(path.join(siteDir, "wasm", "rank_engine.wasm"));
const bundle = JSON.stringify({
  card_themes: JSON.parse(fs.readFileSync(path.join(siteDir, "data", "card-themes.json"), "utf8")),
  streak_copy: JSON.parse(fs.readFileSync(path.join(siteDir, "data", "streak-copy.json"), "utf8")),
  pet_stages: JSON.parse(fs.readFileSync(path.join(siteDir, "data", "pet-stages.json"), "utf8")),
  pet_countries: JSON.parse(fs.readFileSync(path.join(siteDir, "data", "pet-countries.json"), "utf8")),
});
const requests = JSON.parse(fs.readFileSync(reqPath, "utf8"));
const nowSecs = Number(nowSecsStr);
const enc = new TextEncoder();
const dec = new TextDecoder();

(async () => {
  const { instance } = await WebAssembly.instantiate(wasmBytes, {});
  const ex = instance.exports;
  function writeUtf8(s) {
    const b = enc.encode(s);
    const p = ex.wasm_alloc(b.length);
    new Uint8Array(ex.memory.buffer, p, b.length).set(b);
    return [p, b.length];
  }
  const [bp, bl] = writeUtf8(bundle);
  const rc = ex.wasm_init(bp, bl);
  ex.wasm_dealloc(bp, bl);
  if (rc !== 0) throw new Error("wasm_init failed: " + rc);

  const out = {};
  for (const [name, payload] of Object.entries(requests)) {
    const [p, l] = writeUtf8(JSON.stringify(payload));
    const op = ex.wasm_preview(p, l, nowSecs, 12345, 67890);
    const ol = ex.wasm_result_len();
    ex.wasm_dealloc(p, l);
    const txt = dec.decode(new Uint8Array(ex.memory.buffer, op, ol));
    ex.wasm_dealloc(op, ol);
    out[name] = JSON.parse(txt);
  }
  process.stdout.write(JSON.stringify(out));
})().catch((e) => { console.error(e); process.exit(1); });
"""
            req_file = Path(folder, "_requests.json")
            req_file.write_text(json.dumps(cases), encoding="utf8")
            proc = subprocess.run(
                ["node", "-e", node_script, folder, str(req_file), str(PET_NOW)],
                capture_output=True, text=True, encoding="utf8",
            )
            self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
            wasm_results = json.loads(proc.stdout)

        exact_fields = (
            "rank", "tier", "multiplier", "total_multiplier", "damped", "rank_part", "stats_part",
            "level_bonus", "decay", "lines_bonus", "badges_bonus", "counts", "feed", "play", "code",
            "login", "conquered", "streak", "notes",
        )
        for name, payload in cases.items():
            if name == "ranked_damped_367_digit_feed":
                # Match the exact base roll and treat emoji drawn by WASM SplitMix64(12345, 67890)
                def _sm64_next(state):
                    state = (state + 0x9E3779B97F4A7C15) & ((1 << 64) - 1)
                    z = ((state ^ (state >> 30)) * 0xBF58476D1CE4E5B9) & ((1 << 64) - 1)
                    z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & ((1 << 64) - 1)
                    return state, (z ^ (z >> 31)) & ((1 << 64) - 1)

                st = (((67890 << 32) | 12345) ^ 0x9E3779B97F4A7C15) & ((1 << 64) - 1)
                st, r1 = _sm64_next(st)
                st, r2 = _sm64_next(st)
                wasm_base = 5 + (r1 % 11)
                wasm_treat = pet.FOODS[r2 % len(pet.FOODS)]
                with patch("random.randint", return_value=wasm_base), patch("random.choice", return_value=wasm_treat):
                    py_res = self._preview(**payload)
            else:
                py_res = self._preview(**payload)
            w_res = wasm_results[name]
            with self.subTest(case=name):
                self.assertNotIn("error", w_res)
                for key in exact_fields:
                    self.assertEqual(w_res.get(key), py_res.get(key), f"{name}.{key}")
                if "score" in py_res:
                    self.assertAlmostEqual(w_res["score"], py_res["score"], places=9)
                else:
                    self.assertNotIn("score", w_res)
                # Both SVGs parse as valid XML and rank card matches Python closely
                ET.fromstring(w_res["card"])
                ET.fromstring(w_res["pet"])
                self.assertEqual(w_res["card"], py_res["card"], f"{name}.card SVG mismatch")
                if name == "conqueror":
                    self.assertGreater(len(w_res["giants"]), 50)
                else:
                    self.assertEqual(w_res["giants"], [])
                if name == "dormant_png":
                    self.assertIn("data:image/png;base64,", w_res["pet"])
                if name == "native_country":
                    self.assertIn("Việt Nam", w_res["pet"])
                    self.assertIn('translate="no"', w_res["pet"])
                if name in (
                    "unknown_missing_pr",
                    "exact_1e25_halfway",
                    "live_367_digit_exact",
                    "ranked_damped_367_digit_feed",
                    "sci_truncation_9_9e0",
                    "legacy_dormant_zero_xp",
                ):
                    self.assertEqual(w_res["pet"], py_res["pet"], f"{name}.pet SVG mismatch")
                if name == "exact_1e25_halfway":
                    self.assertIn(">50%</text>", w_res["pet"])
                if name == "sci_truncation_9_9e0":
                    self.assertIn("Unhatched Ticket", w_res["pet"])
                if name == "legacy_dormant_zero_xp":
                    self.assertNotIn('<g class="board-page board-top">', w_res["pet"])
                if name == "ranked_damped_367_digit_feed":
                    self.assertTrue(w_res["damped"])
                if name == "exact_37_5_cutoff":
                    self.assertEqual(w_res["rank"], "A-")
                    self.assertEqual(w_res["score"], 37.5)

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
        rust_preview_src = (REPO_ROOT / "rust" / "src" / "preview.rs").read_text(encoding="utf8")
        for note in re.findall(r'notes\.push\("(.+)"\)', rust_preview_src):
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

    def test_fast_runner_only_prebuilds_wasm_for_site_build_tests(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("fast_runner_mod", REPO_ROOT / "tests" / "fast.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.assertFalse(mod._needs_wasm_prebuild([
            "unit.test_site_unit.TestTranslationsAndCommand.test_details_command_is_read_only_and_cross_shell_safe",
        ]))
        self.assertTrue(mod._needs_wasm_prebuild([
            "unit.test_site_unit.TestPreviewAndBuild.test_wasm_engine_matches_python_preview_parity",
        ]))
        self.assertTrue(mod._needs_wasm_prebuild([
            "unit.test_site_unit.TestPreviewAndBuild.test_build_site_bundle_isolation_and_offline_manifest",
        ]))
        self.assertTrue(mod._needs_wasm_prebuild([
            "tests.browser.test_site.TestSite.test_index_loads",
        ]))


if __name__ == "__main__":
    unittest.main()
