"""Browser-safe pet state hydration, visit application, leaderboard aggregation, and serialization."""

import json
import math
import random
import time

from metrics import rank_card
from pet import bignum, rules, stages

LEADERBOARD_LIMIT = 1000
ARCHIVE_QUEUE_UNCONFIGURED_LIMIT = 200
ARCHIVE_QUEUE_HARD_LIMIT = 2000


def _hydrate_visits(rows):
    if not isinstance(rows, list):
        return []
    out = []
    for row in rows:
        if isinstance(row, (list, tuple)) and len(row) >= 5:
            item = list(row)
            parsed = bignum.parse(item[4], allow_zero=True)
            if parsed is not None:
                item[4] = parsed
            out.append(item)
        else:
            out.append(row)
    return out


def hydrate_state(loaded):
    state = json.loads(json.dumps(rules.NEW_PET))
    if isinstance(loaded, dict):
        state.update(loaded)
        xp_val = bignum.parse(state.get("xp"), allow_zero=True)
        state["xp"] = 0 if xp_val is None else xp_val
        state["recent"] = _hydrate_visits(state.get("recent"))
        state["top"] = _hydrate_visits(state.get("top"))
        if "streak" not in loaded and rules._clean_decay(state.get("decay")) < 0 and rules._clean_day(state.get("active_day")) is not None:
            state["streak"] = 1
        if state.get("xp_approx") is True and state["xp"] > 0:
            state["xp_approx"] = True
        else:
            state.pop("xp_approx", None)
    return state


def serialize_state(state):
    """Return a JSON-safe copy of `state` keeping giant XP values (>=10^1000) in compact scientific strings."""
    out = dict(state)
    out.pop("_xp_approx", None)
    if out.get("xp_approx") is True and bignum.is_num(state.get("xp")) and state["xp"] > 0:
        out["xp_approx"] = True
    else:
        out.pop("xp_approx", None)
    out["xp"] = bignum.to_json(state.get("xp", 0))
    for key in ("recent", "top"):
        if isinstance(state.get(key), list):
            rows = []
            for row in state[key]:
                if isinstance(row, (list, tuple)) and len(row) >= 5 and bignum.is_num(row[4]):
                    item = list(row)
                    item[4] = bignum.to_json(item[4])
                    rows.append(item)
                else:
                    rows.append(row)
            out[key] = rows
    return out


def _is_fallback_snack(action, treat):
    return action == "code" and isinstance(treat, str) and bool(treat) and treat != "🍝"


def _is_top_eligible(visit):
    return (visit["xp"] > 0 and visit.get("pure_xp") is not None and visit["pure_xp"] > 0
            and not _is_fallback_snack(visit["action"], visit["treat"]))


def _valid_when(value):
    return math.inf if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) else value


def _entry_pure_xp(entry):
    if isinstance(entry, (list, tuple)) and len(entry) >= 8:
        return rules._clean_xp(entry[7], allow_zero=True)
    return None


def _seed_top(state):
    raw = state["top"] if "top" in state and isinstance(state["top"], list) else (state.get("recent") or [])
    valid = [
        list(r) for r in raw
        if isinstance(r, (list, tuple)) and len(r) >= 8 and rules._clean_xp(r[4]) is not None
        and _entry_pure_xp(r) is not None and _entry_pure_xp(r) > 0
        and not _is_fallback_snack(r[1], r[5] if len(r) > 5 else "")
    ]
    valid.sort(key=lambda r: (bignum.desc_key(_entry_pure_xp(r)), bignum.desc_key(rules._clean_xp(r[4])), _valid_when(r[2])))
    return valid[:rules.RECENT]


def record_top(state, entry):
    pure = _entry_pure_xp(entry)
    if (not isinstance(entry, (list, tuple)) or len(entry) < 8 or rules._clean_xp(entry[4]) is None
            or pure is None or pure <= 0
            or _is_fallback_snack(entry[1], entry[5] if len(entry) > 5 else "")):
        return
    rows = _seed_top(state)
    rows.append(list(entry))
    rows.sort(key=lambda r: (bignum.desc_key(_entry_pure_xp(r)), bignum.desc_key(rules._clean_xp(r[4])), _valid_when(r[2])))
    state["top"] = rows[:rules.RECENT]


