# Pull Request Review Guidelines

This file governs **Devin Review** (primary automated PR reviewer on every open/push) and is also referenced by **CodeRabbit** (`code_guidelines`) when summoned manually.

## Review Discipline

- Report **reproducible bugs, security/privacy leaks, soundness holes, or real user/owner regressions** with a concrete triggering input or call path. Put all findings into one consolidated review.
- Verify surrounding code and downstream callers before flagging an issue so already-handled cases are not reported.
- Do **not** report pure style, wording nits, speculative concerns without a failing scenario, or missing `chuchoagaran` `Co-authored-by` trailers unless a commit actually modifies infinite-number code (`rust/src/infinite_number.rs`, `.github/scripts/metrics/infinite_number.py`, `tests/unit/test_infinite_number.py`, `tests/rust/unit/infinite_number.rs`, or infinite-number formatting in `core.py`).

## High-Scrutiny Areas

### 1. Single-Source Rust & WASM Engine (`rust/`)
- **`rust/src/wasm_abi.rs` (only `unsafe` module):** Audit pointer nullability, slice bounds, UTF-8 validation, OOM handling, and exact `Layout` parity between `wasm_alloc` and `wasm_dealloc`. No `unsafe` is permitted outside `wasm_abi.rs`.
- **Hostile-input panic/DoS resistance:** Any path reachable from browser JSON (`preview.rs`), NDJSON RPC (`rpc.rs`), or `pet.json` hydration must never panic or hang on malformed JSON, non-ASCII UTF-8 slices, `NaN`/`Infinity`/subnormal `f64`, or huge exponents.
- **Exact math & trait contracts (`bignum.rs`, `rank.rs`, `pet.rs`, `infinite_number.rs`):**
  - `PartialEq`, `Eq`, `PartialOrd`, `Ord`, and `Hash` on `SciNum`, `BigUint`, and `PetNum` must remain strictly consistent and transitive across the `10^1000` compact cutoff.
  - `rank_score_f64` must preserve exact IEEE-754 grouping of exponential vs social (`stars + followers`) terms at inclusive grade boundaries (e.g., `[1000, 50, 0, 2, 550, 50]` = exact `37.5%`, `A-`).
  - Approximate damped-feed state (`xp_approx`) must persist consistently across `serialize_state` → `hydrate_state` → Rust `hydrate_pet_state` so scheduled rerenders never change level progress for the same saved XP.
- **SVG XML & XSS safety (`rank_card.rs`, `pet_card.rs`):** All untrusted strings (usernames, treats, moods, notes) must be XML-escaped and produce valid XML in both Light and Dark mode.

### 2. CI Workflows, Python Bridges & Neon Postgres (`.github/`)
- **Workflow injection & secrets:** Never interpolate `${{ github.event.* }}` directly into `run:` shell scripts; require least-privilege `permissions:` and verify `push.paths` includes every imported local script and `rust/**`.
- **Privacy & SQL safety:** Never leak private repository names, private counts, or secrets (`METRICS_TOKEN`, `WAKATIME_OAUTH_TOKEN`, `DATABASE_URL`) into public SVGs, JSON outputs, or CI logs. Check parameterized/escaped Neon HTTP SQL in `pet/archive.py` and `metrics/wakatime_archive.py`.
- **`_site/` isolation (`tools/build_site.py`):** Zero `.py` files, CI scanners, or `quote-config.json` may be bundled into `_site/`.

### 3. Browser Frontend & i18n (`site/`)
- Flag DOM XSS (`innerHTML` with untrusted data), broken WASM init/fallback paths, Service Worker stale-cache traps, and missing keys or mismatched `{placeholders}` in `site/translations.json` (all 5 locales).
- Preserve shared image URLs referenced by companion repo `wikiepeidia/wikiepeidia.github.io` unless coordinated.

## Safely Ignore (Do Not Flag)

- **Intentional Roblox / idle-game number naming (`chuchoagaran`):** `Sexdecillion`, `Novemdecillion`, `Sexvigintillion`, `Septenvigintillion`, `Novemtrigintillion`, `Tresvigintillion`, `Trescentillion` ($10^{312}$), `Trecentillion` ($10^{903}$), and Bowers–Munafo `Millillion`–`Femtillion` are intentional — never suggest Conway–Wechsler liaisons (`Sedecillion`, `Novendecillion`, `Millinillion`).
- **Intentional joke/easter-egg files:** `LICENSE`, `docs/{ACCESSIBILITY,CODE_OF_CONDUCT,CONTRIBUTING,SECURITY,SUPPORT,TODO,HANDOVER}.md`, `.devin/NOTICE.MD`, `.github/ISSUE_TEMPLATE/**`, `images/TODO/**`, `README.md` joke Games entries, and handmade meme pet stages.
- **Vendored/generated static assets:** `rust/Cargo.lock`, `.github/scripts/data/devicons.json`, `images/TODO/**`, binary image pixel diffs (`images/**/*.{png,jpg,jpeg,webp}`), and `pr-previews/**` (do **not** ignore deletions or renames of shared `images/*.svg` assets referenced by `README.md` or `wikiepeidia/wikiepeidia.github.io`).
