Yea check

```md
# Brutally honest architectural audit

## 1. `metrics.yml` execution flow and its failure modes

**Flow:** cron `23 */3 * * *` (plus `workflow_dispatch` and `push` on script paths) → `schedule_gate.py` decides if the run proceeds → `repository_stats.py` (GraphQL paginated repo inventory) → `profile_activity.py` (rank math + streak + WakaTime cards) → pinned `lowlighter/metrics` Docker render with `extras_js` field rewriting → copy 3 SVGs → force-push to `metrics-output` via `ghaction-github-pages`. [1](#0-0) 

**Single points of failure, ranked:**

- **`repository_stats.py` is a hard dependency with zero fault tolerance.** `compute_stats` blindly indexes `page["data"]["user"]["repositories"]["nodes"]` — if GraphQL returns `user: null` or a partial page, the step crashes, and since `extras_js` interpolates `${{ steps.repositories.outputs.stats }}`, a missing output also breaks the metrics render downstream. One flaky API response kills the entire pipeline. [2](#0-1) 
- **`gh()` retries are error-blind.** Every `gh api` call retries 3× with a flat 10s sleep on *any* `CalledProcessError` — including 401/403 auth and rate-limit failures that will never succeed on retry. A secondary rate limit means 3 burned requests + 20s dead time, then job death. There's no `Retry-After` handling anywhere. [3](#0-2) 
- **`daily_history` is the rate-limit trap.** It fires one GraphQL `contributionsCollection` query *per year of account age* — an account joined in 2018 costs ~9 queries per run, each wrapped in the same blind 3× retry. One bad year = total render failure; there's no partial-history fallback even though `render_rank_streak` explicitly supports `history=None` ("Didn't load. Try again") — that path is dead code in CI because exceptions propagate first. [4](#0-3) 
- **`commit_count` uses the Search API** (`search/commits`), which has a separate, much tighter rate limit (30 req/min authenticated) and is documented in-code as flaky ("times out now and then and undercounts"). The mitigation — accept the best incomplete count — means the published rank can silently be computed on an undercounted commit total. [5](#0-4) 
- **WakaTime is the best-behaved integration** — `waka_optional` degrades per-endpoint with warnings — but `render_wakatime` calls `pa.wakatime_archive.remember(...)` unconditionally; if the `try: import wakatime_archive` guard at module load ever caught an ImportError in CI, this line becomes an `AttributeError` crash. The guard exists for Pyodide, but nothing re-checks it in `main()`. [6](#0-5) [7](#0-6) 
- **Silent failure modes:** every Neon archive failure is a `::warning` and a no-op — a typo'd `DATABASE_URL` or Neon outage means the WakaTime "archive" silently stops archiving and nobody notices until the card looks stale. Same for `spend_vnd`, which hits two external currency APIs mid-render and prints "Unavailable" into the SVG on failure. [8](#0-7) [9](#0-8) 
- **`schedule_gate` fails open** — a failed `git fetch` returns `None` → `should_run=True`, so a broken gate silently converts every backup schedule run into a full run. Reasonable choice, but it means the gate can never *report* that it's broken. [10](#0-9) 
- **The `extras_js` field rewriting is regex-on-rendered-text surgery** — it pattern-matches English strings like `"Prefers .+ license"` inside the metrics SVG and swaps contents. Any upstream wording change in lowlighter/metrics silently stops the replacements (no error, just stale labels). [11](#0-10) 
- **Concurrency group has no `cancel-in-progress`** — queued runs pile up rather than supersede, so a backlog of 3-hourly crons can publish out of order. [12](#0-11) 

The one genuinely good call: `plugins_errors_fatal: 'yes'` + pinned sha256 image means a broken render never gets published — the previous card stays up. [13](#0-12) 

## 2. Latest commits vs. the indexed codebase

The index is already stale: `AGENTS.md` in the index still documents "Codex is the default reviewer," but HEAD commit `20c97ac7` rewrote it to make Devin Review the default and ban Codex/CodeRabbit summons. [14](#0-13) 

What actually changed most recently (Dec 20–21): almost everything is the **pet leaderboard** — `c62ef406`/`ffd1b32c` added a Neon-backed "Latest 1,000 + Top 1,000 Highest XP" leaderboard (~900 lines touched), `0286b907` patched four Devin Review findings in it (0-XP visits, fallback-snack exclusion, disjoint legacy migration), plus a site redesign and a docs-only reviewer-policy commit.

Sketchiness assessment:

- **The feature itself is over-engineered chaos, but self-aware chaos.** Ordering leaderboard XP with `ORDER BY length(xp) DESC, xp DESC` in Postgres because XP values have 15,000+ digits and would break B-tree indexes — that's a real fix for a problem that only exists because someone built a Femtillion-scale XP economy into a README pet. [15](#0-14) 
- **The `bind_exports`/`ContextVar` proxy pattern** in `rank_card.py`/`wakatime_card.py` — modules re-binding their functions into the parent's namespace through a context-local proxy so Pyodide mocks stay isolated — is clever, works, and is absolutely the kind of thing the next contributor will stare at for an hour. [16](#0-15) 
- **The Devin-fix commit is legit**, not a quick-fix: it threads `allow_zero` through `_clean_xp`, filters fallback snacks at the SQL layer *and* the Python layer *and* the JS fallback, and ships regression tests. [17](#0-16) 
- **The actual sketchy commits are the merges**: `ffd1b32c` ("मएरेरी दे ल पुल रेकासेस्ट्स दु नूबरीस #56"), `51b2c215` (Korean profanity as a commit message), `21292852` ("FIX SHITS"), `74a4334b` ("FUCKOFF BUGS"), `7a6db871` ("Dêp wiki Shits."). These are merge/joke commits landing directly on `main` between real work — the history is a landfill with engineering buried inside it.

## 3. The roast: ~400 commits, 15 contributors, one README

The commit volume is **humans in name, bots in practice**. Of the last ~100 commits, the overwhelming majority are authored by `wikiepeidia` — but the commit messages and trailers tell the truth: they're AI-agent-generated rapid-fire commits ("Co-authored-by: GOOGLE GEMINI AI (Ledger-Forging Gemini 4 Neon)", "devin-ai-integration[bot]"), landing in bursts of 5–15 commits per day, each one a micro-iteration on the pet economy or the leaderboard. `chuchoagaran` contributes almost exclusively gibberish-multilingual merge commits. Actual bot-authored commits (`github-agentic-autofix[bot]`) are rare — the bots prefer to work *through* the owner's account.

So the honest breakdown: this is one person's profile README being continuously rewritten by a rotating cast of AI agents (Gemini authors, Devin reviews, Codex used to review until it got fired in the latest commit), with a second human whose role is merging PRs with messages like "개자식아, 멍청아" and "我愛你!!我愛你！！". The 15 "contributors" are mostly AI co-author trailers and merge artifacts, not 15 engineers. Nearly 400 commits isn't a project — it's a Tamagotchi with a CI pipeline, a Postgres database, a five-language localized leaderboard, and an infinite-number naming engine ported from a Roblox idle game. The architecture is genuinely more hardened than most production services (pinned digests, fatal plugin errors, archive fallbacks, WCAG-tested SVGs) — all in service of a profile page. That's the roast: production-grade paranoia, toy-grade stakes.

### Citations

**File:** .github/workflows/metrics.yml (L3-28)
```yaml
on:
  schedule:
    # Every 3 hours at an off-peak minute to reduce GitHub Actions cron drops.
    - cron: '23 */3 * * *'
  workflow_dispatch:
  push:
    branches: [main]
    paths: [.github/workflows/metrics.yml, .github/scripts/profile_activity.py, .github/scripts/rank_card.py,
            .github/scripts/streak-copy.json, .github/scripts/wakatime_card.py, .github/scripts/wakatime_archive.py,
            .github/scripts/repository_stats.py, .github/scripts/infinite_number.py]

