"""Persistent NDJSON stdio bridge to the single compiled Rust `rank_engine` binary.

Both the GitHub Pages WASM app (`_site/wasm/rank_engine.wasm`) and GitHub Actions CI / Python
scripts invoke the exact same Rust engine (`rust/src/`) so infinite-number naming, rank math,
rank & pet SVG cards, pet economy rules, and preview payloads have a single source of truth.
"""

from __future__ import annotations

import atexit
import base64
import http.client
import json
import os
import shutil
import subprocess
import threading
import urllib.error
import urllib.request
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
_PACKED_STAGES_CACHE: dict[bool, dict] = {}
_REMOTE_ICON_HOSTS = ("https://avatars.githubusercontent.com/", "https://github.com/")
_REMOTE_ICON_MAX_BYTES = 256 * 1024
_REMOTE_ICON_TIMEOUT = 4
_REMOTE_ICON_CACHE: dict[str, str] = {}


def _sniff_image_mime(data: bytes) -> str | None:
    """Detect safe raster image MIME type from magic bytes (rejects HTML/SVG/non-image payloads)."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    return None


def _fetch_remote_icon(url: str) -> str | None:
    """Fetch an allowlisted GitHub avatar URL as a `data:` URI, or return None to trigger emoji fallback."""
    if not url.startswith(_REMOTE_ICON_HOSTS):
        return None
    cached = _REMOTE_ICON_CACHE.get(url)
    if cached:
        return cached
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "wikiepeidia-pet-card/1.0"})
        with urllib.request.urlopen(req, timeout=_REMOTE_ICON_TIMEOUT) as resp:
            final_url = resp.geturl() or ""
            if not final_url.startswith(_REMOTE_ICON_HOSTS):
                print(f"::warning::Blocked redirected stage icon URL: {final_url}")
                return None
            headers = getattr(resp, "headers", None)
            content_len_hdr = headers.get("Content-Length") if headers is not None else None
            expected_len: int | None = None
            if content_len_hdr is not None and content_len_hdr.strip():
                expected_len = int(content_len_hdr.strip())
                if expected_len < 0 or expected_len > _REMOTE_ICON_MAX_BYTES:
                    print(f"::warning::Stage icon Content-Length invalid or exceeded {_REMOTE_ICON_MAX_BYTES} bytes: {url}")
                    return None
            raw = resp.read(_REMOTE_ICON_MAX_BYTES + 1)
        if len(raw) > _REMOTE_ICON_MAX_BYTES:
            print(f"::warning::Stage icon exceeded {_REMOTE_ICON_MAX_BYTES} bytes: {url}")
            return None
        if expected_len is not None and len(raw) != expected_len:
            print(f"::warning::Stage icon response truncated ({len(raw)}/{expected_len} bytes): {url}")
            return None
        mime = _sniff_image_mime(raw)
        if not mime:
            print(f"::warning::Stage icon was not a recognized raster image: {url}")
            return None
        uri = f"data:{mime};base64," + base64.b64encode(raw).decode("ascii")
        _REMOTE_ICON_CACHE[url] = uri
        return uri
    except (OSError, ValueError, urllib.error.URLError, http.client.HTTPException) as err:
        print(f"::warning::Could not fetch remote stage icon {url}; falling back to emoji ({err})")
        return None


def _fetch_remote_enabled() -> bool:
    return os.environ.get("WIKIEPEIDIA_FETCH_REMOTE_ICONS", "").strip().lower() in ("1", "true", "yes")


def _resolve_icon_uri(raw: str, devicons: dict[str, str], fetch_remote: bool = False) -> str:
    """Resolve a stage icon spec (`devicon:...`, `images/...`, `rank:...`, `data:...`, or GitHub avatar URL)."""
    if not raw or raw.startswith(("data:", "rank:")):
        return raw
    if raw.startswith(("http://", "https://")):
        if fetch_remote and raw.startswith(_REMOTE_ICON_HOSTS):
            return _fetch_remote_icon(raw) or raw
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


def pack_pet_stages(fetch_remote: bool | None = None) -> dict:
    """Return `pet-stages.json` payload with devicon/local/optional-remote icons inlined as data URIs."""
    use_remote = _fetch_remote_enabled() if fetch_remote is None else bool(fetch_remote)
    cached = _PACKED_STAGES_CACHE.get(use_remote)
    if cached is not None:
        return cached
    dev_raw = json.loads((DATA_DIR / "devicons.json").read_text(encoding="utf8"))
    core_stages = json.loads((DATA_DIR / "pet-stages.json").read_text(encoding="utf8"))["stages"]
    packed = [
        (stage | {"icon": _resolve_icon_uri(stage["icon"], dev_raw, fetch_remote=use_remote)}) if "icon" in stage else stage
        for stage in core_stages
    ]
    result = {"license": dev_raw.get("license", ""), "stages": packed}
    _PACKED_STAGES_CACHE[use_remote] = result
    return result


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
