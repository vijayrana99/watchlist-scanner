# 2026-05-23 Tearsheet Inertia 409, Server 500 & HTTP 422 Fixes

## Symptoms

### 1. Tearsheet Inertia HTTP 409 (ALL 10 stocks)
```
WARNING  Tearsheet Inertia [RSML]: HTTP 409
WARNING  Tearsheet Inertia [BUNGAL]: HTTP 409
...  (all 10 stocks)
```
Every single `fetch_tearsheet_inertia()` call returned HTTP 409 Conflict.

### 2. HTTP 500 on heavy endpoints (recurring)
```
WARNING  [/sastoshare/floorsheet/top-accumulation] Attempt 1/3 - HTTP 500. Retrying in 5s...
WARNING  [/sastoshare/floorsheet/top-accumulation] Attempt 2/3 - HTTP 500. Retrying in 5s...
WARNING  [/sastoshare/floorsheet/top-accumulation] Attempt 3/3 - HTTP 500. Retrying in 5s...
ERROR    [fetcher] Tier-1 failed [top_accumulation__2_week]: Failed to fetch ...

WARNING  [/sastoshare/swing-traders/floor-sheet] Attempt 1/3 - HTTP 500. Retrying in 5s...
...  (repeats 3x per symbol for 1_year range)
```
The `2_week` accumulation range and `1_year` broker holdings range consistently return HTTP 500.

### 3. Scraping too aggressive (server impact concern)
Tier-2 fires 50 broker-picks calls in ~60 seconds (semaphore=3). Sequential broker holdings calls hit the server with no gaps between date-range queries.

---

## Root Cause Analysis

### Fix 1: Tearsheet Inertia 409

**Root cause:** NepseAlpha no longer supports Inertia AJAX requests on the tearsheet endpoint. Sending `X-Inertia: true` with any version header returns HTTP 409. Verified by testing:
- Without Inertia headers → **200 OK** (HTML page)
- With `X-Inertia: true` (no version) → **409 Conflict**
- With `X-Inertia: true` + X-Inertia-Version → **409 Conflict**

The previous implementation (`fetch_tearsheet_inertia`) used `_get_with_browser_page()` with Inertia-specific headers to fetch JSON data directly. This approach is now permanently broken because the site removed Inertia support.

**Investigation path:** Initially hypothesized stale `INERTIA_VERSION` in config.py, built a `_extract_inertia_version()` function to dynamically extract it from the page's `data-page` attribute. Testing revealed `data-page` attribute doesn't exist on the tearsheet page — the Inertia SSR pattern is no longer in use. Then tested removing Inertia headers entirely, which returned 200 with HTML. Final solution: extract data from the already-loaded page's DOM text instead of making any second HTTP request.

**Why other approaches failed:**
| Approach | Result | Reason |
|----------|--------|--------|
| Dynamic inertia version from page | No `data-page` attribute found | Site doesn't use Inertia SSR anymore |
| Inertia request without version header | 409 Conflict | Server rejects any Inertia request |
| Inertia request with hardcoded version | 409 Conflict | Version mismatch + server rejects pattern |
| DOM extraction (final) | **200 OK, 14 fields** | Page is already loaded; no second request needed |

### Fix 2: HTTP 500 on `2_week` accumulation and `1_year` broker holdings

**Root cause:** Server-side timeout on computationally expensive queries. These are not rate-limiting or scraper-detection responses — they are genuine server errors where the database query times out.

Evidence:
- `2_week` accumulation: consistently returns 500 for `range=2_week` while `range=today` and `range=1_week` succeed
- `1_year` broker holdings: consistently returns 500 for `selectedDateType=1_year` while `today`, `week`, `month`, `3_month` succeed
- The `1_year` range requests up to `last=10000` records covering a full year — the server can't handle it

Previous behavior: 3 retries per 500, each with 5s delay + 3-7s human delay = ~24-36s wasted per failing endpoint, hammering the server 3 more times after it already said it can't handle it.

### Fix 2b: HTTP 422 on `1_year` broker holdings for select stocks

**Root cause:** Some less liquid stocks (AKJCL, RIDI, NHPC, API, BUNGAL, SAHAS) return HTTP 422 (Unprocessable Entity) for `selectedDateType=1_year` on `/sastoshare/swing-traders/floor-sheet`. The server cannot process that date range for those symbols — it's not a temporary error.

Previous behavior: 3 retries per 422, each with 5s delay + human_delay = ~15s wasted per stock per failing range.

**Fix:** Extended the HTTP 500 immediate-skip to also cover HTTP 422. Both are permanent errors that will never succeed on retry.

### Fix 3: Aggressive scraping on broker holdings

**Root cause:** Sequential broker holdings loop (`run_analysis.py:768`) had no delay between date-range queries within the same symbol. Each symbol's 5 ranges (`today`, `week`, `month`, `3_month`, `1_year`) were fired back-to-back with only the internal `_get()` human_delay(0.5, 2.5s) between them.

---

## Changes Made

### File: `fetcher.py`

#### 1. Tearsheet DOM extraction (replaces Inertia AJAX)

**Before:** `fetch_tearsheet_inertia()` made a second HTTP request to the tearsheet URL with `X-Inertia: true` headers, expecting JSON response.

**After:** `fetch_tearsheet_inertia()` reads `document.body.innerText` from the already-loaded page and extracts financial data via regex patterns.