concurrency:
  group: profile-metrics

jobs:
  render:
    runs-on: ubuntu-latest
    timeout-minutes: 30
    permissions:
      contents: write
    steps:
      - uses: actions/checkout@v7

      - name: Skip backup schedule if metrics-output is still fresh
        id: gate
        run: python3 .github/scripts/schedule_gate.py metrics-output 7200
```

**File:** .github/workflows/metrics.yml (L62-65)

```yaml
          # Without this a failed plugin (e.g. a GitHub 504) is drawn into the card and published.
          # Fatal errors retry the render (3 attempts); if all fail, the previous card stays up.
          plugins_errors_fatal: 'yes'
          retries_delay: '60'
```

**File:** .github/workflows/metrics.yml (L84-100)

```yaml
          extras_js: |
            const stats = ${{ steps.repositories.outputs.stats }}
            for (const field of document.querySelectorAll("div.field")) {
              const text = field.textContent.trim()
              let replacement
              if (/^Joined GitHub\b/i.test(text))
                replacement = "Joined GitHub on ${{ steps.activity.outputs.joined_date }}"
              if (/^Contributed to\s+[\d,]+\s+repositor(?:y|ies)$/i.test(text))
                replacement = "Contributed to ${{ steps.activity.outputs.repo_count }} public repositories"
              if (/^Prefers .+ license$|^No license preference$/i.test(text))
                replacement = stats.license ? `Top license: ${stats.license}` : "No recognized license"
              if (/^[\d,.]+ releases?$/i.test(text))
                replacement = `${stats.releases} Release${stats.releases === 1 ? "" : "s"}`
              if (/^[\d,.]+ packages?$/i.test(text))
                replacement = `${stats.deployments} Deployment${stats.deployments === 1 ? "" : "s"}`
              if (replacement) field.replaceChildren(field.querySelector("svg"), document.createTextNode(" " + replacement))
            }
