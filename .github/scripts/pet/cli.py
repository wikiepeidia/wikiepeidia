"""CI-only pet.yml orchestrator: loads saved pet state, processes owner activity & visitor issues, writes outputs."""

import json
import math
import os
import subprocess
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path

_SCRIPTS = str(Path(__file__).resolve().parents[1])
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

from metrics import core  # noqa: E402
from pet import archive as pet_archive  # noqa: E402
from pet import card as pet_card  # noqa: E402
from pet import github as pet_github  # noqa: E402
from pet import lines as pet_lines  # noqa: E402
from pet import bignum, rules, stages, store  # noqa: E402

OUTPUT_REF = "refs/remotes/origin/pet-output"
STATE_PATH = Path("images/pet.json")
LEADERBOARD_PATH = Path("images/pet-leaderboard.json")
LEADERBOARD_ALL_PATH = Path("images/pet-leaderboard-all.json")
LINES_CACHE_PATH = Path("images/pet-lines-cache.json")
BASELINES_PATH = Path("pet-baselines.json")
MERGED_STATE_PATH = Path("pet-merged-state.json")
SVG_PATH = Path("images/pet.svg")
ISSUES_PATH = Path("pet-issues.json")
ISSUE_LIMIT = 100
REPLIES_PATH = Path("pet-replies.json")
FULL_BUDGET, QUICK_BUDGET = 120, 240


def _git_show(path):
    blob = subprocess.run(["git", "show", f"{OUTPUT_REF}:{path.as_posix()}"], capture_output=True)
    return blob.stdout if blob.returncode == 0 else None


def _load_saved_inputs(now):
    raw_state = _git_show(STATE_PATH)
    loaded_state = json.loads(raw_state) if raw_state else None
    state = store.hydrate_state(loaded_state)
    if isinstance(loaded_state, dict) and "top" not in loaded_state:
        state["top"] = store._seed_top(loaded_state)
    state["top"] = store._seed_top(state)
    state["lines"] = rules._clean_lines(state.get("lines"))
    if "badges" in state:
        cleaned = rules._clean_badges(state.get("badges"))
        if cleaned:
            state["badges"] = cleaned
        else:
            state.pop("badges", None)
    pending_archive = [v for v in (state.get("archive_queue") or []) if isinstance(v, dict) and v.get("issue") is not None]
    if pending_archive and pet_archive is not None and pet_archive.record_visits(pending_archive):
        pending_archive = []
    lb_bytes = _git_show(LEADERBOARD_ALL_PATH) or _git_show(LEADERBOARD_PATH)
    lb_raw = lb_bytes.decode("utf8", "ignore") if lb_bytes else None
    leaderboard = store.load_leaderboard(lb_raw, fallback_recent=state.get("recent"))
    saved_recent, saved_top = store.load_visit_lists(lb_raw, fallback_recent=state.get("recent"), fallback_top=state.get("top"))
    has_activity = any(state.get("seen") or ()) or state["last_fed"] is not None or state["plays"] or state["feeds"]
    if has_activity and rules._clean_day(state.get("active_day")) is None and not rules._clean_decay(state.get("decay")):
        state["active_day"] = rules.utc_day(now)
    return state, pending_archive, leaderboard, saved_recent, saved_top


