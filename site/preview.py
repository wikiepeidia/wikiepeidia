"""Reference Python card preview oracle (parity-tested against the Rust WASM engine in rust/src/preview.rs).

The live preview page runs the compiled Rust WASM engine (wasm/rank_engine.wasm) directly in the
browser with zero CDN download; this module stays as the canonical Python reference so browser
cards can never drift from the CI README cards."""

import json
import random
import re
import time
from datetime import date
from pathlib import Path

import metrics as pa
from metrics import infinite_number
import pet


def ladders(text):
    """For every number name in the text, up to 25 names to climb through on the way there: Million, Billion, ... it."""
    missing, below, found = set(re.findall(r"[A-Z][a-z]+llion", text)), [], {}
    # Past Novemmillillion only the round ones, up to Femtillion; any other name just stands still
    for exponent in (*range(6, 30_000, 3), 300_003, *(3 * 1000 ** tier + 3 for tier in range(2, 6))):  # 300,003: what A- uses
        if not missing:
            break
        name = infinite_number.get_full_name_from_exponent(exponent)
        if name in missing:
            missing.remove(name)
            shorter = [step for step in below if len(step) <= len(name) + 2]  # a longer one wouldn't fit
            found[name] = shorter[::len(shorter) // 25 + 1] + [name]
        below.append(name)
    return found


def giants():
    """Real names of absurd numbers, Quintillion to 60 letters long, for the hidden card's numbers to dance through."""
    sizes = [random.randrange(6, 10 ** random.choice((2, 3, 4, 7))) for _ in range(400)]
    names = {infinite_number.get_full_name_from_exponent(3 * size) for size in sizes + [10 ** (3 * i) + 1 for i in range(1, 6)]}
    return sorted(name for name in names if len(name) <= 60)


def _floor_xp(value):
    """Format a non-negative XP lower bound with pet.number's scale, never rounding upward."""
    if isinstance(value, pet.SciNum):
        if not value:
            return "0"
        group_exp = (value.e // 3) * 3
        shift = value.e - group_exp
        scaled = value.m.scaleb(shift)
        floored = scaled.quantize(pet.bignum.Decimal("0.1"), rounding="ROUND_FLOOR")
        return infinite_number.format_readable_sci(floored, group_exp)
    value = max(0, int(value))
    if value < 1_000_000:
        return pet.number(value)
    exp = infinite_number._int_log10(value)
    unit_exp = exp - 1 if exp > infinite_number.MAX_NAMED_EXPONENT else (exp // 3) * 3 - 1
    unit = 10 ** unit_exp
    return pet.number((value // unit) * unit)


def preview(raw):
    data = json.loads(raw)
    login, notes = data["login"], []
    joined, today = date.fromisoformat(data["created_at"][:10]), date.fromisoformat(data["today"])
    counts = data["counts"]  # None is one GitHub didn't give
    history = None
    if data["days"] is not None:
        # The service lists the whole current year, days that haven't happened yet included
        history = {day: count for day, count in ((date.fromisoformat(d), c) for d, c in data["days"]) if day <= today}
    if data.get("commits_refused") and None not in counts[1:4]:
        # A contribution is a commit, PR, issue or review, so without the last three it's the commits
        counts[0] = max(0, sum(history.values()) - sum(counts[1:4]))
        notes.append("GitHub wouldn't count the commits just now, so they are worked out from the daily contributions.")
    if data["commits_partial"]:
        # GitHub's commit search gives up on huge accounts and answers nonsense (484 million for torvalds)
        if history:
            counts[0] = min(counts[0], sum(history.values()))
        notes.append("GitHub couldn't count every commit for this account, so the commit count is an estimate.")
    if data["others_partial"]:
        notes.append("GitHub couldn't count every PR, issue and review for this account, so those counts are estimates.")
    if data["hidden"]:
        notes.append("GitHub hides this account from search, so its commits, PRs, issues and reviews can't be counted, and the rank can't be calculated.")
    if data.get("stars_partial"):
        notes.append("Not every repository could be loaded, so there may be more stars than counted here.")
    if None in (counts[4:] if data["hidden"] else counts):
        notes.append("GitHub didn't answer for the counts shown as –, so the rank can't be calculated. Try again in a minute.")

    # A missing count isn't 0: a rank from what's left could be grades too low, and the pet's XP with it
    rank, score = (None, None) if None in counts else (pa.readme_rank(*counts), pa.rank_score(*counts))
    Path("images").mkdir(exist_ok=True)
    if history is None:
        notes.append("The daily contribution data didn't load, so the card has no streak right now.")
    pa.render_rank_streak(history, min(joined, today), today, rank, counts)
    card = Path("images", "metrics-activity.svg").read_text(encoding="utf8")

    state = pet.hydrate_state(json.loads(data["pet"] or "{}"))
    if not data["pet"]:
        notes.append("The pet's current state didn't load, so this shows a newly hatched pet.")
    now = time.time()
    decay_pct = pet.current_decay(state, now)
    streak_days = pet.current_streak(state, now)
    lines = pet._clean_lines(state.get("lines"))
    badges = pet._clean_badges(state.get("badges"))
    if decay_pct == pet.DECAY_MAX:
        notes.append("The pet has been idle for 10 days (×0.0 decay): the next visit gives 0 XP and reopens it at ×0.1.")
    elif decay_pct > 0:
        notes.append("The pet has activity decay right now: each idle day takes 0.1 off its XP multiplier, and each active day restores 0.1.")
    elif decay_pct < 0:
        notes.append("The pet has an active boost right now: single active days start at ×1.21, consecutive Pet Streak days build quadratic power-law momentum, and idle days step it back gently toward ×1.0 (then decay down to ×0.0).")
    if rank:
        state.pop("cooldowns", None)  # show what a feed does even if this visitor just fed it
        is_owner = bool(state.get("owner")) and login.lower() == str(state["owner"]).lower()
        board = pet.board(rank, score, counts, state["xp"], decay_pct, lines, owner_visit=is_owner, badges=badges)
        if is_owner:
            notes.append("Owner visits pay the raw roll only (no multipliers), since the owner's GitHub activity already grows the pet.")
        pet.apply(state, login, "feed", now, (rank, score, counts, "full"), crit=False)
    else:
        notes.append("The XP only counts the known stats, so it's the least you'd give. The pet is shown as it is now, not fed.")
        # More of anything never lowers the rank or the multiplier, so with 0 for the missing ones they can't be too high
        known = pet.clean(counts)
        known_score = pa.rank_score(*known)
        known_mult = pet.multiplier(known_score, known)
        lv = pet.level(state["xp"])
        least = pet.board(pa.readme_rank(*known), known_score, known, state["xp"], decay_pct, lines, badges=badges)
        board = {part: f"at least {least[part]}" for part in ("rank_part", "stats_part", "multiplier", "total_multiplier")}
        for action, rolls in pet.VISIT_ROLL.items():
            board[action] = "at least " + " to ".join(
                f"+{_floor_xp(pet.gain(base, known_mult, lv, decay_pct, lines, badges))}" for base in rolls
            ) + " XP"
        code_min = pet.gain(1000 * pet.CODE_ROLL[0], known_mult, lv, decay_pct, lines, badges)
        board["code"] = f"at least +{_floor_xp(code_min)} XP / 1K lines"
        board["level_bonus"] = least["level_bonus"]
        board["decay"] = least["decay"]
        board["lines_bonus"] = least["lines_bonus"]
        board["badges_bonus"] = least["badges_bonus"]
        board["damped"] = any(
            pet.raw_gain_parts(base, known_mult, lv, decay_pct, lines, badges)[0]
            > pet.gain(base, known_mult, lv, decay_pct, lines, badges)
            for base in (*(b for rolls in pet.VISIT_ROLL.values() for b in rolls), 1000 * pet.CODE_ROLL[0])
        )
        board["counts"] = [None if count is None else f"{count:,}" for count in counts]
    if board.get("damped"):
        notes.append("Smooth surge scaling is active at this pet level: the multiplier total above is pre-scaling, while per-visit XP estimates already apply the logarithmic damper (crits still apply in full).")
    result = board | {
        "login": login, "card": card,
        "pet": pet.render(state, now, payout_decay=decay_pct, payout_streak=streak_days),
        **({"score": score, "conquered": bool(pa.conquered(rank, counts))} if rank else {}),
        "streak": streak_days, "notes": notes,
    }
    result["ladders"] = ladders(json.dumps(result))
    result["giants"] = giants() if pa.conquered(rank, counts) else []
    return json.dumps(result, ensure_ascii=False)
