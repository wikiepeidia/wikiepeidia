# cron-job.org setup (primary trigger; GitHub schedule is the backup)

All times are **UTC**. Every job: **Method** `POST`, **Body** `{"ref":"main"}`,
**Headers** `Authorization: Bearer <fine-grained PAT, Actions: Read and write>`,
`Accept: application/vnd.github+json`, `X-GitHub-Api-Version: 2022-11-28`,
`Content-Type: application/json`, `User-Agent: wikiepeidia-cron`.

URL base: `https://api.github.com/repos/wikiepeidia/wikiepeidia/actions/workflows/<file>/dispatches`

## Pick the schedule WITHOUT the "Crontab expression" box (most reliable)

cron-job.org rejects (red border) any expression that carries a hidden character,
a leading/trailing space, or a non-breaking space, which happens when you copy it
from rendered Markdown. Use **Schedule -> Custom** (the minute/hour pickers) and tick:

| Workflow (`<file>`) | Minutes | Hours | Days / Months / Weekdays |
| --- | --- | --- | --- |
| `ai-quote.yml` | `11` | every hour (all 24) | every |
| `metrics.yml` | `53` | `2 5 8 11 14 17 20 23` | every |
| `pet.yml` | `59` | `0 6 12 18` | every |
| `snake.yml` | `47` | `1 13` | every |
| `image-check.yml` | `07` | `3 9 15 21` | every |

`image-check.yml` now publishes the live 3-world 5-subsystem System Health Status Card (`status-output/images/status-quote.svg` monitoring `AI`, `STATS`, `PET`, `PACMAN`, and `main`-branch `CI`: `pages.yml` tests/WASM/Pages + CodeQL) at the top of `## Quotes` (and generates live Volcanic Lava combo roasts while a non-AI outage persists). In addition to `cron-job.org` at `03:07/09:07/15:07/21:07` (and GitHub's `37 3,9,15,21` backup), `image-check.yml` also listens to `workflow_run` (`completed` on `main`) so it runs **immediately after** `Rank preview page` CI finishes or any generator fails/recovers, while `schedule_gate.py` skips redundant healthy scheduled-generator triggers in ~2s!

## If you do want the Crontab box: TYPE it, never paste it

Type each line by hand (plain ASCII, single spaces, exactly 5 fields, no trailing space):

| Workflow | Expression |
| --- | --- |
| ai-quote | `11 * * * *` |
| metrics | `53 2,5,8,11,14,17,20,23 * * *` |
| pet | `59 0,6,12,18 * * *` |
| snake | `47 1,13 * * *` |
| image-check | `07 3,9,15,21 * * *` |

cron-job.org accepts only 5 fields (no seconds, no `?`, `L`, `W`, `@hourly`).

## GitHub backup schedules (already in the workflows, 30 min after cron-job.org)

| Workflow | GitHub `schedule` | `schedule_gate` skip window |
| --- | --- | --- |
| ai-quote | `41 * * * *` | 3000s |
| metrics | `23 */3 * * *` | 7200s |
| pet | `29 1,7,13,19 * * *` | 18000s |
| snake | `17 2,14 * * *` | 36000s |
| image-check | `37 3,9,15,21 * * *` | 18000s (`status-output`) |

If cron-job.org fires first, the GitHub backup exits in about 3 s via `schedule_gate.py`;
if cron-job.org is down, the backup runs the job itself.

## AI Quote Free-Quota Optimization (Groq + OpenRouter)

- **Hourly rotation is 100% free** (0 API calls, 0 `/v1/models` curls): keep `ai-quote.yml` hourly (`11 * * * *` on cron-job.org, backup `41 * * * *` on GitHub) so the README meme changes every hour.
- **Deterministic UTC-hour generation cadence** (`ai_quote.py::generate_stride_hours`) enforces a hard daily API cap based on archive size (`MAX_ARCHIVE = 150`):
  - `< 20` quotes: every **1h** (up to 24/day — fast bootstrap)
  - `20–49` quotes: every **2h** (`UTC 00, 02, …, 22` — **12/day**)
  - `50–99` quotes: every **4h** (`UTC 00, 04, 08, 12, 16, 20` — **6/day**)
  - `100–149` quotes: every **6h** (`UTC 00, 06, 12, 18` — **4/day**)
  - `150` quotes (full FIFO): every **8h** (`UTC 00, 08, 16` — **3/day**, refreshing the entire pool every 50 days)
- **Quota-proportional routing (85% Groq / 15% OpenRouter):** Matches free daily caps (Groq: 100 RPD × 3 models = 300 RPD & 8k TPM/model; OpenRouter `:free`: 50 RPD global) with automatic failover and intra-batch `429`/`401` skipping. At full archive, `ai-quote.yml` (~3/day) + `status_card.py` (~1/day) + **Hidden-Stats Multi-Horizon AI Roast** (`tools/daily_roast.py`, piggybacking on `metrics.yml`'s existing 3h schedule with **0 new cron-job.org jobs**, **0 extra WakaTime/Pet API calls**, tracking 3h / rolling 24h / 7d / 30d diffs with WakaTime coding time only, plus a 45m rapid-rerun dedup and 5.5h consecutive-AFK cooldown for **~4–6 AI roasts/day**) use **~9–10 calls/day total** — **< 3% of the 350 free RPD budget**, leaving **~340 free calls/day** of headroom!
- *Optional even lighter cron:* Every stride (`2, 4, 6, 8`) is an even hour, so switching cron-job.org to every 2 hours (`11 */2 * * *`) still hits 100% of generation slots while rotating every 2 hours instead of hourly.
