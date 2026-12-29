"""Unit tests for pet.card, pet.store, pet.archive, and pet.cli."""

import contextlib
import io
import json
import os
import re
import subprocess
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

from tests.helpers import SCRIPTS_DIR, temp_workdir
import pet
from pet import archive, card, cli, rules, stages, store


class TestPetCardRendering(unittest.TestCase):
    def test_brand_stack_game_ai_custom_and_emoji_icons(self):
        self.assertTrue((SCRIPTS_DIR / "data" / "devicons.json").exists())
        # All brand/stack/game/AI SVGs and custom PNGs resolve to valid data: URIs
        for name in ("HTML5", "CSS", "JavaScript", "TypeScript", "Python", "Java", "Git", "Docker",
                     "VS Code", "GitHub Actions", "PostgreSQL", "Windows 11", "PyTorch",
                     "Canva", "Roblox Studio", "Hugging Face", "Scratch", "Termux", "Linux Mint",
                     "Google Translate", "Playwright", "QEMU", "AI Chatbot", "GitHub", "LaTeX",
                     "Gemini", "Claude Code", "ChatGPT Codex", "OpenCode", "GitHub Copilot"):
            with self.subTest(svg_stage=name):
                uri = card.icon(name) or ""
                self.assertTrue(uri.startswith("data:image/svg+xml;base64,"), name)
                self.assertIn("<image class=\"pet\"", "".join(card.portrait("🐍", name)))

        for name in ("wikiepeidia", "chuchoagaran", "howtokillothers", "METHLAB", "SAM SunG", "BeamNG.drive"):
            self.assertTrue((card.icon(name) or "").startswith("data:image/png;base64,"), name)
        # Generic/nature/country stages use lightweight native emojis (no icon bloat)
        for name in ("Egg", "Bug", "Sprout", "Việt Nam", "Suomi"):
            self.assertIsNone(card.icon(name))
            self.assertIn("<text class=\"pet\"", "".join(card.portrait("🌱", name)))
        # Remote GitHub avatar stages fall back cleanly to native emoji when offline / un-inlined
        for name, emoji in (("hinatanguyen", "🖥️"), ("Yii-de", "🎮")):
            self.assertIsNone(card.icon(name))
            p_html = "".join(card.portrait(emoji, name))
            self.assertIn("<text class=\"pet\"", p_html)
            self.assertIn(emoji, p_html)
        for grade in ("C", "B", "S", "S★"):
            ring = "".join(card.portrait("🌟", f"GitHub Rank {grade}" if grade != "S★" else "GitHub Rank S ★"))
            self.assertIn("pet-grade", ring)

    def test_remote_github_avatar_fetch_and_fallbacks(self):
        import http.client
        from metrics import _rust

        class _FakeResp:
            def __init__(self, body: bytes, final_url: str, headers: dict | None = None, read_error: Exception | None = None):
                self._body = body
                self._url = final_url
                self.headers = headers or {}
                self._read_error = read_error

            def geturl(self):
                return self._url

            def read(self, n=-1):
                if self._read_error is not None:
                    raise self._read_error
                return self._body if n < 0 else self._body[:n]

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        avatar_url = "https://avatars.githubusercontent.com/u/184117229?s=128&v=4"
        png_bytes = b"\x89PNG\r\n\x1a\n" + b"x" * 16
        jpeg_bytes = b"\xff\xd8\xff\xe0" + b"y" * 16

        # Non-allowlisted host is rejected without network access
        self.assertIsNone(_rust._fetch_remote_icon("https://evil.example/a.png"))
        # Offline / fetch_remote=False leaves URL untouched so Rust uses emoji fallback
        self.assertEqual(_rust._resolve_icon_uri(avatar_url, {}, fetch_remote=False), avatar_url)
        # Valid PNG and JPEG avatars inline to base64 data URIs (including matching Content-Length)
        _rust._REMOTE_ICON_CACHE.clear()
        with patch.object(_rust.urllib.request, "urlopen", return_value=_FakeResp(png_bytes, avatar_url, {"Content-Length": str(len(png_bytes))})):
            uri = _rust._resolve_icon_uri(avatar_url, {}, fetch_remote=True)
            self.assertTrue(uri.startswith("data:image/png;base64,"))
        _rust._REMOTE_ICON_CACHE.clear()
        with patch.object(_rust.urllib.request, "urlopen", return_value=_FakeResp(jpeg_bytes, avatar_url)):
            uri = _rust._resolve_icon_uri(avatar_url, {}, fetch_remote=True)
            self.assertTrue(uri.startswith("data:image/jpeg;base64,"))
        # HTML/non-image, oversized, redirected-off-host, truncated Content-Length, bad Content-Length, IncompleteRead, and network error all fall back to raw URL (-> emoji)
        for bad_resp in (
            _FakeResp(b"<html>not an image</html>", avatar_url),
            _FakeResp(png_bytes, "https://evil.example/redirect.png"),
            _FakeResp(b"\x89PNG\r\n\x1a\n" + b"z" * (_rust._REMOTE_ICON_MAX_BYTES + 10), avatar_url),
            _FakeResp(b"\xff\xd8\xff\xe0", avatar_url, {"Content-Length": "100"}),
            _FakeResp(jpeg_bytes, avatar_url, {"Content-Length": str(_rust._REMOTE_ICON_MAX_BYTES + 1)}),
            _FakeResp(jpeg_bytes, avatar_url, {"Content-Length": "not-a-number"}),
            _FakeResp(jpeg_bytes, avatar_url, read_error=http.client.IncompleteRead(b"\xff\xd8\xff\xe0", 96)),
        ):
            _rust._REMOTE_ICON_CACHE.clear()
            with patch.object(_rust.urllib.request, "urlopen", return_value=bad_resp):
                self.assertEqual(_rust._resolve_icon_uri(avatar_url, {}, fetch_remote=True), avatar_url)
        _rust._REMOTE_ICON_CACHE.clear()
        with patch.object(_rust.urllib.request, "urlopen", side_effect=OSError("offline")):
            self.assertEqual(_rust._resolve_icon_uri(avatar_url, {}, fetch_remote=True), avatar_url)
        _rust._REMOTE_ICON_CACHE.clear()

    def test_render_cycles_countries_ultra_crit_streak_and_lines_ratios(self):
        now = 1_798_000_000
        # Country stages render native flag emoji + authentic mother-tongue moods with translate="no"
        for country, flag, snippet in (
            ("Việt Nam", "🇻🇳", "phở"),
            ("Ghana", "🇬🇭", "M'améé!"),
            ("Nigeria", "🇳🇬", "Mo ti yó!"),
            ("South Africa", "🇿🇦", "Ngisuthi!"),
            ("Éire", "🇮🇪", "Táim lán"),
            ("Aotearoa", "🇳🇿", "Kua makona"),
            ("Paraguay", "🇵🇾", "Che ryguata"),
            ("Fiji", "🇫🇯", "Au sa mamau"),
            ("Seychelles", "🇸🇨", "Mon plen"),
        ):
            with self.subTest(country=country):
                c_lv = next(lv for lv, _, nm in stages.STAGES if nm == country)
                st_c = store.hydrate_state({"xp": 10 * c_lv * c_lv, "last_fed": now - 60, "owner": "wikiepeidia", "rank": "A", "score": 15.0})
                svg_c = card.render(st_c, now)
                root_c = ET.fromstring(svg_c)
                self.assertIn(flag, svg_c)
                self.assertIn(snippet, "".join(root_c.itertext()))
                self.assertIn('translate="no"', svg_c)

        # Cycle 2+ pill + Ultra Lucky holographic tile + Pet Streak + code lines ratio + Top 10 Pure XP board
        st_hi = store.hydrate_state({
            "xp": 10 * (10**12) ** 2,
            "feeds": 12, "plays": 5, "last_fed": now - 60, "owner": "wikiepeidia", "rank": "S", "score": 0.5,
            "decay": -25, "streak": 400, "active_day": rules.utc_day(now),
            "lines": [4_500_000, 1_500_000],
            "recent": [["alice", "feed", now, "A+", 9_999_999, "🍕", 240905, 50_000]],
            "top": [["alice", "feed", now, "A+", 9_999_999, "🍕", 240905, 50_000]],
        })
        svg_hi = card.render(st_hi, now)
        ET.fromstring(svg_hi)
        for expected in ("★2", "tile-ultra", "ultra-stroke", "🔥 Pet streak", "💻 Code lines", "400d Pet Streak",
                         "✨ Total XP farmed", "📈 Level bonus", "⚡ XP multiplier", "🍖 Fed", "🎾 Played",
                         "Total lines modified:", "Top 1 visit", "+50,000 XP", "+10 Million XP",
                         "0 / 20 Trillion XP", "20 Trillion XP left", 'class="xp-pct number"', ">0%</text>",
                         'class="boost-chev"', 'class="lines-stream"', 'class="lines-seam"'):
            self.assertIn(expected, svg_hi)
        self.assertNotIn("xp-pct-bg", svg_hi)
        self.assertNotIn("progress:", svg_hi)

        # Distinct pet-bar animations across Boost (1d), Decay (0d calm, 3d warning, 10d dormant), and 1-sided Code Lines
        svg_boost1 = card.render(store.hydrate_state({"xp": 100, "last_fed": now - 60, "decay": -2, "streak": 1, "active_day": rules.utc_day(now)}), now)
        self.assertIn('class="boost-chev"', svg_boost1)
        self.assertIn('class="boost-surge"', svg_boost1)
        svg_calm = card.render(store.hydrate_state({"xp": 100, "last_fed": now - 60, "decay": 0, "active_day": rules.utc_day(now), "lines": [500, 0]}), now)
        self.assertIn('class="decay-calm"', svg_calm)
        self.assertIn("lines-pulse-r", svg_calm)
        self.assertNotIn("lines-pulse-l", svg_calm)
        self.assertNotIn('class="lines-seam"', svg_calm)
        svg_warn = card.render(store.hydrate_state({"xp": 100, "last_fed": now - 60, "decay": 3, "active_day": rules.utc_day(now), "lines": [0, 500]}), now)
        self.assertIn('class="decay-warn"', svg_warn)
        self.assertIn("lines-pulse-l", svg_warn)
        self.assertNotIn("lines-pulse-r", svg_warn)
        svg_dormant = card.render(store.hydrate_state({"xp": 100, "last_fed": now - 60, "decay": 10, "active_day": rules.utc_day(now)}), now)
        self.assertNotIn('class="decay-warn"', svg_dormant)
        self.assertNotIn('class="decay-calm"', svg_dormant)

        # Percentage sits cleanly AFTER the fill tip on the constant-contrast gray track (0-91%); tucks inside right tip only when nearly full (92-99%)
        self.assertIn('class="xp-pct number" x="136" y="83.8" text-anchor="start">0%</text>', svg_hi)
        st_lo = store.hydrate_state({"xp": 10 * 35 * 35 + 177, "last_fed": now - 60, "owner": "wikiepeidia", "rank": "B+", "score": 45.0})
        svg_lo = card.render(st_lo, now)
        ET.fromstring(svg_lo)
        self.assertIn("177 / 710 XP", svg_lo)
        self.assertIn("533 XP to level 36", svg_lo)
        self.assertIn('text-anchor="start">25%</text>', svg_lo)
        self.assertIn('width="485"', svg_lo)
        self.assertIn('class="xp-track"', svg_lo)
        # 84% still has enough track room to sit outside on the light porcelain track; 95% tucks cleanly inside the right edge of the fill
        st_84 = store.hydrate_state({"xp": 10 * 35 * 35 + 596, "last_fed": now - 60, "owner": "wikiepeidia", "rank": "B+", "score": 45.0})
        self.assertIn('text-anchor="start">84%</text>', card.render(st_84, now))
        st_95 = store.hydrate_state({"xp": 10 * 35 * 35 + 675, "last_fed": now - 60, "owner": "wikiepeidia", "rank": "B+", "score": 45.0})
        self.assertIn('text-anchor="end">95%</text>', card.render(st_95, now))
        # Regression: exact integer half-up rounding (74/510 = 14.51% -> 15%, 509/510 -> 99% tucked inside)
        for extra, expected_pct, expected_anc in ((73, "14%", "start"), (74, "15%", "start"), (509, "99%", "end")):
            st_round = store.hydrate_state({"xp": 10 * 25 * 25 + extra, "last_fed": now - 60, "owner": "wikiepeidia", "rank": "B+", "score": 45.0})
            svg_round = card.render(st_round, now)
            self.assertIn(f'text-anchor="{expected_anc}">{expected_pct}</text>', svg_round)
            self.assertIn(f"{510 - extra} XP to level 26", svg_round)
        # When tucked inside on a near-full rainbow bar (95%), sparkles never overlap the label
        lv_rb = 10**12
        lo_rb, hi_rb = 10 * lv_rb * lv_rb, 10 * (lv_rb + 1) ** 2
        svg_rb95 = card.render(store.hydrate_state({"xp": lo_rb + (hi_rb - lo_rb) * 95 // 100, "last_fed": now - 60}), now)
        tx = int(re.search(r'class="xp-pct number" x="(\d+)"', svg_rb95).group(1))
        lbl_left, lbl_right = tx - 28, tx
        for sx in re.findall(r'class="move spark" x="(\d+)"', svg_rb95):
            scx = int(sx) + 6
            self.assertTrue(scx < lbl_left - 10 or scx > lbl_right + 10)
        st_giant = store.hydrate_state({"xp": 10**400, "last_fed": now - 60, "owner": "wikiepeidia", "rank": "S", "score": 0.5})
        ET.fromstring(card.render(st_giant, now))

        # WCAG 2.1 AAA (>=7.0:1) on porcelain light track (#04479e on #eef2f6) and dark track (#f0f6fc on #30363d) + WCAG 2.1 AA (>=4.5:1) when tucked inside (91-99%)
        self.assertGreaterEqual(card._wcag_contrast(card._hex_rgb("#04479e"), card._hex_rgb("#eef2f6")), 7.0)
        self.assertGreaterEqual(card._wcag_contrast(card._hex_rgb("#f0f6fc"), card._hex_rgb("#30363d")), 7.0)
        for name, (col, _) in stages.LOOKS.items():
            rgb = card._hex_rgb(col)
            for trk in ("#eef2f6", "#30363d"):
                t_rgb = card._hex_rgb(trk)
                for glow in (0.4, 0.6, 0.85, 1.0):
                    ink, halo = card._bar_pct_ink((rgb,), glow, trk)
                    comp = tuple(round(glow * a + (1.0 - glow) * b) for a, b in zip(rgb, t_rgb))
                    self.assertGreaterEqual(card._wcag_contrast(card._hex_rgb(ink), comp), 4.5, f"{name} on {trk} glow={glow}")
                    self.assertEqual(halo, "")
        rb_rgbs = [card._hex_rgb(c) for c in dict.fromkeys(card.RAINBOW)]
        for trk in ("#eef2f6", "#30363d"):
            t_rgb = card._hex_rgb(trk)
            for glow in (0.4, 0.6, 0.85, 1.0):
                ink, halo = card._bar_pct_ink(rb_rgbs, glow, trk)
                min_cr = min(card._wcag_contrast(card._hex_rgb(ink), tuple(round(glow * a + (1.0 - glow) * b) for a, b in zip(r, t_rgb))) for r in rb_rgbs)
                self.assertTrue(min_cr >= 4.5 or "paint-order: stroke fill" in halo)
        # Devin Review regression: shimmer masks out cleanly before a tucked-in percentage (lv=300, 95%)
        st_shimmer = store.hydrate_state({"xp": 10 * 300 * 300 + 5710, "last_fed": now - 60, "owner": "wikiepeidia", "rank": "A", "score": 15.0})
        svg_shimmer = card.render(st_shimmer, now)
        ET.fromstring(svg_shimmer)
        self.assertIn('mask="url(#shine-mask)"', svg_shimmer)
        tx_shimmer = int(re.search(r'class="xp-pct number" x="(\d+)"', svg_shimmer).group(1))
        fade_end = int(re.search(r'id="shine-fade"[^>]*x2="(\d+)"', svg_shimmer).group(1))
        self.assertLessEqual(fade_end, tx_shimmer - 28)
        self.assertIn('height="3.5"', svg_shimmer)

        # Code-lines ratio color classes across all 6 buckets
        self.assertEqual(card.lines_ratio_class(0, 0), "lines-r0")
        self.assertEqual(card.lines_ratio_class(95, 5), "lines-r5")
        self.assertEqual(card.lines_ratio_class(75, 25), "lines-r4")
        self.assertEqual(card.lines_ratio_class(50, 50), "lines-r3")
        self.assertEqual(card.lines_ratio_class(30, 70), "lines-r2")
        self.assertEqual(card.lines_ratio_class(5, 95), "lines-r1")
        self.assertEqual(card.visit_date(now), "23/12/2026")
        self.assertEqual(card.visit_date("bad"), "")

    def test_full_illion_numbers_never_collapse_to_scientific_below_ceiling(self):
        from decimal import Decimal
        from pet import bignum
        from metrics import infinite_number as inf

        now = 1_798_500_000
        sci_pat = re.compile(r"\b\d+(?:\.\d+)?e\d", re.I)

        # 1. User-reported 1.8e437, live 2.81e449, longest Tier 1 (42 chars), Tier 2 Millillion,
        #    60-char compound Millillion, 100y Picillion compound, exact Femtillion, and MAX_NAMED_EXPONENT
        cases = [
            ("1.8e+437", "180 Quattuorquadragintacentillion", "1.8e437"),
            ("2.811656e+449", "281.2 Octoquadragintacentillion", "2.8e449"),
            ("9.999e+2267", "999.9 Quattuorquinquagintaseptingentillion", "1e2,268"),
            ("1e+3003", "1 Millillion", "1e3003"),
            ("9.999e+2999999", "999.9 Novemnonagintanongentimillioctononagintanongentillion", "1e3"),
            ("1e+100000000000000", "Tretrigintapicotretriginta", "1e100"),
            ("1e+3000000000000003", "1 Femtillion", "1e3"),
            (f"1e+{inf.MAX_NAMED_EXPONENT}", "Trifemtodupico", "1e9"),
        ]
        for xp_raw, expected_substr, forbidden_sci in cases:
            with self.subTest(xp=xp_raw):
                st = store.hydrate_state({
                    "xp": xp_raw,
                    "feeds": 2, "plays": 1, "last_fed": now - 60,
                    "owner": "wikiepeidia", "rank": "A-", "score": 32.7,
                    "decay": -136, "streak": 8, "active_day": rules.utc_day(now),
                    "lines": [4_706_753, 2_173_742],
                    "recent": [["hinatanguyen", "feed", now, "C", "1.8e+437", "🍖", 1, 989]],
                })
                svg = card.render(st, now)
                root = ET.fromstring(svg)
                text_nodes = [el.text for el in root.iter() if el.tag.endswith("text") and el.text]
                joined = "\n".join(text_nodes)
                self.assertIn(expected_substr, joined)
                self.assertNotIn(forbidden_sci, joined)
                self.assertNotRegex(joined, sci_pat, f"Unexpected scientific fallback in pet card for {xp_raw}: {joined}")
                # Visitor +XP also stays full -illion name (never +1.8e437 XP)
                self.assertIn("+180 Quattuorquadragintacentillion XP", joined)

        # 2. Past MAX_NAMED_EXPONENT (> 9,007,199,254,740,991): cleanly falls back to scientific notation
        over = bignum.SciNum(Decimal("1.8"), inf.MAX_NAMED_EXPONENT + 1)
        st_over = store.hydrate_state({"xp": over, "last_fed": now - 60, "owner": "wikiepeidia", "rank": "A-", "score": 32.7})
        svg_over = card.render(st_over, now)
        ET.fromstring(svg_over)
        self.assertIn(f"1.8e{inf.MAX_NAMED_EXPONENT + 1:,}", svg_over)


class TestPetStoreArchiveAndCli(unittest.TestCase):
    def test_apply_receipts_owner_vs_visitor_cooldown_callout_and_pure_xp(self):
        now = 1_798_000_000
        st = store.hydrate_state({"xp": 0, "owner": "wikiepeidia", "lines": [2_000_000, 0], "badges": {"pull-shark": 2}})
        with patch.object(rules, "roll", return_value=10), patch.object(rules, "roll_crit", return_value=(None, 1)):
            # Visitor feed pings @user + levels up -> > [!TIP] LEVEL UP callout + Pure XP recorded at index 7
            reply = store.apply(st, "alice", "feed", now, ("A", 20.0, [500, 20, 10, 5, 50, 10], "full"))
            self.assertIn(", @alice!", reply)
            self.assertIn("> [!TIP]", reply)
            self.assertIn("**⬆️ LEVEL UP!**", reply)
            self.assertIn("You leveled the pet by **+", reply)
            self.assertIn("Pure XP", reply)
            self.assertEqual(len(st["recent"][0]), 8)
            self.assertGreater(st["recent"][0][4], st["recent"][0][7])
            self.assertEqual(len(st["top"]), 1)

            # Cooldown rejects immediate repeat
            cd = store.apply(st, "alice", "feed", now + 60, ("A", 20.0, [500, 20, 10, 5, 50, 10], "full"))
            self.assertIn("on cooldown", cd)

            # Owner's own visit pays raw roll only and pings @owner
            xp_before = st["xp"]
            own = store.apply(st, "wikiepeidia", "feed", now + 120, ("S", 1.0, [9999, 99, 99, 99, 999, 99], "full"))
            self.assertIn(", @wikiepeidia!", own)
            self.assertIn("raw roll only", own)
            self.assertEqual(st["xp"] - xp_before, 10)

            # Fallback snack (code=None) never enters Top 10
            top_before = list(st["top"])
            snack = store.apply(st, "bob", "code", now + 180, ("S", 1.0, [9999, 99, 99, 99, 999, 99], "full"), code=None)
            self.assertIn("snack instead", snack)
            self.assertEqual(st["top"], top_before)

            # High-level visit triggering smooth surge scaling transparently reports it in the receipt table
            st_hi = store.hydrate_state({"xp": 10**60, "owner": "wikiepeidia", "decay": -100, "active_day": rules.utc_day(now),
                                         "lines": [5_000_000, 1_000_000], "badges": {"pull-shark": 4}})
            damped_reply = store.apply(st_hi, "carol", "feed", now, ("S", 1.0, [9999, 99, 99, 99, 999, 99], "full"))
            self.assertIn("Smooth surge scaling", damped_reply)
            self.assertNotIn("Smooth surge scaling", reply)

        # Legacy pre-Pure-XP records (len 7) are excluded from Pure-XP _seed_top,
        # yet card.render() still falls back to them so the Last/Top carousel animation stays alive before the first Pure-XP visit
        legacy_state = store.hydrate_state({
            "xp": 1000, "last_fed": now - 60,
            "recent": [["hinatanguyen", "feed", now, "C", 989], ["chuchoagaran", "play", now - 60, "C", 21]],
            "top": [],
        })
        self.assertEqual(store._seed_top(legacy_state), [])
        svg_legacy = card.render(legacy_state, now)
        ET.fromstring(svg_legacy)
        for expected in ('class="board-page board-recent"', 'class="board-page board-top"', "🏆 Top 2 visits", "🥇", "+989 XP", "board-dots"):
            self.assertIn(expected, svg_legacy)

        # Merge + dedup + dump_leaderboard
        merged = store.merge_visits(
            [{"issue": 1, "login": "alice", "action": "feed", "when": now, "rank": None, "xp": 500, "pure_xp": 50, "treat": "🍕", "crit": 1}],
            [["alice", "feed", now, "A", 500, "🍕", 5, 50]],
        )
        self.assertEqual(len(merged), 1)
        self.assertEqual((merged[0]["rank"], merged[0]["crit"], merged[0]["issue"]), ("A", 5, 1))
        dumped = store.dump_leaderboard({}, now, recent_visits=merged, top_visits=merged)
        self.assertEqual(dumped["top_visits"][0]["pure_xp"], "50")

    def test_pet_archive_neon_queries_and_flush(self):
        with patch.object(archive.wakatime_archive, "query", return_value=[*([[]] * len(archive.SCHEMA)), []]), \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(archive.record_visits([{"issue": 1, "login": "a", "action": "feed", "xp": "10", "visited_at": "2026-12-20T00:00:00Z"}]))
            self.assertTrue(archive.save_baselines({"releases": 5}))
            self.assertTrue(archive.save_state("merged_others", {"owner": "w", "oids": []}))
        rows = [[1, "alice", "feed", "5000", "🍕", "A", "2026-12-20T00:00:00Z", "5", "200"]]
        with patch.object(archive.wakatime_archive, "query", return_value=[*([[]] * len(archive.SCHEMA)), rows]):
            top = archive.load_top_visits(10)
            self.assertEqual((top[0]["login"], top[0]["pure_xp"], top[0]["crit"]), ("alice", 200, 5))

    def test_cli_main_sweep_and_owner_stats_failure_skips_merged_state_staging(self):
        now = 1_798_000_000
        # 1. Normal sweep with 1 visitor issue + 1 closed-unpaid issue + 1 owner meta-note
        issues = [
            {"number": 10, "title": "pet: feed", "author": {"login": "alice"}, "createdAt": "2026-12-23T00:00:00Z", "state": "OPEN"},
            {"number": 11, "title": "pet: play", "author": {"login": "bob"}, "createdAt": "2026-12-23T00:01:00Z", "state": "CLOSED", "comments": []},
            {"number": 12, "title": "pet: card overflows on mobile", "author": {"login": "wikiepeidia"}, "createdAt": "2026-12-23T00:02:00Z", "state": "OPEN"},
        ]
        with temp_workdir() as tmp:
            (tmp / "pet-issues.json").write_text(json.dumps(issues), encoding="utf8")
            no_git = subprocess.CompletedProcess([], 1, b"", b"")
            with patch.dict(os.environ, {"GITHUB_REPOSITORY_OWNER": "wikiepeidia"}), \
                 patch.object(cli.subprocess, "run", return_value=no_git), \
                 patch.object(cli, "pet_archive", None), \
                 contextlib.redirect_stdout(io.StringIO()):
                cli.main(stats=lambda u, full=True: ("B+", 45.0, [200, 10, 5, 5, 10, 5], "full"), now=now)
            replies = json.loads((tmp / "pet-replies.json").read_text(encoding="utf8"))
            self.assertEqual([r[0] for r in replies], [10, 11])
            svg = (tmp / "images" / "pet.svg").read_text(encoding="utf8")
            ET.fromstring(svg)
            self.assertIn('data-num-locale="vi"', svg)

        # 2. CodeRabbit regression: if owner stats fail (None), do NOT write pet-merged-state.json
        with temp_workdir() as tmp:
            no_git = subprocess.CompletedProcess([], 1, b"", b"")

            def fake_scan(owner, prev, **kw):
                kw["merged_others_out"].append(("h1", "2026-12-22T12:00:00Z", True))
                kw["merged_state"].update({"owner": owner, "oids": ["h1"], "repos": {"r1": {"done": True}}})
                return ([10, 5], {"version": 2, "done": True, "owner": owner, "added": 10, "removed": 5, "stars": 0, "extras_count": 1, "tips": {}, "oids": []})

            with patch.dict(os.environ, {"GITHUB_REPOSITORY_OWNER": "wikiepeidia"}), \
                 patch.object(cli.subprocess, "run", return_value=no_git), \
                 patch.object(cli.pet_lines, "fetch_code_lines", fake_scan), \
                 patch.object(cli.pet_archive, "load_state", return_value={"owner": "wikiepeidia", "oids": [], "repos": {}}), \
                 patch.object(cli.pet_archive, "load_recent_visits", return_value=None), \
                 patch.object(cli.pet_archive, "load_top_visits", return_value=None), \
                 contextlib.redirect_stdout(io.StringIO()):
                cli.main(stats=lambda u, full=True: None, now=now, lines=cli.pet_lines.fetch_code_lines)
            self.assertFalse((tmp / "pet-merged-state.json").exists())

        # 3. Single-sweep level snapshot: grow + grow_extras + grow_actions in one run share starting lv (no triple-compounding)
        with temp_workdir() as tmp:
            saved_st = store.hydrate_state({
                "xp": 10**40, "owner": "wikiepeidia", "rank": "A", "score": 25.0,
                "seen": [100, 10, 5, 5, 10, 2], "decay": -40, "streak": 4, "active_day": rules.utc_day(now),
                "checked": "2026-12-22T22:00:00Z", "actions_checked": "2026-12-22T22:00:00Z",
                "lines": [2_000_000, 500_000], "badges": {"pull-shark": 2},
            })
            start_lv = stages.level(saved_st["xp"])
            seen_lvs = []
            orig_gain = rules.gain

            def spy_gain(base, mult, lv, *args, **kwargs):
                seen_lvs.append(lv)
                return orig_gain(base, mult, lv, *args, **kwargs)

            prev_cache = {"version": 2, "done": True, "owner": "wikiepeidia", "added": 2_000_000, "removed": 500_000, "stars": 10, "extras_count": 5, "tips": {}, "oids": []}

            def fake_git(cmd, **kw):
                spec = cmd[-1] if cmd else ""
                if spec.endswith("images/pet.json"):
                    return subprocess.CompletedProcess(cmd, 0, json.dumps(saved_st).encode(), b"")
                if spec.endswith("images/pet-lines-cache.json"):
                    return subprocess.CompletedProcess(cmd, 0, json.dumps(prev_cache).encode(), b"")
                return subprocess.CompletedProcess(cmd, 1, b"", b"")

            with patch.dict(os.environ, {"GITHUB_REPOSITORY_OWNER": "wikiepeidia"}), \
                 patch.object(cli.subprocess, "run", side_effect=fake_git), \
                 patch.object(cli, "pet_archive", None), \
                 patch.object(rules, "gain", side_effect=spy_gain), \
                 patch.object(rules, "roll_crit", return_value=(None, 1)), \
                 contextlib.redirect_stdout(io.StringIO()):
                cli.main(
                    stats=lambda u, full=True: ("A", 25.0, [110, 12, 6, 5, 10, 2], "full"),
                    since=lambda u, a, b: 0,
                    lines=lambda u, prev: ([2_000_000, 500_000], dict(prev_cache, extras_count=8)),
                    actions=lambda u, a, b: 4,
                    now=now,
                )
            # First 3 gain() calls are grow, grow_extras, grow_actions — all MUST share start_lv (followed by board() calls)
            self.assertGreaterEqual(len(seen_lvs), 3)
            self.assertEqual(seen_lvs[:3], [start_lv, start_lv, start_lv])

    def test_new_extra_metrics_seed_baselines_without_phantom_backfill(self):
        now = 1_798_000_000
        saved_st = store.hydrate_state({
            "xp": 1000, "owner": "wikiepeidia", "rank": "A", "score": 25.0,
            "seen": [100, 10, 5, 5, 10, 2], "decay": 0, "streak": 0, "active_day": rules.utc_day(now),
            "checked": "2026-12-22T22:00:00Z", "actions_checked": "2026-12-22T22:00:00Z",
        })
        prev_cache = {"version": 2, "done": True, "owner": "wikiepeidia", "added": 0, "removed": 0, "stars": 0,
                      "extras_count": 5, "tips": {}, "oids": []}

        # 1. With Neon baselines present: brand-new keys (created_repos/pr_comments/issue_thread_comments) seed cleanly
        #    without paying phantom historical totals, while existing keys (releases 5 -> 6) still pay their real delta!
        paid_deltas = []
        orig_grow_extras = rules.grow_extras

        def spy_grow_extras(st, delta, score, **kw):
            paid_deltas.append(delta)
            return orig_grow_extras(st, delta, score, **kw)

        def fake_scan(owner, prev, **kw):
            kw["extras_out"].update({"releases": 6, "created_repos": 46, "pr_comments": 920, "issue_thread_comments": 54})
            return ([0, 0], dict(prev_cache, extras_schema=7, extras_count=1026))

        def fake_git(cmd, **kw):
            spec = cmd[-1] if cmd else ""
            if spec.endswith("images/pet.json"):
                return subprocess.CompletedProcess(cmd, 0, json.dumps(saved_st).encode(), b"")
            if spec.endswith("images/pet-lines-cache.json"):
                return subprocess.CompletedProcess(cmd, 0, json.dumps(prev_cache).encode(), b"")
            return subprocess.CompletedProcess(cmd, 1, b"", b"")

        with temp_workdir() as tmp:
            with patch.dict(os.environ, {"GITHUB_REPOSITORY_OWNER": "wikiepeidia"}), \
                 patch.object(cli.subprocess, "run", side_effect=fake_git), \
                 patch.object(cli.pet_lines, "fetch_code_lines", fake_scan), \
                 patch.object(cli.pet_archive, "load_baselines", return_value={"releases": 5}), \
                 patch.object(cli.pet_archive, "load_state", return_value=None), \
                 patch.object(cli.pet_archive, "load_recent_visits", return_value=None), \
                 patch.object(cli.pet_archive, "load_top_visits", return_value=None), \
                 patch.object(rules, "grow_extras", side_effect=spy_grow_extras), \
                 contextlib.redirect_stdout(io.StringIO()):
                cli.main(stats=lambda u, full=True: ("A", 25.0, [100, 10, 5, 5, 10, 2], "full"),
                         since=lambda u, a, b: 0, lines=cli.pet_lines.fetch_code_lines, now=now)
            self.assertEqual(paid_deltas, [{"releases": 1}])
            seeded = json.loads((tmp / "pet-baselines.json").read_text(encoding="utf8"))
            self.assertEqual(seeded, {"releases": 6, "created_repos": 46, "pr_comments": 920, "issue_thread_comments": 54})

        # 2. Without Neon: cache schema upgrade (None -> 20) seeds aggregate extras_count with zero phantom payout
        paid_deltas.clear()
        with temp_workdir() as tmp:
            with patch.dict(os.environ, {"GITHUB_REPOSITORY_OWNER": "wikiepeidia"}), \
                 patch.object(cli.subprocess, "run", side_effect=fake_git), \
                 patch.object(cli, "pet_archive", None), \
                 patch.object(rules, "grow_extras", side_effect=spy_grow_extras), \
                 contextlib.redirect_stdout(io.StringIO()):
                cli.main(stats=lambda u, full=True: ("A", 25.0, [100, 10, 5, 5, 10, 2], "full"),
                         since=lambda u, a, b: 0,
                         lines=lambda u, prev: ([0, 0], dict(prev_cache, extras_schema=20, extras_count=1026)), now=now)
            self.assertEqual(paid_deltas, [])

    def test_bignum_trillion_digit_roundtrip_and_svg_render(self):
        from pet import bignum
        now = 1_798_000_000
        # Exact int below 10^1000; SciNum compact string at/above 10^1000 (including 30 Trillion digits -> Picillion!)
        self.assertIsInstance(bignum.compact(10**400), int)
        huge = bignum.SciNum.from_log10(bignum.Decimal("3000000000003.5"))
        self.assertTrue(isinstance(huge, bignum.SciNum))
        self.assertLess(len(bignum.to_json(huge)), 64)
        self.assertEqual(bignum.parse(bignum.to_json(huge)), huge)
        self.assertIn("Picillion", stages.number(huge))
        st = store.hydrate_state({"xp": bignum.to_json(huge), "last_fed": now - 60, "owner": "sindresorhus", "rank": "S", "score": 0.004})
        self.assertEqual(st["xp"], huge)
        svg = card.render(st, now)
        ET.fromstring(svg)
        self.assertIn("★", svg)
        # 4-box stretched 2x2 Bento grid (290px wide boxes + split Fed/Played divider)
        self.assertEqual(card.TILE_W, 290)
        self.assertIn('width="289" height="47" rx="7"', svg)
        self.assertIn('class="tile-div"', svg)
        # Devin Review regression (PRRT_kwDOQZnrXM7Je_Dd): nonzero compact SciNum bar must show nonzero earned XP (never "0 / ... XP")
        st_94 = store.hydrate_state({"xp": bignum.SciNum.from_log10(bignum.Decimal("1000")), "last_fed": now - 60, "owner": "wikiepeidia", "rank": "A", "score": 15.0})
        svg_94 = card.render(st_94, now)
        ET.fromstring(svg_94)
        self.assertNotIn(">0 / ", svg_94)
        raw = json.dumps(store.serialize_state(st))
        self.assertLess(len(raw), 1024)
        # Devin Review regression (PRRT_kwDOQZnrXM7JnhVP): xp_approx persists across serialize/hydrate so rerenders keep identical progress
        st_damped = store.hydrate_state({"xp": int("5" + "3" * 366), "owner": "wikiepeidia", "rank": "A-", "score": 35.967, "last_fed": now - 100, "active_day": rules.utc_day(now)})
        store.apply(st_damped, "visitor", "feed", now, ("A+", 12.2, [1800, 140, 45, 220, 25, 18], "full"), crit=False)
        self.assertTrue(st_damped.get("xp_approx"))
        svg_before_save = card.render(st_damped, now)
        saved_damped = store.serialize_state(st_damped)
        self.assertTrue(saved_damped.get("xp_approx"))
        reloaded_damped = store.hydrate_state(json.loads(json.dumps(saved_damped)))
        self.assertEqual(card.render(reloaded_damped, now), svg_before_save)
        # Exact/early states omit xp_approx cleanly
        self.assertNotIn("xp_approx", store.serialize_state(store.hydrate_state({"xp": 5000})))
        # Neon archive parses compact scientific XP strings cleanly
        rows = [[7, "alice", "feed", bignum.to_text(huge), "🍕", "S", "2026-12-28T00:00:00Z", "5", "500"]]
        with patch.object(archive.wakatime_archive, "query", return_value=[*([[]] * len(archive.SCHEMA)), rows]):
            loaded = archive.load_recent_visits(10)
            self.assertEqual(loaded[0]["xp"], huge)
            self.assertEqual(loaded[0]["pure_xp"], 500)


if __name__ == "__main__":
    unittest.main()
