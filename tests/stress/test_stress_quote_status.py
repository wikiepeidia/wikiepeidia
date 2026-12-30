"""Full stress & outlier torture suite for all 7 AI quote cards, AI SVG slop dark/light visibility, and System Health card."""

import contextlib
import io
import json
import os
import random
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = REPO_ROOT / ".github" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from quote import ai_quote as aq
from quote import cards as qc
from tools import status_card as sc

SVG_MIN = b'<svg xmlns="http://www.w3.org/2000/svg"/>'


class TestAiSvgSlopDarkLightAndSecurityStress(unittest.TestCase):
    def test_500_randomized_ai_svg_slop_visibility_and_xss_torture(self):
        rng = random.Random(20261230)
        white_colors = ("#fff", "#ffffff", "#f8fafc", "#f5f5f5", "white", "snow", "ivory", "rgb(255,255,255)", "rgb(250,250,252)")
        dark_colors = ("#18181b", "#ef4444", "#2563eb", "#16a34a", "#9333ea", "black", "crimson", "rgb(20,40,80)")
        tags = ("circle", "rect", "line", "ellipse", "path", "polygon", "polyline")

        # 1. Explicit invisible / dark-mode-white-ink / inherited-group-fill outlier torture
        invisible_cases = [
            # White strokes (LLM assumed dark background)
            '<g><circle cx="60" cy="60" r="20" fill="none" stroke="#ffffff" stroke-width="2"/>'
            '<line x1="60" y1="80" x2="60" y2="120" stroke="white" stroke-width="2"/>'
            '<rect x="180" y="40" width="60" height="60" fill="none" stroke="rgb(255, 255, 255)"/></g>',
            # White fills with NO stroke (white ghost on white paper)
            '<g><circle cx="80" cy="60" r="22" fill="#ffffff"/>'
            '<rect x="150" y="40" width="50" height="50" fill="snow"/>'
            '<ellipse cx="300" cy="70" rx="30" ry="18" fill="rgb(252,252,252)"/></g>',
            # Inherited fill="none" on parent <g> with zero stroke on children
            '<g fill="none"><circle cx="50" cy="50" r="15"/>'
            '<rect x="100" y="30" width="40" height="40"/>'
            '<path d="M200 20 L250 100 L180 100 Z"/></g>',
            # Inherited fill="white" and stroke="ivory" on parent <g>
            '<g fill="white" stroke="ivory"><circle cx="50" cy="50" r="15"/>'
            '<rect x="100" y="30" width="40" height="40"/>'
            '<line x1="10" y1="10" x2="90" y2="90"/></g>',
            # Zero-opacity shapes
            '<g><circle cx="60" cy="60" r="20" fill="#ef4444" opacity="0"/>'
            '<rect x="120" y="40" width="50" height="50" fill="#2563eb" fill-opacity="0"/>'
            '<line x1="10" y1="10" x2="100" y2="100" stroke="#18181b" stroke-opacity="0"/></g>',
        ]
        for idx, raw in enumerate(invisible_cases):
            with self.subTest(invisible_case=idx):
                safe = qc.sanitize_ai_svg(raw)
                self.assertIsNotNone(safe)
                root = ET.fromstring(safe)
                checked = []
                def walk_check(el, inh_fill=None, inh_stroke=None):
                    eff_fill = el.attrib.get("fill", inh_fill)
                    eff_stroke = el.attrib.get("stroke", inh_stroke)
                    if el.tag in qc._SVG_SAFE_SHAPES:
                        checked.append(el)
                        for op_attr in ("opacity", "fill-opacity", "stroke-opacity"):
                            if op_attr in el.attrib:
                                self.assertGreaterEqual(float(el.attrib[op_attr]), 0.35)
                        if eff_stroke:
                            lum = qc._svg_color_luminance(eff_stroke)
                            self.assertIsNotNone(lum)
                            self.assertLessEqual(lum, 0.85, f"Near-white stroke leaked: {eff_stroke}")
                        if el.tag in ("line", "polyline") or eff_fill in ("none", "transparent"):
                            self.assertTrue(eff_stroke and eff_stroke not in ("none", "transparent"), f"Invisible shape: {ET.tostring(el)}")
                        if eff_fill and (qc._svg_color_luminance(eff_fill) or 0) > 0.85:
                            self.assertTrue(eff_stroke and eff_stroke not in ("none", "transparent"), f"Unoutlined white fill: {ET.tostring(el)}")
                    for child in el:
                        walk_check(child, eff_fill, eff_stroke)
                walk_check(root)
                self.assertGreaterEqual(len(checked), 3)

        # 2. Fuzz 300 randomized drawings mixing white/dark colors, extreme coords, NaN/Inf, XSS injections, and deep nesting
        for i in range(300):
            parts = []
            for _ in range(rng.randint(3, 18)):
                t = rng.choice(tags)
                c1 = rng.choice(white_colors + dark_colors + ("none", "url(#evil)", "javascript:alert(1)"))
                c2 = rng.choice(white_colors + dark_colors + ("none", "transparent"))
                x, y = rng.uniform(-9999, 9999), rng.uniform(-9999, 9999)
                if t == "circle":
                    parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{rng.uniform(-5, 999):.1f}" fill="{c1}" stroke="{c2}" opacity="{rng.choice(["0", "0.5", "1", "nan"])}"/>')
                elif t == "rect":
                    parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="30" height="20" fill="{c1}" stroke="{c2}" onclick="evil()"/>')
                elif t == "line":
                    parts.append(f'<line x1="{x:.1f}" y1="{y:.1f}" x2="{x+40:.1f}" y2="{y+40:.1f}" stroke="{c2}" stroke-width="{rng.uniform(-2, 99):.1f}"/>')
                elif t == "ellipse":
                    parts.append(f'<ellipse cx="100" cy="60" rx="20" ry="10" fill="{c1}" stroke="{c2}"/>')
                elif t == "path":
                    parts.append(f'<path d="M10 10 L{rng.randint(20,400)} {rng.randint(20,120)}" fill="{c1}" stroke="{c2}"/>')
                else:
                    parts.append(f'<{t} points="10,10 50,80 90,20" fill="{c1}" stroke="{c2}"/>')
            if i % 5 == 0:
                parts.append('<script>alert(1)</script><foreignObject><div>hi</div></foreignObject><text>ENG</text><image href="https://evil.test/x"/>')
            raw = f'<g fill="{rng.choice(["none", "white", "#18181b"])}">' + "".join(parts) + "</g>"
            safe = qc.sanitize_ai_svg(raw)
            if safe is not None:
                self.assertLessEqual(len(safe.encode("utf8")), qc.MAX_AI_SVG_BYTES)
                for bad in ("<script", "<foreignObject", "<image", "<text", "onclick", "url(", "javascript:", "<!"):
                    self.assertNotIn(bad, safe)
                ET.fromstring(safe)
                themed, dark_css = qc._theme_ai_svg_for_dark_mode(safe)
                ET.fromstring(themed)
                # Verify every emitted dark stroke either clears WCAG AA (>= 4.5) on #131922 OR sits on a bright interior backdrop
                bright_bg_present = any(
                    "fill:" in p and qc._rgb_luminance(qc._svg_color_to_rgb(p.split("fill:", 1)[1].strip())) >= 0.30
                    for p in dark_css.split("}") if "fill:" in p
                )
                for part in dark_css.split("}"):
                    if "stroke:" in part:
                        col = part.split("stroke:", 1)[1].strip()
                        rgb = qc._svg_color_to_rgb(col)
                        self.assertIsNotNone(rgb)
                        if qc._contrast_on_dark(rgb) < 4.5:
                            self.assertTrue(bright_bg_present, f"Low-contrast dark stroke {col} without bright backdrop")

        # 2b. Devin Review PR #102 fixes:
        # (a) Light-named colors like antiquewhite / lavender MUST remap to crisp dark ink on white light-mode paper.
        for pale_name in ("antiquewhite", "lavender", "mistyrose", "lemonchiffon"):
            safe_pale = qc.sanitize_ai_svg(
                f'<g><line x1="10" y1="10" x2="90" y2="90" stroke="{pale_name}" stroke-width="2"/>'
                f'<circle cx="40" cy="40" r="15" fill="none" stroke="{pale_name}"/>'
                f'<rect x="120" y="20" width="40" height="40" fill="{pale_name}"/></g>'
            )
            self.assertIsNotNone(safe_pale)
            p_root = ET.fromstring(safe_pale)
            for el in p_root.iter():
                if el.tag in qc._SVG_SAFE_SHAPES:
                    self.assertEqual(el.attrib.get("stroke"), "#18181b", f"{pale_name} stroke leaked on white paper")

        # (b) Perceptual dark-mode remapping: dark strokes (smile <path> / <line>) AND dark pupils on yellow faces —
        # BOTH direct and inside <g transform="translate(...)"> — MUST keep dark ink (contrast >= 10:1 against yellow!),
        # while outer contours and stickman outside bright shapes turn chalk-white #dbe4ee!
        pokemon_svg = qc.sanitize_ai_svg(
            '<g>'
            '<rect x="0" y="0" width="480" height="104" fill="#e0f2fe" stroke="none"/>'
            '<rect x="0" y="104" width="480" height="32" fill="#dcfce7" stroke="none"/>'
            '<rect x="52" y="34" width="68" height="74" fill="#1e3a8a" stroke="#111827"/>'
            '<ellipse cx="222" cy="84" rx="22" ry="26" fill="#facc15" stroke="#18181b"/>'
            '<circle cx="213" cy="76" r="3"/>'
            '<path d="M214 90 Q222 97 230 90" fill="none" stroke="#18181b" stroke-width="2"/>'
            '<g transform="translate(320 20)">'
            '<rect x="0" y="0" width="60" height="60" fill="#facc15" stroke="#18181b"/>'
            '<circle cx="20" cy="22" r="3"/>'
            '<circle cx="40" cy="22" r="3" fill="#000000"/>'
            '<line x1="18" y1="42" x2="42" y2="42" stroke="#18181b" stroke-width="2"/>'
            '</g>'
            '<circle cx="140" cy="44" r="2"/>'
            '</g>'
        )
        themed_poke, dark_css_poke = qc._theme_ai_svg_for_dark_mode(pokemon_svg)
        cls_color = {}
        for chunk in dark_css_poke.split("}"):
            chunk = chunk.strip()
            if chunk.startswith(".") and "{" in chunk:
                c_name, prop = chunk.split("{", 1)
                cls_color[c_name.strip().lstrip(".")] = prop.split(":", 1)[1].strip()
        tp_root = ET.fromstring(themed_poke)
        yellow_dark = qc._dark_mode_color("#facc15", is_stroke=False, has_stroke=True)
        yellow_lum = qc._rgb_luminance(qc._svg_color_to_rgb(yellow_dark))
        for el in tp_root.iter():
            classes = (el.attrib.get("class") or "").split()
            fill_c = next((cls_color[c] for c in classes if c.startswith("af")), None)
            stroke_c = next((cls_color[c] for c in classes if c.startswith("as")), None)
            if el.tag == "path" and "M214 90" in el.attrib.get("d", ""):
                self.assertEqual(stroke_c, "#18181b")
                self.assertGreaterEqual(qc._contrast_ratio(qc._rgb_luminance(qc._svg_color_to_rgb(stroke_c)), yellow_lum), 10.0)
            if el.tag == "line" and el.attrib.get("x1") == "18":
                self.assertEqual(stroke_c, "#18181b")
                self.assertGreaterEqual(qc._contrast_ratio(qc._rgb_luminance(qc._svg_color_to_rgb(stroke_c)), yellow_lum), 10.0)
            if el.tag == "circle" and el.attrib.get("cx") in ("213", "20", "40"):
                self.assertIn(fill_c, ("#000000", "#18181b"))
                self.assertGreaterEqual(qc._contrast_ratio(qc._rgb_luminance(qc._svg_color_to_rgb(fill_c)), yellow_lum), 10.0)
            if el.tag == "circle" and el.attrib.get("cx") == "140":
                self.assertEqual(fill_c, "#dbe4ee")
        # Daylight sky (#e0f2fe) & grass (#dcfce7) stay chromatic twilight blue / night green (not identical gray!)
        sky_dark = qc._dark_mode_color("#e0f2fe", is_stroke=False, has_stroke=True)
        grass_dark = qc._dark_mode_color("#dcfce7", is_stroke=False, has_stroke=True)
        self.assertNotEqual(sky_dark, grass_dark)
        self.assertLess(qc._svg_color_luminance(sky_dark), 0.12)
        self.assertLess(qc._svg_color_luminance(grass_dark), 0.12)
        # Deep navy lifts to bright readable blue on dark canvas; white fill becomes dark slate #1e2736
        navy_dark = qc._dark_mode_color("#1e3a8a", is_stroke=False, has_stroke=False)
        self.assertGreaterEqual(qc._contrast_on_dark(qc._svg_color_to_rgb(navy_dark)), 3.6)
        self.assertEqual(qc._dark_mode_color("#ffffff", is_stroke=False, has_stroke=True), "#1e2736")
        with tempfile.TemporaryDirectory() as tmp_d:
            p_out = Path(tmp_d) / "xkcd_dark.svg"
            aq.render_styled_quote_svg(aq, "Pikachu 100kV ⚡", "AI", "xkcd", p_out, ai_svg=pokemon_svg)
            svg_txt = p_out.read_text(encoding="utf8")
            self.assertIn(".paper { fill: #131922; stroke: #30363d }", svg_txt)
            self.assertNotIn(".paper { fill: #f8fafc", svg_txt)
            self.assertIn(dark_css_poke, svg_txt)

        # (c) Devin #1/#2/#3 + CodeRabbit #3/#5 exact geometry, arc/bezier bulge, alpha-blending & stroke-width=0 regressions:
        def _extract_cls_colors(css_txt):
            out = {}
            for chunk in css_txt.split("}"):
                chunk = chunk.strip()
                if chunk.startswith(".") and "{" in chunk:
                    c_name, prop = chunk.split("{", 1)
                    out[c_name.strip().lstrip(".")] = prop.split(":", 1)[1].strip()
            return out

        # 1. Line outside yellow triangle (inside bbox) -> MUST get chalk #dbe4ee, NOT dark #18181b!
        tri_svg = qc.sanitize_ai_svg(
            '<g><polygon points="60,20 100,100 20,100" fill="#facc15" stroke="#18181b"/>'
            '<line x1="25" y1="30" x2="34" y2="35" stroke="#18181b" stroke-width="2"/>'
            '<line x1="55" y1="75" x2="65" y2="75" stroke="#18181b" stroke-width="2"/></g>'
        )
        tri_themed, tri_css = qc._theme_ai_svg_for_dark_mode(tri_svg)
        tri_map = _extract_cls_colors(tri_css)
        for el in ET.fromstring(tri_themed).iter("line"):
            scol = next((tri_map[c] for c in (el.attrib.get("class") or "").split() if c.startswith("as")), None)
            if el.attrib["x1"] == "25":
                self.assertEqual(scol, "#dbe4ee")  # outside triangle -> bright on dark canvas
            elif el.attrib["x1"] == "55":
                self.assertEqual(scol, "#18181b")  # strictly inside triangle -> dark on yellow

        # 2. Dot at (65,35) outside yellow circle (100,70, r=40) (inside bbox) -> MUST get bright #dbe4ee!
        cir_svg = qc.sanitize_ai_svg(
            '<g><circle cx="100" cy="70" r="40" fill="#facc15" stroke="#18181b"/>'
            '<circle cx="65" cy="35" r="2"/>'
            '<circle cx="100" cy="70" r="2"/>'
            '<line x1="10" y1="10" x2="20" y2="10" stroke="#18181b"/></g>'
        )
        cir_themed, cir_css = qc._theme_ai_svg_for_dark_mode(cir_svg)
        cir_map = _extract_cls_colors(cir_css)
        for el in ET.fromstring(cir_themed).iter("circle"):
            fcol = next((cir_map[c] for c in (el.attrib.get("class") or "").split() if c.startswith("af")), None)
            if el.attrib["cx"] == "65":
                self.assertEqual(fcol, "#dbe4ee")  # outside circle -> chalk on dark canvas
            elif el.attrib["cx"] == "100" and el.attrib["r"] == "2":
                self.assertEqual(fcol, "#18181b")  # inside circle center -> dark on yellow

        # 3. Elliptical arc M35 60 A30 30 0 0 1 95 60 bulging to y=30 outside yellow rect (20,50..120,90) -> bright #dbe4ee!
        arc_svg = qc.sanitize_ai_svg(
            '<g><rect x="20" y="50" width="100" height="40" fill="#facc15" stroke="#18181b"/>'
            '<path d="M35 60 A30 30 0 0 1 95 60" fill="none" stroke="#18181b" stroke-width="2"/>'
            '<path d="M50 72 A8 8 0 0 0 66 72" fill="none" stroke="#18181b" stroke-width="2"/></g>'
        )
        arc_themed, arc_css = qc._theme_ai_svg_for_dark_mode(arc_svg)
        arc_map = _extract_cls_colors(arc_css)
        for el in ET.fromstring(arc_themed).iter("path"):
            scol = next((arc_map[c] for c in (el.attrib.get("class") or "").split() if c.startswith("as")), None)
            if "A30 30" in el.attrib["d"]:
                self.assertEqual(scol, "#dbe4ee")  # bulges outside yellow rect -> chalk
            else:
                self.assertEqual(scol, "#18181b")  # stays strictly inside yellow rect -> dark

        # 4. Translucent yellow rect (fill-opacity=0.35) -> dim blended backdrop -> interior line gets bright #dbe4ee!
        trans_svg = qc.sanitize_ai_svg(
            '<g><rect x="20" y="20" width="100" height="80" fill="#facc15" fill-opacity="0.35" stroke="#18181b"/>'
            '<line x1="40" y1="60" x2="90" y2="60" stroke="#18181b" stroke-width="2"/>'
            '<circle cx="70" cy="40" r="3"/></g>'
        )
        trans_themed, trans_css = qc._theme_ai_svg_for_dark_mode(trans_svg)
        trans_map = _extract_cls_colors(trans_css)
        for el in ET.fromstring(trans_themed).iter("line"):
            scol = next((trans_map[c] for c in (el.attrib.get("class") or "").split() if c.startswith("as")), None)
            self.assertEqual(scol, "#dbe4ee")

        # 5. Inherited stroke-width="0" on stroke-only shapes MUST be lifted to positive width!
        sw0_svg = qc.sanitize_ai_svg(
            '<g fill="none" stroke="#18181b" stroke-width="0">'
            '<circle cx="50" cy="50" r="20"/>'
            '<rect x="100" y="30" width="40" height="40"/>'
            '<line x1="160" y1="20" x2="220" y2="90"/></g>'
        )
        self.assertIsNotNone(sw0_svg)
        for el in ET.fromstring(sw0_svg).iter():
            if el.tag in qc._SVG_SAFE_SHAPES:
                self.assertGreater(float(el.attrib.get("stroke-width", "0")), 0.0)

        # 6. Devin #1/#2/#3 (round 2):
        # (a) Isolated <g opacity="0.35"> containing opaque yellow face + black eyes -> eyes stay dark inside group,
        #     while a later outside line over the composited 0.35 group gets bright chalk #dbe4ee!
        grp_op_svg = qc.sanitize_ai_svg(
            '<g><g opacity="0.35">'
            '<circle cx="100" cy="70" r="30" fill="#facc15" stroke="#18181b"/>'
            '<circle cx="92" cy="64" r="3"/>'
            '<circle cx="108" cy="64" r="3"/>'
            '</g>'
            '<line x1="88" y1="82" x2="112" y2="82" stroke="#18181b" stroke-width="2"/></g>'
        )
        g_themed, g_css = qc._theme_ai_svg_for_dark_mode(grp_op_svg)
        g_map = _extract_cls_colors(g_css)
        g_root = ET.fromstring(g_themed)
        for el in g_root.iter("circle"):
            if el.attrib["r"] == "3":
                fcol = next((g_map[c] for c in (el.attrib.get("class") or "").split() if c.startswith("af")), None)
                self.assertEqual(fcol, "#18181b")  # inside isolated group -> dark on opaque yellow!
        for el in g_root.iter("line"):
            scol = next((g_map[c] for c in (el.attrib.get("class") or "").split() if c.startswith("as")), None)
            self.assertEqual(scol, "#dbe4ee")  # outside translucent group -> bright on dim composited yellow!

        # (b) Closed quadratic <path> yellow face + 2 black circle eyes -> eyes stay dark #18181b!
        qface_svg = qc.sanitize_ai_svg(
            '<g><path d="M100 30 Q140 30 140 70 Q140 110 100 110 Q60 110 60 70 Q60 30 100 30 Z" fill="#facc15" stroke="#18181b"/>'
            '<circle cx="88" cy="65" r="3"/>'
            '<circle cx="112" cy="65" r="3"/></g>'
        )
        qf_themed, qf_css = qc._theme_ai_svg_for_dark_mode(qface_svg)
        qf_map = _extract_cls_colors(qf_css)
        for el in ET.fromstring(qf_themed).iter("circle"):
            fcol = next((qf_map[c] for c in (el.attrib.get("class") or "").split() if c.startswith("af")), None)
            self.assertEqual(fcol, "#18181b")

        # (c) Smooth T/S Bezier M30 60 Q50 75 70 45 T110 45 whose reflected control point is y=15 but actual curve stays
        #     inside yellow rect (20,20..120,100) (apex y=30) -> stroke stays dark #18181b!
        bez_svg = qc.sanitize_ai_svg(
            '<g><rect x="20" y="20" width="100" height="80" fill="#facc15" stroke="#18181b"/>'
            '<path d="M30 60 Q50 75 70 45 T110 45" fill="none" stroke="#18181b" stroke-width="2"/>'
            '<circle cx="50" cy="50" r="2"/></g>'
        )
        bez_themed, bez_css = qc._theme_ai_svg_for_dark_mode(bez_svg)
        bez_map = _extract_cls_colors(bez_css)
        for el in ET.fromstring(bez_themed).iter("path"):
            scol = next((bez_map[c] for c in (el.attrib.get("class") or "").split() if c.startswith("as")), None)
            self.assertEqual(scol, "#18181b")

        # 7. Final 4 Devin Skia-level edge cases (post-merge polish):
        # (a) 380px line crossing 60px concave notch in yellow U-polygon -> adaptive 8px sampling catches notch -> chalk!
        notch_svg = qc.sanitize_ai_svg(
            '<g><polygon points="10,20 135,20 135,80 195,80 195,20 420,20 420,110 10,110" fill="#facc15" stroke="#18181b"/>'
            '<line x1="20" y1="60" x2="400" y2="60" stroke="#18181b" stroke-width="2"/>'
            '<circle cx="50" cy="60" r="2"/></g>'
        )
        nt_themed, nt_css = qc._theme_ai_svg_for_dark_mode(notch_svg)
        nt_map = _extract_cls_colors(nt_css)
        for el in ET.fromstring(nt_themed).iter("line"):
            self.assertEqual(next((nt_map[c] for c in (el.attrib.get("class") or "").split() if c.startswith("as")), None), "#dbe4ee")

        # (b) Line straddling TWO overlapping bright yellow shapes (<rect> + <path>) -> stays dark #18181b!
        overlap_svg = qc.sanitize_ai_svg(
            '<g><rect x="10" y="20" width="140" height="80" fill="#facc15" stroke="#18181b"/>'
            '<path d="M20 30 H90 V90 H20 Z" fill="#facc15" stroke="#18181b"/>'
            '<line x1="40" y1="60" x2="115" y2="60" stroke="#18181b" stroke-width="2"/></g>'
        )
        ov_themed, ov_css = qc._theme_ai_svg_for_dark_mode(overlap_svg)
        ov_map = _extract_cls_colors(ov_css)
        for el in ET.fromstring(ov_themed).iter("line"):
            self.assertEqual(next((ov_map[c] for c in (el.attrib.get("class") or "").split() if c.startswith("as")), None), "#18181b")

        # (c) Same-winding nested subpaths (SVG nonzero fills inner rect) vs opposite-winding cutout hole!
        nz_svg = qc.sanitize_ai_svg(
            '<g><path d="M20 20 H160 V105 H20 Z M60 40 H120 V85 H60 Z" fill="#facc15" stroke="#18181b"/>'
            '<line x1="40" y1="62" x2="115" y2="62" stroke="#18181b" stroke-width="2"/>'
            '<circle cx="90" cy="62" r="2"/></g>'
        )
        nz_themed, nz_css = qc._theme_ai_svg_for_dark_mode(nz_svg)
        nz_map = _extract_cls_colors(nz_css)
        for el in ET.fromstring(nz_themed).iter("line"):
            self.assertEqual(next((nz_map[c] for c in (el.attrib.get("class") or "").split() if c.startswith("as")), None), "#18181b")
        hole_svg = qc.sanitize_ai_svg(
            '<g><path d="M20 20 H160 V105 H20 Z M60 40 V85 H120 V40 Z" fill="#facc15" stroke="#18181b"/>'
            '<circle cx="90" cy="62" r="2"/>'
            '<circle cx="35" cy="62" r="2"/></g>'
        )
        hl_themed, hl_css = qc._theme_ai_svg_for_dark_mode(hole_svg)
        hl_map = _extract_cls_colors(hl_css)
        for el in ET.fromstring(hl_themed).iter("circle"):
            fcol = next((hl_map[c] for c in (el.attrib.get("class") or "").split() if c.startswith("af")), None)
            self.assertEqual(fcol, "#dbe4ee" if el.attrib["cx"] == "90" else "#18181b")

        # (d) Nested <g opacity="0.35"> overhanging an opaque yellow rect -> line on 12.25% overhang gets chalk #dbe4ee!
        overhang_svg = qc.sanitize_ai_svg(
            '<g><rect x="110" y="20" width="140" height="80" fill="#facc15" stroke="#18181b"/>'
            '<g opacity="0.35"><g opacity="0.35">'
            '<rect x="40" y="20" width="280" height="80" fill="#facc15" stroke="#18181b"/>'
            '</g></g>'
            '<line x1="50" y1="60" x2="95" y2="60" stroke="#18181b" stroke-width="2"/></g>'
        )
        oh_themed, oh_css = qc._theme_ai_svg_for_dark_mode(overhang_svg)
        oh_map = _extract_cls_colors(oh_css)
        for el in ET.fromstring(oh_themed).iter("line"):
            self.assertEqual(next((oh_map[c] for c in (el.attrib.get("class") or "").split() if c.startswith("as")), None), "#dbe4ee")

        # 3. Pathological bombs: XXE, 100KB string, 200 shapes, depth 20, ReDoS transform
        for bomb in (
            "<!DOCTYPE a [<!ENTITY x 'boom'>]><g><circle cx='1' cy='1' r='1'/></g>",
            "<?xml version='1.0'?><g><circle cx='1' cy='1' r='1'/></g>",
            "<g>" + "<circle cx='10' cy='10' r='5'/>" * 1000 + "</g>",
            "<g>" * 15 + "<circle cx='1' cy='1' r='1'/>" * 5 + "</g>" * 15,
            "not xml at all <<<",
            None,
            12345,
        ):
            res = qc.sanitize_ai_svg(bomb)
            if res is not None:
                ET.fromstring(res)
                self.assertLessEqual(len(res.encode("utf8")), qc.MAX_AI_SVG_BYTES)


