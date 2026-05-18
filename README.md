# NEPSE Intelligence Platform

Stock market analysis system that scrapes broker flow data from [nepsealpha.com](https://nepsealpha.com) and uses AI to rank top turnover stocks by buy opportunity for the Nepal Stock Exchange (NEPSE).

## Getting Started

### 1. Prerequisites

- Python 3.10+
- [Playwright](https://playwright.dev/) (Chromium)
- A [nepsealpha.com](https://nepsealpha.com) account
- An [OpenRouter](https://openrouter.ai) API key

### 2. Setup

```bash
git clone <repo-url> watchlist-scanner
cd watchlist-scanner
python3 -m venv venv
source venv/bin/activate
pip install -e .
playwright install chromium
cp .env.example .env   # edit with your credentials
```

### 3. Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `NEPSE_EMAIL` | nepsealpha.com login | *(required)* |
| `NEPSE_PASSWORD` | nepsealpha.com password | *(required)* |
| `OPENROUTER_API_KEY` | OpenRouter API key | *(required)* |
| `OPENROUTER_MODEL` | AI model | `minimax/minimax-m2.5:free` |
| `OPENROUTER_MAX_TOKENS` | Max AI response tokens | `8000` |
| `HEADLESS` | Headless browser mode | `true` |
| `PRE_FILTER_TOP_N` | Scorer pre-filter candidates (inactive) | `30` |
| `WATCHLIST_SIZE` | Fallback watchlist size | `20` |
| `BROKER_HOLDINGS_MAX_SYMBOLS` | Broker holdings symbols | `20` |
| `CONCURRENCY_LIMIT` | Max concurrent API calls | `3` |

### 4. CLI Commands

```bash
# Full pipeline (auth → fetch → compile → AI → output)
python run_analysis.py --force

# Compile only (no API calls, no AI)
python run_analysis.py --steps compile --date 2026-05-17

# AI analysis only (uses existing compiled.json)
python run_analysis.py --steps ai --from-compiled --date 2026-05-17

# Single fetch step
python run_analysis.py --steps top-accumulation

# Per-stock steps for specific symbols
python run_analysis.py --steps fundamentals broker-holdings broker-holding-changes --symbols NICA API
```

### 5. Step Names

| Category | Steps |
|----------|-------|
| Global | `top-accumulation`, `broker-picks`, `looser-gainer`, `nepse-index`, `home-summary`, `promoter-lock`, `sector-growth` |
| Per-stock | `broker-holdings`, `broker-holding-changes`, `fundamentals`, `price-summary`, `price-performance`, `stock-financials`, `financials-menu` |
| Other | `compile`, `ai` |

### 6. What Each Step Does

**Global (Tier 1)**

| Step | Endpoint | What it fetches |
|------|----------|-----------------|
| `top-accumulation` | `/floorsheet/top-accumulation` | Top broker buy/sell flows (today, 1w, 2w) |
| `broker-picks` | `/floorsheet/broker-picks` | Per-broker top picks across 5 time ranges |
| `looser-gainer` | `/home-summary/looser-gainer` | Top 20 daily gainers and losers |
| `nepse-index` | `/home-summary/prices` | NEPSE index value and change |
| `home-summary` | `/home-summary/weekly-monthly-gain` | Weekly/monthly movers and turnover |
| `promoter-lock` | `/ajax/promoter_lock` | Promoter lock-in expiry data |
| `sector-growth` | `/tearsheet/filter/growth` | 3Y/5Y CAGR for 11 sectors |

**Per-stock (auto-selects top 20 turnover stocks)**

| Step | Endpoint | What it fetches |
|------|----------|-----------------|
| `fundamentals` | `/ajax/signals/{SYM}` + `/tearsheet/{SYM}` | Alpha, beta, sharpe, 52w high/low, EPS, PE, BV, ROE, market cap |
| `broker-holdings` | `/swing-traders/floor-sheet` | Broker-level holdings (5 time ranges) |
| `broker-holding-changes` | `/dealers/filter/cumulative` | Net broker position changes (1D, 1W, 1M, 6M) |
| `price-summary` | `/tearsheet/filter/price-summary` | 30-day price/volume history |
| `price-performance` | `/tearsheet/filter/price-performance` | 1D through 1Y returns |
| `stock-financials` | `/tearsheet/filter/financials` | Financial statement line items (last year only) |
| `financials-menu` | `/ajax/financials-menu` | Available fiscal years |

## Output

### Per-date directory (`output/YYYY-MM-DD/`)

```
output/2026-05-17/
├── compiled.json                         ← compact data fed to AI
├── watchlist.json                        ← AI response
├── home_summary_compact.json             ← market-wide movers (columnar)
├── top_accumulation_compact.json         ← broker flow aggregation
├── broker_holding_changes_compact.json   ← per-symbol net broker flows
├── broker_holdings_compact.json          ← broker-level holdings
├── stock_financials_compact.json         ← last-year financials
├── broker_picks_compact.json             ← per-broker picks
├── price_summary_compact.json            ← per-symbol price history
├── price_performance_compact.json        ← per-symbol returns
├── promoter_lock_compact.json            ← imminent lock expiries
├── ..._NICA_compact.json                 ← per-symbol intermediates
└── ...__NICA.json                        ← raw API responses
```

### Final output

| File | Description |
|------|-------------|
| `output/watchlist_{date}.json` | AI-ranked watchlist |
| `output/watchlist_{date}.html` | Human-readable HTML report |
| `output/{date}/compiled.json` | Full data sent to AI (compact format) |
| `output/{date}/watchlist.json` | AI response copy |

## How It Works

1. **Authenticate** — Playwright logs into nepsealpha.com, handles Cloudflare Turnstile.
2. **Fetch** — 3 concurrent tiers: global (semaphore=3), broker picks, per-stock deep data.
3. **Compact** — Each API response immediately compiled to columnar format (`{schema, data}`), reducing size ~70-90%.
4. **Compile** — All compacts consolidated and assembled into `compiled.json` — top 20 turnover stocks with full data.
5. **AI** — OpenRouter receives top 20 stocks with price, fundamentals, broker flows, 52-week, financials. Returns ranked watchlist 1-20 with confidence and reasoning.
6. **Output** — Terminal display, JSON, and HTML.

## Project Structure

```
watchlist-scanner/
├── run_analysis.py            # Entry point — full pipeline orchestrator
├── config.py                  # Env vars, URLs, endpoints, thresholds
├── login.py                   # Browser auth + Cloudflare bypass
├── fetcher.py                 # API endpoints + concurrent fetch orchestrators
├── prompt_builder.py          # Builds user message from compiled.json
├── system_prompt.py           # AI system prompt (ranks stocks 1-20)
├── ai_client.py               # OpenRouter API client
├── output.py                  # Terminal + JSON + HTML output
├── output_manager.py          # Per-call persistence + compact compilers
├── compiler.py                # Reads compacts → compiled.json
├── consolidator.py            # Merges per-symbol compacts → unified compacts
├── scorer.py                  # Scoring engine (inactive — commented out)
├── history.py                 # Session history comparison (inactive)
├── session_store.py           # Session persistence
├── logger.py                  # Structured logging
├── data/
│   └── broker_registry.json   # Broker ID → firm name mapping
├── docs/                      # Documentation
├── sessions/                  # Session snapshots
├── output/                    # Generated reports + per-call JSON
├── PRIMER.md                  # Comprehensive documentation
└── README.md                  # This file
```

## Disclaimer

Not financial advice. For personal use only.
