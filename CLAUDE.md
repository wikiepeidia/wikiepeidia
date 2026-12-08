# Repository Agent Instructions

## Infinite-Number Attribution (`chuchoagaran`)

The infinite-number readable naming engine in `.github/scripts/infinite_number.py` (Tier 1 & Tier 2 canonical English `-illion` naming, `+999 Millillion` cap, and related helpers/tests) is ported from [`chuchoagaran/chuchoagaran.github.io`](https://github.com/chuchoagaran/chuchoagaran.github.io).

**Required co-author notice (in addition to your global Git attribution rules):**
Whenever a commit adds, modifies, or uses anything related to the infinite-number formatter or its naming/cap behavior (including `.github/scripts/infinite_number.py`, `tests/test_infinite_number.py`, or infinite-number formatting in `.github/scripts/profile_activity.py`), you **must** credit `chuchoagaran` in the Git commit trailers **before** any AI `Co-authored-by:` trailer:

```text
Co-authored-by: chuchoagaran <halinhp2008@gmail.com>
Co-authored-by: <AI Tool> (<Mood> <Model Name>) <ai-email>
```

Leave a blank line before the trailers, place `chuchoagaran` above all AI co-author lines so GitHub recognizes her co-authorship, and verify with `git log -1 --format=%B | git interpret-trailers --parse`.
