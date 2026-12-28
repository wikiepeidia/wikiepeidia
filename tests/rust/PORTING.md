# Rust Porting Notes (`tests/rust/`)

Zero-dependency Rust unit, differential-parity, and multithreaded stress crate mirroring the
pure-math modules in `.github/scripts/metrics/` and `.github/scripts/pet/`.

## API Mapping

| Python module & symbol | Rust module & symbol |
|---|---|
| `metrics/infinite_number.py` (`get_tier1_root`, `get_tier1_name`, `get_tier_multiplier`, `get_full_name_from_exponent`, `format_readable`, `format_readable_sci`) | `infinite_number` (`tier1_root`, `tier1_name`, `tier_multiplier`, `full_name_from_exponent`, `format_readable_i128`, `format_readable_sci`, `format_readable_dec_str`) |
| `metrics/core.py` (`rank_score`, `readme_rank`, `rank_needs`, `shown_top`, `contribution_metrics`) | `rank` (`rank_score`, `rank_score_f64`, `readme_rank`, `rank_needs`, `shown_top`, `contribution_metrics`) |
| `pet/bignum.py` (`SciNum`, `COMPACT_EXP`, `from_log10`, `isqrt`, `log10`) | `bignum` (`SciNum`, `COMPACT_EXP`, `from_log10`, `isqrt`, `log10`, `FromStr`, `Display`) |
| `pet/stages.py` (`level`, `stage_cycle`, `cycle_of`, `cycle_badge`) | `pet` (`level`, `level_u128`, `stage_cycle`, `cycle_of`, `cycle_badge`) |
| `pet/rules.py` (`rank_multiplier`, `stats_multiplier`, `multiplier`, `badges_bonus_num`, `lines_bonus_num`, `level_bonus`, `decay_multiplier_pair`, `contrib_boost_bonus`, `record_activity`, `damp_gain`, `gain`, `pure_gain`, `roll`, `roll_crit`) | `pet` (`rank_multiplier`, `stats_multiplier`, `multiplier`, `badges_bonus_num`, `lines_bonus_num`, `level_bonus_u128`, `decay_multiplier_pair`, `contrib_boost_bonus`, `DecayState::record_activity`, `compute_gain`, `pure_gain`, `roll`, `roll_crit`, `roll_action_crit`) |

## Test Mapping

| Superseded / trimmed Python stress test | Rust unit & stress test |
|---|---|
| `test_stress_pet.py::test_stress_multithreaded_10_year_real_accounts_and_trillion_digit_json_safety` (23s in Python) | `tests/stress_suite.rs::stress_10y_and_100y_real_account_progression_and_json_safety` (6 × 100-year sims in ~15 ms) |
| `test_stress_cross.py::TestInfiniteNumberStress` (6s in Python) | `infinite_number::tests::*` + `stress_suite.rs::stress_infinite_number_tier1_unique_100k_tier2_roblox_spelling_no_conway` + `stress_infinite_number_monotonic_and_accurate_across_3012_boundaries` |
| `test_stress_metrics.py::TestRankStress` & `test_stress_cross.py::test_stress_one_more_of_any_stat...` | `rank::tests::*` + `stress_suite.rs::stress_100k_rank_score_grade_and_multiplier_monotonicity` + `stress_10k_rank_needs_exact_minimum_across_profiles_and_targets` |
| `test_stress_pet.py::TestProperties` & `TestPetDecayStress` brute loops | `pet::tests::*` + `stress_suite.rs::stress_parallel_one_million_monte_carlo_crits_and_scinum_monotonicity` + `stress_50k_multi_year_pet_decay_streak_surge_cycles_and_levels` |
| Live Python ↔ Rust parity check | `tests/stress/test_stress_cross.py::TestRustParity::test_rust_engine_matches_python_production_modules` (invokes `--parity`) |

## Deliberate Differences

- **Strong types instead of untyped dicts/ints:** `RankCounts`, `RankStat`, `Grade`, `HeatType`, `EventKind`, and `DecayState` replace raw positional lists, string flags, and bool toggles. Negative rank counts are unrepresentable in `RankCounts` (`u128`), while `rank_score_f64` clamps negative/non-finite inputs to `0.0` just like Python.
- **Bounded-memory `SciNum`:** `SciNum` uses IEEE-754 `f64` mantissa + `i128` exponent (~15 significant digits) rather than Python's 30-digit `Decimal`, which keeps 100-year simulations and 1M Monte Carlo sweeps in <20 ms with zero heap allocation. Exact half-up decimal rounding in `infinite_number::format_readable_digits` operates directly on decimal digit slices to match Python `Decimal` `ROUND_HALF_UP` bit-for-bit.
- **PRNG:** Uses deterministic SplitMix64 (`pet::Rng`) instead of Python's Mersenne Twister (`random.Random`). All invariant assertions test statistical/monotonic/economic bounds rather than PRNG bit sequences.
- **Browser-safe & CI Python modules stay Python:** `.github/scripts/{metrics,pet}/` run directly inside Pyodide in the visitor's browser (`site/app.js`) and in zero-compile GitHub Actions cron jobs, so Python remains the source of truth and Rust cross-checks it via `--parity`.

## Preserved Quirks

- **Roblox / idle-game naming (`chuchoagaran.github.io`):** Strictly keeps `Sexdecillion`, `Novemdecillion`, `Tresvigintillion`, `Trescentillion` (`10^312`), `Trecentillion` (`10^903`), and Tier 2+ SI prefixes (`Millillion`–`Femtillion`) — never textbook Conway–Wechsler liaisons or `-nilli-` chaining.
- **Exact `include_all_commits` commit median (`1000`) & floor `ACTIVITY_XP` (`[1, 5, 3, 3, 10, 20]`):** Fixed two subtle divergences from the earlier prototype in `rust_stress/src/main.rs` (which had used median `250` and float midpoints).
- **Quiet-today streak rule:** `contribution_metrics` keeps `current` alive when today has 0 contributions as long as yesterday was active, matching `metrics/core.py`.

## Verification

```bash
cargo fmt --manifest-path tests/rust/Cargo.toml --check
cargo clippy --manifest-path tests/rust/Cargo.toml --all-targets -- -D warnings
cargo test --release --manifest-path tests/rust/Cargo.toml
cargo run --release --manifest-path tests/rust/Cargo.toml
python tests/fast.py --all
```