def _scan_lines_and_badges(state, owner, lines_reader, badges_reader):
    if badges_reader is not None:
        live_badges = badges_reader(owner)
        if live_badges is not None:
            cleaned = rules._clean_badges(live_badges)
            if cleaned:
                state["badges"] = cleaned
            else:
                state.pop("badges", None)
    lines_cache, lines_grew, active_repos, prev_extras_count, prev_extras_schema, scanned_extras, merged_stamps, merged_state = (
        None, False, [], None, None, {}, [], None
    )
    if lines_reader is None:
        return lines_cache, lines_grew, active_repos, prev_extras_count, prev_extras_schema, scanned_extras, merged_stamps, merged_state
    cache_raw = _git_show(LINES_CACHE_PATH)
    prev_cache = None
    if cache_raw:
        try:
            prev_cache = json.loads(cache_raw)
        except ValueError:
            prev_cache = None
    prev_extras_count = rules._cache_extras_count(prev_cache)
    prev_extras_schema = prev_cache.get("extras_schema") if isinstance(prev_cache, dict) else None
    if lines_reader is pet_lines.fetch_code_lines:
        scan_kwargs = {"repo_out": active_repos, "extras_out": scanned_extras, "merged_others_out": merged_stamps}
        loaded_ms = pet_archive.load_state("merged_others") if pet_archive is not None else None
        if isinstance(loaded_ms, dict):
            merged_state = dict(loaded_ms)
            scan_kwargs["merged_state"] = merged_state
        scanned = lines_reader(owner, prev_cache, **scan_kwargs)
    else:
        scanned = lines_reader(owner, prev_cache)
    if scanned is not None:
        new_lines, lines_cache = scanned
        new_add, new_del = rules._clean_lines(new_lines)
        old_add, old_del = state["lines"]
        if isinstance(lines_cache, dict) and lines_cache.get("done") and lines_cache.get("version") != state.get("lines_version"):
            state["lines"], state["lines_version"] = [new_add, new_del], lines_cache["version"]
        else:
            state["lines"] = [max(old_add, new_add), max(old_del, new_del)]
        lines_grew = (old_add + old_del > 0) and (state["lines"][0] > old_add or state["lines"][1] > old_del)
    elif prev_cache is not None:
        lines_cache, merged_state = prev_cache, None
    else:
        merged_state = None
    return lines_cache, lines_grew, active_repos, prev_extras_count, prev_extras_schema, scanned_extras, merged_stamps, merged_state


def _make_bonus_lookup(contrib_reader, owner, today):
    contrib_data = None
    if contrib_reader is not None:
        try:
            contrib_data = contrib_reader(owner, datetime.fromtimestamp(today * rules.DAY, timezone.utc).date())
        except Exception as error:
            print(f"::warning::Couldn't evaluate contribution momentum for Pet boost ({type(error).__name__}).")
    cache = {}

    def bonus_for(day_index):
        if contrib_data is None:
            return 0
        if day_index not in cache:
            if isinstance(contrib_data, dict):
                cache[day_index] = rules.contrib_boost_bonus(contrib_data)
            elif (isinstance(contrib_data, (tuple, list)) and len(contrib_data) == 2
                  and isinstance(contrib_data[0], dict) and isinstance(contrib_data[1], date)):
                try:
                    as_of = datetime.fromtimestamp(day_index * rules.DAY, timezone.utc).date()
                except (OverflowError, OSError, ValueError):
                    cache[day_index] = 0
                else:
                    cache[day_index] = rules.contrib_boost_bonus(core.contribution_metrics(contrib_data[0], contrib_data[1], as_of))
            else:
                cache[day_index] = 0
        return cache[day_index]

    return contrib_data, bonus_for


