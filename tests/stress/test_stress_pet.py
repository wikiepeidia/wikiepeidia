"""Stress and property tests for the README pet (.github/scripts/pet.py) and its workflow.

Loads its own copy of pet.py (like tests/test_pet.py does), so test_pet's module-level patches of `roll` and
`level_bonus` never reach it: every test here pays the real dice and the real level bonus.
test_bug_* tests fail on purpose until the bug they name is fixed."""

import importlib.util
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = ROOT / ".github" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
import metrics as pa  # noqa: E402
import pet  # noqa: E402

HOUR = 3600
# Hostile login material: XML specials, quotes, bidi overrides, zero-width joiners, emoji, bot suffixes
NASTY = ["<", ">", "&", '"', "'", "&amp;", "]]>", "<!--", "‮", "​", "‍", "👍🏽", "🏳️‍🌈",
         "[bot]", "W", "i", "-", "a", "Z", "9", "ا", "﻿"]


def new_pet():
    return json.loads(json.dumps(pet.NEW_PET))


def nasty_login(rng):
    return "".join(rng.choice(NASTY) for _ in range(rng.randint(1, 39)))


def run_main(tmp, issues, saved=None, stats=lambda login, full=True: None, since=lambda *a: 0, **more):
    """One pet.py run in tmp, with `saved` (a pet.json text) standing in for the pet-output branch."""
    def git_show(cmd, **kwargs):
        if saved is not None:
            return subprocess.CompletedProcess(cmd, 0, saved.encode(), b"")
        return subprocess.CompletedProcess(cmd, 128, b"", b"")
    cwd = os.getcwd()
    os.chdir(tmp)
    try:
        Path("pet-issues.json").write_text(json.dumps(issues), encoding="utf8")
        with patch.object(pet.cli.subprocess, "run", git_show), patch("builtins.print"):
            pet.main(stats=stats, since=since, **more)
        return (Path("images/pet.json").read_text(encoding="utf8"),
                json.loads(Path("pet-replies.json").read_text(encoding="utf8")),
                Path("images/pet.svg").read_text(encoding="utf8"))
    finally:
        os.chdir(cwd)


class TestBugs(unittest.TestCase):
    def test_bug_clean_infinite_count(self):
        # clean() promises "anything odd from the API counts as 0"; an Infinity (json.loads accepts it) raises OverflowError
        self.assertEqual(pet.clean([float("inf"), float("-inf"), float("nan")]), [0, 0, 0])

    def test_bug_times_rounds_up_to_unformatted_thousand(self):
        # A multiplier of 999.95-999.99 should read like 1,000 does ("×1,000"), not "×1000.0" with no separator
        self.assertEqual(pet.times(Decimal(1000)), "×1,000")
        self.assertEqual(pet.times(Decimal("999.97")), "×1,000")

    def test_bug_rerun_with_same_open_issues_feeds_twice(self):
        # If the close step fails (or the job is re-run) after the card was published, the next run sees the same
        # open issue again; it should not pay the same issue twice
        issues = [{"number": 7, "title": "pet: feed", "author": {"login": "alice"}}]
        with tempfile.TemporaryDirectory() as tmp:
            first, _, _ = run_main(tmp, issues)
            second, replies, _ = run_main(tmp, issues, saved=first)
        self.assertEqual(len(replies), 1)  # the issue still gets its reply so it can be closed
        self.assertEqual(json.loads(second)["feeds"], json.loads(first)["feeds"])
        self.assertEqual(json.loads(second)["xp"], json.loads(first)["xp"])

    def test_bug_old_paid_visit_still_open_is_never_paid_again(self):
        # Codex round 4: issue 7 was paid but its close failed; 250 newer paid visits later it must still be remembered
        saved = json.dumps(pet.NEW_PET | {"xp": 10, "feeds": 1, "answered": [7, *range(100, 350)]})
        issue = {"number": 7, "title": "pet: feed", "author": {"login": "alice"}}
        with tempfile.TemporaryDirectory() as tmp:
            state, replies, _ = run_main(tmp, [issue], saved=saved)
            self.assertEqual((json.loads(state)["xp"], json.loads(state)["feeds"]), (10, 1))
            self.assertEqual(replies, [[7, "This visit was already counted. Thanks for stopping by!"]])
            self.assertEqual(json.loads(state)["answered"], [7, *range(150, 350)])  # closed old ones are forgotten
            # Once closed it can go; while the list of open issues is full, nothing is forgotten
            self.assertEqual(json.loads(run_main(tmp, [], saved=state)[0])["answered"], list(range(150, 350)))
            other = [{"number": n, "title": "hello", "author": {"login": "bob"}} for n in range(1000, 1000 + pet.ISSUE_LIMIT)]
            self.assertEqual(json.loads(run_main(tmp, other, saved=saved)[0])["answered"], [7, *range(100, 350)])
        workflow = (ROOT / ".github" / "workflows" / "pet.yml").read_text(encoding="utf8")
        self.assertIn(f"--state open --limit {pet.ISSUE_LIMIT} ", workflow)

    def test_workflow_starts_for_every_title_the_parser_accepts(self):
        # Every title pet.py treats as a command starts the workflow on `issues: opened` (GitHub's contains() ignores
        # case), and only those get the pet label: the tag step re-checks with the same pattern as COMMAND
        workflow = (ROOT / ".github" / "workflows" / "pet.yml").read_text(encoding="utf8")
        needle = re.search(r"contains\(github\.event\.issue\.title, '([^']*)'\)", workflow)[1]
        tag = re.compile("(?i)" + re.search(r'\[\[ "\$TITLE" =~ (\S+) \]\]', workflow)[1].replace("[[:space:]]", r"\s"))
        for title in ("pet: feed", "PET: play", " pet: feed", "pet : play", "\tpet:feed"):
            with self.subTest(title=title):
                self.assertIsNotNone(pet.COMMAND.match(title))
                self.assertIn(needle.lower(), title.lower())
                self.assertIsNotNone(tag.match(title))
        for title in ("Petition to add dark mode", "my pet: feed", "pets are cool", "carpet: clean"):
            with self.subTest(title=title):
                self.assertIsNone(pet.COMMAND.match(title))
                self.assertIsNone(tag.match(title))

