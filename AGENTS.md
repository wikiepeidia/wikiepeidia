# Repository Agent Instructions

## Infinite-Number Attribution (`chuchoagaran`)

The infinite-number readable naming engine in `.github/scripts/infinite_number.py` (unified Roblox/idle-game naming: dictionary Tier 1 with `Sexdecillion`/`Novemdecillion` + Bowers–Munafo/EternityNum Tier 2+ `Millillion`–`Femtillion`, `+999 Millillion` cap, and related helpers/tests) is ported from [`chuchoagaran/chuchoagaran.github.io`](https://github.com/chuchoagaran/chuchoagaran.github.io).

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

When adding features or non-trivial fixes in this repository (and the user asks to commit/ship), prefer creating a topic branch and opening a Pull Request into `main` (via `gh pr create`) rather than pushing directly to `main`, unless the user explicitly asks for a direct push to `main`. Run `python -m unittest discover -s tests` before opening the PR.

## Mock renders in Pull Requests

When a PR changes anything the profile shows as an image (the SVG cards from `.github/scripts/profile_activity.py`, `ai_quote.py` or `pet.py`, files under `images/`, or the README layout), put a mock render in the PR description so the owner can review it by eye:

- Render the changed SVG with realistic sample data, then screenshot it inside an `<img>` tag (the way GitHub shows it) in both light and dark mode. Show before and after when an existing card changes.
- `gh` can't attach images, so push the PNGs to the orphan `pr-previews` branch under `pr-<number>/` and embed them with `https://raw.githubusercontent.com/wikiepeidia/wikiepeidia/pr-previews/pr-<number>/<file>.png`. Never commit preview PNGs to the PR branch itself.

## AI reviewers and credit in Pull Requests

Every PR here is reviewed by a small crowd of AI bots: a solo PR should look like a committee meeting. Codex is the default reviewer and reviews every PR. CodeRabbit is slow and rate-limited, so summon it only when necessary: the user asks for it, or the change is large or risky (security, money, data loss). Don't wait on it for routine PRs.

| Reviewer | How to summon it | Co-author email |
|---|---|---|
| ChatGPT Codex (`chatgpt-codex-connector[bot]`, installed) | Reviews automatically on open; comment `@codex review` after new pushes | `199175422+chatgpt-codex-connector[bot]@users.noreply.github.com` |
| CodeRabbit (`coderabbitai[bot]`) | Only when necessary (see above): comment `@coderabbitai review` | `136622811+coderabbitai[bot]@users.noreply.github.com` |

Then:

- Read every bot review (`gh pr view <n> --json reviews,comments` and `gh api repos/wikiepeidia/wikiepeidia/pulls/<n>/comments`). Fix the findings that are right, reply on each thread with what changed (or why not), and resolve it.
- Credit the reviewers. A commit that fixes a bot's finding gets that bot as a `Co-authored-by:` trailer (after any human co-authors such as `chuchoagaran`, after the primary AI). The PR description ends with one line per AI, primary author first, then one `Reviewed by` line per bot that reviewed, for example:

  ```markdown
  🔥 Generated with [CLAUDECODE AI (Flame-Polishing Claude Opus 5.5)](https://claude.com/product/claude-code)

  🧐 Reviewed by [CHATGPT CODEX](https://chatgpt.com/codex) (caught the tied-record bug)

  🐇 Reviewed by [CODERABBIT](https://github.com/apps/coderabbitai) (nitpicked a comment nobody will ever read)
  ```

  Give each reviewer a one-line roast or compliment about what it actually found. Never credit a bot that did not review.

## Delete branches after merge

Unless the user asks to keep a branch, every merged PR branch is deleted, locally and on GitHub:

- Keep the repository setting on: `gh repo edit --delete-branch-on-merge` (check with `gh repo view --json deleteBranchOnMerge`). If you merge from the CLI, use `gh pr merge --delete-branch`.
- After a merge: `git switch main && git pull && git fetch --prune`, then `git branch -d <branch>`. If `git branch -a` still lists `origin/<branch>`, delete it with `git push origin --delete <branch>`.
- A closed, unmerged PR's branch can go too; GitHub keeps a Restore button on the PR.
- Never delete these. They are live outputs or tooling, not leftovers: `main`, `ai-quote-output`, `metrics-output`, `pet-output`, `output` (pacman graph), `pr-previews` (PR mock renders), or a branch with an open PR (including Dependabot's).
