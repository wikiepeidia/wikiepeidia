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

`image-check.yml` stays GitHub-only (read-only job, no cron-job.org needed).

## If you do want the Crontab box: TYPE it, never paste it

Type each line by hand (plain ASCII, single spaces, exactly 5 fields, no trailing space):

| Workflow | Expression |
| --- | --- |
| ai-quote | `11 * * * *` |
| metrics | `53 2,5,8,11,14,17,20,23 * * *` |
| pet | `59 0,6,12,18 * * *` |
| snake | `47 1,13 * * *` |

cron-job.org accepts only 5 fields (no seconds, no `?`, `L`, `W`, `@hourly`).

## GitHub backup schedules (already in the workflows, 30 min after cron-job.org)

| Workflow | GitHub `schedule` | `schedule_gate` skip window |
| --- | --- | --- |
| ai-quote | `41 * * * *` | 3000s |
| metrics | `23 */3 * * *` | 7200s |
| pet | `29 1,7,13,19 * * *` | 18000s |
| snake | `17 2,14 * * *` | 36000s |
| image-check | `53 2,8,14,20 * * *` | read-only |

If cron-job.org fires first, the GitHub backup exits in about 3 s via `schedule_gate.py`;
if cron-job.org is down, the backup runs the job itself.
