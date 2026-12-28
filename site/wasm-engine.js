// Zero-dependency loader for the compiled Rust WASM rank & pet card engine (wasm/rank_engine.wasm).

export const WASM_PATH = "wasm/rank_engine.wasm";
export const DATA_FILES = [
  "data/card-themes.json",
  "data/streak-copy.json",
  "data/pet-stages.json",
  "data/pet-countries.json",
];

const DATA_KEYS = [
  ["card_themes", "data/card-themes.json"],
  ["streak_copy", "data/streak-copy.json"],
  ["pet_stages", "data/pet-stages.json"],
  ["pet_countries", "data/pet-countries.json"],
];

const encoder = new TextEncoder();
const decoder = new TextDecoder();

function randomSeeds() {
  const pair = new Uint32Array(2);
  if (globalThis.crypto?.getRandomValues) {
    globalThis.crypto.getRandomValues(pair);
  } else {
    pair[0] = (Math.random() * 0x100000000) >>> 0;
    pair[1] = (Date.now() ^ ((Math.random() * 0x100000000) >>> 0)) >>> 0;
  }
  return pair;
}

function writeUtf8(exports, text) {
  const bytes = encoder.encode(text);
  const ptr = exports.wasm_alloc(bytes.length);
  if (!ptr && bytes.length > 0) throw new Error("WASM memory allocation failed");
  if (bytes.length > 0) {
    new Uint8Array(exports.memory.buffer, ptr, bytes.length).set(bytes);
  }
  return { ptr, len: bytes.length };
}

function wrapInstance(instance) {
  const { exports } = instance;
  return {
    init(bundleJson) {
      const { ptr, len } = writeUtf8(exports, bundleJson);
      let code;
      try {
        code = exports.wasm_init(ptr, len);
      } finally {
        exports.wasm_dealloc(ptr, len);
      }
      if (code !== 0) throw new Error(`rank_engine init failed (${code})`);
    },
    preview(rawJson, nowSecs = Date.now() / 1000) {
      const { ptr, len } = writeUtf8(exports, rawJson);
      const [seedLo, seedHi] = randomSeeds();
      let outPtr = 0;
      let outLen = 0;
      try {
        outPtr = exports.wasm_preview(ptr, len, nowSecs, seedLo, seedHi);
        outLen = exports.wasm_result_len();
      } finally {
        exports.wasm_dealloc(ptr, len);
      }
      if (!outPtr || !outLen) throw new Error("rank_engine returned empty response");
      let text;
      try {
        text = decoder.decode(new Uint8Array(exports.memory.buffer, outPtr, outLen));
      } finally {
        exports.wasm_dealloc(outPtr, outLen);
      }
      return text;
    },
  };
}

let engine;

export function startEngine() {
  if (engine) return engine;
  let timer;
  const stuck = new Promise((_, reject) => {
    timer = setTimeout(reject, 60_000, new Error("The card engine timed out while loading"));
  });
  engine = Promise.race([
    stuck,
    (async () => {
      const [wasmResp, ...dataTexts] = await Promise.all([
        fetch(WASM_PATH),
        ...DATA_KEYS.map(async ([, path]) => {
          const resp = await fetch(path);
          if (!resp.ok) throw new Error(`${path}: ${resp.status}`);
          return resp.text();
        }),
      ]);
      if (!wasmResp.ok) throw new Error(`${WASM_PATH}: ${wasmResp.status}`);
      const isWasmMime = wasmResp.headers.get("content-type")?.includes("application/wasm");
      const { instance } = isWasmMime && typeof WebAssembly.instantiateStreaming === "function"
        ? await WebAssembly.instantiateStreaming(wasmResp, {})
        : await WebAssembly.instantiate(await wasmResp.arrayBuffer(), {});
      const api = wrapInstance(instance);
      const bundle = `{${DATA_KEYS.map(([key], i) => `${JSON.stringify(key)}:${dataTexts[i]}`).join(",")}}`;
      api.init(bundle);
      return api;
    })(),
  ]);
  engine.catch((error) => {
    console.error(error);
    engine = undefined;
  }).finally(() => clearTimeout(timer));
  return engine;
}
