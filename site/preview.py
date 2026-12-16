"""Draws the rank card and a pet preview for any GitHub user, inside the visitor's browser (Pyodide).

The page fetches public data (app.js) and passes it here; the cards come from the same profile_activity.py and
pet.py that draw the README, so the page can't drift from it."""

import json
import random
import re
import time
from datetime import date
from pathlib import Path

import infinite_number
import pet
import profile_activity as pa


def ladders(text):
    """For every number name in the text, up to 25 names to climb through on the way there: Million, Billion, ... it."""
    missing, below, found = set(re.findall(r"[A-Z][a-z]+llion", text)), [], {}
    # Past Novemmillillion only the round ones, up to Femtillion; any other name just stands still
    for exponent in (*range(6, 30_000, 3), *(3 * 1000 ** tier + 3 for tier in range(2, 6))):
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


def preview(raw):
    data = json.loads(raw)
    login, notes = data["login"], []
    joined, today = date.fromisoformat(data["created_at"][:10]), date.fromisoformat(data["today"])
    counts = pet.clean(data["counts"])
    history = None
    if data["days"] is not None:
        # The service lists the whole current year, days that haven't happened yet included
        history = {day: count for day, count in ((date.fromisoformat(d), c) for d, c in data["days"]) if day <= today}
    if data.get("commits_refused"):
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
        notes.append("GitHub hides this account from search, so its commits, PRs, issues and reviews count as 0 here.")
    if data.get("stars_partial"):
        notes.append("Not every repository could be loaded, so there may be more stars than counted here.")
    if True in data.get("missing", ()):
        notes.append("GitHub didn't answer for the counts shown as –, so the real rank may be higher. Try again in a minute.")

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
    board, now = pet.board(rank, score, counts, state["xp"]), time.time()
    pet.apply(state, login, "feed", now, (rank, score, counts, "full"))
    result = board | {"login": login, "card": card, "pet": pet.render(state, now), "notes": notes}
    result["ladders"] = ladders(json.dumps(result))
    result["giants"] = giants() if card and pa.conquered(rank, counts) else []
    return json.dumps(result, ensure_ascii=False)
