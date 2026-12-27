"""Keep every WakaTime day and all-time snapshot in Neon Postgres, so the card survives API gaps.

Talks to Neon's HTTP SQL endpoint (the one @neondatabase/serverless uses), so no driver is needed.
Everything is a no-op without DATABASE_URL, and a database error never breaks the card.
"""

import json
import math
import os
from datetime import date, timedelta
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

SCHEMA = [
    """CREATE TABLE IF NOT EXISTS wakatime_days (
         day date PRIMARY KEY, summary jsonb NOT NULL, fetched_at timestamptz NOT NULL DEFAULT now())""",
    """CREATE TABLE IF NOT EXISTS wakatime_snapshots (
         fetched_at timestamptz PRIMARY KEY DEFAULT clock_timestamp(), usable boolean NOT NULL,
         all_time_since_today jsonb NOT NULL, stats_all_time jsonb NOT NULL)""",
]
UPSERT_DAYS = """INSERT INTO wakatime_days (day, summary)
  SELECT (d->'range'->>'date')::date, d FROM jsonb_array_elements($1::jsonb) d WHERE d->'range'->>'date' IS NOT NULL
  ON CONFLICT (day) DO UPDATE SET summary = EXCLUDED.summary, fetched_at = now()"""
SNAPSHOT_RETENTION_DAYS = 7
PRUNE_SNAPSHOTS = f"""DELETE FROM wakatime_snapshots
  WHERE fetched_at < now() - interval '{SNAPSHOT_RETENTION_DAYS} days'
    AND fetched_at NOT IN (
      SELECT fetched_at FROM wakatime_snapshots WHERE usable ORDER BY fetched_at DESC LIMIT 5
    )
    AND fetched_at NOT IN (
      SELECT fetched_at FROM wakatime_snapshots
      WHERE NOT usable
        AND fetched_at > ALL (SELECT fetched_at FROM wakatime_snapshots WHERE usable ORDER BY fetched_at DESC LIMIT 1)
        AND jsonb_typeof(all_time_since_today->'total_seconds') = 'number'
      ORDER BY all_time_since_today->'total_seconds' DESC, fetched_at DESC LIMIT 1
    )"""


def endpoint():
    """(url, connection string) for Neon's HTTP SQL API, or None when no usable DATABASE_URL is set."""
    connection = (os.environ.get("DATABASE_URL") or "").strip()
    if not connection:
        return None
    host = urlparse(connection).hostname or ""
    if not host.endswith(".neon.tech"):  # the password travels in a header: only ever send it to Neon
        print("::warning::DATABASE_URL is not a Neon connection string; skipping the WakaTime archive.")
        return None
    return f"https://api.{host.split('.', 1)[1]}/sql", connection


def query(statements):
    """Run (sql, params) pairs in one transaction; return each result's rows (text values), or None on failure."""
    target = endpoint()
    if not target:
        return None
    url, connection = target
    body = {"queries": [{"query": sql, "params": params} for sql, params in statements]}
    request = Request(url, data=json.dumps(body).encode(), method="POST", headers={
        "Content-Type": "application/json", "Neon-Connection-String": connection,
        "Neon-Raw-Text-Output": "true", "Neon-Array-Mode": "true"})
    try:
        with urlopen(request, timeout=30) as response:
            return [result.get("rows") or [] for result in json.load(response)["results"]]
    except HTTPError as error:
        try:
            detail = json.load(error).get("message", "")[:200]
        except (ValueError, AttributeError):
            detail = ""
        print(f"::warning::WakaTime archive unavailable (HTTP {error.code}) {detail}".rstrip())
    except (URLError, TimeoutError, ValueError, KeyError, TypeError) as error:
        print(f"::warning::WakaTime archive unavailable ({type(error).__name__}).")
    return None