def load_leaderboard(raw=None, fallback_recent=()):
    board_map = {}
    if raw:
        try:
            payload = json.loads(raw)
        except ValueError:
            payload = None
        entries = payload.get("entries") if isinstance(payload, dict) else None
        if isinstance(entries, list):
            for item in entries:
                if not isinstance(item, dict) or not isinstance(item.get("login"), str) or not item["login"].strip():
                    continue
                total_xp = rules._clean_xp(item.get("total_xp"))
                if total_xp is None:
                    continue
                best_xp = rules._clean_xp(item.get("best_xp")) or total_xp
                try:
                    visits = max(1, int(item.get("visits") or 1))
                except (TypeError, ValueError, OverflowError):
                    visits = 1
                lv = item.get("last_visit")
                last_visit = int(lv) if isinstance(lv, (int, float)) and not isinstance(lv, bool) and math.isfinite(lv) else 0
                rank = item.get("rank") if isinstance(item.get("rank"), str) and item["rank"] in rank_card.RANK_THEMES else None
                board_map[item["login"].strip().lower()] = {
                    "login": item["login"].strip(), "total_xp": total_xp, "visits": visits,
                    "best_xp": max(best_xp, 0), "last_visit": last_visit, "rank": rank,
                }
            return board_map
    for entry in reversed(list(fallback_recent or ())):
        if not isinstance(entry, (list, tuple)) or len(entry) < 5 or not isinstance(entry[0], str):
            continue
        xp = rules._clean_xp(entry[4])
        if xp is None:
            continue
        when = entry[2] if isinstance(entry[2], (int, float)) and not isinstance(entry[2], bool) and math.isfinite(entry[2]) else 0
        rank = entry[3] if isinstance(entry[3], str) and entry[3] in rank_card.RANK_THEMES else None
        record_leaderboard(board_map, entry[0], xp, when, rank)
    return board_map


def record_leaderboard(board_map, login, gained, when, rank=None):
    xp = rules._clean_xp(gained)
    if not isinstance(login, str) or not login.strip() or xp is None:
        return
    clean_login = login.strip()
    key = clean_login.lower()
    ts = int(when) if isinstance(when, (int, float)) and not isinstance(when, bool) and math.isfinite(when) else 0
    valid_rank = rank if isinstance(rank, str) and rank in rank_card.RANK_THEMES else None
    cur = board_map.get(key)
    if cur is None:
        board_map[key] = {"login": clean_login, "total_xp": xp, "visits": 1, "best_xp": xp, "last_visit": ts, "rank": valid_rank}
    else:
        cur["login"] = clean_login
        cur["total_xp"] = bignum.compact(cur["total_xp"] + xp)
        cur["visits"] += 1
        cur["best_xp"] = xp if xp > cur["best_xp"] else cur["best_xp"]
        cur["last_visit"] = max(cur["last_visit"], ts)
        if valid_rank is not None:
            cur["rank"] = valid_rank


def _clean_visit(entry):
    if isinstance(entry, dict):
        login, action, when, rank = entry.get("login"), entry.get("action"), entry.get("when"), entry.get("rank")
        xp = rules._clean_xp(entry.get("xp"), allow_zero=True)
        pure_raw = rules._clean_xp(entry.get("pure_xp"), allow_zero=True)
        treat, issue, crit = entry.get("treat"), entry.get("issue"), rules._clean_crit(entry.get("crit"))
    elif isinstance(entry, (list, tuple)) and len(entry) >= 5:
        login, action, when, rank = entry[0], entry[1], entry[2], entry[3]
        xp = rules._clean_xp(entry[4], allow_zero=True)
        treat = entry[5] if len(entry) > 5 else ""
        crit = rules._clean_crit(entry[6]) if len(entry) > 6 else 1
        pure_raw = rules._clean_xp(entry[7], allow_zero=True) if len(entry) > 7 else None
        issue = None
    else:
        return None
    if not isinstance(login, str) or not login.strip() or xp is None:
        return None
    when = int(when) if isinstance(when, (int, float)) and not isinstance(when, bool) and math.isfinite(when) else 0
    action = action if isinstance(action, str) and action in rules.ACTIONS else "feed"
    rank = rank if isinstance(rank, str) and rank in rank_card.RANK_THEMES else None
    treat = treat if isinstance(treat, str) else ""
    issue = issue if isinstance(issue, int) and not isinstance(issue, bool) and issue > 0 else None
    return {"login": login.strip(), "action": action, "when": when, "rank": rank, "xp": xp,
            "pure_xp": pure_raw, "treat": treat, "issue": issue, "crit": crit}


