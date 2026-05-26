# 2026-05-26 Browser Fetch Retry, Broker Holdings 422 Logic Fix & Accordion CSS

## Symptoms

### 1. Browser fetch failures causing unhandled crashes
```
Browser pipe error for /path: Failed to fetch
Browser pipe error for /path: NetworkError when attempting to fetch resource.
```
When the browser's `fetch()` API fails (page state stale, Cloudflare block, or network glitch), the code had no recovery path — it just raised the error and crashed the pipeline.

### 2. Broker holdings 422 stopping pipeline too aggressively
```
Broker holdings 422 for AKJCL/1_year — API unprocessable
Broker holdings 422 for RIDI/1_year — API unprocessable
Broker holdings API returning 422 for 2 consecutive symbol(s) — stopping to avoid wasting requests
```
The previous logic stopped fetching broker holdings after 2 consecutive symbols had ANY 422 error. But many stocks only fail on `1_year` range while succeeding on `today`, `week`, `month`, `3_month`. This caused valid data for 3 out of 4 ranges to be discarded.

### 3. 1-year broker holdings hammering server
Sequential 1-year queries with `last=10000` (up to 10,000 trade records) were fired with only the default `_get()` delay (~0.5-2.5s). No special pacing for this heavy endpoint.

### 4. Accordion header not spanning full width
Accordion headers in the dashboard didn't stretch to full container width, causing misalignment of the expand/collapse indicator on wider screens.

---

## Root Cause Analysis

### Fix 1: Browser fetch retry with page reload

**Root cause:** The browser page's `fetch()` can fail for several reasons:
- Cloudflare challenge expired or blocked the request
- Page state became stale (navigation, timeout)
- Network-level errors in the browser context

Previous behavior: `_get_with_browser_page()` had retry logic for Cloudflare 403/503 responses, but had no handler for JavaScript-level `fetch()` failures. These errors bubbled up and crashed the pipeline.

**Investigation path:** Initially considered just adding more retries with delays. But if `fetch()` is failing due to stale page state, more retries won't help — the page needs to be reloaded. The fix needed to:
1. Detect `fetch()`-level failures (not HTTP error responses)
2. Reload the page to get fresh state
3. Re-apply stealth, wait for Cloudflare, click turnstile
4. Retry the request

**Why simpler approaches would fail:**
| Approach | Result | Reason |
|----------|--------|--------|
| Just retry with delay | Would keep failing | Page state is stale; `fetch()` will fail again |
| Skip the request and continue | Data loss | The endpoint might work after page reload |
| Kill browser and restart | Overkill, slow | Page reload is sufficient and faster |

### Fix 2: Broker holdings 422 logic — track per-range, not per-symbol

**Root cause:** The previous logic used a boolean `symbol_has_422` flag. If ANY range for a symbol returned 422, the entire symbol was counted as "failed." Two consecutive failed symbols triggered a pipeline stop.

But the reality is: most stocks only fail on `1_year` range. Stocks like AKJCL, RIDI, NHPC, API, BUNGAL, SAHAS return 422 for `selectedDateType=1_year` but succeed for all other ranges. The old logic discarded `today`, `week`, `month`, `3_month` data for these stocks.

**Investigation path:** Changed from boolean per-symbol tracking to counting how many ranges returned 422 for each symbol. Only stop the pipeline if ALL ranges for a symbol return 422 (meaning the API is completely broken for that stock).

### Fix 3: 1-year broker holdings pacing

**Root cause:** `1_year` range with `last=10000` is the heaviest broker holdings query. It was fired with the same pacing as lighter ranges. The server needs more time between these heavy queries.

### Fix 4: Accordion CSS

**Root cause:** `.accordion-head` lacked `width: 100%`, so `justify-content: space-between` didn't work correctly when the content was narrower than the container.

---

## Changes Made

### File: `fetcher.py`

#### 1. Browser fetch retry with page reload

**Before:** `Failed to fetch` and `NetworkError` errors were raised immediately after pipe retries exhausted.

**After:** Added a new error handler branch that:
1. Checks for "Failed to fetch" or "NetworkError" in the error message
2. Limits to 2 retries (to avoid infinite reload loops)
3. Reloads the browser page (`goto` or `reload`)
4. Re-applies stealth, waits for Cloudflare, clicks turnstile checkbox
5. Waits 10 seconds for page to settle
6. Retries the request with incremented `_cf_retries` counter

```python
# fetcher.py _get_with_browser_page() ~line 203
if "Failed to fetch" in msg or "NetworkError" in msg:
    if _cf_retries >= 2:
        raise
    logger.warning(f"Browser fetch failed for {path}: {msg[:80]} — reloading page and retrying...")
    from login import apply_stealth, wait_for_cloudflare, _click_turnstile_checkbox
    try:
        await _BROWSER_PAGE.goto(config.BASE_API_URL, wait_until="domcontentloaded", timeout=30000)
    except Exception:
        try:
            await _BROWSER_PAGE.reload(wait_until="domcontentloaded")
        except Exception:
            await asyncio.sleep(10)
    await apply_stealth(_BROWSER_PAGE)
    await wait_for_cloudflare(_BROWSER_PAGE, timeout_ms=30000)
    await _click_turnstile_checkbox(_BROWSER_PAGE)
    await asyncio.sleep(10)
    return await _get_with_browser_page(path, params, headers, _cf_retries=_cf_retries + 1)
```

