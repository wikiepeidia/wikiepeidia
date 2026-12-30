"""Unit tests for GitHub Actions workflows, README assets/contrast/security, and tools/ scripts."""

import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

import yaml

from tests.helpers import REPO_ROOT, SCRIPTS_DIR, WORKFLOWS_DIR
from tools import db_check, image_check, repository_stats as rs, schedule_gate as sg, status_card

README_PATH = REPO_ROOT / "README.md"
SVG_MIN = b'<svg xmlns="http://www.w3.org/2000/svg"/>'


def _load_workflow(name: str) -> dict:
    data = yaml.safe_load((WORKFLOWS_DIR / name).read_text(encoding="utf8"))
    if True in data and "on" not in data:
        data["on"] = data.pop(True)
    return data


def _luminance(hex_color: str) -> float:
    rgb = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    rgb = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def _contrast(a: str, b: str) -> float:
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


class TestWorkflowsAndReadme(unittest.TestCase):
    def test_workflows_yaml_crons_paths_scripts_and_gates(self):
        files = list(WORKFLOWS_DIR.glob("*.yml")) + list(WORKFLOWS_DIR.glob("*.yaml"))
        self.assertGreaterEqual(len(files), 1)
        deploys = {}
        for wf_path in files:
            data = _load_workflow(wf_path.name)
            raw = wf_path.read_text(encoding="utf8")
            with self.subTest(workflow=wf_path.name):
                for key in ("name", "on", "jobs"):
                    self.assertIn(key, data)
                self.assertTrue(data["jobs"])
                for entry in (data["on"].get("schedule") or []):
                    self.assertEqual(len(entry["cron"].split()), 5)
                for rel_path in ((data["on"].get("push") or {}).get("paths") or []):
                    if not any(ch in rel_path for ch in "*?[]"):
                        self.assertTrue((REPO_ROOT / rel_path).exists(), f"Missing trigger path: {rel_path}")
                if "schedule" in data["on"] and "target_branch" in raw:
                    self.assertIn("schedule_gate.py", raw)
                    self.assertIn("steps.gate.outputs.should_run == 'true'", raw)
                for job in data["jobs"].values():
                    steps = job.get("steps") or []
                    step_ids = {s["id"] for s in steps if "id" in s}
                    for step in steps:
                        for script in re.findall(r"python3?\s+([^\s]+\.py)", step.get("run") or ""):
                            self.assertTrue((REPO_ROOT / script).exists(), f"Missing script: {script}")
                        for ref_id in re.findall(r"steps\.([a-zA-Z0-9_-]+)\.outputs\.", yaml.safe_dump(step)):
                            self.assertIn(ref_id, step_ids)
                        if "ghaction-github-pages" in str(step.get("uses")):
                            deploys[step["with"]["target_branch"]] = step["with"].get("keep_history")
        self.assertEqual(set(deploys), {"metrics-output", "ai-quote-output", "pet-output", "output", "status-output"})
        self.assertEqual({b for b, kept in deploys.items() if kept is not True}, set())

    def test_metrics_dependabot_and_ai_quote_workflows(self):
        metrics_raw = (WORKFLOWS_DIR / "metrics.yml").read_text(encoding="utf8")
        for needle in ("metrics-overview.svg", "metrics-{activity,wakatime}.svg", "plugins_errors_fatal: 'yes'",
                       "config_padding: '0, 12'", "extras_css:", "line-height: 17px !important;",
                       ".field.calendar { display: none !important; }", "plugin_languages_other: 'yes'",
                       '[fill="#ededed"] { fill: #8b949e !important; }'):
            self.assertIn(needle, metrics_raw)
        self.assertRegex(metrics_raw, r"ghcr\.io/lowlighter/metrics@sha256:[0-9a-f]{64}")
        wf = _load_workflow("metrics.yml")
        by_id = {s["id"]: s for s in wf["jobs"]["render"]["steps"] if "id" in s}
        self.assertIn("github.token", by_id["repositories"]["env"]["GH_TOKEN"])
        self.assertIn("github.token", by_id["activity"]["env"]["GH_TOKEN"])

        dep = yaml.safe_load((REPO_ROOT / ".github" / "dependabot.yml").read_text(encoding="utf8"))
        actions = next(u for u in dep["updates"] if u["package-ecosystem"] == "github-actions")
        self.assertIn({"dependency-name": "lowlighter/metrics"}, actions["ignore"])
        action_ver = re.search(r"uses: lowlighter/metrics@v(\d+\.\d+)", metrics_raw)[1]
        self.assertIn(f'docker tag "$image" metrics:{action_ver}.0', metrics_raw)

        q_wf = _load_workflow("ai-quote.yml")
        q_raw = (WORKFLOWS_DIR / "ai-quote.yml").read_text(encoding="utf8")
        self.assertEqual(q_wf["on"]["schedule"][0]["cron"], "41 * * * *")
        for needle in ("GROK_API_KEY", "OPENROUTER_API_KEY", "ai-quote.svg", "ai-quote-output", "should_publish"):
            self.assertIn(needle, q_raw)

        readme = README_PATH.read_text(encoding="utf8")
        self.assertIn("ai-quote-output/images/ai-quote.svg", readme)
        for img in ("images/metrics-overview.svg", "images/metrics-activity.svg", "images/metrics-wakatime.svg"):
            self.assertIn(img, readme)
        for branch, _ in re.findall(r"https://raw\.githubusercontent\.com/wikiepeidia/wikiepeidia/([^/]+)/([^\s\"']+)", readme):
            self.assertIn(branch, {"metrics-output", "ai-quote-output", "pet-output", "output", "status-output"})

    @unittest.skipUnless(shutil.which("node"), "Node.js required to execute workflow extras_js")
    def test_metrics_extras_js_transforms_fields(self):
        steps = _load_workflow("metrics.yml")["jobs"]["render"]["steps"]
        template_js = next(s for s in steps if str(s.get("uses", "")).startswith("lowlighter/metrics"))["with"]["extras_js"]

        def run_extras(stats_obj, repo_count, fields):
            js_code = (template_js
                       .replace("${{ steps.repositories.outputs.stats }}", json.dumps(stats_obj))
                       .replace("${{ steps.activity.outputs.repo_count }}", repo_count)
                       .replace("${{ steps.activity.outputs.joined_date }}", "09/09/2018"))
            harness = (f'const fields = {json.dumps(fields)}.map(t => ({{textContent:t, svg:{{tag:"svg"}}, '
                       'querySelector(){return this.svg;}, replaceChildren(_s,n){this.textContent=n.data.trim();}}));\n'
                       'const document = {querySelectorAll(){return fields;}, createTextNode(s){return {data:s};}};\n'
                       f'{js_code}\nconsole.log(JSON.stringify(fields.map(f=>f.textContent)));')
            return json.loads(subprocess.check_output(["node", "-e", harness], text=True))

        self.assertEqual(
            run_extras({"releases": 1, "deployments": 102, "license": "MIT"}, "42+",
                       ["Joined GitHub 8 years ago", "Contributed to 19 repositories", "Prefers Apache-2.0 license",
                        "3 releases", "0 packages", "Unrelated field"]),
            ["Joined GitHub on 09/09/2018", "Contributed to 42+ public repositories", "Top license: MIT",
             "1 Release", "102 Deployments", "Unrelated field"],
        )
        self.assertEqual(
            run_extras({"releases": 999999, "deployments": 1, "license": None}, "1",
                       ["Contributed to 1 repository", "No license preference", "1 release", "1 package"]),
            ["Contributed to 1 public repositories", "No recognized license", "999999 Releases", "1 Deployment"],
        )

    def test_readme_assets_contrast_sections_and_no_secrets(self):
        readme = README_PATH.read_text(encoding="utf8")
        local_paths = set(re.findall(r'(?:src|href)="(images/[^"]+)"', readme))
        self.assertGreaterEqual(len(local_paths), 1)
        for rel in sorted(local_paths):
            asset = REPO_ROOT / rel
            self.assertTrue(asset.exists(), f"Missing README asset: {rel}")
            if asset.suffix.lower() == ".svg":
                ET.fromstring(asset.read_text(encoding="utf8"))

        named = {"white": "#ffffff", "black": "#000000"}
        norm = lambda c: (lambda s: ("#" + "".join(ch * 2 for ch in s[1:]) if len(s) == 4 else s).lower()
                          if s.startswith("#") and len(s) in (4, 7) else None)(named.get(c.strip().lower(), c.strip()))
        for rel in sorted(set(re.findall(r'src="(images/[^"]+\.svg)"', readme))):
            txt = (REPO_ROOT / rel).read_text(encoding="utf8")
            if "<image" in txt:
                continue
            root = ET.fromstring(txt)
            tile_bg, light_fg, dark_fg = None, set(), set()
            dark_blocks = re.findall(r"@media\s*\(\s*prefers-color-scheme\s*:\s*dark\s*\)\s*\{([\s\S]*?)\}\s*\}", txt)
            non_dark = re.sub(r"@media\s*\(\s*prefers-color-scheme\s*:\s*dark\s*\)\s*\{[\s\S]*?\}\s*\}", "", txt)
            light_fg |= {c for m in re.findall(r"fill\s*:\s*(#[0-9a-fA-F]{3,6}|white|black)", non_dark) if (c := norm(m))}
            dark_fg |= {c for b in dark_blocks for m in re.findall(r"fill\s*:\s*(#[0-9a-fA-F]{3,6}|white|black)", b) if (c := norm(m))}
            for el in root.iter():
                tag = el.tag.split("}")[-1]
                if tag == "rect" and tile_bg is None and (f := norm(el.attrib.get("fill", ""))):
                    tile_bg = f
                    continue
                if tag in ("path", "circle", "polygon", "ellipse", "polyline", "rect", "g", "text"):
                    light_fg |= {f for attr in ("fill", "stroke", "color") if (f := norm(el.attrib.get(attr, "")))}
                elif tag == "stop" and (f := norm(el.attrib.get("stop-color", ""))):
                    light_fg.add(f)
            dark_fg = dark_fg or set(light_fg)
            with self.subTest(icon=rel):
                if tile_bg:
                    self.assertGreaterEqual(max((_contrast(fg, tile_bg) for fg in light_fg), default=0), 3.0)
                    self.assertGreaterEqual(max([_contrast(tile_bg, "#ffffff")] + [_contrast(fg, "#ffffff") for fg in light_fg]), 3.0)
                    self.assertGreaterEqual(max([_contrast(tile_bg, "#0d1117")] + [_contrast(fg, "#0d1117") for fg in dark_fg]), 3.0)
                else:
                    self.assertGreaterEqual(max((_contrast(fg, "#ffffff") for fg in light_fg), default=0), 2.2)
                    self.assertGreaterEqual(max((_contrast(fg, "#0d1117") for fg in dark_fg), default=0), 3.0)

        # Key README structural invariants (productivity tools, vitest, rarely-used, frameworks, games, pet ordering)
        prod_row = re.search(r'<th align="left">Productivity tools</th><td>(.*?)</td>', readme, re.S).group(1)
        prod_imgs = re.findall(r'<img src="(images/[^"]+)" alt="([^"]+)" title="([^"]+)" width="32" height="32">', prod_row)
        self.assertEqual([a for _, a, _ in prod_imgs], ["Canva", "Microsoft Office", "Pandoc", "LaTeX", "FFmpeg"])
        self.assertIn("vitest-tile.svg", readme)
        self.assertIn("<!-- Crossed-out icon: I know it, but rarely use it. -->", readme)
        headings = re.findall(r"^## (.+)$", readme, re.M)
        self.assertEqual(headings[headings.index("Quotes") + 1], "Pet")
        self.assertLess(readme.index("## Socials"), readme.index("## Games"))
        self.assertLess(readme.index("## Games"), readme.index("## Support Me"))
        self.assertNotRegex(readme, r'=""\w')

        secret_patterns = (
            re.compile(r"gh[pousr]_[A-Za-z0-9_]{20,}"),
            re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
            re.compile(r"waka_[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"),
            re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
        )
        for path in [README_PATH, *SCRIPTS_DIR.rglob("*.py"), *WORKFLOWS_DIR.glob("*.yml")]:
            text = path.read_text(encoding="utf8")
            for pat in secret_patterns:
                self.assertIsNone(pat.search(text), f"Potential secret in {path}")

        # CodeRabbit V3 config: strictly manual-only (never auto-review under any circumstance) + frontmatter limits
        cr_cfg = yaml.safe_load((REPO_ROOT / ".coderabbit.yaml").read_text(encoding="utf8"))
        self.assertEqual(cr_cfg.get("version"), 3)
        self.assertIs(cr_cfg.get("inheritance"), False)
        self.assertIs(cr_cfg.get("verify", {}).get("auto_verify", {}).get("enabled"), False)
        auto_rev = cr_cfg.get("reviews", {}).get("auto_review", {})
        self.assertIs(auto_rev.get("enabled"), False)
        self.assertIs(auto_rev.get("incremental_review"), False)
        self.assertIs(auto_rev.get("drafts"), False)
        self.assertEqual(auto_rev.get("description_keyword", ""), "")
        self.assertEqual(auto_rev.get("labels", []), [])
        self.assertEqual(auto_rev.get("base_branches", []), [])
        approvals = cr_cfg.get("reviews", {}).get("behavior", {}).get("auto_approvals", {})
        self.assertNotIn("max_security_risk", approvals)
        self.assertNotIn("max_merge_risk", approvals)
        cr_docs = sorted((REPO_ROOT / ".coderabbit").rglob("*.md"))
        self.assertGreaterEqual(len(cr_docs), 4)
        for doc in cr_docs:
            raw_doc = doc.read_text(encoding="utf8")
            self.assertTrue(raw_doc.startswith("---\n"), f"{doc} missing YAML frontmatter")
            _, fm_text, body_text = raw_doc.split("---\n", 2)
            fm = yaml.safe_load(fm_text)
            self.assertRegex(str(fm.get("id", "")), r"^[A-Za-z0-9._-]{1,50}$", f"invalid id in {doc}")
            if "name" in fm:
                self.assertLessEqual(len(str(fm["name"])), 50, f"name exceeds 50 chars in {doc}")
            self.assertLessEqual(len(body_text), 10_000, f"body exceeds 10k chars in {doc}")


