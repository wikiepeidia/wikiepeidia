"""Playwright E2E tests for the home rank & pet calculator (powered by the local Rust WASM engine)."""

import re
import time
import unittest

from tests.browser.harness import COUNTS, BrowserTestCase, expect
import pet


class TestHomePage(BrowserTestCase):
    def test_lookup_cache_replacement_conqueror_pet_states_and_icons(self):
        page = self.shared_page()
        # 1. First lookup boots the local Rust WASM engine, draws both cards, and caches result in sessionStorage
        self.look_up("octocat", page)
        expect(page.locator("#who")).to_have_text("@octocat", timeout=30_000)
        expect(page.locator("#n-commits")).to_have_text(f"{COUNTS[0]:,}")
        expect(page.locator("#card")).to_have_attribute("src", re.compile(r"^blob:"))
        expect(page.locator("#pet")).to_have_attribute("src", re.compile(r"^blob:"))
        first_calls = len(self.github.github_calls())
        self.assertGreater(first_calls, 0)

        # Repeat lookup hits sessionStorage (zero new GitHub calls)
        self.look_up("octocat", page)
        expect(page.locator("#who")).to_have_text("@octocat")
        self.assertEqual(len(self.github.github_calls()), first_calls)

        # 2. Second person replaces first + Conqueror S★ + giant XP past JS MAX_SAFE_INTEGER + Pet Streak + Cycle ★2
        self.github.user = {"login": "conqueror", "type": "User", "created_at": "2014-01-01T00:00:00Z", "public_repos": 2, "followers": 90_000}
        self.github.stars = [600_000, 600_000]
        self.github.search = {"commits": 250_000, "prs": 3_000, "issues": 5_000, "reviews": 5_000}
        self.github.xp = 10 * (26_112_016 ** 2)
        self.github.pet_extra = {"decay": -7, "streak": 2, "active_day": pet.utc_day(time.time())}
        self.look_up("conqueror", page)
        expect(page.locator("#who")).to_have_text("@conqueror")
        expect(page.locator("#grade")).to_contain_text("Conqueror")
        expect(page.locator("#decay-label")).to_have_text("🔥 Pet streak")
        conq_svg = page.evaluate("async () => (await fetch(document.querySelector('#pet').src)).text()")
        self.assertIn("★2", conq_svg)

        # 3. Custom PNG icon (wikiepeidia avatar, lv 26,112,016) renders inlined data:image/png in WASM (dormant keeps level exact)
        self.github.user = {"login": "dormantdev", "type": "User", "created_at": "2020-01-01T00:00:00Z", "public_repos": 2, "followers": 10}
        self.github.search = {"commits": 100, "prs": 5, "issues": 2, "reviews": 2}
        self.github.xp = 10 * (26_112_016 ** 2)
        self.github.pet_extra = {"decay": 10, "streak": 0, "active_day": pet.utc_day(time.time()) - 15}
        self.look_up("dormantdev", page)
        expect(page.locator("#who")).to_have_text("@dormantdev")
        expect(page.locator("#decay")).to_have_text("×0.0")
        expect(page.locator("#feed")).to_have_text("+0 to +0 XP")
        png_svg = page.evaluate("async () => (await fetch(document.querySelector('#pet').src)).text()")
        self.assertIn("data:image/png;base64,", png_svg)

        # 4. Stack SVG icon (Python devicon, lv 35) stays inlined as data:image/svg+xml in WASM
        self.github.user = {"login": "pydev", "type": "User", "created_at": "2020-01-01T00:00:00Z", "public_repos": 2, "followers": 10}
        self.github.xp = 10 * (35 ** 2)
        self.look_up("pydev", page)
        expect(page.locator("#who")).to_have_text("@pydev")
        py_svg = page.evaluate("async () => (await fetch(document.querySelector('#pet').src)).text()")
        self.assertIn("data:image/svg+xml;base64,", py_svg)

        # 4. Error handling, renamed account redirect, refused commits fallback, and missing count -> Rank unknown
        self.look_up("bad_user_name", page)
        expect(page.locator("#status")).to_contain_text("letters, numbers and hyphens")

        self.github.missing = "/users/ghost-old"
        self.github.renamed = {"ghost-old/ghost-old": "ghost-new"}
        self.github.user = {"login": "ghost-new", "type": "User", "created_at": "2022-01-01T00:00:00Z", "public_repos": 1, "followers": 5}
        self.github.refuse_commits = True
        self.github.pet_extra = {}
        self.github.xp = 5000
        self.look_up("ghost-old", page)
        expect(page.locator("#who")).to_have_text("@ghost-new")

        # Organization rejected cleanly
        self.github.missing = None
        self.github.user = {"login": "my-org", "type": "Organization", "created_at": "2020-01-01T00:00:00Z", "public_repos": 5, "followers": 10}
        self.look_up("my-org", page)
        expect(page.locator("#status")).to_contain_text("organization")

        # Missing PRs search -> Rank unknown (never claims fake grade)
        self.github.user = {"login": "partialdev", "type": "User", "created_at": "2022-01-01T00:00:00Z", "public_repos": 1, "followers": 5}
        self.github.refuse_commits = False
        self.github.broken = ("type:pr",)
        self.look_up("partialdev", page)
        expect(page.locator("#who")).to_have_text("@partialdev")
        expect(page.locator("#grade")).to_have_text("Rank unknown")
        self.assertEqual(page.errors, [])

        # 5. Devin Review regression: dated visitor @hinatanguyen with 1.8e437 & 9.999e2999999 XP never overlaps +XP label (even in wide bold fonts)
        for giant_xp in ("1.8e+437", "9.999e+2999999"):
            st = pet.hydrate_state({
                "xp": giant_xp, "feeds": 2, "plays": 1, "last_fed": 1_798_500_000 - 60,
                "owner": "wikiepeidia", "rank": "A-", "score": 32.7,
                "decay": -136, "streak": 8, "active_day": pet.utc_day(1_798_500_000),
                "lines": [4_706_753, 2_173_742],
                "recent": [["hinatanguyen", "feed", 1_798_500_000, "C", giant_xp, "🍖", 1, 989]],
            })
            svg_markup = pet.render(st, 1_798_500_000)
            gap = page.evaluate(
                """(svgText) => {
                    const host = document.createElement("div");
                    host.style.cssText = "position:fixed;left:0;top:0;width:640px;font-family:'DejaVu Sans',sans-serif";
                    host.innerHTML = svgText;
                    document.body.append(host);
                    const svg = host.querySelector("svg");
                    svg.querySelectorAll("text").forEach((t) => { t.style.fontFamily = "'DejaVu Sans', 'Liberation Sans', sans-serif"; });
                    const login = svg.querySelector("text.who.rank-C");
                    const gave = svg.querySelector("text.gave");
                    const lr = login.getBoundingClientRect();
                    const gr = gave.getBoundingClientRect();
                    const hasClip = Boolean(login.getAttribute("clip-path"));
                    host.remove();
                    return { gap: gr.left - lr.right, loginRight: lr.right, gaveLeft: gr.left, hasClip, text: login.textContent };
                }""",
                svg_markup,
            )
            self.assertTrue(gap["hasClip"], gap)
            self.assertGreaterEqual(gap["gap"], 2.0, f"Visitor login overlapped +XP at {giant_xp}: {gap}")

    def test_owner_board_xss_safety_quota_merge_and_counter_stream(self):
        # Single origin verifies owner board XSS safety, cross-tab quota merge, and two-tab counter stream!
        self.github.published = "all"
        self.github.poison = "<script>window.pwned = true</script>"
        self.github.uses = None
        ctx = self.new_context("en-US")
        t1, t2 = ctx.new_page(), ctx.new_page()
        for p in (t1, t2):
            p.errors = []
            p.on("pageerror", lambda err, _p=p: _p.errors.append(str(err)))
            p.goto("https://wikiepeidia.github.io/wikiepeidia/", wait_until="domcontentloaded")
        expect(t1.locator("#result")).to_be_visible()
        expect(t1.locator("#who")).to_contain_text("@wikiepeidia")
        expect(t1.locator("#uses")).to_be_hidden()
        self.assertEqual(self.github.github_calls(), [])
        self.assertFalse(t1.evaluate("Boolean(window.pwned)"))

        # PR #22 cross-tab quota merge + first-hit counter stream across two open tabs in one WASM lookup
        reset_s = int(time.time()) + 50
        self.github.headers = {"x-ratelimit-reset": str(reset_s)}
        self.github.uses = 0
        self.github.calls.clear()
        t1.evaluate(f"localStorage.setItem('quota', JSON.stringify({{issues: {{left: 1, reset: {reset_s * 1000}}}}}))")
        t1.get_by_label("GitHub username").fill("octocat")
        t1.evaluate("document.querySelector('#go').disabled = false")
        t1.get_by_role("button", name="Show my rank").click()
        expect(t1.locator("#who")).to_have_text("@octocat", timeout=30_000)
        self.assertEqual(t1.evaluate("JSON.parse(localStorage.getItem('quota')).issues.left"), 1)
        self.github.headers = {}
        expect(t1.locator("#uses .sr")).to_have_text("Ranks checked here: 1", timeout=10_000)
        expect(t2.locator("#uses .sr")).to_have_text("Ranks checked here: 1", timeout=10_000)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and sum("/stream/" in u for u in self.github.calls) < 2:
            t2.wait_for_timeout(50)
        self.assertGreaterEqual(sum("/stream/" in u for u in self.github.calls), 2)
        self.assertEqual(t1.errors + t2.errors, [])

    def test_corrupt_wasm_module_fails_cleanly(self):
        ctx = self.new_context("en-US")
        ctx.route(
            "**/rank_engine.wasm",
            lambda route: route.fulfill(
                status=200,
                content_type="application/wasm",
                body=b"window.hacked = true; not valid wasm bytes",
            ),
        )
        page = self.open(context=ctx)
        self.look_up("octocat", page)
        expect(page.locator("#status")).to_have_class("failed")
        self.assertFalse(page.evaluate("Boolean(window.hacked)"))


if __name__ == "__main__":
    unittest.main()
