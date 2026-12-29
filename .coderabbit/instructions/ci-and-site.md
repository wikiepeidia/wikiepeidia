---
id: ci-and-site
name: CI Workflows, Python Bridges & Pages Site Rules
paths:
  - ".github/**"
  - "site/**"
---

Check every change under `.github/` and `site/` for:

1. **Strict `_site/` isolation (`build_site.py`):**
   - Only static frontend files (`site/`), compiled `_site/wasm/rank_engine.wasm`, and safe static JSONs (`_site/data/*.json`, with `devicons.json` inlined into `pet-stages.json`) may enter `_site/`. Zero Python files, CI scripts, `quote-config.json`, or tokens.
2. **GitHub Actions security & reliability (`.github/workflows/*.yml`):**
   - Never interpolate `${{ github.event.* }}` directly into `run:` shell commands; pass through `env:`.
   - Keep least-privilege `permissions:`, pinned Docker digests / action versions, and `push.paths` covering every local script and `rust/**` dependency imported by the workflow.
   - Preserve staggered off-peak prime-minute cron schedules and `schedule_gate.py` skip windows.
3. **Privacy & Neon Postgres safety (`pet/archive.py`, `metrics/wakatime_archive.py`, `pet/lines.py`):**
   - Never leak private repository names, private commit metadata, or secrets (`METRICS_TOKEN`, `WAKATIME_OAUTH_TOKEN`, `DATABASE_URL`) into public SVGs, JSON outputs, or workflow logs.
   - Verify Neon HTTP SQL calls use parameterized queries (`params`) or strict validation, and degrade gracefully when `DATABASE_URL` is unset.
4. **Frontend & i18n (`site/`):**
   - Avoid DOM XSS (`innerHTML` with untrusted GitHub API fields), keep Service Worker cache busting aligned with WASM/data assets, and ensure every user-visible string added in `site/` or `rust/src/preview.rs` exists in all 5 locales of `site/translations.json` with identical `{placeholder}` tokens.
   - Keep `images/rust-rare-tile.svg` and shared asset URLs intact unless companion repo `wikiepeidia/wikiepeidia.github.io` no longer references them.
