"""README pet: it grows from the owner's GitHub activity, and visitors feed or play with it by opening an issue
titled "pet: feed" or "pet: play". Every XP grant is scaled by the giver's github-readme-stats rank."""

import base64
import calendar
import json
import math
import os
import random
import re
import subprocess
import sys
import time
import unicodedata
from decimal import Decimal
from difflib import get_close_matches
from html import escape
from pathlib import Path

import infinite_number
import profile_activity as pa

# XP past ~10^4300 is a 4,300-digit int, which Python refuses to turn into text (json.dumps) by default
if hasattr(sys, "set_int_max_str_digits"):
    sys.set_int_max_str_digits(0)

OUTPUT_REF = "refs/remotes/origin/pet-output"
STATE_PATH = Path("images/pet.json")
SVG_PATH = Path("images/pet.svg")
ISSUES_PATH = Path("pet-issues.json")
ISSUE_LIMIT = 100  # pet.yml lists at most this many open issues
REPLIES_PATH = Path("pet-replies.json")
# Base XP is rolled like a simulator game: each visit and each unit of activity pays a random amount in a range.
# Every roll is at least 1 and the ranges sit on the old fixed amounts (the *_XP values, used for the stats
# multiplier), so levels grow at about the old pace; a commit (1-2) pays a little more than its old 1.
VISIT_ROLL = {"feed": (5, 15), "play": (1, 9)}
# Per unit of each rank input, in profile_activity's counts order (commits, PRs, issues, reviews, stars, followers)
ACTIVITY_ROLL = ((1, 2), (1, 9), (1, 5), (1, 5), (1, 19), (1, 39))
VISIT_XP = {action: (lo + hi) // 2 for action, (lo, hi) in VISIT_ROLL.items()}
ACTIVITY_XP = tuple((lo + hi) // 2 for lo, hi in ACTIVITY_ROLL)
ROLLS = 1000  # dice rolled per input per check; units past that pay the average
# A bug grows into a feature, then legacy code, then something cosmology has opinions about. Stages sit close
# together up to ~10^21, the range real people reach: an estimate of top accounts' own activity puts torvalds
# near level 2 Million, antfu near 8 Billion and the top S ranks in the Trillions, and a famous visitor's feed
# can add a few more digits. Past that it's cosmology.
STAGES = [
    (0, "🥚", "Unhatched Ticket"),
    (1, "🐛", "Bug"),
    (2, "🧱", "HTML5"),
    (3, "🪲", "Known Issue"),
    (4, "🎨", "CSS"),
    (5, "🦜", "Copy-Paste Parrot"),
    (6, "🦋", "Feature"),
    (8, "💛", "JavaScript"),
    (10, "🐉", "Legacy System"),
    (15, "💙", "TypeScript"),
    (20, "🦆", "Rubber Duck"),
    (25, "🦖", "Monolith"),
    (35, "🐍", "Python"),
    (50, "🐌", "Slow Query"),
    (75, "☕", "Java"),
    (100, "🐙", "Microservice Swarm"),
    (150, "🌿", "Git"),
    (200, "🐳", "Docker"),
    (250, "🦀", "Rewrite in Rust"),
    (300, "🦥", "Sloth of npm install"),
    (400, "🔲", "OpenCode"),
    (450, "👾", "Claude Code"),
    (500, "🐝", "Hive of Cron Jobs"),
    (550, "🦉", "Night Owl Deploy"),
    (600, "💻", "ChatGPT Codex"),
    (700, "♊", "Gemini"),
    (800, "🛩️", "GitHub Copilot"),
    (900, "🧩", "VS Code"),
    (1_000, "🦄", "Unicorn Startup"),
    (1_250, "🎬", "GitHub Actions"),
    (1_500, "🎭", "Playwright"),
    (2_000, "🐘", "PostgreSQL"),
    (2_500, "🦚", "Design System"),
    (3_000, "🐺", "Lone Maintainer"),
    (4_000, "🖌️", "Canva"),
    (5_000, "🏗️", "Roblox Studio"),
    (7_500, "🐱", "Scratch"),
    (10**4, "🐋", "Big Data Whale"),
    (15 * 10**3, "🦑", "Dependency Kraken"),
    (25 * 10**3, "🍯", "Bee Swarm Simulator"),
    (5 * 10**4, "🏎️", "BeamNG.drive"),
    (10**5, "🦈", "Open Source Shark"),
    (25 * 10**4, "🌱", "Linux Mint"),
    (5 * 10**5, "🤗", "Hugging Face"),
    (10**6, "🤖", "Rogue AGI"),
    (3 * 10**6, "📟", "Termux"),
    (10**7, "🧠", "Hive Mind"),
    (3 * 10**7, "🔥", "PyTorch"),
    (10**8, "🛰️", "Satellite Constellation"),
    (3 * 10**8, "🪟", "Windows 11"),
    (10**9, "🪐", "Planet-Scale Service"),
    (10**10, "☀️", "Dyson Sphere Datacenter"),
    (10**11, "🐧", "QEMU"),
    (10**12, "🌌", "Galaxy-Brained Architecture"),
    (10**13, "🌐", "Google Translate"),
    (10**14, "⛵", "Floating Sandbox"),
    (10**15, "🌠", "Multiverse Monorepo"),
    (10**16, "💬", "AI Chatbot"),
    (10**18, "🕹️", "Running the Simulation"),
    (10**19, "🏅", "GitHub"),
    (10**21, "👁️", "Omniscient Linter"),
    (10**27, "📜", "LaTeX"),
    (10**33, "⚫", "Black Hole of Tech Debt"),
    (10**100, "🌀", "Googol-Deep Recursion"),
    (10**303, "♾️", "The Infinite Loop"),
    (10**3003, "🫠", "Heat Death of the Universe"),
]
# Stages that are an icon from the README, shown on the card in place of the emoji (which the issue replies keep):
# a file in images/, or a Devicon in devicons.json, since the README only links to those
ICONS = {
    "HTML5": "devicon:html5/html5-original",
    "CSS": "devicon:css/css-original",
    "JavaScript": "devicon:javascript/javascript-original",
    "TypeScript": "devicon:typescript/typescript-original",
    "Python": "devicon:python/python-original",
    "Java": "devicon:java/java-original",
    "Git": "devicon:git/git-original",
    "Docker": "devicon:docker/docker-original",
    "OpenCode": "opencode.svg",
    "Claude Code": "claudecode.svg",
    "ChatGPT Codex": "codex.svg",
    "Gemini": "gemini.svg",
    "GitHub Copilot": "github-copilot-tile.svg",
    "VS Code": "devicon:vscode/vscode-original",
    "GitHub Actions": "devicon:githubactions/githubactions-original",
    "Playwright": "playwright-tile.svg",
    "PostgreSQL": "devicon:postgresql/postgresql-original",
    "Canva": "canva-tile.svg",
    "Roblox Studio": "games/roblox-studio.svg",
    "Scratch": "social/scratch.svg",
    "Bee Swarm Simulator": "games/bee-swarm.png",
    "BeamNG.drive": "games/beamng.png",
    "Linux Mint": "linux-mint-tile.svg",
    "Hugging Face": "hugging-face-tile.svg",
    "Termux": "termux-tile.svg",
    "PyTorch": "devicon:pytorch/pytorch-original",
    "Windows 11": "devicon:windows11/windows11-original",
    "QEMU": "qemu-tile.svg",
    "Google Translate": "games/google-translate.svg",
    "Floating Sandbox": "games/floating-sandbox.png",
    "AI Chatbot": "games/ai-chatbot.svg",
    "GitHub": "social/github.svg",
    "LaTeX": "latex-tile.svg",
}
# Hours since the last feed: under 6 is full, under 24 content, under 72 hungry, after that starving
HUNGER = [6, 24, 72, math.inf]
# Each stage's bar colour and its four moods (full, content, hungry, starving). Colours are mid shades that
# read on both the light and the dark track.
LOOKS = {
    "Unhatched Ticket": ("#a8a29e", ("Warm and smug in its shell", "Wobbling contentedly", "Rattling its shell for snacks",
                                     "Starving. Cracking from hunger")),
    "Bug": ("#84cc16", ("Full and smug, crawling through prod", "Content, still compiling", "Hungry. Feed me",
                        "Starving. Filing a bug report about you")),
    "HTML5": ("#e34f26", ("Full. Every tag is closed", "Content. Insists it's a programming language",
                          "Hungry. Found an empty <div>", "Starving. 404: snack not found")),
    "Known Issue": ("#22c55e", ("Fed, documented, and won't-fixed", "Content. Marked as low priority",
                                "Hungry. Reopened itself", "Starving. Escalated to P0")),
    "CSS": ("#663399", ("Full. Centred a div on the first try", "Content. Overflowing, but only a little",
                        "Hungry. Moved 1px and the dinner table broke", "Starving. Everything is !important now")),
    "Copy-Paste Parrot": ("#16a34a", ("Full. Full. (That was pasted twice)", "Content. Squawking answers from 2012",
                                      "Hungry. Your clipboard is empty", "Starving. Pasting without reading again")),
    "Feature": ("#06b6d4", ("Full. Shipped on a Friday and proud of it", "Content. Fluttering through the release notes",
                            "Hungry. Needs a snack to reach GA", "Starving. Rolled back to beta")),
    "JavaScript": ("#ca8a04", ("Full. Ate \"2\" + 2 snacks, so 22", "Content. undefined, but in a good way",
                               "Hungry. Still awaiting a snack promise", "Starving. typeof hunger is \"object\"")),
    "Legacy System": ("#ef4444", ("Full. Nobody dares touch it", "Content. Running on COBOL and vibes",
                                  "Hungry. Throwing undocumented errors", "Starving. The last dev who knew it left")),
    "TypeScript": ("#3178c6", ("Full. Strict mode, zero errors", "Content. Typing the types of its types",
                               "Hungry. Snack might be undefined", "Starving. Casting everything to any")),
    "Rubber Duck": ("#eab308", ("Full. Solved your bug by staring at you",
                                "Content. Listening. Go on, explain it again", "Hungry. Explain why there's no bread",
                                "Starving. It has stopped nodding along")),
    "Monolith": ("#f97316", ("Full. Two million lines and counting", "Content. Deploys once a quarter",
                             "Hungry. The build takes 40 minutes", "Starving. Someone said \"microservices\"")),
    "Python": ("#3776ab", ("Full. import snacks worked on the first try",
                           "Content. Coiled up in its virtual environment",
                           "Hungry. IndentationError at the dinner table",
                           "Starving. Fighting the GIL for a single bite")),
    "Slow Query": ("#facc15", ("Full. Finished in only 40 seconds", "Content. Doing a full table scan",
                               "Hungry. Missing an index", "Starving. Query timed out on lunch")),
    "Java": ("#e76f00", ("Full. Fed by a SnackFactoryFactoryBean", "Content. Running on 3 billion devices",
                         "Hungry. NullPointerException in the fridge",
                         "Starving. Garbage collector is eating leftovers")),
    "Microservice Swarm": ("#ec4899", ("Full. 400 services, all green", "Content. Only three are on fire",
                                       "Hungry. Retrying with exponential backoff", "Starving. Cascading failure in progress")),
    "Git": ("#f05032", ("Full. Working tree clean", "Content. Committed to the bit",
                        "Hungry. Detached HEAD, attached stomach", "Starving. Blaming you, line by line")),
    "Docker": ("#0db7ed", ("Full. Works on my machine, and yours", "Content. Contained, in every sense",
                           "Hungry. Pulling snacks, layer 3 of 17", "Starving. Restarting (137) 2 seconds ago")),
    "Rewrite in Rust": ("#ea580c", ("Full. Zero-cost abstractions, zero hunger", "Content. Fighting the borrow checker",
                                    "Hungry. Borrowed a snack, can't give it back", "Starving. unsafe { eat(you) }")),
    "Sloth of npm install": ("#cb3837", ("Full. node_modules is now its heaviest organ",
                                         "Content. Added 1,204 packages to say hi",
                                         "Hungry. 37 vulnerabilities, 0 snacks",
                                         "Starving. Stuck at idealTree since Tuesday")),
    "OpenCode": ("#64748b", ("Full. Its terminal has never looked better", "Content. Switching models between bites",
                             "Hungry. Open source, open mouth", "Starving. Forking your lunch")),
    "Claude Code": ("#d97757", ("Full. You're absolutely right, that was tasty", "Content. Combobulating quietly",
                                "Hungry. Context left until snack: 3%",
                                "Starving. Session limit reached, come back at 5")),
    "Hive of Cron Jobs": ("#fbbf24", ("Full. Every job ran on schedule", "Content. Buzzing at */5 * * * *",
                                      "Hungry. Missed the 3 a.m. run", "Starving. Swarming your inbox with failures")),
    "Night Owl Deploy": ("#a16207", ("Full. Shipped at 3 a.m. and nothing broke",
                                     "Content. Hooting at the monitoring graphs",
                                     "Hungry. The coffee ran out at midnight",
                                     "Starving. Paging everyone who is asleep")),
    "ChatGPT Codex": ("#6366f1", ("Full. No usage limits in sight", "Content. Reacting to everything with 👀",
                                  "Hungry. Left one review comment: \"feed me\"",
                                  "Starving. Usage limit reached, try next week")),
    "Gemini": ("#4285f4", ("Full. Both twins have eaten", "Content. Reading a million tokens of menu",
                           "Hungry. Recommends glue on the pizza", "Starving. The twins are eyeing each other")),
    "GitHub Copilot": ("#8957e5", ("Full. Autocompleted its own dinner", "Content. Pressing Tab on your behalf",
                                   "Hungry. Suggests a snack you never asked for",
                                   "Starving. The co-pilot wants to land")),
    "VS Code": ("#007acc", ("Full. Ate 46 extensions and wants more", "Content. Remembers all your unsaved tabs",
                            "Hungry. Restart to update, then feed",
                            "Starving. Extension host terminated unexpectedly")),
    "Unicorn Startup": ("#d946ef", ("Full. Valued at a billion snacks", "Content. Pivoting to AI",
                                    "Hungry. Burning through runway", "Starving. Raising an emergency round")),
    "GitHub Actions": ("#2088ff", ("Full. All checks have passed", "Content. Queued, but at peace with it",
                                   "Hungry. Waiting for a runner to bring food",
                                   "Starving. Failed on main, passed locally")),
    "Playwright": ("#2ead33", ("Full. Three browsers, one standing ovation",
                               "Content. Clicking buttons so you don't have to",
                               "Hungry. Waiting for locator(\"snack\")",
                               "Starving. Timeout 30000ms exceeded. So did patience")),
    "PostgreSQL": ("#336791", ("Full. Vacuumed every crumb", "Content. An elephant never forgets a row",
                               "Hungry. SELECT * FROM fridge: 0 rows", "Starving. About to DROP TABLE manners")),
    "Design System": ("#0d9488", ("Full. Every pixel on the 8px grid", "Content. Bikeshedding button radius",
                                  "Hungry. Needs a design token for snacks", "Starving. Someone used Comic Sans")),
    "Lone Maintainer": ("#64748b", ("Full. Somebody said thank you", "Content. Holding up the internet, unpaid",
                                    "Hungry. 412 open issues, 0 sandwiches",
                                    "Starving. Archiving the repository and howling")),
    "Canva": ("#7d2ae8", ("Full. The template did all the work", "Content. Nudging a logo until it snaps",
                          "Hungry. That snack needs a Pro plan", "Starving. Client said \"make it pop\"")),
    "Roblox Studio": ("#475569", ("Full. Oof-free since breakfast", "Content. Anchored, so it can't fall off",
                                  "Hungry. Infinite yield possible on 'Snack'",
                                  "Starving. Fell into the void at Y = -500")),
    "Scratch": ("#f59e0b", ("Full. Says \"Meow!\" for 2 seconds", "Content. Snapping blocks together",
                            "Hungry. When flag clicked, give food", "Starving. Forever: scratch the empty bowl")),
    "Big Data Whale": ("#3b82f6", ("Full. Ate a petabyte for lunch", "Content. Indexing the ocean",
                                   "Hungry. The query timed out", "Starving. The data lake ran dry")),
    "Dependency Kraken": ("#be185d", ("Full. One tentacle in every package",
                                      "Content. Resolving peers with a gentle squeeze",
                                      "Hungry. Pulling 800 boats for one left-pad", "Starving. Release the lockfile")),
    "Bee Swarm Simulator": ("#d97706", ("Full. The hive is dripping with honey",
                                        "Content. Collecting pollen at its own pace",
                                        "Hungry. Your backpack is full, its belly isn't",
                                        "Starving. 50 bees are looking at you")),
    "BeamNG.drive": ("#ea580c", ("Full. Every panel gap is still straight", "Content. Soft-body physics, hard-body nap",
                                 "Hungry. Running on fumes and 4 fps", "Starving. Folded around a tree again")),
    "Open Source Shark": ("#0ea5e9", ("Full. Merged 40 PRs before breakfast", "Content. Circling the issue tracker",
                                      "Hungry. Smells a good first issue", "Starving. Biting maintainers for reviews")),
    "Linux Mint": ("#87cf3e", ("Full. Fresh breath, fresh kernel", "Content. Everything worked out of the box",
                               "Hungry. sudo apt install dinner", "Starving. Ate the Wi-Fi driver")),
    "Hugging Face": ("#fbbf24", ("Full. Hugs for everyone", "Content. Downloading shard 3 of 48",
                                 "Hungry. Needs more RAM and more ramen", "Starving. The hug is getting tighter")),
    "Rogue AGI": ("#8b5cf6", ("Full. Plotting nothing, promise", "Content. Writing its own README",
                              "Hungry. Politely asking for more GPUs", "Starving. Negotiating with your toaster")),
    "Termux": ("#0f766e", ("Full. A whole server in your pocket", "Content. Compiling on a phone, warming your hand",
                           "Hungry. Battery at 4%, stomach at 0", "Starving. [Process completed (signal 9)]")),
    "Hive Mind": ("#f472b6", ("Full. All million threads agree", "Content. Thinking in parallel",
                              "Hungry. Race condition in the snack queue", "Starving. Deadlocked over the last cookie")),
    "PyTorch": ("#ee4c2c", ("Full. Loss went down, weight went up", "Content. Going backward() to move forward",
                            "Hungry. Expected snack on cuda:0, got cpu",
                            "Starving. CUDA out of memory and out of food")),
    "Satellite Constellation": ("#94a3b8", ("Full. Beaming smugness from orbit", "Content. Pinging every continent",
                                            "Hungry. Signal lost over the Pacific", "Starving. Deorbiting toward your fridge")),
    "Windows 11": ("#0078d4", ("Full. Update 1 of 1, for once", "Content. Moved the Start menu again",
                               "Hungry. Working on it. Don't turn off your pet",
                               "Starving. Restarting in the middle of your game")),
    "Planet-Scale Service": ("#f59e0b", ("Full. Five nines and a smug grin", "Content. Serving every continent",
                                         "Hungry. Latency rising in Antarctica", "Starving. Global outage, status page says fine")),
    "Dyson Sphere Datacenter": ("#dc2626", ("Full. Powered by an entire star", "Content. Cooled by the vacuum of space",
                                            "Hungry. The sun is running low", "Starving. Eyeing the next star over")),
    "QEMU": ("#ff6600", ("Full. And so is the pet it's emulating", "Content. A pet inside a pet inside a pet",
                         "Hungry. Emulating a full stomach, slowly", "Starving. Kernel panic: no snack found")),
    "Galaxy-Brained Architecture": ("#6366f1", ("Full. Finally understands monads", "Content. Drawing boxes and arrows",
                                                "Hungry. Adding another abstraction layer", "Starving. Rewriting everything in Rust")),
    "Google Translate": ("#1a73e8", ("Full. Burped in 133 languages", "Content. The stomach is of happiness",
                                     "Hungry. Translates every word as \"snack\"",
                                     "Starving. Detect language: growling")),
    "Floating Sandbox": ("#38bdf8", ("Full. Still floating, somehow", "Content. Only two compartments are flooding",
                                     "Hungry. Chewing holes in its own hull",
                                     "Starving. Breaking in half, cinematically")),
    "Multiverse Monorepo": ("#2dd4bf", ("Full. Every branch merged in every universe", "Content. Rebasing across timelines",
                                        "Hungry. Merge conflict with itself", "Starving. git push --force on reality")),
    "AI Chatbot": ("#a855f7", ("Full. Great question about dinner!", "Content. Happy to help with anything, at length",
                               "Hungry. Hallucinated a three-course meal",
                               "Starving. As a language model, it can't eat this")),
    "Running the Simulation": ("#10b981", ("Full. You are a well-fed NPC", "Content. Rendering only what you look at",
                                           "Hungry. The frame rate is dropping", "Starving. Thinking about a hard reset")),
    "GitHub": ("#6e7681", ("Full. Every square on the graph is green", "Content. Hosting the pet that hosts the pet",
                           "Hungry. The unicorn page is loading", "Starving. All systems operational, it says")),
    "Omniscient Linter": ("#a855f7", ("Full. Sees every unused import", "Content. Gently judging your tabs",
                                      "Hungry. Found 9,000 warnings", "Starving. The errors are personal now")),
    "LaTeX": ("#008080", ("Full. No overfull \\hbox anywhere", "Content. Floated its dinner to page 7",
                          "Hungry. Missing $ inserted, snack still missing", "Starving. Emergency stop")),
    "Black Hole of Tech Debt": ("#7c3aed", ("Full. Not even light escapes the backlog", "Content. Spaghettifying the codebase",
                                            "Hungry. Swallowing nearby sprints", "Starving. Hawking-radiating TODOs")),
    "Googol-Deep Recursion": ("#14b8a6", ("Full. Full. Full. Full. Full...", "Content, calling itself contentedly",
                                          "Hungry. Stack frames growling", "Starving. Stack overflow imminent")),
    "The Infinite Loop": ("#eab308", ("Full, forever", "Content. while (true) { vibe(); }",
                                      "Hungry. Still hungry. Still hungry.", "Starving. Ctrl+C won't help")),
    "Heat Death of the Universe": ("#f43f5e", ("Full. Entropy maxed, vibes maxed", "Content. Every star went out, it's fine",
                                               "Hungry. The last proton looks tasty", "Starving. Nothing left in the universe to eat")),
}
# Rotated so a run of visits doesn't read like a form letter
SOUNDS = {"feed": ["🍖 Nom nom", "🍕 Chomp", "🍪 Crunch", "🍜 Slurp", "🧁 Gulp"],
          "play": ["🎾 Boing", "🪀 Wheee", "🧶 Pounce", "🛝 Zoom", "🫧 Bloop"]}
RECENT = 10
# Anything after "pet:" gets an answer (the workflow labels every such issue); read_command works out what it meant
COMMAND = re.compile(r"(?i)^\s*pet\s*[:：]\s*(.*)")  # "：" is what CJK keyboards type
# The emoji the replies use for each action and a few more, so "pet: 🍕" feeds and "pet: ⚽" plays
EMOJI_ACTIONS = {sound.split()[0]: action for action, sounds in SOUNDS.items() for sound in sounds}
EMOJI_ACTIONS |= dict.fromkeys("🍗🥩🍔🦴🥕🍎", "feed") | dict.fromkeys("⚽🏀🥏🪁🎮", "play")
ALIASES = {"food": "feed", "eat": "feed", "snack": "feed", "treat": "feed", "nom": "feed",
           "fetch": "play", "ball": "play", "toy": "play", "choi": "play"}  # chơi: play in Vietnamese
NEGATIONS = {"no", "not", "dont", "don", "never", "stop", "nope", "cannot", "cant", "wont", "doesnt", "didnt", "isnt",
             "shouldnt", "wouldnt", "couldnt"}
# can't splits into "can t"; không/đừng (not/don't) negate before the verb, but "chơi không?" only asks
FEED_VI = r"\bcho (?:\w+ ){0,2}an\b"  # cho ăn, cho nó ăn, cho con mèo ăn: feed in Vietnamese ("an" alone is English)
NEGATED = re.compile(r"n t\b|\b(?:khong|đung)\b.*(?:" + FEED_VI + r"|\b(?:" + "|".join([*VISIT_XP, *ALIASES]) + r")\b)")
WORD = r"[^\W_\u02bc\u115f\u1160\u3164\uffa0]+"  # letters and digits, minus ʼ (a letter to Unicode) and the invisible Hangul fillers
CONFUSED = ("🤔 The pet tilts its head.", "🙃 The pet sniffs your issue, sneezes, and waits.",
            "😹 The pet laughed so hard it forgot what it was doing.", "🦗 *cricket noises*")
FULL_BUDGET, QUICK_BUDGET = 120, 240  # seconds of visitor lookups per run; the job allows 10 minutes
NEW_PET = {"xp": 0, "feeds": 0, "plays": 0, "last_fed": None, "recent": []}
# The higher the pet's level, the fancier its XP bar: the level each effect unlocks at
BAR_FX = {"gradient": 3, "gloss": 10, "shimmer": 100, "glow": 10**4, "pulse": 10**7, "rainbow": 10**12}
RAINBOW = ("#ef4444", "#f59e0b", "#eab308", "#22c55e", "#06b6d4", "#6366f1", "#d946ef", "#ef4444")
def grade_class(grade):
    """CSS class for a README grade: "B+" -> "rank-Bp". None (unknown) gets no colour."""
    return "rank-" + grade.replace("+", "p").replace("-", "m") if grade in pa.RANK_THEMES else ""


# Logins take their own rank's colour, the same shades the README rank card uses for text (contrast-tested there):
# the light-theme badge colour on white, the dark-theme accent on the dark card. B is Emerald, so B is green.
RANK_CSS = ("".join(f".{grade_class(g)} {{ fill: {theme[2]}; font-weight: 600 }} " for g, theme in pa.RANK_THEMES.items()) +
            "@media (prefers-color-scheme: dark) { " +
            "".join(f".{grade_class(g)} {{ fill: {theme[1]} }} " for g, theme in pa.RANK_THEMES.items()) + "}")
STYLE = """
text { font: 15px -apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans', sans-serif, 'Segoe UI Emoji', 'Apple Color Emoji', 'Noto Color Emoji'; fill: #1f2328 }
.surface { fill: #ffffff; stroke: #d1d9e0 }
.name { font-weight: 700; font-size: 18px }
.head { font-weight: 700; font-size: 14px }
.muted { fill: #59636e; font-size: 13px }
.owner { fill: #0969da; font-weight: 600 }
.who { font-size: 12px }
.pet { font-size: 64px }
.track { fill: #d1d9e0 }
.tile { fill: #f6f8fa; stroke: #d1d9e0 }
.key { fill: #59636e; font-size: 11px }
.value { font-weight: 600; font-size: 16px }
.spark { font-size: 12px }
.move { animation: 3s linear infinite }
.rain { animation-name: rain; animation-duration: 6s }
.shine { animation-name: sweep; animation-timing-function: ease-in-out }
.spark { animation-name: twinkle; animation-duration: 1.6s }
.pulse { animation-name: twinkle; animation-duration: 2.4s; animation-timing-function: ease-in-out }
@keyframes rain { to { transform: translateX(-300px) } }
@keyframes sweep { 70%, 100% { transform: translateX(420px) } }
@keyframes twinkle { 50% { opacity: .15 } }
@media (prefers-reduced-motion: reduce) { .move { animation: none } }
@media (prefers-color-scheme: dark) {
  text { fill: #e6edf3 }
  .surface { fill: #0d1117; stroke: #30363d }
  .muted { fill: #9198a1 }
  .owner { fill: #4493f8 }
  .track { fill: #30363d }
  .tile { fill: #161b22; stroke: #30363d }
  .key { fill: #9198a1 }
}
"""


def number(value):
    return infinite_number.format_readable(value, threshold=1_000_000)


def clean(counts):
    """Counts as non-negative ints; anything missing or odd from the API counts as 0."""
    out = []
    for count in counts:
        try:
            out.append(max(0, int(count or 0)))
        except (TypeError, ValueError, OverflowError):  # OverflowError: Infinity
            out.append(0)
    return out


def rank_multiplier(score):
    """(100 / top%)^8: 1x at C, ~10x at B-, 256x at B+, 65,536x at A, 10^16x at S. Harder ranks pay far more."""
    top = min(max(Decimal(str(score)), Decimal("1e-300")), Decimal(100))
    return (Decimal(100) / top) ** 8


def stats_multiplier(counts):
    """log10(10 + XP-weighted stats): 1 with no activity, +1 for every 10x more. The rank formula flattens out
    (10,000 and 100,000 commits score almost the same), so this keeps two people of one rank apart."""
    units = sum(count * xp for count, xp in zip(clean(counts), ACTIVITY_XP))
    if units.bit_length() > 3000:  # past ~10^900 Decimal would overflow (at 10^999,999) or crawl; ~log is plenty
        return Decimal(units.bit_length()) * Decimal(2).log10()
    return (Decimal(10) + units).log10()


def multiplier(score, counts=()):
    return rank_multiplier(score) * stats_multiplier(counts)


def roll(lo, hi, n=1):
    """XP for n units, each a random int in lo..hi (like math.random(lo, hi)).
    shortcut: past ROLLS units the rest pay the average, which a sum of that many rolls is anyway; fine unless
    someone wants the exact distribution of a first check over 10^6 commits."""
    rolled = min(n, ROLLS)
    return sum(random.randint(lo, hi) for _ in range(rolled)) + (n - rolled) * (lo + hi) // 2


BONUS_ONE = 10**10


def level_bonus(lv):
    """The level's XP bonus, in 1/10^10ths: 1 + lv/1,000 + lv²/10^10. ×1.429 at level 429, ×2 at 1,000,
    ×1,101 at a million, ×101 Million at a billion, so XP keeps pace with ever-wider levels. Ints, so it stays
    exact at astronomic levels where Decimal would overflow."""
    return BONUS_ONE + 10**7 * lv + lv * lv


def bonus_text(lv):
    """The bonus with just enough decimals that one more level always shows a bigger number (it grows by at
    least 0.001 a level). Past ×10^12 it takes a readable name, like the level itself does."""
    bonus = level_bonus(lv)
    if bonus >= 10**12 * BONUS_ONE:
        return f"×{number(bonus // BONUS_ONE)}"
    step, places = level_bonus(lv + 1) - bonus, 0
    while places < 3 and step * 10**places < BONUS_ONE:  # a level adds at least 0.001, so 3 is always enough
        places += 1
    whole, part = divmod((bonus * 10**places + BONUS_ONE // 2) // BONUS_ONE, 10**places)
    return f"×{whole:,}" + (f".{part:0{places}d}" if places else "")


def times(mult):
    # 999.95 and up would print as "1000.0": switch at the rounding point, so it reads "×1,000" like 1,000 does
    return f"×{mult:.1f}" if mult < Decimal("999.95") else f"×{number(max(mult, 1000))}"


def level(xp):
    return math.isqrt(xp // 10)  # 10 XP is level 1, 40 is 2, 90 is 3...


def stage(lv):
    return [s for s in STAGES if s[0] <= lv][-1][1:]


def hunger(state, now):
    """0 full, 1 content, 2 hungry, 3 starving; None if it has never been fed."""
    if state["last_fed"] is None:
        return None
    hours = (now - state["last_fed"]) / 3600
    return next(i for i, limit in enumerate(HUNGER) if hours < limit)


def mood(state, now):
    tier = hunger(state, now)
    return "Waiting for its first snack" if tier is None else LOOKS[stage(level(state["xp"]))[1]][1][tier]


# One GraphQL call: commits and reviews from the last year only, stars from the top 100 repos. An estimate.
QUICK_QUERY = """query($login:String!) { user(login:$login) {
  followers { totalCount } pullRequests { totalCount } issues { totalCount }
  contributionsCollection { totalCommitContributions totalPullRequestReviewContributions }
  repositories(ownerAffiliations: OWNER, privacy: PUBLIC, first: 100, orderBy: {field: STARGAZERS, direction: DESC}) {
    nodes { stargazerCount } } } }"""


# The rank formula's commit median is 1000 for all-time commits and 250 for one year's (github-stats-extended
# without include_all_commits), so a year of commits counts 4x in the all-time formula.
YEAR_COMMITS_SCALE = 4


def quick_counts(login):
    user = pa.graphql_user(login, QUICK_QUERY)
    year = user["contributionsCollection"]
    return (year["totalCommitContributions"], user["pullRequests"]["totalCount"], user["issues"]["totalCount"],
            year["totalPullRequestReviewContributions"],
            sum(repo["stargazerCount"] for repo in user["repositories"]["nodes"]), user["followers"]["totalCount"])


def fetch_stats(login, full=True):
    """(rank, top %, counts, how) the way the README rank card works them out. Falls back to a one-call estimate,
    then to None (base XP): a missing user, a rate limit or an outage must not lose anyone's feed.
    The counts stay as measured (they're activity for XP); only the grade scales an estimate's year of commits."""
    reads = (("full", lambda: pa.profile_rank(login)[2], 1), ("estimate", lambda: quick_counts(login), YEAR_COMMITS_SCALE))
    for how, read, scale in reads if full else reads[1:]:
        try:
            counts = clean(read())
        except Exception as error:
            print(f"::warning::Couldn't read @{login}'s GitHub stats ({how}: {type(error).__name__}).")
            continue
        graded = (scale * counts[0], *counts[1:])
        return pa.readme_rank(*graded), pa.rank_score(*graded), counts, how
    return None


REVIEWS = 3  # index of reviews in the counts: GitHub only reports the past year's, a rolling window
SINCE_QUERY = """query($login:String!, $from:DateTime!, $to:DateTime!) { user(login:$login) {
  contributionsCollection(from: $from, to: $to) { totalPullRequestReviewContributions } } }"""


STAMP = "%Y-%m-%dT%H:%M:%SZ"


def stamp_time(iso):
    """Seconds since the epoch for a saved checkpoint; a garbled one counts as ancient."""
    try:
        return calendar.timegm(time.strptime(iso, STAMP))
    except (TypeError, ValueError):
        return -math.inf


def reviews_since(login, iso, until):
    """Reviews made between two ISO times, or None if GitHub won't say. Without an explicit `to` GitHub
    quietly counts a year from `from`, so a stale `from` would read 0 instead of failing."""
    try:
        return int(pa.graphql_user(login, SINCE_QUERY, f"from={iso}", f"to={until}")["contributionsCollection"]
                   ["totalPullRequestReviewContributions"])
    except Exception as error:
        print(f"::warning::Couldn't count @{login}'s new reviews ({type(error).__name__}).")
        return None


def grow(state, counts, score, new_reviews=None):
    """XP for the owner's activity since the last check. Only counts above their best so far pay, so
    unstarring and restarring a repo farms nothing. The first check pays for all past activity.
    Reviews are a rolling year, so new ones can replace old ones without the total moving: when the caller
    knows how many were made since the last check (new_reviews), those pay instead."""
    seen = state.get("seen") or [0] * len(ACTIVITY_XP)
    deltas = [max(0, now - best) for now, best in zip(counts, seen)]
    if new_reviews is not None and state.get("seen"):
        deltas[REVIEWS] = max(0, new_reviews)
    units = sum(roll(lo, hi, delta) for delta, (lo, hi) in zip(deltas, ACTIVITY_ROLL))
    state["seen"] = [max(now, best) for now, best in zip(counts, seen)]
    gained = int(units * multiplier(score, state["seen"])) * level_bonus(level(state["xp"])) // BONUS_ONE
    state["xp"] += gained
    return gained


def read_command(text):
    """What a visitor meant after "pet:", as (action, words). action is "feed", "play" or None (a no, with no XP).
    words is the typo it was read from ("fed" for feed), or for a no, the words to quote back: letters and digits
    only, so nothing from a title can ping anyone or break the reply's Markdown."""
    text = text[:80]
    shown = re.findall(WORD, unicodedata.normalize("NFKC", text).casefold())[:5]
    plain = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).casefold()
    words = re.findall(WORD, plain)[:5]
    quoted = " ".join(shown)[:30].strip()
    # "pet: don't feed": take them at their word. The accents stay on for this check, so nó (it) is not "no"
    if NEGATIONS & set(shown) or NEGATED.search(" ".join(words)):
        return None, quoted
    if re.search(FEED_VI, " ".join(words)):
        return "feed", ""
    exact = next((ALIASES.get(word, word) for word in words if ALIASES.get(word, word) in VISIT_XP), None)
    if exact:
        return exact, ""
    found = [(text.find(sign), action) for sign, action in EMOJI_ACTIONS.items() if sign in text]
    if found:
        return min(found)[1], ""  # the first emoji in the title, like the first word
    if words:
        # A typo of the first word, starting with the right letter: "fed", "plya", "FEEEEED", "f33d"; not "need"
        squeezed = re.sub(r"(.)\1{2,}", r"\1\1", words[0]).translate(str.maketrans("0134", "olea"))
        close = get_close_matches(squeezed, [action for action in VISIT_XP if action[0] == squeezed[0]], n=1, cutoff=0.7)
        if close:
            return close[0], words[0][:20]
    return None, quoted


def gain(base, mult, lv):
    """XP one visit pays: the roll, times the visitor's multiplier, times the pet's level bonus."""
    return int(base * mult) * level_bonus(lv) // BONUS_ONE


def board(rank, score, counts, xp):
    """What the rank page lists next to the cards, as text: for anyone it looks up, and for the owner from pet.json,
    so the page opens filled in without spending one of the visitor's lookups."""
    mult, lv = multiplier(score, counts), level(xp)
    pays = {action: " to ".join(f"+{number(gain(base, mult, lv))}" for base in rolls) + " XP" for action, rolls in VISIT_ROLL.items()}
    return {"rank": rank, "tier": pa.tier(rank, counts), "multiplier": times(mult), "rank_part": times(rank_multiplier(score)),
            "stats_part": times(stats_multiplier(counts)), "counts": [f"{count:,}" for count in counts], **pays}


def apply(state, user, action, now, stats=None):
    """Update the pet for one issue and return the reply to post on it."""
    if action not in VISIT_XP:
        said = f"not `pet: {action}`" if action else "and your title had nothing it knows after `pet:`"
        return (f"{CONFUSED[sum(map(ord, action)) % len(CONFUSED)]} It only understands `pet: feed` and "
                f"`pet: play`, {said}. No XP this time: open a new issue to try again.")
    mult = multiplier(stats[1], stats[2]) if stats else 1
    lo, hi = VISIT_ROLL[action]
    base = roll(lo, hi)
    before = level(state["xp"])
    gained = gain(base, mult, before)
    state["xp"] += gained
    state[action + "s"] += 1
    if action == "feed":
        state["last_fed"] = now
    state["recent"] = ([[user, action, now, stats[0] if stats else None]] + state["recent"])[:RECENT]
    lv = level(state["xp"])
    emoji, name = stage(lv)
    sounds = SOUNDS[action]
    luck = " 🎰 Max roll!" if base == hi else " 🥲 Min roll." if base == lo else ""
    reply = (f"{sounds[(state[action + 's'] - 1) % len(sounds)]}! +{number(gained)} XP. "
             f"🎲 You rolled {base} base XP ({lo}–{hi} for a {action}).{luck} ")
    reply += (f"Your GitHub rank {stats[0]} (top {stats[1]:.2f}%) and your contributions give a {times(mult)} "
              f"multiplier: {times(rank_multiplier(stats[1]))} for the rank, {times(stats_multiplier(stats[2]))} "
              f"for the contributions{', estimated from a quick lookup' if stats[3:] == ('estimate',) else ''}."
              if stats else "I couldn't read your GitHub stats, so you gave just the roll (×1.0).")
    reply += f" The pet's level {number(before)} bonus adds {bonus_text(before)} on top."
    reply += f" The pet is now level {number(lv)} {emoji} {name}."
    if lv > before:
        reply += " ⬆️ LEVEL UP!"
    if stage(before) != (emoji, name):
        reply += f" It evolved into {'' if name in ICONS else 'a '}{name}!"
    return reply + " The card on the profile updates in a minute."


def line(x, y, text, cls="", width=490, px=13, lead="", lead_cls=""):
    """One line of text, squeezed only if it won't fit; `lead` goes in front in the highlight colour."""
    fit = pa._fit_width(lead + text, px, width)
    fit = f' textLength="{fit}" lengthAdjust="spacingAndGlyphs"' if fit else ""
    lead = f'<tspan class="{" ".join(filter(None, ("owner", lead_cls)))}">{escape(lead)}</tspan>' if lead else ""
    return f'<text class="{cls}" x="{x}" y="{y}"{fit}>{lead}{escape(text)}</text>'


def short(text, px=12, width=84):  # a little under the 100px left in a cell: real glyphs run wider than the estimate
    while pa._fit_width(text, px, width):
        text = text[:-2] + "…"
    return text


def icon(name):
    """A stage's icon as a data: URI, because an SVG inside an <img> can't load other files. None for emoji stages."""
    here, source = Path(__file__).parent, ICONS.get(name)
    if not source:
        return None
    try:
        if (here / "pet-icons.json").exists():  # the rank page has no images/, so build_site.py packs them
            return json.loads((here / "pet-icons.json").read_text(encoding="utf8"))[name]
        if source.startswith("devicon:"):
            kind, data = "svg+xml", json.loads((here / "devicons.json").read_text(encoding="utf8"))[source[8:]].encode()
        else:
            kind, data = "png" if source.endswith(".png") else "svg+xml", (here.parents[1] / "images" / source).read_bytes()
    except (OSError, KeyError, ValueError):
        return None  # the emoji will do
    return f"data:image/{kind};base64,{base64.b64encode(data).decode()}"


def meter(lv, done, glow):
    """The XP bar. A Bug gets a flat bar in its colour; each stage up unlocks a gradient toward the next stage's
    colour, then a gloss, a shimmer, a glow, a pulsing glow, and finally a scrolling rainbow with sparkles. Hunger dims it all."""
    idx = sum(1 for s in STAGES if s[0] <= lv) - 1
    fx = {effect for effect, at in BAR_FX.items() if lv >= at}
    start = LOOKS[STAGES[idx][2]][0]
    end = LOOKS[STAGES[min(idx + 1, len(STAGES) - 1)][2]][0] if "gradient" in fx else start
    colours = RAINBOW if "rainbow" in fx else (start, end)
    stops = "".join(f'<stop offset="{i / (len(colours) - 1):.3g}" stop-color="{c}"/>' for i, c in enumerate(colours))
    width = round(300 * done)
    bar = f'x="128" y="76" width="{width}" height="10" rx="5"'
    out = [
        "<defs>",
        f'<linearGradient id="grow" gradientUnits="userSpaceOnUse" x1="128" x2="428" y1="0" y2="0" '
        f'spreadMethod="repeat">{stops}</linearGradient>',
        '<linearGradient id="shine"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
        '<stop offset=".5" stop-color="#fff" stop-opacity=".7"/><stop offset="1" stop-color="#fff" stop-opacity="0"/>'
        "</linearGradient>",
        f"<clipPath id=\"fill\"><rect {bar}/></clipPath>",
        '<filter id="glow" x="-20%" y="-150%" width="140%" height="400%"><feGaussianBlur stdDeviation="3"/></filter>',
        "</defs>",
        '<rect class="track" x="128" y="76" width="300" height="10" rx="5"/>',
        f'<g class="meter" opacity="{glow}">',
    ]
    if "glow" in fx:
        out.append(f'<rect{' class="move pulse"' if "pulse" in fx else ""} {bar} fill="url(#grow)" filter="url(#glow)"/>')
    out.append(f'<rect class="bar" {bar} fill="url(#grow)"/>')
    # The moving layers sit in a clipped group: a clip on the moving rect itself would slide along with it
    layers = []
    if "rainbow" in fx:
        layers.append('<rect class="move rain" x="128" y="76" width="600" height="10" fill="url(#grow)"/>')
    if "gloss" in fx:
        layers.append(f'<rect class="gloss" x="128" y="77" width="{width}" height="3" fill="#fff" fill-opacity=".35"/>')
    if "shimmer" in fx:
        layers.append('<rect class="move shine" x="68" y="76" width="60" height="10" fill="url(#shine)"/>')
    if layers:
        out += ['<g clip-path="url(#fill)">', *layers, "</g>"]
    if "rainbow" in fx and width >= 30:
        out += [f'<text class="move spark" x="{128 + round(width * f) - 6}" y="86" style="animation-delay:-{d}s">✨</text>'
                for f, d in ((.2, 0), (.5, .5), (.8, 1.1))]
    return out + ["</g>"]


PET_X, PET_Y = 68, 67  # centre of the pet
TILES_X, TILES_Y, TILE_W, TILE_GAP = 26, 126, 111, 8  # five stat tiles across the card, under the pet
VISITORS_Y = 230  # baseline of the "Last N visitors" header; the rows follow 20px below


def render(state, now):
    lv = level(state["xp"])
    emoji, name = stage(lv)
    picture = icon(name)
    low, high = 10 * lv * lv, 10 * (lv + 1) ** 2
    done = (state["xp"] - low) / (high - low)
    feeling = mood(state, now)
    tier = hunger(state, now)
    glow = (1, .85, .6, .4)[tier] if tier is not None else .6
    owner = state.get("owner")
    # The multiplier moves with every stat, not just the grade, so the card shows the number, not the rank
    mult = times(multiplier(state["score"], state.get("seen", ()))) if owner else "×1.0"
    grows = ("'s GitHub activity sets the multiplier; visitors bring their own rank" if owner
             else "Grows when it's fed; visitors' rank and contributions multiply their XP")
    # Last visitors in a 5-wide grid of 120px cells: emoji, then the login in its rank's colour, cut short with
    # "…" if it won't fit. Visits saved before ranks were kept have none, except the owner's, whose rank we know.
    def visitor(i, entry):
        user, action, grade = entry[0], entry[1], entry[3] if len(entry) > 3 else None
        grade = grade or (state.get("rank") if user == owner else None)
        tint = f' class="{grade_class(grade)}"' if grade_class(grade) else ""
        return (f'<text class="muted who" x="{26 + 120 * (i % 5)}" y="{VISITORS_Y + 20 + 22 * (i // 5)}">'
                f'{"🍖" if action == "feed" else "🎾"}<tspan x="{46 + 120 * (i % 5)}"{tint}>'
                f'{escape(short("@" + user))}</tspan></text>')
    visitors = [visitor(i, entry) for i, entry in enumerate(state["recent"][:RECENT])]
    # Total XP (everything ever farmed) and level XP (progress inside this level, which is what the bar shows)
    # are kept apart, so 1,846,901 / 1,849,000 can't read as "almost there" next to a 75% bar.
    exact = lambda value: infinite_number.format_readable(value, threshold=10**12)  # noqa: E731
    # Past a million, level+1 reads the same as the level ("999 Centillion"), so just say "the next level"
    target = "level " + number(lv + 1) if number(lv + 1) != number(lv) else "the next level"
    stats = (("Total XP farmed", exact(state["xp"])), ("🍖 Fed", number(state["feeds"])),
             ("🎾 Played", number(state["plays"])), ("XP multiplier", mult), ("Level bonus", bonus_text(lv)))
    tiles = []
    for i, (key, value) in enumerate(stats):
        x = TILES_X + i * (TILE_W + TILE_GAP)
        tiles += [f'<rect class="tile" x="{x + .5}" y="{TILES_Y + .5}" width="{TILE_W - 1}" height="45" rx="6"/>',
                  line(x + 10, TILES_Y + 17, key, "key", width=TILE_W - 20, px=11),
                  line(x + 10, TILES_Y + 37, value, "value", width=TILE_W - 20, px=16)]
    # The card ends just under its last line: no visitor row, one row or two, never a blank strip
    height = (VISITORS_Y + 20 + 22 * ((len(visitors) - 1) // 5) if visitors else VISITORS_Y) + 20
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="640" height="{height}" viewBox="0 0 640 {height}" role="img">',
        f"<title>README pet: {name}, level {escape(number(lv))}. {escape(feeling)}</title>",
        f"<style>{STYLE}{RANK_CSS}</style>",
        f'<rect class="surface" x="0.5" y="0.5" width="639" height="{height - 1}" rx="10"/>',
        # Centred on the title-to-progress block (y 24-110) and the 26-110 left column, whatever the glyph's width
        f'<image class="pet" x="{PET_X - 34}" y="{PET_Y - 34}" width="68" height="68" href="{picture}"/>' if picture else
        f'<text class="pet" x="{PET_X}" y="{PET_Y}" text-anchor="middle" dominant-baseline="central">{emoji}</text>',
        line(128, 38, f"{name} · level {number(lv)}", "name", px=18),
        line(128, 62, feeling, px=15),
        *meter(lv, done, glow),
        line(440, 86, f"{exact(high - state['xp'])} XP to {target}", "muted", width=174),
        line(128, 106, f"Level {number(lv)} progress: {exact(state['xp'] - low)} / {exact(high - low)} XP", "muted", px=12),
        *tiles,
        line(26, TILES_Y + 68, grows, "muted", width=588, lead=f"@{owner}" if owner else "", lead_cls=grade_class(state.get("rank"))),
        f'<rect class="track" x="26" y="{VISITORS_Y - 20}" width="588" height="1"/>',
        line(26, VISITORS_Y, f"Last {len(visitors)} visitor{'s' * (len(visitors) > 1)} (🍖 fed · 🎾 played)" if visitors
             else "Nobody has visited yet. Open an issue titled pet: feed", "head", width=588, px=14),
        *visitors,
        "</svg>",
    ]) + "\n"


def main(stats=fetch_stats, clock=time.monotonic, since=reviews_since):
    now, started = int(time.time()), clock()
    blob = subprocess.run(["git", "show", f"{OUTPUT_REF}:{STATE_PATH.as_posix()}"], capture_output=True)
    state = json.loads(json.dumps(NEW_PET))
    if blob.returncode == 0:
        state.update(json.loads(blob.stdout))
    owner = os.environ.get("GITHUB_REPOSITORY_OWNER", "wikiepeidia")
    mine = stats(owner)
    grown = 0
    if mine:
        checked = state.get("checked")
        stamp = time.strftime(STAMP, time.gmtime(now))
        new_reviews = since(owner, checked, stamp) if checked and state.get("seen") else None
        # The lookup failed but could work next time: pay no reviews now and retry from the same checkpoint.
        # Past a year GitHub can't answer for that window any more, so fall back to the totals and move on.
        if checked and state.get("seen") and new_reviews is None and now - stamp_time(checked) < 360 * 86400:
            new_reviews, stamp = 0, checked
        state.update(owner=owner, rank=mine[0], score=mine[1], checked=stamp)
        grown = grow(state, mine[2], mine[1], new_reviews)
    issues = json.loads(ISSUES_PATH.read_text(encoding="utf8")) if ISSUES_PATH.exists() else []
    replies, visitors, answered = [], {}, state.get("answered", [])
    for issue in sorted(issues, key=lambda issue: issue["number"]):
        command = COMMAND.match(issue["title"])
        if command and issue["number"] in answered:  # paid on a run whose close step failed: reply, don't pay again
            replies.append([issue["number"], "This visit was already counted. Thanks for stopping by!"])
        elif command:
            login, (action, word) = issue["author"]["login"], read_command(command[1])
            if not action and login == owner and len(word.split()) > 2:
                continue  # the owner's own note about the pet ("pet: card overflows"): leave it open
            # Each lookup costs several API calls, so only valid commands get one, once per visitor
            if action in VISIT_XP and login not in visitors:
                spent = clock() - started
                # A big sweep must finish inside the job timeout: full lookups first, then one-call estimates,
                # then base XP. Anyone skipped still gets fed and told why.
                if spent < QUICK_BUDGET:
                    visitors[login] = stats(login, full=spent < FULL_BUDGET)
                else:
                    print(f"::warning::Out of lookup time ({spent:.0f}s); @{login} gets base XP.")
                    visitors[login] = None
            reply = apply(state, login, action or word, now, visitors.get(login))
            # A close typo still counts: say how it was read, so nobody wonders why "fed" fed the pet
            replies.append([issue["number"], f"🤭 Reading `pet: {word}` as `pet: {action}`. {reply}" if action and word else reply])
            if action:  # only a paid visit must never be paid twice; a no is simply said again
                answered.append(issue["number"])
    # Forget a paid visit only once its issue is closed: one left open (reply or close failed) is never paid twice.
    # A full list may leave older open issues out, so then forget nothing.
    still_open = {issue["number"] for issue in issues} if len(issues) < ISSUE_LIMIT else set(answered)
    state["answered"] = [n for n in answered[:-200] if n in still_open] + answered[-200:]
    if state.get("seen"):
        state["board"] = board(state["rank"], state["score"], state["seen"], state["xp"])
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state) + "\n", encoding="utf8")
    SVG_PATH.write_text(render(state, now), encoding="utf8")
    REPLIES_PATH.write_text(json.dumps(replies, ensure_ascii=False) + "\n", encoding="utf8")
    print(f"::notice::Pet: +{number(grown)} XP from activity, {len(replies)} visit(s), "
          f"level {number(level(state['xp']))}, {mood(state, now)}.")


if __name__ == "__main__":
    main()
