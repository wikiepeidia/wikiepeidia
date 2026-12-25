"""Put the preview page together: site/ plus the card scripts it runs in the browser.

    python .github/scripts/build_site.py _site && python -m http.server -d _site"""

import json
import shutil
import sys
from pathlib import Path

import pet

ROOT = Path(__file__).resolve().parents[2]
MODULES = ("infinite_number", "profile_activity", "rank_card", "pet", "pet_card")  # app.js loads the same list


def build(target):
    target = Path(target)
    (target / "py").mkdir(parents=True, exist_ok=True)
    (target / "leaderboard").mkdir(parents=True, exist_ok=True)
    (target / "fonts").mkdir(parents=True, exist_ok=True)
    for name in ("index.html", "details.html", "style.css", "app.js", "brand.js", "i18n.js", "i18n-boot.js", "counter.js", "ignition.js", "leaderboard.js", "details.js", "sw.js", "translations.json"):
        shutil.copy(ROOT / "site" / name, target / name)
    shutil.copy(ROOT / "site" / "leaderboard" / "index.html", target / "leaderboard" / "index.html")
    for font in (ROOT / "site" / "fonts").glob("*.woff2"):
        shutil.copy(font, target / "fonts" / font.name)
    for path in (*(ROOT / ".github" / "scripts" / f"{name}.py" for name in MODULES),
                 ROOT / ".github" / "scripts" / "streak-copy.json", ROOT / "site" / "preview.py"):
        shutil.copy(path, target / "py" / path.name)
    license = json.loads((ROOT / ".github" / "scripts" / "devicons.json").read_text(encoding="utf8"))["license"]
    stages = [stage | {"icon": pet.icon(stage["name"]) or stage["icon"]} if "icon" in stage else stage for stage in pet._STAGES]
    (target / "py" / "pet-stages.json").write_text(json.dumps({"license": license, "stages": stages}), encoding="utf8")


if __name__ == "__main__":
    build(sys.argv[1])
