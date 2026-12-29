//! Rust unit test suite for `rank_engine`, mirroring `tests/unit/` for Python.

mod common;

#[path = "unit/bignum.rs"]
mod bignum;
#[path = "unit/date_json.rs"]
mod date_json;
#[path = "unit/infinite_number.rs"]
mod infinite_number;
#[path = "unit/pet_sim.rs"]
mod pet_sim;
#[path = "unit/rank.rs"]
mod rank;
