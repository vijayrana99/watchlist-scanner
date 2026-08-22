# NEPSE Intelligence Platform

Stock market analysis system that scrapes broker flow data from [nepsealpha.com](https://nepsealpha.com) and uses AI to rank top turnover stocks by buy opportunity for the Nepal Stock Exchange (NEPSE).

## Prerequisites

- Python 3.10+
- [Playwright](https://playwright.dev/) (Chromium)
- A [nepsealpha.com](https://nepsealpha.com) account
- An [OpenRouter](https://openrouter.ai) API key

## Setup

```bash
git clone <repo-url> watchlist-scanner
cd watchlist-scanner
python3 -m venv venv
source venv/bin/activate
pip install -e .
playwright install chromium
cp .env.example .env   # edit with your credentials
```

## Environment Variables

All configuration lives in `.env` (never committed). Required variables must be set or the program exits with an error.

### Required

| Variable | Description |
|----------|-------------|
| `NEPSE_EMAIL` | nepsealpha.com login email |
| `NEPSE_PASSWORD` | nepsealpha.com password |
| `SASTOSHARE_FSK` | SastoShare FSK token (found in browser DevTools after logging in to nepsealpha.com) |
| `OPENROUTER_API_KEY` | OpenRouter API key |

### Optional

| Variable | Default | Description |
|----------|---------|-------------|
| `OPENROUTER_MODEL` | `openai/gpt-oss-120b` | AI model for main pipeline (any OpenRouter model) |
| `SINGLE_STOCK_MODEL` | (same as OPENROUTER_MODEL) | AI model for single stock analysis (`--stock`) |
| `OPENROUTER_MAX_TOKENS` | `8000` | Max AI response tokens |
| `OPENROUTER_BASE_URL` | `https://openrouter.ai/api/v1` | OpenRouter API base URL |
| `HEADLESS` | `true` | Run browser in headless mode (`true` / `false`) |
| `VIEWPORT_WIDTH` | `1600` | Browser viewport width in pixels |
| `VIEWPORT_HEIGHT` | `900` | Browser viewport height in pixels |
| `PRE_FILTER_TOP_N` | `50` | Top-N candidates for scoring (currently inactive) |
| `WATCHLIST_SIZE` | `10` | Fallback watchlist size |
| `BROKER_HOLDINGS_MAX_SYMBOLS` | `10` | Max symbols for broker holdings fetch |
| `CONCURRENCY_LIMIT` | `3` | Max concurrent API calls |


## CLI Reference

### Entry Point

All analysis runs through a single entry point:

```
python run_analysis.py [OPTIONS]
```

### Arguments

#### `--steps STEP [STEP ...]`

Specify which pipeline steps to run. Omit to run all steps (global fetch → per-stock fetch → compile → AI → output).

**Type:** one or more step names (space-separated)
**Default:** all steps

**Valid step names:**

| Step | Category | Description |
|------|----------|-------------|
| `top-accumulation` | global | Top broker accumulation & distribution (today, 1w, 2w) |
| `broker-picks` | global | Per-broker top buy/sell picks (10 brokers x 5 time ranges) |
| `looser-gainer` | global | Top daily gainers and losers |
| `nepse-index` | global | NEPSE composite index value and change |
| `home-summary` | global | Weekly/monthly gainers, losers, and turnover |
| `promoter-lock` | global | Promoter lock-in expiry data |
| `sector-growth` | global | 3Y/5Y CAGR for 11 NEPSE sectors |
| `broker-holdings` | per-stock | Broker-level holdings (today, week, month, 3m, 1y) |
| `broker-holding-changes` | per-stock | Net broker position changes (1D, 1W, 1M, 6M) |
| `fundamentals` | per-stock | Statistical performance (alpha, beta, sharpe) + tearsheet (EPS, PE, BV, ROE) |
| `price-summary` | per-stock | 30-day price/volume history |
| `stock-financials` | per-stock | Financial statement line items (last fiscal year) |
| `financials-menu` | per-stock | Available fiscal years per stock |
| `compile` | meta | Consolidate existing compacts into compiled.json (no API calls, no AI) |
| `ai` | meta | Run AI analysis on compiled.json |

**Examples:**

```bash
# Run the entire pipeline (all steps)
python run_analysis.py

# Run a single step
python run_analysis.py --steps top-accumulation

# Run multiple steps
python run_analysis.py --steps top-accumulation broker-picks looser-gainer

# Run per-stock steps only
python run_analysis.py --steps fundamentals price-summary stock-financials

# Run AI analysis only (uses existing compiled.json for today)
python run_analysis.py --steps ai

# Run compile only (no API calls, no AI)
python run_analysis.py --steps compile

# Run compile + AI together
python run_analysis.py --steps compile ai
```

---

#### `--symbols SYMBOL [SYMBOL ...]`

Override the auto-selected top turnover stocks for per-stock steps. By default, the system picks the top 10 stocks by turnover from the day's data. Use this to target specific symbols instead.

**Type:** one or more stock symbols (space-separated)
**Default:** auto-selected top turnover stocks

**Examples:**

```bash
# Fetch per-stock data for specific symbols
python run_analysis.py --steps price-summary stock-financials --symbols NICA NABIL

# Fetch fundamentals for a single stock
python run_analysis.py --steps fundamentals broker-holdings --symbols API

# Combine with global + per-stock steps
python run_analysis.py --steps top-accumulation price-summary --symbols NICA API NABIL

# Fetch sector growth for specific sectors (instead of all 11)
python run_analysis.py --steps sector-growth --symbols BANKING HYDROPOWER
```

---

#### `--force`

Re-fetch and overwrite all output files even if they already exist for the target date. Without this flag, existing per-call JSON files are reused (skipping API calls for cached steps).

**Type:** boolean flag
**Default:** `False` (uses cached files when available)

**Examples:**

```bash
# Full pipeline, ignoring all cached data
python run_analysis.py --force

# Force re-fetch specific steps
python run_analysis.py --steps top-accumulation broker-picks --force

# Force per-stock re-fetch for specific symbols
python run_analysis.py --steps fundamentals broker-holdings --symbols NICA --force
```

---

#### `--date YYYY-MM-DD`

Target date for reading and writing output files. When omitted, defaults to today's date. Use this to re-analyze past data or compile data from a previous day.

**Type:** date string in ISO format
**Default:** today's date (system clock)

**Examples:**

```bash
# Run AI on data from a specific past date
python run_analysis.py --steps ai --date 2026-05-07

# Compile data from a past date (no API calls)
python run_analysis.py --steps compile --date 2026-05-17

# Full pipeline for a specific date
python run_analysis.py --force --date 2026-05-16

# Re-run AI with --from-compiled on past data
python run_analysis.py --steps ai --from-compiled --date 2026-05-17
```

---

#### `--from-compiled`

Skip compilation and scoring — load `compiled.json` directly for AI analysis. Must be used with `--steps ai` and requires a previously generated `compiled.json` for the target date.

**Type:** boolean flag
**Default:** `False`

**Examples:**

```bash
# Fast AI re-run: skip all fetching/compilation, use existing compiled.json
python run_analysis.py --steps ai --from-compiled

# Re-run AI on past compiled data
python run_analysis.py --steps ai --from-compiled --date 2026-05-17

# Note: --from-compiled without --steps has no effect
```

---

#### `--stock SYMBOL [SYMBOL ...]`

Analyze one or more stocks in depth. Compiles ALL available data for each target symbol (27 data types) into a payload and sends it to AI for a comprehensive research report. Auto-fetches missing per-stock data via browser if not cached. Skips browser if all per-stock data is already cached.

**Type:** one or more stock symbols (comma or space separated)
**Model:** uses `SINGLE_STOCK_MODEL` env var (defaults to `OPENROUTER_MODEL`)
**Output:** `output/single-stock/{SYM}/{SYM}_{DATE}_report.html` + `_report.json` + `_compiled.json`

**Examples:**

```bash
# Deep-dive analysis (uses cache, fetches missing data)
python run_analysis.py --stock AKJCL

# Multiple stocks (space separated)
python run_analysis.py --stock SMHL TAMOR KHPL

# Multiple stocks (comma separated)
python run_analysis.py --stock SMHL,TAMOR,KHPL

# Batch of 9 stocks with force re-fetch
python run_analysis.py --stock PROFL ADBL RLFL GUFL NIL MLBL SCB KSBBL --force
```

**AI Report includes:**
- Verdict (BUY/HOLD/SELL) with confidence, target price, stop loss
- Broker flow analysis (all 5 ranges, flow summary, accumulation/distribution)
- Price & technical analysis (8-period performance, 52-week position)
- Fundamental analysis (35+ fields: PE, ROE, EPS, alpha/beta, RSI, MACD, dividend yield, F-Score, Z-Score, etc.)
- Broker holding changes (8 periods: 1D/1W/1M/6M buyers + sellers with full broker lists)
- Full financial statements (stock_financials with latest 3 fiscal years)
- Trader volume sentiment (1D/1W/1M/3M buy/sell depth with ratios)
- Dividend history
- Risk factors and catalysts
- 1,200+ word deep dive report (7 sections)

**Progress logging:**
```
[1/5] Checking cache...
[2/5] Data: 26/36 — per-stock cached, skip fetch
[3/5] Compiling payload...
[4/5] Calling AI...
[5/5] Saving reports...
```

---

### Common Patterns

```bash
# Full daily run (all data fresh)
python run_analysis.py --force

# Quick AI-only from existing data
python run_analysis.py --steps ai --from-compiled

# Rebuild compiled.json and re-run AI
python run_analysis.py --steps compile ai --date 2026-05-17

# Deep-dive into specific stocks
python run_analysis.py --steps fundamentals stock-financials broker-holdings broker-holding-changes --symbols NICA API

# Single stock deep analysis (full report)
python run_analysis.py --stock AKJCL

# Just the market overview (no per-stock fetches)
python run_analysis.py --steps top-accumulation looser-gainer home-summary nepse-index

# Fetch only, no AI
python run_analysis.py --steps top-accumulation broker-picks looser-gainer
```


## Single Stock Deep Dive

The `--stock` flag generates a comprehensive research report for any NEPSE stock. It compiles all 27 available data types into one payload and sends it to AI for analysis.

```
python run_analysis.py --stock SYMBOL [--date YYYY-MM-DD] [--force] [--compile-only] [--from-compiled]
```

### Data Included (27 data types)

| Category | Data Types |
|----------|-----------|
| Fundamentals | stock_fundamentals, tearsheet_inertia, financials_menu |
| Broker Holdings | 5 ranges (today/week/month/3m/1y) + flow_summary + flow_summary_week |
| Broker Flow | broker_holding_changes (1D/1W/1M/6M) |
| Price Data | price_summary (30 days), price_performance (8 periods) + sector/NEPSE comparison |
| Financial Statements | stock_financials (full fiscal year data) |
| Market Context | NEPSE index, home_summary snapshot, top gainers/losers |
| Sentiment | trader_volume_sentiment (1D/1W/1M/3M) |
| Events | promoter_lock, dividend_history |

### Fields Extracted (41 sent to AI)

**From tearsheet DOM text (19 fields):**
`market_cap`, `sector`, `listed_date`, `promoter_holding`, `public_holding`, `fiscal_year`, `qoq_growth`, `yoy_growth`, `book_value`, `eps`, `roe`, `pe`, `pb`, `ltp`, `shares_outstanding`, `per_mw_cost`, `installed_capacity_mw`, `normal_payback_years`, `discounted_payback_years`

**From `/ajax/signals` API (22 fields):**
`rsi_14`, `macd`, `pbv`, `dividend_yield`, `debt_to_equity`, `mfi_14`, `stochastic_14`, `percent_b`, `price_relative_strength`, `alpha_annualized`, `beta_3_month`, `sharpe_ratio`, `value_at_risk_95_percent`, `payout_ratio`, `yield_1_year`, `qoq_earnings_growth`, `yoy_earnings_growth`, `distance_from_graham_number`, `all_time_high`, `all_time_low`, `volatility_50_day`, `last_traded_price`

### HTML Report Sections

| Section | Content |
|---------|---------|
| Verdict Bar | BUY/HOLD/SELL with confidence, target, stop, horizon |
| Executive Summary | 3-4 sentence AI overview with key drivers |
| Key Metrics | Row 1: Trader-critical (LTP, Day Change, Turnover, Support, Resistance, RSI, MACD) · Row 2: Fundamental context (P/E, EPS, D/E, YoY EPS) |
| All Extracted Data | 2-column card grid (3 per row on wide screens). Groups: Company Profile, Market & Trading, Valuation, Profitability, Growth, Hydropower Operating Metrics, Technical Indicators, Risk & Volatility, Rankings & Scores, 52-Week Range |
| Broker Flow Analysis | Week range + Month range snap cards, AI analysis, tabbed broker holdings (Week/Month/3M/1Y) |
| Price Analysis | Momentum/Volume/Support/Resistance cards, price performance bars, sector/NEPSE comparison table |
| Fundamental Analysis | Valuation/Profitability/Growth rating cards with AI analysis |
| Risk Factors | Severity-coded cards |
| Catalysts | Impact-coded cards with timeframe |
| Deep Dive Report | 7-section markdown rendered to HTML |

### CLI Flags for Single Stock

| Flag | Description |
|------|-------------|
| `--force` | Re-fetch all per-stock data + global context via browser |
| `--compile-only` | Compile from cache only (skip AI). Saves `_compiled.json`. |
| `--from-compiled` | Load cached `_compiled.json` and run AI only. Use to re-run AI without re-fetching. |

### Extractable Fields by Source

| Source | Fields | Status |
|--------|--------|--------|
| DOM text (via Playwright) | 19 fields incl. hydropower | ✅ Working |
| Signals API (`/ajax/signals/{SYM}`) | 22 fields | ✅ Working |
| Price comparison API | Stock vs sector vs NEPSE | ✅ Working |
| Inertia JSON (`X-Inertia` AJAX) | f_score, z_score, g_score, value_rank, growth_rank, price_relative | ❌ Cloudflare blocked |
| Company profile (Inertia) | website, CEO, BODs, company description | ❌ Cloudflare blocked |

### Hydropower-Specific Fields

Extracted from tearsheet DOM text using regex patterns:

| Field | Regex Pattern | Example |
|-------|---------------|---------|
| `per_mw_cost` | `(?:Per MW Cost\|Cost/MW)[:\s]*([\d.]+)\s*Cr` | 18.97 Cr. |
| `installed_capacity_mw` | `Installed Capacity[:\s]+([\d.]+)\s*MW` | 44.00 MW |
| `normal_payback_years` | `Normal Pay(?:back\|\s+Back)[:\s]+([\d.]+)\s*Years?` | 6.28 Years |
| `discounted_payback_years` | `Discounted(?: Pay)?(?:back\|\s+Back)[:\s]+([\d.]+)\s*Years?` | 11.10 Years |

Supports multiple format variants (e.g., "Normal Payback" and "Normal Pay Back").

### Output Files

| File | Location | Description |
|------|----------|-------------|
| `{SYM}_{DATE}_compiled.json` | `output/single-stock/{SYM}/` | Full compiled payload sent to AI |
| `{SYM}_{DATE}_report.json` | `output/single-stock/{SYM}/` | AI analysis + all source data |
| `{SYM}_{DATE}_report.html` | `output/single-stock/{SYM}/` | Interactive research report |
| `index.html` | `output/single-stock/` | Cross-stock dashboard (auto-generated)


## Pipeline Steps Reference

### Global Steps (market-wide data)

| Step | API Endpoint | Data Fetched |
|------|-------------|--------------|
| `top-accumulation` | `/sastoshare/floorsheet/top-accumulation` | Top broker accumulation & distribution for today, 1 week, and 2 week ranges |
| `broker-picks` | `/sastoshare/ajax/floorsheet/broker-picks` | Top 10 brokers' buy/sell picks across 5 time ranges (today, week, month, 3m, 1y) |
| `looser-gainer` | `/sastoshare/home-summary/looser-gainer` | Top daily gainers and top daily losers |
| `nepse-index` | `/sastoshare/home-summary/prices` | NEPSE composite index value, change, and percent change |
| `home-summary` | `/sastoshare/home-summary/weekly-monthly-gain` | Weekly and monthly top gainers, losers, and turnover leaders |
| `promoter-lock` | `/sastoshare/ajax/promoter_lock` | Upcoming promoter share lock-in expirations |
| `sector-growth` | `/sastoshare/tearsheet/filter/growth` | 3-year and 5-year CAGR for all 11 NEPSE sectors |

### Per-Stock Steps (auto-selects top 10 turnover stocks)

| Step | API Endpoint | Data Fetched |
|------|-------------|--------------|
| `broker-holdings` | `/sastoshare/swing-traders/floor-sheet` | Per-symbol broker-level holdings across 5 time ranges (today, week, month, 3m, 1y) |
| `broker-holding-changes` | `/sastoshare/dealers/filter/cumulative` | Per-symbol net broker position changes (1D, 1W, 1M, 6M) |
| `fundamentals` | `/ajax/signals` + `/sastoshare/tearsheet` | Statistical table (alpha, beta, sharpe, std dev, 52w high/low) and tearsheet (EPS, PE, BV, ROE, market cap, sector) |
| `price-summary` | `/sastoshare/tearsheet/filter/price-summary` | 30-day daily price, high/low, volume, turnover history |
| `price-performance` | `/sastoshare/tearsheet/filter/price-performance` | Returns for 1D, 1W, 1M, 3M, 6M, 1Y, 3Y, 5Y |
| `stock-financials` | `/sastoshare/tearsheet/filter/financials` | Financial statement items (revenue, profit, equity, liabilities) for latest fiscal year |
| `financials-menu` | `/ajax/financials-menu` | List of available fiscal years with quarter-end dates |

### Meta Steps

| Step | Description |
|------|-------------|
| `compile` | Reads all per-step compacts from `output/{date}/`, consolidates per-symbol data, and assembles `compiled.json`. Makes no API calls. |
| `ai` | Reads `compiled.json`, builds the AI prompt, calls OpenRouter, parses the ranked watchlist response. Saves `watchlist.json` and generates terminal + HTML output. |


## Output Structure

### File Counts

| Pipeline | Files Written | Description |
|----------|--------------|-------------|
| Full bulk run (10 stocks) | ~284 | 99 global + 170 per-stock + 15 compiled/output |
| Single stock (--force, no cache) | 34 | 13 global + 21 per stock |
| Batch of 10 stocks (--force) | 223 | 13 global + 10 × 21 per stock |
| Single stock (--from-compiled) | 3 | 3 output files + index update |

### Per-date directory (`output/YYYY-MM-DD/`)

```
output/2026-05-17/
├── compiled.json                         # Compact data fed to AI (price_performance excluded)
├── watchlist.json                        # AI response (ranked watchlist)
├── home_summary_compact.json             # Market-wide movers (columnar)
├── top_accumulation_compact.json         # Broker flow aggregation
├── broker_holding_changes_compact.json   # Per-symbol net broker flows
├── broker_holdings_compact.json          # Broker-level holdings
├── broker_picks_compact.json             # Per-broker top picks
├── stock_financials_compact.json         # Last-year financials (all symbols)
├── price_summary_compact.json            # Per-symbol price history
├── promoter_lock_compact.json            # Imminent lock expirations
├── sector_growth_compact.json            # Sector CAGR data
├── looser_gainer_compact.json            # Daily gainers/losers
├── nepse_index_compact.json              # NEPSE index value
├── fundamentals_NICA_compact.json        # Per-symbol intermediates
├── broker_holdings_NICA_compact.json
├── price_summary_NICA.json               # Raw API responses
└── ...
```

### Top-level output

| File / Dir | Description |
|------------|-------------|
| `output/report/watchlist_{date}.json` | AI analysis + full compiled source data per stock |
| `output/report/watchlist_{date}.html` | Interactive Material Design 3 dashboard |
| `output/prompts/ai_prompt_{date}_{time}.json` | Full AI prompt snapshot for inspection |
| `output/{date}/compiled.json` | Full compacted data sent to AI |
| `output/{date}/watchlist.json` | Raw AI response (untouched original) |

### Single Stock output

```
output/single-stock/
├── index.html                         ← Dashboard: all stocks, verdicts, links
├── SMHL/
│   ├── SMHL_{DATE}_compiled.json      ← Full compiled payload sent to AI
│   ├── SMHL_{DATE}_report.json        ← AI analysis + all source data
│   └── SMHL_{DATE}_report.html        ← Interactive research report
├── TAMOR/
│   └── ...
└── ... (one subdirectory per stock)
```


## How It Works

1. **Authenticate** — Playwright logs into nepsealpha.com, captures the FSK token, and handles Cloudflare Turnstile challenges.
2. **Fetch global** — Fetches all global steps concurrently (semaphore-limited to `CONCURRENCY_LIMIT`).
3. **Fetch per-stock** — Auto-selects top turnover stocks (or uses `--symbols`), then fetches per-stock deep data concurrently.
4. **Compact** — Each API response is immediately compiled to a columnar format (`{schema, columns, data}`), reducing size by 70-90%.
5. **Compile** — All compacts are consolidated and assembled into `compiled.json` — top turnover stocks with full broker flow, fundamentals, and financial data.
6. **AI ranking** — OpenRouter receives the top stocks with broker flow as primary signal. Returns a ranked watchlist of 1-10 with buy direction, confidence scores, and reasoning.
7. **Output** — Terminal display (rich-formatted tables), JSON file, and HTML report.

**Single stock mode** (`--stock SYMBOL`): Skips the full pipeline. Compiles all 36 available data types for the target symbol from cache, sends to AI with a specialized research prompt, and generates a comprehensive report (JSON + HTML).


## Project Structure

```
watchlist-scanner/
├── run_analysis.py            # Entry point — full pipeline + single stock orchestrator
├── config.py                  # .env vars, API URLs, endpoints, thresholds
├── login.py                   # Playwright browser auth + Cloudflare Turnstile bypass
├── fetcher.py                 # 14+ API endpoint functions + concurrent fetch orchestrators
├── prompt_builder.py          # Builds AI user message from compiled.json
├── system_prompt.py           # AI system prompt (broker-flow-first ranking rules)
├── system_prompt_single.py    # AI system prompt (single stock deep dive)
├── ai_client.py               # OpenRouter API client with JSON extraction/retry
├── output.py                  # Terminal (rich) + JSON + HTML output
├── output_manager.py          # Per-call persistence + compact compilers
├── compiler.py                # Main pipeline: reads compacts → compiled.json
├── single_stock_compiler.py   # Single stock: compiles 27 data types + flow computation
├── single_stock_report.py     # HTML report generation (card layout + update_index)
├── consolidator.py            # Merges per-symbol compacts → unified compacts
├── enricher.py                # Attaches full source data from compiled.json to AI response
├── html_report.py             # Generates interactive dashboard HTML from enriched JSON
├── dashboard_sample.html      # Material Design 3 dashboard template (design reference)
├── scorer.py                  # Scoring engine (inactive — commented out)
├── history.py                 # Historical comparison across past sessions (inactive)
├── session_store.py           # Session persistence (save/load/cleanup)
├── verifier.py                # Stage 3 AI verification pass (inactive)
├── output_validator.py        # Post-parse validation of AI output (inactive)
├── logger.py                  # Structured logging to console + nepse.log
├── data/
│   └── broker_registry.json   # 89 broker IDs → firm names
├── docs/                      # API documentation and implementation plans
├── sessions/                  # Browser session snapshots
├── output/                    # Generated reports + per-call JSON
│   ├── {date}/                # Raw data + compacts (~277 files per full run)
│   ├── report/                # Dashboard JSON + HTML (watchlist_{date}.*)
│   ├── single-stock/          # Per-stock deep dive reports
│   │   ├── index.html         # Cross-stock dashboard
│   │   ├── SMHL/              # One subdirectory per stock
│   │   └── ...
│   └── prompts/               # AI prompt snapshots (debug artifacts)
├── .env.example               # Environment variable template
├── pyproject.toml             # Project metadata
└── README.md                  # This file
```

## Disclaimer

Not financial advice. For personal use only. This tool scrapes nepsealpha.com using your own account credentials — you are responsible for complying with that site's Terms of Service and for how you use the data and AI-generated analysis.

## License

[MIT](LICENSE)
