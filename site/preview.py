"""Thin Python facade over the single-source Rust `rank_engine` preview pipeline (`rust/src/preview.rs`).

Both the live GitHub Pages site (`_site/wasm/rank_engine.wasm`) and Python callers run the exact
same Rust implementation so browser previews and CI README cards can never drift."""

import random
import time

from metrics import _rust
from pet import bignum, stages


def ladders(text):
    return _rust.call("ladders", text=str(text))


def _floor_xp(value):
    return _rust.call("floor_xp", value=stages._num_str(value if isinstance(value, bignum.SciNum) else max(0, int(value))))


def preview(raw):
    return _rust.call(
        "preview",
        payload=str(raw),
        now=float(time.time()),
        rng_seed=str(random.getrandbits(64)),
    )