**Key design decisions:**
- Reuses `_cf_retries` counter (shared with Cloudflare retry logic) to limit total retries to 2
- Falls back to `reload()` if `goto()` fails
- Falls back to `asyncio.sleep(10)` if both fail (gives browser time to recover)
- Imports `login` module functions at runtime (not top-level) to avoid circular dependencies

#### 2. Broker holdings `last` parameter: always 10000

**Before:** `last = "2000" if date_range == "1_year" else "10000"` (reduced 1-year to 2000 records to avoid HTTP 500)

**After:** `last = "10000"` for all ranges

**Rationale:** The HTTP 500 on 1-year was a server-side timeout, not a record-count issue. Reducing `last` to 2000 didn't reliably prevent 500s. Better to request full data and handle failures gracefully (which the 500/422 skip logic already does). When 1-year succeeds, having all 10,000 records is more valuable for analysis.

### File: `run_analysis.py`

#### 3. Broker holdings 422 logic: per-range tracking

**Before:**
```python
consecutive_422 = 0
for symbol in holding_symbols:
    symbol_has_422 = False
    for date_range in config.BROKER_HOLDING_RANGES:
        # ... fetch ...
        if 422:
            symbol_has_422 = True
    if symbol_has_422:
        consecutive_422 += 1
        if consecutive_422 >= 2:
            break  # Stop pipeline
    else:
        consecutive_422 = 0
```

**After:**
```python
consecutive_all_422 = 0
for symbol in holding_symbols:
    ranges_with_422 = 0
    ranges_total = len(config.BROKER_HOLDING_RANGES)
    for date_range in config.BROKER_HOLDING_RANGES:
        # ... fetch ...
        if 422:
            ranges_with_422 += 1
    if ranges_with_422 >= ranges_total:
        consecutive_all_422 += 1
        if consecutive_all_422 >= 2:
            break  # Only stop if ALL ranges failed
    else:
        consecutive_all_422 = 0
```

**Key change:** Pipeline only stops when ALL ranges for a symbol return 422 (meaning the API is completely broken for that stock). Partial failures (e.g., only `1_year` fails) no longer trigger the stop.

#### 4. 1-year query pacing: 60-second sleep

**Before:** All ranges had the same pacing.

**After:**
```python
if date_range == "1_year":
    await asyncio.sleep(60)  # 1-year data is large — let server breathe
elif date_range == "3_month":
    await fetcher.human_delay(3.0, 6.0)  # extra pacing for heavy ranges
```

**Rationale:** 1-year queries are the heaviest (up to 10,000 records). A 60-second gap between 1-year queries gives the server time to process and reduces the chance of HTTP 500 timeouts. 3-month queries get a moderate 3-6 second human delay.

### File: `dashboard_sample.html`

#### 5. Accordion header full width

**Before:** `.accordion-head { display: flex; align-items: center; justify-content: space-between; padding: 10px 0; ... }`

**After:** Added `width: 100%` to ensure the flex container spans the full width, making `justify-content: space-between` work correctly.

---

## Testing

### Browser fetch retry
- Triggered by forcing a page reload mid-scan
- Result: Page reloads, stealth re-applies, Cloudflare passes, request succeeds on retry

### Broker holdings 422 logic
```
python3 run_analysis.py --steps broker-holdings --symbols AKJCL,RIDI,NABIL --force
# Result: AKJCL gets 422 on 1_year only — today/week/month/3_month data still collected
# RIDI gets 422 on 1_year only — today/week/month/3_month data still collected
# Pipeline does NOT stop after 2 consecutive partial-422 symbols
```

### 1-year pacing
- 60-second sleep observed between 1-year queries in logs
- No HTTP 500 on 1-year queries after pacing (when server is responsive)

---

## Remaining Known Issues

| Issue | Status | Workaround |
|-------|--------|------------|
| `1_year` broker holdings returns HTTP 422 for some stocks | Permanent server issue for illiquid stocks | Skipped immediately, other ranges still collected |
| `1_year` broker holdings sometimes returns HTTP 500 | Server-side timeout on heavy queries | 60s pacing helps, but not guaranteed; falls back to empty data |
| Browser reload might fail if Cloudflare is persistent | Edge case | Falls back to 10s sleep and retry; if still fails, raises error |

---

## Impact on Pipeline Output

- `broker_holdings__{SYM}`: Now includes data from all successful ranges even if `1_year` returns 422. Previously, partial 422s could stop the entire broker holdings collection.
- Pipeline resilience: Browser fetch failures now auto-recover with page reload instead of crashing.
- Server load: 60s pacing on 1-year queries reduces server pressure but increases total runtime by ~1 minute per 1-year query.
