"""Persistent NDJSON stdio bridge to the single compiled Rust `rank_engine` binary.

Both the GitHub Pages WASM app (`_site/wasm/rank_engine.wasm`) and GitHub Actions CI / Python
scripts invoke the exact same Rust engine (`rust/src/`) so infinite-number naming, rank math,
rank & pet SVG cards, pet economy rules, and preview payloads have a single source of truth.
"""

from __future__ import annotations

import atexit
import base64
import json
import os
import shutil
import subprocess
import threading
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = SCRIPTS_DIR / "data"
REPO_ROOT = SCRIPTS_DIR.parents[1]
RUST_DIR = REPO_ROOT / "rust"
RUST_MANIFEST = RUST_DIR / "Cargo.toml"
BIN_NAME = "wikiepeidia_rust_tests.exe" if os.name == "nt" else "wikiepeidia_rust_tests"
DEFAULT_BIN = RUST_DIR / "target" / "release" / BIN_NAME

_LOCK = threading.Lock()
_PROC: subprocess.Popen[str] | None = None
_BUNDLE_CACHE: str | None = None
_PACKED_STAGES_CACHE: dict | None = None


def _resolve_icon_uri(raw: str, devicons: dict[str, str]) -> str:
    """Resolve a stage icon spec (`devicon:...`, `images/...`, `rank:...`, or `data:...`)."""
    if not raw or raw.startswith(("data:", "rank:")):
        return raw
    if raw.startswith("devicon:"):
        svg = devicons.get(raw.split(":", 1)[1], "")
        if svg:
            return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf8")).decode("ascii")
        return raw
    path = REPO_ROOT / "images" / raw
    if path.is_file():
        mime = "image/svg+xml" if path.suffix.lower() == ".svg" else "image/png"
        return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")
    return raw


def pack_pet_stages() -> dict:
    """Return `pet-stages.json` payload with all devicon/local SVG/PNG icons inlined as data URIs."""
    global _PACKED_STAGES_CACHE
    if _PACKED_STAGES_CACHE is not None:
        return _PACKED_STAGES_CACHE
    dev_raw = json.loads((DATA_DIR / "devicons.json").read_text(encoding="utf8"))
    core_stages = json.loads((DATA_DIR / "pet-stages.json").read_text(encoding="utf8"))["stages"]
    packed = [
        (stage | {"icon": _resolve_icon_uri(stage["icon"], dev_raw)}) if "icon" in stage else stage
        for stage in core_stages
    ]
    _PACKED_STAGES_CACHE = {"license": dev_raw.get("license", ""), "stages": packed}
    return _PACKED_STAGES_CACHE


def build_bundle_json() -> str:
    """Build the 4-JSON config bundle shared by both WASM `wasm_init` and native `--serve`."""
    global _BUNDLE_CACHE
    if _BUNDLE_CACHE is not None:
        return _BUNDLE_CACHE
    bundle = {
        "card_themes": json.loads((DATA_DIR / "card-themes.json").read_text(encoding="utf8")),
        "streak_copy": json.loads((DATA_DIR / "streak-copy.json").read_text(encoding="utf8")),
        "pet_stages": pack_pet_stages(),
        "pet_countries": json.loads((DATA_DIR / "pet-countries.json").read_text(encoding="utf8")),
    }
    _BUNDLE_CACHE = json.dumps(bundle, ensure_ascii=False, separators=(",", ":"))
    return _BUNDLE_CACHE


def _binary_stale(bin_path: Path) -> bool:
    if os.environ.get("FORCE_RUST_BUILD") or not bin_path.is_file():
        return True
    if os.environ.get("WIKIEPEIDIA_RUST_BIN"):
        return False
    built_mtime = bin_path.stat().st_mtime
    for meta in (RUST_MANIFEST, RUST_DIR / "Cargo.lock"):
        if meta.is_file() and meta.stat().st_mtime > built_mtime:
            return True
    return any(src.stat().st_mtime > built_mtime for src in (RUST_DIR / "src").rglob("*.rs"))


def ensure_binary() -> Path:
    """Return path to the native `rank_engine` binary, building it once when missing or stale."""
    override = os.environ.get("WIKIEPEIDIA_RUST_BIN")
    bin_path = Path(override) if override else DEFAULT_BIN
    if not _binary_stale(bin_path):
        return bin_path
    cargo = shutil.which("cargo")
    if not cargo:
        raise RuntimeError(f"Rust binary missing at {bin_path} and cargo is not on PATH.")
    subprocess.run(
        [cargo, "build", "--release", "--manifest-path", str(RUST_MANIFEST), "--bin", "wikiepeidia_rust_tests"],
        cwd=str(REPO_ROOT),
        check=True,
    )
    return bin_path


def _shutdown() -> None:
    global _PROC
    proc = _PROC
    _PROC = None
    if proc is not None and proc.poll() is None:
        try:
            if proc.stdin:
                proc.stdin.close()
            proc.wait(timeout=3)
        except Exception:
            proc.kill()


atexit.register(_shutdown)


def _send_locked(payload: dict) -> dict:
    global _PROC
    if _PROC is None or _PROC.poll() is not None:
        bin_path = ensure_binary()
        _PROC = subprocess.Popen(
            [str(bin_path), "--serve"],
            cwd=str(REPO_ROOT),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf8",
            bufsize=1,
        )
        init_line = json.dumps({"op": "init", "bundle": build_bundle_json()}, ensure_ascii=False, separators=(",", ":"))
        assert _PROC.stdin and _PROC.stdout
        _PROC.stdin.write(init_line + "\n")
        _PROC.stdin.flush()
        raw_init = _PROC.stdout.readline()
        if not raw_init:
            _shutdown()
            raise RuntimeError("Rust rank_engine --serve exited during init")
        init_resp = json.loads(raw_init)
        if not init_resp.get("ok"):
            _shutdown()
            raise RuntimeError(f"Rust rank_engine init failed: {init_resp.get('err')}")

    assert _PROC.stdin and _PROC.stdout
    _PROC.stdin.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n")
    _PROC.stdin.flush()
    raw = _PROC.stdout.readline()
    if not raw:
        _shutdown()
        raise RuntimeError(f"Rust rank_engine --serve closed unexpectedly on op={payload.get('op')!r}")
    resp = json.loads(raw)
    if not resp.get("ok"):
        raise RuntimeError(f"Rust rank_engine op={payload.get('op')!r} failed: {resp.get('err')}")
    return resp


def call_raw(op: str, **kwargs) -> dict:
    """Invoke a Rust engine RPC operation and return the full response dict."""
    with _LOCK:
        return _send_locked({"op": op, **kwargs})


def call(op: str, **kwargs):
    """Invoke a Rust engine RPC operation and return `resp['v']`."""
    return call_raw(op, **kwargs)["v"]
