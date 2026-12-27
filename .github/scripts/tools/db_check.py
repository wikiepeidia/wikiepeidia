"""Read-only, public-log-safe Neon Postgres health & schema inspector (manual CI tool).

Reuses metrics.wakatime_archive.query() so zero extra DB drivers are required.
Never prints DATABASE_URL, never runs arbitrary SQL, and never dumps private JSON
columns (`pet_state.value`, `wakatime_days.summary`, or `wakatime_snapshots` blobs).
"""

import os
from pathlib import Path
import sys
import time

_SCRIPTS = str(Path(__file__).resolve().parents[1])
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

from metrics import wakatime_archive  # noqa: E402

OVERVIEW_QUERIES = [
    ("SELECT version(), current_database(), pg_size_pretty(pg_database_size(current_database())), "
     "to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS')", []),
    ("SELECT c.relname, GREATEST(c.reltuples::bigint, 0), pg_size_pretty(pg_table_size(c.oid)), "
     "pg_size_pretty(pg_indexes_size(c.oid)), pg_size_pretty(pg_total_relation_size(c.oid)) "
     "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
     "WHERE n.nspname = 'public' AND c.relkind = 'r' "
     "ORDER BY pg_total_relation_size(c.oid) DESC, c.relname", []),
    ("SELECT table_name, column_name, data_type, is_nullable, COALESCE(column_default, '') "
     "FROM information_schema.columns WHERE table_schema = 'public' "
     "ORDER BY table_name, ordinal_position", []),
    ("SELECT tablename, indexname, indexdef FROM pg_indexes WHERE schemaname = 'public' "
     "ORDER BY tablename, indexname", []),
]

SAFE_TABLE_QUERIES = {
    "pet_visits": (
        "SELECT COUNT(*), "
        "COUNT(*) FILTER (WHERE pure_xp ~ '^(0|[1-9][0-9]*)$'), "
        "COUNT(*) FILTER (WHERE pure_xp IS NULL OR pure_xp = ''), "
        "COUNT(*) FILTER (WHERE crit > 1), "
        "COALESCE(to_char(MIN(visited_at) AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI'), '—'), "
        "COALESCE(to_char(MAX(visited_at) AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI'), '—') "
        "FROM pet_visits"
    ),
    "pet_baselines": (
        "SELECT COUNT(*), COALESCE(SUM(value), 0), COALESCE(MIN(key), '—'), COALESCE(MAX(key), '—') "
        "FROM pet_baselines"
    ),
    "pet_state": (
        "SELECT key, pg_size_pretty(pg_column_size(value)::bigint), "
        "COALESCE(CASE WHEN jsonb_typeof(value->'oids') = 'array' THEN jsonb_array_length(value->'oids')::text END, '—'), "
        "COALESCE(CASE WHEN jsonb_typeof(value->'repos') = 'object' "
        "THEN (SELECT COUNT(*)::text FROM jsonb_object_keys(value->'repos')) END, '—') "
        "FROM pet_state ORDER BY key"
    ),
    "wakatime_days": (
        "SELECT COUNT(*), COALESCE(MIN(day)::text, '—'), COALESCE(MAX(day)::text, '—'), "
        "CASE WHEN COUNT(*) > 0 THEN ((MAX(day) - MIN(day) + 1) - COUNT(*))::text ELSE '0' END, "
        "COALESCE(to_char(MAX(fetched_at) AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI'), '—') "
        "FROM wakatime_days"
    ),
    "wakatime_snapshots": (
        "SELECT COUNT(*), "
        "COUNT(*) FILTER (WHERE usable), "
        "COUNT(*) FILTER (WHERE NOT usable), "
        "COALESCE(to_char(MIN(fetched_at) AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI'), '—'), "
        "COALESCE(to_char(MAX(fetched_at) AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI'), '—') "
        "FROM wakatime_snapshots"
    ),
}

EXPECTED_TABLES = tuple(SAFE_TABLE_QUERIES)


def _cell(value):
    return str(value if value is not None else "—").replace("\r", " ").replace("\n", " ").replace("|", "\\|")


def _table(headers, rows):
    if not rows:
        return "_No rows._"
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    lines.extend("| " + " | ".join(_cell(v) for v in row) + " |" for row in rows)
    return "\n".join(lines)


