# NEPSE Intelligence Platform

Stock market analysis system that scrapes broker flow data from [nepsealpha.com](https://nepsealpha.com) and uses AI to generate ranked buy/sell watchlists for the Nepal Stock Exchange (NEPSE).

## Getting Started

### 1. Prerequisites

- Python 3.10+
- [Playwright](https://playwright.dev/) (Chromium)
- A [nepsealpha.com](https://nepsealpha.com) account
- An [OpenRouter](https://openrouter.ai) API key (or any OpenAI-compatible key)

### 2. Clone and setup

```bash
git clone <repo-url> watchlist-scanner
cd watchlist-scanner

python3 -m venv venv
source venv/bin/activate
pip install -e .
playwright install chromium
```

### 3. Configure credentials

```bash
cp .env.example .env
```

Edit `.env` with your values:

| Variable | Description | Default |
|----------|-------------|---------|
| `NEPSE_EMAIL` | nepsealpha.com login email | *(required)* |
| `NEPSE_PASSWORD` | nepsealpha.com password | *(required)* |
| `SASTOSHARE_FSK` | SastoShare API key (can be left blank — auto-refreshed after login) | *(optional)* |
| `OPENROUTER_API_KEY` | OpenRouter / OpenAI-compatible API key | *(required)* |
| `OPENROUTER_MODEL` | AI model to use | `minimax/minimax-m2.5:free` |
| `OPENROUTER_MAX_TOKENS` | Max tokens for AI response | `8000` |
| `HEADLESS` | Run browser in headless mode | `true` |
| `PRE_FILTER_TOP_N` | Number of pre-filter candidates | `30` |
| `WATCHLIST_SIZE` | Final watchlist entries | `20` |
| `BROKER_HOLDINGS_MAX_SYMBOLS` | Symbols for broker holdings fetch | `20` |
| `CONCURRENCY_LIMIT` | Max concurrent API connections | `8` |

### 4. Run

```bash
# Full pipeline (auth → fetch → score → AI → output)
python run_analysis.py

# Single step only
python run_analysis.py --steps top-accumulation

# Multiple global steps
python run_analysis.py --steps top-accumulation broker-picks looser-gainer

# All global steps at once
python run_analysis.py --steps top-accumulation broker-picks looser-gainer nepse-index home-summary dividend-history promoter-lock sector-growth

# Per-stock steps for specific symbols
python run_analysis.py --steps fundamentals broker-holdings broker-holding-changes price-summary price-performance stock-financials --symbols NICA NABIL ADBL

# Fresh login (ignores cached session)
rm session.json && python run_analysis.py

# Re-run AI on today's data (no re-fetching)
python run_analysis.py --steps ai

# Re-run AI on a past date
python run_analysis.py --steps ai --date 2026-05-07

# Force re-fetch (ignore cached files)
python run_analysis.py --force
```

### Step names

| Category | Steps |
|----------|-------|
| Global | `top-accumulation`, `broker-picks`, `looser-gainer`, `nepse-index`, `home-summary`, `dividend-history`, `promoter-lock`, `sector-growth` |
| Per-stock | `broker-holdings`, `dealer`, `fundamentals`, `price-summary`, `price-performance`, `stock-financials`, `financials-menu` |
| AI | `ai` |

### What each step does

**Global (Tier 1)**

| Step | Endpoint | What it fetches |
|------|----------|-----------------|
| `top-accumulation` | `/floorsheet/top-accumulation` | Top broker buy/sell flows for today, 1 week, 2 weeks |
| `broker-picks` | `/floorsheet/broker-picks` | Per-broker top buy/sell picks across 5 time ranges |
| `looser-gainer` | `/home-summary/looser-gainer` | Top 20 daily gainers and losers |
| `nepse-index` | `/home-summary/prices` | Current NEPSE index value and change |
| `home-summary` | `/home-summary/weekly-monthly-gain` | Weekly/monthly gainers/losers and turnover |
| `dividend-history` | `/dividend-book/book-trend` | 10-year dividend history for all stocks |
| `promoter-lock` | `/ajax/promoter_lock` | Promoter lock-in expiry data |
| `sector-growth` | `/tearsheet/filter/growth` | 3-year and 5-year CAGR for all stocks across 11 sectors |

**Per-stock (requires `--symbols` or runs after scoring)**

| Step | Endpoint | What it fetches |
|------|----------|-----------------|
| `fundamentals` | `/ajax/signals/{SYM}` + `/tearsheet/{SYM}` | Statistical data (alpha, beta, sharpe, 52w) + financial data (EPS, PE, book value, ROE, market cap) |
| `broker-holdings` | `/swing-traders/floor-sheet` | Broker-level holdings across 5 time ranges |
| `dealer` | `/dealers/filter/cumulative` | Net broker position changes (1D, 1W, 1M, 6M) |
| `price-summary` | `/tearsheet/filter/price-summary` | 30-day price/volume history |
| `price-performance` | `/tearsheet/filter/price-performance` | 1D/1W/1M/3M/6M/1Y returns |
| `stock-financials` | `/tearsheet/filter/financials` | Detailed financial statement line items |
| `financials-menu` | `/ajax/financials-menu` | Available fiscal years dropdown |

## Output

### Per-call JSON (cached)

```
output/2026-05-10/
├── top_accumulation__today.json
├── top_distribution__today.json
├── broker_picks__34__today.json
├── broker_holdings__NICA__today.json
├── stock_fundamentals__NICA.json
├── tearsheet_inertia__NICA.json     ← EPS, PE, book value, ROE, market cap
├── price_summary__NICA.json
├── compiled.json                    ← aggregated AI input
└── watchlist.json                   ← AI output
```

### Final output

| File | Description |
|------|-------------|
| `output/watchlist_YYYY-MM-DD.json` | AI-generated watchlist |
| `output/watchlist_YYYY-MM-DD.html` | Self-contained HTML report |
| `output/pre_ai_payload_YYYY-MM-DD.json` | Full AI input payload |
| `output/pre_ai_payload_YYYY-MM-DD.toon` | TOON archive of full pipeline data |
| `output/ai_input_YYYY-MM-DD.toon` | Compact TOON sent to AI |
| `sessions/session_YYYY-MM-DD_HHMMSS.json` | Full session snapshot |
| `nepse.log` | Application log |

## Project Structure

```
watchlist-scanner/
├── run_analysis.py            # Entry point — orchestrates full pipeline
├── config.py                  # All env vars, URLs, endpoints, thresholds
├── login.py                   # Playwright browser auth + Cloudflare bypass
├── fetcher.py                 # 16 API endpoints + concurrent fetch orchestrators (incl. Inertia tearsheet)
├── scorer.py                  # Pre-filter scoring engine (buy/sell/caution)
├── prompt_builder.py          # Builds system prompt + user message for AI
├── system_prompt.py          # AI system prompt constant
├── ai_client.py               # OpenRouter API client with JSON extraction
├── output.py                  # Terminal (rich) + JSON + HTML output
├── output_manager.py          # Per-call JSON persistence
├── compiler.py                # Aggregates per-call files → compiled.json
├── history.py                 # Historical comparison (past 5 sessions)
├── session_store.py           # Session persistence and cleanup
├── logger.py                  # Structured logging
├── test_ai.py                 # Standalone AI test harness
├── test_api.py                # Quick OpenRouter connectivity test
├── data/
│   └── broker_registry.json   # 89 broker IDs → firm names
├── docs/                      # API endpoint reference + agent build guide
├── sessions/                  # Session snapshots
├── output/                    # Generated reports + per-call JSON
├── PRIMER.md                  # Comprehensive project documentation
└── README.md                  # This file
```

## How It Works

1. **Authenticate** — Playwright logs into nepsealpha.com, handles Cloudflare Turnstile, validates the SastoShare API session.
2. **Fetch** — Data is fetched in three concurrent tiers: global APIs (Tier 1), broker picks (Tier 2), and per-stock deep data (Tier 3). httpx-compatible calls fire simultaneously with a semaphore cap of 8.
3. **Persist** — Every API response is saved individually under `output/YYYY-MM-DD/`, enabling cache-based re-runs.
4. **Score** — A rule-based pre-filter scores all stocks on accumulation, distribution, volume, market position, and historical signals.
5. **Rank** — An AI analyst (OpenRouter) receives a structured payload and returns a ranked watchlist, sell list, and excluded caution stocks with reasoning and risk flags.
6. **Output** — Terminal display (rich), JSON, HTML, and TOON archives are generated.

## Requirements

- Python 3.10+
- [playwright](https://pypi.org/project/playwright/) — browser automation
- [httpx](https://pypi.org/project/httpx/) — async HTTP client
- [openai](https://pypi.org/project/openai/) — OpenRouter / OpenAI client
- [rich](https://pypi.org/project/rich/) — terminal formatting
- [beautifulsoup4](https://pypi.org/project/beautifulsoup4/) — HTML parsing for fundamentals
- [python-dotenv](https://pypi.org/project/python-dotenv/) — .env loading

## Disclaimer

Not financial advice. For personal use only.
