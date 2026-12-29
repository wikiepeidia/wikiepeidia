//! Multithreaded integration & property stress suite for `rank_engine`.
//!
//! Replaces the slowest pure-compute Python brute-force loops with 10x-100x deeper coverage
//! running across every CPU core in milliseconds via `cargo test --release`.

mod common;

#[path = "stress/badges_and_real_replay.rs"]
mod badges_and_real_replay;
#[path = "stress/cards_pipeline.rs"]
mod cards_pipeline;
#[path = "stress/math_naming.rs"]
mod math_naming;
#[path = "stress/progression.rs"]
mod progression;
