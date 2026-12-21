# Repository Agent Instructions

## Infinite-Number Attribution (`chuchoagaran`)

The infinite-number readable naming engine in `.github/scripts/infinite_number.py` (unified Roblox/idle-game naming: dictionary Tier 1 with `Sexdecillion`/`Novemdecillion` + Bowers–Munafo/EternityNum Tier 2+ `Millillion`–`Femtillion`, the `999 Femtillion` lines of an S ★ card, and related helpers/tests) is ported from [`chuchoagaran/chuchoagaran.github.io`](https://github.com/chuchoagaran/chuchoagaran.github.io).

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

**Always check open PR comments and reviews first:** Before implementing a new feature or pushing follow-up changes to an open PR, check for any unread comments, `CHANGES_REQUESTED` reviews, or unresolved review threads on open PRs (`gh pr list --state open`, `gh pr view <n> --json reviews,comments`, and GraphQL `reviewThreads`). Address feedback from **every** reviewer — whether a human (owner or collaborator) or **any** review bot (ChatGPT Codex, CodeRabbit, Devin Review, or any other bot commenting on the PR) — batch all valid fixes together, add regression tests, push once, reply on every thread with the commit SHA and what changed (or why not), and resolve the threads so PRs stay clean and merge-ready fast.

## Mock renders in Pull Requests

When a PR changes anything the profile shows as an image (the SVG cards from `.github/scripts/profile_activity.py`, `ai_quote.py` or `pet.py`, files under `images/`, or the README layout), put a mock render in the PR description so the owner can review it by eye:

- Render the changed SVG with realistic sample data, then screenshot it inside an `<img>` tag (the way GitHub shows it) in both light and dark mode. Show before and after when an existing card changes.
- `gh` can't attach images, so push the PNGs to the orphan `pr-previews` branch under `pr-<number>/` and embed them with `https://raw.githubusercontent.com/wikiepeidia/wikiepeidia/pr-previews/pr-<number>/<file>.png`. Never commit preview PNGs to the PR branch itself.

## AI reviewers and credit in Pull Requests

AI bots review the PRs here, but both have usage limits that all PRs share, and PR #22 alone used 12 Codex requests. Treat every review as something you pay for: **one bot, one review per PR, two at most**. Codex is the default. CodeRabbit is for large or risky changes (security, money, data loss), for when the user asks, or as the stand-in when Codex is out of quota and the change needs a second look.

| Reviewer | How to summon it | Co-author email |
|---|---|---|
| ChatGPT Codex (`chatgpt-codex-connector[bot]`, installed) | Reviews automatically on open, which is usually the only review a PR needs; `@codex review` asks for another | `199175422+chatgpt-codex-connector[bot]@users.noreply.github.com` |
| CodeRabbit (`coderabbitai[bot]`) | Only when the rules below say so: comment `@coderabbitai review` on a line by itself | `136622811+coderabbitai[bot]@users.noreply.github.com` |
| Devin Review (`devin-ai-integration[bot]`, installed) | Reviews automatically on open and on new pushes — do not summon manually; check its unresolved threads after every push | `158243242+devin-ai-integration[bot]@users.noreply.github.com` |

The limits, from the official docs in December 2026: CodeRabbit gives public repositories 1 to 10 reviews per hour depending on stars (assume 1 here), and every re-review counts. Codex reviews need a paid ChatGPT plan; Plus has five-hour and weekly limits with no published number of reviews.

Before spending a review:

1. **Finish first.** Opening the PR starts Codex's review, so open it only when the work is done, the full test suite passes and any mock renders are ready. Don't open it early and keep pushing.
2. **Review your own diff first** (`git diff main...HEAD`): edge cases, odd input, failing or slow network, leftovers. A bot shouldn't be the first one to look.
3. **Check the quota.** If Codex's latest comment on any recent PR says "You have reached your Codex usage limits", don't comment `@codex review` again until the limit has reset; each try only adds another error comment. If CodeRabbit says it's rate-limited, wait as long as it says.
4. **Pick one bot, never both for the same commit:**

   | Change | Review |
   |---|---|
   | Docs, typos, config, translations, small styling | None needed. Don't summon anything |
   | Normal feature or fix | Codex's automatic one |
   | Security, money, data loss, or a large change | CodeRabbit once, when the PR is finished |
   | Codex out of quota, normal change | Your own review, and say so in the PR |

After a review:

- Collect **all** findings, fix them together, run the tests and push **once**. Never one push or one summon per finding.
- Ask for a second review only if the fixes changed risky or substantial code. For small fixes, reply with the commit and the test that proves it, then resolve the thread.
- Stop after the second review. Check anything later yourself, and tell the user what no bot has looked at.
- Don't hold up a routine PR for a bot. If CI passes and the bot is slow or out of quota, say so and let the user decide.

Then:

- Read every review and unresolved thread from **all** reviewers — humans (`CHANGES_REQUESTED` or comments) and **every** bot (Codex, CodeRabbit, Devin Review, or any other review bot) (`gh pr view <n> --json reviews,comments`, `gh api repos/wikiepeidia/wikiepeidia/pulls/<n>/comments`, and GraphQL `reviewThreads`). Always check again before pushing follow-up work or starting a new feature on an open PR. Fix the findings that are right, reply on each thread with the commit SHA and what changed (or why not), and resolve it (`resolveReviewThread`).
- Credit the reviewers. A commit that fixes a bot's finding gets that bot as a `Co-authored-by:` trailer (after any human co-authors such as `chuchoagaran`, after the primary AI). The PR description ends with one line per AI, primary author first, then one `Reviewed by` line per bot that reviewed, for example:

  ```markdown
  🔥 Generated with [CLAUDECODE AI (Flame-Polishing Claude Opus 5.5)](https://claude.com/product/claude-code)

  🧐 Reviewed by [CHATGPT CODEX](https://chatgpt.com/codex) (caught the tied-record bug)

  🐇 Reviewed by [CODERABBIT](https://github.com/apps/coderabbitai) (nitpicked a comment nobody will ever read)
  ```

  Give each reviewer a one-line roast or compliment about what it actually found. Never credit a bot that did not review.

## Code Review Rules

For Codex and any other reviewer:

- Report bugs a visitor or the owner would really hit, with the input that triggers them. Put everything in one review.
- Don't report missing `Co-authored-by` trailers unless the commit exists in this PR and changes the infinite-number code. Earlier reports named commits that didn't exist.
- Don't report style, wording, or suggestions without a failing case.

## Delete branches after merge

Unless the user asks to keep a branch, every merged PR branch is deleted, locally and on GitHub:

- Keep the repository setting on: `gh repo edit --delete-branch-on-merge` (check with `gh repo view --json deleteBranchOnMerge`). If you merge from the CLI, use `gh pr merge --delete-branch`.
- After a merge: `git switch main && git pull && git fetch --prune`, then `git branch -d <branch>`. If `git branch -a` still lists `origin/<branch>`, delete it with `git push origin --delete <branch>`.
- A closed, unmerged PR's branch can go too; GitHub keeps a Restore button on the PR.
- Never delete these. They are live outputs or tooling, not leftovers: `main`, `ai-quote-output`, `metrics-output`, `pet-output`, `output` (pacman graph), `pr-previews` (PR mock renders), or a branch with an open PR (including Dependabot's).

## Architecture & File Map

Open only the module or JSON file you need instead of scanning everything:

| File | Responsibility | Bundled in `site/` (Pyodide)? |
|---|---|---|
| `.github/scripts/profile_activity.py` | Rank math (`rank_score`, `rank_needs`, `rank_mix`, `side_quest`), GitHub GraphQL/REST fetchers, shared SVG primitives, and `metrics.yml` entrypoint (re-exports `rank_card` & `wakatime_card`) | Yes |
| `.github/scripts/rank_card.py` | README Rank & Contribution Streak SVG renderer, tier themes, dials, and summit card | Yes |
| `.github/scripts/streak-copy.json` | Contribution streak pill messages (milestones, record runs, chase, quiet) and 30-day heatmap palettes — edit here + `site/translations.json` | Yes |
| `.github/scripts/wakatime_card.py` | WakaTime API client and `metrics-wakatime.svg` renderer | No (CI only) |
| `.github/scripts/wakatime_archive.py` | Neon Postgres archival for WakaTime history | No (CI only) |
| `.github/scripts/pet.py` | Pet XP/multiplier/decay/boost/lines rules, command parser, visit replies, and `pet.yml` entrypoint (re-exports `pet_card` & `pet_lines`) | Yes |
| `.github/scripts/pet_card.py` | Pet SVG card renderer (`pet.svg`), portrait/rank rings, XP/decay/code-lines meters | Yes |
| `.github/scripts/pet_lines.py` | All-repo, all-branch GraphQL code-lines scanner, SHA-256 incremental cache, and GitHub Actions workflow-run passive scanner | No (CI only) |
| `.github/scripts/pet_archive.py` | Optional Neon Postgres archive of every paid pet visit (reuses `wakatime_archive.py`) | No (CI only) |
| `.github/scripts/pet-stages.json` | Pet evolution levels, icons, colours, and hunger moods — edit here + `site/translations.json` | Yes (icons inlined by `build_site.py`) |
| `.github/scripts/infinite_number.py` | Roblox / idle-game readable large-number naming engine (`chuchoagaran`) | Yes |
| `.github/scripts/ai_quote.py` | Hourly AI quote generator & SVG card (`ai-quote.yml`) | No (CI only) |
| `.github/scripts/build_site.py` | Assembles `_site/` for GitHub Pages (`site/` + browser-safe `py/` modules) | Build tool |
| `site/` | Interactive rank & pet calculator + dedicated `/leaderboard/` page (`app.js`, `leaderboard/index.html`, `leaderboard.js`, `preview.py`, `i18n.js`, `translations.json`) | Pages frontend |

