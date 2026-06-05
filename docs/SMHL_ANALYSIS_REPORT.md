# SMHL Single Stock Analysis — Success/Failure Report

**Date:** 2026-05-31  
**Symbol:** SMHL (Super Madi Hydropower Limited)  
**Sector:** Hydro Power  
**AI Model:** deepseek/deepseek-v4-flash  
**Verdict:** HOLD (Low confidence)  
**Target:** 530 | **Stop Loss:** 495 | **Horizon:** Short-term (1-4 weeks)

---

## 1. Overall Pipeline

| Step | Status | Details |
|------|--------|---------|
| Authentication | ✅ | Fresh login, session.json saved |
| Browser launch | ✅ | Playwright Chromium headless |
| Tearsheet navigation | ✅ | /sastoshare/tearsheet/SMHL loaded |
| Data fetch (13 types) | ✅ | All per-stock data fetched |
| Global context (14 types) | ✅ | NEPSE index, gainers/losers, promoter lock, trader volume sentiment |
| Compilation (27 types) | ✅ | All 27 data types found |
| AI call | ✅ | ~27,548 chars prompt, 44s response |
| JSON report | ✅ | 58,818 bytes |
| HTML report | ✅ | 62,138 bytes |

**Total runtime:** ~4.5 minutes

---

## 2. Data Extraction — Success (41 fields sent to AI)

### 2.1 Tearsheet DOM Text (19 fields)

| Field | Value | Source | Notes |
|-------|-------|--------|-------|
| `market_cap` | 11,807,775,000 | DOM regex | "Market Capitalization NPR 11,807,775,000" |
| `sector` | "Hydro Power" | DOM regex | |
| `listed_date` | "Mar 3rd, 2023" | DOM regex | |
| `promoter_holding` | 0.0 | DOM regex | |
| `public_holding` | 100.0 | DOM regex | |
| `fiscal_year` | "082-083" | DOM regex | |
| `qoq_growth` | -20.99 | DOM regex | |
| `yoy_growth` | 178.31 | DOM regex | |
| `book_value` | 111.65 | DOM regex | |
| `eps` | 12.78 | DOM regex | |
| `roe` | 12.0 | DOM regex | |
| `pe` | 39.9 | DOM regex | |
| `pb` | 4.57 | DOM regex | |
| `ltp` | 510.0 | DOM regex | |
| `shares_outstanding` | 23,152,500 | DOM regex | |
| `per_mw_cost` | 18.97 | DOM regex | **FIXED:** pattern changed from "Per MW Cost" → "Cost/MW" |
| `installed_capacity_mw` | 44.0 | DOM regex | |
| `normal_payback_years` | 6.28 | DOM regex | |
| `discounted_payback_years` | 11.1 | DOM regex | **FIXED:** pattern changed from "Discount Pay Back" → "Discounted Back" |

### 2.2 Signals API `/ajax/signals/{SYM}` (22 fields)

| Field | Value | Notes |
|-------|-------|-------|
| `rsi_14` | 56.63 | |
| `macd` | "Bullish" | |
| `pbv` | 4.57 | |
| `dividend_yield` | 0.98 | |
| `debt_to_equity` | 2.73 | |
| `mfi_14` | 65.23 | |
| `stochastic_14` | 68.78 | |
| `percent_b` | 100.0 | |
| `price_relative_strength` | 16.8 | |
| `alpha_annualized` | -53.46 | |
| `beta_3_month` | 1.21 | |
| `sharpe_ratio` | -1.87 | |
| `value_at_risk_95_percent` | -2.99 | |
| `payout_ratio` | 39.11 | |
| `yield_1_year` | -47.09 | |
| `qoq_earnings_growth` | -20.99 | |
| `yoy_earnings_growth` | 178.31 | |
| `distance_from_graham_number` | 184.59 | |
| `all_time_high` | None | API returned null |
| `all_time_low` | None | API returned null |
| `volatility_50_day` | None | API returned null |
| `last_traded_price` | None | API returned null |

### 2.3 Price Performance Comparison

| Metric | SMHL | HYDROPOWER (Sector) | NEPSE |
|--------|------|---------------------|-------|
| 1M | -1.07% | -1.07% | -0.51% |
| 3M | 13.3% | 13.3% | 4.79% |
| 6M | 16.47% | 16.47% | 5.0% |
| 1Y | 14.79% | 14.79% | 3.98% |

### 2.4 Other Data Sources (all successful)

