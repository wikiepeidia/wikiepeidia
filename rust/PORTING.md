# Rust Porting Notes (`rust/` — `rank_engine`)

Zero-dependency Rust crate serving TWO roles from one codebase:

1. **Browser WASM card engine (`wasm32-unknown-unknown`, `cdylib` -> `_site/wasm/rank_engine.wasm`):**
   Replaces the 12.26 MB Pyodide CDN download in `site/` with a ~146 KB gzipped (`~402 KB` raw)
   self-hosted WebAssembly module, loaded via native `WebAssembly.instantiateStreaming` in
   `site/wasm-engine.js`, offline-cached by `site/sw.js`, with zero external CDN scripts in CSP.
2. **Native unit, differential-parity & multithreaded stress engine (`rlib` + `wikiepeidia_rust_tests`):**
   Runs 20 Rust unit tests (`tests/rust/unit/`) + 18 multithreaded stress suites (`tests/rust/stress/`:
   all 11 GitHub badges combinatorial/duplicate/overflow sweeps, live `@wikiepeidia` 369-digit replay + 10K visitor storm,
   6 × 100-year sims, 20-archetype 100-year curve matrix, 1M + 5M Monte Carlo trials, 100K Tier 2+
   naming & rank sweeps, 50K BigUint/JSON/infinite-number ceiling fuzz, 3,000+ SVG XML/XSS fuzz) across all CPU cores in
   ~0.4 s via `cargo test --release`.

## API Mapping

| Python module & symbol | Rust module & symbol |
|---|---|
| `metrics/infinite_number.py` (`get_tier1_root`, `get_tier1_name`, `get_tier_multiplier`, `get_full_name_from_exponent`, `format_readable`, `format_readable_sci`) | `infinite_number` (`tier1_root`, `tier1_name`, `tier_multiplier`, `full_name_from_exponent`, `format_readable_i128`, `format_readable_sci`, `format_readable_dec_str`, `format_petnum`, `floor_xp`, `ladders`, `giants`) |
| `metrics/core.py` (`rank_score`, `readme_rank`, `rank_needs`, `rank_mix`, `side_quest`, `rank_worth`, `shown_top`, `conquered`, `contribution_metrics`) | `rank` (`rank_score`, `rank_score_f64`, `readme_rank`, `rank_needs`, `rank_mix`, `side_quest`, `rank_worth`, `shown_top`, `conquered`, `contribution_metrics`, `contribution_metrics_dated`, `fit_width`, `escape_xml`) |
| `metrics/rank_card.py` (`render_rank_streak`, Esports Rank Crest, grade dial, Conqueror `S★` summit card, 30-day streak heatmap) | `rank_card` (`render_rank_streak`) |
| `pet/bignum.py` (`SciNum`, `COMPACT_EXP`, `from_log10`, `isqrt`, `log10`) | `bignum` (`SciNum`, `PetNum` hybrid `Exact(u128)` + `Sci(SciNum)`, `COMPACT_EXP`, `from_log10`, `isqrt`, `log10`) |
| `pet/stages.py` (`level`, `stage_cycle`, `stage_progress`, `cycle_of`, `cycle_badge`, `hunger`) | `pet` (`level`, `level_u128`, `level_pet`, `stage_cycle`, `stage_cycle_exact`, `stage_progress`, `cycle_of`, `cycle_badge`, `hunger`) |
| `pet/rules.py` (`rank_multiplier`, `stats_multiplier`, `multiplier`, `badges_bonus_num`, `lines_bonus_num`, `level_bonus`, `bonus_text`, `decay_multiplier_pair`, `decay_text`, `contrib_boost_bonus`, `record_activity`, `damp_gain`, `gain`, `pure_gain`, `total_multiplier_text`, `roll`, `roll_crit`) | `pet` (`rank_multiplier`, `rank_multiplier_sci`, `stats_multiplier`, `multiplier`, `multiplier_sci`, `badges_bonus_num`, `lines_bonus_num`, `level_bonus_pet`, `bonus_text`, `decay_multiplier_pair`, `decay_text`, `contrib_boost_bonus`, `DecayState::record_activity`, `compute_gain`, `gain_exact_or_damped`, `pure_gain`, `pure_gain_pet`, `total_multiplier_text`, `roll`, `roll_crit`, `roll_action_crit`) |
| `pet/card.py` (`render`, portrait/icons, cycle pill, XP bar + WCAG contrast, 2×2 Bento grid, decay/lines strips, 2-page visitor board + Ultra Lucky) | `pet_card` (`render`) |
| `site/preview.py` (`preview`, `ladders`, `giants`, `_floor_xp`) | `preview` (`preview_json`), `wasm_abi` (`wasm_alloc`, `wasm_dealloc`, `wasm_init`, `wasm_preview`, `wasm_result_len`) |
| JSON & date stdlib (`json`, `datetime.date`, `.github/scripts/data/*.json`) | `json` (RFC 8259 parser preserving arbitrary-length integer strings), `date` (`CivilDate` Hinnant calendar math), `data` (`EngineData::from_bundle_json`) |