def _settle_extras_and_actions(state, mine, owner, now, lines_cache, prev_extras_count, scanned_extras,
                               actions_reader, prev_checked, active_repos, *, sweep_lv=None, prev_extras_schema=None):
    base_lv = stages.level(state["xp"]) if sweep_lv is None else sweep_lv
    extras_total, pending_baselines = 0, None
    if isinstance(lines_cache, dict):
        cur_extras_count = rules._cache_extras_count(lines_cache)
        cur_extras_schema = rules._clean_count(lines_cache.get("extras_schema"))
        schema_changed = prev_extras_count is not None and cur_extras_schema > rules._clean_count(prev_extras_schema)
        if mine is not None and cur_extras_count is not None:
            neon_baselines = pet_archive.load_baselines() if (scanned_extras and pet_archive is not None) else None
            if neon_baselines is not None and scanned_extras:
                if neon_baselines:
                    delta = {k: v for k, cur in scanned_extras.items()
                             if k in neon_baselines
                             and (v := max(0, rules._clean_count(cur) - rules._clean_count(neon_baselines[k]))) > 0}
                else:
                    delta = 0 if schema_changed else max(0, sum(rules._clean_count(v) for v in scanned_extras.values()) - (prev_extras_count or 0))
                pending_baselines = {k: max(rules._clean_count(neon_baselines.get(k)), rules._clean_count(cur))
                                     for k, cur in scanned_extras.items()}
            else:
                # Privacy-safe fallback when Neon per-category baselines are absent: uses generic aggregate roll (3-10)
                # and skips one rollout sweep on schema_changed so historical counts aren't paid as phantom deltas.
                delta = 0 if schema_changed else max(0, cur_extras_count - (prev_extras_count or 0))
            if delta:
                extras_total = rules.grow_extras(state, delta, mine[1], now=now, lv=base_lv)
        elif mine is None:
            lines_cache = dict(lines_cache)
            lines_cache.pop("extras", None)
            if prev_extras_count is not None:
                lines_cache["extras_count"] = prev_extras_count
            else:
                lines_cache.pop("extras_count", None)
            if prev_extras_schema is not None:
                lines_cache["extras_schema"] = prev_extras_schema
            else:
                lines_cache.pop("extras_schema", None)
    action_xp, action_crit = 0, None
    if mine and actions_reader is not None:
        now_stamp = time.strftime(rules.STAMP, time.gmtime(now))
        actions_since = state.get("actions_checked") or prev_checked
        if actions_since:
            state["actions_checked"] = actions_since
            since_ts = rules.stamp_time(actions_since)
            if since_ts <= now:
                window_since = time.strftime(rules.STAMP, time.gmtime(now - 7 * rules.DAY)) if now - since_ts > 7 * rules.DAY else actions_since
                if actions_reader is pet_lines.fetch_action_runs:
                    raw_cp = state.get("actions_checkpoints")
                    cp_map = {str(k): str(v) for k, v in raw_cp.items() if isinstance(k, str) and isinstance(v, str)} if isinstance(raw_cp, dict) else {}
                    found_runs = actions_reader(owner, window_since, now_stamp, repos=active_repos or None, checkpoints=cp_map)
                    if found_runs is not None:
                        if cp_map:
                            state["actions_checkpoints"] = dict(sorted(cp_map.items(), key=lambda kv: rules.stamp_time(kv[1]), reverse=True)[:30])
                        else:
                            state.pop("actions_checkpoints", None)
                else:
                    found_runs = actions_reader(owner, window_since, now_stamp)
                if found_runs is not None:
                    paid = max(0, int(found_runs))
                    if paid > 0:
                        action_xp, action_crit, _ = rules.grow_actions(state, paid, mine[1], now=now, lv=base_lv)
                    state["actions_checked"] = now_stamp
                elif now - since_ts >= 7 * rules.DAY:
                    state["actions_checked"] = now_stamp
                    state.pop("actions_checkpoints", None)
        else:
            state["actions_checked"] = now_stamp
    return lines_cache, extras_total, pending_baselines, action_xp, action_crit


