//! Zero-dependency `wasm32-unknown-unknown` C ABI bridge for `site/wasm-engine.js`.
//!
//! This is the sole module in the crate that opts out of `#![deny(unsafe_code)]`; every FFI
//! boundary checks null/empty inputs and enforces exact `Layout` parity between allocation and
//! deallocation.

#![expect(unsafe_code, reason = "C ABI FFI boundary for wasm32-unknown-unknown")]

use std::alloc::{alloc, dealloc, Layout};
use std::cell::{Cell, RefCell};
use std::ptr;
use std::slice;

use crate::data::EngineData;
use crate::json::write_str;
use crate::preview::preview_json;

thread_local! {
    static ENGINE: RefCell<Option<EngineData>> = const { RefCell::new(None) };
    static LAST_RESULT_LEN: Cell<usize> = const { Cell::new(0) };
}

fn alloc_bytes(len: usize) -> *mut u8 {
    if len == 0 {
        return ptr::NonNull::<u8>::dangling().as_ptr();
    }
    let Ok(layout) = Layout::from_size_align(len, 1) else {
        return ptr::null_mut();
    };
    // SAFETY: `len > 0` and alignment is 1, so `layout` is valid and non-zero-sized.
    unsafe { alloc(layout) }
}

fn write_result(bytes: &[u8]) -> *mut u8 {
    let len = bytes.len();
    LAST_RESULT_LEN.with(|c| c.set(len));
    if len == 0 {
        return ptr::null_mut();
    }
    let ptr = alloc_bytes(len);
    if ptr.is_null() {
        LAST_RESULT_LEN.with(|c| c.set(0));
        return ptr::null_mut();
    }
    // SAFETY: `ptr` was just allocated for `len` bytes and does not overlap `bytes`.
    unsafe {
        ptr::copy_nonoverlapping(bytes.as_ptr(), ptr, len);
    }
    ptr
}

fn error_payload(msg: &str) -> *mut u8 {
    let mut out = String::from("{\"error\":");
    write_str(&mut out, msg);
    out.push('}');
    write_result(out.as_bytes())
}

/// Allocate `len` bytes in WASM linear memory for JS to write UTF-8 inputs into.
#[no_mangle]
pub extern "C" fn wasm_alloc(len: usize) -> *mut u8 {
    alloc_bytes(len)
}

/// Free a buffer previously returned by [`wasm_alloc`] or [`wasm_preview`].
///
/// # Safety
/// `ptr` must be null or a pointer previously allocated by [`wasm_alloc`] / [`wasm_preview`] with
/// the exact byte length `len` and not yet freed.
#[no_mangle]
pub unsafe extern "C" fn wasm_dealloc(ptr: *mut u8, len: usize) {
    if ptr.is_null() || len == 0 {
        return;
    }
    if let Ok(layout) = Layout::from_size_align(len, 1) {
        // SAFETY: Caller upholds that `ptr` was allocated via `alloc_bytes(len)` with alignment 1.
        unsafe { dealloc(ptr, layout) };
    }
}

/// Byte length of the buffer returned by the most recent [`wasm_preview`] call.
#[no_mangle]
pub extern "C" fn wasm_result_len() -> usize {
    LAST_RESULT_LEN.with(Cell::get)
}

/// Initialize static card/stage JSON data once (`{card_themes, streak_copy, pet_stages, pet_countries}`).
/// Returns `0` on success, `1` on invalid input/UTF-8, `2` on JSON schema error.
///
/// # Safety
/// When non-null and `len > 0`, `ptr` must point to `len` initialized bytes in WASM linear memory.
#[no_mangle]
pub unsafe extern "C" fn wasm_init(ptr: *const u8, len: usize) -> u32 {
    if ptr.is_null() || len == 0 {
        return 1;
    }
    // SAFETY: Caller wrote `len` initialized UTF-8 bytes into an allocation returned by `wasm_alloc`.
    let bytes = unsafe { slice::from_raw_parts(ptr, len) };
    let Ok(raw) = std::str::from_utf8(bytes) else {
        return 1;
    };
    match EngineData::from_bundle_json(raw) {
        Ok(data) => {
            ENGINE.with(|slot| *slot.borrow_mut() = Some(data));
            0
        }
        Err(_) => 2,
    }
}

/// Run a full preview lookup and return a pointer to UTF-8 JSON (length via [`wasm_result_len`]).
///
/// # Safety
/// When non-null and `len > 0`, `ptr` must point to `len` initialized bytes in WASM linear memory.
#[no_mangle]
pub unsafe extern "C" fn wasm_preview(
    ptr: *const u8,
    len: usize,
    now_secs: f64,
    seed_lo: u32,
    seed_hi: u32,
) -> *mut u8 {
    if ptr.is_null() || len == 0 {
        return error_payload("empty preview request");
    }
    // SAFETY: Caller wrote `len` initialized UTF-8 bytes into an allocation returned by `wasm_alloc`.
    let bytes = unsafe { slice::from_raw_parts(ptr, len) };
    let Ok(raw) = std::str::from_utf8(bytes) else {
        return error_payload("invalid utf-8 preview request");
    };
    let seed = (u64::from(seed_hi) << 32) | u64::from(seed_lo);
    ENGINE.with(|slot| {
        let guard = slot.borrow();
        let Some(data) = guard.as_ref() else {
            return error_payload("rank_engine not initialized");
        };
        match preview_json(data, raw, now_secs, seed) {
            Ok(json_out) => write_result(json_out.as_bytes()),
            Err(err) => error_payload(&err.to_string()),
        }
    })
}