## Test Mapping

| Python reference / parity test | Rust unit, WASM parity & stress test |
|---|---|
| `site/preview.py` (reference oracle) | `tests/unit/test_site_unit.py::test_wasm_engine_matches_python_preview_parity` (runs compiled `rank_engine.wasm` in Node.js across 10 scenarios, checking exact field & rank-card SVG parity) |
| `tests/stress/test_stress_cross.py::TestRustParityAndPythonNumberTypes` | `rust/src/main.rs --parity` (live Python ↔ Rust math/naming/economy parity) |
| `test_stress_pet.py`, `test_stress_metrics.py`, `test_stress_cross.py` | `tests/rust/stress/` (`progression.rs`, `math_naming.rs`, `cards_pipeline.rs`, `badges_and_real_replay.rs` — all 11 GitHub badges combinatorial/duplicate/overflow sweeps, live `@wikiepeidia` replay + 10K visitor storm, 6 × 100-year sims, 20-archetype matrix, 1M + 5M Monte Carlo, 100K Tier 2+ Roblox naming, 3,012 boundary + `2^53-1`/`i128::MAX` ceiling sweeps, 100K rank/multiplier monotonicity, 10K `rank_needs`/`side_quest`, 50K BigUint/JSON/decay fuzz, 3,000+ SVG & 400 E2E preview fuzz) |

## Safety & Deliberate Differences

- **Zero external crates & `#![deny(unsafe_code)]`:** Only `rust/src/wasm_abi.rs` (compiled exclusively on `target_arch = "wasm32"`) opts out with `#[allow(unsafe_code)]` and `// SAFETY:` invariants on the 5 C-ABI memory/slice exports.
- **Overflow-safe Conqueror `S★` math:** `rank_multiplier_sci` / `multiplier_sci` / `pure_gain_pet` compute in `SciNum` so `score = 0.0` (`(100 / 1e-300)^8 = 1e2416`) matches Python `Decimal` without overflowing `f64`.
- **Hybrid `PetNum`:** `Exact(u128)` keeps early/mid-game levels (`< 10^12`) and XP (`< 10^38`) bit-exact while `Sci(SciNum)` scales cleanly past trillion-digit exponents in O(1) memory.
- **Roblox / idle-game naming (`chuchoagaran.github.io`):** Strictly keeps `Sexdecillion`, `Novemdecillion`, `Tresvigintillion`, `Trescentillion` (`10^312`), `Trecentillion` (`10^903`), and Tier 2+ SI prefixes (`Millillion`–`Femtillion`) — never Conway–Wechsler liaisons or `-nilli-` chaining.

## Verification

```bash
cargo fmt --manifest-path rust/Cargo.toml -- --check
cargo clippy --manifest-path rust/Cargo.toml --all-targets -- -D warnings
cargo clippy --manifest-path rust/Cargo.toml --target wasm32-unknown-unknown --lib -- -D warnings
cargo build --profile wasm-release --target wasm32-unknown-unknown --lib --manifest-path rust/Cargo.toml
cargo test --release --manifest-path rust/Cargo.toml
python tests/fast.py --all
```
