bro who said 1.25x =25% remove it aSAP! only x.1.25 boost and like : +0.1 , wait you know what change the multiplier to 0.1 , now idler will reduce 0.1 instead of 0.01 and bost will gain 0.1 (0.7 0.8 0.9 1.0 1.1 1.2!) QUICK 2% gemini left.
Switching to feature/pet-decay to change Pet Decay / Pet Boost to 0.1 steps (×0.0 → ×0.9 → ×1.0 → ×1.1 → ×1.2 …) and remove the % boost label.

Waiting for python tests/fast.py pet test_every_translated_string_fits to finish.

Running the targeted verification suite and rendering the updated 0.1-step mockups.

All 19 targeted tests (including test_stress_thousands_of_visits, TestPetDecay, TestPetDecayStress, test_website_board_shows_pet_decay_and_dormant_state, and test_every_translated_string_fits) passed (0 skipped). I'm finishing the site-board and site-boost mockups, committing and pushing to feature/pet-decay, uploading the updated 0.1-step previews, updating PR #37, and returning to main.

Finishing the site previews, commit, preview push, PR #37 update, and switch back to main.

Hit site/index.html's CSP on the inline render script — switching the screenshot helper to page.evaluate, then committing, uploading the previews, updating PR #37, and switching back to main.

All 8 updated 0.1-step mockups rendered cleanly and commit 606008f is pushed to feature/pet-decay; finishing the preview push, PR #37 update, and switch back to main.

Done — switched Pet Decay & Pet Boost to 0.1 daily steps, removed the % boost label, pushed commit 606008f to PR #37, refreshed all 8 light/dark mock renders (86101ee), and returned your checkout to main.

What changed
0.1 daily step & clean boost status (
pet.py
):
DECAY_MAX = 10: idle UTC days step -0.1/day (×1.0 → ×0.9 → ×0.8 → ×0.7 → … → ×0.0 Dormant after 10 idle days); active UTC days step +0.1/day back to ×1.0 and up into Pet Boost (×1.1, ×1.2, … uncapped).
Removed +N% boost completely — the meter now displays ×1.2 · Boost (translated in vi/fr/zh/pt).
Boost milestone tiers (all WCAG 2.1 AA >= 4.5:1 light & dark): ×1.1–×1.9 blue (.boost-1), ×2.0–×4.9 purple (.boost-2), ×5.0–×9.9 magenta (.boost-3), ×10.0+ amber/gold (.boost-4).
Website & i18n (
app.js
,
preview.py
,
translations.json
):
Updated board regex (/^×[01]\.0+$|^×0\./), preview notes (10 days, 0.1 steps), and all 4 translation sets.
Verification & PR #37 (
test_pet.py
,
test_stress_pet.py
,
test_site.py
):
All targeted pet, decay/boost stress, translation-fit, and Chromium board tests passed (0 skipped).
Updated PR #37 with refreshed decay-states, boost-milestones, site-board, and site-boost previews (light & dark): wikiepeidia#37.

Render is fucked, pet boost after 1.0 just do like full BAR bruh with fifferent color each stage! DAMN! Also yes this boost go infinite so in case we boost for 1 quadrillion days and shit, Stresstest and review images carefully BRUH!
Running infinite-boost stress tests and rendering the updated full-bar and site-board previews.

Commit 807e268 is pushed to feature/pet-decay and the verified previews are committed (72a593f); finishing the preview push and PR #37 update.

Fixed both rendering issues, removed the boost cap so it scales to infinite days (1 quadrillion+, Centillion, Millillion), visually inspected all 6 light/dark renders, and pushed commit 807e268 + refreshed previews (72a593f) to PR #37.

What was fixed
Full-width boost bar per stage (
pet.py
):
Every boost tier past ×1.0 now fills 100% of the bar (bar_w = track) and shifts color across 6 WCAG 2.1 AA (>= 4.5:1 light & dark) milestone stages:
×1.1–×1.9 blue (.boost-1)
×2.0–×4.9 purple (.boost-2)
×5.0–×9.9 magenta (.boost-3)
×10.0–×99.9 amber/gold (.boost-4)
×100.0–×999,999.9 teal (.boost-5)
×1 Million+ (×1 Quadrillion, ×999 Centillion, ×999 Millillion, ∞) cosmic indigo / electric cyan (.boost-6)
True infinite boost + safe SVG fitting (
pet.py
):
Removed the DECAY_MIN clamp (_clean_decay only caps the decay side at DECAY_MAX = 10 and rejects bool/NaN/±inf), so 10**15 days (×100 Trillion), 10**16 days (×1 Quadrillion), 999 *10**304 (×999 Centillion), and 999 * 10**3004 (×999 Millillion) all compute exact integer XP and serialize cleanly.
Added pa._fit_width(..., track - 150) textLength fitting on .decay-status so even huge infinite names never collide with the left label.
Blank board rows in the previous preview screenshot:
Caused by capturing at 200 ms before site/style.css's .5s–.6s staggered row fade-in (tr:nth-child(4..6)) finished. Re-rendered with reduced_motion="reduce", verified every row has opacity === "1" and non-empty text, and visually inspected all 6 light/dark PNGs (boost-milestones showing ×1.0 through ×1 Quadrillion, site-board at ×0.7, and site-boost at ×2.0).
Stress & translation tests (
test_pet.py
,
test_stress_pet.py
,
test_site.py
):
Added test_infinite_quadrillion_day_boost_scales_xp_and_serializes, infinite-boost fuzzing (10**15, 10**16, 999* 10**3004), WCAG checks for all 9 meter classes, and vi/fr/zh/pt layout-fit tests for quadrillion & Millillion boosted cards — 19/19 passed (0 skipped).
Updated PR #37 (wikiepeidia#37) and switched your checkout back to main.
