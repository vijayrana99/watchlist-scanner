# Single Stock Deep Dive — Implementation Plan

**Date:** 2026-05-28  
**Status:** ✅ Implemented and verified  
**Author:** AI agent

---

## 1. Overview

A new feature to analyze **any single NEPSE stock** in depth, independent of the top-turnover pipeline. The user specifies a symbol, the system compiles all available data (cached or freshly fetched), sends it to AI, and generates a comprehensive report.

**Key difference from current pipeline:**
- Current: Analyzes top 10 turnover stocks, ranks them, produces watchlist
- New: Analyzes ONE stock in maximum depth, produces a full research report

---

## 2. User Interface

### CLI Usage

```bash
# Full analysis (uses cached data, fetches missing)
python run_analysis.py --stock NICA

# Force fresh fetch (ignore cached data)
python run_analysis.py --stock NICA --force

# Specific date (read from cached data)
python run_analysis.py --stock NICA --date 2026-05-27

# Use existing step syntax
python run_analysis.py --steps single-stock --symbols NICA
```

### Output Files

| File | Location | Description |
|------|----------|-------------|
| `single_stock_{SYM}_{DATE}.json` | `output/enriched/` | Full AI response + source data |
| `single_stock_{SYM}_{DATE}.html` | `output/enriched/` | Interactive HTML report |

---

## 3. Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                    SINGLE STOCK PIPELINE                     │
│                  python run_analysis.py --stock NICA         │
└──────────────────────┬──────────────────────────────────────┘
                       │
                       ▼
            ┌──────────────────────┐
            │  Step 1: Check Cache │
            │  What data exists?   │
            └──────────┬───────────┘
                       │
              ┌────────┴────────┐
              │                 │
              ▼                 ▼
     ┌──────────────┐  ┌──────────────────┐
     │ Data exists  │  │ Data missing     │
     │ → Load it    │  │ → Fetch from API │
     └──────┬───────┘  └──────┬───────────┘
            │                 │
            └────────┬────────┘
                     ▼
            ┌──────────────────────┐
            │  Step 2: Compile     │
            │  Single-stock payload│
            └──────────┬───────────┘
                       │
                       ▼
            ┌──────────────────────┐
            │  Step 3: AI Analysis │
            │  (specialized prompt)│
            └──────────┬───────────┘
                       │
                       ▼
            ┌──────────────────────┐
            │  Step 4: Generate    │
            │  Report (JSON+HTML)  │
            └──────────────────────┘
```

---

## 4. Data Strategy — Check Cache, Then Fetch

### 4.1 Data Checklist Per Symbol

For a given symbol (e.g., `NICA`) and date, the system needs:

| Data Type | Cached File Pattern | Fetcher Function | Required? |
|-----------|-------------------|------------------|-----------|
| Stock fundamentals | `stock_fundamentals__{SYM}.json` | `fetch_stock_fundamentals()` | Yes |
| Tearsheet inertia | `tearsheet_inertia__{SYM}.json` | `fetch_tearsheet_inertia()` | Yes |
| Broker holdings (today) | `broker_holdings__{SYM}__today.json` | `fetch_broker_holdings(sym, "today")` | Yes |
| Broker holdings (week) | `broker_holdings__{SYM}__week.json` | `fetch_broker_holdings(sym, "week")` | Yes |
| Broker holdings (month) | `broker_holdings__{SYM}__month.json` | `fetch_broker_holdings(sym, "month")` | Yes |
| Broker holdings (3_month) | `broker_holdings__{SYM}__3_month.json` | `fetch_broker_holdings(sym, "3_month")` | Yes |
| Broker holdings (1_year) | `broker_holdings__{SYM}__1_year.json` | `fetch_broker_holdings(sym, "1_year")` | Yes |
| Broker holding changes | `broker_holding_changes__{SYM}.json` | `fetch_broker_holding_changes(sym)` | Yes |
| Price summary | `price_summary__{SYM}.json` | `fetch_price_summary(sym)` | Yes |
| Price performance | `price_performance__{SYM}.json` | `fetch_price_performance(sym)` | Yes |
| Stock financials | `stock_financials__{SYM}.json` | `fetch_stock_financials(sym)` | Yes |

### 4.2 Cache Check Logic

```python
def check_stock_data(date_str: str, symbol: str) -> dict:
    """Returns {data_type: (exists: bool, path: Path)} for all per-stock data."""
    results = {}
    for fname_pattern, data_type in DATA_FILES:
        fname = fname_pattern.format(SYM=symbol)
        path = output_manager._date_dir(date_str) / fname
        results[data_type] = {"exists": path.exists(), "path": path}
    return results

