# Real-life testing

Real GitHub answers, recorded once, so [`tests/test_real_life.py`](../test_real_life.py) can replay the pet on them offline.

| File | What it is |
|---|---|
| `owner-anser.json` | The owner's code-lines scan of [ANSER-Logistics/ANSER-logistics-body](https://github.com/ANSER-Logistics/ANSER-logistics-body): all 44 branches' history as GraphQL returned it, plus the REST API's list of the owner's master commits and the stats of the 23 commits from the Dec 20 burst, to check the scan a second way |
| `visitors.json` | Stats and code answers for hinatanguyen, chuchoagaran, wikiepeidia, sindresorhus and gaearon, and the owner's reviews since the pet's last check |
| `issues.json` | The repo's real pet issues (#6, #14, #41, with the pet's replies), and visits from the same people during the burst (numbers from 9001) |
| `pet-before-burst.json` | The live pet at 09:42 UTC on Dec 20, just before the burst (pet-output `000a2d1`) |

Only public data is kept: the owner's repository list is cut to the public ANSER repo, private PRs are left out, and people are kept by login only.

To record again (logged in to `gh` as the owner): `python tests/stress/real_life_testing/record.py`. The numbers in the test that come from GitHub (95 master commits, 33 merges, 23 burst commits) may need updating after that.

## Rust WASM Engine, Parity & 100-Year Stress Suite (`rust/`)

The zero-dependency Rust crate [`rust/`](../../../rust/Cargo.toml) compiles both the browser WASM card engine (`wasm32-unknown-unknown` -> `_site/wasm/rank_engine.wasm`) and the multithreaded unit/stress suite (pure `std` + `std::thread::scope`, integrated directly into `tests/fast.py` and CI):

```bash
python tests/fast.py --only rust                                                        # Rust unit + multithreaded stress tests
cargo run --release --manifest-path rust/Cargo.toml --bin wikiepeidia_rust_tests        # 6 x 100-year sims + 1M Monte Carlo table
cargo run --release --manifest-path rust/Cargo.toml --bin wikiepeidia_rust_tests -- --parity
```

See [`rust/PORTING.md`](../../../rust/PORTING.md) for the Python↔Rust/WASM API and test mapping.
