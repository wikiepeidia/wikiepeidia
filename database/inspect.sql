-- =============================================================================
-- Neon Postgres Deep Inspection Pack for wikiepeidia/wikiepeidia
-- =============================================================================
-- Run individual sections in Neon Console -> SQL Editor (private).
-- WARNING: Sections 4 and 5 can inspect private repository names (`pet_state`)
-- or private WakaTime project names (`wakatime_days` / `wakatime_snapshots`).
-- Never paste raw output from Sections 4-5 into public issues or PR logs!
-- =============================================================================

-- -----------------------------------------------------------------------------
-- 1. Database Health, Version & Table Sizes (safe)
-- -----------------------------------------------------------------------------
SELECT
  version() AS postgres_version,
  current_database() AS db_name,
  pg_size_pretty(pg_database_size(current_database())) AS db_size,
  now() AT TIME ZONE 'UTC' AS utc_now;

SELECT
  c.relname AS table_name,
  GREATEST(c.reltuples::bigint, 0) AS est_rows,
  pg_size_pretty(pg_table_size(c.oid)) AS table_size,
  pg_size_pretty(pg_indexes_size(c.oid)) AS index_size,
  pg_size_pretty(pg_total_relation_size(c.oid)) AS total_size
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public' AND c.relkind = 'r'
ORDER BY pg_total_relation_size(c.oid) DESC, c.relname;

-- -----------------------------------------------------------------------------
-- 2. Schema Columns & Indexes (safe)
-- -----------------------------------------------------------------------------
SELECT
  table_name,
  ordinal_position AS pos,
  column_name,
  data_type,
  is_nullable,
  column_default
FROM information_schema.columns
WHERE table_schema = 'public'
ORDER BY table_name, ordinal_position;

SELECT
  tablename AS table_name,
  indexname AS index_name,
  indexdef
FROM pg_indexes
WHERE schemaname = 'public'
ORDER BY tablename, indexname;

-- -----------------------------------------------------------------------------
-- 3. Pet Visits & Leaderboard Deep Checks (public data)
-- -----------------------------------------------------------------------------
-- Summary & Pure XP coverage
SELECT
  COUNT(*) AS total_visits,
  COUNT(*) FILTER (WHERE pure_xp ~ '^(0|[1-9][0-9]*)$') AS with_pure_xp,
  COUNT(*) FILTER (WHERE pure_xp IS NULL OR pure_xp = '') AS missing_pure_xp,
  COUNT(*) FILTER (WHERE crit > 1) AS crit_visits,
  MIN(visited_at) AS first_visit_utc,
  MAX(visited_at) AS latest_visit_utc
FROM pet_visits;

-- Latest 25 visits
SELECT issue_number, login, action, rank, crit, xp, pure_xp, treat, visited_at
FROM pet_visits
ORDER BY visited_at DESC, issue_number DESC
LIMIT 25;

-- Top 25 visits by Pure XP (arbitrary-precision numeric sort, matching leaderboard)
SELECT issue_number, login, action, rank, crit, pure_xp, xp, treat, visited_at
FROM pet_visits
WHERE xp ~ '^[1-9][0-9]*$' AND pure_xp ~ '^[1-9][0-9]*$'
  AND NOT (action = 'code' AND treat <> '' AND treat <> '🍝')
ORDER BY length(pure_xp) DESC, pure_xp DESC, length(xp) DESC, xp DESC, visited_at ASC
LIMIT 25;

-- Per-visitor activity breakdown & crit distribution
SELECT
  lower(login) AS visitor,
  COUNT(*) AS visits,
  COUNT(*) FILTER (WHERE crit > 1) AS crits,
  MAX(crit) AS best_crit,
  MIN(visited_at) AS first_seen,
  MAX(visited_at) AS last_seen
FROM pet_visits
GROUP BY lower(login)
ORDER BY visits DESC, last_seen DESC
LIMIT 30;

SELECT crit, COUNT(*) AS hits
FROM pet_visits
GROUP BY crit
ORDER BY crit DESC;

-- -----------------------------------------------------------------------------
-- 4. Pet Baselines & Private State (PRIVATE NEON CONSOLE ONLY!)
-- -----------------------------------------------------------------------------
SELECT key, value
FROM pet_baselines
ORDER BY key;

-- Safe metadata overview of pet_state (keys, sizes, counts — no repo names)
SELECT
  key,
  pg_size_pretty(pg_column_size(value)::bigint) AS json_size,
  value->>'owner' AS owner,
  CASE WHEN jsonb_typeof(value->'oids') = 'array' THEN jsonb_array_length(value->'oids') END AS oid_count,
  CASE WHEN jsonb_typeof(value->'repos') = 'object' THEN (SELECT COUNT(*) FROM jsonb_object_keys(value->'repos')) END AS repo_count
FROM pet_state
ORDER BY key;

-- Deep inspection of private merged-PR scan state (NEVER share publicly!)
-- SELECT key, jsonb_pretty(value) FROM pet_state WHERE key = 'merged_others';

-- -----------------------------------------------------------------------------
-- 5. WakaTime Archive & Gap Detection (PRIVATE NEON CONSOLE FOR RAW JSON!)
-- -----------------------------------------------------------------------------
-- Date coverage & missing-day count
SELECT
  COUNT(*) AS stored_days,
  MIN(day) AS first_day,
  MAX(day) AS last_day,
  CASE WHEN COUNT(*) > 0 THEN (MAX(day) - MIN(day) + 1) - COUNT(*) ELSE 0 END AS missing_days,
  MAX(fetched_at) AS latest_fetch_utc
FROM wakatime_days;

-- List exact missing dates in wakatime_days (up to 60 most recent gaps)
WITH bounds AS (
  SELECT MIN(day) AS first_day, MAX(day) AS last_day FROM wakatime_days
)
SELECT gs::date AS missing_day
FROM bounds, generate_series(bounds.first_day, bounds.last_day, interval '1 day') AS gs
LEFT JOIN wakatime_days wd ON wd.day = gs::date
WHERE bounds.first_day IS NOT NULL AND wd.day IS NULL
ORDER BY missing_day DESC
LIMIT 60;

-- Usable vs incomplete all-time snapshots
SELECT
  usable,
  COUNT(*) AS snapshots,
  MIN(fetched_at) AS first_snapshot_utc,
  MAX(fetched_at) AS latest_snapshot_utc
FROM wakatime_snapshots
GROUP BY usable
ORDER BY usable DESC;

-- Latest 15 snapshots (totals only, safe)
SELECT
  fetched_at,
  usable,
  all_time_since_today->>'text' AS lifetime_text,
  CASE WHEN jsonb_typeof(all_time_since_today->'total_seconds') = 'number'
       THEN (all_time_since_today->>'total_seconds')::numeric END AS lifetime_seconds,
  stats_all_time->>'status' AS stats_status,
  stats_all_time->>'is_up_to_date' AS up_to_date
FROM wakatime_snapshots
ORDER BY fetched_at DESC
LIMIT 15;
