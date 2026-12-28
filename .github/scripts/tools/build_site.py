"""Put the preview page together: site/ plus the compiled Rust WASM card engine and static data JSONs.

    python .github/scripts/tools/build_site.py _site && python -m http.server -d _site"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
ROOT = SCRIPTS.parents[1]
RUST_DIR = ROOT / "rust"
RUST_MANIFEST = RUST_DIR / "Cargo.toml"
WASM_OUT = RUST_DIR / "target" / "wasm32-unknown-unknown" / "wasm-release" / "rank_engine.wasm"

if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from pet import card as pet_card  # noqa: E402

# Static JSON configs shipped into _site/data/ (plus packed pet-stages.json with inlined icons).
DATA_FILES = (
    "data/streak-copy.json",
    "data/card-themes.json",
    "data/pet-countries.json",
)
SITE_FILES = (
    "index.html", "details.html", "style.css", "app.js", "wasm-engine.js", "brand.js", "i18n.js",
    "i18n-boot.js", "counter.js", "ignition.js", "leaderboard.js", "details.js", "sw.js", "translations.json",
)


def _wasm_stale():
    if os.environ.get("FORCE_WASM_BUILD") or not WASM_OUT.is_file():
        return True
    built_mtime = WASM_OUT.stat().st_mtime
    for meta in (RUST_MANIFEST, RUST_DIR / "Cargo.lock"):
        if meta.is_file() and meta.stat().st_mtime > built_mtime:
            return True
    return any(src.stat().st_mtime > built_mtime for src in (RUST_DIR / "src").rglob("*.rs"))


def ensure_wasm():
    """Compile `rust/Cargo.toml` to `wasm32-unknown-unknown` (`wasm-release`) when missing or stale."""
    if not _wasm_stale():
        return WASM_OUT
    cargo = shutil.which("cargo")
    if not cargo:
        raise RuntimeError("cargo not found on PATH; install Rust + wasm32-unknown-unknown target to build _site.")
    subprocess.run(
        [
            cargo, "build", "--profile", "wasm-release",
            "--target", "wasm32-unknown-unknown", "--lib",
            "--manifest-path", str(RUST_MANIFEST),
        ],
        cwd=str(ROOT),
        check=True,
    )
    return WASM_OUT


def build(target):
    target = Path(target)
    wasm_bin = ensure_wasm()
    legacy_py = target / "py"
    if legacy_py.exists():
        shutil.rmtree(legacy_py)
    for sub in ("wasm", "data", "leaderboard", "fonts"):
        (target / sub).mkdir(parents=True, exist_ok=True)
    for name in SITE_FILES:
        shutil.copy(ROOT / "site" / name, target / name)
    shutil.copy(ROOT / "site" / "leaderboard" / "index.html", target / "leaderboard" / "index.html")
    for font in (ROOT / "site" / "fonts").glob("*.woff2"):
        shutil.copy(font, target / "fonts" / font.name)
    shutil.copy(wasm_bin, target / "wasm" / "rank_engine.wasm")
    for rel in DATA_FILES:
        shutil.copy(SCRIPTS / rel, target / rel)
    # Inline all stage icons (devicons, brand/stack/game/AI SVGs, custom PNGs) into the browser copy of data/pet-stages.json.
    license_note = json.loads((SCRIPTS / "data" / "devicons.json").read_text(encoding="utf8"))["license"]
    core_stages = json.loads((SCRIPTS / "data" / "pet-stages.json").read_text(encoding="utf8"))["stages"]
    packed = [
        stage | {"icon": pet_card.icon(stage["name"]) or stage["icon"]} if "icon" in stage else stage
        for stage in core_stages
    ]
    (target / "data" / "pet-stages.json").write_text(
        json.dumps({"license": license_note, "stages": packed}, ensure_ascii=False, separators=(",", ":")),
        encoding="utf8",
    )


if __name__ == "__main__":
    build(sys.argv[1])
