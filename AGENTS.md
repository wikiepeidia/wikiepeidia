# Repository Agent Instructions

## Infinite-Number Attribution (`chuchoagaran`)

The infinite-number readable naming engine in `.github/scripts/metrics/infinite_number.py` (unified Roblox/idle-game naming: dictionary Tier 1 with `Sexdecillion`/`Novemdecillion` + Bowers–Munafo/EternityNum Tier 2+ `Millillion`–`Femtillion`, the `999 Femtillion` lines of an S ★ card, and related helpers/tests) is ported from [`chuchoagaran/chuchoagaran.github.io`](https://github.com/chuchoagaran/chuchoagaran.github.io).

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

When adding features or non-trivial fixes in this repository (and the user asks to commit/ship), prefer creating a topic branch and opening a Pull Request into `main` (via `gh pr create`) rather than pushing directly to `main`, unless the user explicitly asks for a direct push to `main`. Run `python tests/fast.py --all` (the whole Python unit + stress + browser + Rust suite on every core) before opening the PR; while working, run `python tests/fast.py` (fast Python unit tests only, ~2–4s), `python tests/fast.py --only rust` (Rust unit + stress, ~0.2s), or filter by name like `python tests/fast.py gauge pet`.

**Always check open PR comments and Devin Review threads first:** Before implementing a new feature or pushing follow-up changes to an open PR, check for any unread human comments, `CHANGES_REQUESTED` reviews, or unresolved GraphQL `reviewThreads` from **Devin Review (`devin-ai-integration[bot]`)** (`gh pr list --state open`, `gh pr view <n> --json reviews,comments`, and GraphQL `reviewThreads`). Batch all valid fixes together, add regression tests, push once, reply on every thread with the commit SHA and what changed (or why not), and resolve the threads so PRs stay clean and merge-ready fast.

**Keep `.devin/wiki.json` in sync:** Whenever a PR adds, moves, renames, or removes scripts, data files, workflows, test tiers, or notable features/easter eggs, update `.devin/wiki.json` in the same PR (staying within DeepWiki's **30-page** cap) so future DeepWiki regenerations remain accurate.

## Code Style, Modularity & Easter Eggs

- **Readable, easy-to-scan code first:** Prefer clear names, shallow control flow, and small single-purpose modules over giant monoliths. Having more focused files and JSON data configs is encouraged — it makes the repository much faster for humans and AI tools to skim, navigate, and maintain.
- **Keep browser-safe vs CI-only boundaries strict:** `.github/scripts/tools/build_site.py` ships only the compiled Rust WASM engine (`_site/wasm/rank_engine.wasm`) and static data JSONs (`_site/data/*.json`, with `devicons.json` inlined into `pet-stages.json`) — zero Python files or CI-only scanners ever enter `_site/`.
- **Preserve brand/stack/game icons:** Never strip brand, tech-stack, game, AI, handmade meme, Roblox avatar, or rank SVG/PNG icons from `pet-stages.json` or `README.md`. Native emojis belong only on generic/nature stages and the 197 world countries.
- **Never delete or "fix" repo easter eggs & joke files:** Even during a full codebase overhaul, keep all intentional joke Markdown files and hidden curiosities untouched: `LICENSE`, `docs/ACCESSIBILITY.md`, `docs/CODE_OF_CONDUCT.md`, `docs/CONTRIBUTING.md`, `docs/SECURITY.md`, `docs/SUPPORT.md`, `docs/TODO.MD`, `docs/HANDOVER.md`, `.devin/NOTICE.MD`, `.github/ISSUE_TEMPLATE/`, `images/TODO/`, `README.md`'s joke Games entries (Google Search/Images/Gboard/Translate, Hangul-transliterated Python traceback), handmade meme pet stages (`METHLAB`, `SAM SunG`, etc.), and date-keyed pet levels.

## Mock renders in Pull Requests

When a PR changes anything the profile shows as an image (the SVG cards from `.github/scripts/metrics/`, `quote/ai_quote.py` or `pet/card.py`, files under `images/`, or the README layout), put a mock render in the PR description so the owner can review it by eye:

- Render the changed SVG with realistic sample data, then screenshot it inside an `<img>` tag (the way GitHub shows it) in both light and dark mode. Show before and after when an existing card changes.
- `gh` can't attach images, so push the PNGs to the orphan `pr-previews` branch under `pr-<number>/` and embed them with `https://raw.githubusercontent.com/wikiepeidia/wikiepeidia/pr-previews/pr-<number>/<file>.png`. Never commit preview PNGs to the PR branch itself.

## AI reviewers and credit in Pull Requests

**Devin Review (`devin-ai-integration[bot]`) is the primary and default review bot for this public repository.** Devin Review is free on public GitHub repositories, runs automatically on PR open and on every new push like a CI check, reads the first **16 KiB** of `AGENTS.md` automatically, and consistently flags real bugs and security/privacy issues without quota walls.

**Do NOT summon ChatGPT Codex or CodeRabbit:**
- **Ignore ChatGPT Codex (`chatgpt-codex-connector[bot]`):** never comment `@codex review` (tight paid ChatGPT quotas, frequent limit errors, unnecessary noise). Ignore its failure/quota comments.
- **Ignore CodeRabbit (`coderabbitai[bot]`) by default:** auto-reviews are disabled and public rate limits are tight (1/hr). Never summon `@coderabbitai review` unless the user **explicitly asks** for a CodeRabbit second opinion on a high-risk PR.

| Reviewer | Role & trigger | Co-author email |
|---|---|---|
| **Devin Review** (`devin-ai-integration[bot]`, default) | Runs automatically on PR open and every push (free on public repos); `/devin review` re-runs manually if ever needed (never `/devin fix`). View in browser at `https://devinreview.com/wikiepeidia/wikiepeidia/pull/<n>` | `158243242+devin-ai-integration[bot]@users.noreply.github.com` |
| CodeRabbit (`coderabbitai[bot]`, opt-in only) | Disabled by default — only comment `@coderabbitai review` on its own line when the user explicitly requests it | `136622811+coderabbitai[bot]@users.noreply.github.com` |

Before opening or pushing to a PR:

1. **Finish first.** Open the PR only when the work is done, `python tests/fast.py --all` passes, and any mock renders are ready — avoid opening half-baked PRs and drip-pushing commits.
2. **Review your own diff first** (`git diff main...HEAD`): edge cases, odd input, failing or slow network, privacy leaks, leftovers. Catch the obvious stuff yourself before Devin Review runs.
3. **Skip review bots for tiny docs/typos/config tweaks** (commit trivial edits directly to `main` instead of opening noisy PRs).

After Devin Review runs:

- Inspect every review and unresolved thread from humans (`CHANGES_REQUESTED` or comments) and **Devin Review** (`gh pr view <n> --json reviews,comments` and GraphQL `reviewThreads`). Also check again after follow-up pushes, since Devin re-reviews new commits automatically.
- Collect **all** valid findings, fix them together, add regression tests, run `python tests/fast.py --all`, and push **once**. Never push one commit per finding.
- Reply on every thread with the commit SHA and what changed (or why not), and resolve it (`resolveReviewThread`).
- Don't hold up a routine PR indefinitely if Devin Review is slow or temporarily unavailable — if CI is green, tell the user and let them decide.
- **Credit Devin Review** (and any other bot only if it actually reviewed):
  - Any commit that fixes a bot's finding gets its `Co-authored-by:` trailer (after any human co-authors such as `chuchoagaran` and after the primary AI trailer).
  - End the PR description with one line per authoring AI, followed by one `Reviewed by` line per bot that actually reviewed, with a concise summary of what it caught:

  ```markdown
  🎲 Generated with [GOOGLE GEMINI AI (Idler-Balancing Gemini 4 Neon)](https://gemini.google.com)

  🤖 Reviewed by [DEVIN REVIEW](https://app.devin.ai/review) (caught the expired retry checkpoint and private counter leak)
  ```

  Never credit a bot that did not review.

## Code Review Rules

For **Devin Review** (and any other reviewer reading `AGENTS.md` — keep this file under Devin's 16 KiB auto-load limit):

- Report bugs, security/privacy leaks, or regressions a visitor or the owner would really hit, with the concrete input or flow that triggers them. Put everything in one review.
- Don't report missing `Co-authored-by` trailers unless a commit in this PR actually adds or modifies infinite-number code (`.github/scripts/metrics/infinite_number.py`, `tests/unit/test_infinite_number.py`, or infinite-number formatting).
- Don't report pure style, wording, or speculative suggestions without a failing case.

## Delete branches after merge

Unless the user asks to keep a branch, every merged PR branch is deleted, locally and on GitHub:

- Keep the repository setting on: `gh repo edit --delete-branch-on-merge` (check with `gh repo view --json deleteBranchOnMerge`). If you merge from the CLI, use `gh pr merge --delete-branch`.
- After a merge: `git switch main && git pull && git fetch --prune`, then `git branch -d <branch>`. If `git branch -a` still lists `origin/<branch>`, delete it with `git push origin --delete <branch>`.
- A closed, unmerged PR's branch can go too; GitHub keeps a Restore button on the PR.
- Never delete these. They are live outputs or tooling, not leftovers: `main`, `ai-quote-output`, `metrics-output`, `pet-output`, `output` (pacman graph), `pr-previews` (PR mock renders), or a branch with an open PR (including Dependabot's).

## Architecture & File Map

Open only the module or JSON file you need instead of scanning everything:

| File / Package | Responsibility | Shipped in `_site/`? |
|---|---|---|
| `.github/scripts/data/` | Config JSONs: `pet-stages.json` (core/stack/games/memes/AI/ranks), `pet-countries.json` (197 countries), `devicons.json`, `streak-copy.json`, `card-themes.json`, `quote-config.json` | Yes (`_site/data/`, except `quote-config.json`; `devicons.json` inlined) |
| `rust/` | Zero-dep `rank_engine` crate: `wasm32-unknown-unknown` browser card engine (`_site/wasm/rank_engine.wasm`) + native unit/parity/multithreaded stress binary (`wikiepeidia_rust_tests`) | Yes (`.wasm` binary) |
| `.github/scripts/metrics/infinite_number.py` | Roblox / idle-game readable large-number naming engine (`chuchoagaran`; mirrored in `rust/src/infinite_number.rs`) | CI + parity oracle |
| `.github/scripts/metrics/core.py` | Pure rank math (`rank_score`, `rank_needs`, `rank_mix`, `side_quest`, `contribution_metrics`) & shared SVG primitives | CI + parity oracle |
| `.github/scripts/metrics/rank_card.py` | README Rank & Contribution Streak SVG renderer, tier themes, dials, and summit card | CI + parity oracle |
| `.github/scripts/metrics/github.py` | GitHub GraphQL/REST transport (`gh`, `profile_rank`, `daily_history`) & `metrics.yml` CLI entrypoint | No (CI only) |
| `.github/scripts/metrics/wakatime_card.py` | WakaTime API client and `metrics-wakatime.svg` 50-week activity-graph renderer | No (CI only) |
| `.github/scripts/metrics/wakatime_archive.py` | Neon Postgres HTTP SQL client & WakaTime archive | No (CI only) |
| `.github/scripts/pet/stages.py` | Stage/country loader, Infinite Scaled Cycles (`stage_cycle`, `cycle_badge`), hunger & mood | CI + parity oracle |
| `.github/scripts/pet/rules.py` | Pure XP, multiplier, decay/boost/streak, crit, badges, code-lines, and command rules | CI + parity oracle |
| `.github/scripts/pet/store.py` | State hydration, leaderboard/visit merge & serialization, and visitor `apply()` | CI + parity oracle |
| `.github/scripts/pet/card.py` | Pet SVG card renderer (`pet.svg`), emoji/stack/game/meme/AI icons, rank rings & meters | CI + parity oracle |
| `.github/scripts/pet/github.py` | Visitor/owner stats, visitor `code_lines`, and `reviews_since` GitHub fetchers | No (CI only) |
| `.github/scripts/pet/lines.py` | All-repo/all-branch code-lines, merged-others-PRs, Actions passives, badges & contrib scanners | No (CI only) |
| `.github/scripts/pet/archive.py` | Optional Neon Postgres archive of paid visits, baselines & private merged-PR state | No (CI only) |
| `.github/scripts/pet/cli.py` | `pet.yml` entrypoint orchestrating sweeps, visits, leaderboard JSONs & replies | No (CI only) |
| `.github/scripts/quote/ai_quote.py` | Hourly AI quote generator & SVG card (`ai-quote.yml`, config in `data/quote-config.json`) | No (CI only) |
| `.github/scripts/tools/` | `build_site.py` (Pages WASM + data bundler), `image_check.py`, `repository_stats.py`, `schedule_gate.py` | Build/CI tools |
| `site/` | Interactive rank & pet calculator + `/leaderboard/` (`app.js`, `wasm-engine.js`, `brand.js`, `leaderboard.js`, `preview.py` parity oracle, `i18n.js`, `translations.json`) | Pages frontend |
| `tests/` | `fast.py` (unit by default; `--rust`, `--stress`, `--browser`, `--all`), `unit/` (incl. Python↔WASM parity), `stress/`, `browser/` | Tests |

