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
         pure_xp text,
         treat text NOT NULL DEFAULT '',
         rank text,
         visited_at timestamptz NOT NULL,
         crit integer NOT NULL DEFAULT 1)""",
    """ALTER TABLE pet_visits ADD COLUMN IF NOT EXISTS crit integer NOT NULL DEFAULT 1""",
    """ALTER TABLE pet_visits ADD COLUMN IF NOT EXISTS pure_xp text""",
    """CREATE INDEX IF NOT EXISTS pet_visits_visited_at_idx
         ON pet_visits (visited_at DESC, issue_number DESC)""",
    """CREATE TABLE IF NOT EXISTS pet_baselines (
         key text PRIMARY KEY,
         value bigint NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS pet_state (
         key text PRIMARY KEY,
         value jsonb NOT NULL)""",
]
UPSERT_BASELINES = """INSERT INTO pet_baselines (key, value)
  SELECT b.key, (b.value)::bigint
  FROM jsonb_each_text($1::jsonb) b
  WHERE b.value ~ '^[0-9]+$'
  ON CONFLICT (key) DO UPDATE SET value = GREATEST(pet_baselines.value, EXCLUDED.value)"""
UPSERT_STATE = """INSERT INTO pet_state (key, value)
  VALUES ($1::text, $2::jsonb)
  ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value"""
UPSERT_VISITS = """INSERT INTO pet_visits (issue_number, login, action, xp, pure_xp, treat, rank, visited_at, crit)
  SELECT (v->>'issue')::integer, v->>'login', v->>'action', v->>'xp',
         NULLIF(v->>'pure_xp', ''),
         COALESCE(v->>'treat', ''), NULLIF(v->>'rank', ''), (v->>'visited_at')::timestamptz,
         GREATEST(1, COALESCE(NULLIF(v->>'crit', '')::integer, 1))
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


def _rows_to_visits(rows, *, min_xp=0, exclude_snacks=False, require_pure=False):
    out = []
    for row in rows:
        if len(row) < 7 or not row[1]:
            continue
        try:
            issue = int(row[0]) if row[0] is not None else None
            xp = int(row[3])
        except (TypeError, ValueError):
            continue
        if xp < min_xp:
            continue
        action = row[2] or "feed"
        treat = row[4] or ""
        if exclude_snacks and action == "code" and treat and treat != "🍝":
            continue
        crit = 1
        if len(row) >= 8 and row[7] is not None:
            try:
                crit = max(1, int(row[7]))
            except (TypeError, ValueError):
                crit = 1
        pure_xp = None
        if len(row) >= 9 and row[8] is not None and str(row[8]).strip():
            try:
                parsed_pure = int(row[8])
                if parsed_pure >= 0:
                    pure_xp = parsed_pure
            except (TypeError, ValueError):
                pass
        if require_pure and (pure_xp is None or pure_xp <= 0):
            continue
        out.append({
            "issue": issue,
            "login": row[1],
            "action": action,
            "xp": xp,
            "pure_xp": pure_xp,
            "treat": treat,
            "rank": row[5] or None,
            "when": _parse_ts(row[6]),
            "crit": crit,
        })
    return out


def load_recent_visits(limit=1000):
    """Return up to `limit` newest archived visits from Neon (including 0-XP visits), or None if unavailable."""
    cap = max(1, int(limit))
    results = wakatime_archive.query([
        *((sql, []) for sql in SCHEMA),
        ("""SELECT issue_number, login, action, xp, treat, rank, visited_at, crit, pure_xp
            FROM pet_visits
            WHERE xp ~ '^(0|[1-9][0-9]*)$'
            ORDER BY visited_at DESC, issue_number DESC
            LIMIT $1::integer""", [str(cap)]),
    ])
    if results is None:
        return None
    return _rows_to_visits(results[-1], min_xp=0)


def load_top_visits(limit=1000):
    """Return up to `limit` highest measured Pure-XP eligible archived visits from Neon (excluding legacy rows
    whose unboosted Pure XP is unknown), or None if unavailable."""
    cap = max(1, int(limit))
    results = wakatime_archive.query([
        *((sql, []) for sql in SCHEMA),
        ("""SELECT issue_number, login, action, xp, treat, rank, visited_at, crit, pure_xp
            FROM pet_visits
            WHERE xp ~ '^[1-9][0-9]*$'
              AND pure_xp ~ '^[1-9][0-9]*$'
              AND NOT (action = 'code' AND treat <> '' AND treat <> '🍝')
            ORDER BY length(pure_xp) DESC, pure_xp DESC,
                     length(xp) DESC, xp DESC,
                     visited_at ASC, issue_number ASC
            LIMIT $1::integer""", [str(cap)]),
    ])
    if results is None:
        return None
    return _rows_to_visits(results[-1], min_xp=1, exclude_snacks=True, require_pure=True)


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


def load_baselines():
    """Return private per-category activity high-water marks from Neon ({key: int}), or None if unavailable."""
    results = wakatime_archive.query([
        *((sql, []) for sql in SCHEMA),
        ("SELECT key, value FROM pet_baselines", []),
    ])
    if results is None:
        return None
    out = {}
    for row in results[-1]:
        if len(row) >= 2 and isinstance(row[0], str) and row[0]:
            try:
                out[row[0]] = max(0, int(row[1]))
            except (TypeError, ValueError):
                continue
    return out


def save_baselines(baselines):
    """Persist monotonic private per-category activity high-water marks to Neon."""
    clean = {
        str(k): max(0, int(v))
        for k, v in (baselines.items() if isinstance(baselines, dict) else ())
        if isinstance(k, str) and k and not isinstance(v, bool)
    }
    if not clean:
        return False
    results = wakatime_archive.query([
        *((sql, []) for sql in SCHEMA),
        (UPSERT_BASELINES, [json.dumps(clean)]),
    ])
    return results is not None


def flush_baselines(baselines_path):
    """Flush runner-local pet-baselines.json to Neon after publishing pet-output."""
    path = Path(baselines_path)
    if not path.exists():
        return False
    try:
        data = json.loads(path.read_text(encoding="utf8"))
    except (OSError, ValueError):
        return False
    return save_baselines(data)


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


def load_state(key):
    """Return a private JSON state dict from Neon (`pet_state`), or None if Neon is unavailable."""
    if not isinstance(key, str) or not key:
        return None
    results = wakatime_archive.query([
        *((sql, []) for sql in SCHEMA),
        ("SELECT value::text FROM pet_state WHERE key = $1::text", [key]),
    ])
    if results is None:
        return None
    rows = results[-1]
    if not rows or not rows[0] or not rows[0][0]:
        return {}
    try:
        parsed = json.loads(rows[0][0])
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def save_state(key, value):
    """Persist a private JSON state dict into Neon (`pet_state`)."""
    if not isinstance(key, str) or not key or not isinstance(value, dict):
        return False
    results = wakatime_archive.query([
        *((sql, []) for sql in SCHEMA),
        (UPSERT_STATE, [key, json.dumps(value, separators=(",", ":"))]),
    ])
    return results is not None


def flush_state(key, state_path):
    """Flush a runner-local private JSON file into Neon (`pet_state`) after publishing pet-output."""
    path = Path(state_path)
    if not path.exists():
        return False
    try:
        data = json.loads(path.read_text(encoding="utf8"))
    except (OSError, ValueError):
        return False
    return save_state(key, data)


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--flush":
        flush_queue(sys.argv[2])
        args = sys.argv[3:]
        for flag, fn in (("--baselines", flush_baselines), ("--merged", lambda p: flush_state("merged_others", p))):
            if flag in args:
                idx = args.index(flag)
                if idx + 1 < len(args):
                    fn(args[idx + 1])
