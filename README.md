# NEPSE Intelligence Platform

Stock market analysis system using broker flow data and AI to generate buy/sell watchlists.

## Quick Start

### 1. Create `.env` file

```bash
cp .env.example .env
# Edit .env with your credentials
```

Required variables:
- `NEPSE_EMAIL` - nepsealpha.com email
- `NEPSE_PASSWORD` - nepsealpha.com password
- `SASTOSHARE_FSK` - SastoShare API key
- `OPENAI_API_KEY` - OpenAI API key
- `HEADLESS=true` (default) - Run browser headless
- `OPENAI_MODEL=gpt-4o` - Model to use
- `PRE_FILTER_TOP_N=30` - Pre-filter candidates
- `WATCHLIST_SIZE=20` - Final watchlist size

### 2. Install

```bash
python3 -m venv venv
source venv/bin/activate
pip install -e .
playwright install chromium
```

### 3. Run

```bash
python run_analysis.py
```

## Output

- `sessions/session_YYYY-MM-DD_HHMMSS.json` - Full session data
- `output/watchlist_YYYY-MM-DD.json` - AI watchlist JSON
- `output/watchlist_YYYY-MM-DD.html` - HTML report
- `nepse.log` - Application log

## Project Structure

```
.
├── config.py            # Configuration
├── login.py           # Authentication
├── fetcher.py          # API calls
├── scorer.py          # Pre-filter scoring
├── session_store.py   # Session persistence
├── history.py        # Historical comparison
├── prompt_builder.py # AI prompts
├── ai_client.py      # OpenAI integration
├── output.py         # Terminal/file output
└── run_analysis.py   # Entry point
```

## Requirements

- Python 3.10+
- Playwright
- httpx
- openai
- rich

## Disclaimer

Not financial advice. For personal use only.