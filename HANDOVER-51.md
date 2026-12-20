# Handover: visit dates, top-10 board, leaderboard (issue #51)

Plan only; no code yet. Branch `feature/pet-leaderboard-51`, draft PR linked to #51.
(`HANDOVER.md` is the easter egg, so this plan lives in its own file. Delete this file before merging.)

## What exists today

- `pet.json` keeps the last `RECENT = 10` visits in `state["recent"]`. Each one is
  `[login, action, when, rank, xp gained, treat]`, so **the visit date is already saved**; the card just doesn't show it.
- `pet_card.py` draws the "Last N visitors" board as chips (treat, @login, +XP), two per row.
- `wakatime_archive.py` already talks to Neon over its HTTP SQL endpoint with `DATABASE_URL` (no driver).
  Reuse its `endpoint()` / `query()` helpers rather than adding psycopg.
- The site (`site/`) is static on GitHub Pages: **it must never get `DATABASE_URL`**. Anything it shows has to
  come from a public file.

## 1. Visit date on each chip

- Show the date of each visit from `recent[i][2]`, like `20 Dec` (or `2h ago` within a day?). Pick one; dates are
  steadier, because the card is only redrawn when pet.yml runs.
- Put it small and dim after the XP on the chip. Check that the widest case still fits:
  `@a-39-character-login` + `+999 Femtillion XP` + date.
- `site/i18n.js` already localises `20 Dec 2026`-style dates; the card's translations go through `translations.json`.
- Tests: chip text for old and new visits, an old `recent` entry without a valid time (junk in pet.json), and the
  zh/vi/fr/pt fit tests.

## 2. Top 10 by XP on the card, without making it taller

Another 5 rows of chips makes the card much taller. Options, best first:

1. **Same box, two pages:** "Last 10 visitors" and "Top 10 visits" take turns in the same place with a CSS
   crossfade every ~6 s (no JS; GitHub allows CSS animation in an `<img>` SVG). With `prefers-reduced-motion`, show
   only the last 10 and a "Top 10 on the website" line.
2. A one-line "🏆 Best visit: @who +XP" under the board. Smallest change, but it's only the number one.
3. A second card, `pet-top.svg`, under the pet in the README.

- Where the top 10 comes from: `state["top"]`, the 10 biggest single visits (`[login, action, when, rank, xp, treat]`),
  updated in `apply()` with the same row it adds to `recent`. Decide: best **visit**, or best **visitor total**
  (summed per login)? A total needs a per-login sum, which is what the leaderboard below keeps anyway.
- Tests: ties (the earlier visit stays above), 11th visit drops out, huge ints (Femtillion XP) sort right,
  cooldown and snack replies never enter it.

## 3. Leaderboard of up to 1,000 visitors on the website

Recommendation: **keep the board as a JSON file on `pet-output`, with Neon only as an optional archive.**

- pet.yml writes `images/pet-leaderboard.json`: up to 1,000 rows
  `{login, total_xp, visits, best_xp, last_visit, rank}`, sorted by total XP (as strings, since XP outgrows JS numbers).
  1,000 rows is ~100 KB, so it can live beside `pet.json` without a database.
- The site fetches it from `raw.githubusercontent.com/.../pet-output/images/pet-leaderboard.json`, the same way it
  reads `pet.json` now, and shows a scrollable table: search box, the looked-up user highlighted, pages of 50.
- Neon (optional): a `pet_visits` table (one row per paid visit: issue number, login, action, xp, treat, at),
  written by pet.yml with the `wakatime_archive.py` helpers. It's the full history and lets the JSON be rebuilt
  if it's ever lost. The JSON stays the only thing the site reads.
- Who counts: only paid visits (no cooldowns, no unknown commands). Rows past 1,000 drop off by total XP.
- Tests: a 5,000-visit stress run keeps exactly 1,000 rows in order, reruns don't double count (the `answered`
  list already guarantees one payment per issue), a page test that scrolls and searches the table, and the
  translations.

## 4. The owner farming their own pet (from the issue)

The owner's visits (`@wikiepeidia +10 XP` on the card) pay on top of `grow()`, which already pays for all their
GitHub activity. Options: the owner's visits get the reply but **0 XP** and stay off the top 10 and the leaderboard;
or they count but only once a day. Ask the owner which. Note it in the README sentence about visits.

## Order of work

1. Dates on chips (small, safe). 2. `state["top"]` and the leaderboard JSON in pet.py. 3. The owner rule.
4. The card's top-10 page. 5. The website table. 6. Neon archive last, if wanted.
Each step: `python tests/fast.py pet`, mock renders of the card (light and dark) in the PR, full suite before ready.

## Open questions for the owner

- Top 10 of single visits, or of visitor totals?
- Crossfading board, one "best visit" line, or a second card?
- Owner's own visits: 0 XP, or once a day?
- Neon archive now, or only the JSON?
