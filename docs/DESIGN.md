---
name: README Rank Companion Site
description: Riso-printed indie game manual ledger for @wikiepeidia's GitHub README rank calculator, virtual pet leaderboard, and offline detailed stats.
colors:
  vermilion-stamp: "#c4281b"
  vermilion-stamp-hover: "#a11f14"
  vermilion-dark: "#c92d20"
  vermilion-dark-hover: "#b32418"
  emerald-xp: "#0e6f5c"
  emerald-xp-dark: "#34d399"
  cobalt-link: "#124999"
  cobalt-link-dark: "#7cb4ff"
  stone-ground: "#f6f3eb"
  warm-paper: "#fffdf8"
  press-panel: "#ece6d7"
  highlight-you-light: "#ddeaf7"
  ink-black: "#191815"
  warm-slate: "#544f46"
  parchment-line: "#cfc8b6"
  inkwell-ground: "#0f1115"
  inkwell-paper: "#151820"
  inkwell-panel: "#1b1f29"
  nav-obsidian: "#0a0c10"
  highlight-you-dark: "#17273b"
  chalk-white: "#f1ede3"
  chalk-muted: "#a6a298"
  inkwell-rule: "#3a3e49"
  inkwell-line: "#262a35"
  error-light: "#b42318"
  error-dark: "#ff8f85"
typography:
  display:
    fontFamily: "Archivo, Be Vietnam Pro, -apple-system, BlinkMacSystemFont, Segoe UI, Noto Sans, sans-serif"
    fontSize: "2.75rem"
    fontWeight: 800
    lineHeight: 1.08
    letterSpacing: "-0.025em"
  headline:
    fontFamily: "Archivo, Be Vietnam Pro, -apple-system, BlinkMacSystemFont, Segoe UI, Noto Sans, sans-serif"
    fontSize: "1.1875rem"
    fontWeight: 800
    lineHeight: 1.2
    letterSpacing: "-0.015em"
  title:
    fontFamily: "Archivo, Be Vietnam Pro, -apple-system, BlinkMacSystemFont, Segoe UI, Noto Sans, sans-serif"
    fontSize: "1.0625rem"
    fontWeight: 800
    lineHeight: 1.15
    letterSpacing: "0em"
  body:
    fontFamily: "Be Vietnam Pro, -apple-system, BlinkMacSystemFont, Segoe UI, Noto Sans, sans-serif"
    fontSize: "0.9375rem"
    fontWeight: 400
    lineHeight: 1.55
    letterSpacing: "0em"
  label:
    fontFamily: "Archivo, Be Vietnam Pro, -apple-system, BlinkMacSystemFont, Segoe UI, Noto Sans, sans-serif"
    fontSize: "0.6875rem"
    fontWeight: 700
    lineHeight: 1.1
    letterSpacing: "0.07em"
  mono:
    fontFamily: "JetBrains Mono, ui-monospace, Cascadia Mono, Consolas, monospace"
    fontSize: "0.875rem"
    fontWeight: 700
    lineHeight: 1.2
    letterSpacing: "0em"
rounded:
  none: "0px"
  hairline: "2px"
spacing:
  xs: "6px"
  sm: "12px"
  md: "16px"
  lg: "28px"
  xl: "44px"
components:
  button-primary:
    backgroundColor: "{colors.vermilion-stamp}"
    textColor: "#ffffff"
    typography: "{typography.title}"
    rounded: "{rounded.hairline}"
    padding: "8px 18px"
    height: "44px"
  button-primary-hover:
    backgroundColor: "{colors.vermilion-stamp-hover}"
    textColor: "#ffffff"
    rounded: "{rounded.hairline}"
  button-quiet:
    backgroundColor: "{colors.warm-paper}"
    textColor: "{colors.ink-black}"
    typography: "{typography.title}"
    rounded: "{rounded.hairline}"
    padding: "8px 13px"
    height: "44px"
  input-field:
    backgroundColor: "{colors.warm-paper}"
    textColor: "{colors.ink-black}"
    typography: "{typography.body}"
    rounded: "{rounded.hairline}"
    padding: "0 14px"
    height: "44px"
  nav-bar:
    backgroundColor: "{colors.warm-paper}"
    textColor: "{colors.ink-black}"
    typography: "{typography.label}"
    rounded: "{rounded.none}"
    height: "54px"
  nav-active:
    backgroundColor: "{colors.vermilion-stamp}"
    textColor: "#ffffff"
    rounded: "{rounded.hairline}"
    padding: "9px 13px"
  ledger-row:
    backgroundColor: "{colors.warm-paper}"
    textColor: "{colors.ink-black}"
    typography: "{typography.mono}"
    rounded: "{rounded.none}"
    padding: "10px 12px"