```

**File:** .github/scripts/repository_stats.py (L10-18)

```python
def compute_stats(pages):
    repos = [repo for page in pages for repo in page["data"]["user"]["repositories"]["nodes"]]
    licenses = Counter((repo["licenseInfo"] or {}).get("spdxId") for repo in repos)
    for unknown in (None, "", "Other", "NOASSERTION", "NONE"):
        licenses.pop(unknown, None)
    favorite = min(licenses, key=lambda name: (-licenses[name], name)) if licenses else None
    return {"releases": sum(repo["releases"]["totalCount"] for repo in repos),
            "deployments": sum(repo["deployments"]["totalCount"] for repo in repos),
            "license": favorite}
```

**File:** .github/scripts/profile_activity.py (L166-177)

```python
def commit_count(owner, attempts=3):
    """Commit search times out now and then and undercounts; retry, then settle for the best partial count."""
    best = 0
    for attempt in range(attempts):
        result = gh(f"search/commits?q=author:{owner}&per_page=1")
        if not result.get("incomplete_results"):
            return result["total_count"]
        best = max(best, result["total_count"])
        if attempt + 1 < attempts:
            time.sleep(5)
    print(f"::warning::GitHub commit search stayed incomplete; rank uses at least {best:,} commits.")
    return best
```

**File:** .github/scripts/profile_activity.py (L180-189)

```python
def gh(*args, attempts=3):
    """Run `gh api`; GitHub's API times out now and then (HTTP 502/504), so retry before failing the render."""
    for attempt in range(attempts):
        try:
            return json.loads(subprocess.check_output(["gh", "api", *args]))
        except subprocess.CalledProcessError:
            if attempt + 1 == attempts:
                raise
            print(f"::warning::gh api failed (attempt {attempt + 1}/{attempts}); retrying.")
            time.sleep(10)