def load_or_fetch(date_str: str, symbol: str, force: bool = False) -> dict:
    """Load cached data or fetch fresh, returning all per-stock data."""
    status = check_stock_data(date_str, symbol)
    missing = [k for k, v in status.items() if not v["exists"]]

    if missing and not force:
        logger.info(f"Missing {len(missing)} data types for {symbol}, fetching...")
        # Launch browser, fetch missing data
        ...
    elif force:
        logger.info(f"Force mode — refetching all data for {symbol}")
        # Fetch everything
        ...
    else:
        logger.info(f"All data cached for {symbol}, loading from disk")

    # Load all data (cached or freshly fetched)
    return load_all_stock_data(date_str, symbol)
```

### 4.3 Global Data (Also Needed)

Single stock analysis also needs market context:

| Data Type | Cached File | Fetcher |
|-----------|------------|---------|
| NEPSE index | `nepse_index__NEPSE.json` | `fetch_nepse_index()` |
| Home summary | `home_summary.json` | `fetch_home_summary()` |
| Gainer/loser | `looser_gainer__gainer.json` | `fetch_looser_gainer()` |
| Top accumulation (today) | `top_accumulation__today.json` | `fetch_top_accumulation("today")` |
| Top distribution (today) | `top_distribution__today.json` | `fetch_top_distribution("today")` |

These are loaded from cache if available, fetched if missing (same check-or-fetch pattern).

---

## 5. Single-Stock Payload Builder

### 5.1 New Module: `single_stock_compiler.py`

```python
def compile_single_stock(date_str: str, symbol: str) -> dict:
    """Build a complete analysis payload for a single stock."""

    # Load global market data
    nepse_index, nepse_chg, nepse_chg_pts = _load_nepse_context(date_str)
    home_summary = _load_home_summary(date_str)
    top_accumulation = _load_top_accumulation(date_str)
    top_distribution = _load_top_distribution(date_str)
    gainer_loser = _load_gainer_loser(date_str)

    # Load/fetch per-stock data
    fundamentals = _load_fundamentals(date_str, symbol)
    broker_holdings = _load_broker_holdings(date_str, symbol)
    broker_holding_changes = _load_broker_holding_changes(date_str, symbol)
    price_summary = _load_price_summary(date_str, symbol)
    price_performance = _load_price_performance(date_str, symbol)
    stock_financials = _load_stock_financials(date_str, symbol)

    # Compute flow_summary (reuse compiler._compute_flow_summary)
    _compute_flow_summary(broker_holdings)

    # Build payload
    return {
        "meta": {
            "analysis_date": date_str,
            "symbol": symbol,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "data_freshness": _report_freshness(date_str, symbol),
        },
        "market_data": {
            "nepse_index": nepse_index,
            "nepse_change_pct": nepse_chg,
            "nepse_change_pts": nepse_chg_pts,
            "symbol": symbol,
            "sector": fundamentals.get("sector"),
            "financials": fundamentals,
            "broker_holdings": broker_holdings,
            "broker_holding_changes": broker_holding_changes,
            "price_summary": price_summary,
            "price_performance": price_performance,
            "stock_financials": stock_financials,
            "market_snapshot": _extract_symbol_snapshot(home_summary, symbol),
            "top_accumulation": _extract_symbol_accumulation(top_accumulation, symbol),
            "top_distribution": _extract_symbol_distribution(top_distribution, symbol),
            "is_top_gainer": _check_gainer(gainer_loser, symbol),
            "is_top_loser": _check_loser(gainer_loser, symbol),
        },
    }
