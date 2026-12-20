import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / ".github" / "scripts"))

import image_check  # noqa: E402

SVG = b'<svg xmlns="http://www.w3.org/2000/svg"/>'


class TestImageCheck(unittest.TestCase):
    def test_every_readme_image_has_a_publishing_workflow_and_a_limit(self):
        found = image_check.images((REPO_ROOT / "README.md").read_text(encoding="utf8"))
        allowed = image_check.limits("".join(p.read_text(encoding="utf8") for p in (REPO_ROOT / ".github" / "workflows").glob("*.yml")))
        self.assertEqual({branch for branch, _ in found}, {"metrics-output", "ai-quote-output", "pet-output", "output"})
        self.assertIn(("metrics-output", "images/metrics-wakatime.svg"), found)  # without its ?v=tachometer
        self.assertEqual({branch for branch, _ in found} - set(allowed), set())
        self.assertEqual(allowed["ai-quote-output"], 3 * 3600)  # hourly, but never less than 3 hours
        self.assertEqual(allowed["metrics-output"], 6 * 3600)
        self.assertEqual(image_check.problems(found, allowed, lambda branch, path: SVG, lambda branch: 60), [])

    def test_stale_missing_and_broken_images_are_reported(self):
        found = [("fresh", "a.svg"), ("stale", "b.svg"), ("gone", "c.svg"), ("fresh", "missing.svg"),
                 ("fresh", "broken.svg"), ("fresh", "page.svg"), ("orphan", "d.svg")]
        files = {"a.svg": SVG, "b.svg": SVG, "broken.svg": b"<svg", "page.svg": b"<html/>", "d.svg": SVG}
        ages = {"fresh": 3600, "stale": 7 * 3600, "orphan": 60}
        wrong = image_check.problems(found, {"fresh": 6 * 3600, "stale": 6 * 3600, "gone": 6 * 3600},
                                     lambda branch, path: files.get(path), ages.get)
        self.assertEqual(wrong[:3], ["gone: the branch doesn't exist", "orphan: no workflow publishes it",
                                     "stale: last updated 7h ago, more than its 6h"])
        self.assertEqual(wrong[3], "fresh/missing.svg: missing")
        self.assertTrue(wrong[4].startswith("fresh/broken.svg: broken SVG ("), wrong[4])
        self.assertEqual(wrong[5:], ["fresh/page.svg: not an SVG"])


if __name__ == "__main__":
    unittest.main()