```

**File:** .github/scripts/profile_activity.py (L333-349)

```python
    for year in range(joined.year, today.year + 1):
        start = max(joined, date(year, 1, 1))
        end = min(today, date(year, 12, 31))
        user = graphql_user(owner, query, f"from={start}T00:00:00Z", f"to={end}T23:59:59Z")
        collection = user["contributionsCollection"]
        groups = [collection[key] for key in ("commits", "issues", "prs", "reviews")]
        capped |= any(len(group) == 100 for group in groups) or collection["created"]["pageInfo"]["hasNextPage"]
        for group in [*groups, collection["created"]["nodes"]]:
            repositories.update((item["repository"]["id"], item["repository"]["name"]) for item in group
                                if item["repository"] and item["repository"]["visibility"] == "PUBLIC")
        for week in collection["contributionCalendar"]["weeks"]:
            for day in week["contributionDays"]:
                when = date.fromisoformat(day["date"])
                if start <= when <= end:
                    history[when] = day["contributionCount"]
    public_names = {name.casefold() for name in repositories.values()}
    return history, f"{len(repositories)}{'+' if capped else ''}", public_names
```

**File:** .github/scripts/profile_activity.py (L364-373)

```python
try:
    import wakatime_archive  # noqa: E402
    import wakatime_card as _wakatime_card  # noqa: E402
    _wakatime_card.bind_exports(globals(), (
        "archive_history", "cached_tokens", "duration", "public_projects",
        "render_wakatime", "spend_vnd", "summary_stats", "waka_bars", "waka_breakdown",
        "waka_data", "waka_optional", "waka_today_gauge",
    ))
except ImportError:  # browser preview (Pyodide) doesn't ship WakaTime or Neon archive code
    wakatime_archive = None
```

**File:** .github/scripts/wakatime_card.py (L169-171)

```python
        # Archive everything in Neon (when DATABASE_URL is set); a half-calculated all-time falls back to the last good one.
        lifetime, stats = pa.wakatime_archive.remember(lifetime, stats, days, observed)
        archive_history(token, today)
```

**File:** .github/scripts/wakatime_card.py (L233-251)

```python
    for base in ("https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest",
                 "https://latest.currency-api.pages.dev"):
        try:
            with pa.urlopen(f"{base}/v1/currencies/usd.min.json", timeout=8) as response:
                rate = json.load(response)["usd"]["vnd"]
            if rate > 0:
                with localcontext() as ctx:
                    usd_dec = (usd if isinstance(usd, Decimal)
                               else (Decimal(usd) if isinstance(usd, int) else Decimal(str(usd))))
                    exp_need = abs(usd_dec.adjusted()) + 100
                    if exp_need > ctx.Emax:
                        ctx.Emax = exp_need
                        ctx.Emin = -exp_need
                    vnd = usd_dec * Decimal(str(rate))
                return f"{pa.compact_number(vnd, threshold=1_000_000_000_000)} VND"
        except (URLError, TimeoutError, KeyError, ValueError, TypeError, InvalidOperation, ArithmeticError):
            continue
    print("::warning::USD/VND rate unavailable.")
    return "Unavailable"
```

**File:** .github/scripts/wakatime_archive.py (L48-59)

```python
    try:
        with urlopen(request, timeout=30) as response:
            return [result.get("rows") or [] for result in json.load(response)["results"]]
    except HTTPError as error:
        try:
            detail = json.load(error).get("message", "")[:200]
        except (ValueError, AttributeError):
            detail = ""
        print(f"::warning::WakaTime archive unavailable (HTTP {error.code}) {detail}".rstrip())
    except (URLError, TimeoutError, ValueError, KeyError, TypeError) as error:
        print(f"::warning::WakaTime archive unavailable ({type(error).__name__}).")
    return None
```

**File:** .github/scripts/schedule_gate.py (L43-45)

```python
    last_ts = last_branch_commit_ts(branch, run_fn=run_fn)
    if last_ts is None:
        return True
