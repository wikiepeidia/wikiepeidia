---
id: review-quality
name: High-Confidence Engineering Review
paths:
  - "**"
---

# Review Priorities

Prioritize findings strictly in this order:

1. Security vulnerabilities, secret/private-data exposure, and SVG/DOM/CI injection.
2. Incorrect business logic, mathematical/precision bugs, and functional regressions.
3. Runtime panics, crashes, infinite loops, and state/JSON corruption.
4. API contract, RPC, and Python↔WASM parity violations.
5. Concurrency, race conditions, and workflow/CI reliability failures.
6. Performance and binary/bundle size regressions.
7. Maintainability issues that create concrete, demonstrable risk.

# Accuracy & Evidence Requirements

- Inspect surrounding code and call sites before reporting any defect.
- Trace data flow, control flow, and error paths end-to-end; verify the issue is not already handled upstream/downstream.
- Check boundary values (`0`, negative, `NaN`, `Infinity`, subnormal floats, `> 10^1000` `SciNum`, empty arrays, non-ASCII UTF-8).
- Distinguish reproducible defects from hypothetical risks; include a concrete failing input or execution path for every reported bug.
- Suggest the smallest safe fix. Do not report personal style preferences or repeat existing findings.

# Repository-Specific Do-Not-Flag Rules

- **Roblox / idle-game naming (`chuchoagaran`):** `Sexdecillion`, `Novemdecillion`, `Sexvigintillion`, `Septenvigintillion`, `Novemtrigintillion`, `Tresvigintillion`, `Trescentillion` ($10^{312}$), `Trecentillion` ($10^{903}$), and Bowers–Munafo `Millillion`–`Femtillion` are intentional — NEVER suggest textbook Conway–Wechsler spellings (`Sedecillion`, `Novendecillion`, `Millinillion`).
- **Easter eggs & joke files:** Never suggest fixing, rewriting, or removing `LICENSE`, `docs/{ACCESSIBILITY,CODE_OF_CONDUCT,CONTRIBUTING,SECURITY,SUPPORT,TODO,HANDOVER}.md`, `.devin/NOTICE.MD`, `.github/ISSUE_TEMPLATE/`, `images/TODO/`, `README.md` joke Games entries, or handmade meme pet stages.
- **Co-author trailers:** Only mention missing `chuchoagaran` attribution if the PR modifies infinite-number naming/formatting code.
