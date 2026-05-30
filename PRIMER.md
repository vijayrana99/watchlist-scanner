# PRIMER.md — NEPSE Intelligence Platform

> **Purpose:** A living document read by AI agents to understand the project's mission, workflows, and current state.
> **Update rule:** After every execution / feature change / fix, update relevant sections below. Keep the "Bottlenecks" section accurate.

---

## 1. Mission

Automate stock market analysis for the **Nepal Stock Exchange (NEPSE)** by:

1. **Scraping** broker flow data from [nepsealpha.com](https://nepsealpha.com) (the SastoShare API) — which brokers are accumulating or distributing which stocks, across multiple timeframes.
2. **Scoring** every stock using a pre-filter pipeline based on accumulation/distribution signals, volume, market position, and historical trends.
3. **Enriching** top candidates with per-symbol deep data: broker holdings, dealer cumulative (net position changes), fundamentals (EPS/PE/BV/ROE), financial statements, promoter lock periods, price performance. (Dividend history removed — short-term focus.)
4. **Ranking** via an **AI analyst** (OpenRouter / OpenAI-compatible) that receives a structured JSON payload and returns a ranked watchlist, sell list, and excluded caution stocks with reasoning, risk flags, and fully populated per-symbol sections.
5. **Outputting** terminal reports (rich), JSON, and self-contained HTML files.

**Core principle:** Never fabricate data. If unavailable, use `null`. The AI receives honest notes about pipeline gaps.

---

## 2. Project Structure

```
watchlist-scanner/
├── run_analysis.py          # Main entry point — orchestrates the full pipeline (1176 lines)
├── config.py                # All env vars, URLs, API endpoints, date ranges, thresholds
├── login.py                 # Playwright browser auth with Cloudflare Turnstile bypass
├── fetcher.py               # All 14 nepsealpha API calls, retry logic, human delay simulation
├── scorer.py                # Pre-filter scoring engine (buy/sell/caution classification)
├── prompt_builder.py        # Builds system prompt + user message for the AI
├── system_prompt.py           # The AI system prompt (role, ranking rules, output schema)
├── ai_client.py             # OpenRouter API client with JSON extraction and retry
├── output.py                # Terminal (rich) + JSON + HTML output generation
├── output_manager.py        # Per-call JSON persistence under output/YYYY-MM-DD/ (v1.1)
├── compiler.py              # Aggregates per-call files into compiled.json for AI (v1.1)
├── history.py               # Historical comparison across past 5 sessions
├── session_store.py         # Session persistence (save/load/cleanup)
├── logger.py                # Structured logging (console + nepse.log)
├── test_ai.py               # Standalone AI test harness (reads saved payload, renders HTML)
├── test_api.py              # Quick OpenRouter connectivity test
├── test_api_direct.py       # Direct AsyncOpenAI test
├── diagnose_endpoints.py    # Endpoint diagnostic tool (partially broken)
├── data/
│   └── broker_registry.json # Maps 89 broker IDs to firm names
├── docs/
│   ├── agents.md            # AI agent build guide (implementation instructions)
│   ├── distribution.md      # Curl examples for top-accumulation endpoint
│   ├── broker-picks.md      # Curl examples for broker-picks endpoint
│   ├── broker-holding.md    # Curl examples for broker holdings endpoint
│   ├── broker-holding-changes.md  # Curl examples for dealer cumulative
│   ├── market-summary.md    # Curl examples for gainer/loser/price/home-summary
│   ├── dividend-history.md  # Curl examples for dividend history
│   ├── locking-period.md    # Curl examples for promoter lock
│   ├── stock-overview.md    # Curl examples for price summary, signals, performance
│   └── stock-financials.md  # Curl examples for financial statements
├── sessions/                # Session snapshots (session_latest.json symlink)
├── output/                  # Generated reports + per-call JSON under YYYY-MM-DD/
├── PRIMER.md                # This file
└── .env                     # Secrets and config (not committed)
```

---

## 3. CLI Usage (v1.1)

```bash
python run_analysis.py                                      # run everything
python run_analysis.py --steps top-accumulation            # single step
python run_analysis.py --steps top-accumulation broker-picks looser-gainer
python run_analysis.py --steps price-summary --symbols NICA NABIL
python run_analysis.py --steps ai                          # re-run AI on today's data
python run_analysis.py --steps ai --date 2026-05-07        # re-run AI on past data
python run_analysis.py --steps ai --from-compiled           # fast AI-only from cached compiled.json
python run_analysis.py --force                             # ignore cached files, re-fetch all
```

### Step names
| Category | Names |
|----------|-------|
| Global | `top-accumulation`, `broker-picks`, `looser-gainer`, `nepse-index`, `home-summary`, `promoter-lock`, `sector-growth` |
| Per-stock | `broker-holdings`, `dealer`, `fundamentals`, `price-summary`, `price-performance`, `stock-financials`, `financials-menu` |
| Other | `compile`, `ai` |

---

## 4. Current Workflow (v3 Pipeline)

### 3.1 Startup
1. Load `.env` → validate required vars (`NEPSE_EMAIL`, `NEPSE_PASSWORD`, `SASTOSHARE_FSK`, `OPENROUTER_API_KEY`).
2. Clean up sessions older than `SESSION_RETENTION_DAYS` (default 90).
3. Load broker registry from `data/broker_registry.json`.

### 3.2 Authentication
4. Open Playwright browser (Chromium, headless by default).
5. Always perform fresh login (session restore disabled — ensures FSK key reflects current date).
   - Navigate to `nepsealpha.com/login`
   - Handle Cloudflare Turnstile checkbox (4 fallback iframe selectors)
   - Fill email + password, submit
   - Verify login succeeded (wait for redirect away from `/login`)
6. Validate SastoShare API session by hitting `/sastoshare/floorsheet/top-accumulation` in browser context.

### 3.3 Global Data Fetching (all symbols, once per run)
7. **NEPSE index** — 1 call: `/sastoshare/home-summary/prices?symbol=NEPSE`
8. **Home summary** — 1 call: `/sastoshare/home-summary/weekly-monthly-gain` (contains weekly/monthly gainers/losers + turnover daily/weekly/monthly)
9. **Accumulation** — 3 calls: `/sastoshare/floorsheet/top-accumulation?type=top-broker-top-purchase` for `today`, `1_week`, `2_week`
10. **Distribution** — 3 calls: same endpoint, `type=top-broker-top-sales` for same 3 ranges
11. **Broker picks** — 50 calls: 10 brokers × 5 ranges (`today`, `week`, `month`, `3_month`, `1_year`)
12. **Top gainers** — 1 call: `/sastoshare/home-summary/looser-gainer?type=gainer`
13. **Top losers** — 1 call: `/sastoshare/home-summary/looser-gainer?type=looser`
14. **Top volume** — reuses home_summary data (no separate call)

**Subtotal: 60 global API calls.**

### 3.4 Pre-filter Scoring
15. Invert accumulation data from broker→stocks to stock→brokers.
16. Score all stocks on buy signals (accumulation, volume, gainers, multi-broker, history, net buying) and penalties (distribution, upper circuits, supply events).
17. Score all stocks on sell signals (mirror logic).
18. Select top-N buy candidates and top-N sell candidates.
19. Detect **caution symbols** — stocks that appear in BOTH buy and sell top-N lists (conflicted).
20. Load past 5 sessions from `sessions/`, compute historical trends (Strengthening/Stable/New/Weakening).
21. Detect **broker flips** — brokers that switched from buyer to seller (or vice versa) between sessions.
22. Re-score with historical data, produce final candidate lists.

### 3.5 Per-Symbol Deep Data
23. **Broker holdings** — for top `BROKER_HOLDINGS_MAX_SYMBOLS` (20) stocks by turnover. Selection chain: `raw_data["top_volume"]` (already sorted by `turn_over_sum` descending from home_summary.today) → first 20 unique symbols → `holding_symbols`. (Previously used scorer buy_candidates — commented out in favor of turnover-based priority.) Then navigates to broker-holding page, fetches `/sastoshare/swing-traders/floor-sheet` for 5 ranges per symbol (up to 100 calls). Full API response saved to raw JSON; compact aggregation computed from all trades.
24. ~~**Dividend history** — 1 call: `/sastoshare/dividend-book/book-trend`, filtered client-side to watchlist symbols.~~ (Removed — short-term focus.)
25. **Promoter lock** — 1 call: `/sastoshare/ajax/promoter_lock`, filtered to end dates >6 months from now.
26. **Broker holding changes** — 1 call per top-turnover stock: `/sastoshare/dealers/filter/cumulative?symbol=XXX`. Compacted per symbol as `{buy: [[broker, net_shares]], sell: [...]}` for 4 periods (one_day, one_week, one_month, six_month).
27. **Stock fundamentals** — per candidate: navigate to tearsheet page → wait for load → extract sector, EPS, PE, BV, ROE, market cap from `/ajax/signals/{symbol}` HTML
28. **Price summary** — per candidate: `/sastoshare/tearsheet/filter/price-summary?symbol=XXX`
29. **Price performance** — per candidate: `/sastoshare/tearsheet/filter/price-performance?symbol=XXX`
30. **Financial statements** — per candidate: `/sastoshare/tearsheet/filter/financials?symbol=XXX`

**Subtotal: up to 100 broker holding calls + 5 calls per top-turnover stock.**

### 3.6 AI Analysis
31. Build structured payload (`prompt_builder.py`):
   - System prompt: loaded from `system_prompt.py` (~3 KB)
   - User message: top 20 turnover `stocks[]` with full per-stock data (price, fundamentals, 52-week high/low, broker holding changes, price performance, promoter lock, financial statements) + market context + home_summary
32. Call OpenRouter — single call, AI ranks 1-20 by buy opportunity.
34. Parse JSON response → extract `watchlist[]`, `sell_list[]`, `excluded_caution_stocks[]`.
35. Fallback: if AI fails, use scored list from step 22.

### 3.7 Output
36. Print watchlist to terminal via `rich` (tables, panels).
37. Save full session to `sessions/session_{timestamp}.json` + update `session_latest.json` symlink.
38. Write `output/watchlist_{date}.json` + `output/watchlist_{date}.html` (self-contained).
39. Close browser, log summary with API call statistics.

---

## 5. API Endpoints Summary

| # | Endpoint (nepsealpha.com) | Calls per run | Global / Per-symbol |
|---|---------------------------|:---:|---|
| 1 | `/sastoshare/floorsheet/top-accumulation` | 6 | Global (3 accum + 3 distrib, 3 ranges each) |
| 2 | `/sastoshare/ajax/floorsheet/broker-picks` | 50 | Global (10 brokers × 5 ranges) |
| 3 | `/sastoshare/swing-traders/floor-sheet` | 0–50 | Per-symbol (5 ranges × up to 10 symbols) |
| 4 | `/sastoshare/home-summary/looser-gainer` | 2 | Global (gainer + looser) |
| 5 | `/sastoshare/home-summary/prices` | 1 | Global (NEPSE index) |
| 6 | `/sastoshare/home-summary/weekly-monthly-gain` | 1 | Global (home summary) |
| 7 | ~~`/sastoshare/dividend-book/book-trend`~~ (removed) | — | — |
| 8 | `/sastoshare/ajax/promoter_lock` | 1 | Global (filtered client-side) |
| 9 | `/sastoshare/dealers/filter/cumulative` | 1 per symbol | Per-symbol |
| 10 | `/ajax/signals/{symbol}` | 1 per symbol | Per-symbol |
| 11 | `/sastoshare/tearsheet/filter/financials` | 1 per symbol | Per-symbol |
| 12 | `/sastoshare/tearsheet/filter/price-summary` | 1 per symbol | Per-symbol |
| 13 | `/sastoshare/tearsheet/filter/price-performance` | 1 per symbol | Per-symbol |
| 14 | `/ajax/financials-menu/{symbol}` | 0 | Defined but unused |
| 15 | OpenRouter AI | 1 | Global |

---

## 6. Current Bottlenecks & Known Issues

### 5.1 Resolved: No Concurrency (fixed in v1.1)
Tier-based concurrency was added using `asyncio.gather` with a semaphore cap of 3. Global APIs (Tier 1) and broker picks (Tier 2) are gathered simultaneously. Per-symbol APIs (Tier 3) run concurrently per symbol. All calls serialize through Playwright's single-page queue (`_BROWSER_PAGE.evaluate`); the semaphore prevents overload but does not enable true parallelism since Cloudflare WAF rejects non-browser requests.

### 5.2 Resolved: API Call Latency (reduced in v1.1)
Concurrent `asyncio.gather` calls bypass sequential human-delay for bulk fetches. The semaphore cap of 3 prevents overload while allowing gathered concurrency. All calls go through browser-page transport (not httpx) since nepsealpha.com's Cloudflare WAF rejects non-browser requests. Per-symbol browser-path calls (fundamentals, broker holdings navigation) remain sequential with human delays for session safety.

### 5.3 Managed: Per-Symbol Browser Navigation Overhead
Browser-path calls (fundamentals scrape, broker holdings page navigation) remain sequential with human delays. Only `asyncio.gather`-compatible calls (all API fetches via `_BROWSER_PAGE.evaluate`) are gathered concurrently.

### 5.4 Unresolved: Stubbed / Unimplemented Functions
| Function | Status |
|----------|--------|
| `fetch_market_summary()` | Raises `NotImplementedError` (endpoint `None` in config) |
| `fetch_52w_high_low()` | Raises `NotImplementedError` |
| `fetch_financials()` | Raises `NotImplementedError` (workaround: `fetch_stock_fundamentals` uses HTML) |
| `fetch_upcoming_events()` | Raises `NotImplementedError` (endpoint `None` in config) |

### 5.5 Managed: Server 500 on Heavy Query Ranges
**Problem:** The `/sastoshare/floorsheet/top-accumulation` endpoint consistently returns HTTP 500 for `range=2_week`, and `/sastoshare/swing-traders/floor-sheet` returns HTTP 500 for `selectedDateType=1_year` on some stocks. These are server-side timeouts on computationally expensive queries, not rate-limiting or scraper detection.

**Mitigation:** `_get()` now returns `None` immediately on HTTP 500 (no retries). The `1_year` broker holdings range uses `last=2000` instead of `last=10000` to reduce server load. Missing data degrades gracefully — `top_accumulation__2_week` compiles with a warning, `1_year` broker holdings fallback to empty arrays.

### 5.6 Managed: Tearsheet Inertia No Longer Supported
**Problem:** NepseAlpha removed Inertia AJAX support on the `/sastoshare/tearsheet/{symbol}` endpoint. Any request with `X-Inertia: true` returns HTTP 409.

**Fix:** `fetch_tearsheet_inertia()` now extracts financial data from the already-loaded tearsheet page DOM text (via `document.body.innerText`) using regex patterns, instead of making a second Inertia AJAX request. No HTTP request needed since the page is already navigated to by `run_analysis.py`.

**Impact:** Extracts EPS, PE, Book Value, ROE, PB, QoQ/YoY Growth, Fiscal Year, Market Cap, Sector, LTP, Promoter/Public Holdings, Listed Date. Lost: `similar_stocks` and `net_profit` (not in page text).

### 5.7 Resolved: HTTP 422 on Broker Holdings (fixed 2026-05-25)
**Problem:** The `/sastoshare/swing-traders/floor-sheet` endpoint returns HTTP 422 in two scenarios:
1. **Per-symbol range issue**: `selectedDateType=1_year` returns 422 for less-liquid stocks (server can't compute that range).
2. **Missing FSK token (root cause)**: `_get_with_browser_page()` was stripping the `fsk` query param, but the API requires it even with browser cookies. Without FSK, the endpoint returns 422 for ALL symbols. Verified by comparing with a working browser curl that includes `fsk=jariNYIV`.

**Fix (2026-05-25):** `_get_with_browser_page()` no longer strips FSK. `config.FSK` is updated with the real token from browser cookies after login, so all requests include valid FSK.

**Mitigation (still in place):** `fetch_broker_holdings()` raises `RuntimeError` on 422. The `run_analysis.py` loop stops after 2 consecutive 422 symbols (prevents wasted requests if the API is globally down).

### 5.4 Resolved: Dead Scoring Rules Revived (fixed May 2026)
**Previously:** `supply_events_by_symbol` was always `{}` — the supply event penalties (−3 buy within 15 days, +4 sell within 30 days) never fired. `upper_circuits` was always `set()` — the upper circuit penalty (−2 buy) never fired. `top_volume_symbols` included ALL ~270 stocks from turnover_daily, diluting a signal designed to flag unusual activity.

**Fixed:**
- `supply_events_by_symbol` now populated from `dividend_history_compact.json` (calc_date field) and `promoter_lock_compact.json` (end_of_lock_period field) in all 3 scoring paths
- `upper_circuits` now populated from `gainer_loser_compact.json` — stocks at ≥9.9% daily gain are flagged (same-day detection only; 3-day lookback deferred)
- `top_volume_symbols` now limited to top 30 by `turn_over_sum` (configurable via `TOP_VOLUME_N`)
- Signal reversal detection added: −4 if stock was accumulating in 2-week window but now being distributed today
- Trend confirmation bonus added: +3 if stock accumulated in all 3 timeframes
- Multi-broker bonuses now weighted by broker tier (see Section 9)

### 5.5 Resolved: Broker Holdings Trimming (fixed May 2026)
**Previously:** To prevent browser/page freezing on large datasets, broker holdings responses for `week`/`month`/`year` ranges were trimmed to first 5 + last 5 entries (fetcher.py:489–506). This lost middle data and caused compact aggregation to compute incorrect totals (e.g., broker 50 showing 615 instead of 5,640 buys for ADBL week).

**Fixed:** Trimming removed from `fetcher.py` — full API response returned. `compile_broker_holdings()` accepts `data_by_range` parameter to aggregate from in-memory full data. Raw JSON files now save the complete API response. Compact file is always correct (verified: all 34 ADBL week brokers match the UI exactly).

### 5.6 Broker Picks — Today Period
The `today` period for broker picks often returns **empty arrays** (noted in system prompt as a "pipeline data issue"). The AI is instructed to handle this gracefully.

### 5.7 Resolved: Diagnose Endpoints Script (fixed 2026-05-27)
**Previously:** `diagnose_endpoints.py` called `login.login_with_browser()` which does not exist, referenced `config.PAGE_LOAD_TIMEOUT` which is not defined, and used `config.BASE_URL` instead of `config.BASE_API_URL`.

**Fixed:** Full rewrite using the same authentication pattern as `run_analysis.py`. Now tests 5 endpoints (NEPSE Index, Broker Picks, Broker Holding Changes, Broker Holdings, Stock Fundamentals) with proper page lifecycle. Added `--broker` and `--symbol` CLI args.

### 5.8 Resolved: Duplicate Variable Initialization (fixed 2026-05-27)
**Previously:** `run_analysis.py:669` built `buy_candidates` from `holding_symbols` which was still `[]`. The actual symbol population happened at lines 681-701, but `buy_candidates` was never re-built.

**Fixed:** Moved `buy_candidates` construction to AFTER `holding_symbols` population. Also fixed 8-space indentation to 4-space in the fundamentals merge block (`run_analysis.py:746`).

### 5.9 Login: No Positive Session Confirmation
`login.py:217–225` — After submitting login form, there is no explicit check that authentication succeeded. It assumes success if the login form is no longer visible. Could silently proceed with a broken session.

### 5.10 Resolved: Cloudflare Turnstile Bypass (fixed May 2026)
**Previously:** `login.py` tried 4 different iframe selectors to find and click Turnstile. This was inherently brittle — Cloudflare Turnstile detects automated Playwright browsers and blocks them, even with correct checkbox clicking.

**Fixed:** Integrated `playwright-stealth` library. `login.apply_stealth(page)` applies anti-detection evasion scripts (webdriver concealment, navigator property spoofing, Chrome runtime fixes) to every page. Cloudflare challenges now resolve automatically within seconds. Applied in both `login.py` (during auth) and `run_analysis.py` (after page creation).

### 5.11 Resolved: FSK Token Required for All Endpoints (updated 2026-05-25)
**Previously:** `fetcher.py:_get_with_browser_page()` stripped the `fsk` key from params before making browser-page requests, believing browser cookies were sufficient for authentication. This caused HTTP 422 on `/sastoshare/swing-traders/floor-sheet` (2026-05-25).

**Root cause (layer 1):** The floor-sheet endpoint requires the FSK token even with browser cookies and same-origin credentials. Without FSK, the API returns 422 (Unprocessable Entity). The working curl from the browser includes `fsk=RKA1V4Ru`.

**Root cause (layer 2):** The FSK token is NOT stored in cookies. It's generated dynamically by NepseAlpha's JavaScript and embedded in XHR calls. `_load_fsk_from_cookies()` was returning `""` because no `fsk` cookie exists. `config.FSK` remained the `.env` placeholder value, so browser-page requests were sending `fsk=your_fsk_key_here`.

**Fix (2026-05-25):**
1. `_get_with_browser_page()` no longer strips FSK from params.
2. `_extract_fsk_from_page()` added to `run_analysis.py` — extracts FSK from the page's JavaScript after login. Falls back to `_load_fsk_from_cookies()` if extraction fails.
3. `config.FSK` is updated with the real token before any API calls start.

### 5.12 Resolved: AI System Prompt Enrichment (fixed May 2026)
**Previously:** The AI received no broker identity context (all brokers treated equally), no defined confidence criteria (subjective High/Medium/Low), no broker flip data (computed but not sent), and no cross-signal verification rules (single-pass with no self-correction).

**Fixed:**
- **Broker flips** now passed to AI payload (`broker_flips[]`) with interpretation rules in system prompt §2.9
- **Broker significance tiers** added to system prompt §3.5 — weights and evaluation context for tier-1/2/3 brokers
- **Confidence rating criteria** added to system prompt §4.0 — objective High/Medium/Low rules
- **Cross-signal verification** added to system prompt §4 — 3 mandatory checks (dealer, broker picks, recency) per buy candidate
- **New risk flags**: `dealer_contra`, `no_pick_confirmation`, `broker_flip_bullish`, `broker_flip_bearish`
- **PE thresholds aligned**: scorer sell bonus at PE>40 (was PE>50), matching AI risk flag at PE>40
- **PRE_FILTER_TOP_N** increased from 30 to 50 to ensure AI sees enough legitimate candidates

### 5.13 Resolved: RuntimeError Message Misleading for HTTP 500 (fixed 2026-05-27)
**Previously:** `fetch_broker_holdings()` raised `RuntimeError("HTTP 422 — ...")` for both HTTP 422 and HTTP 500, since `_get()` returns `None` for both status codes. Log messages incorrectly reported 422 when the server returned 500.

**Fixed:** Error message changed to `"HTTP 422/500 — broker holdings API rejected request"`. The `run_analysis.py` tracking check `if "HTTP 422" in str(e)` still passes (substring match).

### 5.14 Resolved: Shared Retry Counter for Cloudflare and Fetch Failures (fixed 2026-05-27)
**Previously:** `_get_with_browser_page()` used a single `_cf_retries` counter for both Cloudflare detection and "Failed to fetch" recovery. Both paths shared a limit of 2 retries total. If Cloudflare consumed 1 retry and fetch failure consumed 1 retry, the next failure would raise immediately.

**Fixed:** Added separate `_fetch_retries` parameter for the "Failed to fetch" path. Each error type now gets its own independent retry budget of 2 attempts.

### 5.15 Resolved: Promoter Lock Filter Inconsistency (fixed 2026-05-27)
**Previously:** Raw promoter lock filter in `run_analysis.py` kept only locks expiring **more than 6 months in the future**, while `compile_promoter_lock()` used a **±90-day window**. Raw and compact files contained different data.

**Fixed:** Raw filter now matches compact: keeps locks within ±90 days of today (recently unlocked + upcoming expiries).

### 5.16 Resolved: Dead Functions and Misleading Docstrings (fixed 2026-05-27)
**Previously:** `_clear_browser_page()` and `_restore_browser_page()` were defined but never called. Docstrings claimed Tier-1/3 calls fire "via httpx" when they actually go through browser-page transport.

**Fixed:** Removed dead functions. Updated all docstrings to accurately describe browser-page transport.

### 5.17 Resolved: Typo in `shares_outstanding` Key (fixed 2026-05-27)
**Previously:** `output_manager.py` read `entry.get("shares_outstnading")` (missing 'd') in two places. If the API returns the correctly spelled key, the field would always be `None`.

**Fixed:** Changed both occurrences to `shares_outstanding`.

---

## 7. Environment

| Requirement | Value |
|-------------|-------|
| Python | >= 3.10 |
| Browser | Chromium (Playwright) |
| Dependencies | `playwright`, `python-dotenv`, `httpx`, `openai`, `rich`, `beautifulsoup4` |
| Install | `pip install -e .` (from `pyproject.toml`) |
| Playwright | `playwright install chromium` |

### Required `.env` Variables
```
NEPSE_EMAIL=user@example.com
NEPSE_PASSWORD=password
SASTOSHARE_FSK=initial_fsk_value
OPENAI_API_KEY=sk-or-...
HEADLESS=true
OPENAI_MODEL=minimax/minimax-m2.5:free
PRE_FILTER_TOP_N=50
WATCHLIST_SIZE=20
BROKER_HOLDINGS_MAX_SYMBOLS=20
CONCURRENCY_LIMIT=8
```

---

## 8. Data Flow Diagram

```
.env → config.py
         ↓
    login.py (Playwright browser → session.json)
         ↓
    Tier 1: fetch_all_global()  (httpx, concurrent, semaphore=8)
    Tier 2: fetch_all_broker_picks() (httpx, concurrent)
         ↓
    scorer.py (buy/sell/caution classification → candidate lists)
         ↓
    history.py (compare against past 5 sessions → trends + flips)
         ↓
    scorer.py re-run (with history → final candidates)
         ↓
    Tier 3: fetch_all_per_stock() (httpx, concurrent)
         ↓
    output_manager.py → output/YYYY-MM-DD/*.json (per-call persistence)
         ↓
    compiler.py → compiled.json (aggregate for AI)
         ↓
    prompt_builder.py (system prompt + user message JSON)
         ↓
    ai_client.py (OpenRouter → AI watchlist JSON)
         ↓
    output.py (terminal + JSON + HTML)
         ↓
    session_store.py (save to sessions/)
```

---

## 9. Scoring Weights (Pre-filter)

### Buy Signals (+)
| Rule | Points | Condition |
|------|:---:|---|
| Accumulation today | +5 | Stock appears in today's accumulation |
| Multi-broker today (weighted) | +3×(weighted_count−1) | Beyond first buying broker, weighted by broker tier |
| Accumulation 1 week | +4 | Also accumulated over last week |
| Accumulation 2 weeks | +3 | Also accumulated over last 2 weeks |
| In top volume (top 30) | +2 | In top 30 by daily turnover |
| In top gainers | +2 | In daily top 10 gainers |
| Net buying positive | +2 | buy_qty > sell_qty in turnover data |
| Prev session signal | +2 | Was a candidate in previous session |
| Repeat signal (3+ of 5) | +4 | Candidate in 3+ of last 5 sessions |
| Trend confirmation | +3 | Accumulated in all 3 timeframes (today+1w+2w) |
| Positive EPS | +1 | EPS > 0 from financials |
| Reasonable PE | +1 | 0 < PE < 30 from financials |

### Buy Penalties (−)
| Rule | Points | Condition |
|------|:---:|---|
| Distribution today | −5 | Also being distributed today |
| Signal reversal | −4 | Was accumulating in 2w but now distributing today |
| Supply event within 15 days | −3 | Dividend/event within 15 days (now populated) |
| Upper circuit last trading day | −2 | Stock at ≥9.9% gain (now populated from gainer_loser) |

### Sell Signals (+)
| Rule | Points | Condition |
|------|:---:|---|
| Distribution today | +5 | Stock appears in today's distribution |
| Multi-broker dist (weighted) | +3×(weighted_count−1) | Beyond first selling broker, weighted by broker tier |
| Distribution 1 week | +4 | Also distributed over last week |
| Distribution 2 weeks | +3 | Also distributed over last 2 weeks |
| In top losers | +2 | In daily top 10 losers |
| Net selling | +2 | buy_qty ≤ sell_qty in turnover data |
| Supply event within 30 days | +4 | Dividend/event within 30 days (now populated) |
| Signal weakening | +3 | Historical trend is "Weakening" (1 of 5 sessions) |
| Negative/zero EPS | +1 | EPS ≤ 0 |
| High PE | +1 | PE > 40 |

### Broker Tier Weights
| Tier | Brokers | Weight | Influence |
|------|---------|:---:|---|
| 1 (Top) | 58, 42, 34 | 2.0× | Highest market share |
| 2 (Mid) | 45, 57, 49, 17 | 1.5× | Significant |
| 3 (Standard) | 39, 38, 48 | 1.0× | Standard brokerage |
| Unlisted | Any other | 0.5× | Default |

---

## 10. Key Design Rules

1. **Never hallucinate URLs** — all API endpoints are in `config.py`, all fetch logic in `fetcher.py`.
2. **Never guess data** — null means unavailable, `[]` means genuinely empty after searching.
3. **System prompt is code** — loaded from `system_prompt.py` as a Python constant.
4. **Session is the source of truth** — `session.json` stores cookies + FSK; restored on restart.
5. **AI handles ranking** — the pre-filter scorer narrows the field; the AI makes final picks with reasoning.
6. **Defensive API calls** — every call retries 3 times with human-like delays to avoid rate limiting.
7. **Browser navigation establishes session context** — many API calls require the Referer header from a prior page visit.
8. **Concurrency by transport** — httpx-compatible endpoints fire concurrently via `asyncio.gather`; browser-required endpoints (HTML scraping, page navigation) remain sequential.
9. **Per-call persistence** — every API response is saved individually under `output/YYYY-MM-DD/`, enabling surgical re-runs and debugging.
10. **AI runs from compiled data** — `compiler.py` reads per-call files; `--steps ai` re-runs without re-fetching.

---

## 11. Update Log

| Date | Change | Author |
|------|--------|--------|
| 2026-05-07 | Created PRIMER.md — initial comprehensive documentation | AI agent |
| 2026-05-09 | Architecture v1.1 — concurrent API calls (Tier 1-2-3), `output_manager.py`, `compiler.py`, `--steps` CLI, per-call JSON persistence under `output/YYYY-MM-DD/` | AI agent |
| 2026-05-09 | **Transport fix**: Removed `_clear_browser_page()` / `_restore_browser_page()` — all API calls stay on browser page transport since Cloudflare WAF blocks httpx requests (HTTP 403). Calls serialize through Playwright's single-page queue, not true parallel. | AI agent |
| 2026-05-09 | **8 compact file compilers** added to `output_manager.py`: `compile_broker_picks()`, `compile_gainer_loser()`, `compile_nepse_index()`, `compile_home_summary()`, `compile_dividend_history()`, `compile_promoter_lock()`, `compile_broker_holding_changes()`, `compile_price_summary()`. Total savings: 639KB → 192KB (70%). All auto-triggered after respective fetches. | AI agent |
| 2026-05-09 | **Sector growth endpoint + compiler**: `compile_sector_growth()`. | AI agent |
| 2026-05-11 | **price_performance compiler**: `compile_price_performance()` added. Extracts stock-specific row from raw `monthly_trend` array into flat float array. All 12 data types now have compact compilers. | AI agent |
| 2026-05-09 | **`--symbols` CLI bugfix**: Per-stock steps now correctly use `--symbols` flag when provided instead of empty scored candidates list. | AI agent |
| 2026-05-09 | **`--steps broker-picks` dependency fix**: Now loads `top_accumulation__today.json` from disk when accumulation wasn't fetched in the same run. | AI agent |
| 2026-05-09 | **Fundamentals parser rewrite**: `/ajax/signals/{symbol}` returns statistical performance table (Alpha, Beta, Sharpe, VAR, 50D volatility, 1Y yield, 52-week high/low, All Time High/Low) — not EPS/PE/Book Value/ROE. Parser now extracts all 11 available fields. | AI agent |
| 2026-05-09 | **Save raw `fund_data`**: `fetch_stock_fundamentals()` save now includes all parsed fields via `output_manager.save_json()` inside the per-symbol loop. | AI agent |
| 2026-05-09 | **Naming convention**: Per-symbol compact files use `{type}_{symbol}_compact.json` format (e.g., `broker_holding_changes_NICA_compact.json`, `price_summary_NICA_compact.json`). Global compilations use `{type}_compact.json`. | AI agent |
| 2026-05-09 | **README.md rewritten**: Getting started guide, full `.env` reference, CLI examples, output structure, project layout, architecture summary. | AI agent |
| 2026-05-09 | **Edge cases fixed**: `_n()` helper handles `NaN`, `-`, `.` placeholder values; price_summary cutoff uses start-of-day; promoter_lock compiler drops records expired >1 year; all-null sectors (MANUFACTURE) skip compaction gracefully. | AI agent |
| 2026-05-11 | **Data integrity fix**: Broker holdings compact was computed from trimmed data (10 trades). Fixed by removing trimming from `fetcher.py`, adding `data_by_range` param to `compile_broker_holdings()`, and reordering pipeline to aggregate before saving. Compact now uses full API response (751–57503 trades). Raw files saved with complete API data. | AI agent |
| 2026-05-11 | **Cloudflare fix**: Integrated `playwright-stealth` in `login.py` and `run_analysis.py`. Turnstile challenges now resolve automatically via anti-detection scripts. No more manual checkbox clicking needed. | AI agent |
| 2026-05-11 | **Stale FSK fix**: `_get_with_browser_page()` now strips `fsk` query param — browser cookies handle auth. Prevents API from returning stale cached data when the `.env` FSK token is a placeholder. Verified: ADBL week compact matches UI exactly for all 34 brokers. | AI agent |
| 2026-05-12 | **Consolidator + compiler pipeline**: Added `consolidator.py` merging per-symbol/range/sector compact intermediates into 13 unified `{type}_compact.json` files. Rewritten `compiler.py` reads consolidated compacts and produces `compiled.json`. Per-symbol/range compacts kept as intermediates for incremental updates. | AI agent |
| 2026-05-12 | **`--from-compiled` flag**: Added fast AI-only analysis path that loads `compiled.json` directly, skipping all compilation, consolidation, and scoring. Useful for testing different AI models against the same compiled data. Usage: `python run_analysis.py --steps ai --from-compiled`. | AI agent |
| 2026-05-13 | **NoneType crash fix**: `fetch_tearsheet_inertia` crashed with `'NoneType' object has no attribute 'get'` for 4 symbols. Root cause: API returns explicit `null` values; `.get(key, default)` doesn't catch those. Fixed with `.get(key) or {}` pattern on all 5 nested dicts. Also added Cloudflare resilience: re-apply stealth after page reload in `_get_with_browser_page`, and `wait_for_cloudflare` after all `page.goto()` calls. | AI agent |
| 2026-05-13 | **Phase 1+2 accuracy fixes**: Revived 3 dead scoring rules (`supply_events_by_symbol` from dividend+promoter data, `upper_circuits` from gainer_loser, `top_volume` limited to top 30). Added signal reversal detection (−4), trend confirmation bonus (+3), weighted multi-broker bonus (broker tier weights), PE threshold alignment (scorer sell pe>50→pe>40, buy pe<config.PE_BUY_MAX). Enriched AI prompt with broker flips, broker significance, confidence criteria, cross-signal verification rules, and 4 new risk flags. PRE_FILTER_TOP_N increased to 50. Hardened `--from-compiled` for old compiled.json compatibility. Model changed to `openai/gpt-5-nano`. | AI agent |
| 2026-05-13 | **Documentation**: Created `docs/marking-criteria.md` (comprehensive 17-section scoring reference with code line numbers, scoring formulas, pipeline gaps, compact schemas, worked examples). Created `docs/plans/2026-05-13-accuracy-fixes.md` (implementation plan). Updated PRIMER.md with all changes. | AI agent |
| 2026-05-15 | **Dividend history removed**: Commented out `dividend-history` from `GLOBAL_STEPS`, fetcher, compiler payload, and system prompt. Not needed for short-term analysis. Freed 164K chars (~55K tokens) from AI prompt. Compact count dropped from 13→12. `no_dividend` risk flag removed. | AI agent |
| 2026-05-15 | **Concurrency reduced**: `CONCURRENCY_LIMIT` lowered from 8→3 to avoid rate limiting during API scraping. | AI agent |
| 2026-05-15 | **`--steps compile` added**: New CLI step that consolidates existing compacts and produces `compiled.json` — no API calls, no auth, no AI. | AI agent |
| 2026-05-15 | **Compacted keys renamed**: `accum_today`→`accumulation_today`, `accum_1w`→`accumulation_1_week`, etc., `dist_*`→`distribution_*`. Full names in compiled.json payload. `--from-compiled` path updated. | AI agent |
| 2026-05-15 | **Promoter lock filter**: Changed from "drop expired >1 year" to "keep only next-90-day expiries". Reduced from 73→7 records (1.7 KB). Later widened to ±90 days (recently unlocked + upcoming) on 2026-05-20. | AI agent |
| 2026-05-15 | **top_gainers/top_losers removed**: Removed from compiled.json payload, AI prompt, and system prompt. Scorer still uses them internally. Turnover-based priority over gainer/loser lists. | AI agent |
| 2026-05-15 | **Top volume truncated**: Limited to top 20 stocks by `turn_over_sum` descending (was 271). Saved ~22K chars from AI prompt. | AI agent |
| 2026-05-15 | **Home summary truncated**: `today`/`weekly`/`monthly` each limited to top 20 stocks by turnover (was 271-274 each). Saved ~48K chars (91% reduction). | AI agent |
| 2026-05-15 | **Always fresh login**: `login.py:ensure_authenticated()` now always performs fresh login — session restore skipped to guarantee FSK key reflects current date, not a prior session. | AI agent |
| 2026-05-15 | **Broker holdings: top 10 + bottom 10**: `compile_broker_holdings()` now includes ALL brokers (not just net-positive) and keeps top 10 holders + bottom 10 distributors per range, sorted by net holding descending. Shows who's accumulating AND who's distributing for each stock. | AI agent |
| 2026-05-16 | **Cascading navigation fix**: `page.goto()` timeouts now abort pending navigation via `window.stop()` before continuing to next symbol. Prevents "interrupted by another navigation" cascade in fundamentals and broker-holdings loops. | AI agent |
| 2026-05-16 | **System prompt renamed**: `system_prompt_v3_merged.py` → `system_prompt.py`. All imports and doc references updated. | AI agent |
| 2026-05-17 | **Compact top_volume in compiled.json**: Changed from list of raw dicts to `{schema, _note, data}` compact format with columnar arrays (`symbol`, `last_price`, `percent_change`, `turnover`). Extracted from `home_summary.today`, top 20 by turnover. | AI agent |
| 2026-05-17 | **Compact promoter_lock in compiled.json**: Wrapped data array with inline `{schema, _note, data}`. Schema field names updated: `lock_expiry_date`→`end_of_lock_period`, `price_change_before_1_month`→`price_before_1_month`, `price_change_after_1_month`→`price_after_1_month`, `mutual_fund_lock_date`→`mf_lock_date`, `current_close_price`→`close`, `sector`→`formatted_sector`. | AI agent |
| 2026-05-17 | **Schema key renamed**: `_s` → `schema` in `compiled.json` (top_volume, promoter_lock) for consistency with home_summary and other compacts. | AI agent |
| 2026-05-17 | **home_summary key order**: `meta` and `schema` now appear before period data (`today`/`weekly`/`monthly`) in compiled.json. | AI agent |
| 2026-05-17 | **BROKER_HOLDINGS_MAX_SYMBOLS → 20**: Increased from 10 to 20. Switched from scorer-based to top-turnover-based selection. | AI agent |
| 2026-05-17 | **Scoring removed**: All `scorer.score_buy/sell_candidates` calls commented out across 3 paths (fetch, --from-compiled, --steps ai). Replaced with top 20 turnover stocks. `buy_candidates` built from `holding_symbols` as bare `StockScore` objects. `sell_candidates`, `caution_symbols`, `broker_flips`, `history_by_symbol` all set to empty. | AI agent |
| 2026-05-17 | **dealer_cumulative → broker_holding_changes**: Renamed everywhere — step name (`dealer`→`broker-holding-changes`), fetcher, compiler, consolidator, output_manager, prompt_builder, system_prompt, all docs. Compact format changed: per-period `{buy: [[broker, net_shares],...], sell: [...]}` instead of flat merged arrays. ~48% reduction per stock (1,522→791 chars). | AI agent |
| 2026-05-17 | **price_performance filtered**: Now only includes top 20 turnover stocks in compiled.json. Down from 26→17 symbols (~35% reduction). | AI agent |
| 2026-05-17 | **stock_financials compact + filtered**: New `compile_stock_financials()` creates compact intermediates (`stock_financials_{SYM}_compact.json`) with schema `[fiscal_year_value, fiscal_year, sector, particular, value]`. Keeps only the most recent fiscal year (excludes 72073). Added to consolidator and compiler. Down from ~5,971→611 records (90% reduction). | AI agent |
| 2026-05-17 | **sector_growth removed from compiled.json**: Fetch and compact still run, but excluded from final payload. `compacts_expected` 12→11. | AI agent |
| 2026-05-17 | **Top turnover filter applied**: `sector_by_symbol`, `financials_by_symbol`, `week_52_high_low` all filtered to top 20 turnover stocks only. | AI agent |
| 2026-05-17 | **w52_by_symbol → week_52_high_low**: Renamed everywhere. Compacted to `{schema: ["symbol","high","low","dist_high_pct"], data: [[...]]}`. | AI agent |
| 2026-05-17 | **AI prompt overhaul**: Removed accumulation_candidates/sell_candidates_summary/dual-call split/verifier/validator. Replaced with single prompt: top 20 turnover stocks with full per-stock data (fundamentals, 52w, broker holding changes, promoter lock, financial statements). AI ranks 1-20 by buy opportunity. `prompt_builder.py` simplified from 279→~100 lines. `system_prompt.py` 732→~70 lines. Removed `_fallback_watchlist`, `build_sell_caution_payload`, verifier/validator imports. | AI agent |
| 2026-05-18 | **Unified AI data source**: All 3 flows now send data to AI from `compiled.json` (compact format). Default flow no longer passes uncompressed `raw_data` dicts. `--steps ai` simplified to compile+load only (~160 lines removed). Consistent format regardless of entry path. | AI agent |
| 2026-05-18 | **Broker flow signals restored**: `prompt_builder` now extracts `broker_holding_changes` (top 5 buyers/sellers per period), `broker_holdings` detail, and `home_summary` from compacts. System prompt revised to broker-flow-first scoring (Tier 1: 60% flow, Tier 2: 25% momentum, Tier 3: 15% fundamentals). | AI agent |
| 2026-05-18 | **Accumulation/distribution removed from AI pipeline**: Accumulation/distribution groups removed from `compiled.json` payload and prompt builder. `broker_holding_changes` serves as sole broker flow signal (has both breadth + quantities). Fetch, compact, storage continue unchanged. | AI agent |
| 2026-05-18 | **Financial statements excluded from compiled.json**: Removed from payload and AI prompt. Fetch, compact, consolidation continue for separate use case later. `compiled.json` down to 12 keys. | AI agent |
| 2026-05-18 | **Missing imports fix**: Restored `fetcher`, `scorer`, `prompt_builder`, `ai_client` imports dropped during refactoring. Added legacy/raw format handling in `prompt_builder` for backward compatibility. | AI agent |
| 2026-05-18 | **System prompt rewritten**: Brokers flow-first analysis. Output: `buy_watchlist` + `sell_watchlist` (10 each) with `flow_summary`, `price`, `fundamentals`, `promoter_lock`, `risk_flags`. 10 risk flags including `heavy_distribution`, `single_broker_dominance`, `price_divergence`. | AI agent |
| 2026-05-18 | **Cloudflare bypass for AJAX calls**: Created Playwright `APIRequestContext` (shares browser cookies, no browser page → no Turnstile). Before each `fetch_stock_fundamentals` call, temporarily clear `_BROWSER_PAGE` so `_get()` falls through to `_REQUEST_CONTEXT`. Technique reusable for any AJAX endpoint hitting Cloudflare. See `docs/cloudflare.md`. | AI agent |
| 2026-05-18 | **Cloudflare recovery improvements**: Page navigation CF recovery now navigates to safe page (BASE_API_URL) instead of reload, waits 30s (was 15s), adds 3s extra delay. Batch size reduced to 5, human delay increased to 3-6s. |
| 2026-05-20 | **price_performance excluded from compiled.json**: Removed from compiler payload, compacts dict, and system prompt. Fetching, compacting, and consolidation continue unchanged — data still available on disk. `compacts_expected` 11→10. System prompt and all docs (README, marking-criteria, PRIMER) updated. |
| 2026-05-20 | **Promoter lock window widened**: Filter expanded from next-90-days to ±90 days (recently unlocked + upcoming expiries). `compile_promoter_lock()` now includes both lock expiry dates within the past 3 months and the next 3 months. | AI agent |
| 2026-05-20 | **broker_holding_changes excluded from compiled.json**: Commented out from compiler payload to test AI hallucination reduction. Fetching, compacting, consolidation continue — data still on disk. System prompt updated to remove broker_holding_changes schema hints. | AI agent |
| 2026-05-20 | **flow_summary pre-computed in Python**: New `_compute_flow_summary()` in `compiler.py`. For each stock, computes exact `buying_broker_count`, `holding_concentration_pct`, `top_holders` (top 3 by hold_qty + gain_pct), and `avg_gain_pct` from broker_holdings data. Attached as `flow_summary` key per stock. Eliminates AI arithmetic errors. | AI agent |
| 2026-05-20 | **System prompt fully rewritten to match compiled.json**: All parsing rules, scoring priorities, output schemas, and RULES section updated to reference only data keys actually present in compiled.json. Removed references to excluded keys (price_performance, broker_holding_changes, dividend_history, scoring). | AI agent |
| 2026-05-20 | **_data_notes added to compiled.json meta**: Comprehensive documentation of every transformation, filter, and computation applied during compile. Covers: filtering (top N turnover), market_snapshot truncation, nepse_change_pct computation, top_accumulation/distribution per-broker format, broker_holdings top10+bottom10 ordering, week_52_high_low dist_high_pct formula, financials_by_symbol dual-source merge, promoter_lock ±90 day window. | AI agent |
| 2026-05-20 | **Accumulation/distribution description fixed**: System prompt previously said per-symbol with buy[]/sell[] arrays. Actual format is per-broker per-period: `{today: {schema:[...], BROKER_ID: [[symbol,qty,pct],...]}}`. Prompt corrected. | AI agent |
| 2026-05-22 | **Flow summary shifted from 1_year to month range**: `buying_broker_count`, `holding_concentration_pct`, and `top_holders` now use the **month** range (recent institutional positioning). `avg_gain_pct` still uses 1_year cost basis for meaningful P&L. Updated system prompt Tier 1 to prioritize month range, cross-reference week for momentum, 1_year for conviction. | AI agent |
| 2026-05-22 | **Source hierarchy + hallucination prevention rules added**: System prompt RULES now enforce: flow_summary > month > week > 1_year. Must name the range when citing raw data ("broker 45 holds 100k in month"). Negative 1_year = net seller. | AI agent |
| 2026-05-22 | **AI output date fix**: `save_output()` and `print_watchlist()` previously read date from AI response's `analysis_date` field (which AI may not return), falling back to `datetime.now()`. Now accept explicit `date_str` parameter from `run_analysis.py` — output always goes to the date being analyzed. | AI agent |
| 2026-05-22 | **AI prompt snapshots moved to output/prompts/**: `_save_prompt_snapshot()` now saves to `output/prompts/ai_prompt_{analysis_date}_{time}.json` (was `output/ai_prompt_{current_date}.json`). Creates `prompts/` directory automatically. Includes `analysis_date` field in snapshot for traceability. | AI agent |
| 2026-05-22 | **Tier 3 fundamentals scoring removed**: Scoring weights redistributed from 60/25/15 to 75/25 (broker flow / price & volume). Fundamentals still inform `fundamental_rating` and `risk_flags` in output — just no longer drive ranking weight. | AI agent |
| 2026-05-22 | **enricher.py module created**: For each stock in the AI watchlist response, attaches full source data from `compiled.json` and per-type compact files on disk. Includes: broker_holdings (all 5 ranges), broker_holding_changes (4 periods), financials (18 fields), market_snapshot, week_52_high_low, accumulation/distribution mentions, broker_picks, price_performance returns, promoter_lock, market_position. Output: `output/enriched/watchlist_{date}.json`. Original `watchlist.json` preserved untouched. | AI agent |
| 2026-05-22 | **html_report.py dashboard module created**: Reads `dashboard_sample.html` template and injects enriched JSON data. Produces interactive multi-page dashboard with: Overview (metrics, market comment, sector sentiment, action summary), Buy/Sell Watchlist (expandable stock cards with broker data, price performance bars, AI rationale accordions), Deep Dive Report (markdown rendered HTML), Broker Analysis (consolidated holders table, net flow chart, accumulation/distribution per stock), Price Performance (Chart.js bar chart with period tabs, 52-week table, full return matrix), All Stocks Table (ranked list, fundamentals comparison, risk flags). Output: `output/enriched/watchlist_{date}.html`. | AI agent |
| 2026-05-22 | **structured_watchlist parsing fixed**: `_parse_json_response` in `ai_client.py` now normalizes `structured_watchlist` (AI's actual response format) by extracting `buy`→`watchlist`, `sell`→`sell_list`, and pulling `market_comment`/`sector_sentiment`/`deep_dive_report` to top level. Required keys check relaxed from `["analysis_date","watchlist"]` to `["watchlist"]`. | AI agent |
| 2026-05-22 | **Dashboard design overhaul**: Redesigned from custom CSS to Material Design 3 system using Tailwind CSS, Material Symbols icons, and Inter font. New layout: fixed 240px sidebar with NEPSE index card (colored green/red based on direction), nav with material icons and active state; sticky topbar; responsive grid-based content areas. Removed Google Fonts (Space Grotesk/IBM Plex Mono) — now uses Inter via CDN. Tab switching simplified from querySelectorAll-based to onclick handlers for reliability. Browser-verified: all 8 views render with no JS errors. | AI agent |
| 2026-05-22 | **Dashboard sample HTML added**: `dashboard_sample.html` serves as the design template in project root. `/html_report.py` reads it, replaces `const RAW = {...};` with actual enriched JSON, injects action summary from deep dive markdown, updates title with analysis date, and sets "Month Range" labels. Template kept separate from generated output for maintainability. | AI agent |
| 2026-05-22 | **APIs/Concurrency documented**: `CONCURRENCY_LIMIT=3`, per-call human delay 1.6–6.0s (10% chance 10–24s), retry delay 6.0–14.0s, Cloudflare recovery 10s+stealth. Effective rate ~0.5 calls/sec (doubled from original pacing to reduce detection risk). Playwright-stealth handles Turnstile. | AI agent |
| 2026-05-23 | **Tearsheet Inertia 409 fix — DOM extraction replaces Inertia AJAX**: NepseAlpha no longer supports Inertia AJAX on the tearsheet endpoint (returns HTTP 409 for any Inertia request). Rewrote `fetch_tearsheet_inertia()` to extract financial data from the already-loaded page's DOM text via regex, eliminating the second HTTP request entirely. Extracts 14 fields: EPS, PE, Book Value, ROE, PB, QoQ/YoY Growth, Fiscal Year, Market Cap, Sector, LTP, Promoter/Public Holdings, Listed Date. Lost: `similar_stocks`, `net_profit`. Detailed investigation and fix in `docs/fixes/2026-05-23-tearsheet-500-pacing.md`. | AI agent |
| 2026-05-23 | **HTTP 500 immediate skip**: `_get()` now returns `None` on HTTP 500 instead of retrying 3 times. The `2_week` accumulation and `1_year` broker holdings ranges consistently return 500 (server-side timeouts on expensive queries). Retrying wastes ~30s per endpoint and hammers the server. Now logged as warning and skipped immediately. Downstream callers handle `None` gracefully. | AI agent |
| 2026-05-23 | **`1_year` broker holdings `last` reduced from 10000 to 2000**: The `selectedDateType=1_year` range with `last=10000` consistently triggered HTTP 500 timeouts. Reduced to `last=2000` for `1_year` only, all other ranges keep `last=10000`. Most recent 2,000 trades still provide sufficient broker holding data for analysis, with 5x less server load. | AI agent |
| 2026-05-23 | **Broker holdings pacing**: Added 0.5s gap between date-range queries in the sequential broker holdings loop (`run_analysis.py`). Added 1.5–3.0s extra delay before `1_year` and `3_month` ranges (heaviest queries). Prevents rapid-fire requests that could trigger server-side throttling. | AI agent |
| 2026-05-23 | **HTTP 422 immediate skip**: `_get()` now returns `None` on HTTP 422 (Unprocessable Entity) instead of retrying 3 times. Some stocks' `1_year` broker holdings return 422 (the server can't process that date range for those symbols). Retrying wastes ~15s per failing stock. Now logged as warning and skipped immediately. 422 and 500 are both non-retryable — neither will succeed on retry. | AI agent |
| 2026-05-23 | **All API pacing delays doubled**: `human_delay` defaults from (0.8–3.0s) to (1.6–6.0s), 10% long pause from (5–12s) to (10–24s), first-attempt delay from (0.5–2.5s) to (1.0–5.0s), retry delay from (3.0–7.0s) to (6.0–14.0s), retry sleep from 5s to 10s. In `run_analysis.py`: fundamentals gap, tearsheet settle, broker holdings nav/delay, promoter lock, holding changes gaps — all doubled. Cloudflare recovery delays unchanged (infra waits, not API pacing). | AI agent |
| 2026-05-23 | **NEPSE change points added to dashboard**: `_latest_nepse()` in `compiler.py` now computes absolute points change from `index_history` (latest − previous). `compiled.json` includes new `nepse_change_pts` field. Dashboard sidebar and overview metrics card now show both percentage and points (e.g. "+0.60% today · +16.38 pts"). Terminal output also includes points. Enricher passes the field through. | AI agent |
| 2026-05-25 | **FSK token extracted from page JavaScript**: FSK is not stored in cookies — it's dynamically generated by NepseAlpha's JS. Added `_extract_fsk_from_page()` to `run_analysis.py` that scans page scripts for the FSK token after login. Falls back to `_load_fsk_from_cookies()`. Without real FSK, browser-page requests sent `fsk=your_fsk_key_here` (the `.env` placeholder), causing HTTP 422 on `/sastoshare/swing-traders/floor-sheet`. Verified: site uses `fsk=RKA1V4Ru` in its own XHR calls; cookies have no `fsk` key. | AI agent |
| 2026-05-25 | **HTTP 422 fail-fast for broker holdings**: `fetcher.py:fetch_broker_holdings()` now raises `RuntimeError` on HTTP 422 instead of silently returning `{"floor_sheet": [], "ltp": None}`. `run_analysis.py` broker holdings loop tracks consecutive 422 failures and stops after 2 consecutive 422 symbols (previously: hammered all 10 symbols × 5 ranges = 50 guaranteed-failure requests, wasting 5+ minutes). Falls back to empty data for skipped symbols. | AI agent |
| 2026-05-25 | **Dashboard UI/UX overhaul** (`dashboard_sample.html`): (1) Broker Holdings tables: separated `.bh-panel` from `.bfi-panel` CSS so holdings tables take full width instead of 50%; Top Holders/Top Sellers side-by-side with `.bfi-col-box` borders and green/red header labels; limited to top 10 rows each; global zebra striping via `nth-child(even)` for `.table-section`, `.bh-panel`, and `#deepdive-body`; wrapped in `.table-section` for sticky headers and hover states. (2) "Br." → "Broker" column header. (3) All Stocks/Fundamentals tables wrapped in `.table-section`. (4) First accordion (Price Performance) starts open by default. (5) Floating back-to-top button. (6) `scroll-behavior: smooth` globally. (7) `.card-section-label` with `border-top` dividers for Fundamentals/Broker Holdings. (8) Null/placeholder values (`—`) dimmed with `.null-val` class (`color: #b0b3ba`). (9) Buy/Sell sidebar badges color-coded (green/red). (10) Open accordion heads get dark text + 3px left border accent. (11) Gain% column in holdings uses light green (`#22c55e`) for positive, light red (`#ef4444`) for negative. (12) `.bh-grid` mobile stacking breakpoint at 600px. | AI agent |
| 2026-05-30 | **Extended tearsheet extraction (shares_outstanding, scores, hydropower fields)**: `fetch_tearsheet_inertia()` now extracts additional DOM fields: `shares_outstanding`, `price_relative`, `f_score`, `z_score`, `g_score`, `value_rank`, `growth_rank`, `per_mw_cost`, `installed_capacity_mw`, `normal_payback_years`, `discounted_payback_years`, `today_price`, `volume`, `percent_change`. Hydropower-specific fields (`per_mw_cost`, `installed_capacity_mw`, `payback_years`) only available for hydropower stocks. Added to `financials`/`financials_by_symbol` in both pipelines. `system_prompt_single.py` and `system_prompt.py` updated with new field names. | AI agent |
| 2026-05-30 | **Price performance comparison + sector normalization**: Price performance now includes comparison table with stock, sector, and NEPSE returns for 1M/3M/6M/1Y/2Y/5Y. Raw API response (`/sastoshare/tearsheet/filter/price-performance?symbol=X&sector=Y`) returns all 3 entries when sector is passed. Added `_normalize_sector()` to convert display names (`"Life Insurance"`→`"LIFEINSU"`). Fetch now passes sector to API via `fetch_price_performance(symbol, sector)`. HTML report shows "Returns Comparison" table. `_load_price_performance()` loads from raw file to extract comparison rows. | AI agent |
| 2026-05-30 | **Fundamental/Technical signal extraction + full broker_holding_changes + trader volume sentiment + --from-compiled**: `_parse_fundamentals_html()` in `fetcher.py` now extracts 13 additional fields from `/ajax/signals/{symbol}`: pbv, dividend_yield, payout_ratio, qoq/yoy_earnings_growth, distance_from_graham_number, debt_to_equity, rsi_14, mfi_14, price_relative_strength, percent_b, stochastic_14, macd. Added to `financials`/`financials_by_symbol` in both single stock and main pipeline. `system_prompt_single.py` and `system_prompt.py` updated. Broker holding changes now uses raw flat format with all 8 periods plus schema (was truncated buy/sell format). Trader volume sentiment: new endpoint `ENDPOINT_TRADER_VOLUME_SENTIMENT`, `fetch_trader_volume_sentiment(time_line)`, saves `trader_volume_sentiment_{1D,1W,1M,3M}.json` with computed percentages and ratios. Integrated into `fetch_global_context` and main pipeline Tier-1. Compact compiler `compile_trader_volume_sentiment()` in `output_manager.py`. Filtered to single symbol in single stock payload. `--stock` now supports `--from-compiled` (load cached, AI only) and `--compile-only` (compile, save, skip AI). | AI agent |
| 2026-05-29 | **Single stock dividend_history + removed always-empty fields**: Added per-stock `dividend_history` to single stock payload (endpoint: `/sastoshare/tearsheet/filter/dividend`). New `config.ENDPOINT_DIVIDEND`, `fetcher.fetch_dividend(symbol)`. Data saved as `dividend__{SYM}.json`. Removed `top_accumulation`, `top_distribution`, `broker_picks`, `sector_growth` from single stock payload (always empty for non-top-turnover stocks). Also removed corresponding extractor functions and global file checks. Payload reduced from 19→16 fields. | AI agent |
| 2026-05-29 | **Single stock output dir + expanded schema + 3-year financials**: Single stock outputs moved to `output/single-stock/` (`{SYM}_{DATE}_compiled.json`, `*_report.json`, `*_report.html`) — separate from main pipeline. Broker holdings schema expanded: `hold_qty`→`hold_quantity`, `buy_avg`→`buy_average_price`, `gain_pct`→`gain_percent`, etc. (`single_stock_compiler.py:_expand_broker_schema`). Stock financials now includes latest 3 fiscal years (was 1) for single stock only. Price_summary now includes `{schema, _note, data}` format. `system_prompt_single.py` updated to match new field names. | AI agent |
| 2026-05-28 | **Single stock fetch on-demand + progress logging + model config**: `--stock` now auto-launches browser if per-stock data is missing (checks 11 per-stock files, skips if cached). `fetch_for_stock()` and `fetch_global_context()` in `single_stock_compiler.py`. Added `SINGLE_STOCK_MODEL` env var (defaults to `OPENROUTER_MODEL`), passed via `ai_client.call_ai(model=)`. Progress logging: `[1/5]` to `[5/5]` shows cache/fetch/compile/AI/report stages. Fixed `_save_prompt_snapshot` NameError (`model_id` was undefined). Removed top_accumulation/distribution from global fetch (unused for single stock). Only fetches when per-stock data missing, avoiding unnecessary browser launches. | AI agent |
| 2026-05-28 | **Single Stock Deep Dive (`--stock`)**: New feature to analyze any single NEPSE stock. `--stock SYMBOL` compiles all 36 cached data types per symbol into one payload and sends to AI with a specialized research prompt. New modules: `single_stock_compiler.py` (cache-check, compile, fetch), `single_stock_report.py` (JSON+HTML report), `system_prompt_single.py` (specialized prompt). Returns verdict (BUY/HOLD/SELL), target/stop, broker flow analysis, 5 risk factors, 4 catalysts, 1,200+ word deep dive. Output: `output/enriched/single_stock_{SYM}_{DATE}.json` + `.html`. | AI agent |
| 2026-05-28 | **flow_summary gain_month/gain_1y separation**: `compiler.py` `_compute_flow_summary()` now outputs `gain_month` and `gain_1y` as separate fields in `top_holders` and `avg_gain_*` fields. Previously `gain_pct` mixed month `hold_qty` with 1_year `gain_pct`, causing AI to misreport gains (e.g., Broker 64: claimed 55% gain on 269k shares — actual month gain was 13.45%, 1_year gain was 55.3%). `system_prompt.py` updated with new field names in parsing rules and `_data_notes`. | AI agent |
| 2026-05-28 | **Dashboard TOP SELLERS sort fix**: `dashboard_sample.html` — TOP SELLERS panel now sorts by `hold_qty` ascending (most negative first) instead of `sell_qty` descending. Previously showed brokers with highest sell volume regardless of net position. | AI agent |
| 2026-05-28 | **Dead code cleanup**: Removed `test_ai.py` (used dead `pre_ai_payload_*.json` format), `import history`, `import scorer`, `_build_helper_sets()` function, and `prompt_builder.build_payload()` (196 lines). Replaced `scorer.StockScore` with local `StockCandidate` dataclass. `prompt_builder.py` reduced to 11-line re-export module. Imports in `run_analysis.py` reduced from 16 to 11. | AI agent |
| 2026-05-27 | **9 bug fixes from systematic codebase analysis**: (1) `buy_candidates` moved after `holding_symbols` population (was built from empty list). (2) RuntimeError message `"HTTP 422"` → `"HTTP 422/500"` (was misleading for HTTP 500 errors). (3) Separate `_fetch_retries` counter from `_cf_retries` in `_get_with_browser_page()` (Cloudflare and fetch failures now have independent retry budgets). (4) Promoter lock filter in `run_analysis.py` changed from `>6 months future` to `±90 days` (now matches `compile_promoter_lock()`). (5) `diagnose_endpoints.py` fully rewritten — was calling non-existent functions. (6) Dead `_clear_browser_page()`/`_restore_browser_page()` removed (zero callers). (7) Docstrings updated: "via httpx" → "via browser-page transport" (all calls serialize through Playwright). (8) Indentation normalized in fundamentals merge block. (9) Typo `shares_outstnading` → `shares_outstanding` in two places. Detailed in `docs/fixes/2026-05-27-bug-fixes.md`. | AI agent |