def merge_visits(*sources):
    merged, by_issue, by_sig = [], {}, {}
    for source in sources:
        for raw in source or ():
            visit = _clean_visit(raw)
            if visit is None:
                continue
            sig = (visit["login"].lower(), visit["action"], visit["when"], visit["xp"])
            existing = None
            if visit["issue"] is not None and visit["issue"] in by_issue:
                existing = by_issue[visit["issue"]]
            elif sig in by_sig and (visit["issue"] is None or by_sig[sig]["issue"] is None):
                existing = by_sig[sig]
            if existing is None:
                merged.append(visit)
                by_sig[sig] = visit
                if visit["issue"] is not None:
                    by_issue[visit["issue"]] = visit
            else:
                if existing["issue"] is None and visit["issue"] is not None:
                    existing["issue"] = visit["issue"]
                    by_issue[visit["issue"]] = existing
                if existing["rank"] is None and visit["rank"] is not None:
                    existing["rank"] = visit["rank"]
                if not existing["treat"] and visit["treat"]:
                    existing["treat"] = visit["treat"]
                if visit["crit"] > existing["crit"]:
                    existing["crit"] = visit["crit"]
                if existing["pure_xp"] is None and visit["pure_xp"] is not None:
                    existing["pure_xp"] = visit["pure_xp"]
                existing["login"] = visit["login"]
    return merged


def sort_recent_visits(visits, limit=LEADERBOARD_LIMIT):
    ordered = sorted(
        merge_visits(visits),
        key=lambda v: (-v["when"], bignum.desc_key(v["pure_xp"]) if v["pure_xp"] is not None else (2, 0, 0),
                       bignum.desc_key(v["xp"]), -(v["issue"] or 0), v["login"].lower()),
    )
    return ordered if limit is None else ordered[:limit]


def sort_top_visits(visits, limit=LEADERBOARD_LIMIT):
    ordered = sorted(
        (v for v in merge_visits(visits) if _is_top_eligible(v)),
        key=lambda v: (bignum.desc_key(v["pure_xp"]), bignum.desc_key(v["xp"]), v["when"], v["issue"] or 0, v["login"].lower()),
    )
    return ordered if limit is None else ordered[:limit]


def load_visit_lists(raw=None, fallback_recent=(), fallback_top=()):
    saved_recent, saved_top = [], []
    if raw:
        try:
            payload = json.loads(raw)
        except ValueError:
            payload = None
        if isinstance(payload, dict):
            if isinstance(payload.get("recent_visits"), list):
                saved_recent = payload["recent_visits"]
            if isinstance(payload.get("top_visits"), list):
                saved_top = payload["top_visits"]
    pooled = merge_visits(saved_recent, saved_top, fallback_recent, fallback_top)
    return sort_recent_visits(pooled, limit=None), sort_top_visits(pooled, limit=None)


def _serialize_visit(v, include_issue=False):
    row = {
        "login": v["login"], "action": v["action"], "when": v["when"], "rank": v["rank"],
        "xp": bignum.to_text(v["xp"]), "xp_text": stages.number(v["xp"]), "treat": v["treat"],
    }
    if v.get("pure_xp") is not None:
        row["pure_xp"] = bignum.to_text(v["pure_xp"])
        row["pure_xp_text"] = stages.number(v["pure_xp"])
    if v.get("crit", 1) > 1:
        row["crit"] = v["crit"]
    if include_issue and v.get("issue") is not None:
        row["issue"] = v["issue"]
    return row


