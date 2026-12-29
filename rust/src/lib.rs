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

// Pin Send + Sync on core public engine types so refactors cannot silently regress thread safety.
const _: () = {
    const fn assert_send_sync<T: Send + Sync>() {}
    assert_send_sync::<bignum::BigUint>();
    assert_send_sync::<bignum::ParsePetNumError>();
    assert_send_sync::<bignum::ParseSciNumError>();
    assert_send_sync::<bignum::PetNum>();
    assert_send_sync::<bignum::SciNum>();
    assert_send_sync::<data::DataError>();
    assert_send_sync::<data::EngineData>();
    assert_send_sync::<date::CivilDate>();
    assert_send_sync::<json::ParseJsonError>();
    assert_send_sync::<pet::PetState>();
    assert_send_sync::<preview::PreviewError>();
    assert_send_sync::<rank::RankCounts>();
};