```

### 5.2 Payload Structure (JSON sent to AI)

```json
{
  "meta": {
    "analysis_date": "2026-05-28",
    "symbol": "NICA",
    "generated_at": "2026-05-28T10:30:00Z",
    "data_freshness": {
      "broker_holdings": "2026-05-28 (today)",
      "price_performance": "2026-05-27 (yesterday)",
      "fundamentals": "2026-05-28 (today)"
    }
  },
  "market_data": {
    "nepse_index": 2758.49,
    "nepse_change_pct": 0.6,
    "nepse_change_pts": 16.38,
    "symbol": "NICA",
    "sector": "Commercial Bank",
    "financials": {
      "eps": 22.5, "pe": 15.4, "book_value": 185.2,
      "roe": 12.1, "market_cap": 45000000000,
      "pb": 1.87, "net_profit": 1200000000,
      "qoq_growth": 5.2, "yoy_growth": 18.3,
      "alpha_annualized": 12.5, "beta_3_month": 0.85,
      "sharpe_ratio": 1.45, "dividend_yield": 8.5
    },
    "broker_holdings": {
      "schema": ["broker", "buy_qty", "buy_avg", "sell_qty", "sell_avg", "hold_qty", "hold_avg", "gain_pct"],
      "ranges": {
        "today": {"ltp": 347, "brokers": [...]},
        "week": {"ltp": 347, "brokers": [...]},
        "month": {"ltp": 347, "brokers": [...]},
        "3_month": {"ltp": 347, "brokers": [...]},
        "1_year": {"ltp": 347, "brokers": [...]}
      },
      "flow_summary": {
        "buying_broker_count": 8,
        "holding_concentration_pct": 25.3,
        "top_holders": [
          {"broker_id": 45, "hold_qty": 500000, "gain_month": 5.2, "gain_1y": 18.3},
          ...
        ],
        "avg_gain_month": 4.8,
        "avg_gain_1y": 12.5
      }
    },
    "broker_holding_changes": {
      "one_day": {"buy": [[...]], "sell": [[...]]},
      "one_week": {"buy": [[...]], "sell": [[...]]},
      "one_month": {"buy": [[...]], "sell": [[...]]},
      "six_month": {"buy": [[...]], "sell": [[...]]}
    },
    "price_summary": [{"date": "2026-05-28", "close": 347, "volume": 150000}, ...],
    "price_performance": {
      "today_return": 1.2, "one_week_return": 3.5,
      "one_month_return": 8.2, "three_month_return": 15.0,
      "six_month_return": 25.0, "one_year_return": 42.0,
      "two_year_return": 85.0, "five_year_return": 200.0
    },
    "stock_financials": {...},
    "market_snapshot": {
      "today": {"last_price": 347, "day_percent_change": 1.2, "session_turnover": 52000000},
      "weekly": {...},
      "monthly": {...}
    },
    "top_accumulation": {"today": {"25": [["NICA", 50000, 12.5]], ...}},
    "top_distribution": {"today": {...}},
    "is_top_gainer": false,
    "is_top_loser": false
  }
}
```

---

## 6. AI System Prompt — Single Stock

### 6.1 New File: `system_prompt_single.py`

A specialized prompt for single stock deep analysis (different from the ranking prompt):

```python
SINGLE_STOCK_SYSTEM_PROMPT = """\
You are a NEPSE institutional equity research analyst. Analyze the single stock provided and return a comprehensive research report.

PARSING RULES
- All data arrays use positional schemas. Check schema arrays first.
- broker_holdings: {ranges: {today/week/month/3_month/1_year: {ltp, brokers: []}}}. Schema: [broker_id, buy_qty, buy_avg, sell_qty, sell_avg, hold_qty, hold_avg, gain_pct].
- flow_summary: Pre-computed. Read directly. gain_month = gain on month position. gain_1y = gain on 1-year cost basis.
- broker_holding_changes: {one_day/one_week/one_month/six_month: {buy: [[broker, net_shares]], sell: [[broker, net_shares]]}}.
- price_performance: Returns for today, 1W, 1M, 3M, 6M, 1Y, 2Y, 5Y.
- financials: All fields may be null if unavailable.

ANALYSIS FRAMEWORK

1. BROKER FLOW ANALYSIS (Primary Signal)
   - Month range: Who is accumulating? Who is distributing?
   - Concentration: Is one broker dominating? (holding_concentration_pct > 30% = high risk)
   - Trend: Compare week vs month vs 3_month — is accumulation accelerating or decelerating?
   - conviction: Are top holders in profit? (gain_1y > 0 = conviction, < 0 = trapped)
   - Flow changes: broker_holding_changes — sudden shifts in net flow

2. PRICE & TECHNICAL
   - Momentum: Compare today vs week vs month returns
   - 52-week position: How far from high/low?
   - Volume: Is today's turnover above average?
   - Price vs broker cost: Is LTP above/below major holders' avg cost?

3. FUNDAMENTALS
   - Valuation: PE vs sector average (PE < 15 = cheap, 15-25 = fair, 25-40 = pricey, > 40 = expensive)
   - Profitability: ROE > 15% = excellent, 10-15% = good, < 10% = weak
   - Growth: YoY growth direction and magnitude
   - Quality: Book value, EPS trend, dividend yield

4. RISK ASSESSMENT
   - Broker concentration risk
   - Valuation risk (high PE + low ROE = danger)
   - Momentum risk (price up but brokers selling = divergence)
   - Supply risk (promoter lock, upcoming events)

OUTPUT FORMAT
Return a single valid JSON object:

{
  "symbol": "NICA",
  "sector": "Commercial Bank",
  "analysis_date": "2026-05-28",

  "verdict": "BUY" | "HOLD" | "SELL",
  "confidence": "High" | "Medium" | "Low",
  "target_price": <number or null>,
  "stop_loss": <number or null>,
  "time_horizon": "Short-term (1-4 weeks)" | "Medium-term (1-3 months)" | "Long-term (3+ months)",

  "executive_summary": "<3-4 sentences: overall view, key drivers, main risk>",

  "broker_flow_analysis": {
    "net_flow_trend": "Accelerating Accumulation" | "Steady Accumulation" | "Mixed" | "Steady Distribution" | "Accelerating Distribution",
    "top_accumulators": [{"broker_id": X, "hold_qty": N, "gain_month": N, "gain_1y": N}],
    "top_distributors": [{"broker_id": X, "hold_qty": N, "gain_month": N, "gain_1y": N}],
    "concentration_risk": "High" | "Medium" | "Low",
    "conviction": "Strong" | "Moderate" | "Weak",
    "analysis": "<2-3 sentences>"
  },

  "price_analysis": {
    "momentum": "Bullish" | "Neutral" | "Bearish",
    "key_levels": {"support": N, "resistance": N},
    "volume_assessment": "Above Average" | "Normal" | "Below Average",
    "analysis": "<2-3 sentences>"
  },

  "fundamental_analysis": {
    "valuation": "Undervalued" | "Fair Value" | "Overvalued",
    "profitability": "Strong" | "Moderate" | "Weak",
    "growth": "Growing" | "Stable" | "Declining",
    "analysis": "<2-3 sentences>"
  },

  "risk_factors": [
    {"factor": "...", "severity": "High" | "Medium" | "Low", "detail": "..."}
  ],

  "catalysts": [
    {"catalyst": "...", "impact": "Positive" | "Negative", "timeframe": "..."}
  ],

  "deep_dive_report": "<Markdown string, minimum 1200 words. Sections: 1. Executive Summary, 2. Broker Flow Deep Dive, 3. Price & Technical Analysis, 4. Fundamental Analysis, 5. Risk Factors, 6. Catalysts & Outlook, 7. Recommendation & Action Plan>"
}

RULES
- flow_summary values are pre-computed. Read directly, do NOT recalculate.
- When citing broker positions: ALWAYS name the range (e.g., "broker 45 holds 500k in month range").
- Never cite 1_year hold_qty as current position — 1_year is cumulative.
- If data is missing for any field, state "data unavailable" — do not fabricate.
- All numeric claims must reference specific data from the input.
- Output ONLY the JSON object. No preamble, no markdown outside the report string.
"""
```

---

## 7. Report Generation

### 7.1 Reuse Existing Infrastructure

The existing `enricher.py` and `html_report.py` can be adapted:

```python
# single_stock_report.py