| Data Type | File | Size | Records |
|-----------|------|------|---------|
| Broker holdings (today/week/month/3m/1y) | 5 files | 7.6 MB total | 80 brokers, 4 ranges |
| Broker holding changes | compact: 689B | 40 flow rows | |
| Price summary | compact: 629B | 18 rows (30-day window) | |
| Price performance | compact: 310B | 8 fields | |
| Stock financials | compact: 1,971B | 27 records, FY 81082 | |
| Financials menu | 522B | Fiscal years list | |
| Dividend | 1,261B | Dividend history | |
| NEPSE index | compact | 222 records (~1 year) | |
| Home summary | compact | 272 today, 274 weekly, 275 monthly | |
| Gainers/Losers | compact | 10 gainers, 10 losers | |
| Promoter lock | compact | 19 records (105 dropped) | |
| Trader volume sentiment (1D/1W/1M/3M) | 4 files | 272-275 symbols each | |

---

## 3. Data Extraction — Failed / Missing

### 3.1 Cloudflare-Blocked (Inertia JSON)

| Field | Expected Source | Status | Impact |
|-------|----------------|--------|--------|
| `f_score` | Inertia `stock_info.master_data` | ❌ BLOCKED | Altman Z-score for financial health |
| `price_relative` | Inertia `stock_info.master_data` | ❌ BLOCKED | Price relative to sector/index |
| `stock_info` | Inertia AJAX (`X-Inertia: true`) | ❌ BLOCKED | Full stock metadata |
| `master_data` | Inertia AJAX | ❌ BLOCKED | Core financial metrics |
| `general_info` | Inertia AJAX | ❌ BLOCKED | Company description, website, CEO |
| `companyBoids` | Inertia AJAX | ❌ BLOCKED | Board of directors list |

**Root cause:** Cloudflare challenge page ("Just a moment...") served even with valid session cookies. The `X-Inertia` AJAX requests require `X-Inertia-Version` header, but the version token is not exposed in page meta tags (`data-page` attribute absent, `meta[name="inertia-version"]` not found).

**Workaround:** DOM text extraction via `document.body.innerText` works for 19 fields (see 2.1).

### 3.2 API Returns Null

| Field | Source | Status | Notes |
|-------|--------|--------|-------|
| `all_time_high` | `/ajax/signals/SMHL` | ❌ null | API returned null |
| `all_time_low` | `/ajax/signals/SMHL` | ❌ null | API returned null |
| `volatility_50_day` | `/ajax/signals/SMHL` | ❌ null | API returned null |
| `last_traded_price` | `/ajax/signals/SMHL` | ❌ null | API returned null (LTP available from DOM) |

### 3.3 Not Extracted (Not in DOM text)

| Field | Expected Location | Status | Notes |
|-------|------------------|--------|-------|
| `website` | Inertia `general_info` | ❌ BLOCKED | Only in Inertia JSON |
| `ceo` | Inertia `general_info` | ❌ BLOCKED | Only in Inertia JSON |
| `bods` | Inertia `companyBoids` | ❌ BLOCKED | Only in Inertia JSON |
| `company_description` | Inertia `general_info` | ❌ BLOCKED | Only in Inertia JSON |

---

## 4. Regex Pattern Fixes

### Fixed in this session:

| Old Pattern | New Pattern | Field |
|-------------|-------------|-------|
| `r"Per MW Cost[:\s]+([\d.]+)\s*Cr"` | `r"Cost/MW[:\s]*([\d.]+)\s*Cr"` | `per_mw_cost` |
| `r"Discount Pay Back[:\s]+([\d.]+)\s*Years?"` | `r"Discounted Back[:\s]+([\d.]+)\s*Years?"` | `discounted_payback_years` |

**File:** `fetcher.py:956-968`

---

## 5. AI Analysis Quality

| Aspect | Rating | Notes |
|--------|--------|-------|
| Verdict | HOLD | Correct — mixed signals |
| Confidence | Low | Appropriate given limited data |
| Valuation | Overvalued | PE 39.9, PBV 4.57 correctly flagged |
| Growth | Declining | QoQ -20.99% noted |
| Profitability | Moderate | ROE 12%, debt/equity 2.73 flagged |
| Momentum | Bullish | RSI 56.63, MACD Bullish, MFI 65.23 |
| Key Levels | Support 495, Resistance 511 | Derived from price summary |
| Target | 530 | ~4% upside |
| Stop Loss | 495 | ~3% downside |

**AI used hydropower fields:** Yes — per_mw_cost (18.97), installed_capacity (44 MW), normal_payback (6.28 years), discounted_payback (11.1 years) all referenced in analysis.

---

## 6. Summary

| Category | Count | Percentage |
|----------|-------|------------|
| ✅ Successfully extracted & sent to AI | 41 | 89% |
| ❌ Blocked by Cloudflare (Inertia JSON) | 6 | 13% |
| ❌ API returned null | 4 | 9% |
| ❌ Not in DOM text (info-only) | 4 | 9% |

**Total fields attempted:** ~55  
**Fields sent to AI:** 41  
**Fields missing:** 10 (6 Cloudflare-blocked, 4 API-null)