def dump_leaderboard(board_map, now, limit=LEADERBOARD_LIMIT, top_visits=None, recent_visits=None, include_issue=False):
    ranked = sorted(board_map.values(), key=lambda r: (bignum.desc_key(r["total_xp"]), bignum.desc_key(r["best_xp"]), r["last_visit"], r["login"].lower()))
    if limit is not None:
        ranked = ranked[:limit]
    entries = [
        {
            "login": r["login"], "total_xp": bignum.to_text(r["total_xp"]), "total_xp_text": stages.number(r["total_xp"]),
            "visits": r["visits"], "best_xp": bignum.to_text(r["best_xp"]), "best_xp_text": stages.number(r["best_xp"]),
            "last_visit": r["last_visit"], "rank": r["rank"],
        }
        for r in ranked
    ]
    stamp = time.strftime(rules.STAMP, time.gmtime(int(now))) if isinstance(now, (int, float)) and math.isfinite(now) else ""
    out = {"version": 2 if recent_visits is not None else 1, "updated": stamp, "total_visitors": len(entries), "entries": entries}
    if recent_visits is not None:
        out["recent_visits"] = [_serialize_visit(v, include_issue=include_issue) for v in sort_recent_visits(recent_visits, limit=limit)]
    if top_visits is not None:
        out["top_visits"] = [_serialize_visit(v, include_issue=include_issue) for v in sort_top_visits(top_visits, limit=limit)]
    return out