---

# Design System: README Rank Companion Site

## Overview

**Creative North Star: "The Riso Indie Game Manual"**

The companion site for `@wikiepeidia`'s GitHub profile README treats live developer stats and virtual-pet XP like a printed risograph strategy manual and ledger sheet. Warm archival stone paper in light mode and deep inkwell slate in dark mode replace generic GitHub-clone styling and floating SaaS metric cards with crisp structural rules, high-contrast tabular typography, and flat ink-stamped surfaces.

Density is deliberate and functional. Every route is an Operate surface: visitors arrive to check a GitHub username, read their pet XP payout, scan the 1,000-visitor leaderboard, or parse an offline private-stats line. Chrome stays quiet and architectural so the live 480px rank card, the 640px pet card, and the nine shared README rank colors (`C` bronze through `S` mythic rose) carry all visual energy. We explicitly reject drop shadows, floating rounded KPI boxes, glassmorphism, decorative gradients, and OS emoji chrome in favor of flat ink-ruled geometry and custom stroke-matched inline SVGs.

**Key Characteristics:**
- Archival stone paper in light mode paired with deep inkwell charcoal in dark mode via native `color-scheme: light dark` and `light-dark()` tokens.
- Signal vermilion strictly rationed to interactive controls, the top navigation active fill, focus outlines, text selection, and the mechanical odometer's final drum.
- Self-hosted Latin, Latin-Extended, and Vietnamese WOFF2 typography (`Archivo`, `Be Vietnam Pro`, `JetBrains Mono`) bundled directly inside the site under strict CSP with zero third-party font requests.
- Zero drop shadows and zero rounded KPI card shells; hierarchy comes from 1.5px–2px ink rules, typographic scale, and flat tonal polarity.
- Synchronized nine-tier rank spectrum verified above WCAG 2.1 AA (>= 4.5:1) across paper, panel, and highlighted visitor rows in both themes.

## Colors

A restrained archival-print palette built on warm stone paper and deep inkwell neutrals, punctuated by signal vermilion for controls, emerald ink for XP totals, and the nine README rank colors for player identity.

### Primary
- **Vermilion Stamp** (`vermilion-stamp` in light mode, `vermilion-dark` in dark mode): Reserved exclusively for primary submit buttons, the active navigation tab fill, the gauge logo needle, input carets, `:focus-visible` rings, `::selection`, and the last rotating drum of the lookup odometer. Pressed/hover states deepen to `vermilion-stamp-hover` (light) and `vermilion-dark-hover` (dark), keeping `#ffffff` button text above 6.6:1 contrast in both themes.

### Secondary
- **Emerald XP** (`emerald-xp` in light mode, `emerald-xp-dark` in dark mode): Dedicated semantic accent for XP payouts, total multipliers, and Top XP readouts so rewards read distinctly from actions without competing with vermilion.
- **Cobalt Link** (`cobalt-link` in light mode, `cobalt-link-dark` in dark mode): Used for prose hyperlinks and unranked visitor handles with `text-underline-offset: .22em`.
- **Rank Tier Spectrum** (shared with the README SVG cards): Nine calibrated light/dark pairs (`C` `#9a3412`/`#fdba74`, `C+` `#854d0e`/`#fde047`, `B-` `#3f6212`/`#bef264`, `B` `#166534`/`#86efac`, `B+` `#155e75`/`#67e8f9`, `A-` `#1e40af`/`#93c5fd`, `A` `#5b21b6`/`#c4b5fd`, `A+` `#86198f`/`#f0abfc`, `S` `#9d174d`/`#f9a8d4`) used exclusively on rank badges, ranked visitor links, rank filter pills, and podium avatars.

