"""The rank preview page: its Python glue on its own, then the built page in a real browser (Playwright).

The browser tests never touch GitHub: its API, the contribution service and the pet's state are all faked.
Only Pyodide comes from its CDN. They are skipped where Playwright isn't installed, except in CI."""

import contextlib
import functools
import http.server
import io
import json
import os
import re
import sys
import tempfile
import threading
import time
import unittest
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import unquote

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO_ROOT / ".github" / "scripts"), str(REPO_ROOT / "site")]

import build_site  # noqa: E402
import pet  # noqa: E402
import preview  # noqa: E402
import profile_activity as pa  # noqa: E402

try:
    from playwright.sync_api import Error as PlaywrightError, expect, sync_playwright
except ImportError:
    sync_playwright = None

COUNTS = [2560, 40, 20, 65, 12, 30]
TODAY = date(2026, 12, 15)
DAYS = [[str(TODAY - timedelta(n)), n % 7] for n in range(400)]


def asked(**changes):
    return {"login": "octocat", "created_at": "2024-01-25T18:44:36Z", "today": str(TODAY), "counts": COUNTS, "days": DAYS,
            "commits_partial": False, "hidden": False, "repos_capped": False, "pet": None} | changes


class TestPreview(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(folder.name)

    def preview(self, **changes):
        with contextlib.redirect_stdout(io.StringIO()):
            return json.loads(preview.preview(json.dumps(asked(**changes))))

    def test_card_is_the_one_the_readme_gets(self):
        result = self.preview()
        history = {date.fromisoformat(day): count for day, count in DAYS}
        with contextlib.redirect_stdout(io.StringIO()):
            pa.render_rank_streak(history, date(2024, 1, 25), TODAY, pa.readme_rank(*COUNTS), tuple(COUNTS))
        self.assertEqual(result["card"], Path("images", "metrics-activity.svg").read_text(encoding="utf8"))
        self.assertEqual(result["rank"], pa.readme_rank(*COUNTS))

    def test_multiplier_and_xp_match_a_real_feed(self):
        score = pa.rank_score(*COUNTS)
        state = json.loads(json.dumps(pet.NEW_PET)) | {"xp": 5000}
        result = self.preview(pet=state)
        self.assertEqual(result["multiplier"], pet.times(pet.multiplier(score, COUNTS)))
        low, high = (int(re.sub(r"\D", "", part)) for part in result["xp"].split(" to "))
        for _ in range(50):
            fed = json.loads(json.dumps(state))
            pet.apply(fed, "octocat", "feed", time.time(), (pa.readme_rank(*COUNTS), score, COUNTS, "full"))
            self.assertTrue(low <= fed["xp"] - state["xp"] <= high, (low, fed["xp"] - state["xp"], high))

    def test_pet_picture_shows_the_visitor(self):
        picture = self.preview()["pet"]
        ET.fromstring(picture)
        self.assertIn("octocat", picture)

    def test_days_that_have_not_happened_do_not_count(self):
        ahead = [[str(TODAY + timedelta(n)), 0] for n in range(1, 17)]
        self.assertEqual(self.preview(days=DAYS + ahead)["card"], self.preview()["card"])

    def test_nonsense_commit_count_is_capped_at_lifetime_contributions(self):
        result = self.preview(counts=[484_000_000, *COUNTS[1:]], commits_partial=True)
        self.assertEqual(result["counts"][0], f"{sum(count for _, count in DAYS):,}")
        self.assertIn("estimate", result["notes"][0])

    def test_missing_calendar_gives_no_card_instead_of_a_false_streak(self):
        result = self.preview(days=None)
        self.assertIsNone(result["card"])
        self.assertEqual(result["rank"], pa.readme_rank(*COUNTS))
        self.assertTrue(any("daily contribution" in note for note in result["notes"]))

    def test_brand_new_empty_account(self):
        result = self.preview(created_at=f"{TODAY}T00:00:00Z", counts=[0] * 6, days=[[str(TODAY), 0]])
        ET.fromstring(result["card"])
        self.assertEqual(result["rank"], "C")


class TestBuild(unittest.TestCase):
    def test_page_loads_the_modules_the_build_ships(self):
        with tempfile.TemporaryDirectory() as folder:
            build_site.build(folder)
            shipped = {path.stem for path in Path(folder, "py").iterdir()}
            script = Path(folder, "app.js").read_text(encoding="utf8")
        self.assertEqual(set(json.loads(re.search(r"const MODULES = (\[.*?\])", script)[1])), shipped)


class FakeGitHub:
    """Answers every request the page makes; `spend` is what GitHub says is left of each limit."""

    def __init__(self):
        self.calls, self.status, self.headers = [], 200, {}
        self.user = {"login": "octocat", "type": "User", "created_at": "2024-01-25T18:44:36Z", "public_repos": 2, "followers": 30}
        self.left = {"core": 58, "commits": 9, "issues": 7}
        self.calendar, self.pet, self.commits = True, True, {"total_count": COUNTS[0], "incomplete_results": False}
        self.offline = ()  # addresses containing one of these don't answer

    def __call__(self, route):
        url = unquote(route.request.url)
        if any(part in url for part in self.offline):
            return route.abort()
        if url.startswith(("http://127.0.0.1", "https://cdn.jsdelivr.net/pyodide/", "blob:", "data:")):
            return route.continue_()
        self.calls.append(url)
        if "jogruber" in url:
            today = date.today()
            days = [{"date": str(today - timedelta(n)), "count": n % 7, "level": 1} for n in range(400)]
            return self.reply(route, {"contributions": days}) if self.calendar else route.abort()
        if "pet.json" in url:
            return self.reply(route, pet.NEW_PET | {"xp": 5000}) if self.pet else route.abort()
        if "/search/commits" in url:
            return self.reply(route, self.commits, "commits")
        if "/search/issues" in url:
            count = COUNTS[3] if "reviewed-by" in url else COUNTS[1] if "type:pr" in url else COUNTS[2]
            return self.reply(route, {"total_count": count}, "issues")
        if "/repos" in url:
            return self.reply(route, [{"stargazers_count": 5}, {"stargazers_count": 7}], "core")
        if "api.github.com/users/" in url:
            return self.reply(route, self.user, "core")
        return route.abort()

    def reply(self, route, body, bucket=None):
        headers = {"access-control-allow-origin": "*", "access-control-expose-headers": "*"}
        if bucket:
            headers |= {"x-ratelimit-remaining": str(self.left[bucket]), "x-ratelimit-reset": str(int(time.time()) + 50)}
            headers |= self.headers
        route.fulfill(status=self.status if bucket else 200, headers=headers, json=body)

    def github_calls(self):
        return [url for url in self.calls if "api.github.com" in url]


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class TestPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if sync_playwright is None:
            if os.environ.get("CI"):
                raise RuntimeError("Playwright is missing")
            raise unittest.SkipTest("Playwright isn't installed")
        playwright = sync_playwright().start()
        cls.addClassCleanup(playwright.stop)
        for channel in (None, "chrome", "msedge"):
            try:
                cls.browser = playwright.chromium.launch(channel=channel)
                break
            except PlaywrightError:
                continue
        else:
            if os.environ.get("CI"):
                raise RuntimeError("no browser for Playwright")
            raise unittest.SkipTest("no browser for Playwright")
        cls.addClassCleanup(cls.browser.close)
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        build_site.build(folder.name)
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(QuietHandler, directory=folder.name))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        cls.addClassCleanup(server.server_close)
        cls.addClassCleanup(server.shutdown)
        cls.url = f"http://127.0.0.1:{server.server_port}/"

    def setUp(self):
        self.github = FakeGitHub()
        self.context = self.browser.new_context()
        self.addCleanup(self.context.close)
        self.context.route("**/*", self.github)
        self.page = self.open()

    def open(self, query=""):
        page = self.context.new_page()
        page.errors = []
        page.on("pageerror", lambda error: page.errors.append(str(error)))
        page.goto(self.url + query)
        return page

    def look_up(self, name):
        self.page.get_by_label("GitHub username").fill(name)
        self.page.get_by_role("button", name="Show my rank").click()

    def test_lookup_draws_the_cards_and_is_remembered(self):
        page = self.page
        self.look_up(" @OctoCat ")
        expect(page.locator("#result")).to_be_visible(timeout=90_000)
        expect(page.locator("#grade")).to_have_text(pa.readme_rank(*COUNTS))
        expect(page.locator("#multiplier")).to_have_text(pet.times(pet.multiplier(pa.rank_score(*COUNTS), COUNTS)))
        for picture in ("#card", "#pet"):
            self.assertTrue(page.locator(picture).evaluate("image => image.decode().then(() => image.naturalWidth > 0)"))
        self.assertTrue(page.url.endswith("?user=octocat"))
        expect(page.get_by_role("link", name="Feed the pet")).to_have_attribute("href", re.compile(r"issues/new\?title=pet%3A\+feed"))
        expect(page.get_by_role("link", name="wikiepeidia.github.io")).to_have_attribute("href", "https://wikiepeidia.github.io/")
        # 7 issue searches left and a lookup takes 3
        expect(page.locator("#quota")).to_contain_text("2 lookups left")

        calls = len(self.github.github_calls())
        page.reload()  # the address now names the user, so it looks itself up, from the saved answer
        expect(page.locator("#result")).to_be_visible(timeout=90_000)
        self.assertEqual(len(self.github.github_calls()), calls)
        self.assertEqual(page.errors, [])

    def test_motion_runs_and_respects_reduced_motion(self):
        moving = "document.getAnimations().length"
        self.look_up("octocat")
        expect(self.page.locator("#paws")).to_be_visible()
        expect(self.page.locator("#result")).to_be_visible(timeout=90_000)
        self.assertGreater(self.page.evaluate(moving), 0)
        expect(self.page.locator("#paws")).to_be_hidden()

        calm = self.context.new_page()
        calm.emulate_media(reduced_motion="reduce")
        # Every text the multiplier ever shows: without motion that is the final one, and no counting up to it
        calm.add_init_script("""addEventListener("DOMContentLoaded", () => { window.shown = new Set();
            const multiplier = document.getElementById("multiplier");
            new MutationObserver(() => shown.add(multiplier.textContent)).observe(multiplier, {childList: true}); })""")
        calm.goto(self.url + "?user=octocat")
        expect(calm.locator("#paws")).to_be_visible()
        self.assertEqual(calm.evaluate(moving), 0)
        expect(calm.locator("#result")).to_be_visible(timeout=90_000)
        self.assertEqual(calm.evaluate(moving), 0)
        calm.wait_for_timeout(300)
        self.assertEqual(calm.evaluate("[...shown]"), [pet.times(pet.multiplier(pa.rank_score(*COUNTS), COUNTS))])

    def test_keyboard_only_on_a_phone(self):
        page = self.page
        page.set_viewport_size({"width": 320, "height": 640})
        page.keyboard.press("Tab")  # the link in the intro
        page.keyboard.press("Tab")
        expect(page.get_by_label("GitHub username")).to_be_focused()
        page.keyboard.type("octocat")
        page.keyboard.press("Enter")
        expect(page.locator("#result")).to_be_visible(timeout=90_000)
        page.locator("details summary").press("Enter")
        expect(page.locator("#n-commits")).to_have_text(f"{COUNTS[0]:,}")
        expect(page.locator("#n-stars")).to_have_text("12")
        self.assertEqual(page.evaluate("document.documentElement.scrollWidth"), 320)  # no sideways scrolling

    def test_second_person_replaces_the_first(self):
        self.look_up("octocat")
        expect(self.page.locator("#who")).to_have_text("@octocat", timeout=90_000)
        first = self.page.locator("#card").get_attribute("src")
        self.github.user |= {"login": "newbie", "followers": 0}
        self.look_up("newbie")
        expect(self.page.locator("#who")).to_have_text("@newbie", timeout=90_000)
        expect(self.page.locator("#card")).to_have_attribute("alt", re.compile("@newbie"))
        self.assertNotEqual(self.page.locator("#card").get_attribute("src"), first)
        self.assertTrue(self.page.url.endswith("?user=newbie"))

    def test_outages_are_explained_and_a_retry_works(self):
        for offline, message in (("api.github.com", "Couldn't reach GitHub"), ("cdn.jsdelivr.net", "The card drawer didn't load")):
            with self.subTest(offline=offline):
                self.github.offline = (offline,)
                self.look_up("octocat")
                expect(self.page.locator("#status")).to_contain_text(message, timeout=90_000)
                expect(self.page.locator("#result")).to_be_hidden()
                expect(self.page.locator("#go")).to_be_enabled()
        self.github.offline = ()
        self.page.reload()  # browsers may remember a module that failed to load until the page is reloaded
        self.look_up("octocat")
        expect(self.page.locator("#result")).to_be_visible(timeout=90_000)

    def test_huge_account_and_missing_pet_are_labelled(self):
        self.github.commits = {"total_count": 484_000_000, "incomplete_results": True}
        self.github.pet = False
        self.look_up("octocat")
        expect(self.page.locator("#notes")).to_contain_text("the commit count is an estimate", timeout=90_000)
        expect(self.page.locator("#notes")).to_contain_text("newly hatched pet")
        expect(self.page.locator("#n-commits")).not_to_have_text("484,000,000")

    def test_missing_calendar_hides_the_card_but_keeps_the_rank(self):
        self.github.calendar = False
        self.look_up("octocat")
        expect(self.page.locator("#result")).to_be_visible(timeout=90_000)
        expect(self.page.locator("#card")).to_be_hidden()
        expect(self.page.locator("#notes")).to_contain_text("daily contribution data didn't load")
        expect(self.page.locator("#grade")).to_have_text(pa.readme_rank(*COUNTS))

    def test_bad_names_never_reach_github(self):
        for name in ("<img src=x>", "a/../b", "-dash", "a" * 40):
            with self.subTest(name=name):
                self.look_up(name)
                expect(self.page.locator("#status")).to_contain_text("letters, numbers and hyphens")
        self.assertEqual(self.github.github_calls(), [])

    def test_unknown_users_and_organizations_are_explained(self):
        self.github.status = 404
        self.look_up("nobody-here")
        expect(self.page.locator("#status")).to_contain_text("No GitHub user has that name")
        self.github.status = 200
        self.github.user["type"] = "Organization"
        self.look_up("github")
        expect(self.page.locator("#status")).to_contain_text("organization")
        expect(self.page.locator("#result")).to_be_hidden()

    def test_timer_blocks_lookups_until_github_allows_more(self):
        page = self.page
        page.clock.install()
        page.reload()
        self.github.status, self.github.headers = 403, {"x-ratelimit-remaining": "0"}
        self.look_up("octocat")
        expect(page.locator("#status")).to_contain_text("Try again when the timer runs out")
        button = page.locator("#go")
        expect(button).to_be_disabled()
        expect(button).to_have_text(re.compile(r"Wait 0:\d\d"))
        expect(page.locator("#quota")).to_contain_text("You've used GitHub's free lookups")

        calls = len(self.github.github_calls())
        page.reload()  # a refresh, another tab or a link straight to a user doesn't get around it
        expect(button).to_be_disabled()
        other = self.open("?user=octocat")
        expect(other.locator("#go")).to_be_disabled()
        expect(other.locator("#status")).to_contain_text("Try again when the timer runs out")
        self.assertEqual(len(self.github.github_calls()), calls)

        page.clock.fast_forward(60_000)
        expect(button).to_be_enabled()
        expect(button).to_have_text("Show my rank")

    def test_timer_starts_when_too_few_searches_are_left(self):
        self.github.left["issues"] = 2  # a lookup takes 3
        self.look_up("octocat")
        expect(self.page.locator("#go")).to_have_text(re.compile(r"Wait 0:\d\d"), timeout=90_000)
        expect(self.page.locator("#go")).to_be_disabled()

    def test_account_with_more_repositories_than_requests_left_spends_no_searches(self):
        self.github.user["public_repos"], self.github.left["core"] = 1000, 9  # needs 10 more requests
        self.look_up("octocat")
        expect(self.page.locator("#status")).to_contain_text("too many repositories")
        self.assertEqual([url for url in self.github.github_calls() if "/search/" in url or "/repos" in url], [])

    def test_github_asking_for_a_pause_sets_the_timer(self):
        self.github.status, self.github.headers = 429, {"retry-after": "600"}
        self.look_up("octocat")
        expect(self.page.locator("#go")).to_have_text(re.compile(r"Wait (10:00|9:5\d)"))


if __name__ == "__main__":
    unittest.main()
