"""Shared Playwright harness: FakeGitHub, local static server, and fast reusable Chromium lifecycle."""

import functools
import http.server
import os
import re
import tempfile
import threading
import time
import unittest
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import unquote, urlparse

import tests.helpers  # noqa: F401
import pet
from tools import build_site

try:
    from playwright.sync_api import Error as PlaywrightError, expect, sync_playwright
    expect.set_options(timeout=20_000)
except ImportError:
    sync_playwright = None
    PlaywrightError = Exception
    expect = None

COUNTS = [2560, 40, 20, 65, 12, 30]
TODAY = date(2026, 12, 15)
MORE = ('{"active":[177,368],"best":[325,"2026-08-27"],"capped":false,"commits":[2131,231],"hidden":0,"issues":[24,0],"login":"octocat",'
        '"merged":[45,51],"pulls":[49,4],"repos":[55,1],"reviews":[60,2]}')

# Intercept only external HTTP(S) requests; localhost 127.0.0.1, blob:, and data: bypass CDP/Python IPC completely.
EXTERNAL_URL = re.compile(r"^https?://(?!127\.0\.0\.1(?::\d+)?/)")
CHROMIUM_ARGS = [
    "--disable-gpu",
    "--disable-dev-shm-usage",
    "--disable-extensions",
    "--disable-background-networking",
    "--disable-backgrounding-occluded-windows",
    "--disable-renderer-backgrounding",
    "--no-first-run",
]


def prepare_site(target_dir):
    """Build `_site` into `target_dir` and shorten retry pauses in the test copy of `app.js`."""
    build_site.build(target_dir)
    script = Path(target_dir, "app.js")
    for real, quick in (("await rest(2000)", "await rest(200)"), ("pauses = [500, 2500]", "pauses = [100, 500]")):
        source = script.read_text(encoding="utf8")
        assert real in source, real
        script.write_text(source.replace(real, quick), encoding="utf8")
    return str(target_dir)