def main(stats=pet_github.fetch_stats, clock=time.monotonic, since=None, now=None, lines=None, code=None,
         actions=None, badges=None, contrib=None):
    now, started = int(time.time()) if now is None else int(now), clock()
    state, pending_archive, leaderboard, saved_recent, saved_top = _load_saved_inputs(now)
    neon_recent = pet_archive.load_recent_visits(store.LEADERBOARD_LIMIT) if pet_archive is not None else None
    neon_top = pet_archive.load_top_visits(store.LEADERBOARD_LIMIT) if pet_archive is not None else None
    owner = os.environ.get("GITHUB_REPOSITORY_OWNER", "wikiepeidia")
    is_live = stats is pet_github.fetch_stats
    lines_reader = lines if lines is not None else (pet_lines.fetch_code_lines if is_live else None)
    actions_reader = actions if actions is not None else (pet_lines.fetch_action_runs if is_live else None)
    badges_reader = badges if badges is not None else (pet_lines.fetch_badges if is_live else None)
    contrib_reader = contrib if contrib is not None else (pet_lines.fetch_contrib_history if is_live else None)
    eat = code if code is not None else (pet_github.code_lines if is_live else None)

    lines_cache, lines_grew, active_repos, prev_extras_count, prev_extras_schema, scanned_extras, merged_stamps, merged_state = (
        _scan_lines_and_badges(state, owner, lines_reader, badges_reader)
    )
    mine = stats(owner)
    if not mine:
        merged_state, merged_stamps = None, []
    if mine and isinstance(lines_cache, dict):
        owner_counts = list(mine[2])
        all_commits = len(lines_cache.get("oids") or ())
        all_stars = rules._clean_lines([lines_cache.get("stars", 0), 0])[0]
        if all_commits > owner_counts[0] or all_stars > owner_counts[4]:
            owner_counts[0] = max(owner_counts[0], all_commits)
            owner_counts[4] = max(owner_counts[4], all_stars)
            mine = (core.readme_rank(*owner_counts), core.rank_score(*owner_counts), owner_counts, *mine[3:])

    grown, today = 0, rules.utc_day(now)
    contrib_data, bonus_for = _make_bonus_lookup(contrib_reader, owner, today)
    reviews, owner_days, owner_day, prev_checked = {}, set(), today, state.get("checked")
    if mine:
        checked, stamp, new_reviews = state.get("checked"), time.strftime(rules.STAMP, time.gmtime(now)), None
        if checked and state.get("seen"):
            new_reviews = (since(owner, checked, stamp) if since
                           else pet_github.reviews_since(owner, checked, stamp, by_day=reviews, active_days=owner_days))
        if checked and state.get("seen") and new_reviews is None and now - rules.stamp_time(checked) < 360 * rules.DAY:
            new_reviews, stamp = 0, checked
        elif checked and rules.stamp_time(checked) > now:
            stamp = checked
        state.update(owner=owner, rank=mine[0], score=mine[1], checked=stamp)
        seen = state.get("seen") or [0] * len(rules.ACTIVITY_XP)
        cal_grew = any(mine[2][i] > seen[i] for i in (0, 1, 2))
        social_grew = any(mine[2][i] > seen[i] for i in (4, 5))
        last_active = rules._clean_day(state.get("active_day"))
        cal_days = sorted(d for d in owner_days if d <= today)
        new_cal_days = [d for d in cal_days if last_active is None or d > last_active]
        if cal_grew and new_cal_days:
            owner_day = new_cal_days[0]
            for extra_day in new_cal_days[1:]:
                reviews.setdefault(extra_day, 0)
        elif cal_grew and not social_grew and cal_days:
            owner_day = cal_days[-1]
        if social_grew and owner_day != today:
            reviews.setdefault(today, 0)
        reviews[owner_day] = reviews.get(owner_day, 0) if reviews else new_reviews

    merged_other_days = set()
    if mine and merged_stamps:
        prev_ts = rules.stamp_time(prev_checked) if prev_checked else float("inf")
        for item in merged_stamps:
            iso, is_new = (item[1], bool(item[2])) if isinstance(item, (tuple, list)) and len(item) >= 3 else (item, False)
            ts = rules.stamp_time(iso)
            if math.isfinite(ts) and ts <= now and ((is_new and ts >= now - 7 * rules.DAY) or (math.isfinite(prev_ts) and ts > prev_ts)):
                day = rules.utc_day(ts)
                merged_other_days.add(day)
                reviews.setdefault(day, 0)

    issues = json.loads(ISSUES_PATH.read_text(encoding="utf8")) if ISSUES_PATH.exists() else []
    replies, visitors, codes, answered, paid_visits, new_recent, new_top = [], {}, {}, state.get("answered", []), [], [], []
    events = [(day, 0, None) for day in reviews]
    for issue in issues:
        created = rules.stamp_time(issue.get("createdAt"))
        visited = min(created, now) if math.isfinite(created) else now
        events.append((rules.utc_day(visited), issue["number"], (issue, visited)))

    day_lv = {}
    for day, _, visit in sorted(events):
        day_bonus = bonus_for(day)
        if visit is None:
            counts = mine[2] if day == owner_day else state.get("seen") or mine[2]
            if day == owner_day or reviews[day]:
                owner_lv = day_lv.setdefault(day, stages.level(state["xp"]))
                day_grown = rules.grow(state, counts, mine[1], reviews[day], now=day * rules.DAY,
                                       boost_bonus=day_bonus, lv=owner_lv)
                grown += day_grown
                if day_grown == 0 and day in merged_other_days:
                    rules.record_activity(state, day * rules.DAY, boost_bonus=day_bonus)
            else:
                rules.record_activity(state, day * rules.DAY, boost_bonus=day_bonus)
            continue
        issue, visited = visit
        command = rules.COMMAND.match(issue["title"])
        closed = issue.get("state") == "CLOSED"
        replied = closed and any(isinstance(c, dict) and (c.get("author") or {}).get("login") == rules.BOT for c in issue.get("comments") or ())
        if command and replied:
            continue
        if command and issue["number"] in answered:
            if not closed:
                replies.append([issue["number"], "This visit was already counted. Thanks for stopping by!"])
        elif command:
            login, (action, word) = issue["author"]["login"], rules.read_command(command[1])
            if not action and closed or login == owner and (len(command[1].split()) > 3 or not action and len(word.split()) > 2):
                continue
            if action in rules.ACTIONS and login not in visitors:
                if login.lower() == owner.lower():
                    visitors[login] = mine
                else:
                    spent = clock() - started
                    if spent < QUICK_BUDGET:
                        visitors[login] = stats(login, full=spent < FULL_BUDGET)
                    else:
                        print(f"::warning::Out of lookup time ({spent:.0f}s); @{login} gets base XP.")
                        visitors[login] = None
            if action == "code" and login not in codes:
                codes[login] = eat(login) if eat and clock() - started < QUICK_BUDGET else None
            visits_before = state["feeds"] + state["plays"]
            reply = store.apply(state, login, action or word, visited, visitors.get(login), codes.get(login),
                                owner=owner, boost_bonus=day_bonus)
            replies.append([issue["number"], f"🤭 Reading `pet: {word}` as `pet: {action}`. {reply}" if action and word else reply])
            if action:
                answered.append(issue["number"])
            if state["feeds"] + state["plays"] > visits_before and state.get("recent"):
                entry = state["recent"][0]
                xp = rules._clean_xp(entry[4], allow_zero=True) if len(entry) >= 6 else None
                if xp is not None:
                    if xp > 0:
                        store.record_leaderboard(leaderboard, entry[0], xp, entry[2], entry[3])
                    crit_val = rules._clean_crit(entry[6]) if len(entry) > 6 else 1
                    pure_val = store._entry_pure_xp(entry)
                    visit_rec = {"issue": issue["number"], "login": entry[0], "action": entry[1], "when": int(entry[2]),
                                 "rank": entry[3], "xp": xp, "pure_xp": pure_val, "treat": entry[5], "crit": crit_val}
                    new_recent.append(visit_rec)
                    if store._is_top_eligible(visit_rec) and not (action == "code" and codes.get(login) is None):
                        new_top.append(visit_rec)
                    paid_visits.append({"issue": issue["number"], "login": entry[0], "action": entry[1], "xp": bignum.to_text(xp),
                                        "pure_xp": "" if pure_val is None else bignum.to_text(pure_val), "treat": entry[5], "rank": entry[3],
                                        "visited_at": time.strftime(rules.STAMP, time.gmtime(int(entry[2]))), "crit": crit_val})

    if lines_grew:
        rules.record_activity(state, today * rules.DAY, boost_bonus=bonus_for(today))
    if rules._clean_day(state.get("active_day")) == today and contrib_data is not None:
        rules.record_activity(state, today * rules.DAY, boost_bonus=bonus_for(today))

    lines_cache, extras_total, pending_baselines, action_xp, action_crit = _settle_extras_and_actions(
        state, mine, owner, now, lines_cache, prev_extras_count, scanned_extras, actions_reader, prev_checked, active_repos,
        sweep_lv=day_lv.get(today), prev_extras_schema=prev_extras_schema,
    )
    # Prune stale cooldowns only past BOTH the 7-day closed-issue window AND the oldest open issue (prevents old-open-issue title-edit bypass)
    if "cooldowns" in state and len(issues) < ISSUE_LIMIT:
        open_times = [rules.stamp_time(i.get("createdAt")) for i in issues if i.get("state") != "CLOSED"]
        finite_open = [t for t in open_times if math.isfinite(t)]
        cutoff = min([now - 7 * rules.DAY, *finite_open])
        if not rules.cooldowns(state, cutoff):
            state.pop("cooldowns", None)
    still_open = {issue["number"] for issue in issues} if len(issues) < ISSUE_LIMIT else set(answered)
    state["answered"] = [n for n in answered[:-200] if n in still_open] + answered[-200:]
    if state.get("seen"):
        state["board"] = rules.board(state["rank"], state["score"], state["seen"], state["xp"],
                                     rules.current_decay(state, now), state.get("lines"), owner_visit=True, badges=state.get("badges"))
    seen_issues = {v["issue"] for v in pending_archive}
    for visit in paid_visits:
        if visit["issue"] not in seen_issues:
            pending_archive.append(visit)
            seen_issues.add(visit["issue"])
    if not os.environ.get("DATABASE_URL") and len(pending_archive) > store.ARCHIVE_QUEUE_UNCONFIGURED_LIMIT:
        pending_archive = pending_archive[-store.ARCHIVE_QUEUE_UNCONFIGURED_LIMIT:]
    if pending_archive:
        state["archive_queue"] = pending_archive
    else:
        state.pop("archive_queue", None)

    pooled = store.merge_visits(saved_recent, saved_top, neon_recent or (), neon_top or (),
                                state.get("recent") or (), state.get("top") or (), new_recent, new_top)
    recent_visits = store.sort_recent_visits(pooled, limit=store.LEADERBOARD_LIMIT)
    top_visits = store.sort_top_visits(pooled, limit=store.LEADERBOARD_LIMIT)

    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(store.serialize_state(state)) + "\n", encoding="utf8")
    LEADERBOARD_ALL_PATH.write_text(json.dumps(store.dump_leaderboard(leaderboard, now, limit=None, top_visits=top_visits, recent_visits=recent_visits, include_issue=True), separators=(",", ":")) + "\n", encoding="utf8")
    LEADERBOARD_PATH.write_text(json.dumps(store.dump_leaderboard(leaderboard, now, limit=store.LEADERBOARD_LIMIT, top_visits=top_visits, recent_visits=recent_visits), separators=(",", ":")) + "\n", encoding="utf8")
    if lines_cache is not None:
        LINES_CACHE_PATH.write_text(json.dumps(lines_cache, separators=(",", ":")) + "\n", encoding="utf8")
    if pending_baselines:
        BASELINES_PATH.write_text(json.dumps(pending_baselines, separators=(",", ":")) + "\n", encoding="utf8")
    elif BASELINES_PATH.exists():
        BASELINES_PATH.unlink()
    if isinstance(merged_state, dict) and merged_state.get("owner"):
        MERGED_STATE_PATH.write_text(json.dumps(merged_state, separators=(",", ":")) + "\n", encoding="utf8")
    elif MERGED_STATE_PATH.exists():
        MERGED_STATE_PATH.unlink()
    SVG_PATH.write_text(core.localize_svg_numbers(pet_card.render(state, now)), encoding="utf8")
    REPLIES_PATH.write_text(json.dumps(replies, ensure_ascii=False) + "\n", encoding="utf8")
    crit_note = f" ({action_crit})" if action_crit else ""
    print(f"::notice::Pet: +{stages.number(grown)} XP from activity, +{stages.number(extras_total)} XP from extras, "
          f"+{stages.number(action_xp)} XP from Actions passives{crit_note}, {len(replies)} visit(s), "
          f"level {stages.level_number(stages.level(state['xp']))}, {stages.mood(state, now)}, "
          f"decay {rules.decay_text(rules.current_decay(state, now))}, lines {rules.lines_bonus_text(state.get('lines'))}, "
          f"badges {rules.badges_bonus_text(state.get('badges'))}.")


if __name__ == "__main__":
    main()