class TestTools(unittest.TestCase):
    def test_image_check_limits_and_problem_reporting(self):
        found = image_check.images(README_PATH.read_text(encoding="utf8"))
        allowed = image_check.limits("".join(p.read_text(encoding="utf8") for p in WORKFLOWS_DIR.glob("*.yml")))
        self.assertEqual({b for b, _ in found}, {"metrics-output", "ai-quote-output", "pet-output", "output"})
        self.assertEqual(allowed["ai-quote-output"], 3 * 3600)
        self.assertEqual(allowed["metrics-output"], 6 * 3600)
        self.assertEqual(image_check.problems(found, allowed, lambda b, p: SVG_MIN, lambda b: 60), [])

        wrong = image_check.problems(
            [("fresh", "a.svg"), ("stale", "b.svg"), ("gone", "c.svg"), ("fresh", "missing.svg"),
             ("fresh", "broken.svg"), ("fresh", "page.svg"), ("orphan", "d.svg")],
            {"fresh": 6 * 3600, "stale": 6 * 3600, "gone": 6 * 3600},
            lambda b, p: {"a.svg": SVG_MIN, "b.svg": SVG_MIN, "broken.svg": b"<svg", "page.svg": b"<html/>", "d.svg": SVG_MIN}.get(p),
            {"fresh": 3600, "stale": 7 * 3600, "orphan": 60}.get,
        )
        self.assertEqual(wrong[:4], ["gone: the branch doesn't exist", "orphan: no workflow publishes it",
                                     "stale: last updated 7h ago, more than its 6h", "fresh/missing.svg: missing"])
        self.assertTrue(wrong[4].startswith("fresh/broken.svg: broken SVG ("))
        self.assertEqual(wrong[5:], ["fresh/page.svg: not an SVG"])

    def test_status_card_healthy_grass_and_red_alert_error_modes(self):
        readme = README_PATH.read_text(encoding="utf8")
        wf_text = "".join(p.read_text(encoding="utf8") for p in WORKFLOWS_DIR.glob("*.yml"))
        ok_status = json.dumps({"last_api_ok": True, "consecutive_api_failures": 0}).encode()
        ok_arch = json.dumps([["Câu vui tiếng Việt 🌿", "Bếp (Song Tử)"]]).encode()
        healthy = status_card.collect_health(
            readme, wf_text,
            read_branch=lambda b, p: SVG_MIN,
            age_branch=lambda b: 60,
            ai_status_raw=ok_status,
            ai_archive_raw=ok_arch,
            workflow_conclusions={"ai-quote.yml": "success", "metrics.yml": "success"},
        )
        self.assertTrue(healthy["ok"])
        self.assertEqual(healthy["errors"], [])
        self.assertTrue(all(healthy["subsystems"].values()))

        # Silent AI failure (even while all SVGs exist & are fresh) + stale metrics + failed pet & CI workflows -> LAVA ALERT
        bad_status = json.dumps({"last_api_ok": False, "consecutive_api_failures": 2}).encode()
        broken = status_card.collect_health(
            readme, wf_text,
            read_branch=lambda b, p: SVG_MIN,
            age_branch=lambda b: 9 * 3600 if b == "metrics-output" else 60,
            ai_status_raw=bad_status,
            ai_archive_raw=ok_arch,
            workflow_conclusions={"pet.yml": "failure", "snake.yml": "success", "pages.yml": "failure", "image-check.yml": "failure"},
        )
        self.assertFalse(broken["ok"])
        self.assertFalse(broken["subsystems"]["ai"])
        self.assertFalse(broken["subsystems"]["metrics"])
        self.assertFalse(broken["subsystems"]["pet"])
        self.assertTrue(broken["subsystems"]["pacman"])
        self.assertFalse(broken["subsystems"]["ci"])
        self.assertTrue(any("AI API generation failed (2x)" in e for e in broken["errors"]))
        self.assertTrue(any("metrics-output: last updated 9h ago" in e for e in broken["errors"]))
        self.assertTrue(any("pet.yml: last run failure" in e for e in broken["errors"]))
        self.assertTrue(any("pages.yml: last run failure" in e for e in broken["errors"]))
        self.assertFalse(any("image-check.yml" in e for e in broken["errors"]))

        # Single-call batch workflow extraction handles pages.yml, CodeQL, generators, skips image-check.yml,
        # and ignores fork/PR runs targeting `main` (Devin PR #105 #1).
        extracted = status_card.extract_workflow_conclusions([
            {"id": 12, "path": ".github/workflows/pages.yml", "event": "pull_request", "head_branch": "main",
             "head_repository": {"full_name": "forker/wikiepeidia"}, "conclusion": "success"},
            {"id": 11, "path": ".github/workflows/pages.yml", "event": "push", "head_branch": "main",
             "head_repository": {"full_name": "forker/wikiepeidia"}, "conclusion": "success"},
            {"id": 10, "path": ".github/workflows/image-check.yml", "event": "push", "head_branch": "main", "conclusion": "failure"},
            {"id": 9, "path": ".github/workflows/pages.yml", "event": "push", "head_branch": "main",
             "head_repository": {"full_name": "wikiepeidia/wikiepeidia"}, "conclusion": "failure"},
            {"id": 8, "path": "dynamic/github-code-scanning/codeql", "event": "dynamic", "head_branch": "main", "conclusion": "success"},
            {"id": 7, "path": ".github/workflows/metrics.yml", "event": "schedule", "head_branch": "main", "conclusion": "success"},
            {"id": 6, "path": "dynamic/dependabot/dependabot-updates", "event": "dynamic", "head_branch": "main", "conclusion": "failure"},
        ], repo="wikiepeidia/wikiepeidia")
        self.assertEqual(extracted, {"pages.yml": "failure", "codeql": "success", "metrics.yml": "success"})

        with tempfile.TemporaryDirectory() as tmp:
            g_path = status_card.render_status_svg(healthy, "Thảo nguyên xanh <ok> 🌿", "Mèo (Song Tử)", Path(tmp) / "ok.svg")
            g_text = g_path.read_text(encoding="utf8")
            ET.fromstring(g_text)
            for token in ("SYSTEMS ONLINE", "CI ✓", "sun-rays", "moon-body", "stars", "hill1", "blade", "prefers-color-scheme: dark", "prefers-reduced-motion: reduce"):
                self.assertIn(token, g_text)
            # Reduced-motion media query MUST follow prefers-color-scheme: dark so .star/.firefly animations stop in dark mode!
            self.assertGreater(g_text.index("prefers-reduced-motion: reduce"), g_text.index("prefers-color-scheme: dark"))
            self.assertNotIn("<ok>", g_text)

            r_path = status_card.render_status_svg(
                broken,
                "إنذار بركاني {codeblock: خطأ < 1} <script>bad</script> 🌋",
                "حارس البركان (عطل)",
                Path(tmp) / "lava.svg",
            )
            r_text = r_path.read_text(encoding="utf8")
            ET.fromstring(r_text)
            for token in ("LAVA ALERT · 4/5 DOWN", "lava-front", "ember", "beacon", "AI ✗", "STATS ✗", "PET ✗", "PACMAN ✓", "CI ✗", "ERR:"):
                self.assertIn(token, r_text)
            self.assertNotIn("<script>", r_text)

            hell_health = {
                "ok": False,
                "subsystems": {"ai": False, "metrics": False, "pet": False, "pacman": False, "ci": False},
                "errors": ["ai-quote: failed", "metrics: failed", "pet: failed", "snake: timed_out", "pages.yml: failure"],
            }
            h_path = status_card.render_status_svg(
                hell_health,
                status_card.HELL_APOCALYPSE_QUOTES[0][0],
                status_card.HELL_APOCALYPSE_QUOTES[0][1],
                Path(tmp) / "hell.svg",
            )
            h_text = h_path.read_text(encoding="utf8")
            ET.fromstring(h_text)
            for token in ("LITERAL HELL · 5/5 DOWN", "eclipse-ring", "flame-back", "flame-core", "trident", "AI ✗", "STATS ✗", "PET ✗", "PACMAN ✗", "CI ✗"):
                self.assertIn(token, h_text)

    def test_repository_stats_compute_and_main(self):
        repo = lambda rel=0, dep=0, spdx=None: {"releases": {"totalCount": rel}, "deployments": {"totalCount": dep},
                                                "licenseInfo": {"spdxId": spdx} if spdx is not None else None}
        pages = lambda *lists: [{"data": {"user": {"repositories": {"nodes": n}}}} for n in lists]
        self.assertEqual(rs.compute_stats(pages([repo(2, 1, "MIT"), repo(3, 40, "Apache-2.0"), repo(0, 0, "NOASSERTION"), repo()])),
                         {"releases": 5, "deployments": 41, "license": "Apache-2.0"})
        self.assertEqual(rs.compute_stats(pages([])), {"releases": 0, "deployments": 0, "license": None})
        self.assertEqual(rs.compute_stats(pages([None, {"releases": {"totalCount": 4}}, repo(2, 5, "MIT")])[0]),
                         {"releases": 6, "deployments": 5, "license": "MIT"})
        for bad in ([], [{"data": {"user": None}}], [{"data": None}], [{"data": {"user": {"repositories": None}}}]):
            with self.subTest(bad=bad), self.assertRaises(RuntimeError):
                rs.compute_stats(bad)
        with tempfile.TemporaryDirectory() as tmp:
            gh_out = Path(tmp) / "out.txt"
            with patch.dict(os.environ, {"GITHUB_REPOSITORY_OWNER": "wikiepeidia", "GITHUB_OUTPUT": str(gh_out)}), \
                 patch.object(rs, "gh", return_value=pages([repo(7, 3, "MIT")])):
                rs.main()
            self.assertEqual(json.loads(gh_out.read_text(encoding="utf8").strip().removeprefix("stats=")),
                             {"releases": 7, "deployments": 3, "license": "MIT"})

    def test_schedule_gate_fresh_stale_fallback_and_cli(self):
        proc = lambda rc=0, out="": subprocess.CompletedProcess([], rc, out, "")
        for ev in ("workflow_dispatch", "push", ""):
            self.assertTrue(sg.should_run_workflow("metrics-output", 7200, event_name=ev,
                                                   run_fn=lambda *a, **k: self.fail("should not call git")))
        # Post-CI workflow_run gating: always alert on failure, always run after Rank preview page, skip healthy generator noise, run on recovery!
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(sg.should_run_workflow("status-output", 18000, event_name="workflow_run", workflow_name="Generate AI quote", workflow_conclusion="skipped", run_fn=lambda *a, **k: self.fail("skip")))
            self.assertTrue(sg.should_run_workflow("status-output", 18000, event_name="workflow_run", workflow_name="Generate AI quote", workflow_conclusion="failure", run_fn=lambda *a, **k: self.fail("fail")))
            self.assertTrue(sg.should_run_workflow("status-output", 18000, event_name="workflow_run", workflow_name="Rank preview page", workflow_conclusion="success", run_fn=lambda *a, **k: self.fail("ci")))
            self.assertFalse(sg.should_run_workflow("status-output", 18000, event_name="workflow_run", workflow_name="Generate AI quote", workflow_conclusion="success", run_fn=lambda cmd, **k: proc(0, '{"ok": true}' if "status.json" in " ".join(cmd) else '{"last_api_ok": true, "consecutive_api_failures": 0}' if "ai-quote-status.json" in " ".join(cmd) else "")))
            self.assertTrue(sg.should_run_workflow("status-output", 18000, event_name="workflow_run", workflow_name="Generate AI quote", workflow_conclusion="success", run_fn=lambda cmd, **k: proc(0, '{"ok": false}' if "status.json" in " ".join(cmd) else '{"last_api_ok": true, "consecutive_api_failures": 0}' if "ai-quote-status.json" in " ".join(cmd) else "")))
            # Devin PR #105 #2: silent AI quote API failure (workflow exited success via archive rotation) triggers immediate check!
            self.assertTrue(sg.should_run_workflow("status-output", 18000, event_name="workflow_run", workflow_name="Generate AI quote", workflow_conclusion="success", run_fn=lambda cmd, **k: proc(0, '{"last_api_ok": false, "consecutive_api_failures": 1}' if "ai-quote-status.json" in " ".join(cmd) else '{"ok": true}' if "status.json" in " ".join(cmd) else "")))
            # Post-merge race prevention: defer push/success workflow_run while another tracked main workflow for the same SHA is still running;
            # then run once when the final push-triggered workflow (e.g. metrics.yml) completes; NEVER defer a failure!
            active_payload = json.dumps({"workflow_runs": [
                {"id": 101, "name": "Generate GitHub profile metrics", "path": ".github/workflows/metrics.yml",
                 "status": "in_progress", "event": "push", "head_branch": "main", "head_sha": "abc123",
                 "head_repository": {"full_name": "wikiepeidia/wikiepeidia"}, "created_at": "2026-12-30T09:41:03Z"},
                {"id": 102, "name": "Generate AI quote", "path": ".github/workflows/ai-quote.yml",
                 "status": "in_progress", "event": "push", "head_branch": "main", "head_sha": "abc123",
                 "head_repository": {"full_name": "wikiepeidia/wikiepeidia"}, "created_at": "2026-12-30T09:41:03Z"},
            ]})
            done_payload = json.dumps({"workflow_runs": [
                {"id": 101, "name": "Generate GitHub profile metrics", "path": ".github/workflows/metrics.yml",
                 "status": "completed", "event": "push", "head_branch": "main", "head_sha": "abc123",
                 "head_repository": {"full_name": "wikiepeidia/wikiepeidia"}, "created_at": "2026-12-30T09:41:03Z"},
            ]})
            now_merge = 1_798_623_720  # 2026-12-30T09:42:00Z
            with patch.dict(os.environ, {"GH_TOKEN": "tok", "GITHUB_REPOSITORY": "wikiepeidia/wikiepeidia"}):
                self.assertFalse(sg.should_run_workflow(
                    "status-output", 18000, event_name="push", head_sha="abc123", now=now_merge,
                    run_fn=lambda cmd, **k: proc(0, active_payload),
                ))
                self.assertFalse(sg.should_run_workflow(
                    "status-output", 18000, event_name="workflow_run", workflow_name="Generate AI quote",
                    workflow_conclusion="success", workflow_event="push", head_sha="abc123", workflow_run_id="102",
                    now=now_merge, run_fn=lambda cmd, **k: proc(0, active_payload),
                ))
                # Failure still alerts immediately even while another workflow is still running!
                self.assertTrue(sg.should_run_workflow(
                    "status-output", 18000, event_name="workflow_run", workflow_name="Rank preview page",
                    workflow_conclusion="failure", workflow_event="push", head_sha="abc123", now=now_merge,
                    run_fn=lambda *a, **k: self.fail("should alert immediately on failure"),
                ))
                # Once metrics.yml (last push workflow) completes, check runs even when status-output was already healthy!
                self.assertTrue(sg.should_run_workflow(
                    "status-output", 18000, event_name="workflow_run", workflow_name="Generate GitHub profile metrics",
                    workflow_conclusion="success", workflow_event="push", head_sha="abc123", workflow_run_id="101",
                    now=now_merge, run_fn=lambda cmd, **k: proc(0, done_payload),
                ))
                # Different head_sha (README-only push while an older scheduled metrics run is active) does NOT defer!
                self.assertTrue(sg.should_run_workflow(
                    "status-output", 18000, event_name="push", head_sha="zzz999", now=now_merge,
                    run_fn=lambda cmd, **k: proc(0, active_payload),
                ))
        # Verify image-check.yml wires workflow_run after Rank preview page & generator workflows on main (excluding PR runs)
        ic_wf = _load_workflow("image-check.yml")
        wf_run = ic_wf["on"]["workflow_run"]
        self.assertIn("Rank preview page", wf_run["workflows"])
        self.assertEqual(wf_run["branches"], ["main"])
        self.assertEqual(wf_run["types"], ["completed"])
        self.assertIn("rust/**", ic_wf["on"]["push"]["paths"])
        self.assertIn("pull_request", ic_wf["jobs"]["check"]["if"])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(sg.should_run_workflow("metrics-output", 7200, event_name="schedule", now=1_700_003_600,
                                                    run_fn=lambda c, **k: proc(0, "1700000000\n") if "log" in c else proc(0)))
            self.assertTrue(sg.should_run_workflow("metrics-output", 7200, event_name="schedule", now=1_700_010_000,
                                                   run_fn=lambda c, **k: proc(0, "1700000000\n") if "log" in c else proc(0)))
            for runner in (lambda *a, **k: proc(1), lambda c, **k: proc(1) if "log" in c else proc(0),
                           lambda c, **k: proc(0, "bad") if "log" in c else proc(0)):
                self.assertTrue(sg.should_run_workflow("ai-quote-output", 3000, event_name="schedule", run_fn=runner))
        with self.assertRaises(SystemExit):
            sg.main(["only-one"])
        with tempfile.TemporaryDirectory() as tmp:
            gh_out = Path(tmp) / "out.txt"
            with patch.dict(os.environ, {"GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_OUTPUT": str(gh_out)}):
                self.assertEqual(sg.main(["metrics-output", "7200"]), 0)
            self.assertEqual(gh_out.read_text(encoding="utf8").strip(), "should_run=true")

    def test_db_check_read_only_privacy_and_partial_tables(self):
        # Workflow is manual-only with contents:read and inspect.sql exists in database/
        db_wf = _load_workflow("db-check.yml")
        self.assertEqual(list(db_wf["on"].keys()), ["workflow_dispatch"])
        self.assertEqual(db_wf["jobs"]["inspect"]["permissions"], {"contents": "read"})
        sql_text = (REPO_ROOT / "database" / "inspect.sql").read_text(encoding="utf8")
        for tbl in db_check.EXPECTED_TABLES:
            self.assertIn(tbl, sql_text)
        # Devin Review regression: coverage queries count recorded "0" pure_xp scores (not only positive leaderboard rows)
        self.assertIn("pure_xp ~ '^(0|[1-9][0-9]*)$'", db_check.SAFE_TABLE_QUERIES["pet_visits"])
        self.assertIn("pure_xp ~ '^(0|[1-9][0-9]*)$'", sql_text)

        # Privacy guard: safe CI queries must never select raw private JSON blobs
        all_sql = "\n".join([*(s for s, _ in db_check.OVERVIEW_QUERIES), *db_check.SAFE_TABLE_QUERIES.values()])
        for forbidden in ("summary", "all_time_since_today", "stats_all_time", "jsonb_pretty", "DELETE ", "UPDATE ", "INSERT ", "DROP "):
            self.assertNotIn(forbidden, all_sql)

        # Missing DATABASE_URL returns non-zero cleanly
        with contextlib.redirect_stdout(io.StringIO()):
            report, err = db_check.run_check(endpoint_fn=lambda: None)
        self.assertIsNone(report)
        self.assertIn("DATABASE_URL", err)

        # Partial tables (fresh DB missing pet_state & wakatime_snapshots) render cleanly to GITHUB_STEP_SUMMARY
        calls = []

        def fake_query(stmts):
            calls.append(stmts)
            if len(calls) == 1:
                return [
                    [["PostgreSQL 16.4, compiled by gcc", "neondb", "12 MB", "2026-12-27 12:00:00"]],
                    [["pet_visits", "42", "32 kB", "16 kB", "48 kB"], ["wakatime_days", "10", "16 kB", "16 kB", "32 kB"]],
                    [["pet_visits", "issue_number", "integer", "NO", ""]],
                    [["pet_visits", "pet_visits_pkey", "CREATE UNIQUE INDEX pet_visits_pkey ON public.pet_visits (issue_number)"]],
                ]
            return [
                [["42", "39", "3", "5", "2026-12-10 01:00", "2026-12-27 11:00"]],
                [["10", "2026-12-18", "2026-12-27", "0", "2026-12-27 11:05"]],
            ]

        with tempfile.TemporaryDirectory() as tmp:
            summary = Path(tmp) / "summary.md"
            with patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(summary)}), \
                 patch.object(db_check.wakatime_archive, "endpoint", return_value=("https://api.example/sql", "redacted")), \
                 patch.object(db_check.wakatime_archive, "query", side_effect=fake_query), \
                 contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(db_check.main(), 0)
            out = summary.read_text(encoding="utf8")
            self.assertIn("Neon Postgres Health & Schema Check", out)
            self.assertIn("2/5 present", out)
            self.assertIn("`pet_state`", out)
            self.assertIn("| 42 | 39 | 3 | 5 |", out)
            self.assertNotIn("redacted", out)

    def test_agents_wiki_easter_eggs_and_github_transport_isolation(self):
        # AGENTS.md stays under Devin Review's 16 KiB auto-load cap; DeepWiki stays <= 30 pages
        self.assertLess((REPO_ROOT / "AGENTS.md").stat().st_size, 16_384)
        wiki = json.loads((REPO_ROOT / ".devin" / "wiki.json").read_text(encoding="utf8"))
        self.assertLessEqual(len(wiki["pages"]), 30)
        titles = {p["title"] for p in wiki["pages"]}
        for page in wiki["pages"]:
            if "parent" in page:
                self.assertIn(page["parent"], titles)
        for egg in ("LICENSE", "docs/ACCESSIBILITY.md", "docs/CODE_OF_CONDUCT.md", "docs/CONTRIBUTING.md",
                    "docs/SECURITY.md", "docs/SUPPORT.md", "docs/TODO.MD", "docs/HANDOVER.md", ".devin/NOTICE.MD"):
            self.assertTrue((REPO_ROOT / egg).exists(), f"Easter egg missing: {egg}")

        # CodeRabbit regression: broken WakaTime-only theme config must never block importing metrics.github
        code = (
            f"import json, sys; sys.path.insert(0, {str(SCRIPTS_DIR)!r}); "
            "orig = json.loads; "
            "json.loads = lambda s, *a, **k: (lambda d: {x: y for x, y in d.items() if x != 'waka_themes'} "
            "if isinstance(d, dict) and 'waka_themes' in d else d)(orig(s, *a, **k)); "
            "import metrics; from metrics import github; "
            "assert callable(github.gh) and metrics.github is github and metrics.wakatime_card is None"
        )
        proc = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)

    def test_fast_runner_rust_filter_is_case_insensitive(self):
        # Devin Review PR #87 regression: mixed-case filters like `--all RANK` must lowercase Cargo test args.
        from tests import fast
        seen_cmds = []

        def fake_run(cmd, **kw):
            seen_cmds.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, "test result: ok. 4 passed; 0 failed;\n", "")

        with patch.object(fast.shutil, "which", return_value="cargo"), patch.object(fast.subprocess, "run", side_effect=fake_run):
            passed, _, err = fast.run_rust(["RANK", "Pet"])
        self.assertEqual((passed, err), (4, ""))
        self.assertEqual(seen_cmds[0][-3:], ["--", "rank", "pet"])


if __name__ == "__main__":
    unittest.main()
