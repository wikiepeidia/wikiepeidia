# Repository Agent Instructions

## Infinite-Number Attribution (`chuchoagaran`)

The infinite-number readable naming engine in `.github/scripts/infinite_number.py` (unified Roblox/idle-game naming: dictionary Tier 1 with `Sexdecillion`/`Novemdecillion` + Bowers–Munafo/EternityNum Tier 2+ `Millillion`–`Femtillion`, `+999 …` caps that grow with the rank, from `Quintillion` at C to `Femtillion` past S, and related helpers/tests) is ported from [`chuchoagaran/chuchoagaran.github.io`](https://github.com/chuchoagaran/chuchoagaran.github.io).

**Naming convention (Roblox & idle games first):**
Keep `.github/scripts/infinite_number.py` aligned with `chuchoagaran/chuchoagaran.github.io` — **strictly Roblox / idle-game naming, never textbook Conway–Wechsler**:
- Tier 1 (`10^3`–`10^3000`): dictionary short-scale spelled the way idle games do (Cookie Clicker, AdCap, Cash Inc, Egg Inc), one prefix per unit: `un duo tre quattuor quin sex septen octo novem` (`Sexdecillion`, `Novemdecillion`, `Sexvigintillion`, `Septenvigintillion`, `Novemtrigintillion`, `Sexsexagintillion`, `Novemnonagintillion`). `Tres-` only before viginti at every hundred (`Tresvigintillion`, `Tresviginticentillion`) and in `Trescentillion` (10^312; `Trecentillion` is 10^903); `Tretrigintillion`, `Tretrigintacentillion` elsewhere. Never Conway liaisons (`Sedecillion`, `Novendecillion`, `Sesvigintillion`, `Septemvigintillion`, `Noventrigintillion`, `Trestrigintillion`), and the same at every hundred and inside Tier 2+ chunks (`Sexdecicentillion`, `Sexvigintimillillion`; never `Sedecicentillion`).
- Tier 2+ (`10^3003`–`10^9,007,199,254,740,991`): EternityNum / Bowers–Munafo SI prefixes (`Millillion`, `Micrillion`, `Nanillion`, `Picillion`, `Femtillion`). Never Conway `-nilli-` chaining (`Millinillion`, etc.).

**Required co-author notice (in addition to your global Git attribution rules):**
Whenever a commit adds, modifies, or uses anything related to the infinite-number formatter or its naming/cap behavior (including `.github/scripts/infinite_number.py`, `tests/test_infinite_number.py`, or infinite-number formatting in `.github/scripts/profile_activity.py`), you **must** credit `chuchoagaran` in the Git commit trailers **before** any AI `Co-authored-by:` trailer:

```text
Co-authored-by: chuchoagaran <halinhp2008@gmail.com>
Co-authored-by: <AI Tool> (<Mood> <Model Name>) <ai-email>
```

Leave a blank line before the trailers, place `chuchoagaran` above all AI co-author lines so GitHub recognizes her co-authorship, and verify with `git log -1 --format=%B | git interpret-trailers --parse`.

## Branch & Pull Request Workflow

When adding features or non-trivial fixes in this repository (and the user asks to commit/ship), prefer creating a topic branch and opening a Pull Request into `main` (via `gh pr create`) rather than pushing directly to `main`, unless the user explicitly asks for a direct push to `main`. Run `python tests/fast.py` (the whole suite on every core) before opening the PR; while working, run only what you touch, like `python tests/fast.py gauge pet`.

**Target Devin Review as the primary PR reviewer:** **Devin Review (`devin-ai-integration[bot]`)** is free on public repos and runs automatically on PR open and every push — treat it as the default review bot (see `AGENTS.md` for details). **Never summon ChatGPT Codex (`@codex review`)**, and **ignore CodeRabbit (`@coderabbitai review`)** unless the user explicitly asks for it. Before implementing a new feature or pushing follow-up work when an open PR exists, inspect all human comments, `CHANGES_REQUESTED` reviews, and unresolved GraphQL `reviewThreads` from Devin Review (`gh pr list --state open`, `gh pr view <n> --json reviews,comments`, and `reviewThreads`). Batch all valid fixes together, add regression tests, push once, reply on each thread with the commit SHA and what changed (or why not), credit `devin-ai-integration[bot]` via `Co-authored-by:` (`158243242+devin-ai-integration[bot]@users.noreply.github.com`) and a `Reviewed by` PR footer line, and resolve every handled thread so open PRs move fast.

## Architecture & File Map

See `AGENTS.md` for the full table; quick pointers for common edits:
- **Streak messages & heatmap palettes:** `.github/scripts/streak-copy.json` (+ `site/translations.json`)
- **Pet stages, icons & moods:** `.github/scripts/pet-stages.json` (+ `site/translations.json`)
- **Rank math / shared SVG helpers:** `.github/scripts/profile_activity.py`; **Rank & Streak SVG:** `.github/scripts/rank_card.py`; **WakaTime SVG (CI-only):** `.github/scripts/wakatime_card.py`
- **Pet rules & CLI:** `.github/scripts/pet.py`; **Pet SVG:** `.github/scripts/pet_card.py`; **All-repo code-lines scanner (CI-only):** `.github/scripts/pet_lines.py`; **Neon visit archive (CI-only):** `.github/scripts/pet_archive.py`
- **Browser preview bundle:** `.github/scripts/build_site.py` + `site/app.js` + `site/leaderboard/index.html` + `site/leaderboard.js` (ships only browser-safe modules — never `wakatime_*`, `pet_lines.py`, or `pet_archive.py`)