def build_single_stock_report(compiled: dict, ai_response: dict, date_str: str, symbol: str) -> dict:
    """Build enriched output structure for single stock."""
    return {
        "meta": {
            "analysis_date": date_str,
            "symbol": symbol,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "source": "Single stock deep dive analysis",
        },
        "ai_analysis": ai_response,
        "source_data": compiled["market_data"],
    }

def save_single_stock_html(enriched: dict, date_str: str, symbol: str) -> Path:
    """Generate single-stock HTML report."""
    # Reuse dashboard_sample.html template
    # Inject single stock data as RAW
    # Render single stock card with all sections expanded
    ...
```

### 7.2 HTML Report Structure (Single Stock)

The dashboard template is adapted for single-stock view:

| Section | Content |
|---------|---------|
| Header | Symbol, sector, LTP, day change %, verdict badge |
| Executive Summary | AI's 3-4 sentence overview |
| Verdict Card | BUY/HOLD/SELL, confidence, target price, stop loss, time horizon |
| Broker Flow | Full holdings table (all 5 ranges), flow changes chart |
| Price Analysis | Price performance chart, 52-week range, volume analysis |
| Fundamentals | All financial metrics in grid |
| Risk Factors | Colored severity cards |
| Catalysts | Positive/negative timeline |
| Deep Dive | Full markdown report rendered as HTML |

---

## 8. Implementation Steps

### Phase 1: Core Pipeline (New Files)

| Step | File | Description |
|------|------|-------------|
| 1 | `single_stock_compiler.py` | Check cache, fetch missing, build payload |
| 2 | `system_prompt_single.py` | Specialized single-stock AI prompt |
| 3 | `single_stock_report.py` | Report generation (JSON + HTML) |

### Phase 2: Integration

| Step | File | Change |
|------|------|--------|
| 4 | `run_analysis.py` | Add `--stock` CLI argument, wire into main() |
| 5 | `fetcher.py` | Add `fetch_all_for_symbol()` convenience function |
| 6 | `output_manager.py` | Add single-stock file naming convention |

### Phase 3: UI

| Step | File | Change |
|------|------|--------|
| 7 | `dashboard_sample.html` | Add single-stock view template |
| 8 | `html_report.py` | Add `save_single_stock_report()` function |

---

## 9. File Changes Summary

### New Files (3)

| File | Lines (est) | Purpose |
|------|-------------|---------|
| `single_stock_compiler.py` | ~200 | Cache check, fetch, compile single-stock payload |
| `system_prompt_single.py` | ~120 | Specialized AI system prompt |
| `single_stock_report.py` | ~150 | Report generation |

### Modified Files (4)

| File | Change |
|------|--------|
| `run_analysis.py` | Add `--stock` arg, new execution path in main() |
| `fetcher.py` | Add `fetch_all_for_symbol()` convenience function |
| `output_manager.py` | Add single-stock save/load helpers |
| `dashboard_sample.html` | Add single-stock view (reuse existing components) |

---

## 10. Edge Cases

| Scenario | Handling |
|----------|----------|
| Symbol not found on nepsealpha | Error: "Symbol XYZ not found. Check spelling." |
| No cached data, browser auth fails | Error: "Cannot fetch data — authentication required. Run full pipeline first." |
| Partial data (some cached, some missing) | Fetch missing, use cached. Report freshness in output. |
| AI returns invalid JSON | Retry once, then output error with raw data attached |
| Symbol has no broker holdings data | Report: "No broker flow data available for this symbol" |
| Market is closed / holiday | Use last available cached data, mark as stale |

---

## 11. Token Budget

| Component | Est. Tokens |
|-----------|-------------|
| System prompt | ~800 |
| Market context (NEPSE, home summary) | ~500 |
| Financials | ~200 |
| Broker holdings (5 ranges × 20 brokers) | ~3,000 |
| Broker holding changes (4 periods) | ~800 |
| Price summary (30 days) | ~600 |
| Price performance | ~100 |
| Stock financials | ~400 |
| **Total input** | **~6,400** |
| Expected output | ~2,000 |
| **Total** | **~8,400** |

Well within model limits (GPT-4o: 128K context, GPT-5-nano: ~8K output).
