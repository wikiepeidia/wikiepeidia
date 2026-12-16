"""Put the preview page together: site/ plus the card scripts it runs in the browser.

    python .github/scripts/build_site.py _site && python -m http.server -d _site"""

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODULES = ("infinite_number", "wakatime_archive", "profile_activity", "pet")  # app.js loads the same list


def build(target):
    target = Path(target)
    (target / "py").mkdir(parents=True, exist_ok=True)
    for name in ("index.html", "details.html", "style.css", "app.js", "i18n.js", "counter.js", "ignition.js", "details.js", "sw.js", "translations.json"):
        shutil.copy(ROOT / "site" / name, target / name)
    for path in (*(ROOT / ".github" / "scripts" / f"{name}.py" for name in MODULES), ROOT / "site" / "preview.py"):
        shutil.copy(path, target / "py" / path.name)


if __name__ == "__main__":
    build(sys.argv[1])
