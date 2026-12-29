# Repository Agent Instructions

## Infinite-Number Attribution (`chuchoagaran`)

The infinite-number readable naming engine in `.github/scripts/metrics/infinite_number.py` (unified Roblox/idle-game naming: dictionary Tier 1 with `Sexdecillion`/`Novemdecillion` + Bowers–Munafo/EternityNum Tier 2+ `Millillion`–`Femtillion`, `+999 …` caps that grow with the rank, from `Quintillion` at C to `Femtillion` past S, and related helpers/tests) is ported from [`chuchoagaran/chuchoagaran.github.io`](https://github.com/chuchoagaran/chuchoagaran.github.io).

**Naming convention (Roblox & idle games first):**
Keep `.github/scripts/metrics/infinite_number.py` aligned with `chuchoagaran/chuchoagaran.github.io` — **strictly Roblox / idle-game naming, never textbook Conway–Wechsler**:
- Tier 1 (`10^3`–`10^3000`): dictionary short-scale spelled the way idle games do (Cookie Clicker, AdCap, Cash Inc, Egg Inc), one prefix per unit: `un duo tre quattuor quin sex septen octo novem` (`Sexdecillion`, `Novemdecillion`, `Sexvigintillion`, `Septenvigintillion`, `Novemtrigintillion`, `Sexsexagintillion`, `Novemnonagintillion`). `Tres-` only before viginti at every hundred (`Tresvigintillion`, `Tresviginticentillion`) and in `Trescentillion` (10^312; `Trecentillion` is 10^903); `Tretrigintillion`, `Tretrigintacentillion` elsewhere. Never Conway liaisons (`Sedecillion`, `Novendecillion`, `Sesvigintillion`, `Septemvigintillion`, `Noventrigintillion`, `Trestrigintillion`), and the same at every hundred and inside Tier 2+ chunks (`Sexdecicentillion`, `Sexvigintimillillion`; never `Sedecicentillion`).
- Tier 2+ (`10^3003`–`10^9,007,199,254,740,991`): EternityNum / Bowers–Munafo SI prefixes (`Millillion`, `Micrillion`, `Nanillion`, `Picillion`, `Femtillion`). Never Conway `-nilli-` chaining (`Millinillion`, etc.).

**Required co-author notice (in addition to your global Git attribution rules):**
Whenever a commit adds, modifies, or uses anything related to the infinite-number formatter or its naming/cap behavior (including `.github/scripts/metrics/infinite_number.py`, `tests/unit/test_infinite_number.py`, or infinite-number formatting in `.github/scripts/metrics/core.py`), you **must** credit `chuchoagaran` in the Git commit trailers **before** any AI `Co-authored-by:` trailer:

```text
Co-authored-by: chuchoagaran <halinhp2008@gmail.com>
Co-authored-by: <AI Tool> (<Mood> <Model Name>) <ai-email>
```

Leave a blank line before the trailers, place `chuchoagaran` above all AI co-author lines so GitHub recognizes her co-authorship, and verify with `git log -1 --format=%B | git interpret-trailers --parse`.

## Branch & Pull Request Workflow

When adding features or non-trivial fixes in this repository (and the user asks to commit/ship), prefer creating a topic branch and opening a Pull Request into `main` (via `gh pr create`) rather than pushing directly to `main`, unless the user explicitly asks for a direct push to `main`. Run `python tests/fast.py --all` (the whole suite on every core) before opening the PR; while working, run `python tests/fast.py` (fast unit suite, ~3–5s) or filter like `python tests/fast.py gauge pet`.

**Target Devin Review as the primary PR reviewer:** **Devin Review (`devin-ai-integration[bot]`)** is free on public repos and runs automatically on PR open and every push — treat it as the default review bot (see `AGENTS.md` for details). **Never summon ChatGPT Codex (`@codex review`)**, and **ignore CodeRabbit (`@coderabbitai review`)** unless the user explicitly asks for it. Before implementing a new feature or pushing follow-up work when an open PR exists, inspect all human comments, `CHANGES_REQUESTED` reviews, and unresolved GraphQL `reviewThreads` from Devin Review (`gh pr list --state open`, `gh pr view <n> --json reviews,comments`, and `reviewThreads`). Batch all valid fixes together, add regression tests, push once, reply on each thread with the commit SHA and what changed (or why not), credit `devin-ai-integration[bot]` via `Co-authored-by:` (`158243242+devin-ai-integration[bot]@users.noreply.github.com`) and a `Reviewed by` PR footer line, and resolve every handled thread so open PRs move fast.

## Code Style, Easter Eggs & DeepWiki Sync

- **Readable & modular first:** Write easy-to-scan code and prefer smaller, focused modules + JSON configs over huge monoliths — more files is fine when each file is clean and quick to skim.
- **Keep all joke MD files & easter eggs intact:** Never delete, rewrite, or "fix" `LICENSE`, `docs/{ACCESSIBILITY,CODE_OF_CONDUCT,CONTRIBUTING,SECURITY,SUPPORT}.md`, `docs/TODO.MD`, `docs/HANDOVER.md`, `.devin/NOTICE.MD`, `.github/ISSUE_TEMPLATE/`, `images/TODO/`, `README.md`'s joke Games entries, or handmade meme/brand/stack/game icons — even during full repo overhauls.
- **Update `.devin/wiki.json`:** Keep `.devin/wiki.json` (max **30 pages**) aligned whenever architecture, scripts, data files, workflows, tests, or easter eggs change.

## Architecture & File Map

See `AGENTS.md` for the full table; quick pointers for common edits:
- **JSON configs (`.github/scripts/data/`):** `pet-stages.json`, `pet-countries.json`, `devicons.json`, `streak-copy.json`, `card-themes.json`, `quote-config.json` (+ `site/translations.json`)
- **Rust Single-Source Engine (`rust/`):** Zero-dep `rank_engine` (`src/{bignum,data,date,infinite_number,json,pet,pet_card,preview,rank,rank_card,rpc,sim,wasm_abi}.rs`) powering BOTH `_site/wasm/rank_engine.wasm` AND CI/Python via `.github/scripts/metrics/_rust.py` (`--serve`), plus 14 multithreaded stress suites
- **Metrics (`.github/scripts/metrics/`):** `_rust.py` (RPC bridge), thin facades (`core.py`, `rank_card.py`, `infinite_number.py`), `github.py` (CI), `wakatime_card.py` (CI), `wakatime_archive.py` (CI)
- **Pet (`.github/scripts/pet/`):** thin facades (`stages.py`, `rules.py`, `card.py`), `bignum.py`, `store.py`, `github.py` (CI), `lines.py` (CI), `archive.py` (CI), `cli.py` (CI)
- **Quote & Tools:** `.github/scripts/quote/ai_quote.py`, `.github/scripts/tools/{build_site,db_check,image_check,repository_stats,schedule_gate}.py`
- **Tests:** `tests/fast.py` (default = `tests/unit/`; `--rust`, `--stress`, `--browser`, `--all`), `tests/unit/` (incl. Node.js Python↔WASM parity), `tests/stress/`, `tests/browser/`, `tests/rust/` (`unit/` + `stress/` wired via `rust/Cargo.toml`)

