"""Unit tests validating GitHub Actions workflows, README integrity, extras_js, and security."""

import json
import re
import shutil
import subprocess
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS_DIR = REPO_ROOT / ".github" / "workflows"
README_PATH = REPO_ROOT / "README.md"


def _load_workflow(name: str) -> dict:
    data = yaml.safe_load((WORKFLOWS_DIR / name).read_text(encoding="utf8"))
    if True in data and "on" not in data:
        data["on"] = data.pop(True)
    return data


class TestWorkflows(unittest.TestCase):
    def test_all_workflows_are_valid_yaml_with_required_keys(self):
        files = list(WORKFLOWS_DIR.glob("*.yml")) + list(WORKFLOWS_DIR.glob("*.yaml"))
        self.assertGreaterEqual(len(files), 1, "Expected at least one workflow file")
        for wf_path in files:
            with self.subTest(workflow=wf_path.name):
                data = _load_workflow(wf_path.name)
                self.assertIn("name", data)
                self.assertIn("on", data)
                self.assertIn("jobs", data)
                self.assertTrue(data["jobs"], "Workflow must define at least one job")

    def test_cron_schedules_have_five_fields(self):
        for wf_path in WORKFLOWS_DIR.glob("*.yml"):
            data = _load_workflow(wf_path.name)
            schedules = (data.get("on") or {}).get("schedule") or []
            for entry in schedules:
                cron = entry["cron"]
                with self.subTest(workflow=wf_path.name, cron=cron):
                    self.assertEqual(len(cron.split()), 5, f"Invalid cron expression: {cron}")

    def test_push_paths_exist_in_repo(self):
        for wf_path in WORKFLOWS_DIR.glob("*.yml"):
            data = _load_workflow(wf_path.name)
            push = (data.get("on") or {}).get("push") or {}
            for rel_path in push.get("paths") or []:
                if any(ch in rel_path for ch in "*?[]"):
                    continue
                with self.subTest(workflow=wf_path.name, path=rel_path):
                    self.assertTrue((REPO_ROOT / rel_path).exists(), f"Missing trigger path: {rel_path}")

    def test_referenced_python_scripts_and_step_outputs_exist(self):
        for wf_path in WORKFLOWS_DIR.glob("*.yml"):
            data = _load_workflow(wf_path.name)
            for job_name, job in (data.get("jobs") or {}).items():
                steps = job.get("steps") or []
                step_ids = {step["id"] for step in steps if "id" in step}
                for step in steps:
                    run_cmd = step.get("run") or ""
                    for script in re.findall(r"python3?\s+([^\s]+\.py)", run_cmd):
                        with self.subTest(workflow=wf_path.name, job=job_name, script=script):
                            self.assertTrue((REPO_ROOT / script).exists(), f"Missing script: {script}")
                    blob = yaml.safe_dump(step)
                    for ref_id in re.findall(r"steps\.([a-zA-Z0-9_-]+)\.outputs\.", blob):
                        with self.subTest(workflow=wf_path.name, job=job_name, ref_id=ref_id):
                            self.assertIn(ref_id, step_ids, f"Unknown step id referenced: {ref_id}")

    def test_all_scheduled_workflows_use_schedule_gate_fallback(self):
        for wf_path in WORKFLOWS_DIR.glob("*.yml"):
            if "schedule" not in _load_workflow(wf_path.name)["on"]:
                continue
            raw = wf_path.read_text(encoding="utf8")
            if "target_branch" not in raw:  # publishes nothing, so a backup run has nothing to skip
                continue
            with self.subTest(workflow=wf_path.name):
                self.assertIn("schedule_gate.py", raw)
                self.assertIn("steps.gate.outputs.should_run == 'true'", raw)

    def test_metrics_workflow_collects_all_generated_cards_and_pins_image_digest(self):
        raw = (WORKFLOWS_DIR / "metrics.yml").read_text(encoding="utf8")
        self.assertIn("metrics-overview.svg", raw)
        self.assertIn("metrics-{activity,wakatime}.svg", raw)
        # Supply-chain check: container image must be pinned by immutable sha256 digest
        self.assertRegex(raw, r"ghcr\.io/lowlighter/metrics@sha256:[0-9a-f]{64}")
        # A card with a plugin error drawn into it must never be published
        self.assertIn("plugins_errors_fatal: 'yes'", raw)
        # Keep tight cross-OS padding between metrics-overview.svg and metrics-activity.svg
        self.assertIn("config_padding: '0, 12'", raw)
        self.assertIn("extras_css:", raw)
        self.assertIn("line-height: 17px !important;", raw)
        # Only one contribution calendar on the profile: the streak card's ember heatmap
        self.assertIn(".field.calendar { display: none !important; }", raw)
        # Group over-limit languages into an 8th "Other" slot with readable gray on GitHub Light
        self.assertIn("plugin_languages_other: 'yes'", raw)
        self.assertIn('[fill="#ededed"] { fill: #8b949e !important; }', raw)
        # Both repository stats and activity steps should fall back to github.token when METRICS_TOKEN is unset
        wf = _load_workflow("metrics.yml")
        by_id = {s["id"]: s for s in wf["jobs"]["render"]["steps"] if "id" in s}
        self.assertIn("github.token", by_id["repositories"]["env"]["GH_TOKEN"])
        self.assertIn("github.token", by_id["activity"]["env"]["GH_TOKEN"])

    def test_dependabot_leaves_the_metrics_action_and_image_pair_alone(self):
        config = yaml.safe_load((REPO_ROOT / ".github" / "dependabot.yml").read_text(encoding="utf8"))
        actions = next(u for u in config["updates"] if u["package-ecosystem"] == "github-actions")
        self.assertIn({"dependency-name": "lowlighter/metrics"}, actions["ignore"])
        raw = (WORKFLOWS_DIR / "metrics.yml").read_text(encoding="utf8")
        # The action tag and the local image tag it looks for must describe the same release
        action = re.search(r"uses: lowlighter/metrics@v(\d+\.\d+)", raw)[1]
        self.assertIn(f"docker tag \"$image\" metrics:{action}.0", raw)

    def test_ai_quote_workflow_config_and_secrets(self):
        wf = _load_workflow("ai-quote.yml")
        raw = (WORKFLOWS_DIR / "ai-quote.yml").read_text(encoding="utf8")
        self.assertEqual(wf["on"]["schedule"][0]["cron"], "41 * * * *")
        self.assertIn("GROK_API_KEY", raw)
        self.assertIn("OPENROUTER_API_KEY", raw)
        self.assertIn("ai-quote.svg", raw)
        self.assertIn("ai-quote-output", raw)
        self.assertIn("should_publish", raw)
        readme = README_PATH.read_text(encoding="utf8")
        self.assertIn("ai-quote-output/images/ai-quote.svg", readme)

    @unittest.skipUnless(shutil.which("node"), "Node.js required to execute workflow extras_js")
    def test_metrics_workflow_extras_js_transforms_fields_correctly(self):
        wf = _load_workflow("metrics.yml")
        steps = wf["jobs"]["render"]["steps"]
        metrics_step = next(s for s in steps if str(s.get("uses", "")).startswith("lowlighter/metrics"))
        template_js = metrics_step["with"]["extras_js"]

        def run_extras(stats_obj: dict, repo_count: str, fields: list[str]) -> list[str]:
            js_code = template_js.replace("${{ steps.repositories.outputs.stats }}", json.dumps(stats_obj))
            js_code = js_code.replace("${{ steps.activity.outputs.repo_count }}", repo_count)
            js_code = js_code.replace("${{ steps.activity.outputs.joined_date }}", "09/09/2018")
            harness = f"""
const fields = {json.dumps(fields)}.map(text => ({{
  textContent: text,
  svg: {{ tag: "svg" }},
  querySelector() {{ return this.svg; }},
  replaceChildren(_svg, node) {{ this.textContent = node.data.trim(); }},
}}));
const document = {{
  querySelectorAll() {{ return fields; }},
  createTextNode(s) {{ return {{ data: s }}; }},
}};
{js_code}
console.log(JSON.stringify(fields.map(f => f.textContent)));
"""
            out = subprocess.check_output(["node", "-e", harness], text=True)
            return json.loads(out)

        # Normal case; the packages field is repurposed for deployments
        out_ok = run_extras(
            {"releases": 1, "deployments": 102, "license": "MIT"},
            "42+",
            [
                "Joined GitHub 8 years ago",
                "Contributed to 19 repositories",
                "Prefers Apache-2.0 license",
                "3 releases",
                "0 packages",
                "Unrelated field",
            ],
        )
        self.assertEqual(out_ok, [
            "Joined GitHub on 09/09/2018",
            "Contributed to 42+ public repositories",
            "Top license: MIT",
            "1 Release",
            "102 Deployments",
            "Unrelated field",
        ])

        # Edge case: no license, 1 deployment, huge releases
        out_degraded = run_extras(
            {"releases": 999999, "deployments": 1, "license": None},
            "1",
            [
                "Contributed to 1 repository",
                "No license preference",
                "1 release",
                "1 package",
            ],
        )
        self.assertEqual(out_degraded, [
            "Contributed to 1 public repositories",
            "No recognized license",
            "999999 Releases",
            "1 Deployment",
        ])


