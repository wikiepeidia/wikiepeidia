"""Draws the rank card and a pet preview for any GitHub user, inside the visitor's browser (Pyodide).

The page fetches public data (app.js) and passes it here; the cards come from the same profile_activity.py and
pet.py that draw the README, so the page can't drift from it."""

import json
import time
from datetime import date
from pathlib import Path

import pet
import profile_activity as pa


def preview(raw):
    data = json.loads(raw)
    login, notes = data["login"], []
    joined, today = date.fromisoformat(data["created_at"][:10]), date.fromisoformat(data["today"])
    counts = pet.clean(data["counts"])
    history = None
    if data["days"] is not None:
        # The service lists the whole current year, days that haven't happened yet included
        history = {day: count for day, count in ((date.fromisoformat(d), c) for d, c in data["days"]) if day <= today}
    if data["commits_partial"]:
        # GitHub's commit search gives up on huge accounts and answers nonsense (484 million for torvalds)
        if history:
            counts[0] = min(counts[0], sum(history.values()))
        notes.append("GitHub couldn't count every commit for this account, so the commit count is an estimate.")
    if data["others_partial"]:
        notes.append("GitHub couldn't count every PR, issue and review for this account, so those counts are estimates.")
    if data["hidden"]:
        notes.append("GitHub hides this account from search, so its commits, PRs, issues and reviews count as 0 here.")
    if data["repos_capped"]:
        notes.append("This account has over 1,000 repositories; only the stars on the first 1,000 are counted.")

    rank, score = pa.readme_rank(*counts), pa.rank_score(*counts)
    Path("images").mkdir(exist_ok=True)
    card = None
    if history is None:
        notes.append("The daily contribution data didn't load, so the full card can't be drawn right now.")
    else:
        pa.render_rank_streak(history, min(joined, today), today, rank, counts)
        card = Path("images", "metrics-activity.svg").read_text(encoding="utf8")

    state = json.loads(json.dumps(pet.NEW_PET)) | json.loads(data["pet"] or "{}")
    if not data["pet"]:
        notes.append("The pet's current state didn't load, so this shows a newly hatched pet.")
    mult, lv = pet.multiplier(score, counts), pet.level(state["xp"])
    low, high = (pet.number(pet.gain(base, mult, lv)) for base in pet.VISIT_ROLL["feed"])
    now = time.time()
    pet.apply(state, login, "feed", now, (rank, score, counts, "full"))
    return json.dumps({
        "login": login, "rank": rank, "tier": pa.TIERS[rank], "multiplier": pet.times(mult), "rank_part": pet.times(pet.rank_multiplier(score)),
        "stats_part": pet.times(pet.stats_multiplier(counts)), "xp": f"+{low} to +{high} XP",
        "counts": [f"{count:,}" for count in counts], "card": card, "pet": pet.render(state, now), "notes": notes,
    }, ensure_ascii=False)