### Neutral
- **Ground & Surfaces:** Light mode stacks `stone-ground` (page canvas), `warm-paper` (inputs, ledger table, podium), and `press-panel` (sticky table header, first-place honor strip, hover band). Dark mode mirrors this polarity with `inkwell-ground`, `inkwell-paper`, and `inkwell-panel`.
- **Ink & Rules:** Primary copy uses `ink-black` (light) and `chalk-white` (dark); secondary metadata, table headers, and `::placeholder` text use `warm-slate` (light) and `chalk-muted` (dark) at `opacity: 1` (>= 6.9:1 on paper). Structural dividers use `ink-black`/`inkwell-rule`; interior row lines use `parchment-line`/`inkwell-line`.
- **Navigation Masthead & Highlights:** The top bar follows theme polarity cleanly — `warm-paper` with `ink-black` / `warm-slate` type in light mode, and `nav-obsidian` with `chalk-white` / `chalk-muted` type in dark mode — anchored by a `2px` structural rule. Self-lookup rows highlight in `highlight-you-light` / `highlight-you-dark`; errors use `error-light` / `error-dark`.

### Named Rules
**The Rationed Vermilion Rule.** Vermilion belongs only to interactive controls, the active nav tab, focus rings, selection, and the odometer's last drum. Never tint headings, table chrome, or decorative backgrounds vermilion.

**The Dual-Theme Contrast Floor Rule.** Every text token, `::placeholder`, button hover fill, and rank color must clear WCAG 2.1 AA (>= 4.5:1) on ground, paper, panel, and highlighted visitor rows in both light and dark modes.

## Typography

**Display Font:** `Archivo` (variable 600–800, self-hosted WOFF2 with `latin`, `latin-ext`, and `vietnamese` subsets; falls back to `Be Vietnam Pro`, system sans)
**Body Font:** `Be Vietnam Pro` (400, 500, 600, 700, self-hosted WOFF2 with `latin`, `latin-ext`, and `vietnamese` subsets; falls back to system sans)
**Label/Mono Font:** `JetBrains Mono` (variable 500–700, self-hosted WOFF2 with `latin`, `latin-ext`, and `vietnamese` subsets; falls back to `ui-monospace`)

**Character:** Heavy neo-grotesque headlines (`Archivo`) stamp clear page and ledger landmarks, `Be Vietnam Pro` brings native Vietnamese diacritic legibility to UI copy across all five locales, and `JetBrains Mono` locks every count, rank badge, date, and Roblox-scale XP figure onto rigid tabular columns.

### Hierarchy
- **Display** (800, `32px` mobile / `44px` desktop, `1.08` line-height, `-0.025em` tracking): Page `h1` titles only, set with `text-wrap: balance`.
- **Headline** (800, `19px`, `1.2` line-height, `-0.015em` tracking): Section `h2` headings (`What was counted`, pet breakdown, lookup user title).
- **Title** (800, `17px`, `1.15` line-height): Honor strip handles and primary button labels (`14px`, 700).
- **Body** (400–600, `15px`, `1.55` line-height): Lead descriptions, explanatory copy capped at `68ch`, and visitor handle cells (`13.5px`–`14px`, 600).
- **Label** (700, `11px`–`12px`, `1.0`–`1.2` line-height, `0.04em`–`0.08em` tracking, uppercase): Sticky table column headers, `dt` metadata labels, form labels, segmented tabs, and top navigation links.
- **Mono** (500–700, `12px`–`22px`, `font-variant-numeric: tabular-nums`): Odometer drums, quota countdown, rank pills, table counts, XP totals, and CLI code blocks.

### Named Rules
**The Tabular Ledger Rule.** Every numeric column, quota timer, multiplier, and XP payout renders in `JetBrains Mono` with `font-variant-numeric: tabular-nums` so numbers align vertically and roll cleanly without horizontal jitter.

**The Five-Locale Glyph Rule.** Every self-hosted font family must ship `latin`, `latin-ext`, and `vietnamese` WOFF2 subsets and register them in `sw.js` so Vietnamese, French, Portuguese, and English render without mixed-font fallback online or offline.

## Layout

A single centered column (`max-width: 688px` on phones and tablets; `1232px` at `>= 1000px` with `32px` side padding) anchored beneath a full-bleed top navigation bar.