class FakeGitHub:
    """Answers every external request the site makes; zero real network except CDN Pyodide (disk-cached)."""

    def __init__(self, site=None):
        self.site = site
        self.calls, self.status, self.headers = [], 200, {}
        self.user = {"login": "octocat", "type": "User", "created_at": "2024-01-25T18:44:36Z", "public_repos": 2, "followers": 30}
        self.left = {"core": 58, "commits": 9, "issues": 7}
        self.xp = 5000
        self.pet_extra = {}
        self.leaderboard = None
        self.search, self.stars = None, [5, 7]
        self.calendar, self.pet, self.commits = True, True, {"total_count": COUNTS[0], "incomplete_results": False}
        self.uses, self.published = None, False
        self.partial = False
        self.offline = ()
        self.throttled = None
        self.poison = ""
        self.lossy = False
        self.tampered = None
        self.stalled = None
        self.refuse_commits = False
        self.slow_years = {}
        self.renamed = {}
        self.missing = None
        self.hiccups = []
        self.broken = ()
        self.top = None

    def __call__(self, route):
        try:
            return self._handle(route)
        except PlaywrightError as exc:
            msg = str(exc).lower()
            if any(token in msg for token in ("disposed", "closed", "target")):
                return None
            raise

    def _handle(self, route):
        url = unquote(route.request.url)
        if any(part in url for part in self.offline):
            return route.abort()
        if self.stalled and self.stalled in url:
            return None
        if self.tampered and self.tampered in url:
            return route.fulfill(headers={"access-control-allow-origin": "*"}, content_type="text/javascript",
                                 body="window.hacked = true; export const loadPyodide = () => { window.hacked = true; };")
        if url.startswith("https://cdn.jsdelivr.net/pyodide/"):
            copy = Path(tempfile.gettempdir(), "pyodide-for-tests", *url.partition("/pyodide/")[2].split("/"))
            if not copy.exists():
                answer = route.fetch()
                if not answer.ok:
                    return route.fulfill(response=answer)
                copy.parent.mkdir(parents=True, exist_ok=True)
                part = copy.with_name(f"{copy.name}.{os.getpid()}")
                part.write_bytes(answer.body())
                part.replace(copy)
            return route.fulfill(path=copy, headers={"access-control-allow-origin": "*"})
        if url.startswith(("http://127.0.0.1", "blob:", "data:")):
            return route.continue_()
        if url.startswith("https://wikiepeidia.github.io/wikiepeidia/"):
            rel = url.split("?")[0].removeprefix("https://wikiepeidia.github.io/wikiepeidia/") or "index.html"
            if rel.endswith("/"):
                rel += "index.html"
            return route.fulfill(path=Path(self.site, rel))
        if url.startswith("https://github.com/") and ".png" in url:
            return route.fulfill(status=404, body="")
        self.calls.append(url)
        if self.lossy and self.calls.count(url) == 1:
            return route.abort()
        if self.throttled and self.throttled in url:
            return route.fulfill(status=429, headers={"access-control-allow-origin": "*", "access-control-expose-headers": "*", "retry-after": "600"}, json={})
        if "abacus" in url:
            if self.uses is None or "/stream/" in url:
                return route.fulfill(status=404, headers={"access-control-allow-origin": "*"}, json={"error": "Key not found"})
            self.uses += "/hit/" in url
            return self.reply(route, {"value": self.uses})
        if url.endswith(".svg"):
            svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="480" height="300"><text y="20">Best streak</text>{self.poison}</svg>'
            return route.fulfill(headers={"access-control-allow-origin": "*"}, content_type="image/svg+xml", body=svg) if self.published else route.abort()
        if any(part in url for part in self.broken):
            return route.fulfill(status=502, headers={"access-control-allow-origin": "*"}, json={})
        if any(part in url for part in self.hiccups):
            self.hiccups.remove(next(part for part in self.hiccups if part in url))
            return route.fulfill(status=502, headers={"access-control-allow-origin": "*"}, json={})
        if "jogruber" in url:
            asked = url.partition("?y=")[2] or "all"
            if self.slow_years.get(asked):
                self.slow_years[asked] -= 1
                return route.fulfill(status=504, headers={"access-control-allow-origin": "*"}, json={"error": "GitHub: Gateway timeout."})
            today = date.today()
            days = [{"date": str(today - timedelta(n)), "count": n % 7, "level": 1} for n in range(400)]
            days = [day for day in days if asked in ("all", day["date"][:4])]
            return self.reply(route, {"contributions": days}) if self.calendar else route.abort()
        if "pet-leaderboard.json" in url:
            return self.reply(route, self.leaderboard) if self.leaderboard is not None else route.abort()
        if "pet.json" in url:
            state = pet.NEW_PET | {"xp": self.xp} | self.pet_extra
            board = {"board": pet.board("B", 50.0, COUNTS, self.xp, pet.current_decay(state, time.time()), owner_visit=True)} if self.published == "all" else {}
            return self.reply(route, state | board) if self.pet else route.abort()
        if "/search/commits" in url and self.refuse_commits:
            return route.fulfill(status=403, headers={"access-control-allow-origin": "*;"}, json={"message": "Access to this site has been restricted."})
        if "/search/commits" in url:
            return self.reply(route, self.commits | ({"total_count": self.search["commits"]} if self.search else {}), "commits")
        if "/search/issues" in url:
            count = COUNTS[3] if "reviewed-by" in url else COUNTS[1] if "type:pr" in url else COUNTS[2]
            if self.search:
                count = self.search["reviews" if "reviewed-by" in url else "prs" if "type:pr" in url else "issues"]
            return self.reply(route, {"total_count": count, "incomplete_results": self.partial}, "issues")
        if "com/repos/" in url:
            owner = self.renamed.get(url.partition("/repos/")[2])
            return self.reply(route, {"owner": {"login": owner, "type": "User"}}, "core") if owner else route.fulfill(status=404, headers={"access-control-allow-origin": "*"}, json={})
        if "/search/repositories" in url:
            return self.reply(route, {"items": [{"id": f"top {i}", "stargazers_count": c} for i, c in enumerate(self.top)]}, "issues") if self.top else route.abort()
        if "/repos" in url:
            page = url.partition("&page=")[2]
            return self.reply(route, [{"id": f"{page} {i}", "stargazers_count": c} for i, c in enumerate(self.stars)], "core")
        if self.missing and url.endswith(self.missing):
            return route.fulfill(status=404, headers={"access-control-allow-origin": "*"}, json={})
        if urlparse(url).hostname == "api.github.com" and urlparse(url).path.startswith("/users/"):
            return self.reply(route, self.user, "core")
        return route.abort()

    def reply(self, route, body, bucket=None):
        headers = {"access-control-allow-origin": "*", "access-control-expose-headers": "*"}
        if bucket:
            headers |= {"x-ratelimit-remaining": str(self.left[bucket]), "x-ratelimit-reset": str(int(time.time()) + 50)}
            headers |= self.headers
        route.fulfill(status=self.status if bucket else 200, headers=headers, json=body)

    def github_calls(self):
        return [url for url in self.calls if urlparse(url).hostname == "api.github.com"]


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        while getattr(self.server, "hang", False):
            time.sleep(.1)
        super().do_GET()

    def log_message(self, *args):
        pass


