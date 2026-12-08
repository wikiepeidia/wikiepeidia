"""WCAG 2.2 SC 1.4.11 (non-text contrast, 3:1) for every README icon, rendered in Chromium on GitHub's
light and dark page colours. Static colour checks miss gradients, PNGs and remote icons; a render doesn't."""
import io
import re
import unittest
from urllib.parse import quote
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PAGES = {"light": (255, 255, 255), "dark": (13, 17, 23)}  # GitHub's #ffffff and #0d1117
# Ink is the part of an icon that isn't its background (the page, or the icon's own opaque tile).
# At least this much of it must clear 3:1 against that background, so the shape stays recognisable.
MIN_INK_PASSING = 0.5
# Raster art with its own baked-in background: the logo is the essential presentation (WCAG's exception).
EXEMPT = {
    "BeamNG.drive": "official app icon on its own white plate",
    "Bee Swarm Simulator": "game key art",
    "Pet Rescue Saga (rarely used)": "game key art",
    "PixelExperience (rarely used)": "raster logo with its own plate",
    "LineageOS (rarely used)": "raster logo with its own plate",
}


def relative_luminance(rgb):
    """WCAG 2.2 relative luminance (sRGB threshold 0.04045, as corrected in the 2.2 text)."""
    import numpy as np
    c = np.asarray(rgb, dtype=float) / 255
    c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return c @ np.array([0.2126, 0.7152, 0.0722])


def contrast(a, b):
    import numpy as np
    la, lb = relative_luminance(a), relative_luminance(b)
    return (np.maximum(la, lb) + 0.05) / (np.minimum(la, lb) + 0.05)


def readme_icons():
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf8")
    found = re.findall(r'<img src="([^"]+)" alt="([^"]+)"[^>]*width="(\d+)" height="32"', readme)
    return [(src, alt, int(width)) for src, alt, width in found]


def render(icons):
    """{theme: [RGB array at 2x]} for each icon, or None if Chromium or a remote icon isn't available."""
    try:
        import numpy as np
        from PIL import Image
        from playwright.sync_api import sync_playwright
    except ImportError:
        return None
    shots = {}
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(device_scale_factor=2)
            for theme, colour in PAGES.items():
                tags = "".join(f'<img id="i{n}" src="{src if src.startswith(("http", "data:")) else (REPO_ROOT / src).as_uri()}" '
                               f'width="{width}" height="32" style="margin:4px">' for n, (src, _, width) in enumerate(icons))
                sheet = REPO_ROOT / "images" / ".contrast-sheet.html"  # a file page may load file:// images
                sheet.write_text(f'<body style="background:rgb{colour};margin:0">{tags}</body>', encoding="utf8")
                try:
                    page.goto(sheet.as_uri())
                    page.wait_for_load_state("networkidle")
                    if page.evaluate("[...document.images].some(i => !i.naturalWidth)"):
                        return None  # offline: a remote icon didn't load
                    shots[theme] = [np.asarray(Image.open(io.BytesIO(page.locator(f"#i{n}").screenshot())).convert("RGB"),
                                               dtype=float) for n in range(len(icons))]
                finally:
                    sheet.unlink(missing_ok=True)
            browser.close()
    except Exception:  # no browser installed
        return None
    return shots


def ink_passing(light, dark, theme):
    """Share of the icon's ink (stroke cores, anti-aliased rims dropped) at 3:1 or more against its background."""
    import numpy as np
    rgb = light if theme == "light" else dark
    k, h, w = 3, rgb.shape[0], rgb.shape[1]
    sides = lambda a: np.concatenate([a[k, w//4:-w//4], a[-k-1, w//4:-w//4], a[h//4:-h//4, k], a[h//4:-h//4, -k-1]])
    # A tile is opaque: its edge looks the same whichever page it sits on.
    tiled = (np.abs(sides(light) - sides(dark)).max(axis=1) < 6).mean() > 0.9
    if tiled:
        background = np.median(sides(rgb), axis=0)
        ink = contrast(rgb, background) >= 1.25  # ignore a tile's own subtle gradient
        ink[:k + 2], ink[-k - 2:], ink[:, :k + 2], ink[:, -k - 2:] = False, False, False, False
    else:
        background = np.array(PAGES[theme], dtype=float)
        ink = np.abs(rgb - background).max(axis=2) > 6
    core = ink.copy()
    for shift in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        core &= np.roll(ink, shift, axis=(0, 1))
    if not core.any():
        return 0.0
    return float((contrast(rgb[core], background) >= 3).mean())


class IconContrastTests(unittest.TestCase):
    def test_wcag_formula(self):
        self.assertAlmostEqual(float(contrast((255, 255, 255), (0, 0, 0))), 21.0, places=6)
        self.assertAlmostEqual(float(contrast((255, 255, 255), (255, 255, 255))), 1.0)
        self.assertAlmostEqual(float(contrast((118, 118, 118), (255, 255, 255))), 4.54, places=2)  # #767676, the AA grey
        self.assertAlmostEqual(float(contrast((255, 255, 255), PAGES["dark"])), 18.92, places=2)

    def test_the_check_catches_faint_icons_and_passes_clear_ones(self):
        svg = lambda body: "data:image/svg+xml," + quote(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">{body}</svg>')
        icons = [(svg('<circle cx="16" cy="16" r="12" fill="#FDE047"/>'), "bare yellow", 32),
                 (svg('<rect width="32" height="32" rx="7" fill="#0F172A"/><path d="M8 8h16v16H8z" fill="#003B57"/>'), "navy on dark tile", 32),
                 (svg('<rect width="32" height="32" rx="7" fill="#1877F2"/><path d="M8 8h16v16H8z" fill="#FFFFFF"/>'), "white on blue tile", 32)]
        shots = render(icons)
        if shots is None:
            self.skipTest("needs Playwright with Chromium")
        share = lambda n, theme: ink_passing(shots["light"][n], shots["dark"][n], theme)
        self.assertLess(share(0, "light"), MIN_INK_PASSING)  # yellow on white: 1.3:1
        self.assertGreater(share(0, "dark"), MIN_INK_PASSING)  # the same yellow is fine on dark
        self.assertLess(share(1, "light"), MIN_INK_PASSING)  # SQLite's old feather problem, on any page
        self.assertLess(share(1, "dark"), MIN_INK_PASSING)
        self.assertEqual([share(2, t) for t in PAGES], [1.0, 1.0])

    def test_every_readme_icon_is_recognisable_in_light_and_dark_mode(self):
        icons = readme_icons()
        self.assertGreater(len(icons), 80)
        for alt in EXEMPT:
            self.assertIn(alt, [a for _, a, _ in icons], f"stale exemption: {alt}")
        shots = render(icons)
        if shots is None:
            self.skipTest("needs Playwright with Chromium and network access for remote icons")
        failures = []
        for n, (src, alt, _) in enumerate(icons):
            if alt in EXEMPT:
                continue
            for theme in PAGES:
                share = ink_passing(shots["light"][n], shots["dark"][n], theme)
                if share < MIN_INK_PASSING:
                    failures.append(f"{alt} ({src}) on {theme}: {share:.0%} of its ink clears 3:1")
        self.assertEqual(failures, [])


if __name__ == "__main__":
    unittest.main()
