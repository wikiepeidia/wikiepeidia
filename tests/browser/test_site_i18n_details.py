"""Playwright E2E tests for details.html, instant i18n switcher, native country stages, and dynamic rank brand sync."""

import json
import time
import unittest

from tests.browser.harness import COUNTS, MORE, BrowserTestCase, expect
import pet


class TestI18nAndDetails(BrowserTestCase):
    def test_details_page_parsing_privacy_and_offline_cache(self):
        ctx = self.new_context("en-US", offline_copy="allow")
        page = self.open("details.html", context=ctx)
        self.paste(MORE, page)
        expect(page.locator("#more-commits-public")).to_have_text("1,900")
        expect(page.locator("#more-commits-private")).to_have_text("231")
        self.assertEqual(self.github.github_calls(), [])

        # Tokens & garbled input refused cleanly (never persisted)
        self.paste("ghp_1234567890abcdefghij1234567890abcd", page)
        expect(page.locator("#more-line")).to_have_value("")
        self.paste("not json at all", page)
        expect(page.locator("#more-status")).to_be_visible()

        # Service worker serves details.html offline after initial install
        page.evaluate("() => navigator.serviceWorker.ready")
        ctx.set_offline(True)
        page.reload(wait_until="domcontentloaded")
        expect(page.locator("h1")).to_have_text("Your detailed stats")
        ctx.set_offline(False)
        self.assertEqual(page.errors, [])

    def test_language_switcher_in_place_no_fouc_and_native_countries(self):
        t0 = pet.stamp_time("2026-10-25T12:00:00Z")
        board_map = pet.load_leaderboard()
        visits = []
        for i in range(65):
            login, xp, rank = f"visitor-{i:03d}", (65 - i) * 1000, ("S" if i < 5 else "B+")
            pet.record_leaderboard(board_map, login, xp, t0 + i * 60, rank)
            visits.append({"login": login, "action": "feed", "when": t0 + i * 60, "rank": rank, "xp": xp, "pure_xp": xp, "treat": "🍕"})
        self.github.leaderboard = pet.dump_leaderboard(board_map, t0 + 9999, top_visits=visits, recent_visits=visits)

        ctx = self.new_context("vi-VN")
        page = self.open(context=ctx)
        expect(page.locator("h1")).to_have_text("README của bạn hạng gì?")
        self.assertEqual(page.evaluate("document.documentElement.lang"), "vi-VN")
        self.assertFalse(page.evaluate("document.documentElement.classList.contains('i18n-loading')"))
        expect(page.locator("#lang-select")).to_have_value("auto")

        # In-place switch without reload preserves validation status & persists ONLY under scoped key
        page.evaluate("window.__noReload = true")
        page.locator("#user").fill("octo_cat")
        page.locator("#go").click()
        expect(page.locator("#status")).to_have_text("Tên người dùng GitHub chỉ gồm chữ cái, số và dấu gạch nối, tối đa 39 ký tự.")
        page.locator("#lang-select").select_option("fr")
        expect(page.locator("h1")).to_have_text("Quel est ton rang README ?")
        expect(page.locator("#status")).to_have_text("Les noms d'utilisateur GitHub utilisent des lettres, des chiffres et des tirets, 39 caractères maximum.")
        self.assertTrue(page.evaluate("window.__noReload === true"))
        keys = page.evaluate("Object.keys(localStorage)")
        self.assertIn("wikiepeidia-rank-lang", keys)
        for generic in ("lang", "language", "locale"):
            self.assertNotIn(generic, keys)

        # Native country stages stay authentic & untranslated in French
        now = time.time()
        samples = [(35_000_000, "Việt Nam"), (40_000_000, "السعودية"), (45_000_000, "Argentina"), (50_000_000, "日本")]
        cards = []
        for lv, nm in samples:
            st = json.loads(json.dumps(pet.NEW_PET)) | {"xp": 10 * lv * lv, "owner": "octocat", "rank": "B", "score": 50.0, "last_fed": now}
            cards.append((nm, pet.LOOKS[nm][1][0], pet.render(st, now)))
        results = page.evaluate("""async (cards) => {
            const { translateCard } = await import("./i18n.js");
            return cards.map(([n, m, svg]) => { const o = translateCard(svg); return [o.includes(n), o.includes(m)]; });
        }""", cards)
        self.assertEqual(results, [[True, True]] * len(samples))

        # Leaderboard preserves pagination + search across live language switches
        page.goto(self.url + "leaderboard/", wait_until="domcontentloaded")
        expect(page.locator("h1")).to_have_text("Classement de l'animal")
        page.locator("#lb-next").click()
        page.locator("#lb-search").fill("visitor-06")
        expect(page.locator("#lb-body tr")).to_have_count(5)
        page.evaluate("window.__lbNoReload = true")
        page.locator("#lang-select").select_option("en")
        expect(page.locator("h1")).to_have_text("Pet leaderboard")
        self.assertTrue(page.evaluate("window.__lbNoReload === true"))
        expect(page.locator("#lb-search")).to_have_value("visitor-06")

        # Details preserves in-memory pasted stats across live language switch & Auto reset
        page.goto(self.url + "details.html", wait_until="domcontentloaded")
        self.paste(MORE, page)
        expect(page.locator("#more-commits-public")).to_have_text("1,900")
        page.evaluate("window.__detNoReload = true")
        page.locator("#lang-select").select_option("vi")
        self.assertTrue(page.evaluate("window.__detNoReload === true"))
        expect(page.locator("#more-commits-public")).to_have_text("1.900")
        page.locator("#lang-select").select_option("auto")
        self.assertIsNone(page.evaluate("localStorage.getItem('wikiepeidia-rank-lang')"))
        self.assertEqual(page.errors, [])

    def test_dynamic_rank_logo_and_favicon_sync_across_routes(self):
        self.github.published = "all"
        page = self.open(context=self.new_context("en-US"))
        expect(page.locator("#result")).to_be_visible()
        expect(page.locator(".site-brand svg.brand-mark")).to_have_attribute("data-rank", "B")
        fav_owner = page.locator('link[rel="icon"]').get_attribute("href")
        self.assertIn("%2322c55e", fav_owner)

        self.github.user = {"login": "conqueror", "type": "User", "created_at": "2014-01-01T00:00:00Z", "public_repos": 2, "followers": 90_000}
        self.github.stars = [600_000, 600_000]
        self.github.search = {"commits": 250_000, "prs": 3_000, "issues": 5_000, "reviews": 5_000}
        self.look_up("conqueror", page)
        expect(page.locator("#who")).to_have_text("@conqueror", timeout=90_000)
        expect(page.locator(".site-brand svg.brand-mark")).to_have_attribute("data-rank", "S★")
        fav_conq = page.locator('link[rel="icon"]').get_attribute("href")
        self.assertIn("bg-prism", fav_conq)
        self.assertIn("userSpaceOnUse", fav_conq)
        self.assertIn("%23fde047", fav_conq)

        # CodeRabbit regression: live S★ brand beats stale visit-history grade B on /leaderboard/?user=conqueror
        self.github.leaderboard = {
            "updated": "2026-12-25T12:00:00Z",
            "recent_visits": [{"login": "conqueror", "action": "feed", "xp": "9000", "xp_text": "9,000",
                               "pure_xp": "300", "pure_xp_text": "300", "rank": "B", "when": 1798200000, "treat": "🍖", "crit": 1}],
            "top_visits": [{"login": "conqueror", "action": "feed", "xp": "9000", "xp_text": "9,000",
                            "pure_xp": "300", "pure_xp_text": "300", "rank": "B", "when": 1798200000, "treat": "🍖", "crit": 1}],
        }
        page.goto(self.url + "leaderboard/?user=conqueror", wait_until="domcontentloaded")
        expect(page.locator("#lb-body tr")).to_have_count(1)
        expect(page.locator(".site-brand svg.brand-mark")).to_have_attribute("data-rank", "S★")

        # Details preserves S★ via sessionStorage; unknown rank resets needle to muted grey
        page.goto(self.url + "details.html", wait_until="domcontentloaded")
        expect(page.locator(".site-brand svg.brand-mark")).to_have_attribute("data-rank", "S★")
        unknown_label = page.evaluate('async () => (await import("./brand.js")).syncBrand({ rank: null })')
        self.assertEqual(unknown_label, "?")
        expect(page.locator(".site-brand svg.brand-mark")).to_have_attribute("data-rank", "?")
        self.assertEqual(page.errors, [])


if __name__ == "__main__":
    unittest.main()