- **Card-Native Two-Column Split (`>= 1000px`):** The primary calculator grid uses `grid-template-columns: minmax(0, 480fr) minmax(0, 640fr)` with a `48px` gap so the 480px README rank card and 640px pet card sit side-by-side at exact 1:1 native pixel size at 1440px.
- **Responsive Breakpoints:** `560px` switches the counted-stats definition list from 2 columns to 3; `640px` promotes the mobile 2-row masthead into a single horizontal top bar; `720px` expands leaderboard summary stats to 3 inline columns, turns the honor strip into a 3-column ruled band, and widens ledger cell padding; `1000px` unlocks the 1232px two-column workspace and 6-column counted-stats strip; `1280px` expands `details.html` AI verification buttons to 4 across.
- **Mobile Ledger Priority (`< 720px`):** Compact table padding (`9px 7px`, tightened to `8px 5px` below `370px`), auto position column width, `6.4rem` truncated handles (`5.2rem` below `370px`), full-width edge-aligned search/sort controls, and left-aligned mobile `TOTAL XP` cells keep `#`, `VISITOR`, `RANK`, and `TOTAL XP` simultaneously readable on 320px–390px screens while secondary columns scroll horizontally with subtle edge-shadow cues (restoring right-aligned `TOTAL XP` at `>= 720px`).

## Elevation & Depth

This system is strictly flat and uses **zero drop shadows** (`box-shadow` is never used for lift; only an inset `2.5px` bottom bar marks pressed rank filter pills). Depth and separation come entirely from crisp `1.5px` and `2px` ink rules paired with three flat tonal planes (`ground` -> `paper` -> `panel`). The only visual elevation is functional stickiness: the leaderboard `thead th` locks to the top edge of `.lb-scroll` over a solid `panel` fill and `1.5px` bottom rule.

### Named Rules
**The Zero-Shadow Rule.** Never add drop shadows, glow halos, or glass blur to cards, buttons, or metric boxes. Express structure with `1.5px`–`2px` solid rules and flat paper-to-panel tonal contrast.

## Shapes

Hard-edged editorial geometry inspired by stamped index cards and printed tables:

- **Zero Radius (`0px`):** Full-bleed navigation bars, segmented tab frames, podium strips, ledger scroll frames, and table cells meet squarely along ink borders.
- **Hairline Corner (`2px`):** Interactive controls — buttons, text inputs, selects, rank filter pills, avatars, code blocks, and the mechanical odometer frame — take a tight `2px` corner so they read as tactile utilitarian objects without softening into pill/bubble SaaS shapes.
- **Stroke-Matched Geometric Icons:** All brand marks, podium medals (`#01` crown, `#02` diamond, `#03` chevron), pet CTA actions (bowl, ball, code brackets), loading paw prints, and select disclosure chevrons are inline geometric SVGs (`1.5px`–`1.75px` stroke or flat fill inheriting `currentColor`).

## Components

Every component feels stamped, crisp, and immediate — minimal transitions (`0.15s` on button fill, `none` on tab/pill state swaps) and unmistakable keyboard focus (`2.5px solid` vermilion outline, `2px` offset).

### Buttons
- **Shape:** Tight utilitarian corners (`2px` radius), `44px` minimum tap height, `Archivo` 700 (`14px`, `0.02em` tracking).
- **Primary:** Solid vermilion fill (`vermilion-stamp` / `vermilion-dark`) with `#ffffff` text and matching `1.5px` border; deepens on hover to `vermilion-stamp-hover` / `vermilion-dark-hover`; `opacity: 0.45` when disabled.
- **Quiet / Secondary:** `paper` background, `text` ink, `1.5px solid` structural rule; shifts to `panel` background on hover. Below the 640px pet card, all three pet CTAs stack as crisp full-width tap bars below `560px` and sit cleanly on one compact horizontal row (`8px 13px`, `13.5px` text) at `>= 560px`.

### Chips & Segmented Controls
- **Segmented View Tabs (`.lb-tabs`):** Zero-radius `1.5px` ruled frame split by vertical `1.5px` dividers; active tab inverts to solid ink background (`--text`) with ground text (`--bg`).
- **Rank Filter Pills (`.lb-pill`):** `2px` radius, `JetBrains Mono` 700 (`12px`), `1.5px` hairline border. Active named-rank pills keep their rank color on a `panel` fill with an inset `2.5px` bottom ink bar (`currentColor`); active "All ranks" fills vermilion. Buttons update `aria-pressed` in place without remounting DOM nodes so keyboard focus never drops.

