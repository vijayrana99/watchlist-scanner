# NEPSE Intelligence Platform — Stock Marking Criteria

> **HISTORICAL** — Version 3.0 (2026-05-13). This document described the scorer-based pre-filtering engine. As of 2026-05-17, the scorer is commented out in favor of direct top-20-turnover analysis with AI broker-flow-first ranking. Kept for reference only. See `system_prompt.py` for current AI ranking criteria.
> This document describes every scoring rule, signal, threshold, and risk flag used to mark stocks for the buy watchlist, sell list, and excluded-caution list. All values verified against source code.

---

## Table of Contents

1. [Architecture & Pipeline](#1-architecture--pipeline)
2. [Data Sources](#2-data-sources)
3. [Buy Candidate Scoring](#3-buy-candidate-scoring)
4. [Sell Candidate Scoring](#4-sell-candidate-scoring)
5. [Candidate Selection & Caution Detection](#5-candidate-selection--caution-detection)
6. [Signal History & Trend Labels](#6-signal-history--trend-labels)
7. [Broker Flip Detection](#7-broker-flip-detection)
8. [Market Summary Derivation](#8-market-summary-derivation)
9. [AI Risk Flags](#9-ai-risk-flags)
10. [AI Ranking Rules](#10-ai-ranking-rules)
11. [AI Output Format](#11-ai-output-format)
12. [Financial Fundamental Criteria](#12-financial-fundamental-criteria)
13. [52-Week High Distance](#13-52-week-high-distance)
14. [Configuration Thresholds](#14-configuration-thresholds)
15. [Compact Data Schema Reference](#15-compact-data-schema-reference)
16. [Known Pipeline Gaps](#16-known-pipeline-gaps)
17. [Scoring Example Walkthrough](#17-scoring-example-walkthrough)

---

## 1. Architecture & Pipeline

```
┌─────────────────────────────────────────────────────────────┐
│                    FETCH LAYER                               │
│  fetcher.py (Tier 1: global, Tier 2: broker picks,          │
│  Tier 3: per-stock)                                          │
│  login.py (auth, Cloudflare, stealth)                        │
└──────────────────────────┬──────────────────────────────────┘
                           │ raw API responses
                           ▼
┌─────────────────────────────────────────────────────────────┐
│               OUTPUT MANAGER (intermediate JSON)             │
│  output_manager.py — saves per-API-call .json files           │
│  + compact compilers (broker_picks, holdings, etc.)          │
└──────────────────────────┬──────────────────────────────────┘
                           │ intermediate files
                           ▼
┌─────────────────────────────────────────────────────────────┐
│               CONSOLIDATOR (merged compacts)                 │
│  consolidator.py — merges per-symbol/range compacts into      │
│  13 unified {type}_compact.json files                         │
└──────────────────────────┬──────────────────────────────────┘
                           │ 13 compact files
                           ▼
┌─────────────────────────────────────────────────────────────┐
│               COMPILER (compiled.json)                       │
│  compiler.py — assembles compiled.json for AI input           │
└──────────────────────────┬──────────────────────────────────┘
                           │ compiled.json
                           ▼
┌─────────────────────────────────────────────────────────────┐
│               SCORING ENGINE                                 │
│  scorer.py — numeric pre-filter scores (buy & sell)           │
│  history.py — trend labels, broker flips                     │
└──────────────────────────┬──────────────────────────────────┘
                           │ scored candidates + caution list
                           ▼
┌─────────────────────────────────────────────────────────────┐
│               PROMPT BUILDER + AI                            │
│  prompt_builder.py — constructs JSON payload                 │
│  system_prompt_v3_merged.py — evaluation criteria             │
│  ai_client.py — OpenRouter API call                           │
└─────────────────────────────────────────────────────────────┘
```

Stocks flow through three classification levels:

| Level | Component | Output |
|-------|-----------|--------|
| **Pre-filter** | `scorer.score_buy_candidates()` / `score_sell_candidates()` | Numeric score per stock |
| **Selection** | `scorer.select_candidates()` | Top N buy, top N sell, caution list |
| **AI Analysis** | System prompt rules + LLM | Final watchlist, sell_list, excluded list with per-stock sections |

### 13 Consolidated Compact Types

| # | Compact Type | Source | Description |
|---|-------------|--------|-------------|
| 1 | `top_accumulation` | Tier 1 API | Broker accumulation by range (today, 1_week, 2_week) |
| 2 | `top_distribution` | Tier 1 API | Broker distribution by range |
| 3 | `gainer_loser` | Tier 1 API | Top daily gainers and losers |
| 4 | `nepse_index` | Tier 1 API | NEPSE composite index time series |
| 5 | `home_summary` | Tier 1 API | Weekly, monthly, turnover data |
| 6 | `dividend_history` | Tier 1 API | Historical dividend records |
| 7 | `promoter_lock` | Tier 1 API | Lock-in expiry data |
| 8 | `broker_picks` | Tier 2 API | Top buy/sell picks per broker |
| 9 | `broker_holdings` | Tier 3 API | Per-symbol broker trade data |
| 10 | `broker_holding_changes` | Tier 3 API | Per-symbol dealer net flow |
| 11 | `price_summary` | Tier 3 API | Daily price/volume history |
| 12 | `sector_growth` | Tier 3 API | CAGR data by sector |

---

## 2. Data Sources

### 2.1 Primary API Endpoints

| Data | Endpoint | HTTP Params | Response Format |
|------|----------|-------------|-----------------|
| Top accumulation | `/sastoshare/floorsheet/top-accumulation` | `fsk, range={today\|1_week\|2_week}, type=top-broker-top-purchase` | `{broker_id: [{broker(symbol), qty, percent}]}` |
| Top distribution | `/sastoshare/floorsheet/top-accumulation` | `fsk, range, type=top-broker-top-sales` | Same as accumulation |
| Gainer/Loser | `/sastoshare/home-summary/looser-gainer` | `fsk, filter=all, type={gainer\|looser}, fs=30-17-15` | `[{symbol, _50_d_avg_volume, shares_outstnading, todayprice{}, stock_general_info{}}]` |
| NEPSE Index | `/sastoshare/home-summary/prices` | `fsk, symbol=NEPSE` | `[{time, value}]` |
| Home Summary | `/sastoshare/home-summary/weekly-monthly-gain` | `fsk` | `{weekly:[], monthly:[], turnover_daily:[], ...}` (7 sub-arrays) |
| Broker Picks | `/sastoshare/ajax/floorsheet/broker-picks` | `fsk, broker={id}, selectedDateType={range}` | `[{symbol, buy_qty, buy_amount, sell_qty, sell_amount, close, chg}]` |
| Broker Holdings | `/sastoshare/swing-traders/floor-sheet` | `fsk, symbol={sym}, selectedDateType={range}, last=10000` | `{ltp, floor_sheet: [{a, b, s, q, date}]}` |
| Dealer Cumulative | `/sastoshare/dealers/filter/cumulative` | `fsk, symbol={sym}` | `{symbol: {one_day[], one_day_asc[], ...}}` |
| Stock Fundamentals | `/ajax/signals/{symbol}` | `fsk` | `{html: "..."}` (parsed for alpha, beta, sharpe, 52w, LTP) |
| Tearsheet (Inertia) | `/sastoshare/tearsheet/{symbol}` | `xs={random}` + `X-Inertia, X-Inertia-Version` headers | `{props: {stock_info, scoreBoard, ...}}` |
| Dividend History | `/sastoshare/dividend-book/book-trend` | `xs={random}` + inertia headers | `[{symbol, fiscal_year, bonus, cash, total, payout_ratio, yoy_growth, calc_date}]` |
| Promoter Lock | `/sastoshare/ajax/promoter_lock` | `fsk` | `[{symbol, end_of_lock_period, promoter_holding, ...}]` |
| Price Summary | `/sastoshare/tearsheet/filter/price-summary` | `fsk, symbol={sym}` | `[{close, volume, date}]` |
| Price Performance | `/sastoshare/tearsheet/filter/price-performance` | `fsk, symbol={sym}, sector={sector}` | `{monthly_trend: [{symbol, today_return, one_week_return, ...}]}` |
| Sector Growth | `/sastoshare/tearsheet/filter/growth` | `fsk, symbol={sector}` | `[{symbol, particular, _3yr_cagr, _5yr_cagr}]` |
| Stock Financials | `/sastoshare/tearsheet/filter/financials` | `fsk, symbol={sym}` | `[{sector, symbol, particular, fiscal_year, value}]` |
| Financials Menu | `/ajax/financials-menu/{symbol}` | `chart=none, login=1, fsk` | `{html: "..."}` (parsed for fiscal years) |

### 2.2 Date Ranges

| Category | Available Ranges | Config Key |
|----------|-----------------|------------|
| Accumulation/Distribution | `today`, `1_week`, `2_week` | `CONFIRMED_RANGES` |
| Broker Picks | `today`, `week`, `month`, `3_month`, `1_year` | `BROKER_PICK_RANGES` |
| Broker Holdings | `today`, `week`, `month`, `3_month`, `1_year` | `BROKER_HOLDING_RANGES` |
| Dealer Cumulative | `one_day`, `one_week`, `one_month`, `six_month` | (hardcoded in API) |

### 2.3 Top 10 Broker IDs Tracked

```python
TOP_10_BROKERS = ["58", "42", "34", "45", "57", "49", "17", "39", "38", "48"]
```

### 2.4 Known Sectors

```python
KNOWN_SECTORS = [
    "BANKING", "DEVBANK", "HYDROPOWER", "MANUFACTURE", "FINANCE",
    "LIFEINSU", "NONLIFEINSU", "MICROFINANCE", "HOTELS", "INVESTMENT", "OTHERS",
]
```

---

## 3. Buy Candidate Scoring

**File:** `scorer.py` → `score_buy_candidates()`

Stocks are scored from 0 upward. Each criterion **adds** or **subtracts** points. Final score = sum of all contributions.

### 3.1 Positive Signals

| # | Signal | Points | Condition | Breakdown Key | Code Line |
|---|--------|--------|-----------|---------------|-----------|
| 1 | **Broker accumulation today** | **+5** | Stock appears in today's top accumulation data (any broker) | `accum_today` | 117 |
| 2 | **Multi-broker accumulation bonus** | **+3 per extra broker** | More than 1 broker accumulating the stock today. Formula: `(broker_count - 1) × 3` | `multi_broker_today` | 120–122 |
| 3 | **Accumulation in 1-week window** | **+4** | Stock appears in 1-week accumulation data | `accum_1w` | 129–130 |
| 4 | **Accumulation in 2-week window** | **+3** | Stock appears in 2-week accumulation data | `accum_2w` | 136–138 |
| 5 | **Top volume (turnover)** | **+2** | Symbol appears in `turnover_daily` list | `top_volume` | 143–145 |
| 6 | **Top gainer** | **+2** | Symbol appears in top gainer list | `top_gainers` | 147–149 |
| 7 | **Net buy positive** | **+2** | `buy_qty > sell_qty` for symbol in turnover daily data | `net_buy` | 153–156 |
| 8 | **In previous session** | **+2** | Symbol appeared in the most recent prior session's buy/sell list | `prev_session` | 161–164 |
| 9 | **Appeared in 3+ of last 5 sessions** | **+4** | `sessions_in_last_5 >= 3` from history comparison | `repeat_5sessions` | 165–169 |
| 10 | **Positive EPS** | **+1** | `eps > 0` (from financials, may be None) | `pos_eps` | 193–195 |
| 11 | **Reasonable PE ratio** | **+1** | `0 < pe < 30` (from financials, may be None) | `pe_reasonable` | 196–198 |

**Important notes:**
- Signals 1–4 are **independent** — a stock gets +5 for today AND +4 for 1-week AND +3 for 2-week. They are NOT mutually exclusive.
- Signal 3 (`accum_1w`) is awarded to **any** stock in the 1-week data, even if it was already awarded `accum_today`. There is no deduplication between timeframes.
- Signal 7 (`net_buy`) requires that the symbol exists in the `market_summary_by_symbol` dict AND `buy_qty > sell_qty`.
- Signals 10–11 are only applied when the `financials` dict is provided (not None).

### 3.2 Negative Signals (Penalties)

| # | Penalty | Points | Condition | Breakdown Key | Code Line |
|---|---------|--------|-----------|---------------|-----------|
| 1 | **Also distributed today** | **-5** | Stock appears in today's top distribution data (conflicted signal) | `penalty_dist_today` | 174–177 |
| 2 | **Supply event within 15 days** | **-3** | Corporate event within 15 days | `penalty_supply_15d` | 178–181 |
| 3 | **Upper circuit in last 3 days** | **-2** | Stock hit upper circuit recently | `penalty_upper_circuit` | 182–185 |

**⚠️ Pipeline gap:** Penalties 2 and 3 are **never applied** in the current pipeline. `supply_events_by_symbol` is always `{}` and `upper_circuits` is always `set()`. See [Section 16](#16-known-pipeline-gaps).

### 3.3 Score Calculation Formula

```
BUY_SCORE = +5                               ← accumulation today (if present)
           + (broker_count_today - 1) × 3    ← multi-broker bonus (if > 1)
           + 4                               ← accumulation 1-week (if present)
           + 3                               ← accumulation 2-week (if present)
           + 2                               ← top volume (if in list)
           + 2                               ← top gainer (if in list)
           + 2                               ← net buy positive (if applicable)
           + 2                               ← in previous session (if applicable)
           + 4                               ← 3+ of last 5 sessions (if applicable)
           - 5                               ← penalty: distribution today (if applicable)
           - 3                               ← penalty: supply event 15d (NEVER APPLIED)
           - 2                               ← penalty: upper circuit 3d (NEVER APPLIED)
           + 1                               ← positive EPS (if applicable)
           + 1                               ← PE in 0–30 range (if applicable)
```

**Theoretical maximum buy score** (with all bonuses, no penalties, 10 brokers accumulating):
`5 + 27 + 4 + 3 + 2 + 2 + 2 + 2 + 4 + 1 + 1 = 53`

**Typical high buy score** (2 brokers, all timeframes, volume, fundamentals):
`5 + 3 + 4 + 3 + 2 + 2 + 2 + 2 + 4 + 1 + 1 = 29`

---

## 4. Sell Candidate Scoring

**File:** `scorer.py` → `score_sell_candidates()`

Mirrors the buy scoring but applied to distribution/selling signals.

### 4.1 Positive Sell Signals

| # | Signal | Points | Condition | Breakdown Key | Code Line |
|---|--------|--------|-----------|---------------|-----------|
| 1 | **Broker distribution today** | **+5** | Stock appears in today's top distribution data (any broker) | `dist_today` | 235 |
| 2 | **Multi-broker distribution bonus** | **+3 per extra broker** | More than 1 broker distributing the stock today. Formula: `(seller_count - 1) × 3` | `multi_broker_dist` | 237–240 |
| 3 | **Distribution in 1-week window** | **+4** | Stock appears in 1-week distribution data | `dist_1w` | 245–248 |
| 4 | **Distribution in 2-week window** | **+3** | Stock appears in 2-week distribution data | `dist_2w` | 252–256 |
| 5 | **Top loser** | **+2** | Symbol appears in top loser list | `top_losers` | 259–262 |
| 6 | **Net sell (net buy negative)** | **+2** | `net_positive is False` for symbol in market summary | `net_sell` | 265–268 |
| 7 | **Supply event within 30 days** | **+4** | Corporate event within 30 days | `supply_30d` | 271–274 |
| 8 | **Signal weakening** | **+3** | Historical trend is "Weakening" (appeared 1/5 sessions) | `weakening` | 277–279 |
| 9 | **Negative/zero EPS** | **+1** | `eps <= 0` (note: eps = 0 also triggers this) | `neg_eps` | 287–289 |
| 10 | **High PE ratio** | **+1** | `pe > 50` (note: different threshold from buy's `pe < 30`) | `pe_high` | 290–292 |

**⚠️ Pipeline gap:** Signal 7 (`supply_30d`) is **never applied**. `supply_events_by_symbol` is always `{}`.

**Key differences from buy scoring:**
- PE threshold for sell is **> 50**, while for buy it's **0 < pe < 30**
- Sell scoring has no penalty section — all signals add points
- Sell scoring uses `net_positive is False` (not `not net_positive` — it checks for explicit `False`)
- Signal 6 (`net_sell`) is triggered when `buy_qty <= sell_qty` (not strict less-than)

### 4.2 Sell Score Formula

```
SELL_SCORE = +5                               ← distribution today
           + (seller_count_today - 1) × 3     ← multi-broker dist bonus
           + 4                               ← distribution 1-week
           + 3                               ← distribution 2-week
           + 2                               ← top loser
           + 2                               ← net sell (if applicable)
           + 4                               ← supply event 30d (NEVER APPLIED)
           + 3                               ← signal weakening (if applicable)
           + 1                               ← negative/zero EPS (if applicable)
           + 1                               ← PE > 50 (if applicable)
```

---

## 5. Candidate Selection & Caution Detection

**File:** `scorer.py` → `select_candidates()`

### 5.1 Selection Logic

1. Buy candidates are sorted by `score` descending
2. Sell candidates are sorted by `score` descending
3. **Top N** are selected from each list: `config.PRE_FILTER_TOP_N` (default: **30**)

### 5.2 Caution Symbol Detection

A stock is flagged as **CAUTION** if its symbol appears in **both** the top N buy AND top N sell lists:

```python
caution_symbols = top_buy_symbols & top_sell_symbols  # set intersection
```

**What happens to caution symbols:**
- Removed from `accumulation_candidates` in `prompt_builder.py` (line 88)
- All caution symbols are passed in `caution_symbols[]` to AI
- AI places them in `excluded_caution_stocks[]` only (never in watchlist or sell_list)
- AI risk flag `caution_pre_flagged` is automatically added

### 5.3 StockScore Dataclass Fields

Every scored stock carries these metadata fields:

```python
@dataclass
class StockScore:
    symbol: str
    score: float = 0.0
    signal_type: str = ""           # "buy" or "sell"
    breakdown: dict = field(...)    # {rule_name: points} scoring breakdown
    in_accum_today: bool = False
    in_accum_1w: bool = False
    in_accum_2w: bool = False
    in_dist_today: bool = False
    in_dist_1w: bool = False
    in_dist_2w: bool = False
    broker_count_buying: int = 0
    broker_count_selling: int = 0
    in_top_volume: bool = False
    in_top_gainers: bool = False
    in_top_losers: bool = False
    net_buy_positive: Optional[bool] = None
    in_previous_session: bool = False
    sessions_in_last_5: int = 0
    supply_event_within_15d: bool = False  # NEVER SET (pipeline gap)
    supply_event_within_30d: bool = False  # NEVER SET (pipeline gap)
    upper_circuit_last_3d: bool = False    # NEVER SET (pipeline gap)
```

---

## 6. Signal History & Trend Labels

**File:** `history.py` → `compute_signal_history()`

### 6.1 History Computation

Compares current session candidates (both buy and sell symbols) against the last **5 sessions** (`config.HISTORY_SESSIONS = 5`). For each symbol, counts appearances across sessions.

Looks up symbols in two places per session:
1. `session["output"]["buy_watchlist"]` + `sell_watchlist` (watchlist output)
2. `session["scored_candidates"]["buy"]` + `sell` (raw scored candidates)

### 6.2 Trend Labels

| Appearances (out of 5) | Trend Label | `signal_weakening` | Meaning |
|------------------------|-------------|--------------------|---------|
| 0 | **New** | False | First time appearing — no prior signal history |
| 1 | **Weakening** | **True** | Appeared once — fading, triggers sell bonus |
| 2–3 | **Stable** | False | Consistent moderate presence |
| 4–5 | **Strengthening** | False | Strong, persistent presence across sessions |

### 6.3 Scored Fields from History

| Field | Type | Used By | Effect |
|-------|------|---------|--------|
| `in_previous_session` | bool | Buy scoring | +2 points if True |
| `sessions_in_last_5` | int (0–5) | Buy scoring | +4 points if ≥ 3 |
| `signal_trend` | string | AI analysis | Populates `trend` field in output |
| `previous_rank` | int or None | AI analysis | Previous session rank |
| `signal_weakening` | bool | Sell scoring | +3 points if True |

---

## 7. Broker Flip Detection

**File:** `history.py` → `detect_broker_flips()`

Compares today's accumulation/distribution data against the most recent past session's raw data. Detects position reversals:

| Flip Type | Detection Logic |
|-----------|----------------|
| **Selling → Buying** | Broker `B` was selling symbol `S` yesterday (in `top_distribution[today]`), now buying `S` today (in `top_accumulation[today]`) |
| **Buying → Selling** | Broker `B` was buying symbol `S` yesterday (in `top_accumulation[today]`), now selling `S` today (in `top_distribution[today]`) |

Output: `[{broker_id: str, symbol: str, from: "selling"|"buying", to: "buying"|"selling"}]`

**Note:** Broker flips are informational only (not scored directly). They are logged but not currently passed to the AI prompt.

---

## 8. Market Summary Derivation

**File:** `run_analysis.py` → `_build_market_summary_by_symbol()`

The `market_summary_by_symbol` dict is derived from `raw_data["home_summary"]["turnover_daily"]` (or the top-level `market_summary` field), **not** from a separate API call. Each entry is processed as:

```python
market_summary_by_symbol[symbol] = {
    "ltp": item.get("close") or item.get("ltp"),
    "change_pct": item.get("chg"),
    "volume": item.get("volume") or (buy_qty + sell_qty),
    "buy_qty": buy_qty,
    "sell_qty": sell_qty,
    "net_positive": (buy_qty > sell_qty) if (buy_qty or sell_qty) else None,
}
```

The `net_positive` field determines:
- **Buy scoring:** +2 if `net_positive is True`
- **Sell scoring:** +2 if `net_positive is False`
- **Neither:** if `net_positive is None` (both quantities 0 or missing), no bonus applied

**Important:** `top_volume_symbols` includes ALL symbols from `turnover_daily`, not just top 20.

---

## 9. AI Risk Flags

**File:** `system_prompt_v3_merged.py` → Section 7

These flags are determined by the AI model during analysis, not by the scorer. They are attached to each stock in the AI output. Include ALL that apply.

| # | Flag | Condition | Context |
|---|------|-----------|---------|
| 1 | `conflicted` | In BOTH `accumulation_candidates` AND `sell_candidates_summary`, both scores ≥ 15 | Conflicting broker signals |
| 2 | `caution_pre_flagged` | In `caution_symbols[]` | Pre-filter flagged as conflicted |
| 3 | `distribution_today` | `dist_today === true` | Active distribution today |
| 4 | `distribution_1w` | `dist_1w === true` | Distribution in 1-week window |
| 5 | `distribution_2w` | `dist_2w === true` | Distribution in 2-week window |
| 6 | `multi_broker_distribution` | `multi_broker_dist` key in sell `score_breakdown` | Multiple brokers selling |
| 7 | `multi_broker_accumulation` | `multi_broker_today` key in buy `score_breakdown` | Multiple brokers buying |
| 8 | `penalty_dist_today` | `penalty_dist_today` key (negative value) in buy `score_breakdown` | Conflicting: being bought AND sold |
| 9 | `extended` | `dist_52w_high_pct` not null AND ≤ 5 | Price near 52-week high (within 5%) |
| 10 | `high_sell_score` | `sell_score >= 30` | Elevated distribution pressure |
| 11 | `negative_eps` | `eps` not null AND < 0 | Negative earnings |
| 12 | `high_pe` | `pe` not null AND > 40 | Overvalued (PE > 40) |
| 13 | `no_fundamentals` | `eps` null AND `pe` null | No financial data available |
| 14 | `no_dividend` | `dividend_history_fiscal_years` null AND no dividend_history records | No dividend history |
| 15 | `single_broker_only` | `buyer_count_today == 1` AND single timeframe only | Thin conviction |
| 16 | `weak_signal` | `sessions_5 <= 2` AND `accum_1w` null AND `accum_2w` null | No multi-timeframe confirmation |
| 17 | `no_holdings_data` | No holdings floor_sheet data in any period | Missing trade detail |
| 18 | `no_dealer_data` | No broker_holding_changes data available | Missing dealer flow data |
| 19 | `promoter_lock_ending_soon` | `end_of_lock_period` within 90 days of `analysis_date` | Potential supply overhang |
| 20 | `high_promoter_holding` | `promoter_holding > 0.70` (70%) | Concentration risk |

**Note on PE threshold difference:**
- Scorer uses **pe > 50** for the sell `pe_high` bonus (+1 point)
- AI risk flag uses **pe > 40** for the `high_pe` flag
- This is intentional: the scorer rewards high-PE stocks for selling, while the AI flags them as risky at a lower threshold

---

## 10. AI Ranking Rules

**File:** `system_prompt_v3_merged.py` → Section 4

### 10.1 Buy Watchlist Ranking (up to 8 stocks)

**Rank higher:**
- Multi-timeframe accumulation (today + 1w + 2w)
- `buyer_count_today ≥ 2` (multiple brokers)
- `multi_broker_today` in score_breakdown
- `sessions_5 = 4–5` (strong repeat signal)
- `prev_session = true` (consistent presence)
- Positive dividend trend (growing dividends)
- In weekly/monthly gainers
- In `top_gainers[]`
- Strong broker_holding_changes net buying

**Rank lower:**
- `penalty_dist_today` (conflicted with distribution)
- `dist_52w_high_pct ≤ 5` (extended — near 52-week high)
- Single-timeframe only (today only, no 1w/2w)
- In weekly/monthly losers
- Promoter lock ending within 90 days
- Dealer_cumulative net selling

### 10.2 Sell List Ranking (pure sell, NOT in caution)

**Rank higher:**
- `dist_today + dist_1w + dist_2w` all true
- High `seller_count_today`
- High `multi_broker_dist` score
- In weekly/monthly losers
- Declining dividend trend

### 10.3 Excluded Caution Stocks

All pre-flagged caution symbols. Ranked by **sell_score descending**.

### 10.4 Classification Logic (from system prompt)

1. **Watchlist candidates**: in `accumulation_candidates[]`, never in `caution_symbols`
2. **Caution/excluded**: in `caution_symbols[]` (all also in `sell_candidates_summary`)
3. **Pure sell candidates**: in `sell_candidates_summary[]` NOT in `caution_symbols`

---

## 11. AI Output Format

**File:** `system_prompt_v3_merged.py` → Section 5

The AI returns a single JSON object with three arrays. Each stock entry has 18+ sections:

| Section | Description | Source |
|---------|-------------|--------|
| `rank`, `symbol`, `trend`, `confidence`, `risk_flags`, `reason` | Core identification | AI evaluates |
| `ltp`, `score` | Last traded price and numeric score | `accumulation_candidates[].ltp`, `score` |
| `scoring` | `buy_score`, `sell_score`, `is_buy_candidate`, `is_sell_candidate`, `is_caution_symbol`, `score_breakdown` | Scorer output |
| `price` | `ltp`, `percent_change`, `turn_over_sum`, `week_52_high`, `week_52_low` | `accumulation_candidates` + `top_volume` |
| `fundamental` | `shares_outstanding`, `public_holding_ratio`, `promoter_holding_ratio`, `sector`, `_50_day_avg_volume` | `top_gainers` + `promoter_lock` |
| `accumulation` | `today`, `1_week`, `2_week`, `buyer_count_today`, `sessions_5`, `prev_session` | `accumulation_candidates` |
| `accumulation_from_raw` | Raw accumulation data per broker per timeframe | `raw_snapshot.top_accumulation` |
| `distribution` | `today`, `1_week`, `2_week`, `dist_today`, `dist_1w`, `dist_2w` | `raw_snapshot.top_distribution` |
| `holdings` | Per-period broker holdings with trade data | `raw_snapshot.broker_holdings` |
| `holding_changes` | Per-period net broker positions computed from floor_sheet | Computed from `holdings.floor_sheet` |
| `broker_picks` | Per-broker, per-period picks for this symbol | `raw_snapshot.broker_picks` |
| `broker_holding_changes` | Per-period net dealer flow (buyers and sellers) | `raw_snapshot.broker_holding_changes` |
| `volume` | `daily`, `weekly`, `monthly` turnover data | `top_volume` + `market_summary` |
| `market_position` | `is_top_gainer`, `is_top_loser`, `is_top_volume` + details | `top_gainers`, `top_losers`, `top_volume` |
| `home_summary_presence` | 7 sub-arrays matching check | `market_summary` + `raw_snapshot.home_summary` |
| `dividend_history` | Filtered by symbol | `dividend_history[]` |
| `promoter_lock` | `is_applicable` + full record if found | `raw_snapshot.promoter_lock[]` |
| `events` | Corporate events | `accumulation_candidates[].events` |

---

## 12. Financial Fundamental Criteria

### 12.1 Tearsheet Inertia Fields (preferred)

Extracted from `/sastoshare/tearsheet/{symbol}` via Inertia endpoint.

| Field | Source Path | Used In |
|-------|------------|---------|
| `eps` | `props.scoreBoard.eps` → fallback `props.stock_info.master_data.eps` | Scoring: buy +1 if > 0, sell +1 if <= 0 |
| `pe` | `props.scoreBoard.pe` | Scoring: buy +1 if 0<pe<30, sell +1 if >50 |
| `book_value` | `props.stock_info.master_data.book_value` → fallback `props.scoreBoard.networth` | AI prompt |
| `roe` | `props.scoreBoard.roe` | AI prompt |
| `pb` | `props.scoreBoard.pb` | AI prompt |
| `net_profit` | `props.scoreBoard.net_profit` | AI prompt |
| `qoq_growth` | `props.scoreBoard.qoq_growth` | AI prompt |
| `yoy_growth` | `props.scoreBoard.yoy_growth` | AI prompt |
| `fiscal_year` | `props.scoreBoard.fiscal_year` | AI prompt |
| `market_cap` | `shares_outstnading × ltp` (computed) | AI prompt |
| `ltp` | `props.scoreBoard.ltp` → fallback `props.stock_info.latest_todayprice.today_price` | AI prompt |
| `sector` | `props.stock_info.formatted_sector` | Scoring sector lookup |
| `promoter_holding` | `props.stock_info.general_info.promoter_holding` | Risk flag if > 0.70 |
| `public_holding` | `props.stock_info.general_info.public_holding` | AI prompt |
| `listed_date` | `props.stock_info.general_info.listed_date` | AI prompt |
| `similar_stocks` | `props.similarStocks` | AI prompt |

**Important:** When API returns `null` for nested fields (e.g., `{"master_data": null}`), the code uses `.get(key) or {}` pattern to safely handle None values, preventing AttributeError crashes.

### 12.2 Signal Page (HTML) Fields (fallback)

Extracted from `/ajax/signals/{symbol}` by parsing HTML tables.

| Field | HTML Source | Used In |
|-------|------------|---------|
| `alpha_annualized` | First `<table>` cell[0] | AI prompt |
| `beta_3_month` | cell[1] | AI prompt |
| `sharpe_ratio` | cell[2] | AI prompt |
| `value_at_risk_95_percent` | cell[3] | AI prompt |
| `volatility_50_day` | cell[4] | AI prompt |
| `yield_1_year` | cell[5] | AI prompt |
| `week_52_high` | Regex `NPR.XXX/NPR.XXX` pattern in HTML | Risk flag: `extended` |
| `week_52_low` | Same regex | AI prompt |
| `last_traded_price` | cell[7] | Fallback LTP |
| `all_time_high` | cell[8] | AI prompt |
| `all_time_low` | cell[9] | AI prompt |
| `sector` | Search for "sector" keyword in div/span text | AI prompt (preferred over Inertia) |

### 12.3 Financial Combining Logic

When both signal page and Inertia data exist for a symbol, they are merged with Inertia taking priority for overlapping fields:

```python
# HTML stats fields (unique to signals page)
for k in ("alpha_annualized", "beta_3_month", "sharpe_ratio",
          "value_at_risk_95_percent", "volatility_50_day", "yield_1_year",
          "all_time_high", "all_time_low"):
    v = fund_data.get(k)  # from HTML parser

# Financial fields - Inertia preferred, HTML as fallback
for k in ("eps", "pe", "book_value", "roe", "market_cap"):
    v = inertia_data.get(k) or fund_data.get(k)  # Inertia first

# Inertia-only fields
for k in ("pb", "net_profit", "qoq_growth", "yoy_growth", "fiscal_year"):
    v = inertia_data.get(k)  # not available from HTML
```

---

## 13. 52-Week High Distance

Computed in both `run_analysis.py` and `compiler.py`:

```python
dist_high_pct = round((week_52_high - ltp) / week_52_high * 100, 2)
```

- If `dist_high_pct ≤ 5`: triggers `extended` risk flag (stock near high — limited upside)
- `week_52_high` and `week_52_low` come from the HTML signal page regex, not from Inertia
- If no 52-week data available: `dist_high_pct` remains None, no flag triggered

---

## 14. Configuration Thresholds

**File:** `config.py`

### 14.1 Core Configuration

| Parameter | Default | Description |
|-----------|---------|-------------|
| `PRE_FILTER_TOP_N` | **30** | Top N buy and sell candidates selected by scorer |
| `WATCHLIST_SIZE` | **20** | Reserved for future use (AI output capped at 8 by system prompt) |
| `BROKER_HOLDINGS_MAX_SYMBOLS` | **10** | Max symbols for broker holdings fetch |
| `HISTORY_SESSIONS` | **5** | Number of past sessions compared for signal history |
| `SESSION_RETENTION_DAYS` | **90** | How long past session data is retained |
| `CONCURRENCY_LIMIT` | **8** | Max concurrent API calls via semaphore |
| `TOP_10_BROKERS` | `[58, 42, 34, 45, 57, 49, 17, 39, 38, 48]` | Broker IDs tracked for picks |

### 14.2 AI Model Configuration

| Parameter | Default | Description |
|-----------|---------|-------------|
| `OPENROUTER_MODEL` | `minimax/minimax-m2.5:free` | LLM model for analysis (overridden by `.env`) |
| `OPENROUTER_MAX_TOKENS` | **8000** | Max response tokens |
| `OPENROUTER_API_KEY` | (from `.env`) | API key for OpenRouter |

### 14.3 AI Scoring Thresholds (from system prompt)

| Parameter | Threshold | Meaning |
|-----------|-----------|---------|
| Conflicted score threshold | **≥ 15** on BOTH buy and sell | Triggers `conflicted` risk flag |
| Extended (near 52w high) | **≤ 5%** distance | Triggers `extended` risk flag |
| High sell score | **≥ 30** | Triggers `high_sell_score` risk flag |
| High PE (AI risk flag) | **> 40** | Triggers `high_pe` risk flag |
| High PE (scorer) | **> 50** | Triggers sell `+1` bonus |
| Reasonable PE (scorer) | **0 < pe < 30** | Triggers buy `+1` bonus |
| Negative EPS (AI risk flag) | **< 0** | Triggers `negative_eps` risk flag |
| Negative/zero EPS (scorer) | **≤ 0** | Triggers sell `+1` bonus |
| Positive EPS (scorer) | **> 0** | Triggers buy `+1` bonus |
| High promoter holding | **> 70%** (0.70) | Triggers `high_promoter_holding` risk flag |
| Promoter lock ending soon | **≤ 90 days** | Triggers `promoter_lock_ending_soon` risk flag |
| Weak signal | **sessions_5 ≤ 2 AND no 1w/2w** | Triggers `weak_signal` risk flag |
| Single broker only | **buyer_count == 1 AND single timeframe** | Triggers `single_broker_only` risk flag |

### 14.4 Browser & Auth Configuration

| Parameter | Default | Description |
|-----------|---------|-------------|
| `HEADLESS` | `true` | Run browser in headless mode |
| `VIEWPORT_WIDTH` | `1600` | Browser viewport width |
| `VIEWPORT_HEIGHT` | `900` | Browser viewport height |
| `INERTIA_VERSION` | `4bb971092e7e75558cf16ff447cf0941` | X-Inertia-Version header for API calls |

---

## 15. Compact Data Schema Reference

### 15.1 Accumulation/Distribution Compact

**Files:** `top_accumulation_today_compact.json`, `top_accumulation_1_week_compact.json`, etc.

```json
{
  "schema": ["symbol", "quantity", "percent"],
  "42": [["HFIN", 16335777, 11.64]]
}
```

**Note:** Outer key is the **broker ID** (e.g., "42"). Inner `broker` field contains the **stock symbol** (e.g., "HFIN").

### 15.2 Broker Picks Compact

**File:** `broker_picks_compact.json`

```json
{
  "_meta": {
    "schema": ["symbol", "close_price", "percent_change", "buy_quantity", "buy_amount_k", "sell_quantity", "sell_amount_k"],
    "periods": ["today", "week", "month", "3_month", "1_year"],
    "brokers": ["17", "34", "38", "39", "42", "45", "48", "49", "57", "58"],
    "units": {"quantity": "shares", "amount_k": "NPR in thousands"}
  },
  "brokers": {
    "34": {
      "week": [["NICA", "640.0", 2.56, 50000, 32000, 0, 0]]
    }
  }
}
```

**Note:** `buy_amount` and `sell_amount` are in **NPR thousands**. Each row merges `top_buy` and `top_sell` by symbol.

### 15.3 Broker Holdings Compact (per symbol)

**File:** `broker_holdings_{SYMBOL}_compact.json`

```json
{
  "schema": ["broker", "buy_qty", "buy_avg", "sell_qty", "sell_avg", "hold_qty", "hold_avg", "gain_pct"],
  "ranges": {
    "month": {"ltp": 310, "brokers": [[50, 44307, 308.36, 1150, 309.29, 43157, 308.34, 0.54]]}
  }
}
```

**Derived metrics:**
- `hold_qty = buy_qty - sell_qty` (net positive holding)
- `hold_avg = (buy_val - sell_val) / hold_qty`
- `gain_pct = (ltp - hold_avg) / hold_avg × 100`
- Only brokers with `hold_qty > 0` included
- Sorted by `hold_qty` descending

### 15.4 Dealer Cumulative Compact (per symbol)

**File:** `broker_holding_changes_{SYMBOL}_compact.json`

```json
{
  "meta": {
    "symbol": "NICA",
    "description": "Top 5 broker net flow. Positive = net buy, negative = net sell. Units: shares.",
    "periods": ["one_day", "one_week", "one_month", "six_month"],
    "schema": ["broker", "net_shares"]
  },
  "one_day": [["58", 50000], ["42", -10000]]
}
```

### 15.5 Gainer/Loser Compact

**File:** `gainer_loser_compact.json`

```json
{
  "_s": ["symbol", "avg_50_day_volume", "outstanding_shares", "price", "percent_change", "volume", "public_holding"],
  "gainers": [["JBBL", 500000, 100000000, 354.0, 3.5, 250000, 0.35]],
  "losers": [["SKHEL", 1200000, 50000000, 180.5, -2.3, 180000, 0.45]]
}
```

### 15.6 NEPSE Index Compact

**File:** `nepse_index_compact.json`

```json
{
  "_s": ["date", "index_value"],
  "_note": "Historical NEPSE composite index time series",
  "index_history": [["2026-05-13", 2783.39]]
}
```

### 15.7 Home Summary Compact

**File:** `home_summary_compact.json`

```json
{
  "meta": {
    "trading_date": "2026-05-13",
    "note": "Prices reflect last traded session. Not live.",
    "section_guide": {
      "today": "Last traded day data. percent_change is vs previous trading day close.",
      "weekly": "Rolling 7-day window. previous_price is price at week start.",
      "monthly": "Rolling 30-day window."
    }
  },
  "schema": {
    "today":   ["symbol", "last_price", "day_percent_change", "session_turnover"],
    "weekly":  ["symbol", "last_price", "week_open_price", "week_pct_change", "volume", "period_turnover", "cumulative_turnover"],
    "monthly": ["symbol", "last_price", "month_open_price", "month_pct_change", "volume", "period_turnover", "cumulative_turnover"]
  },
  "today":   [["NICA", 640.0, 2.56, 12500000.0]],
  "weekly":  [...],
  "monthly": [...]
}
```

### 15.8 Dividend History Compact

**File:** `dividend_history_compact.json`

```json
{
  "meta": {
    "description": "Historical dividend data for NEPSE-listed companies. Values are percentages of face value (Rs. 100).",
    "field_notes": {
      "bonus_dividend": "Stock dividend as percentage of face value",
      "cash_dividend": "Cash dividend as percentage of face value",
      "total_dividend": "Sum of bonus and cash dividends",
      "payout_ratio": "Dividend payout ratio (percentage)",
      "year_over_year_growth": "Year-over-year growth of total dividend (percentage)",
      "calculation_date": "Date this record was calculated"
    }
  },
  "schema": ["symbol", "fiscal_year", "bonus_dividend", "cash_dividend", "total_dividend", "payout_ratio", "year_over_year_growth", "calculation_date"],
  "dividend_history": [["NICA", "2080/81", 15.0, 10.0, 25.0, 55.0, 12.5, "2025-12-15"]]
}
```

### 15.9 Promoter Lock Compact

**File:** `promoter_lock_compact.json`

```json
{
  "meta": {
    "description": "NEPSE promoter lock-in expiry data. Holdings are decimal fractions (0.8 = 80%).",
    "field_notes": { "...": "..." }
  },
  "schema": ["symbol", "listed_date", "public_holding", "promoter_holding", "lock_expiry_date", "price_change_before_1_month", "price_change_after_1_month", "mutual_fund_lock_date", "shares_outstanding", "current_close_price", "sector"],
  "promoter_unlock": [["SOHL", "2026-03-12", 0.2, 0.8, "2027-03-12", null, null, null, 100000000, 692.9, "HYDROPOWER"]]
}
```

**Note:** Records with `lock_expiry_date` more than 1 year in the past are **dropped** (filtered during compilation).

### 15.10 Price Summary Compact (per symbol)

**File:** `price_summary_{SYMBOL}_compact.json`

```json
{
  "meta": {
    "symbol": "NICA",
    "description": "Daily price and volume history. Filtered to last 30 trading days.",
    "schema": ["date", "close_price", "volume"]
  },
  "price_history": [["2026-05-13", 640.0, 250000]]
}
```

### 15.11 Price Performance Compact (per symbol)

**File:** `price_performance_{SYMBOL}_compact.json`
**Note:** Fetched and compacted for reference, but **excluded from `compiled.json`** (not sent to AI).

```json
{
  "meta": {
    "symbol": "NICA",
    "description": "Price performance returns for various time periods (%).",
    "schema": ["today_return", "one_week_return", "one_month_return", "three_month_return", "six_month_return", "one_year_return", "two_year_return", "five_year_return"]
  },
  "data": [0.5, 2.1, 5.3, 12.0, 18.5, 35.2, 60.0, 120.5]
}
```

### 15.12 Sector Growth Compact (per sector)

**File:** `sector_growth_{SECTOR}_compact.json`

```json
{
  "meta": {
    "description": "NEPSE BANKING sector financial metric CAGR. Values are decimal growth rates (0.15 = 15% CAGR).",
    "field_notes": {"3yr_cagr": "3-year compound annual growth rate", "5yr_cagr": "5-year compound annual growth rate"},
    "particulars_order": {"1": "Revenue", "2": "NetProfit"},
    "omitted_symbols": ["DEADCO"],
    "omitted_particulars": ["SharePremium"]
  },
  "schema": ["3yr_cagr", "5yr_cagr"],
  "cagr_data": {"NICA": {"Revenue": [0.15, 0.12], "NetProfit": [0.18, 0.14]}}
}
```

---

## 16. Known Pipeline Gaps

| # | Gap | Impact | Status |
|---|-----|--------|--------|
| 1 | **`supply_events_by_symbol` always `{}`** | Supply event penalties (`-3` buy, `+4` sell) never applied | **NOT IMPLEMENTED** — `run_analysis.py` initializes to `{}{}` and never populates |
| 2 | **`upper_circuits` always `set()`** | Upper circuit penalty (`-2`) never applied | **NOT IMPLEMENTED** — `run_analysis.py` initializes to `set()` and never populates |
| 3 | `market_context` always `{}` | No NEPSE index/change in AI input | By design — system prompt instructs AI to never reference it |
| 4 | `raw_snapshot.nepse_index` may be `null` | No index context for AI ranking | Handled gracefully; AI uses compact format instead |
| 5 | Broker picks `today` period often empty | Incomplete intraday broker data | AI uses other periods (`week`, `month`, etc.) |
| 6 | Some symbols lack financial data | `eps`/`pe` null → `no_fundamentals` flag | Scored as 0 bonus (not penalized) by scorer |
| 7 | Sector `MANUFACTURE` may have no growth data | Empty sector growth compact | Compiler logs warning and skips |
| 8 | `top_volume_symbols` includes ALL turnover_daily stocks | Not limited to "top 20" despite function docstring | All ~270 stocks in turnover_daily get the +2 volume bonus |
| 9 | Sell scoring `net_positive` check | Uses `data.get("net_positive") is False` — both `False` and possibly `0` would match | Actually Python `is False` is strict — only `False`, not `0` or `None` |
| 10 | `--from-compiled` fast path | Skips compilation/consolidation/scoring; loads `compiled.json` directly + re-runs scoring | Requires compact-to-dict format conversion for accum/dist arrays and dividend_history |

---

## 17. Scoring Example Walkthrough

### 17.1 Buy Score: JBBL (hypothetical)

```
Accumulation today:     Broker 38 (75,515,746 shares, 12.15%)
                       Broker 17 (20,406,062 shares, 3.33%)
                       → +5 (accum_today) + (2-1)×3 (multi_broker_today) = +8

Accumulation 1-week:    Broker 38 only
                       → +4 (accum_1w)                       = +4

Accumulation 2-week:    Not present
                       → 0

Top volume:             Yes (JBBL in turnover_daily)
                       → +2 (top_volume)                    = +2

Top gainer:             No
                       → 0

Net buy positive:       Yes (buy_qty > sell_qty for JBBL)
                       → +2 (net_buy)                       = +2

Previous session:       Yes (JBBL appeared last session)
                       → +2 (prev_session)                  = +2

Sessions in last 5:     5 appearances
                       → +4 (repeat_5sessions)              = +4

Distribution today:     No
                       → 0

Supply event (15d):     No (pipeline gap — never populated)
                       → 0

Upper circuit (3d):     No (pipeline gap — never populated)
                       → 0

EPS:                    25.0 (positive > 0)
                       → +1 (pos_eps)                       = +1

PE:                     18.5 (0 < 18.5 < 30)
                       → +1 (pe_reasonable)                  = +1

FINAL BUY SCORE = 8 + 4 + 2 + 2 + 2 + 4 + 1 + 1 = 24
```

### 17.2 Sell Score: SKHEL (hypothetical)

```
Distribution today:     Broker 58, Broker 34, Broker 45 (3 sellers)
                       → +5 (dist_today) + (3-1)×3 (multi_broker_dist) = +11

Distribution 1-week:    Yes
                       → +4 (dist_1w)                       = +4

Distribution 2-week:   Yes
                       → +3 (dist_2w)                       = +3

Top loser:              Yes (SKHEL in top losers list)
                       → +2 (top_losers)                    = +2

Net sell:               Yes (net_positive is False for SKHEL)
                       → +2 (net_sell)                      = +2

Supply event (30d):    No (pipeline gap — never populated)
                       → 0

Signal weakening:      Yes (appeared 1/5 sessions)
                       → +3 (weakening)                     = +3

EPS:                   -2.3 (negative/zero)
                       → +1 (neg_eps)                       = +1

PE:                    85.2 (> 50)
                       → +1 (pe_high)                       = +1

FINAL SELL SCORE = 11 + 4 + 3 + 2 + 2 + 3 + 1 + 1 = 27
```

---

*Document verified against `scorer.py`, `history.py`, `config.py`, `system_prompt_v3_merged.py`, `prompt_builder.py`, `run_analysis.py`, `compiler.py`, `output_manager.py`, and `fetcher.py`.*