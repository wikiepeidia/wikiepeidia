"""CI-only Neon Postgres archive of every paid pet visit (not shipped to the browser preview).

Reuses wakatime_archive's stdlib HTTP SQL client so no database driver is needed.
Everything is a no-op without DATABASE_URL, and a database error never breaks the pet.
"""

from datetime import datetime, timezone
import json
from pathlib import Path
import sys

import wakatime_archive

SCHEMA = [
    """CREATE TABLE IF NOT EXISTS pet_visits (
         issue_number integer PRIMARY KEY,
         login text NOT NULL,
         action text NOT NULL,
         xp text NOT NULL,
         treat text NOT NULL DEFAULT '',
         rank text,
         visited_at timestamptz NOT NULL)""",
]
UPSERT_VISITS = """INSERT INTO pet_visits (issue_number, login, action, xp, treat, rank, visited_at)
  SELECT (v->>'issue')::integer, v->>'login', v->>'action', v->>'xp',
         COALESCE(v->>'treat', ''), NULLIF(v->>'rank', ''), (v->>'visited_at')::timestamptz
  FROM jsonb_array_elements($1::jsonb) v
  WHERE v->>'issue' IS NOT NULL AND v->>'login' IS NOT NULL
  ON CONFLICT (issue_number) DO NOTHING"""


def record_visits(visits):
    """Persist newly paid visits to Neon; idempotent by issue_number and safe if Neon is unavailable."""
    if not visits:
        return False
    results = wakatime_archive.query([*((sql, []) for sql in SCHEMA), (UPSERT_VISITS, [json.dumps(visits)])])
    if results is None:
        return False
    print(f"::notice::Pet archive: saved {len(visits)} paid visit(s) to Neon.")
    return True


def _parse_ts(text):
    if not text:
        return 0
    raw = str(text).strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    elif len(raw) >= 3 and raw[-3] in "+-" and raw[-2:].isdigit():
        raw = raw + ":00"
    try:
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp())
    except ValueError:
        return 0


def load_all_visits():
    """Return every archived visit as (login, xp_int, visited_at_unix, rank), or None if Neon is unavailable."""
    results = wakatime_archive.query([
        *((sql, []) for sql in SCHEMA),
        ("SELECT login, xp, visited_at, rank FROM pet_visits ORDER BY visited_at ASC, issue_number ASC", []),
    ])
    if results is None:
        return None
    out = []
    for row in results[-1]:
        if len(row) < 4 or not row[0]:
            continue
        try:
            xp = int(row[1])
        except (TypeError, ValueError):
            continue
        if xp <= 0:
            continue
        out.append((row[0], xp, _parse_ts(row[2]), row[3] or None))
    return out


def flush_queue(state_path):
    """Flush committed archive_queue entries from pet.json to Neon after publishing pet-output."""
    path = Path(state_path)
    if not path.exists():
        return False
    try:
        state = json.loads(path.read_text(encoding="utf8"))
    except (OSError, ValueError):
        return False
    queue = [v for v in (state.get("archive_queue") or []) if isinstance(v, dict) and v.get("issue") is not None]
    if not queue:
        return False
    return record_visits(queue)


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--flush":
        flush_queue(sys.argv[2])
