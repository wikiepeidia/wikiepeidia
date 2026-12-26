# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

GitHub visitors discovering `@wikiepeidia`'s profile README who want to check their own README rank, preview how much XP their visit would give the README pet, inspect detailed public/private GitHub stats, or browse the Latest 1,000 pet visits and Top 1,000 Highest XP visits.

## Product Purpose

Turn `@wikiepeidia`'s GitHub profile README rank math and virtual pet into a fast, zero-login interactive companion site (`wikiepeidia.github.io/wikiepeidia/`), with a dedicated lightweight `/leaderboard/` route that loads without Pyodide or GitHub API calls.

## Positioning

Runs the exact same Python generators (`metrics/{core,rank_card,infinite_number}.py`, `pet/{stages,rules,store,card}.py`) in the visitor's browser via hash-pinned Pyodide so the preview never drifts from the live README cards, while `/leaderboard/` reads a static snapshot (`pet-leaderboard.json`) with exact `BigInt` sorting for Roblox/idle-game scale numbers up to `Femtillion`.

## Operating Context

- Three static routes built by `.github/scripts/tools/build_site.py` into `_site/` and deployed to GitHub Pages: `/` (rank & pet calculator), `/leaderboard/` (Latest 1,000 visits + Top 1,000 Highest XP visits), and `/details.html` (offline-capable private/public stats parser).
- Visitors arrive directly from GitHub README links in either light or dark OS color schemes on desktop (1000–1440px) and mobile (320–390px) viewports.
- Browser language auto-selects from 5 locales (`en`, `vi`, `fr`, `zh`, `pt`) via `site/translations.json`.

## Capabilities and Constraints

- Strict Content-Security-Policy on every route (no third-party font CDNs or unpinned external scripts; any custom fonts must be self-hosted under `site/`).
- Full light and dark mode parity (`color-scheme: light dark`, `light-dark()` tokens, WCAG AA >= 4.5:1 contrast in both modes).
- Embedded SVG cards on `/` must display at their native 480px (rank card) and 640px (pet card) widths side-by-side at 1440px desktop, stacking cleanly with zero horizontal overflow at 320px and 390px.
- `/leaderboard/` makes zero `api.github.com` requests and zero Pyodide downloads; it fetches only `pet-leaderboard.json` (plus optional GitHub avatars with clean fallback).
- Existing DOM IDs, `#more a` -> `details.html` link, odometer (`#uses`), `#paws` progress indicator, `ignition.js` card reveal, `prefers-reduced-motion` support, and 447+ unit/Playwright test invariants must be preserved.
- Rank tier color semantics (`C` bronze through `S` rose/pink) are shared across the README SVGs and the website.

## Evidence on Hand

- Live published artifacts on orphan branches (`metrics-output`, `pet-output`): `metrics-activity.svg`, `pet.svg`, `pet.json`, `pet-leaderboard.json`.
- 5-language translation table (`site/translations.json`, 799 keys).
- Automated Playwright + unittest suite (`tests/fast.py`, `tests/unit/`, `tests/stress/`, `tests/browser/`).

## Product Principles

- Let the live SVG cards and real visitor numbers lead — chrome stays purposeful and never competes with rank colors.
- Zero wasted network cost: `/leaderboard/` stays instant and API-free; `/` spends zero GitHub API lookups on load.
- Honest states everywhere: loading, rate-limit countdown, partial stats, dormant pet, empty/error leaderboard, and reduced motion.
- Accessibility and keyboard flow first: focus stability on filter toggles, semantic tables, WCAG AA contrast in both themes.

## Accessibility & Inclusion

- WCAG 2.1 AA text contrast (>= 4.5:1) in both light and dark color schemes across all 9 rank tiers and highlighted rows.
- Full keyboard navigation, visible focus rings, `prefers-reduced-motion` support (including static Top 10 visits reachability), and 5-language localization (`en`, `vi`, `fr`, `zh`, `pt`).