class BrowserTestCase(unittest.TestCase):
    """Launches ONE Chromium + local static server per class, with lazy pre-warmed Pyodide page."""

    @classmethod
    def setUpClass(cls):
        if sync_playwright is None:
            if os.environ.get("CI"):
                raise RuntimeError("Playwright is missing")
            raise unittest.SkipTest("Playwright isn't installed")
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        for channel in (None, "chrome", "msedge"):
            try:
                cls.browser = pw.chromium.launch(channel=channel, args=CHROMIUM_ARGS)
                break
            except PlaywrightError:
                continue
        else:
            if os.environ.get("CI"):
                raise RuntimeError("no browser for Playwright")
            raise unittest.SkipTest("no browser for Playwright")
        cls.addClassCleanup(cls.browser.close)
        prebuilt = os.environ.get("WIKIEPEIDIA_TEST_SITE")
        if prebuilt and Path(prebuilt, "index.html").is_file():
            cls.site = prebuilt
        else:
            folder = tempfile.TemporaryDirectory()
            cls.addClassCleanup(folder.cleanup)
            cls.site = prepare_site(folder.name)
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(QuietHandler, directory=cls.site))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        cls.server = server
        cls.addClassCleanup(server.server_close)
        cls.addClassCleanup(server.shutdown)
        cls.url = f"http://127.0.0.1:{server.server_port}/"
        cls._active_github = FakeGitHub(cls.site)
        cls._shared_ctx = None
        cls._shared_page = None

    def setUp(self):
        self.github = FakeGitHub(self.site)
        type(self)._active_github = self.github

    @staticmethod
    def _close_context(ctx):
        try:
            ctx.unroute_all(behavior="ignoreErrors")
        except PlaywrightError:
            pass
        try:
            ctx.close()
        except PlaywrightError:
            pass

    def shared_page(self):
        """Lazily create and reuse one Pyodide-ready page per class (zero unused tab cost on non-Pyodide classes)."""
        cls = type(self)
        if cls._shared_page is None:
            ctx = cls.browser.new_context(locale="en-US", service_workers="block", reduced_motion="reduce")
            cls.addClassCleanup(cls._close_context, ctx)
            ctx.route(EXTERNAL_URL, lambda route: cls._active_github(route))
            page = ctx.new_page()
            page.errors = []
            page.on("pageerror", lambda err: page.errors.append(str(err)))
            page.goto(cls.url, wait_until="domcontentloaded")
            cls._shared_ctx = ctx
            cls._shared_page = page
        p = cls._shared_page
        p.errors.clear()
        p.evaluate("() => { localStorage.clear(); sessionStorage.clear(); }")
        return p

    def new_context(self, locale="en-US", offline_copy="block"):
        ctx = self.browser.new_context(locale=locale, service_workers=offline_copy, reduced_motion="reduce")
        self.addCleanup(self._close_context, ctx)
        ctx.route(EXTERNAL_URL, self.github)
        return ctx

    def open(self, query="", context=None):
        ctx = context or self.new_context("en-US")
        page = ctx.new_page()
        page.errors = []
        page.on("pageerror", lambda err: page.errors.append(str(err)))
        page.goto(self.url + query, wait_until="domcontentloaded")
        return page

    def look_up(self, name, page):
        page.get_by_label("GitHub username").fill(name)
        page.get_by_role("button", name="Show my rank").click()

    def paste(self, text, page):
        page.locator("#more-line").fill(text)
        btn = page.locator("#more-form button[type=submit]")
        if not btn.is_disabled():
            btn.click()
