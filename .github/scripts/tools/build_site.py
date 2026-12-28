"""Put the preview page together: site/ plus only the browser-safe Python modules & data it runs in Pyodide.

    python .github/scripts/tools/build_site.py _site && python -m http.server -d _site"""

import json
import shutil
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
ROOT = SCRIPTS.parents[1]
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from pet import card as pet_card  # noqa: E402

# Exact browser-safe Python + data files shipped into _site/py/ (matches site/app.js MODULES).
PY_FILES = (
    "metrics/__init__.py",
    "metrics/infinite_number.py",
    "metrics/core.py",
    "metrics/rank_card.py",
    "pet/__init__.py",
    "pet/bignum.py",
    "pet/stages.py",
    "pet/rules.py",
    "pet/store.py",
    "pet/card.py",
    "data/streak-copy.json",
    "data/card-themes.json",
    "data/pet-countries.json",
)
SITE_FILES = (
    "index.html", "details.html", "style.css", "app.js", "brand.js", "i18n.js", "i18n-boot.js",
    "counter.js", "ignition.js", "leaderboard.js", "details.js", "sw.js", "translations.json",
)


def build(target):
    target = Path(target)
    for sub in ("py/metrics", "py/pet", "py/data", "leaderboard", "fonts"):
        (target / sub).mkdir(parents=True, exist_ok=True)
    for name in SITE_FILES:
        shutil.copy(ROOT / "site" / name, target / name)
    shutil.copy(ROOT / "site" / "leaderboard" / "index.html", target / "leaderboard" / "index.html")
    for font in (ROOT / "site" / "fonts").glob("*.woff2"):
        shutil.copy(font, target / "fonts" / font.name)
    for rel in PY_FILES:
        shutil.copy(SCRIPTS / rel, target / "py" / rel)
    shutil.copy(ROOT / "site" / "preview.py", target / "py" / "preview.py")
    # Inline all stage icons (devicons, brand/stack/game/AI SVGs, custom PNGs) into the browser copy of data/pet-stages.json.
    license_note = json.loads((SCRIPTS / "data" / "devicons.json").read_text(encoding="utf8"))["license"]
    core_stages = json.loads((SCRIPTS / "data" / "pet-stages.json").read_text(encoding="utf8"))["stages"]
    packed = [
        stage | {"icon": pet_card.icon(stage["name"]) or stage["icon"]} if "icon" in stage else stage
        for stage in core_stages
    ]
    (target / "py" / "data" / "pet-stages.json").write_text(
        json.dumps({"license": license_note, "stages": packed}, ensure_ascii=False, separators=(",", ":")),
        encoding="utf8",
    )


if __name__ == "__main__":
    build(sys.argv[1])
