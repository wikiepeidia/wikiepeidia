"""README pet: visitors feed or play with it by opening an issue titled "pet: feed" or "pet: play"."""

import json
import math
import re
import subprocess
import time
from html import escape
from pathlib import Path

OUTPUT_REF = "refs/remotes/origin/pet-output"
STATE_PATH = Path("images/pet.json")
SVG_PATH = Path("images/pet.svg")
ISSUES_PATH = Path("pet-issues.json")
REPLIES_PATH = Path("pet-replies.json")
XP = {"feed": 10, "play": 5}
# A bug that grows into a feature, and then into legacy code nobody dares touch
STAGES = [(0, "🥚", "Unhatched Ticket"), (1, "🐛", "Bug"), (3, "🪲", "Known Issue"), (6, "🦋", "Feature"), (10, "🐉", "Legacy System")]
MOODS = [(6, "Full and smug"), (24, "Content, still compiling"), (72, "Hungry. Feed me"), (math.inf, "Starving. Filing a bug report about you")]
COMMAND = re.compile(r"(?i)^\s*pet\s*:\s*(\w+)")
STYLE = """
text { font: 15px -apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans', 'Segoe UI Emoji', 'Apple Color Emoji', 'Noto Color Emoji', sans-serif; fill: #1f2328 }
.surface { fill: #ffffff; stroke: #d1d9e0 }
.name { font-weight: 700; font-size: 18px }
.muted { fill: #59636e; font-size: 13px }
.pet { font-size: 64px }
.track { fill: #d1d9e0 }
.bar { fill: #2563eb }
@media (prefers-color-scheme: dark) {
  text { fill: #e6edf3 }
  .surface { fill: #0d1117; stroke: #30363d }
  .muted { fill: #9198a1 }
  .track { fill: #30363d }
  .bar { fill: #58a6ff }
}
"""


def level(xp):
    return math.isqrt(xp // 10)  # 10 XP is level 1, 40 is 2, 90 is 3...


def stage(lv):
    return [s for s in STAGES if s[0] <= lv][-1][1:]


def mood(state, now):
    if state["last_fed"] is None:
        return "Waiting for its first snack"
    hours = (now - state["last_fed"]) / 3600
    return next(text for limit, text in MOODS if hours < limit)


def apply(state, user, action, now):
    """Update the pet for one issue and return the reply to post on it."""
    if action not in XP:
        return f"🤔 The pet only understands `pet: feed` and `pet: play`, not `pet: {action}`."
    before = level(state["xp"])
    state["xp"] += XP[action]
    state[action + "s"] += 1
    if action == "feed":
        state["last_fed"] = now
    state["recent"] = ([[user, action, now]] + state["recent"])[:5]
    lv = level(state["xp"])
    emoji, name = stage(lv)
    reply = f"{'🍖 Nom nom' if action == 'feed' else '🎾 Boing'}! +{XP[action]} XP: level {lv} {emoji} {name} ({state['xp']} XP)."
    if lv > before:
        reply += " ⬆️ LEVEL UP!"
    if stage(before) != (emoji, name):
        reply += f" It evolved into a {name}!"
    return reply + " The card on the profile updates in a minute."


def render(state, now):
    lv = level(state["xp"])
    emoji, name = stage(lv)
    low, high = 10 * lv * lv, 10 * (lv + 1) ** 2
    bar = round(300 * (state["xp"] - low) / (high - low))
    recent = ", ".join(f"@{user} {'fed' if action == 'feed' else 'played'}" for user, action, _ in state["recent"][:3])
    feeling = mood(state, now)
    return "\n".join([
        '<svg xmlns="http://www.w3.org/2000/svg" width="640" height="150" viewBox="0 0 640 150" role="img">',
        f"<title>README pet: {name}, level {lv}. {escape(feeling)}</title>",
        f"<style>{STYLE}</style>",
        '<rect class="surface" x="0.5" y="0.5" width="639" height="149" rx="10"/>',
        f'<text class="pet" x="26" y="100">{emoji}</text>',
        f'<text class="name" x="128" y="38">{name} · level {lv}</text>',
        f'<text x="128" y="62">{escape(feeling)}</text>',
        '<rect class="track" x="128" y="76" width="300" height="10" rx="5"/>',
        f'<rect class="bar" x="128" y="76" width="{bar}" height="10" rx="5"/>',
        f'<text class="muted" x="440" y="86">{state["xp"]} / {high} XP</text>',
        f'<text class="muted" x="128" y="110">Fed {state["feeds"]}× · played with {state["plays"]}×</text>',
        f'<text class="muted" x="128" y="132">{escape("Last: " + recent if recent else "Nobody has visited yet")}</text>',
        "</svg>",
    ]) + "\n"


def main():
    now = int(time.time())
    blob = subprocess.run(["git", "show", f"{OUTPUT_REF}:{STATE_PATH.as_posix()}"], capture_output=True)
    state = {"xp": 0, "feeds": 0, "plays": 0, "last_fed": None, "recent": []}
    if blob.returncode == 0:
        state.update(json.loads(blob.stdout))
    issues = json.loads(ISSUES_PATH.read_text(encoding="utf8")) if ISSUES_PATH.exists() else []
    replies = []
    for issue in sorted(issues, key=lambda issue: issue["number"]):
        command = COMMAND.match(issue["title"])
        if command:
            replies.append([issue["number"], apply(state, issue["author"]["login"], command[1].lower(), now)])
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state) + "\n", encoding="utf8")
    SVG_PATH.write_text(render(state, now), encoding="utf8")
    REPLIES_PATH.write_text(json.dumps(replies, ensure_ascii=False) + "\n", encoding="utf8")
    print(f"::notice::Pet: {len(replies)} visit(s), {state['xp']} XP, {mood(state, now)}.")


if __name__ == "__main__":
    main()