def remember(lifetime, stats, days, observed):
    """Store today's data; if WakaTime's all-time answer is half-calculated, return the last good one instead."""
    total = stats.get("total_seconds_including_other_language") or stats.get("total_seconds") or 0
    usable = (stats.get("status") == "ok" and stats.get("is_up_to_date") is not False
              and max(total, lifetime.get("total_seconds") or 0) >= observed)
    results = query([*((sql, []) for sql in SCHEMA), (UPSERT_DAYS, [json.dumps(days)]),
                     ("""SELECT all_time_since_today, stats_all_time FROM wakatime_snapshots
                         WHERE usable ORDER BY fetched_at DESC LIMIT 1""", []),
                     # Biggest incomplete lifetime since then; jsonb_typeof skips a cast whose error would sink the batch
                     ("""SELECT all_time_since_today FROM wakatime_snapshots
                         WHERE NOT usable AND fetched_at > ALL (SELECT fetched_at FROM wakatime_snapshots
                                                          WHERE usable ORDER BY fetched_at DESC LIMIT 1)
                           AND jsonb_typeof(all_time_since_today->'total_seconds') = 'number'
                         ORDER BY all_time_since_today->'total_seconds' DESC LIMIT 1""", []),
                     ("INSERT INTO wakatime_snapshots (usable, all_time_since_today, stats_all_time) "
                      "VALUES ($1::boolean, $2::jsonb, $3::jsonb)", [str(usable).lower(), json.dumps(lifetime), json.dumps(stats)]),
                     (PRUNE_SNAPSHOTS, [])])
    if results is None:
        return lifetime, stats
    previous, pending = results[len(SCHEMA) + 1], results[len(SCHEMA) + 2]
    print(f"::notice::WakaTime archive: saved {len(days)} recent days and an all-time snapshot "
          f"({'usable' if usable else 'incomplete'}).")
    if usable:
        return lifetime, stats
    # The all-time total only grows: show the biggest seen since the last usable answer (ties keep the saved one)
    lifetime = max([json.loads(rows[0][0]) for rows in (previous, pending) if rows] + [lifetime],
                   key=lambda answer: answer.get("total_seconds") or 0)
    if not previous:
        return lifetime, stats
    print("::notice::WakaTime all-time is still calculating; the card uses the last complete snapshot's stats "
          "and the biggest total seen since.")
    return lifetime, json.loads(previous[0][1])


def missing_ranges(first, last, limit=4, span=30):
    """Up to `limit` (start, end) runs of days in [first, last] that the archive lacks, each at most `span` days."""
    if first > last:
        return []
    results = query([*((sql, []) for sql in SCHEMA),
                     ("SELECT day FROM wakatime_days WHERE day BETWEEN $1::date AND $2::date",
                      [first.isoformat(), last.isoformat()])])
    if results is None:
        return []
    stored = {date.fromisoformat(row[0]) for row in results[-1]}
    ranges, start = [], None
    for offset in range((last - first).days + 2):
        day = first + timedelta(days=offset)
        if day <= last and day not in stored and start is None:
            start = day
        if start is not None and (day > last or day in stored or (day - start).days == span):
            ranges.append((start, day - timedelta(days=1)))
            start = day if day <= last and day not in stored else None
        if len(ranges) == limit:
            break
    return ranges


def store_days(days, start, end):
    if days and query([*((sql, []) for sql in SCHEMA), (UPSERT_DAYS, [json.dumps(days)])]) is not None:
        print(f"::notice::WakaTime archive: backfilled {len(days)} days ({start} to {end}).")


def recent_totals(days_back=355, today=None):
    """Return {YYYY-MM-DD: total_seconds} for the last `days_back` days (~50 weeks) from Neon, or {} if unavailable."""
    end = today or date.today()
    start = end - timedelta(days=max(1, int(days_back)) - 1)
    results = query([
        *((sql, []) for sql in SCHEMA),
        ("""SELECT day::text, summary->'grand_total'->>'total_seconds'
            FROM wakatime_days
            WHERE day BETWEEN $1::date AND $2::date
            ORDER BY day ASC""", [start.isoformat(), end.isoformat()]),
    ])
    if not results:
        return {}
    totals = {}
    for row in results[-1]:
        if len(row) < 2 or not row[0] or row[1] is None:
            continue
        try:
            secs = float(row[1])
        except (TypeError, ValueError, OverflowError):
            continue
        if math.isfinite(secs) and secs >= 0:
            totals[str(row[0])[:10]] = secs
    return totals
