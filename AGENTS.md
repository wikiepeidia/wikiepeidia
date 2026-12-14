# Repository Agent Instructions

## Infinite-Number Attribution (`chuchoagaran`)

The infinite-number readable naming engine in `.github/scripts/infinite_number.py` (unified Roblox/idle-game naming: dictionary Tier 1 with `Sexdecillion`/`Novemdecillion` + Bowers–Munafo/EternityNum Tier 2+ `Millillion`–`Femtillion`, `+999 Millillion` cap, and related helpers/tests) is ported from [`chuchoagaran/chuchoagaran.github.io`](https://github.com/chuchoagaran/chuchoagaran.github.io).

**Naming convention (Roblox & idle games first):**
Keep `.github/scripts/infinite_number.py` aligned with `chuchoagaran/chuchoagaran.github.io` — **strictly Roblox / idle-game naming, never textbook Conway–Wechsler**:
- Tier 1 (`10^3`–`10^3000`): dictionary short-scale with clean Latin liaisons (`Sexdecillion`, `Novemdecillion`, `Tresvigintillion`, `Trescentillion`, `Trecentillion`). Never `Sedecillion` or `Novendecillion`.
- Tier 2+ (`10^3003`–`10^9,007,199,254,740,991`): EternityNum / Bowers–Munafo SI prefixes (`Millillion`, `Micrillion`, `Nanillion`, `Picillion`, `Femtillion`). Never Conway `-nilli-` chaining (`Millinillion`, etc.).

**Required co-author notice (in addition to your global Git attribution rules):**
Whenever a commit adds, modifies, or uses anything related to the infinite-number formatter or its naming/cap behavior (including `.github/scripts/infinite_number.py`, `tests/test_infinite_number.py`, or infinite-number formatting in `.github/scripts/profile_activity.py`), you **must** credit `chuchoagaran` in the Git commit trailers **before** any AI `Co-authored-by:` trailer:

```text
Co-authored-by: chuchoagaran <halinhp2008@gmail.com>
Co-authored-by: <AI Tool> (<Mood> <Model Name>) <ai-email>
```

Leave a blank line before the trailers, place `chuchoagaran` above all AI co-author lines so GitHub recognizes her co-authorship, and verify with `git log -1 --format=%B | git interpret-trailers --parse`.

## Branch & Pull Request Workflow

When adding features or non-trivial fixes in this repository (and the user asks to commit/ship), prefer creating a topic branch and opening a Pull Request into `main` (via `gh pr create`) rather than pushing directly to `main`, unless the user explicitly asks for a direct push to `main`. Run `python -m unittest discover -s tests` before opening the PR.

## Mock renders in Pull Requests

When a PR changes anything the profile shows as an image (the SVG cards from `.github/scripts/profile_activity.py`, `ai_quote.py` or `pet.py`, files under `images/`, or the README layout), put a mock render in the PR description so the owner can review it by eye:

- Render the changed SVG with realistic sample data, then screenshot it inside an `<img>` tag (the way GitHub shows it) in both light and dark mode. Show before and after when an existing card changes.
- `gh` can't attach images, so push the PNGs to the orphan `pr-previews` branch under `pr-<number>/` and embed them with `https://raw.githubusercontent.com/wikiepeidia/wikiepeidia/pr-previews/pr-<number>/<file>.png`. Never commit preview PNGs to the PR branch itself.