```

**File:** AGENTS.md (L35-41)

```markdown
AI bots review the PRs here, but both have usage limits that all PRs share, and PR #22 alone used 12 Codex requests. Treat every review as something you pay for: **one bot, one review per PR, two at most**. Codex is the default. CodeRabbit is for large or risky changes (security, money, data loss), for when the user asks, or as the stand-in when Codex is out of quota and the change needs a second look.

| Reviewer | How to summon it | Co-author email |
|---|---|---|
| ChatGPT Codex (`chatgpt-codex-connector[bot]`, installed) | Reviews automatically on open, which is usually the only review a PR needs; `@codex review` asks for another | `199175422+chatgpt-codex-connector[bot]@users.noreply.github.com` |
| CodeRabbit (`coderabbitai[bot]`) | Only when the rules below say so: comment `@coderabbitai review` on a line by itself | `136622811+coderabbitai[bot]@users.noreply.github.com` |

```

**File:** .github/scripts/pet_archive.py (L95-115)

```python
        ("""SELECT issue_number, login, action, xp, treat, rank, visited_at
            FROM pet_visits
            WHERE xp ~ '^(0|[1-9][0-9]*)$'
            ORDER BY visited_at DESC, issue_number DESC
            LIMIT $1::integer""", [str(cap)]),
    ])
    if results is None:
        return None
    return _rows_to_visits(results[-1], min_xp=0)


def load_top_visits(limit=1000):
    """Return up to `limit` highest-XP eligible archived visits from Neon (exact decimal ordering), or None if unavailable."""
    cap = max(1, int(limit))
    results = wakatime_archive.query([
        *((sql, []) for sql in SCHEMA),
        ("""SELECT issue_number, login, action, xp, treat, rank, visited_at
            FROM pet_visits
            WHERE xp ~ '^[1-9][0-9]*$'
              AND NOT (action = 'code' AND treat <> '' AND treat <> '🍝')
            ORDER BY length(xp) DESC, xp DESC, visited_at ASC, issue_number ASC
```

**File:** .github/scripts/rank_card.py (L22-52)

```python
_CURRENT = ContextVar("_rank_card_pa", default=None)


def _pa():
    ns = _CURRENT.get()
    if ns is not None:
        return ns
    mod = sys.modules.get("profile_activity")
    if mod is not None:
        return mod
    import profile_activity
    return profile_activity


def _bind_fn(fn, proxy):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        token = _CURRENT.set(proxy)
        try:
            return fn(*args, **kwargs)
        finally:
            _CURRENT.reset(token)
    return wrapped


def bind_exports(namespace, names):
    proxy = _Proxy(namespace)
    g = globals()
    for name in names:
        val = g[name]
        namespace[name] = _bind_fn(val, proxy) if callable(val) else val
```

**File:** .github/scripts/pet.py (L560-576)

```python
    # Smooth migration for a live pet saved before decay tracking existed: start healthy today.
    has_activity = any(state.get("seen") or ()) or state["last_fed"] is not None or state["plays"] or state["feeds"]
    if has_activity and _clean_day(state.get("active_day")) is None and not _clean_decay(state.get("decay")):
        state["active_day"] = utc_day(now)
    owner = os.environ.get("GITHUB_REPOSITORY_OWNER", "wikiepeidia")
    lines_cache, lines_grew = None, False
    lines_reader = lines if lines is not None else (fetch_code_lines if stats is fetch_stats else None)
    if lines_reader is not None:
        cache_blob = subprocess.run(["git", "show", f"{OUTPUT_REF}:{LINES_CACHE_PATH.as_posix()}"], capture_output=True)
        prev_cache = None
        if cache_blob.returncode == 0:
            try:
                prev_cache = json.loads(cache_blob.stdout)
            except ValueError:
                prev_cache = None
        scanned = lines_reader(owner, prev_cache)
        if scanned is not None:
```

```