class TestReadmeIntegrityAndSecurity(unittest.TestCase):
    def test_readme_local_assets_exist_and_svgs_are_valid_xml(self):
        readme = README_PATH.read_text(encoding="utf8")
        local_paths = set(re.findall(r'(?:src|href)="(images/[^"]+)"', readme))
        self.assertGreaterEqual(len(local_paths), 1, "Expected local assets referenced in README.md")
        for rel in sorted(local_paths):
            asset = REPO_ROOT / rel
            with self.subTest(asset=rel):
                self.assertTrue(asset.exists(), f"README references missing local asset: {rel}")
                if asset.suffix.lower() == ".svg":
                    ET.fromstring(asset.read_text(encoding="utf8"))

    def test_readme_svg_icons_pass_wcag_contrast_in_light_and_dark_mode(self):
        """Every local README SVG icon must remain clearly visible on GitHub Light (#ffffff) and Dark (#0d1117)."""
        named = {"white": "#ffffff", "black": "#000000"}

        def norm(color: str):
            color = named.get(color.strip().lower(), color.strip())
            if not color.startswith("#"):
                return None
            hex_part = color[1:]
            if len(hex_part) == 3:
                hex_part = "".join(ch * 2 for ch in hex_part)
            return "#" + hex_part.lower() if len(hex_part) == 6 else None

        def luminance(hex_color: str) -> float:
            rgb = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            rgb = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
            return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]

        def contrast(a: str, b: str) -> float:
            hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
            return (hi + 0.05) / (lo + 0.05)

        readme = README_PATH.read_text(encoding="utf8")
        svg_paths = sorted(set(re.findall(r'src="(images/[^"]+\.svg)"', readme)))
        self.assertGreaterEqual(len(svg_paths), 1)

        for rel in svg_paths:
            txt = (REPO_ROOT / rel).read_text(encoding="utf8")
            if "<image" in txt:
                continue  # embedded raster: its colours aren't in the markup; its colours can't be checked from the markup
            root = ET.fromstring(txt)
            tile_bg = None
            light_fg, dark_fg = set(), set()

            # Parse <style> blocks, separating @media (prefers-color-scheme: dark) rules
            dark_media_blocks = re.findall(r"@media\s*\(\s*prefers-color-scheme\s*:\s*dark\s*\)\s*\{([\s\S]*?)\}\s*\}", txt)
            non_dark_css = re.sub(r"@media\s*\(\s*prefers-color-scheme\s*:\s*dark\s*\)\s*\{[\s\S]*?\}\s*\}", "", txt)
            for m in re.findall(r"fill\s*:\s*(#[0-9a-fA-F]{3,6}|white|black)", non_dark_css):
                c = norm(m)
                if c:
                    light_fg.add(c)
            for block in dark_media_blocks:
                for m in re.findall(r"fill\s*:\s*(#[0-9a-fA-F]{3,6}|white|black)", block):
                    c = norm(m)
                    if c:
                        dark_fg.add(c)

            for el in root.iter():
                tag = el.tag.split("}")[-1]
                if tag == "rect" and tile_bg is None:
                    f = norm(el.attrib.get("fill", ""))
                    if f:
                        tile_bg = f
                        continue
                if tag in ("path", "circle", "polygon", "ellipse", "polyline", "rect", "g", "text"):
                    for attr in ("fill", "stroke", "color"):
                        f = norm(el.attrib.get(attr, ""))
                        if f:
                            light_fg.add(f)
                if tag == "stop":
                    f = norm(el.attrib.get("stop-color", ""))
                    if f:
                        light_fg.add(f)

            if not dark_fg:
                dark_fg = set(light_fg)

            with self.subTest(icon=rel):
                if tile_bg:
                    # Glyph inside tile must meet WCAG 2.1 non-text contrast (3.0:1) against its own tile
                    self.assertGreaterEqual(
                        max((contrast(fg, tile_bg) for fg in light_fg), default=0),
                        3.0,
                        f"{rel}: foreground contrast against tile {tile_bg} is below 3.0:1",
                    )
                    # Icon (tile or glyph) must be clearly visible on both GitHub Light and GitHub Dark
                    self.assertGreaterEqual(
                        max([contrast(tile_bg, "#ffffff")] + [contrast(fg, "#ffffff") for fg in light_fg]),
                        3.0,
                        f"{rel}: low contrast on GitHub Light (#ffffff)",
                    )
                    self.assertGreaterEqual(
                        max([contrast(tile_bg, "#0d1117")] + [contrast(fg, "#0d1117") for fg in dark_fg]),
                        3.0,
                        f"{rel}: low contrast on GitHub Dark (#0d1117)",
                    )
                else:
                    # Untiled icon: must be clearly visible on both GitHub Light and GitHub Dark
                    self.assertGreaterEqual(
                        max((contrast(fg, "#ffffff") for fg in light_fg), default=0),
                        2.2,
                        f"{rel}: invisible on GitHub Light (#ffffff)",
                    )
                    self.assertGreaterEqual(
                        max((contrast(fg, "#0d1117") for fg in dark_fg), default=0),
                        3.0,
                        f"{rel}: fails WCAG 3.0:1 on GitHub Dark (#0d1117) — add a tile or dark-mode CSS",
                    )

    def test_productivity_tools_row_is_accessible_in_light_and_dark_mode(self):
        readme = README_PATH.read_text(encoding="utf8")
        row = re.search(r'<th align="left">Productivity tools</th><td>(.*?)</td>', readme, re.S).group(1)
        images = re.findall(r'<img src="(images/[^"]+)" alt="([^"]+)" title="([^"]+)" width="32" height="32">', row)
        self.assertEqual([alt for _, alt, _ in images], ["Canva", "Microsoft Office", "Pandoc", "LaTeX", "FFmpeg"])

        def luminance(colour):
            rgb = [int(colour[i:i+2], 16) / 255 for i in (1, 3, 5)]
            rgb = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
            return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]

        for src, alt, title in images:
            svg = (REPO_ROOT / src).read_text(encoding="utf8")
            with self.subTest(icon=alt):
                self.assertEqual(alt, title)
                self.assertIn(f"<title>{alt}</title>", svg)  # screen readers and hover text
                self.assertNotIn("<script", svg)
                # An opaque tile with a white glyph reads the same on a light or a dark page
                tile = re.search(r'<rect width="32" height="32" rx="7" fill="(#[0-9A-Fa-f]{6})"/>', svg).group(1)
                high, low = luminance("#FFFFFF"), luminance(tile)
                self.assertGreaterEqual((high + 0.05) / (low + 0.05), 4.5)

    def test_vitest_tile_is_light_and_its_colours_stay_readable(self):
        readme = README_PATH.read_text(encoding="utf8")
        self.assertIn('<img src="images/vitest-tile.svg" alt="Vitest" title="Vitest" width="32" height="32">', readme)
        svg = (REPO_ROOT / "images" / "vitest-tile.svg").read_text(encoding="utf8")
        self.assertIn("<title>Vitest</title>", svg)

        def luminance(colour):
            rgb = [int(colour[i:i+2], 16) / 255 for i in (1, 3, 5)]
            rgb = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
            return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]

        tile = re.search(r'<rect width="32" height="32" rx="7" fill="(#[0-9A-Fa-f]{6})"/>', svg).group(1)
        brand = set(re.findall(r'<path[^>]*fill="(#[0-9A-Fa-f]{6})"', svg))
        self.assertEqual(brand, {"#3F6212", "#854D0E"})  # Vitest's green and yellow, deepened for a light tile
        for colour in brand:
            high, low = sorted((luminance(colour), luminance(tile)), reverse=True)
            self.assertGreaterEqual((high + 0.05) / (low + 0.05), 4.5, colour)

    def test_rarely_used_tools_are_crossed_out_and_say_so(self):
        readme = README_PATH.read_text(encoding="utf8")
        for slug, name in (("rust", "Rust"), ("lua", "Lua"), ("make", "Make.com")):
            with self.subTest(tool=name):
                label = f"{name} (rarely used)"
                self.assertIn(f'<img src="images/{slug}-rare-tile.svg" alt="{label}" title="{label}"', readme)
                svg = (REPO_ROOT / "images" / f"{slug}-rare-tile.svg").read_text(encoding="utf8")
                ET.fromstring(svg)
                self.assertIn('stroke="#DC2626"', svg)
        for src, name in (("android-studio-rare-tile.svg", "Android Studio"), ("virtualbox-rare-tile.svg", "VirtualBox"),
                          ("ios-rare-tile.svg", "iOS"), ("ipados-rare-tile.svg", "iPadOS"),
                          ("pixel-experience-rare.png", "PixelExperience"), ("crdroid-rare.png", "crDroid"),
                          ("lineageos-rare.png", "LineageOS"), ("ollama-rare-tile.svg", "Ollama"), ("nobara-rare-tile.svg", "Nobara Linux")):
            with self.subTest(tool=name):
                self.assertIn(f'<img src="images/{src}" alt="{name} (rarely used)" title="{name} (rarely used)"', readme)
                self.assertTrue((REPO_ROOT / "images" / src).is_file())
        self.assertIn("<!-- Crossed-out icon: I know it, but rarely use it. -->", readme)  # legend for code readers only

    def test_frameworks_row_sits_between_backend_and_database(self):
        readme = README_PATH.read_text(encoding="utf8")
        start = readme.index('<th align="left">Frameworks &amp; libraries</th>')
        self.assertLess(readme.index('<th align="left">Backend</th>'), start)
        row = readme[start:readme.index('<th align="left">Database</th>')]
        images = re.findall(r'<img src="([^"]+)" alt="([^"]+)" title="([^"]+)" width="\d+" height="32">', row)
        self.assertEqual([alt for _, alt, _ in images], ["PyTorch", "TensorFlow", "Hugging Face Transformers", "Spring Boot",
                                                         "Node.js", "npm", "Flask", "Elasticsearch"])
        for src, alt, title in images:
            self.assertEqual(alt, title)
            self.assertTrue(src.startswith("https://raw.githubusercontent.com/devicons/devicon/v2.18.0/") or (REPO_ROOT / src).is_file())
        # Transformers is a party Robo Bear (Bee Swarm Simulator): a robot, and not the Hugging Face icon in Socials
        self.assertIn('<img src="images/robo-bear.png" alt="Hugging Face Transformers"', row)
        self.assertNotIn("hugging-face-tile.svg", row)
        # Node.js is the green JS hexagon, not devicon's plain green hexagon
        self.assertIn('<img src="images/nodejs.svg" alt="Node.js"', row)
        self.assertIn('fill="#5FA04E"', (REPO_ROOT / "images" / "nodejs.svg").read_text(encoding="utf8"))
        # Flask's logo is black, so it sits on a light tile to stay visible in dark mode
        self.assertIn('<rect width="32" height="32" rx="7" fill="#F1F5F9"/>', (REPO_ROOT / "images" / "flask-tile.svg").read_text(encoding="utf8"))

    def test_games_section_sits_after_socials_with_accessible_icons(self):
        readme = README_PATH.read_text(encoding="utf8")
        self.assertLess(readme.index("## Socials"), readme.index("## Games"))
        self.assertLess(readme.index("## Games"), readme.index("## Support Me"))
        games = readme[readme.index("## Games"):readme.index("## Support Me")]
        for row in ("Currently playing", "Developing", "Sandbox playground", "Nostalgic"):
            self.assertIn(f">{row}</th>", games)
        playing = games.split(">Currently playing</th>", 1)[1].split("</td>", 1)[0]
        self.assertNotRegex(playing, r"<(?:pre|code)\b")
        self.assertIn("정자이완데유시.藤藤蛇", playing)
        self.assertIn("&lt;모쿠아이&gt;", playing)
        self.assertIn("다인(유시.비아오티)", playing)
        self.assertIn("슈싱쿠오우：“콩치레이싱”뒤샹메이유“비아오티”슈싱", playing)
        images = re.findall(r'<img src="(images/games/[^"]+)" alt="([^"]+)" title="([^"]+)"', games)
        self.assertEqual(len(images), 18)
        rows = {row: re.findall(r'alt="([^"]+)"', cells) for row, cells in
                re.findall(r'>([^<]+)</th><td>(.*?)</td>', games, re.S)}
        self.assertIn("Roblox Studio", rows["Developing"])
        self.assertEqual(rows["Sandbox playground"][0], "Roblox Studio")  # also a sandbox, so it's in both
        self.assertEqual(rows["Nostalgic"], ["Bee Swarm Simulator", "BeamNG.drive", "Game 24h (2,574 Flash games saved)",
                                             "Algodoo (rarely used)", "Garry's Mod (rarely used)", "Pet Rescue Saga (rarely used)"])
        self.assertIn("BeamNG.drive", rows["Sandbox playground"])  # cloned, not moved
        for name in ("algodoo", "garrys-mod", "pet-rescue-saga"):
            self.assertIn('stroke="#DC2626"', (REPO_ROOT / "images" / "games" / f"{name}-rare.svg").read_text(encoding="utf8"))
        self.assertNotIn("#DC2626", (REPO_ROOT / "images" / "games" / "game-24h.svg").read_text(encoding="utf8"))  # still loved
        self.assertNotRegex(readme, r'=""\w')  # a broken attribute such as width=""72"
        for src, alt, title in images:
            with self.subTest(icon=alt):
                self.assertEqual(alt, title)
                self.assertTrue((REPO_ROOT / src).is_file())
        self.assertNotIn("images/scratch-cat.svg", readme)  # moved from Development tools into Games, crossed

    def test_pet_follows_quotes_and_links_sit_under_contact_line(self):
        readme = README_PATH.read_text(encoding="utf8")
        headings = re.findall(r"^## (.+)$", readme, re.M)
        self.assertEqual(headings[headings.index("Quotes") + 1], "Pet")
        self.assertNotIn("Contact me", headings)
        bullets = re.findall(r"^\* (.+)$", readme, re.M)
        contact = next(i for i, b in enumerate(bullets) if "You can contact me" in b)
        self.assertIn("[wikiepeidia.github.io](https://wikiepeidia.github.io)", bullets[contact + 1])
        self.assertIn("(https://deepwiki.com/wikiepeidia/wikiepeidia)", bullets[contact + 2])

    def test_output_branches_only_get_new_commits(self):
        # Issue #46: the PROTECT ruleset blocks force-pushes on every branch, and a deploy without keep_history
        # replaces the branch, so WakaTime and the pacman graph stopped updating
        deploys = {}
        for wf_path in WORKFLOWS_DIR.glob("*.yml"):
            for job in _load_workflow(wf_path.name)["jobs"].values():
                for step in job.get("steps") or []:
                    if "ghaction-github-pages" in str(step.get("uses")):
                        deploys[step["with"]["target_branch"]] = step["with"].get("keep_history")
        self.assertEqual(set(deploys), {"metrics-output", "ai-quote-output", "pet-output", "output"})
        self.assertEqual({branch for branch, kept in deploys.items() if kept is not True}, set())

    def test_readme_generated_card_urls_match_workflow_branches(self):
        readme = README_PATH.read_text(encoding="utf8")

        publish_branches = set()
        for wf_path in WORKFLOWS_DIR.glob("*.yml"):
            wf = _load_workflow(wf_path.name)
            for job in wf["jobs"].values():
                for step in job.get("steps") or []:
                    target = (step.get("with") or {}).get("target_branch")
                    if target:
                        publish_branches.add(target)

        # Every raw.githubusercontent.com/wikiepeidia/wikiepeidia/<branch>/... URL must target a published branch
        card_urls = re.findall(
            r"https://raw\.githubusercontent\.com/wikiepeidia/wikiepeidia/([^/]+)/([^\s\"']+)",
            readme,
        )
        self.assertGreaterEqual(len(card_urls), 5)
        for branch, rel_file in card_urls:
            with self.subTest(branch=branch, file=rel_file):
                self.assertIn(branch, publish_branches, f"README references unpublished branch: {branch}")

        # Verify all three metrics-output SVGs exist in metrics.yml
        metrics_raw = (WORKFLOWS_DIR / "metrics.yml").read_text(encoding="utf8")
        self.assertIn("images/metrics-overview.svg", readme)
        self.assertIn("images/metrics-activity.svg", readme)
        self.assertIn("images/metrics-wakatime.svg", readme)
        self.assertIn("metrics-overview.svg", metrics_raw)

    def test_no_hardcoded_secrets_in_tracked_files(self):
        secret_patterns = [
            re.compile(r"gh[pousr]_[A-Za-z0-9_]{20,}"),
            re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
            re.compile(r"waka_[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"),
            re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
        ]
        files_to_scan = [
            README_PATH,
            *(REPO_ROOT / ".github" / "scripts").glob("*.py"),
            *WORKFLOWS_DIR.glob("*.yml"),
        ]
        for path in files_to_scan:
            text = path.read_text(encoding="utf8")
            for pattern in secret_patterns:
                with self.subTest(file=str(path.relative_to(REPO_ROOT)), pattern=pattern.pattern):
                    self.assertIsNone(pattern.search(text), f"Potential hardcoded secret in {path}")


if __name__ == "__main__":
    unittest.main()
