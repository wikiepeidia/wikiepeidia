"""Playwright E2E tests for /leaderboard/ and responsive mobile UI stress across all routes."""

import re
import unittest

from tests.browser.harness import MORE, BrowserTestCase, expect
import pet


class TestLeaderboardPage(BrowserTestCase):
    def test_leaderboard_tabs_podium_pagination_filters_crits_and_locales(self):
        t0 = pet.stamp_time("2026-10-25T12:00:00Z")
        board_map = pet.load_leaderboard()
        visits = []
        for i in range(120):
            login = "octocat" if i == 14 else f"visitor-{i:03d}"
            xp = 999 * 10**15_003 if i == 0 else (120 - i) * 10_000
            rank = "S" if i == 0 else "A+" if i == 1 else "B+"
            action, treat = ("feed", "play", "code")[i % 3], ("🍕", "🎾", "🍝")[i % 3]
            when = t0 + i * 60
            pet.record_leaderboard(board_map, login, xp, when, rank)
            visits.append({"login": login, "action": action, "when": when, "rank": rank, "xp": xp, "pure_xp": xp, "treat": treat})
        visits.append({"login": "visitor-119", "action": "play", "when": t0 + 9_000, "rank": "B+", "xp": 555, "pure_xp": 555, "treat": "🎾"})
        self.github.leaderboard = pet.dump_leaderboard(board_map, t0 + 9999, top_visits=visits, recent_visits=visits)

        # Reuse one en-US browser context across navigations (avoids spinning up 4 separate contexts)
        en_ctx = self.new_context("en-US")
        page = self.open(context=en_ctx)
        expect(page.locator("#more-lb")).to_have_attribute("href", "leaderboard/")
        self.assertFalse(any("pet-leaderboard.json" in c for c in self.github.calls))

        # Latest 1,000 tab with distinct Latest 3 spotlight and 0 GitHub API calls
        self.github.calls.clear()
        page.goto(self.url + "leaderboard/", wait_until="domcontentloaded")
        expect(page.locator("#lb-stat-count")).to_have_text("121")
        expect(page.locator("#lb-stat-top")).to_have_text("+999 Quinmillillion XP")
        expect(page.locator("#lb-stat-updated")).to_have_text("25/10/2026")
        expect(page.locator("#lb-podium .lb-pod-1")).to_contain_text("@visitor-119")
        expect(page.locator("#lb-podium .lb-pod-2")).to_contain_text("@visitor-118")
        expect(page.locator("#lb-podium .lb-pod-3")).to_contain_text("@visitor-117")
        expect(page.locator("#lb-body tr")).to_have_count(50)
        self.assertEqual(self.github.github_calls(), [])

        # Highest Pure XP tab + Hall of Fame + #lb-th-xp Pure XP <-> Visit XP toggle + Oldest sort
        page.locator("#lb-tab-top").click()
        expect(page.locator("#lb-podium")).to_contain_text("Hall of Fame · Top 3")
        expect(page.locator("#lb-body tr").first.locator("th.lb-user a")).to_have_class("lb-user-link rank-S")
        expect(page.locator("#lb-th-xp")).to_have_text("Pure XP")
        page.locator("#lb-sort").select_option("xp")
        expect(page.locator("#lb-th-xp")).to_have_text("Visit XP")
        page.locator("#lb-sort").select_option("oldest")
        expect(page.locator("#lb-podium")).to_be_hidden()
        page.locator("#lb-sort").select_option("pure")
        expect(page.locator("#lb-th-xp")).to_have_text("Pure XP")
        expect(page.locator("#lb-podium")).to_be_visible()

        # Devin regression: Spacebar toggle on rank filter pill retains keyboard focus
        s_pill = page.locator("#lb-ranks button.rank-S")
        s_pill.focus()
        page.keyboard.press("Space")
        expect(s_pill).to_be_focused()
        expect(s_pill).to_have_attribute("aria-pressed", "true")
        expect(page.locator("#lb-body tr")).to_have_count(1)
        page.keyboard.press("Space")
        expect(s_pill).to_be_focused()
        expect(page.locator("#lb-body tr")).to_have_count(50)

        # Pagination, search preserving global rank #15, and deep-link ?user=octocat
        page.locator("#lb-next").click()
        expect(page.locator("#lb-page")).to_have_text("Page 2 of 3")
        page.locator("#lb-search").fill("octocat")
        expect(page.locator("#lb-body tr").first).to_contain_text("#15")
        page.goto(self.url + "leaderboard/?user=octocat", wait_until="domcontentloaded")
        expect(page.locator("#lb-page")).to_have_text("Page 3 of 3")
        expect(page.locator("#lb-body tr.lb-you")).to_contain_text("@octocat")

        # Crit badges & Ultra Lucky ×240,905 + code classified as Fed + Vietnamese formatting
        crit_visits = [
            {"login": "ultra-winner", "action": "code", "when": t0 + 500, "rank": "S", "xp": 9_999_999_999, "pure_xp": 9_999_999_999, "treat": "🍝", "crit": 240905},
            {"login": "mythic-winner", "action": "feed", "when": t0 + 400, "rank": "A+", "xp": 5_000_000, "pure_xp": 5_000_000, "treat": "🍕", "crit": 1000},
            {"login": "lucky-winner", "action": "play", "when": t0 + 300, "rank": "B+", "xp": 50_000, "pure_xp": 50_000, "treat": "🎾", "crit": 5},
            {"login": "mega-winner", "action": "feed", "when": t0 + 200, "rank": "B", "xp": 25_000, "pure_xp": 25_000, "treat": "🍪", "crit": 50},
            {"login": "plain-visitor", "action": "feed", "when": t0 + 100, "rank": "C", "xp": 500, "pure_xp": 500, "treat": "🍖", "crit": 1},
        ]
        self.github.leaderboard = pet.dump_leaderboard(pet.load_leaderboard(), t0 + 600, top_visits=crit_visits, recent_visits=crit_visits)
        page.goto(self.url + "leaderboard/?view=top", wait_until="domcontentloaded")
        expect(page.locator("#lb-podium .lb-pod-1 .lb-crit-tag.lb-crit-ultra")).to_have_text("🌌 ×240,905")
        expect(page.locator("#lb-podium .lb-pod-2 .lb-crit-tag.lb-crit-mythic")).to_have_text("🌈 ×1,000")
        expect(page.locator("#lb-podium .lb-pod-3 .lb-crit-tag.lb-crit-lucky")).to_have_text("⚡ ×5")
        expect(page.locator("#lb-body tr").nth(0)).to_contain_text("Fed")
        expect(page.locator("#lb-body tr").nth(3).locator(".lb-crit-tag.lb-crit-mega")).to_have_text("💥 ×50")
        expect(page.locator("#lb-body tr").nth(4).locator(".lb-crit-tag")).to_have_count(0)
        vi_crit = self.open("leaderboard/?view=top", context=self.new_context("vi-VN"))
        expect(vi_crit.locator("#lb-podium .lb-pod-1 .lb-crit-tag.lb-crit-ultra")).to_have_text("🌌 ×240.905")
        self.assertEqual(page.errors + vi_crit.errors, [])

    def test_pure_xp_legacy_filtering_fallbacks_and_older_firefox_aria(self):
        # Devin regression: legacy unmeasured visits excluded from Pure XP rankings & #lb-stat-top, labeled in Latest 1,000
        self.github.leaderboard = {
            "version": 2, "updated": "2026-12-25T00:00:00Z", "total_visitors": 3, "entries": [],
            "recent_visits": [
                {"login": "late_b", "action": "feed", "when": 1_798_000_000, "rank": "B",
                 "xp": "9000000000", "xp_text": "9 Billion", "pure_xp": "300", "pure_xp_text": "300", "treat": "🍕"},
                {"login": "early_s", "action": "feed", "when": 1_797_000_000, "rank": "S",
                 "xp": "5000000", "xp_text": "5 Million", "pure_xp": "5000000", "pure_xp_text": "5 Million", "treat": "🍖"},
                {"login": "old_legacy", "action": "feed", "when": 1_796_000_000, "rank": "C",
                 "xp": "999999999", "xp_text": "999.9 Million", "treat": "🍕"},
            ],
            "top_visits": [
                {"login": "old_legacy", "action": "feed", "when": 1_796_000_000, "rank": "C", "xp": "999999999", "xp_text": "999.9 Million", "treat": "🍕"},
                {"login": "early_s", "action": "feed", "when": 1_797_000_000, "rank": "S", "xp": "5000000", "xp_text": "5 Million", "pure_xp": "5000000", "pure_xp_text": "5 Million", "treat": "🍖"},
                {"login": "late_b", "action": "feed", "when": 1_798_000_000, "rank": "B", "xp": "9000000000", "xp_text": "9 Billion", "pure_xp": "300", "pure_xp_text": "300", "treat": "🍕"},
            ],
        }
        fair = self.open("leaderboard/?view=top", context=self.new_context("en-US"))
        expect(fair.locator("#lb-stat-top")).to_have_text("+5 Million XP")
        expect(fair.locator("#lb-body tr")).to_have_count(2)
        expect(fair.locator("#lb-body tr").nth(1)).to_contain_text("Pet got +9 Billion XP")
        fair.locator("#lb-tab-recent").click()
        expect(fair.locator("#lb-body tr").nth(2)).to_contain_text("Legacy Pet XP")

        # Unavailable leaderboard shows error cleanly (reuse same en-US page)
        self.github.leaderboard = None
        fair.goto(self.url + "leaderboard/", wait_until="domcontentloaded")
        expect(fair.locator("#lb-empty-text")).to_contain_text("Couldn't load the leaderboard")

        # Older browser without Element.prototype.ariaLabel still boots cleanly
        t0 = pet.stamp_time("2026-10-25T12:00:00Z")
        bm = pet.load_leaderboard()
        pet.record_leaderboard(bm, "ranked-dev", 500, t0, "C")
        self.github.leaderboard = pet.dump_leaderboard(bm, t0)
        legacy_ctx = self.new_context("vi-VN")
        legacy_ctx.add_init_script("delete Element.prototype.ariaLabel;")
        legacy_lb = self.open("leaderboard/", context=legacy_ctx)
        expect(legacy_lb.locator("#lb-body tr")).to_have_count(1)
        expect(legacy_lb.locator("nav.site-nav")).to_have_attribute("aria-label", "Điều hướng chính")
        self.assertEqual(fair.errors + legacy_lb.errors, [])

    def test_mobile_ui_stress_across_widths_locales_and_routes(self):
        self.github.published = "all"
        t0 = pet.stamp_time("2026-12-20T18:30:00Z")
        board = pet.load_leaderboard()
        pet.record_leaderboard(board, "the-longest-possible-github-username-39", 999 * 10**15_003, t0, "S")
        pet.record_leaderboard(board, "octocat", 420_000, t0 - 86400, "B+")
        visits = [
            ["the-longest-possible-github-username-39", "code", t0, "S", 999 * 10**15_003, "🍝", 1, 999 * 10**15_003],
            ["octocat", "play", t0 - 86400, "B+", 420_000, "🎾", 1, 420_000],
        ]
        self.github.leaderboard = pet.dump_leaderboard(board, t0, top_visits=visits, recent_visits=visits)
        audit = """(width) => {
            const issues = [];
            if (document.documentElement.scrollWidth > width) issues.push(`overflow:${document.documentElement.scrollWidth}>${width}`);
            const links = [...document.querySelectorAll(".site-links a")];
            if (links.length !== 3) issues.push(`nav-links:${links.length}`);
            if (new Set(links.map(a => Math.round(a.getBoundingClientRect().top))).size > 1) issues.push("nav-wrapped");
            for (const a of links) if (a.scrollWidth > a.clientWidth + 2) issues.push(`nav-clip:${a.textContent.trim()}`);
            return issues;
        }"""
        locale_pages = {}
        for width, scheme, locale in ((320, "light", "vi-VN"), (320, "dark", "fr-FR"), (390, "light", "en-US"), (390, "dark", "en-US")):
            with self.subTest(width=width, scheme=scheme, locale=locale):
                if locale in locale_pages:
                    page = locale_pages[locale]
                    page.emulate_media(color_scheme=scheme)
                    page.set_viewport_size({"width": width, "height": 844})
                    page.goto(self.url, wait_until="domcontentloaded")
                else:
                    page = self.open(context=self.new_context(locale))
                    page.emulate_media(color_scheme=scheme)
                    page.set_viewport_size({"width": width, "height": 844})
                    locale_pages[locale] = page
                expect(page.locator("#result")).to_be_visible()
                nav_bg = page.locator(".site-nav").evaluate("el => getComputedStyle(el).backgroundColor")
                self.assertEqual(nav_bg, "rgb(255, 253, 248)" if scheme == "light" else "rgb(10, 12, 16)")
                self.assertEqual(page.evaluate(audit, width), [])
                page.goto(self.url + "leaderboard/?user=octocat", wait_until="domcontentloaded")
                expect(page.locator("#lb-body tr.lb-you")).to_be_visible()
                self.assertEqual(page.evaluate(audit, width), [])
                page.goto(self.url + "details.html", wait_until="domcontentloaded")
                self.paste(MORE, page)
                expect(page.locator("#more-result")).not_to_have_class("empty")
                self.assertEqual(page.evaluate(audit, width), [])
                self.assertEqual(page.errors, [])


if __name__ == "__main__":
    unittest.main()