def apply(state, user, action, now, stats=None, code=None, owner=None, *, crit=True, boost_bonus=0):
    """Apply one visitor issue action to `state` and return the formatted Markdown receipt reply."""
    if action not in rules.ACTIONS:
        said = f"not `pet: {action}`" if action else "and your title had nothing it knows after `pet:`"
        return (f"{rules.CONFUSED[sum(map(ord, action)) % len(rules.CONFUSED)]} It only understands `pet: feed`, `pet: play` "
                f"and `pet: code`, {said}. No XP this time: open a new issue to try again.")
    clocks = rules.cooldowns(state, now).get(user.lower(), {})
    last = clocks.get(action)
    if last is not None and last - rules.COOLDOWNS[action] < now < last + rules.COOLDOWNS[action]:
        verb = {"feed": "feed it", "play": "play with it", "code": "feed it your code"}[action]
        return (f"⏳ @{user}, you're on cooldown! You can {verb} again in {rules.wait_text(last + rules.COOLDOWNS[action] - now)}. "
                "No XP this time: open a new issue then.")
    pet_owner = owner if owner is not None else state.get("owner")
    is_owner = bool(pet_owner) and user.lower() == str(pet_owner).lower()
    mult = rules.multiplier(stats[1], stats[2]) if stats else 1
    snack = action == "code" and code is None
    if action == "code" and not snack:
        loc, (lo, hi), treat = rules._clean_lines([code, 0])[0], rules.CODE_ROLL, "🍝"
        base = rules.roll(lo, hi, loc)
        what = (f"🍝 You fed the pet {stages.number(loc)} lines of code ({lo}–{hi} XP a line)" if loc
                else "🍝 I found no public code of yours for the pet to eat yet")
        rows = [(what, f"{stages.number(base)} XP")]
    else:
        lo, hi = rules.VISIT_ROLL["feed" if snack else action]
        base = rules.roll(lo, hi)
        luck = " 🎰 Max roll!" if base == hi else " 🥲 Min roll." if base == lo else ""
        if action == "play":
            treat = random.choice(rules.SPORTS)
            what = f"🤸 You played {treat} with the pet ({lo}–{hi} XP a play){luck}"
        else:
            treat = random.choice(rules.FOODS)
            what = f"You fed the pet {treat} ({lo}–{hi} XP a feed){luck}"
            what = f"🤷 GitHub didn't share your code this time, so the pet had a snack instead. {what}" if snack else f"🍽️ {what}"
        rows = [(what, f"{base} XP")]
    before = stages.level(state["xp"])
    decay_before, decay_after = rules.record_activity(state, now, boost_bonus=boost_bonus)
    crit_label, crit_mult = None, 1
    raw_before_damp, gained_before_crit = 0, 0
    if is_owner:
        gained = 0 if decay_before == rules.DECAY_MAX or base <= 0 else int(base)
        pure_xp = gained
    else:
        raw_before_damp = rules.raw_gain_parts(base, mult, before, decay_before, state.get("lines"), state.get("badges"))[0]
        gained_before_crit = rules.gain(base, mult, before, decay_before, state.get("lines"), state.get("badges"))
        gained = gained_before_crit
        pure_xp = rules.pure_gain(base, mult, decay_before)
        if gained > 0 and crit:
            crit_label, crit_mult = rules.roll_crit()
            gained = bignum.compact(gained * crit_mult)
            pure_xp *= crit_mult
    state["xp"] = bignum.compact(state["xp"] + gained)
    lv = stages.level(state["xp"])
    if not is_owner and gained_before_crit > 0 and raw_before_damp != gained_before_crit:
        g_exp = gained.e if isinstance(gained, bignum.SciNum) else (len(str(int(gained))) - 1 if gained > 0 else 0)
        lv_exp = lv.e if isinstance(lv, bignum.SciNum) else (len(str(int(lv))) - 1 if lv > 0 else 0)
        if g_exp >= lv_exp + 11:
            state["xp_approx"] = True
    if not snack:
        state["cooldowns"][user.lower()] = clocks | {action: max(int(now), last or 0)}
    state["plays" if action == "play" else "feeds"] += 1
    if action != "play":
        state["last_fed"] = now
    if "top" not in state:
        state["top"] = _seed_top(state)
    entry = [user, action, now, stats[0] if stats else None, gained, treat, crit_mult, pure_xp]
    state["recent"] = ([entry] + state["recent"])[:rules.RECENT]
    if not snack:
        record_top(state, entry)
    emoji, name = stages.stage(lv)
    badge = stages.cycle_badge(lv)
    shown_stage = f"{name} {badge}" if badge else name
    streak_after = rules.current_streak(state, now)
    if is_owner:
        rows.append(("🏠 Owner's own visit: raw roll only (no multipliers applied)", "×1.0"))
        if decay_before == rules.DECAY_MAX:
            rows.append((f"💤 Dormant after {rules.DECAY_MAX} idle days, so this visit paid 0 XP, but you reopened it at "
                         f"{rules.decay_text(decay_after)} (+0.1 per active day back to ×1.0)!", rules.decay_text(decay_before)))
        elif decay_before > 0 and decay_after < decay_before:
            rows.append((f"⏳ Activity decay restored +0.1 to {rules.decay_text(decay_after)}", "—"))
        elif decay_after < decay_before and streak_after >= 2:
            rows.append((f"🔥 {rules.streak_days_text(streak_after)} Pet Streak! Boost surged to {rules.decay_text(decay_after)}!", "—"))
        elif decay_before == 0 and decay_after < 0:
            rows.append((f"⚡ Pet boost activated at {rules.decay_text(decay_after)} (chain tomorrow for 2d Pet Streak!)", "—"))
        elif decay_before < 0 and decay_after < decay_before:
            rows.append((f"⚡ Pet boost stepped up to {rules.decay_text(decay_after)} (chain tomorrow for 2d Pet Streak!)", "—"))
    else:
        if stats:
            quick = ", estimated from a quick lookup" if stats[3:4] == ("estimate",) else ""
            rows.append((f"🏅 Your multiplier: rank {stats[0]} (top {stats[1]:.2f}%) {rules.times(rules.rank_multiplier(stats[1]))}, "
                         f"contributions {rules.times(rules.stats_multiplier(stats[2]))}{quick}", rules.times(mult)))
        else:
            rows.append(("🤷 I couldn't read your GitHub stats, so no multiplier this time", "×1.0"))
        rows.append((f"🐾 Pet level {stages.level_number(before)} bonus", rules.bonus_text(before)))
        if decay_before == rules.DECAY_MAX:
            rows.append((f"💤 Dormant after {rules.DECAY_MAX} idle days, so this visit paid 0 XP, but you reopened it at "
                         f"{rules.decay_text(decay_after)} (+0.1 per active day back to ×1.0)!", rules.decay_text(decay_before)))
        elif decay_before > 0:
            rows.append(("⏳ Activity decay" + (f", and your visit restored +0.1 to {rules.decay_text(decay_after)}"
                         if decay_after < decay_before else " (already recovered +0.1 today)"), rules.decay_text(decay_before)))
        elif decay_after < decay_before and streak_after >= 2:
            rows.append((f"🔥 {rules.streak_days_text(streak_after)} Pet Streak! Your visit surged boost to {rules.decay_text(decay_after)}!",
                         rules.decay_text(decay_before)))
        elif decay_before == 0 and decay_after < 0:
            rows.append((f"⚡ Pet boost activated at {rules.decay_text(decay_after)} (chain tomorrow for 2d Pet Streak!)",
                         rules.decay_text(decay_before)))
        elif decay_before < 0:
            rows.append((("🔥 Pet streak" if streak_after >= 2 else "⚡ Pet boost") +
                         (f", stepped up to {rules.decay_text(decay_after)}!" if decay_after < decay_before else " (already boosted today)"),
                         rules.decay_text(decay_before)))
        total_lines = rules.lines_total(state.get("lines"))
        if total_lines > 0:
            rows.append((f"📝 Code lines ({stages.number(total_lines)} changed)", rules.lines_bonus_text(state.get("lines"))))
        clean_badges = rules._clean_badges(state.get("badges"))
        if rules.badges_bonus_num(clean_badges) > rules.BADGE_ONE:
            rows.append((f"🏆 GitHub badges ({len(clean_badges)} unlocked)", rules.badges_bonus_text(clean_badges)))
        if gained_before_crit > 0 and raw_before_damp > gained_before_crit:
            rows.append(("⚖️ Smooth surge scaling (prevents exponential runaway)", f"+{stages.number(gained_before_crit)} XP"))
        if crit_mult > 1 and crit_label:
            rows.append((f"{crit_label} Lucky roll!", f"×{crit_mult:,}"))
        if pure_xp != gained and gained > 0:
            rows.append(("🏅 Pure XP (leaderboard score, without pet multipliers)", f"+{stages.number(pure_xp)} XP"))
    rows.append(("**Total**", f"**+{stages.number(gained)} XP**"))
    table = "\n".join(["| 🧾 How your visit added up | |", "|:--|--:|", *(f"| {what} | {value} |" for what, value in rows)])
    after = f"The pet is now level {stages.level_number(lv)} {emoji} {shown_stage}. The card on the profile updates in a minute."
    if lv > before:
        gained_lvs = lv - before
        callout = [
            "> [!TIP]",
            f"> **⬆️ LEVEL UP!** You leveled the pet by **+{stages.level_number(gained_lvs)} {'level' if gained_lvs == 1 else 'levels'}** — current pet level is **{stages.level_number(lv)}** ({emoji} **{shown_stage}**)!",
        ]
        if stages.stage_cycle(before) != stages.stage_cycle(lv):
            c_now = stages.cycle_of(lv)
            if c_now > stages.cycle_of(before):
                c_txt = f"{c_now:,}" if c_now < 1_000_000 else stages.number(c_now)
                callout.append(f"> 🌟 **Ascended to Cycle {c_txt} ({badge})! New evolution: {shown_stage}!** ({emoji})")
            else:
                callout.append(f"> ✨ **New evolution: {shown_stage}!** ({emoji})")
        after += "\n\n" + "\n".join(callout)
    count = state["plays" if action == "play" else "feeds"]
    sounds = rules.SOUNDS[action]
    crit_shout = f" {crit_label}" if crit_mult > 1 and crit_label else ""
    return f"{sounds[(count - 1) % len(sounds)]}, @{user}!{crit_shout} +{stages.number(gained)} XP.\n\n{table}\n\n{after}"