def build_report(overview, detail_by_table, elapsed_ms):
    meta = overview[0][0] if overview[0] else ["unknown", "unknown", "unknown", "unknown"]
    pg_ver = str(meta[0]).split(",")[0]
    tables, columns, indexes = overview[1], overview[2], overview[3]
    present = {row[0] for row in tables if row}
    missing = [name for name in EXPECTED_TABLES if name not in present]

    parts = [
        "## Neon Postgres Health & Schema Check",
        "",
        f"- **Status:** Connected ({elapsed_ms:.0f} ms)",
        f"- **Server:** `{_cell(pg_ver)}`",
        f"- **Database:** `{_cell(meta[1])}` · **Total size:** `{_cell(meta[2])}` · **UTC:** `{_cell(meta[3])}`",
        f"- **Expected tables:** {len(EXPECTED_TABLES) - len(missing)}/{len(EXPECTED_TABLES)} present"
        + (f" (missing: {', '.join(f'`{m}`' for m in missing)})" if missing else ""),
        "",
        "### Tables & Disk Usage",
        _table(["Table", "Est. rows", "Table size", "Index size", "Total size"], tables),
        "",
        "### Safe Table Health (No Private JSON Dumped)",
    ]

    if "pet_visits" in detail_by_table and detail_by_table["pet_visits"]:
        r = detail_by_table["pet_visits"][0]
        parts += [
            "#### `pet_visits`",
            _table(["Total", "With Pure XP", "Missing Pure XP", "Crits (>×1)", "First (UTC)", "Latest (UTC)"], [r]),
            "",
        ]
    if "pet_baselines" in detail_by_table and detail_by_table["pet_baselines"]:
        r = detail_by_table["pet_baselines"][0]
        parts += [
            "#### `pet_baselines`",
            _table(["Keys", "Sum of counters", "First key", "Last key"], [r]),
            "",
        ]
    if "pet_state" in detail_by_table:
        parts += [
            "#### `pet_state` (metadata only — private repo names redacted)",
            _table(["Key", "JSON size", "OID count", "Tracked repos"], detail_by_table["pet_state"]),
            "",
        ]
    if "wakatime_days" in detail_by_table and detail_by_table["wakatime_days"]:
        r = detail_by_table["wakatime_days"][0]
        parts += [
            "#### `wakatime_days`",
            _table(["Stored days", "First day", "Last day", "Missing-day gaps", "Latest fetch (UTC)"], [r]),
            "",
        ]
    if "wakatime_snapshots" in detail_by_table and detail_by_table["wakatime_snapshots"]:
        r = detail_by_table["wakatime_snapshots"][0]
        parts += [
            "#### `wakatime_snapshots`",
            _table(["Total", "Usable", "Incomplete", "First (UTC)", "Latest (UTC)"], [r]),
            "",
        ]

    parts += [
        "### Schema (`information_schema.columns`)",
        _table(["Table", "Column", "Type", "Nullable", "Default"], columns),
        "",
        "### Indexes (`pg_indexes`)",
        _table(["Table", "Index", "Definition"], indexes),
        "",
        "> For deep private inspection (raw `pet_state` or WakaTime project details), run `database/inspect.sql` inside the private Neon Console SQL Editor.",
    ]
    return "\n".join(parts) + "\n"


def run_check(query_fn=None, endpoint_fn=None):
    ep = (endpoint_fn or wakatime_archive.endpoint)()
    if not ep:
        return None, "DATABASE_URL is missing or not a valid *.neon.tech connection string."
    qfn = query_fn or wakatime_archive.query
    started = time.monotonic()
    overview = qfn(OVERVIEW_QUERIES)
    if overview is None or len(overview) < len(OVERVIEW_QUERIES):
        return None, "Neon HTTP SQL overview query failed (check DATABASE_URL and Neon availability)."
    present = [row[0] for row in overview[1] if row and row[0] in SAFE_TABLE_QUERIES]
    detail_by_table = {}
    if present:
        details = qfn([(SAFE_TABLE_QUERIES[name], []) for name in present])
        if details is None or len(details) < len(present):
            return None, "Neon HTTP SQL table-health query failed."
        detail_by_table = dict(zip(present, details))
    elapsed_ms = (time.monotonic() - started) * 1000.0
    return build_report(overview, detail_by_table, elapsed_ms), None


def main():
    report, err = run_check()
    if err:
        print(f"::error::{err}")
        return 1
    print(report)
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with Path(summary_path).open("a", encoding="utf8") as fh:
            fh.write(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