class TestMessyIssueTitles(unittest.TestCase):
    """Visitors type whatever they like after "pet:". Every such issue gets one reply and is closed; real commands,
    close typos and the reply emoji pay; anything else gets a playful no, and nothing from the title can ping anyone
    or break the reply's Markdown."""

    TAGGED = re.compile(r"(?i)^\s*pet\s*[:：]")  # what the workflow's tag step labels and the sweep must answer

    def test_what_each_kind_of_title_does(self):
        cases = {"feed": ("feed", ""), "FEED!!!": ("feed", ""), "fëëd": ("feed", ""), "ｆｅｅｄ": ("feed", ""),
                 "please feed him": ("feed", ""), "🍕": ("feed", ""), "give 🎾": ("play", ""),
                 "fed": ("feed", "fed"), "feeed": ("feed", "feeed"), "plya": ("play", "plya"),
                 "playing": ("play", "playing"), "dance": (None, "dance"), "pat": (None, "pat"),
                 "": (None, ""), "!!!": (None, ""), "@torvalds": (None, "torvalds"), "`rm -rf /`": (None, "rm rf"),
                 # Review round: no means no, stretched/leet typos, aliases (and Vietnamese), first emoji wins
                 "don't feed": (None, "don t feed"), "never play": (None, "never play"), "FEEEEEEED": ("feed", "feeeeeeed"),
                 "f33d": ("feed", "f33d"), "plaaaaay": ("play", "plaaaaay"), "need help": (None, "need help"),
                 "the card doesn't display": (None, "the card doesn t display"), "seed": (None, "seed"),
                 "food": ("feed", ""), "fetch": ("play", ""), "chơi": ("play", ""), "cho ăn": ("feed", ""),
                 "🎾🍕": ("play", ""), "🍕🎾": ("feed", ""), "⚽": ("play", ""), "ㅤㅤ": (None, ""), "ﾠ": (None, ""),
                 "I'm hungry": (None, "i m hungry"), "füttern": (None, "füttern"),
                 # Review round 3: can't/won't with any apostrophe or none, and Vietnamese không/đừng before the verb
                 "can't feed": (None, "can t feed"), "won’t play": (None, "won t play"), "canʼt feed": (None, "can t feed"),
                 "cannot feed": (None, "cannot feed"), "doesnt feed": (None, "doesnt feed"), "wont play": (None, "wont play"),
                 "không cho ăn": (None, "không cho ăn"), "đừng cho ăn": (None, "đừng cho ăn"), "không chơi": (None, "không chơi"),
                 "chơi không?": ("play", ""), "cho ăn không": ("feed", ""), "want to play": ("play", ""),
                 "can I play": ("play", ""), "feed pls": ("feed", ""), "Feed!!": ("feed", ""),
                 # Codex round 4: a Vietnamese no before an English verb or alias is a no too; after it, a question
                 "đừng feed": (None, "đừng feed"), "không play": (None, "không play"), "không eat": (None, "không eat"),
                 "play không?": ("play", ""), "feed không": ("feed", ""), "không nominate feed": (None, "không nominate feed"),
                 # nó (it) is not "no", "cho nó ăn" (feed it) feeds, and "cho anh xem" (show me) is not "cho ăn"
                 "cho nó ăn": ("feed", ""), "cho nó chơi": ("play", ""), "cho con mèo ăn": ("feed", ""),
                 "play với nó không?": ("play", ""), "không cho nó ăn": (None, "không cho nó ăn"),
                 "cho anh xem": (None, "cho anh xem"), "NO feed": (None, "no feed")}
        for text, want in cases.items():
            with self.subTest(text=text):
                self.assertEqual(pet.read_command(text), want)

    def test_typo_feeds_and_says_how_it_was_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            state, replies, _ = run_main(tmp, [{"number": 1, "title": "pet: fed", "author": {"login": "alice"}}])
        self.assertEqual(json.loads(state)["feeds"], 1)
        self.assertTrue(replies[0][1].startswith("🤭 Reading `pet: fed` as `pet: feed`."), replies[0][1])

    def test_junk_and_empty_titles_are_answered_not_left_open(self):
        # These used to match no command at all: labelled by the workflow, then never answered or closed
        titles = ["pet:", "pet: ", "pet: !!!", "pet: @someone", "pet: 🍆", "pet: dance", "pet：dance"]
        issues = [{"number": n, "title": title, "author": {"login": "bob"}} for n, title in enumerate(titles, 1)]
        with tempfile.TemporaryDirectory() as tmp:
            state, replies, _ = run_main(tmp, issues)
        self.assertEqual([number for number, _ in replies], list(range(1, len(titles) + 1)))
        self.assertTrue(all("only understands `pet: feed`, `pet: play` and `pet: code`" in reply for _, reply in replies))
        with tempfile.TemporaryDirectory() as tmp:  # said again on a re-run, not "already counted"
            _, again, _ = run_main(tmp, issues, saved=state)
        self.assertEqual(again, replies)
        self.assertEqual((json.loads(state)["feeds"], json.loads(state)["plays"], json.loads(state)["xp"]), (0, 0, 0))

    def test_owner_notes_stay_open_but_visitor_junk_is_answered(self):
        issues = [{"number": 1, "title": "pet: card overflows on mobile", "author": {"login": "wikiepeidia"}},
                  {"number": 2, "title": "pet: card overflows on mobile", "author": {"login": "visitor"}},
                  {"number": 3, "title": "pet: dance", "author": {"login": "wikiepeidia"}},
                  {"number": 4, "title": "pet: code bonus looks wrong", "author": {"login": "wikiepeidia"}},  # a note
                  {"number": 5, "title": "pet: feed my codelines", "author": {"login": "wikiepeidia"}},
                  {"number": 6, "title": "pet: code bonus looks wrong", "author": {"login": "visitor"}}]
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"GITHUB_REPOSITORY_OWNER": "wikiepeidia"}):
            _, replies, _ = run_main(tmp, issues, code=lambda login: [])
        self.assertEqual([number for number, _ in replies], [2, 3, 5, 6])

    def test_stress_random_characters_after_pet(self):
        rng = random.Random(1337)
        alphabet = ("feedplay" * 4 + "abcxyz FEEDPLAY0123456789_-!?@#`*[]()<>&\"'~|/\\ \t\u200b\u202e\u0301"
                    "🍖🍕🍪🍜🧁🎾🪀🧶🛝🫧🍆💀🤪⚽ｆｅｄΦид喂ëéơăㅤ：")
        issues = []
        for n in range(1, 801):
            body = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 40)))
            head = rng.choice(["pet:", "PET :", " pet:", "\tpet :", "pet:  ", "pet：", "pets:", "my pet:", "pet "])
            issues.append({"number": n, "title": head + body, "author": {"login": f"user{n % 37}"}})
        with tempfile.TemporaryDirectory() as tmp:
            state, replies, svg = run_main(tmp, issues)
        ET.fromstring(svg)
        tagged = {issue["number"] for issue in issues if self.TAGGED.match(issue["title"])}
        self.assertEqual({number for number, _ in replies}, tagged)  # every labelled issue answered once, no others
        self.assertEqual(len(replies), len(tagged))
        state = json.loads(state)
        paid = sum(1 for _, reply in replies if "XP." in reply.split("multiplier")[0])
        self.assertEqual(state["feeds"] + state["plays"], paid)
        for issue in issues:
            if issue["number"] in tagged:
                action, word = pet.read_command(pet.COMMAND.match(issue["title"])[1])
                self.assertTrue(action in (None, "feed", "play"))
                # quoted words can't ping (@), escape (`), hide (Hangul fillers) or sprawl
                self.assertRegex(word, r"^([^\W_\u115f\u1160\u3164\uffa0]+( |$))*$")
                self.assertLessEqual(len(word), 30)
        authors = {issue["number"]: issue["author"]["login"] for issue in issues}
        for number, reply in replies:
            clean = reply.replace(f"⏳ @{authors[number]}, you're on cooldown!", "", 1).replace(f", @{authors[number]}!", "", 1)
            self.assertNotIn("@", clean, reply)  # only the visitor's ping
            self.assertEqual(reply.count("`") % 2, 0, reply)
            self.assertLess(len(reply), 1200)


