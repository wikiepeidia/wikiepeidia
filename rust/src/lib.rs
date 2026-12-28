//! Zero-dependency Rust rank & virtual pet card engine + multithreaded stress suite for `wikiepeidia`.
//!
//! Compiles to both:
//! - `wasm32-unknown-unknown` (`cdylib` -> `_site/wasm/rank_engine.wasm`) powering instant offline
//!   browser card previews in `site/wasm-engine.js` with zero CDN download.
//! - Native host target (`rlib` + `wikiepeidia_rust_tests` binary) powering unit, Python↔WASM
//!   parity, and multithreaded 100-year / 1M Monte Carlo stress suites.

pub mod bignum;
pub mod data;
pub mod date;
pub mod infinite_number;
pub mod json;
pub mod pet;
pub mod pet_card;
pub mod preview;
pub mod rank;
pub mod rank_card;

#[cfg(not(target_arch = "wasm32"))]
pub mod rpc;
#[cfg(not(target_arch = "wasm32"))]
pub mod sim;

#[cfg(target_arch = "wasm32")]
pub mod wasm_abi;