### Spotlight Strip & Visit Ledger Table
- **Context-Aware Spotlight (`.lb-spotlight` / `.lb-podium`):** Flat 3-column ruled strip (`0px` radius, `2px` bottom rule, `1.5px` vertical column dividers on `>= 720px`) topped by an ink-ruled kicker bar (`.lb-spotlight-head`). On the default `Latest 1,000` tab it highlights the **Latest 3 distinct visitors** with a vermilion `LATEST` stamp on slot `#01`; on the `Highest XP` tab it switches to **Hall of Fame · Top 3** highest single visits with geometric crown/diamond/chevron medals.
- **Visit Ledger Table (`.lb-scroll` / `.lb-table`):** `1.5px` ruled container (`max-height: 580px`) with sticky `panel`-backed uppercase headers, right-aligned `JetBrains Mono` figures (`Visit XP`, `Visit date`), bordered action tags (`Fed`, `Played`, `Code`), left-aligned rank-colored handles, 50/page pagination up to 1,000 visits on both tabs, and subtle CSS scroll-edge cues when horizontally scrollable.

### Inputs & Fields
- **Style:** `44px` height (`38px` in compact toolbars), `2px` radius, `paper` fill, `1.5px` high-contrast field border, vermilion caret, and full-opacity muted placeholder text.
- **Select Controls (`.lb-sort`):** Native chrome stripped (`appearance: none`) with `32px` right padding and a custom stroke-matched SVG chevron tuned for both light and dark schemes.

### Navigation
- **Desktop (`>= 640px`):** Full-width theme-matched masthead (`54px` min-height, `warm-paper` in light mode / `nav-obsidian` in dark mode) anchored by a `2px` structural bottom rule; Lucide `gauge` SVG brand mark (with vermilion needle) on the left, uppercase `Archivo` links on the right, active route stamped in solid vermilion (`2px` radius).
- **Mobile (`< 640px`):** Clean two-tier masthead — full-width brand strip separated by a `1px` hairline above a flush 3-column equal-width grid (`repeat(3, minmax(0, 1fr))`) so all three routes sit on one row directly along the bottom rule with zero ragged wrapping.

### Mechanical Odometer (`#uses`)
- **Style:** `1.5px` ruled `JetBrains Mono` counter strip divided into individual digit drums; the final drum is stamped white-on-vermilion and smoothly rolls digits via CSS transform when reduced motion is not requested.

## Do's and Don'ts

### Do:
- **Do** self-host every font subset (`latin`, `latin-ext`, `vietnamese`) under `site/fonts/` and list them in `site/sw.js` so strict CSP and offline/flaky-network caching work seamlessly.
- **Do** reserve vermilion strictly for interactive actions, the active navigation tab, focus rings, selection, and the odometer's last drum (**The Rationed Vermilion Rule**).
- **Do** render every numeric column, timer, and XP figure in `JetBrains Mono` with `tabular-nums`, and keep `#`, `VISITOR`, `RANK`, and `TOTAL XP` visible without horizontal scrolling at 390px.
- **Do** update stateful controls like rank filter pills in place (`aria-pressed`) so keyboard users never lose focus when toggling filters.
- **Do** respect `prefers-reduced-motion` on every animation (dial sweep, odometer roll, card rise, treat wiggle) and keep static Top-N visit data reachable on `/leaderboard/`.

### Don't:
- **Don't** add drop shadows, rounded floating KPI cards, background gradients, or glass blur (**The Zero-Shadow Rule**).
- **Don't** use raw OS emoji as UI icon chrome on buttons, headings, tabs, medals, or loading indicators; author stroke-matched inline geometric SVGs instead.
- **Don't** load external font CDNs or unpinned scripts; every route runs under strict CSP (`font-src 'self'`).
- **Don't** add GitHub API calls or Pyodide to `/leaderboard/`; it must stay a fast, static snapshot viewer.
- **Don't** alter the shared nine-tier README rank color semantics or allow any light/dark token pair to dip below 4.5:1 WCAG AA contrast.