class TestAllCardStylesAndQAOutliersStress(unittest.TestCase):
    def test_all_7_styles_multilingual_backtick_and_rtl_roundtrip_matrix(self):
        outliers = [
            ("Pourquoi écrire `{` ? || Parce que le serveur aime le suspense 💀", "Devin (K)"),
            ("Pourquoi le serveur plante ? || `erreur || panne`", "Devin Answer Only (K)"),
            ("`{` || `}`", "Pure Braces (K)"),
            ("¿Por qué falla {codeblock: falso || cierto}? || Porque {codeblock: a || b} se ríe 🔥", "Code Both (K)"),
            ("Only {codeblock: a || b} no split here 💀", "Single Code (K)"),
            ("`unbalanced {` and {codeblock: nested {a: {b: 1}}} bình thường ế ồ ằ ợ ữ", "VN Diacritics (K)"),
            ("|| leading empty side", "Edge 1 (K)"),
            ("trailing empty side ||", "Edge 2 (K)"),
            ("حذفت سطراً فاندلع {codeblock: خطأ < 1 & 2} ¯\\_(ツ)_/¯ 🔥", "المبرمج (جيميني)"),
            ("لماذا هرب الحاسوب؟ || `خطأ || حريق` 🐱", "فكاهي (جيميني)"),
            ("நான் பீன்ஸை ஆமைச் சாம்பலாக வறுத்து சூப் முட்டி பிழை வந்தது 🦎", "அதிர்ஹரசு (கணினி)"),
            ("ကျွန်တော် ကုဒ်တစ်ကြောင်း ဖျက်လိုက်တာနဲ့ ဆာဗာပေါက်ကွဲတယ် 🦎", "မြန်မာ (ဂျီမီနီ)"),
            ("👨‍👩‍👧‍👦🇻🇳👍🏽" * 12, "ZWJ Flood (K)"),
            ("日本語長文テスト" * 12 + " || " + "한국어답변테스트" * 8, "CJK QA (K)"),
            ("<script>alert(1)</script> & \"quotes\" || 'single' <img onerror=1>", "<XSS> (K)"),
        ]
        sample_svg = qc.sanitize_ai_svg(
            '<g><circle cx="60" cy="60" r="18" fill="none" stroke="#ffffff"/>'
            '<rect x="120" y="40" width="50" height="40" fill="white"/>'
            '<line x1="200" y1="20" x2="260" y2="110" stroke="#ef4444" stroke-width="2"/></g>'
        )
        all_styles = ("classic", *(s for s, _ in aq.EXTRA_QUOTE_CARDS))
        with tempfile.TemporaryDirectory() as tmp:
            for style in all_styles:
                for idx, (q, a) in enumerate(outliers):
                    with self.subTest(style=style, idx=idx):
                        out = Path(tmp) / f"{style}_{idx}.svg"
                        aq.render_styled_quote_svg(aq, q, a, style, out, ai_svg=(sample_svg if style == "xkcd" else None))
                        raw = out.read_bytes()
                        ET.fromstring(raw)
                        txt = raw.decode("utf8")
                        self.assertIn("prefers-color-scheme: dark", txt)
                        self.assertNotIn("<script>", txt)
                        if style == "joke" and aq.split_qa_quote(q) is not None:
                            self.assertIn('data-part="a"', txt)
                            # Backtick-only question/answer must keep <tspan class="code"> formatting!
                            if "`erreur || panne`" in q:
                                self.assertIn('<tspan class="code">erreur || panne</tspan>', txt)
                            if "`{`" in q:
                                self.assertIn('<tspan class="code">{</tspan>', txt)
                                self.assertNotIn("{codeblock:", txt)
                        if style == "xkcd":
                            self.assertIn('class="paper"', txt)
                            self.assertIn('clip-path="url(#xkcd-clip)"', txt)
                        rec = aq.card_from_svg(raw)
                        self.assertIsNotNone(rec)
                        self.assertEqual(rec[1], aq._safe_slice(aq._strip_quotes(a), 100))
                        # CodeRabbit #2 regression: unbalanced backtick code like `{` must preserve exact comparable_quote() key!
                        if style == "joke" and "`{`" in q:
                            self.assertEqual(aq.comparable_quote(rec[0]), aq.comparable_quote(q))

    def test_editorial_5_slide_carousel_all_5_rotate_fresh_and_roundtrip(self):
        archive = [
            (f"Câu chế thế giới số {i} không trùng ai 🔥", f"Tác giả {i} (Song Tử)", {"profile": "world_chaos"})
            for i in range(30)
        ]
        rng = random.Random(42)
        with tempfile.TemporaryDirectory() as tmp:
            ed_path = Path(tmp) / "ai-quote-editorial.svg"
            # Run 1: pick 5 distinct slides
            e1 = aq.pick_extra_entries(
                archive, archive[0][0], previous=[""] * len(aq.EXTRA_QUOTE_CARDS), rng=rng,
                styles=[s for s, _ in aq.EXTRA_QUOTE_CARDS],
            )
            ed_idx = next(i for i, (s, _) in enumerate(aq.EXTRA_QUOTE_CARDS) if s == "editorial")
            shown1 = {aq.comparable_quote(archive[0][0])} | {aq.comparable_quote(q) for q, _, _ in e1}
            slides1 = aq.pick_editorial_slides(
                archive, (e1[ed_idx][0], e1[ed_idx][1]), exclude_keys=shown1, previous_slides=(), rng=rng,
            )
            self.assertEqual(len(slides1), 5)
            self.assertEqual(len({aq.comparable_quote(q) for q, _ in slides1}), 5)
            aq.render_styled_quote_svg(aq, slides1[0][0], slides1[0][1], "editorial", ed_path, slides=slides1)
            raw1 = ed_path.read_bytes()
            txt1 = raw1.decode("utf8")
            ET.fromstring(raw1)
            for idx in range(5):
                self.assertIn(f'data-slide="{idx}"', txt1)
            self.assertIn("@keyframes ed-slide", txt1)
            self.assertIn("@keyframes ed-dot", txt1)
            self.assertGreater(txt1.index("prefers-reduced-motion: reduce"), txt1.index("prefers-color-scheme: dark"))
            # card_from_svg returns Slide 0; slides_from_svg returns ALL 5 slides!
            self.assertEqual(aq.comparable_quote(aq.card_from_svg(raw1)[0]), aq.comparable_quote(slides1[0][0]))
            prev5 = aq.slides_from_svg(raw1)
            self.assertEqual(len(prev5), 5)

            # Run 2: ALL 5 slides MUST change (zero overlap with Run 1's 5 slides AND zero overlap with other cards!)
            prev_extras = [prev5 if s == "editorial" else "" for s, _ in aq.EXTRA_QUOTE_CARDS]
            e2 = aq.pick_extra_entries(
                archive, archive[1][0], previous=prev_extras, rng=rng,
                styles=[s for s, _ in aq.EXTRA_QUOTE_CARDS],
            )
            shown2 = {aq.comparable_quote(archive[1][0])} | {aq.comparable_quote(q) for q, _, _ in e2}
            slides2 = aq.pick_editorial_slides(
                archive, (e2[ed_idx][0], e2[ed_idx][1]), exclude_keys=shown2, previous_slides=prev5, rng=rng,
            )
            self.assertEqual(len(slides2), 5)
            k1 = {aq.comparable_quote(q) for q, _ in slides1}
            k2 = {aq.comparable_quote(q) for q, _ in slides2}
            self.assertTrue(k1.isdisjoint(k2), f"Editorial slide repeated across hourly runs: {k1 & k2}")
            other_shown2 = {aq.comparable_quote(archive[1][0])} | {
                aq.comparable_quote(q) for i, (q, _, _) in enumerate(e2) if i != ed_idx
            }
            self.assertTrue(k2.isdisjoint(other_shown2))

            # Fallback mode (AI down, empty archive) -> still yields 5 distinct Vietnamese non-Q&A slides!
            fb_slides = aq.pick_editorial_slides(
                [], aq.STYLE_FALLBACKS["editorial"], exclude_keys=(), previous_slides=(), rng=rng, force_fallback=True,
            )
            self.assertEqual(len(fb_slides), 5)
            self.assertEqual(len({aq.comparable_quote(q) for q, _ in fb_slides}), 5)
            self.assertTrue(all(aq.split_qa_quote(q) is None for q, _ in fb_slides))

            # Every one of the 7 self-hosted quote cards has its own distinct light & dark `.code` color!
            import re
            light_code_colors, dark_code_colors = set(), set()
            for style in ("classic", *(s for s, _ in aq.EXTRA_QUOTE_CARDS)):
                p_style = Path(tmp) / f"cb_{style}.svg"
                aq.render_styled_quote_svg(aq, "Lỗi {codeblock: cháy_mạch(404)} 🔥", "Bot", style, p_style)
                body = p_style.read_text(encoding="utf8")
                self.assertNotIn("underline", body, f"Codeblock underline makes text hard to read on {style}")
                before_dark, after_dark = body.split("prefers-color-scheme: dark", 1)
                ml = re.search(r"\.code\s*\{[^}]*fill:\s*(#[0-9a-fA-F]{6})", before_dark)
                md = re.search(r"\.code\s*\{[^}]*fill:\s*(#[0-9a-fA-F]{6})", after_dark)
                self.assertIsNotNone(ml, style)
                self.assertIsNotNone(md, style)
                light_code_colors.add(ml.group(1).lower())
                dark_code_colors.add(md.group(1).lower())
                # Decorative code delimiters (class="mark code-d") must NEVER leak into card_from_svg()!
                rec = aq.card_from_svg(p_style.read_bytes())
                self.assertEqual(aq.comparable_quote(rec[0]), aq.comparable_quote("Lỗi {codeblock: cháy_mạch(404)} 🔥"))
            self.assertEqual(len(light_code_colors), 7)
            self.assertEqual(len(dark_code_colors), 7)


