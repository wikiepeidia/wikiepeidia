---
id: rust-wasm-engine
name: Rust & WASM Engine Review Rules
paths:
  - "rust/**"
  - "tests/rust/**"
---

`rust/` (`rank_engine`) is the **single-source, zero-dependency** Rust engine powering BOTH the browser WASM bundle (`_site/wasm/rank_engine.wasm`) and GitHub Actions CI via native `--serve` NDJSON RPC (`.github/scripts/metrics/_rust.py`).

Check every Rust change for:

1. **Unsafe & FFI soundness (`wasm_abi.rs`):**
   - `unsafe` is strictly confined to `rust/src/wasm_abi.rs` (all other modules enforce `unsafe_code = "deny"`).
   - Every `unsafe` block must have a `// SAFETY:` justification, null/empty/UTF-8 bounds checks, and exact `Layout` parity between `wasm_alloc` and `wasm_dealloc`.
2. **Zero reachable panics or hangs on untrusted input:**
   - Reject `.unwrap()`, `.expect()`, unchecked slice/UTF-8 byte indexing (`s[a..b]` without ASCII/char-boundary proof), or integer/float edge cases (`NaN`, `Infinity`, subnormal `f64`, `i128` overflow) on any path reachable from JSON, RPC, or WASM inputs.
3. **Math, trait contracts, and persistence invariants:**
   - Hand-written `Ord`, `PartialOrd`, `PartialEq`, `Eq`, and `Hash` (`SciNum`, `BigUint`, `PetNum`) must strictly agree and remain transitive across the `10^1000` (`COMPACT_EXP`) boundary.
   - `rank_score_f64` must preserve exact IEEE-754 grouping of exponential vs social (`stars + followers`) terms at inclusive grade cutoffs (e.g., `[1000, 50, 0, 2, 550, 50]` = exact `37.5%`, `A-`).
   - Damped feed precision (`xp_approx`) must stay consistent across preview, serialization, and scheduled rerenders.
4. **SVG safety & WASM bundle discipline:**
   - All dynamic strings (logins, treats, moods, dates, notes) interpolated into `rank_card.rs` / `pet_card.rs` must pass through `escape_xml` and produce well-formed XML.
   - Keep zero external crate dependencies; keep CLI/RPC/sim code behind `#[cfg(not(target_arch = "wasm32"))]` so `_site/wasm/rank_engine.wasm` stays lean.
   - Library errors (`DataError`, `PreviewError`, `JsonError`, `ParseSciNumError`) must implement `std::error::Error + Display` rather than raw `String`.