| Field | Regex Pattern | Source |
|-------|---------------|--------|
| market_cap | `Market Capitalization\s+NPR\s+([\d,.]+)` | Page text |
| sector | `Sector:\s*(.+)` | Page text |
| listed_date | `Listed Date\s+([A-Z][a-z]{2}\s+\d{1,2},\s*\d{4})` | Page text |
| promoter_holding | `Promoter Holding\s+([\d.]+)\s*%` | Page text |
| public_holding | `Public Holding\s+([\d.]+)\s*%` | Page text |
| eps, pe, book_value, roe, pb, fiscal_year, qoq_growth, yoy_growth | Tab-delimited table row after header `QoQ Growth...Book Value...EPSTTM...ROETTM...PETTM...PB...LTP` | Page text |
| ltp | Table row last column | Page text |

**Key advantages:**
- No second HTTP request (page already loaded by `run_analysis.py`)
- No Inertia version management needed
- No Cloudflare bypass needed (DOM is already rendered)
- Returns 14 fields including `sector`, `promoter_holding`, `public_holding`, `listed_date` (previously missing or unreliable from Inertia)
- Tested with NABIL: returns `{"eps":31.57, "pe":16.8, "book_value":243.3, "roe":13.0, "pb":2.18, "sector":"Commercial Banks", "market_cap":143402084100.0, ...}`

**Lost fields** (not available on the page text in the same format):
- `similar_stocks` — was from Inertia props, not displayed on page
- `net_profit` — not in the summary table
- `all_time_high`, `all_time_low` — available from `fetch_stock_fundamentals` via `/ajax/signals/`

#### 2. HTTP 500 immediate skip (no retries)

**Before:** 3 retries with 5s delay + 3-7s human delay each = ~30s wasted per failing endpoint.

**After:** Returns `None` immediately on HTTP 500. Caller handlers fall back to empty data.

```python
# fetcher.py _get() line ~318
if status_code in (422, 500):
    logger.warning(f"[{path}] HTTP {status_code} — unprocessable/server error, not retrying. Skipping {path}.")
    return None
```

All callers already handle None/empty data gracefully through `isinstance()` checks or default fallbacks.

#### 3. `1_year` broker holdings: reduced `last` parameter

**Before:** `last=10000` for all date ranges (requests up to 10,000 trade records).

**After:** `last=2000` for `1_year` range, `last=10000` for all others.

```python
# fetcher.py fetch_broker_holdings()
last = "2000" if date_range == "1_year" else "10000"
params = {"fsk": config.FSK, "symbol": symbol, "selectedDateType": date_range, "last": last}
```

Rationale: `1_year` with `last=10000` was the only range that consistently triggered HTTP 500. The most recent 2,000 trades provide sufficient broker holding data for analysis while reducing server load by 5x.

#### 4. `fetch_broker_holdings` None fallback

```python
# fetcher.py
data = await _get(config.ENDPOINT_BROKER_HOLDINGS, params)
if data is None:
    return {"floor_sheet": [], "ltp": None}
return data
```

### File: `run_analysis.py`

#### 5. Broker holdings pacing

**Before:** `for date_range in config.BROKER_HOLDING_RANGES:` — no delays between queries.

**After:**
```python
for j, date_range in enumerate(config.BROKER_HOLDING_RANGES):
    if j > 0:
        await asyncio.sleep(0.5)  # gentle gap between range queries
    if date_range in ("1_year", "3_month"):
        await fetcher.human_delay(1.5, 3.0)  # extra pacing for heavy ranges
```

### Not changed (reverted)

- `_get()` first-attempt `human_delay`: kept at original `(0.5, 2.5)`. The `2.0-5.0` change was tested and didn't help with HTTP 500s (they're server-side timeouts, not rate limits). Slowing every API call by 3x would make the full run ~25 minutes without solving the root cause.

---

## Testing

### Tearsheet DOM extraction
```
python3 run_analysis.py --steps fundamentals --symbols NABIL --force
# Result: No HTTP 409 warnings. NABIL financials extracted successfully:
# tearsheet_inertia__NABIL.json: 270 bytes, 14 fields including
# eps=31.57, pe=16.8, book_value=243.3, roe=13.0, pb=2.18,
# sector="Commercial Banks", market_cap=143402084100.0, ltp=530.0
```

### HTTP 500 handling
```
python3 run_analysis.py --steps top-accumulation --force
# Result: top_accumulation__2_week gets HTTP 500 — logged immediately,
# no retries, pipeline continues:
# "HTTP 500 — server error, not retrying. Skipping /sastoshare/floorsheet/top-accumulation."
# Tier-1 done: 9/10 ok (was 10/11 with sector-growth)
```

---

## Remaining Known Issues

| Issue | Status | Workaround |
|-------|--------|------------|
| `2_week` accumulation returns HTTP 500 | Permanent server issue | Skipped gracefully, `top_accumulation__2_week` data unavailable |
| `1_year` broker holdings sometimes returns HTTP 500 | Reduced with `last=2000` | Falls back to empty data, compact shows fewer trades |
| `1_year` broker holdings returns HTTP 422 for some stocks | Server can't process that range for those symbols | Skipped immediately, falls back to empty data |
| `MANUFACTURE` sector growth returns no data | Server returns empty | Already handled gracefully |
| `today` broker picks often empty array | Normal market behavior | Already handled, AI prompt notes this |

---

## Impact on Pipeline Output

- `financials_by_symbol`: Now includes `promoter_holding`, `public_holding`, `listed_date`, `sector` from DOM extraction (previously missing or unreliable from Inertia)
- `tearsheet_inertia__{SYM}.json`: Now contains DOM-extracted fields instead of Inertia JSON. Format compatible with compiler. Old `similar_stocks` and `net_profit` fields no longer available.
- `top_accumulation__2_week`: Empty/missing in all outputs. Distribution `2_week` still works.
- `broker_holdings__{SYM}__1_year`: May have fewer trades (`last=2000` instead of 10000), but more likely to succeed than before.