class TestMultiYearRotationAndSystemHealthStress(unittest.TestCase):
    def test_500_simulated_hourly_runs_profile_balance_and_no_duplicates(self):
        rng = random.Random(99)
        archive = []
        valid_svg = qc.sanitize_ai_svg(
            '<g><circle cx="60" cy="60" r="15" stroke="#18181b" fill="none"/>'
            '<rect x="140" y="50" width="40" height="40" fill="#2563eb"/>'
            '<line x1="20" y1="110" x2="400" y2="110" stroke="#18181b" stroke-width="2"/></g>'
        )
        counter = [0]
        prev_slots = [""] * len(aq.EXTRA_QUOTE_CARDS)
        prev_primary = ""

        def fake_fetch(r=None, history=(), *, exhausted=None, profile=None, svg_out=None):
            counter[0] += 1
            n = counter[0]
            # Simulate 25% random API outage & 40% xkcd_slop SVG failure to stress fallback recovery!
            if rng.random() < 0.25:
                return (*aq.FALLBACK_QUOTES[0], False)
            if profile == "xkcd_slop":
                if rng.random() < 0.40:
                    return (*aq.FALLBACK_QUOTES[0], False)
                if svg_out is not None:
                    svg_out["svg"] = valid_svg
                return (f"Truyện AI số {n} 🖍️", f"Họa Sĩ {n}", True)
            if profile == "qa_antijoke":
                return (f"Câu hỏi số {n}? || Đáp án bất ngờ {n} 💀", f"Thánh Đùa {n}", True)
            return (f"Câu chế {profile} số {n} 🔥", f"Bot {n}", True)

        start = datetime(2027, 1, 1, 0, 0, tzinfo=timezone.utc)
        last_gen = None
        ed_idx = next(i for i, (s, _) in enumerate(aq.EXTRA_QUOTE_CARDS) if s == "editorial")
        prev_ed_slides = ()
        for hour in range(500):
            now = start + timedelta(hours=hour)
            prof = aq.pick_prompt_profile(archive, rng)
            st_trace = {}
            with patch.object(aq, "fetch_ai_quote", side_effect=fake_fetch):
                q, a, src = aq.choose_quote(
                    archive, prev_primary, rng, now_utc=now, last_gen_utc=last_gen, profile=prof,
                    status_out=st_trace, bootstrap_profiles=True,
                )
            if src == "new":
                last_gen = now
            self.assertLessEqual(len(archive), aq.MAX_ARCHIVE)
            if src != "fallback" and archive:
                q, a = aq.pick_classic_entry(archive, prev_primary, rng=rng)
            prev_with_ed = [prev_ed_slides if i == ed_idx else prev_slots[i] for i in range(len(aq.EXTRA_QUOTE_CARDS))]
            entries = aq.pick_extra_entries(
                archive, q, previous=prev_with_ed, rng=rng, force_fallback=(src == "fallback"),
            )
            all_shown = {aq.comparable_quote(q)} | {aq.comparable_quote(eq) for eq, _, _ in entries}
            ed_slides = aq.pick_editorial_slides(
                archive, (entries[ed_idx][0], entries[ed_idx][1]),
                exclude_keys=all_shown, previous_slides=prev_ed_slides, rng=rng, force_fallback=(src == "fallback"),
            )
            # Zero duplicates across ALL 11 visible quote slots (classic + 5 single cards + 5 editorial slides)!
            all_11_keys = (
                [aq.comparable_quote(q)]
                + [aq.comparable_quote(eq) for i, (eq, _, _) in enumerate(entries) if i != ed_idx]
                + [aq.comparable_quote(sq) for sq, _ in ed_slides]
            )
            if not aq.needs_profile_bootstrap(archive):
                self.assertEqual(len(ed_slides), 5)
                self.assertEqual(len(set(all_11_keys)), 11, f"Duplicate across 11 slots at hour {hour}")
                # Strict 0% cross-profile leakage across ALL 7 cards + ALL 5 editorial slides!
                prof_of = {aq.comparable_quote(c[0]): c[2]["profile"] for c in archive if len(c) >= 3 and "profile" in c[2]}
                self.assertEqual(prof_of.get(aq.comparable_quote(q)), aq.STYLE_PROFILES["classic"])
                for (st, _), (eq, _, _) in zip(aq.EXTRA_QUOTE_CARDS, entries):
                    self.assertEqual(prof_of.get(aq.comparable_quote(eq)), aq.STYLE_PROFILES[st], f"Leak on {st} at hour {hour}")
                for sq, _ in ed_slides:
                    self.assertEqual(prof_of.get(aq.comparable_quote(sq)), "world_chaos", f"Editorial slide leak at hour {hour}")
            prev_primary = q
            prev_slots = [eq for eq, _, _ in entries]
            prev_ed_slides = [sq for sq, _ in ed_slides]

        # All 7 dedicated profiles populated and 2x-weighted world_chaos holds a clear lead!
        prof_counts = {p: 0 for p in aq.PROMPT_PROFILES}
        for c in archive:
            if len(c) >= 3 and c[2].get("profile") in prof_counts:
                prof_counts[c[2]["profile"]] += 1
        self.assertEqual(set(p for p, cnt in prof_counts.items() if cnt > 0), set(aq.PROMPT_PROFILES))
        self.assertGreater(prof_counts["world_chaos"], max(cnt for p, cnt in prof_counts.items() if p != "world_chaos"))

    def test_status_card_every_failure_mode_and_monthly_refresh_cadence(self):
        readme = (REPO_ROOT / "README.md").read_text(encoding="utf8")
        wf_text = "".join(p.read_text(encoding="utf8") for p in (REPO_ROOT / ".github" / "workflows").glob("*.yml"))
        now = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)
        ok_status = json.dumps({"last_api_ok": True, "consecutive_api_failures": 0, "stride_hours": 8, "last_api_ok_utc": "2026-12-30T08:00:00Z"}).encode()
        ok_arch = json.dumps([["Câu ổn định 🌿", "Bếp (Song Tử)"]]).encode()
        ok_pet = json.dumps({"xp": "123456", "feeds": 10}).encode()

        # Verify status-quote.svg sits FIRST under ## Quotes, followed immediately by the 5-slide editorial carousel!
        q_pos = readme.index("## Quotes")
        st_pos = readme.index("status-output/images/status-quote.svg")
        ed_pos = readme.index("ai-quote-output/images/ai-quote-editorial.svg")
        first_ext = readme.index("quotes-github-readme.vercel.app")
        self.assertLess(q_pos, st_pos)
        self.assertLess(st_pos, ed_pos)
        self.assertLess(ed_pos, first_ext)

        # Baseline healthy -> Green Grass Field
        base = sc.collect_health(
            readme, wf_text, read_branch=lambda b, p: SVG_MIN, age_branch=lambda b: 60,
            ai_status_raw=ok_status, ai_archive_raw=ok_arch, pet_state_raw=ok_pet,
            workflow_conclusions={"ai-quote.yml": "success", "metrics.yml": "success", "pet.yml": "success", "snake.yml": "success"},
            now_utc=now, require_json=True,
        )
        self.assertTrue(base["ok"], f"Unexpected errors: {base['errors']}")

        # Exhaustive failure-injection matrix: EVERY real-world failure flips the exact subsystem to False!
        failure_scenarios = [
            ("wakatime_missing_token", {"metrics-wakatime.svg": b"<svg>Waiting for WakaTime access.</svg>"}, {}, ok_status, ok_arch, ok_pet, {}, "metrics"),
            ("wakatime_expired", {"metrics-wakatime.svg": b"<svg>WakaTime access expired or unauthorized.</svg>"}, {}, ok_status, ok_arch, ok_pet, {}, "metrics"),
            ("wakatime_waiting", {"metrics-wakatime.svg": b"<svg>Waiting for recorded coding activity.</svg>"}, {}, ok_status, ok_arch, ok_pet, {}, "metrics"),
            ("rank_unknown", {"metrics-activity.svg": b"<svg>Rank unknown</svg>"}, {}, ok_status, ok_arch, ok_pet, {}, "metrics"),
            ("lowlighter_error", {"metrics-overview.svg": b'<svg><g class="error">boom</g></svg>'}, {}, ok_status, ok_arch, ok_pet, {}, "metrics"),
            ("metrics_stale_forcepush", {}, {"metrics-output": 10 * 3600}, ok_status, ok_arch, ok_pet, {}, "metrics"),
            ("metrics_branch_deleted", {}, {"metrics-output": None}, ok_status, ok_arch, ok_pet, {}, "metrics"),
            ("ai_silent_api_fail", {}, {}, json.dumps({"last_api_ok": False, "consecutive_api_failures": 1}).encode(), ok_arch, ok_pet, {}, "ai"),
            ("ai_stale_gen_60h", {}, {}, json.dumps({"last_api_ok": True, "consecutive_api_failures": 0, "stride_hours": 8, "last_api_ok_utc": "2026-12-27T00:00:00Z"}).encode(), ok_arch, ok_pet, {}, "ai"),
            ("ai_archive_corrupt", {}, {}, ok_status, b"{not-a-list", ok_pet, {}, "ai"),
            ("ai_archive_missing", {}, {}, ok_status, None, ok_pet, {}, "ai"),
            ("pet_json_corrupt", {}, {}, ok_status, ok_arch, b'{"no_xp": true}', {}, "pet"),
            ("pet_json_missing", {}, {}, ok_status, ok_arch, None, {}, "pet"),
            ("pet_workflow_failed", {}, {}, ok_status, ok_arch, ok_pet, {"pet.yml": "failure"}, "pet"),
            ("pacman_branch_stale", {}, {"output": 40 * 3600}, ok_status, ok_arch, ok_pet, {}, "pacman"),
            ("snake_workflow_timeout", {}, {}, ok_status, ok_arch, ok_pet, {"snake.yml": "timed_out"}, "pacman"),
            ("ci_pages_workflow_failed", {}, {}, ok_status, ok_arch, ok_pet, {"pages.yml": "failure"}, "ci"),
            ("ci_codeql_failed", {}, {}, ok_status, ok_arch, ok_pet, {"codeql": "failure"}, "ci"),
            ("ci_custom_workflow_timeout", {}, {}, ok_status, ok_arch, ok_pet, {"extra-ci.yml": "timed_out"}, "ci"),
        ]
        for label, file_overrides, age_overrides, st_raw, arch_raw, pet_raw, wf_concl, bad_sub in failure_scenarios:
            with self.subTest(scenario=label):
                def read_fn(b, p, ov=file_overrides):
                    for suffix, blob in ov.items():
                        if p.endswith(suffix):
                            return blob
                    return SVG_MIN
                def age_fn(b, ov=age_overrides):
                    return ov[b] if b in ov else 60
                res = sc.collect_health(
                    readme, wf_text, read_branch=read_fn, age_branch=age_fn,
                    ai_status_raw=st_raw, ai_archive_raw=arch_raw, pet_state_raw=pet_raw,
                    workflow_conclusions=wf_concl, now_utc=now, require_json=True,
                )
                self.assertFalse(res["ok"], f"{label} should fail health check")
                self.assertFalse(res["subsystems"][bad_sub], f"{label} should mark {bad_sub} down")

        # Devin PR #102 #1 + CodeRabbit #6/#7 regressions: skipped non-pet runs AND gate-only scheduled runs
        # MUST NOT mask an earlier generator failure, and fetch errors are distinguished from missing branch!
        self.assertEqual(
            sc.pick_latest_meaningful_conclusion([
                {"conclusion": "skipped"},
                {"conclusion": "cancelled"},
                {"conclusion": "failure"},
                {"conclusion": "success"},
            ]),
            "failure",
        )
        self.assertEqual(
            sc.pick_latest_meaningful_conclusion([{"conclusion": "skipped"}, {"conclusion": "success"}]),
            "success",
        )
        gate_only_jobs = {
            "jobs": [{
                "steps": [
                    {"number": 1, "name": "Set up job", "conclusion": "success"},
                    {"number": 2, "name": "Skip backup schedule if metrics-output is still fresh", "conclusion": "success"},
                    {"number": 3, "name": "Render rank, streak, and WakaTime", "conclusion": "skipped"},
                    {"number": 4, "name": "Publish profile metrics", "conclusion": "skipped"},
                    {"number": 5, "name": "Post Run actions/checkout", "conclusion": "success"},
                    {"number": 6, "name": "Complete job", "conclusion": "success"},
                ],
            }],
        }
        real_gen_jobs = {
            "jobs": [{
                "steps": [
                    {"number": 1, "name": "Skip backup schedule if metrics-output is still fresh", "conclusion": "success"},
                    {"number": 2, "name": "Render rank, streak, and WakaTime", "conclusion": "success"},
                    {"number": 3, "name": "Publish profile metrics", "conclusion": "success"},
                ],
            }],
        }
        self.assertTrue(sc.is_gate_only_run(gate_only_jobs))
        self.assertFalse(sc.is_gate_only_run(real_gen_jobs))
        self.assertEqual(
            sc.pick_latest_meaningful_conclusion(
                [
                    {"id": 101, "event": "schedule", "conclusion": "success"},
                    {"id": 100, "event": "workflow_dispatch", "conclusion": "failure"},
                ],
                is_gate_only=lambda r: r["id"] == 101,
            ),
            "failure",
        )
        self.assertEqual(sc.classify_fetch_result(0, b""), "ok")
        self.assertEqual(sc.classify_fetch_result(128, b"fatal: couldn't find remote ref refs/heads/status-output"), "missing")
        self.assertEqual(sc.classify_fetch_result(128, b"fatal: unable to access 'https://github.com/...': Could not resolve host"), "error")

        # Exhaustive 16-state (2^4) combo matrix: verify theme selection, AI combo prompt parsing, cadence, and fallbacks!
        pool_doc = sc.load_status_quotes(None)
        calls = []

        def fake_status_fetch(prompt_kind, hist, user_vars=None):
            calls.append((prompt_kind, dict(user_vars or {})))
            tag = (user_vars or {}).get("failed", "ALL OK")
            return (f"Meme {prompt_kind} [{tag}] #{len(calls)} 🌋", f"Bot {len(calls)}")

        # 1. Healthy (0/4 down) -> Sun/Moon Grass Meadow, 24h normal refresh, duplicate rejected without stamping
        got_h = sc.maybe_refresh_healthy_pool(pool_doc, now, fetch_fn=fake_status_fetch)
        self.assertIsNotNone(got_h)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[-1][0], "healthy")
        # Within 24h -> 0 calls
        self.assertIsNone(sc.maybe_refresh_healthy_pool(pool_doc, now + timedelta(hours=12), fetch_fn=fake_status_fetch))
        self.assertEqual(len(calls), 1)
        # After 24h -> duplicate matching pool OR built-in seed returns None and does NOT advance timestamp
        day2 = now + timedelta(hours=25)
        prev_h_stamp = pool_doc["last_healthy_gen_utc"]
        self.assertIsNone(sc.maybe_refresh_healthy_pool(pool_doc, day2, fetch_fn=lambda k, h, uv=None: (pool_doc["healthy"][0][0], "Dup")))
        self.assertEqual(pool_doc["last_healthy_gen_utc"], prev_h_stamp)
        self.assertIsNone(sc.maybe_refresh_healthy_pool(pool_doc, day2, fetch_fn=lambda k, h, uv=None: sc.HEALTHY_SYSTEM_QUOTES[0]))
        self.assertEqual(pool_doc["last_healthy_gen_utc"], prev_h_stamp)
        self.assertIsNotNone(sc.maybe_refresh_healthy_pool(pool_doc, day2, fetch_fn=fake_status_fetch))
        self.assertEqual(len(calls), 2)

        # 2. All 32 subsystem combinations (2^5: AI, STATS, PET, PACMAN, CI)
        with tempfile.TemporaryDirectory() as tmp_s:
            for mask in range(32):
                subs = {
                    "ai": bool(mask & 1),
                    "metrics": bool(mask & 2),
                    "pet": bool(mask & 4),
                    "pacman": bool(mask & 8),
                    "ci": bool(mask & 16),
                }
                failed_n = sum(1 for v in subs.values() if not v)
                h_state = {"ok": failed_n == 0, "subsystems": subs, "errors": [f"err-{mask}"]}
                expected_theme = "grass" if failed_n == 0 else ("hell" if failed_n == 5 else "lava")
                self.assertEqual(sc.status_theme(h_state), expected_theme)

                before_calls = len(calls)
                fresh = sc.maybe_generate_combo_error_meme(pool_doc, h_state, now + timedelta(hours=mask * 5), fetch_fn=fake_status_fetch)
                if 1 <= failed_n <= 4 and subs["ai"]:
                    # Non-AI partial outage (incl. CI-only failure!) -> MUST prompt AI with the EXACT failed vs working labels!
                    self.assertIsNotNone(fresh)
                    self.assertEqual(len(calls), before_calls + 1)
                    p_kind, uv = calls[-1]
                    self.assertEqual(p_kind, "combo_error")
                    for k, lbl in sc.SUBSYSTEM_LABELS:
                        if subs[k]:
                            self.assertIn(lbl, uv["working"])
                            self.assertNotIn(lbl, uv["failed"])
                        else:
                            self.assertIn(lbl, uv["failed"])
                            self.assertNotIn(lbl, uv["working"])
                else:
                    # Healthy (0/5) OR AI itself down (incl. 5/5 Literal Hell) -> ZERO combo-error AI calls!
                    self.assertIsNone(fresh)
                    self.assertEqual(len(calls), before_calls)

                q_sel, a_sel = sc.pick_status_quote(h_state, pool_doc, fresh_quote=fresh, rng=random.Random(mask))
                svg_p = sc.render_status_svg(h_state, q_sel, a_sel, Path(tmp_s) / f"mask_{mask}.svg")
                svg_body = svg_p.read_text(encoding="utf8")
                ET.fromstring(svg_body)
                if expected_theme == "grass":
                    self.assertIn("moon-body", svg_body)
                    self.assertIn("sun-rays", svg_body)
                    self.assertIn("CI ✓", svg_body)
                elif expected_theme == "lava":
                    self.assertIn(f"LAVA ALERT · {failed_n}/5 DOWN", svg_body)
                else:
                    self.assertIn("LITERAL HELL · 5/5 DOWN", svg_body)
                    self.assertIn("flame-core", svg_body)
                    self.assertIn("CI ✗", svg_body)

        # 3. Active outage cadence: same combo skips within 4h, regenerates after 4h, immediately regenerates on combo change,
        # and rejects duplicate combo roasts without advancing last_error_gen_utc!
        t0 = datetime(2027, 2, 1, 0, 0, tzinfo=timezone.utc)
        st_mp = {"ok": False, "subsystems": {"ai": True, "metrics": False, "pet": False, "pacman": True, "ci": True}, "errors": ["waka+pet"]}
        st_mpp = {"ok": False, "subsystems": {"ai": True, "metrics": False, "pet": False, "pacman": False, "ci": False}, "errors": ["waka+pet+pac+ci"]}
        fresh1 = sc.maybe_generate_combo_error_meme(pool_doc, st_mp, t0, fetch_fn=fake_status_fetch)
        self.assertIsNotNone(fresh1)
        self.assertIsNone(sc.maybe_generate_combo_error_meme(pool_doc, st_mp, t0 + timedelta(hours=2), fetch_fn=fake_status_fetch))
        # Combo changes 1h later -> generates IMMEDIATELY!
        fresh2 = sc.maybe_generate_combo_error_meme(pool_doc, st_mpp, t0 + timedelta(hours=3), fetch_fn=fake_status_fetch)
        self.assertIsNotNone(fresh2)
        # Duplicate at +8h -> returns None and does NOT advance timestamp
        prev_e_stamp = pool_doc["last_error_gen_utc"]
        self.assertIsNone(sc.maybe_generate_combo_error_meme(
            pool_doc, st_mpp, t0 + timedelta(hours=8),
            fetch_fn=lambda k, h, uv=None: fresh2,
        ))
        self.assertEqual(pool_doc["last_error_gen_utc"], prev_e_stamp)

        # 4. Fallback pools when AI is down: 1-4 down -> ERROR_CHAOS + VN FALLBACK; 5/5 down -> HELL_APOCALYPSE + VN FALLBACK
        rng = random.Random(7)
        ai_down = {"ok": False, "subsystems": {"ai": False, "metrics": True, "pet": True, "pacman": True, "ci": True}, "errors": ["ai down"]}
        hell_down = {"ok": False, "subsystems": {"ai": False, "metrics": False, "pet": False, "pacman": False, "ci": False}, "errors": ["all down"]}
        ai_down_set = {sc.pick_status_quote(ai_down, pool_doc, rng=rng)[0] for _ in range(200)}
        self.assertTrue(any(q in ai_down_set for q, _ in sc.ERROR_CHAOS_QUOTES))
        self.assertTrue(any(q in ai_down_set for q, _ in aq.FALLBACK_QUOTES if aq.split_qa_quote(q) is None))
        hell_set = {sc.pick_status_quote(hell_down, pool_doc, rng=rng)[0] for _ in range(200)}
        self.assertTrue(any(q in hell_set for q, _ in sc.HELL_APOCALYPSE_QUOTES))
        self.assertTrue(any(q in hell_set for q, _ in aq.FALLBACK_QUOTES if aq.split_qa_quote(q) is None))
        prev_q = sc.HELL_APOCALYPSE_QUOTES[0][0]
        for seed in range(50):
            self.assertNotEqual(sc.pick_status_quote(hell_down, pool_doc, prev_quote=prev_q, rng=random.Random(seed))[0], prev_q)


if __name__ == "__main__":
    unittest.main()