class TestProperties(unittest.TestCase):
    def test_stress_level_and_bonus_never_go_down(self):
        rng = random.Random(41)
        for k in [0, 1, 2, 3, 10**6, 10**50, 10**400] + [rng.randrange(10**rng.randint(1, 60)) for _ in range(300)]:
            # Level k starts at exactly 10*k^2 XP, not one XP before or after
            self.assertEqual(pet.level(10 * k * k), k)
            if k:
                self.assertEqual(pet.level(10 * k * k - 1), k - 1)
            self.assertLess(pet.level_bonus(k), pet.level_bonus(k + 1))
        xps = sorted(rng.randrange(10**rng.randint(1, 80)) for _ in range(2000))
        levels = [pet.level(xp) for xp in xps]
        self.assertEqual(levels, sorted(levels))

    def test_stress_better_rank_never_pays_less(self):
        rng = random.Random(42)
        scores = [-5, 0, 1e-300, 1e-12, 0.5, 1, 12.5, 50, 99.99, 100, 100.01, 1e9]
        scores += [rng.uniform(0, 100) for _ in range(500)] + [10 ** rng.uniform(-300, 2) for _ in range(500)]
        mults = [pet.rank_multiplier(s) for s in sorted(scores)]
        self.assertEqual(mults, sorted(mults, reverse=True))
        self.assertTrue(all(m >= 1 for m in mults))

    def test_stress_more_stats_never_pay_less_even_past_the_log_shortcut(self):
        # Around 2^3000 units stats_multiplier swaps exact log10 for a bit-length estimate; it must not dip there
        rng = random.Random(43)
        commits = sorted({2**2999 + d for d in range(-50, 50)} | {2**3000 + d for d in range(-50, 50)} |
                         {rng.randrange(2**3010) for _ in range(300)} | {rng.randrange(10**6) for _ in range(300)})
        mults = [pet.stats_multiplier((c, 0, 0, 0, 0, 0)) for c in commits]
        self.assertEqual(mults, sorted(mults))
        for _ in range(500):
            counts = [rng.choice([0, 1, 10**3, 10**9, 2**2990, 2**3005]) for _ in range(6)]
            bumped = list(counts)
            bumped[rng.randrange(6)] += rng.choice([1, 10**6, 2**2999])
            self.assertGreaterEqual(pet.multiplier(pa.rank_score(*bumped), bumped),
                                    pet.multiplier(pa.rank_score(*counts), counts), counts)

    def test_stress_visits_with_real_dice_and_bonus_always_pay_at_least_the_roll(self):
        rng = random.Random(44)
        random.seed(44)
        state = new_pet()
        for i in range(3000):
            action = rng.choice(["feed", "play", "feed"])
            counts = [rng.choice([0, 1, 50, 10**rng.randint(0, 40)]) for _ in range(6)]
            stats = rng.choice([None, (pa.readme_rank(*counts), pa.rank_score(*counts), counts, rng.choice(["full", "estimate"]))])
            before = dict(state, recent=list(state["recent"]))
            reply = pet.apply(state, nasty_login(rng), action, i * 600, stats)
            gained = state["xp"] - before["xp"]
            base = int(re.search(r"You (?:fed|played) .*? \| (\d+) XP \|", reply)[1])
            lo, hi = pet.VISIT_ROLL[action]
            self.assertTrue(lo <= base <= hi)
            self.assertGreaterEqual(gained, base)
            self.assertIn(f"+{pet.number(gained)} XP", reply)
            self.assertEqual(state[action + "s"], before[action + "s"] + 1)
            self.assertLessEqual(len(state["recent"]), pet.RECENT)
            self.assertGreaterEqual(pet.level(state["xp"]), pet.level(before["xp"]))

    def test_stress_owner_reruns_never_double_count(self):
        rng = random.Random(45)
        random.seed(45)
        state = new_pet()
        counts = [0] * 6
        for run in range(300):
            counts = [max(0, c + rng.randint(-5, 30)) for c in counts]
            score = pa.rank_score(*counts)
            pet.grow(state, counts, score, rng.choice([None, rng.randint(0, 5)]))
            # The very same check again (a retried job): no new activity, so no XP
            xp = state["xp"]
            self.assertEqual(pet.grow(state, counts, score, 0), 0)
            # Counts dropping (unstars, a commit search undercount) never pay, and the best stays saved
            seen = list(state["seen"])
            self.assertEqual(pet.grow(state, [c // 2 for c in counts], score, 0), 0)
            self.assertEqual((state["xp"], state["seen"]), (xp, seen))

    def test_main_twice_with_no_new_activity_pays_the_owner_once(self):
        counts = (2541, 44, 25, 60, 19, 2)
        mine = lambda login, full=True: ("B", pa.rank_score(*counts), list(counts), "full")  # noqa: E731
        with tempfile.TemporaryDirectory() as tmp:
            first, _, _ = run_main(tmp, [], stats=mine)
            second, _, _ = run_main(tmp, [], saved=first, stats=mine)
        self.assertGreater(json.loads(first)["xp"], 0)
        self.assertEqual(json.loads(second)["xp"], json.loads(first)["xp"])

    def test_seeded_sweeps_repeat_exactly(self):
        def sweep(seed):
            random.seed(seed)
            state, rng = new_pet(), random.Random(seed)
            for i in range(200):
                pet.apply(state, f"u{rng.randrange(9)}", rng.choice(["feed", "play"]), i, None)
            pet.grow(state, [rng.randrange(10**6) for _ in range(6)], rng.uniform(0, 100))
            return state
        self.assertEqual(sweep(5), sweep(5))
        self.assertNotEqual(sweep(5)["xp"], sweep(6)["xp"])


class TestHunger(unittest.TestCase):
    def test_hunger_tiers_switch_exactly_on_the_hour(self):
        fed = 1_797_224_023
        for hours, tier in ((0, 0), (6, 1), (24, 2), (72, 3), (10**6, 3)):
            with self.subTest(hours=hours):
                self.assertEqual(pet.hunger({"last_fed": fed}, fed + hours * HOUR), tier)
                if 0 < hours <= 72:
                    self.assertEqual(pet.hunger({"last_fed": fed}, fed + hours * HOUR - 1), max(tier - 1, 0))

    def test_odd_feed_times_still_give_a_mood(self):
        state = new_pet()
        self.assertIsNone(pet.hunger(state, 0))
        self.assertEqual(pet.hunger(dict(state, last_fed=0), HOUR), 0)  # fed at the epoch is fed, not "never"
        # A clock that went backwards (fed "in the future") reads as just fed, not as a crash or starving
        self.assertEqual(pet.hunger(dict(state, last_fed=10**10), 0), 0)
        for last_fed in (None, 0, 10**10, -10**9, 12.5):
            ET.fromstring(pet.render(dict(state, last_fed=last_fed, xp=123), 1_000_000))


class TestCard(unittest.TestCase):
    def test_stress_hostile_logins_and_odd_states_always_render_valid_svg(self):
        rng = random.Random(46)
        grades = list(pa.RANK_THEMES) + [None, "Z", "", "S+", "<b>"]
        for trial in range(400):
            state = new_pet()
            for i in range(rng.randint(0, 15)):
                entry = [nasty_login(rng), rng.choice(["feed", "play"]), i]
                if rng.random() < .7:  # visits saved before ranks were kept have just 3 fields
                    entry.append(rng.choice(grades))
                    if rng.random() < .6:  # and those saved before the XP was kept, 4
                        entry.append(rng.choice([None, -5, "9", 1.5, True, 0, 10 ** rng.randint(0, 400)]))
                state["recent"].insert(0, entry)
            state["xp"] = rng.choice([0, 9, 10, rng.randrange(10**rng.randint(1, 30)), 10**rng.randint(30, 3100)])
            state["feeds"], state["plays"] = rng.randrange(10**rng.randint(1, 20)), rng.randrange(10**6)
            state["last_fed"] = rng.choice([None, 0, 500, 10**12])
            if rng.random() < .6:
                counts = [rng.randrange(10**rng.randint(1, 12)) for _ in range(6)]
                state.update(owner=nasty_login(rng), rank=rng.choice(grades), score=pa.rank_score(*counts), seen=counts)
            svg = pet.render(state, 10**6)
            with self.subTest(trial=trial):
                root = ET.fromstring(svg)
                shown = min(len(state["recent"]), pet.RECENT)
                top_shown = (pet.store._seed_top(state) or pet.card._legacy_top(state))[:pet.RECENT] if shown else []
                total_cells = shown + len(top_shown)
                height = int(root.get("height"))
                rows = max((shown + 1) // 2, (len(top_shown) + 1) // 2)
                self.assertEqual(height, pet.VISITORS_Y + 30 * rows + 20 if rows else pet.VISITORS_Y + 20)
                ys = [float(y) for y in re.findall(r'<text[^>]* y="([\d.]+)"', svg)]
                self.assertLessEqual(max(ys) + 4, height)
                self.assertNotIn("<b>", svg)
                self.assertEqual(svg.count('class="muted who"'), total_cells)
                self.assertEqual(svg.count('class="gave diff-add"'), total_cells)
                bar = float(re.search(r'class="bar" x="128" y="71" width="([\d.]+)"', svg)[1])
                self.assertTrue(0 <= bar <= 486)

    def test_long_logins_are_cut_to_fit_their_cell(self):
        for user in ("W" * 39, "m" * 39, "a-" * 19 + "b", "dependabot[bot]", "i" * 39):
            cut = pet.short("@" + user)
            self.assertIsNone(pa._fit_width(cut, 12, 84), cut)
            self.assertTrue(cut.startswith("@"))
            self.assertTrue(cut == "@" + user or cut.endswith("…"))


class TestPetDecayStress(unittest.TestCase):
    DAY = 86400

    def test_stress_random_multi_year_activity_and_afk_invariants(self):
        rng = random.Random(20261217)
        random.seed(20261217)
        state = new_pet()
        counts = [100, 10, 5, 10, 5, 1]
        now = 20_000 * self.DAY
        pet.grow(state, counts, 50.0, now=now)
        for step in range(1500):
            # Mix same-day bursts, next-day streaks, multi-day AFK, 100+ day hibernation, and backward clock skews
            jump = rng.choice([0, 0, 60, 3600, self.DAY, self.DAY, 2 * self.DAY, 11 * self.DAY, 120 * self.DAY, -7200])
            now = max(0, now + jump)
            before_xp, before_lv = state["xp"], pet.level(state["xp"])
            dec_before = pet.current_decay(state, now)
            streak_before = pet.current_streak(state, now)
            self.assertLessEqual(dec_before, pet.DECAY_MAX)
            last_day = state.get("active_day")
            today = now // self.DAY
            already_active_today = last_day is not None and today <= last_day
            def _next_dec():
                if already_active_today:
                    return dec_before
                if dec_before > 0:
                    return dec_before - 1
                if streak_before >= 1 and last_day is not None and today == last_day + 1:
                    return dec_before - pet.STREAK_STEP
                return dec_before - pet.BOOST_STEP
            kind = rng.choice(["commit", "idle", "feed", "play", "junk"])
            if kind == "commit":
                counts[rng.randrange(6)] += rng.choice([1, 5, 25])
                gained = pet.grow(state, counts, rng.choice([100.0, 50.0, 12.5, 1.0]), now=now)
                if dec_before == pet.DECAY_MAX:
                    self.assertEqual(gained, 0)
                    self.assertEqual(pet.current_decay(state, now), pet.DECAY_MAX - 1)
                    self.assertEqual(pet.current_streak(state, now), 0)
                else:
                    self.assertGreaterEqual(gained, 1)
                    self.assertEqual(pet.current_decay(state, now), _next_dec())
            elif kind == "idle":
                self.assertEqual(pet.grow(state, counts, 50.0, now=now), 0)
                self.assertEqual(pet.current_decay(state, now), dec_before)
            elif kind in ("feed", "play"):
                who = rng.choice([None, ("B+", 47.0, tuple(counts), "full"), ("S", 1.0, tuple(counts), "full")])
                reply = pet.apply(state, nasty_login(rng), kind, now, who)
                gained = state["xp"] - before_xp
                if dec_before == pet.DECAY_MAX:
                    self.assertEqual(gained, 0)
                    self.assertEqual(pet.current_decay(state, now), pet.DECAY_MAX - 1)
                    self.assertEqual(pet.current_streak(state, now), 0)
                    self.assertIn("reopened", reply.lower())
                else:
                    self.assertGreaterEqual(gained, 1)
                    self.assertEqual(pet.current_decay(state, now), _next_dec())
            else:
                pet.apply(state, "troll", "dance", now, None)
                self.assertEqual(state["xp"], before_xp)
                self.assertEqual(pet.current_decay(state, now), dec_before)
            self.assertGreaterEqual(state["xp"], before_xp)
            self.assertGreaterEqual(pet.level(state["xp"]), before_lv)
        ET.fromstring(pet.render(state, now))

    def test_stress_corrupt_decay_and_day_fields_never_crash(self):
        odd_values = [None, True, False, -999 * 10**3004, -10**16, -10**15, -500, -1, 0, 1, 5, 10, 999,
                      "bad", "42", "-1000000000000000", 12.7, float("inf"), float("-inf"), float("nan"), 10**18]
        for decay in odd_values:
            for active_day in (None, -10**9, 0, 20_000, 10**12, "bad", float("inf"), float("nan")):
                state = dict(new_pet(), xp=10**40, decay=decay, active_day=active_day)
                dec = pet.current_decay(state, 20_050 * self.DAY)
                self.assertLessEqual(dec, pet.DECAY_MAX, (decay, active_day, dec))
                self.assertTrue(pet.decay_text(dec).startswith("×"))
                ET.fromstring(pet.render(state, 20_050 * self.DAY))

    def test_stress_three_hour_runs_never_duplicate_reviews_or_cheat_decay(self):
        # Simulates GitHub's real contributionsCollection(from, to), which expands both endpoints to whole UTC days.
        # Over 20 days of 3-hour runs (including idle days right after active review days), every review must be
        # counted once and only once, and yesterday's reviews must never leak into today to prevent Pet Decay.
        import time as _time
        rng = random.Random(303)
        start = 20_000 * self.DAY  # exact UTC midnight
        # Schedule reviews only on days 0, 1, 5, 12 (days 2..4, 6..11, 13..19 are 100% idle!)
        review_times = sorted(
            start + d * self.DAY + rng.randrange(1, self.DAY)
            for d, n in ((0, 5), (1, 3), (5, 7), (12, 4))
            for _ in range(n)
        )
        # Also include an exact boundary review sitting right on a 3-hour check timestamp!
        review_times = sorted(review_times + [start + 3 * 3600])
        total_reviews = len(review_times)

        def fake_graphql(login, query, *variables):
            args = dict(v.split("=", 1) for v in variables)
            from_day = pet.stamp_time(args["from"]) // self.DAY
            to_day = pet.stamp_time(args["to"]) // self.DAY
            # Real GitHub behavior: ALL reviews whose UTC day falls in [from_day, to_day] (newest first), paged by 4
            matching = [
                _time.strftime(pet.STAMP, _time.gmtime(ts))
                for ts in reversed(review_times)
                if from_day <= ts // self.DAY <= to_day
            ]
            offset = int(args["after"]) if "after" in args else 0
            chunk = matching[offset:offset + 4]
            more = offset + 4 < len(matching)
            return {
                "contributionsCollection": {
                    "pullRequestReviewContributions": {
                        "pageInfo": {"hasNextPage": more, "endCursor": str(offset + 4) if more else None},
                        "nodes": [{"occurredAt": s} for s in chunk],
                    }
                }
            }

        counted = 0
        checked = _time.strftime(pet.STAMP, _time.gmtime(start))
        active_review_days = set()
        with patch.object(pa.github, "graphql_user", side_effect=fake_graphql):
            for step in range(1, 20 * 8 + 1):  # 3-hour runs for 20 full days
                now = start + step * 3 * 3600
                until = _time.strftime(pet.STAMP, _time.gmtime(now))
                got = pet.reviews_since("wikiepeidia", checked, until)
                self.assertIsNotNone(got)
                counted += got
                if got:
                    active_review_days.add(((now - 1) - start) // self.DAY)
                checked = until
        self.assertEqual(counted, total_reviews)
        # Reviews only happened on days 0, 1, 5, 12 — idle days (like day 2 right after day 1) must stay 0!
        self.assertEqual(active_review_days, {0, 1, 5, 12})


class TestPetCodeLinesStress(unittest.TestCase):
    def test_stress_corrupt_and_extreme_lines_never_crash(self):
        odd_parts = [None, True, False, -50, 0, 1, 999_999, 10**9, 10**15, 999 * 10**3004,
                     "bad", "12345", float("inf"), float("-inf"), float("nan")]
        for lines in [None, "bad", 42, [], [1], [1, 2, 3], *([a, b] for a in odd_parts for b in (0, 1, 10**15, "bad", float("nan")))]:
            clean = pet._clean_lines(lines)
            self.assertEqual(len(clean), 2)
            self.assertTrue(all(isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in clean))
            self.assertTrue(pet.lines_bonus_text(lines).startswith("×"))
            self.assertGreaterEqual(pet.gain(10, 100, 500, decay_pct=0, lines=lines), 1)
            self.assertEqual(pet.gain(10, 100, 500, decay_pct=pet.DECAY_MAX, lines=lines), 0)
            state = dict(new_pet(), xp=10**40, lines=lines, owner="wikiepeidia", rank="S", score=1.0)
            ET.fromstring(pet.render(state, 20_050 * 86400))

    def test_stress_random_multi_repo_incremental_replays_match_cold_scan(self):
        rng = random.Random(20261219)
        repos = [f"wikiepeidia/repo-{i}" for i in range(6)] + ["org/shared-repo"]
        # Map (repo, branch) -> list of commit dicts (newest first)
        branches = {(r, "main"): [] for r in repos}
        commit_pool = []  # reusable commits to simulate forks / cherry-picks / merges
        cache = None
        cid = 0
        for step in range(25):
            # Randomly push new commits, branch off existing branches, or merge older commits behind tips
            for _ in range(rng.randint(1, 5)):
                r = rng.choice(repos)
                b_names = [b for repo, b in branches if repo == r]
                if rng.random() < 0.25:
                    src = rng.choice(b_names)
                    b = f"feat-{step}-{cid}"
                    branches[(r, b)] = list(branches[(r, src)])
                else:
                    b = rng.choice(b_names)
                cid += 1
                new_commit = {"oid": f"sha-{cid:06d}", "additions": rng.randint(0, 50_000), "deletions": rng.randint(0, 20_000)}
                commit_pool.append(new_commit)
                branches[(r, b)].insert(0, new_commit)
                if commit_pool and rng.random() < 0.3:
                    # Interleave a shared commit from another branch right behind the tip (merge simulation)
                    shared = rng.choice(commit_pool)
                    if all(c["oid"] != shared["oid"] for c in branches[(r, b)]):
                        pos = min(len(branches[(r, b)]), rng.randint(1, 3))
                        branches[(r, b)].insert(pos, shared)

            # Build fake GraphQL responder paging commits by 7 so pagination is heavily exercised
            by_tip = {}
            repo_nodes = []
            for r in repos:
                ref_nodes = []
                for (repo, b), commits in branches.items():
                    if repo != r or not commits:
                        continue
                    tip_oid = commits[0]["oid"]
                    by_tip[(r, tip_oid)] = commits
                    ref_nodes.append({"name": b, "target": {"oid": tip_oid}})
                repo_nodes.append({
                    "nameWithOwner": r, "viewerPermission": "ADMIN",
                    "refs": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": ref_nodes},
                })

            def fake_gql(query, *variables, _nodes=repo_nodes, _tips=by_tip):
                args = dict(v.split("=", 1) for v in variables)
                if "affiliations:[OWNER" in query:
                    return {"viewer": {"login": "wikiepeidia", "id": "VID",
                                       "repositories": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": _nodes}}}
                if "projectsV2" in query:
                    return {"viewer": {"projectsV2": {"totalCount": 0}}}
                if "createdRepos" in query:
                    return {"viewer": {"createdRepos": {"totalCount": 0}}}
                if "totalCommentsCount" in query:
                    return {"viewer": {"pullRequests": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []}}}
                if "issues(first:100" in query:
                    return {"viewer": {"issues": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []}}}
                if "organizations(first:20" in query:
                    return {"viewer": {"organizations": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []}}}
                commits = _tips[(f"{args['owner']}/{args['name']}", args["oid"])]
                offset = int(args.get("after", 0))
                chunk = commits[offset:offset + 7]
                more = offset + 7 < len(commits)
                return {"repository": {"object": {"history": {
                    "pageInfo": {"hasNextPage": more, "endCursor": str(offset + 7) if more else None},
                    "nodes": chunk,
                }}}}

            inc_lines, cache = pet.fetch_code_lines("wikiepeidia", cache, graphql=fake_gql)
            cold_lines, _ = pet.fetch_code_lines("wikiepeidia", None, graphql=fake_gql)
            self.assertEqual(inc_lines, cold_lines, f"step {step} incremental != cold")



class TestPetEatsCodeStress(unittest.TestCase):
    def test_only_code_visits_read_code(self):
        # Reading code takes a few seconds: only for `pet: code`, once per visitor, and never past the lookup budget
        clock, eaten = [0.0], []

        def stats(login, full=True):
            clock[0] += 70  # each lookup "takes" 70 s: the owner's, alice's, bob's, carol's; dave is out of time
            return ("C", 100.0, (0,) * 6, "full" if full else "estimate")

        def code(login):
            eaten.append(login)
            return 990
        issues = [{"number": n, "title": f"pet: {action}", "author": {"login": who}} for n, who, action in (
            (1, "alice", "code"), (2, "bob", "feed"), (3, "alice", "feed my code"), (4, "carol", "play"), (5, "dave", "code"))]
        with tempfile.TemporaryDirectory() as tmp:
            state, replies, _ = run_main(tmp, issues, stats=stats, clock=lambda: clock[0], code=code)
        self.assertEqual(eaten, ["alice"])
        said = dict(replies)
        self.assertIn("| 🍝 You fed the pet 990 lines of code (1–3 XP a line) | ", said[1])
        self.assertTrue(said[3].startswith("⏳ @alice, you're on cooldown! You can feed it your code again in 24 hours."))
        self.assertEqual(list(json.loads(state)["cooldowns"]["alice"]), ["code"])  # kept for the next run
        self.assertIn("| 🍽️ You fed the pet ", said[2])
        self.assertIn("| 🤸 You played ", said[4])
        self.assertIn("so the pet had a snack instead", said[5])
        self.assertEqual([entry[1] for entry in json.loads(state)["recent"]], ["code", "play", "feed", "code"])

    def test_stress_visitors_closing_their_own_issues(self):
        # pet.yml around pet.py: visitors open "pet: feed" (or a title it can't read) and some close it before the
        # run, often with a comment of their own; the reply step (label, comment, close) sometimes dies partway, which
        # stops the rest (bash -e). The workflow lists open issues and this week's closed ones. Every valid visit is
        # paid exactly once, and the pet never talks on a closed issue it already handled.
        rng = random.Random(46)
        issues, saved, lost = {}, None, set()
        with tempfile.TemporaryDirectory() as tmp:
            for run in range(25):
                for _ in range(rng.randint(0, 3)):
                    issues[len(issues) + 1] = {"open": True, "replies": 0, "title": rng.choice(["pet: feed"] * 4 + ["pet: hi"])}
                for issue in issues.values():
                    if issue["open"] and not issue["replies"] and rng.random() < 0.4:
                        issue["open"] = False  # the visitor closed it before the pet answered
                calm = run == 24
                listed = [{"number": n, "title": issue["title"], "author": {"login": f"u{n}"},  # one each: no cooldowns
                           "state": "OPEN" if issue["open"] else "CLOSED"} for n, issue in sorted(issues.items())]
                saved, replies, _ = run_main(tmp, listed, saved=saved)
                for i, (number, _) in enumerate(replies):
                    self.assertTrue(issues[number]["open"] or not issues[number]["replies"])  # no repeats when closed
                    if not calm and rng.random() < 0.2:
                        lost |= {n for n, _ in replies[i:]}  # if its visitor closes it, the pet won't say it again
                        break  # the comment or the close failed
                    issues[number]["replies"] += 1
                    issues[number]["open"] = False
        state = json.loads(saved)
        self.assertEqual(state["feeds"], sum(issue["title"] == "pet: feed" for issue in issues.values()))
        self.assertTrue(all(issue["replies"] or n in lost for n, issue in issues.items() if issue["title"] == "pet: feed"))
        self.assertFalse(any(issue["open"] for issue in issues.values()))

    def test_closed_issues_are_paid_once_and_otherwise_left_alone(self):
        saved = json.dumps(pet.NEW_PET | {"answered": [1, 2]})
        listed = [{"number": n, "title": title, "author": {"login": "alice"}, "state": state} for n, title, state in (
            (1, "pet: feed", "CLOSED"),  # paid before: nothing more to say
            (2, "pet: feed", "OPEN"),    # paid, but its close failed: say so again
            (3, "pet: feed", "CLOSED"),  # closed before the run: paid now
            (4, "pet: hi", "CLOSED"),    # can't read it, and it's closed: leave it
            (5, "pet: feed", "CLOSED"))]  # paid by a run before `answered` existed: the pet's reply says so
        listed[4]["comments"] = [{"author": {"login": "alice"}}, {"author": {"login": pet.BOT}}]
        listed[2]["comments"] = [{"author": {"login": "alice"}}, None, {"author": None}]  # only hers: still unpaid
        with tempfile.TemporaryDirectory() as tmp:
            state, replies, _ = run_main(tmp, listed, saved=saved)
        self.assertEqual([number for number, _ in replies], [2, 3])
        self.assertEqual(replies[0][1], "This visit was already counted. Thanks for stopping by!")
        self.assertEqual((json.loads(state)["feeds"], json.loads(state)["answered"]), (1, [1, 2, 3]))

    def test_workflow_answers_issues_closed_before_the_run(self):
        workflow = (ROOT / ".github" / "workflows" / "pet.yml").read_text(encoding="utf8")
        listing = workflow[:workflow.index("> pet-issues.json")]
        self.assertIn(f"--state open --limit {pet.ISSUE_LIMIT} ", listing)
        self.assertIn('--state closed --limit 100 --search "pet in:title created:>=$since"', listing)
        self.assertEqual(listing.count("--json number,title,author,createdAt,state"), 2)  # pet.py tells them apart
        self.assertIn("--json number,title,author,createdAt,state,comments --jq 'map(.comments |= map({author}))'", listing)
        self.assertIn("jq -s 'add | unique_by(.number)'", listing)
        reply = workflow[workflow.index("pet-replies.json | while"):]
        # Label, then comment, then close: `gh issue close --comment` skips the comment on an already closed issue
        steps = [reply.index(step) for step in ("--add-label pet", "gh issue comment", "gh issue close")]
        self.assertEqual(steps, sorted(steps))
        self.assertNotIn("--comment", reply)


class TestAnserAndIdlerStress(unittest.TestCase):
    """Issue #58 mega stress tests: ANSER 1,000+ simultaneous events and 30-day ephemeral badge churn."""

    DAY = 86400

    def test_stress_anser_1000_simultaneous_events_never_chokes_drops_or_double_pays(self):
        # Simulates an intense ANSER sprint: 1,000+ commits across private org repos & branches,
        # 1,050 completed Actions runs across 11 pages (including pet.yml!), releases, deployments,
        # discussions, comments, gists, GitHub badges, and 120 simultaneous visitor issues in ONE sweep.
        random.seed(240905)
        now = 20_500 * self.DAY
        since_iso = "2026-12-21T06:00:00Z"
        until_iso = "2026-12-21T12:00:00Z"
        # 1) 1,050 green Actions runs on ANSER-Logistics/anser-core + wikiepeidia/wikiepeidia (incl. pet.yml),
        #    served by a mock that STRICTLY enforces GitHub's real 1,000-result cap per query (page > 10 returns [])
        #    and slices backward via `created=..ISO` — plus a long-running job created 12h before `since_iso`!
        base_ts = pet.stamp_time("2026-12-21T11:50:00Z")
        anser_all_runs = [
            {
                "id": i + 1,
                "path": ".github/workflows/deploy-anser.yml",
                "conclusion": "success",
                "created_at": time.strftime(pet.STAMP, time.gmtime(base_ts - i * 10)),
                "updated_at": "2026-12-21T10:30:00Z",
            }
            for i in range(1050)
        ] + [{
            "id": 9999,
            "path": ".github/workflows/long-training.yml",
            "conclusion": "success",
            "created_at": "2026-12-20T18:00:00Z",  # created 12h BEFORE since_iso, finished inside window!
            "updated_at": "2026-12-21T07:30:00Z",
        }]
        wiki_runs = [
            {"id": 90001, "path": ".github/workflows/pet.yml", "conclusion": "success", "created_at": "2026-12-21T08:59:00Z", "updated_at": "2026-12-21T09:00:00Z"},
            {"id": 90002, "path": ".github/workflows/metrics.yml", "conclusion": "success", "created_at": "2026-12-21T10:59:00Z", "updated_at": "2026-12-21T11:00:00Z"},
            {"id": 90003, "path": ".github/workflows/ci.yml", "conclusion": "failure", "created_at": "2026-12-21T11:09:00Z", "updated_at": "2026-12-21T11:10:00Z"},
        ]

        def capped_github_actions_api(path):
            from urllib.parse import parse_qs, urlsplit
            parts = urlsplit(path)
            qs = parse_qs(parts.query)
            page = int(qs.get("page", ["1"])[0])
            if page > 10:  # GitHub REST hard 1,000-result cap per search query!
                return {"workflow_runs": []}
            pool = anser_all_runs if "ANSER-Logistics/anser-core" in parts.path else wiki_runs if "wikiepeidia/wikiepeidia" in parts.path else []
            created_q = (qs.get("created") or [""])[0]
            if created_q.startswith(".."):
                upper = pet.stamp_time(created_q[2:])
                pool = [r for r in pool if pet.stamp_time(r["created_at"]) <= upper]
            capped = pool[:1000]  # real GitHub cap: never more than 1,000 rows per query
            start = (page - 1) * 100
            return {"workflow_runs": capped[start:start + 100]}

        cp = {}
        counted_runs = pet.fetch_action_runs(
            "wikiepeidia", since_iso, until_iso,
            repos=["ANSER-Logistics/anser-core"],
            api=capped_github_actions_api,
            checkpoints=cp,
        )
        self.assertEqual(counted_runs, 1053)  # 1,050 burst + 1 long-running ANSER + pet.yml + metrics.yml!
        self.assertEqual(cp, {})
        # If >1,000 runs all share the exact same created_at second, coverage can't advance -> checkpoint stays put!
        same_sec = [
            {"id": i + 1, "path": ".github/workflows/burst.yml", "conclusion": "success",
             "created_at": "2026-12-21T10:00:00Z", "updated_at": "2026-12-21T10:01:00Z"}
            for i in range(1050)
        ]
        cp_stuck = {}
        stuck_res = pet.fetch_action_runs(
            "wikiepeidia", since_iso, until_iso,
            repos=["ANSER-Logistics/stuck-burst"],
            api=lambda path: (
                {"workflow_runs": same_sec[(int(re.search(r"&page=(\d+)", path)[1]) - 1) * 100:int(re.search(r"&page=(\d+)", path)[1]) * 100]}
                if "stuck-burst" in path and int(re.search(r"&page=(\d+)", path)[1]) <= 10 else {"workflow_runs": []}
            ),
            checkpoints=cp_stuck,
        )
        self.assertEqual(stuck_res, 0)  # primary succeeded (0 runs), stuck-burst refused to advance checkpoint!
        self.assertEqual(len(cp_stuck), 1)

        # 2) GraphQL lines + extras scanner across 1,020 commits in private ANSER org repo + profile repo
        commits_1020 = [
            {"oid": f"anser-oid-{i:04d}", "additions": 25, "deletions": 10, "parents": {"totalCount": 1}}
            for i in range(1020)
        ]

        def fake_gql(query, *variables):
            args = dict(v.split("=", 1) for v in variables)
            if "projectsV2" in query:
                return {"viewer": {"projectsV2": {"totalCount": 2}}}
            if "createdRepos" in query:
                return {"viewer": {"createdRepos": {"totalCount": 14}}}
            if "totalCommentsCount" in query:
                return {"viewer": {"pullRequests": {"pageInfo": {"hasNextPage": False, "endCursor": None},
                                                    "nodes": [{"totalCommentsCount": 86}]}}}
            if "issues(first:100" in query:
                return {"viewer": {"issues": {"pageInfo": {"hasNextPage": False, "endCursor": None},
                                              "nodes": [{"comments": {"totalCount": 4}}]}}}
            if "organizations(" in query:
                return {
                    "viewer": {
                        "organizations": {
                            "pageInfo": {"hasNextPage": False, "endCursor": None},
                            "nodes": [{
                                "login": "ANSER-Logistics",
                                "repositories": {
                                    "pageInfo": {"hasNextPage": False, "endCursor": None},
                                    "nodes": [{
                                        "nameWithOwner": "ANSER-Logistics/secret-anser-dispatch",
                                        "isPrivate": True,
                                        "viewerPermission": "ADMIN",
                                        "stargazerCount": 12,
                                        "pushedAt": until_iso,
                                        "releases": {"totalCount": 18},
                                        "deployments": {"totalCount": 340},
                                        "tags": {"totalCount": 12},
                                        "packages": {"totalCount": 3},
                                        "milestones": {"totalCount": 4},
                                        "forks": {"totalCount": 2},
                                        "watchers": {"totalCount": 5},
                                        "refs": {"pageInfo": {"hasNextPage": False, "endCursor": None},
                                                 "nodes": [{"name": "main", "target": {"oid": "tip-anser"}}]},
                                    }],
                                },
                            }],
                        }
                    }
                }
            if "viewer {" in query:
                return {
                    "viewer": {
                        "id": "VID_WIKI",
                        "login": "wikiepeidia",
                        "mergedPrs": {"totalCount": 84},
                        "commitComments": {"totalCount": 6},
                        "repositoryDiscussions": {"totalCount": 14},
                        "repositoryDiscussionComments": {"totalCount": 65},
                        "issueComments": {"totalCount": 410},
                        "gists": {"totalCount": 9},
                        "gistComments": {"totalCount": 11},
                        "projectsV2": {"totalCount": 2},
                        "repositoriesContributedTo": {"totalCount": 11},
                        "repositories": {
                            "pageInfo": {"hasNextPage": False, "endCursor": None},
                            "nodes": [{
                                "nameWithOwner": "wikiepeidia/wikiepeidia",
                                "isPrivate": False,
                                "viewerPermission": "ADMIN",
                                "stargazerCount": 25,
                                "pushedAt": until_iso,
                                "releases": {"totalCount": 5},
                                "deployments": {"totalCount": 120},
                                "tags": {"totalCount": 7},
                                "packages": {"totalCount": 1},
                                "milestones": {"totalCount": 2},
                                "forks": {"totalCount": 3},
                                "watchers": {"totalCount": 4},
                                "refs": {"pageInfo": {"hasNextPage": False, "endCursor": None},
                                         "nodes": [{"name": "main", "target": {"oid": "tip-wiki"}}]},
                            }],
                        },
                    }
                }
            # Branch history: 11 pages x 100 commits for ANSER secret repo, 1 empty page for profile repo
            if args.get("oid") == "tip-anser":
                idx = int(args.get("after", "0"))
                chunk = commits_1020[idx:idx + 100]
                nxt = idx + 100
                return {"repository": {"object": {"history": {
                    "pageInfo": {"hasNextPage": nxt < len(commits_1020), "endCursor": str(nxt) if nxt < len(commits_1020) else None},
                    "nodes": chunk,
                }}}}
            return {"repository": {"object": {"history": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": []}}}}

        discovered_repos, extras_out = [], {}
        lines_pair, lines_cache = pet.fetch_code_lines("wikiepeidia", None, graphql=fake_gql, repo_out=discovered_repos, extras_out=extras_out)
        self.assertEqual(lines_pair, [1020 * 25, 1020 * 10])
        self.assertEqual(len(lines_cache["oids"]), 1020)
        # Single aggregate extras_count across all 20 categories; never breaks out private releases/deployments/tags/packages!
        self.assertEqual(lines_cache["extras_count"], sum(extras_out.values()))
        self.assertEqual(extras_out["releases"], 23)
        self.assertEqual(extras_out["deployments"], 460)
        self.assertEqual(extras_out["tags"], 19)
        self.assertEqual(extras_out["created_repos"], 14)
        self.assertEqual(extras_out["merged_prs"], 84)
        self.assertEqual(extras_out["pr_comments"], 86)
        self.assertEqual(extras_out["issue_thread_comments"], 4)
        self.assertEqual(extras_out["packages"], 4)
        cache_dump = json.dumps(lines_cache)
        self.assertNotIn("secret-anser-dispatch", cache_dump)
        self.assertNotIn("releases", cache_dump)
        self.assertNotIn("deployments", cache_dump)
        self.assertNotIn("merged_prs", cache_dump)
        self.assertNotIn("created_repos", cache_dump)
        self.assertNotIn("pr_comments", cache_dump)

        # 3) 120 simultaneous visitor issues (feed/play/code/owner/typo/junk/cooldown/closed) + extras + actions + badges in ONE pet.main()
        issues = []
        for n in range(1, 121):
            if n == 1:
                issues.append({"number": n, "title": "pet: feed", "author": {"login": "wikiepeidia"}, "createdAt": until_iso})
            elif n % 15 == 0:
                issues.append({"number": n, "title": "pet: dance", "author": {"login": f"troll{n}"}, "createdAt": until_iso})
            elif n % 3 == 0:
                issues.append({"number": n, "title": "pet: code", "author": {"login": f"coder{n}"}, "createdAt": until_iso})
            elif n % 2 == 0:
                issues.append({"number": n, "title": "pet: play", "author": {"login": f"player{n}"}, "createdAt": until_iso})
            else:
                issues.append({"number": n, "title": "pet: feed", "author": {"login": f"feeder{n}"}, "createdAt": until_iso})

        owner_badges = {"pair-extraordinaire": 3, "pull-shark": 2, "public-sponsor": 1, "yolo": 1}
        owner_counts = [3500, 120, 45, 90, 30, 10]
        fake_stats = lambda login, full=True: ("B+", 42.0, owner_counts, "full") if login == "wikiepeidia" else ("A", 12.0, [500, 20, 10, 10, 50, 15], "full")  # noqa: E731
        with tempfile.TemporaryDirectory() as tmp:
            first_raw, replies1, svg1 = run_main(
                tmp, issues, stats=fake_stats, since=lambda *a: 15, now=now,
                lines=lambda owner, prev: (lines_pair, lines_cache),
                code=lambda login: 400,
                actions=lambda owner, s, u: counted_runs,
                badges=lambda owner: owner_badges,
            )
            ET.fromstring(svg1)
            st1 = json.loads(first_raw)
            lb1 = json.loads((Path(tmp) / "images" / "pet-leaderboard.json").read_text(encoding="utf8"))
            self.assertEqual(len(replies1), 120)
            paid_expected = 120 - sum(1 for n in range(1, 121) if n % 15 == 0)
            self.assertEqual(st1["feeds"] + st1["plays"], paid_expected)
            self.assertEqual(len(st1["archive_queue"]), paid_expected)
            self.assertEqual(len(lb1["recent_visits"]), paid_expected)
            self.assertNotIn("secret-anser-dispatch", first_raw + svg1 + json.dumps(lb1))

            # Repeat sweep with the same already-answered open issues + same cache + 0 new actions -> ZERO double pay!
            def git_show_both(cmd, **kwargs):
                target = cmd[2] if len(cmd) > 2 else ""
                if target.endswith("pet.json"):
                    return subprocess.CompletedProcess(cmd, 0, first_raw.encode(), b"")
                if target.endswith("pet-lines-cache.json"):
                    return subprocess.CompletedProcess(cmd, 0, json.dumps(lines_cache).encode(), b"")
                return subprocess.CompletedProcess(cmd, 128, b"", b"")
            cwd = os.getcwd()
            os.chdir(tmp)
            try:
                with patch.object(pet.cli.subprocess, "run", git_show_both), patch("builtins.print"):
                    pet.main(
                        stats=fake_stats, since=lambda *a: 0, now=now + 60,
                        lines=lambda owner, prev: (lines_pair, lines_cache),
                        code=lambda login: 400,
                        actions=lambda owner, s, u: 0,
                        badges=lambda owner: owner_badges,
                    )
                st2 = json.loads(Path("images/pet.json").read_text(encoding="utf8"))
            finally:
                os.chdir(cwd)
            self.assertEqual(st2["xp"], st1["xp"])
            self.assertEqual((st2["feeds"], st2["plays"]), (st1["feeds"], st1["plays"]))

    def test_stress_ephemeral_30_day_public_sponsor_and_corrupt_badges_or_extras(self):
        rng = random.Random(5858)
        day0 = 20_600 * self.DAY
        base = {"pair-extraordinaire": 2, "pull-shark": 2, "quickdraw": 1, "yolo": 1}
        with_sponsor = base | {"public-sponsor": 1}
        saved = None
        last_xp = 0
        owner_stats = lambda login, full=True: ("B+", 45.0, [3000, 50, 20, 50, 20, 5], "full")  # noqa: E731
        with tempfile.TemporaryDirectory() as tmp:
            # 90-day cycle: sponsor active days 0..29 and 60..89, expired days 30..59, random HTTP 503 outages throughout!
            for d in range(90):
                sponsor_active = d < 30 or d >= 60
                outage = d in (10, 29, 31, 45, 70)
                live = None if outage else (with_sponsor if sponsor_active else base)
                saved, _, svg = run_main(
                    tmp, [], saved=saved, stats=owner_stats, since=lambda *a: 0,
                    now=day0 + d * self.DAY, actions=lambda *a: 0, badges=lambda _: live,
                )
                st = json.loads(saved)
                self.assertGreaterEqual(st["xp"], last_xp)
                last_xp = st["xp"]
                if not outage:
                    self.assertEqual("public-sponsor" in st["badges"], sponsor_active)
                    self.assertEqual(st["board"]["badges_bonus"], "×11.00" if sponsor_active else "×8.50")
                ET.fromstring(svg)
        # Corrupt badge maps and extras payloads never crash math or SVG rendering
        for odd in (None, [], "bad", {"yolo": "x", "pull-shark": True, "": 3, "starstruck": -5, "galaxy-brain": 9999}):
            cleaned = pet._clean_badges(odd)
            self.assertGreaterEqual(pet.badges_bonus_num(cleaned), pet.BADGE_ONE)
            ET.fromstring(pet.render(dict(new_pet(), xp=10**8, badges=cleaned), day0))
        state = dict(new_pet(), xp=10_000, owner="wikiepeidia", rank="B+", score=45.0, seen=[100, 5, 2, 1, 1, 1])
        for odd_n in (None, True, False, "bad", -9, float("inf"), float("nan")):
            self.assertEqual(pet.grow_extras(state, odd_n, 45.0, now=day0), 0)

    def test_stress_multithreaded_10_year_real_accounts_and_trillion_digit_json_safety(self):
        """Multithreaded 10-year (3,650-day) real-account simulation (sindresorhus S★, antfu S, wikiepeidia A-, B+, C, AFK).
        Verifies million/trillion-digit progression, compact JSON round-trip (<4 KB), and valid fast SVG rendering."""
        from concurrent.futures import ThreadPoolExecutor

        profiles = [
            # (slug, counts, lines_tot, badges, start_xp, start_decay, start_streak, d_commits, d_prs, d_revs, d_iss, d_extras, act_p, c_bonus)
            ("sindresorhus", [56530, 2594, 4720, 720, 550000, 85440], 10_000_000,
             {"pull-shark": 4, "starstruck": 4, "galaxy-brain": 4, "pair-extraordinaire": 3,
              "arctic-code-vault-contributor": 1, "public-sponsor": 1, "yolo": 1, "quickdraw": 1},
             0, 0, 0, 16, 3, 1, 1, {"created_repos": 1, "pr_comments": 4, "releases": 1}, 1.0, 7),
            ("antfu", [35000, 2303, 650, 5980, 260000, 41482], 8_000_000,
             {"pull-shark": 4, "starstruck": 4, "galaxy-brain": 3, "pair-extraordinaire": 3, "public-sponsor": 1, "yolo": 1},
             0, 0, 0, 10, 2, 2, 1, {"pr_comments": 3, "releases": 1}, 0.95, 6),
            ("wikiepeidia", [1800, 140, 45, 220, 25, 18], 6_800_000,
             {"pull-shark": 2, "yolo": 1, "quickdraw": 1, "pair-extraordinaire": 1},
             10**365, -40, 4, 30, 3, 5, 1, {"pr_comments": 3, "issue_thread_comments": 1}, 0.88, 5),
            ("active_b_plus", [500, 40, 25, 35, 30, 20], 200_000, {"pull-shark": 1, "quickdraw": 1},
             0, 0, 0, 4, 1, 1, 0, {"pr_comments": 1}, 0.55, 2),
            ("casual_c", [40, 2, 2, 1, 1, 2], 10_000, {},
             0, 0, 0, 2, 0, 0, 0, {}, 0.20, 0),
            ("afk_ci_only", [1800, 140, 45, 220, 25, 18], 6_800_000, {"pull-shark": 2},
             10**365, -40, 4, 0, 0, 0, 0, {}, 0.0, 0),
        ]

        def simulate(cfg):
            slug, counts, lines_tot, badges, start_xp, dec0, st0, dc, dpr, drev, diss, dex, act_p, c_bonus = cfg
            rng = random.Random(hash(slug) & 0xFFFFFFFF)
            day0 = 20_800 * self.DAY
            rank, score = pa.readme_rank(*counts), pa.rank_score(*counts)
            st = pet.hydrate_state({
                "xp": start_xp, "owner": slug, "rank": rank, "score": score,
                "seen": list(counts), "decay": dec0, "streak": st0,
                "active_day": pet.utc_day(day0) if start_xp else None,
                "lines": [lines_tot, lines_tot // 3], "badges": badges, "last_fed": day0,
            })
            seen = list(counts)
            snap_30 = 0
            for d in range(1, 3651):
                now_d = day0 + d * self.DAY
                if act_p == 0.0:
                    pet.grow_actions(st, 6, score, now=now_d)
                elif rng.random() < act_p:
                    seen = [seen[0] + dc, seen[1] + dpr, seen[2] + diss, seen[3], seen[4], seen[5]]
                    lv_today = pet.level(st["xp"])
                    pet.grow(st, seen, score, new_reviews=drev, now=now_d, boost_bonus=c_bonus, lv=lv_today)
                    if dex:
                        pet.grow_extras(st, dex, score, now=now_d, lv=lv_today)
                if d == 30:
                    snap_30 = float(pet.bignum.log10(st["xp"])) if st["xp"] > 0 else 0.0
            # Verify compact JSON serialization, reload, visitor apply, and SVG render at the 10-year endpoint!
            end_now = day0 + 3650 * self.DAY
            st_copy = pet.hydrate_state(json.loads(json.dumps(pet.serialize_state(st))))
            reply = pet.apply(st_copy, "visitor", "feed", end_now, ("A", 20.0, [500, 20, 10, 5, 50, 10], "full"), crit=False)
            raw_json = json.dumps(pet.serialize_state(st_copy))
            svg = pet.render(st_copy, end_now)
            ET.fromstring(svg)
            end_d = float(pet.bignum.log10(st["xp"])) if st["xp"] > 0 else 0.0
            return slug, snap_30, end_d, len(raw_json), pet.cycle_of(pet.level(st["xp"])), reply

        with ThreadPoolExecutor(max_workers=len(profiles)) as pool:
            results = {slug: rest for slug, *rest in pool.map(simulate, profiles)}

        # sindresorhus (Rank S★) climbs past 1 Trillion digits (>= 10^(10^12), Picillion!) in 10 years with <4 KB JSON
        s_30, s_10y, s_bytes, s_cyc, s_reply = results["sindresorhus"]
        self.assertGreaterEqual(s_10y, 1e12, f"sindresorhus 10y log10(xp)={s_10y:.3e}")
        self.assertLess(s_bytes, 4096)
        self.assertGreaterEqual(s_cyc, 35)
        self.assertIn(", @visitor!", s_reply)
        # antfu (Rank S) climbs past 100 Billion digits in 10 years
        self.assertGreaterEqual(results["antfu"][1], 1e11)
        self.assertLess(results["antfu"][2], 4096)
        # wikiepeidia (live A-) climbs smoothly in 30 days (+10..+200 digits) and hits Millions+ digits in 10 years
        w_30, w_10y, w_bytes, _, _ = results["wikiepeidia"]
        self.assertGreater(w_30 - 365.0, 10.0)
        self.assertLess(w_30 - 365.0, 200.0)
        self.assertGreaterEqual(w_10y, 1e6)
        self.assertLess(w_bytes, 4096)
        # Monotonic rank ordering across accounts: sindresorhus > antfu > wikiepeidia > active_b_plus > casual_c
        self.assertGreater(results["sindresorhus"][1], results["antfu"][1])
        self.assertGreater(results["wikiepeidia"][1], results["active_b_plus"][1])
        self.assertGreater(results["active_b_plus"][1], results["casual_c"][1])
        # AFK CI-only stays virtually frozen (<1 digit in 30d & 10y, then decays to x0.0)
        self.assertLess(results["afk_ci_only"][0] - 365.0, 1.0)
        self.assertLess(results["afk_ci_only"][1] - 365.0, 1.0)


if __name__ == "__main__":
    unittest.main()
