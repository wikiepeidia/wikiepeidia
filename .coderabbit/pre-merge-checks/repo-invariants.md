---
id: repo-invariants
name: "Repository Invariants (Naming, Isolation & Easter Eggs)"
mode: "warning"
report: "coderabbit"
enabled: true
---

Verify the PR preserves all core repository invariants:

1. **Roblox / idle-game infinite-number naming:** If `rust/src/infinite_number.rs` or `.github/scripts/metrics/infinite_number.py` is modified, confirm it strictly keeps Roblox/idle-game spelling (`Sexdecillion`, `Novemdecillion`, `Tresvigintillion`, `Trescentillion` at 10^312, `Trecentillion` at 10^903, `Millillion`–`Femtillion`) and NEVER introduces textbook Conway–Wechsler liaisons (`Sedecillion`, `Novendecillion`, `Millinillion`).
2. **Browser vs CI boundary:** If `.github/scripts/tools/build_site.py` or `site/` is modified, confirm no `.py` files, CI-only scanners, or `quote-config.json` are copied into `_site/`.
3. **Easter eggs & icons intact:** Confirm no intentional joke Markdown files (`LICENSE`, `docs/{ACCESSIBILITY,CODE_OF_CONDUCT,CONTRIBUTING,SECURITY,SUPPORT,TODO,HANDOVER}.md`, `.devin/NOTICE.MD`), `README.md` joke Games entries, or brand/stack/game icons in `pet-stages.json` were accidentally deleted or rewritten.

Pass if all applicable invariants hold (or none of those areas were touched). Warn with the exact file and violation if any invariant is broken.
