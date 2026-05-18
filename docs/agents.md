# NEPSE Intelligence Platform — AI Agent Build Guide
## Complete Step-by-Step Implementation Instructions

> **HISTORICAL — this document reflects the original build blueprint (v3.0).**
> As of 2026-05-17 major changes: scorer removed, AI prompt simplified to broker-flow-first ranking, `dealer_cumulative` → `broker_holding_changes`, dual-call AI replaced with single call, `compiled.json` compacted, accumulation/distribution/financial_statements removed from AI pipeline. See `PRIMER.md` changelog and current `system_prompt.py` for up-to-date logic.

---

## AGENT RULES — READ BEFORE WRITING ANY CODE

1. **Never hallucinate API responses.** Endpoints marked `[USER WILL PROVIDE]` must not be implemented until the user shares the exact curl and response. Write stub functions with `raise NotImplementedError` instead.
2. **Never change file names, paths, or function signatures** defined in this document.
3. **Never add dependencies** not listed in this document's dependency sections.
4. **Never store credentials in code.** All credentials come from `.env` only.
5. **Never write synchronous Playwright code.** All Playwright code must use `async/await`.
6. **Never skip error handling.** Every function that calls an external service must have try/except.
7. **Never assume a JSON structure.** Only parse fields explicitly documented here.
8. **Implement exactly one file at a time.** Confirm each file before moving to the next.
9. **When in doubt, ask.** Never guess about the user's intent.
10. **Keep all code inside the project root** `~/nepse_intelligence/` unless explicitly told otherwise.

---

## Table of Contents

1. [Project Structure](#1-project-structure)
2. [Environment Setup](#2-environment-setup)
3. [File: .env](#3-file-env)
4. [File: config.py](#4-file-configpy)
5. [File: logger.py](#5-file-loggerpy)
6. [File: login.py](#6-file-loginpy)
7. [File: fetcher.py](#7-file-fetcherpy)
8. [File: scorer.py](#8-file-scorerpy)
9. [File: session_store.py](#9-file-session_storepy)
10. [File: history.py](#10-file-historypy)
11. [File: prompt_builder.py](#11-file-prompt_builderpy)
12. [File: ai_client.py](#12-file-ai_clientpy)
13. [File: output.py](#13-file-outputpy)
14. [File: run_analysis.py](#14-file-run_analysispy)
15. [Phase Completion Checklist](#15-phase-completion-checklist)
16. [Testing Each Phase](#16-testing-each-phase)
17. [What NOT to Build Yet](#17-what-not-to-build-yet)

---

## 1. Project Structure

Create this exact directory structure. Do not create any additional files or folders.

```
~/nepse_intelligence/
├── .env                        <- credentials only, never committed
├── .gitignore
├── pyproject.toml              <- dependencies
├── config.py                   <- all configuration
├── logger.py                   <- structured logging
├── login.py                    <- authentication (from login.md)
├── fetcher.py                  <- all API calls
├── scorer.py                   <- pre-filter scoring engine
├── session_store.py            <- session JSON read/write
├── history.py                  <- historical session comparison
├── prompt_builder.py           <- constructs AI payload
├── ai_client.py                <- OpenAI API call
├── output.py                   <- terminal + file output
├── run_analysis.py             <- entry point (user runs this)
├── session.json                <- auto-created, never committed
├── sessions/                   <- auto-created directory
│   └── session_YYYY-MM-DD_HHMMSS.json
├── output/                     <- auto-created directory
│   ├── watchlist_YYYY-MM-DD.json
│   └── watchlist_YYYY-MM-DD.html
└── data/
    └── broker_registry.json    <- broker ID to name mapping
```

**Create the directories immediately:**
```bash
mkdir -p ~/nepse_intelligence/sessions
mkdir -p ~/nepse_intelligence/output
mkdir -p ~/nepse_intelligence/data
cd ~/nepse_intelligence
```

---

## 2. Environment Setup

### 2.1 Python Version

Requires Python 3.10 or higher. Verify before proceeding:
```bash
python3 --version
# Must output: Python 3.10.x or higher
```

### 2.2 Virtual Environment

```bash
cd ~/nepse_intelligence
python3 -m venv venv
source venv/bin/activate
```

Every subsequent command in this guide assumes the virtual environment is active.

### 2.3 pyproject.toml

Create this exact file. Do not add any other dependencies:

```toml
[project]
name = "nepse-intelligence"
version = "1.0.0"
requires-python = ">=3.10"
dependencies = [
    "playwright>=1.40.0",
    "python-dotenv>=1.0.0",
    "httpx>=0.27.0",
    "openai>=1.30.0",
    "rich>=13.0.0",
]

[build-system]
requires = ["setuptools"]
build-backend = "setuptools.backends.legacy:build"
```

### 2.4 Install Dependencies

```bash
pip install -e .
playwright install chromium
```

Verify Playwright installed correctly:
```bash
python -c "from playwright.sync_api import sync_playwright; print('OK')"
```

### 2.5 .gitignore

```
.env
session.json
venv/
__pycache__/
*.pyc
*.log
.DS_Store
```

---

## 3. File: .env

The user must create this file manually. The agent must never create or modify it.
Show the user this exact template and instruct them to fill it in:

```bash
# ============================================================
# NEPSE Intelligence Platform - Environment Variables
# NEVER commit this file. It is in .gitignore.
# ============================================================

# --- NepseAlpha Credentials (REQUIRED) ---
NEPSE_EMAIL=your_email@example.com
NEPSE_PASSWORD=your_password_here

# --- SastoShare API Key (REQUIRED) ---
SASTOSHARE_FSK=your_fsk_key_here

# --- OpenAI API Key (REQUIRED) ---
OPENAI_API_KEY=your_openai_key_here

# --- Browser Settings ---
HEADLESS=true
VIEWPORT_WIDTH=1600
VIEWPORT_HEIGHT=900

# --- Analysis Settings ---
OPENAI_MODEL=gpt-4o
OPENAI_MAX_TOKENS=4000
PRE_FILTER_TOP_N=30
WATCHLIST_SIZE=20

# --- Storage Settings ---
SESSION_RETENTION_DAYS=90
```

**Validation the agent must perform before any run:**
```python
# The agent must verify these four variables exist and are non-empty:
# NEPSE_EMAIL, NEPSE_PASSWORD, SASTOSHARE_FSK, OPENAI_API_KEY
# If any are missing, print a clear error and exit immediately.
```

---

## 4. File: config.py

Create this exact file. Do not change variable names. Do not add variables not listed here.

```python
"""
config.py - Central configuration for NEPSE Intelligence Platform.
All values come from .env. Nothing is hardcoded except URLs and defaults.
Source of truth: login.md (authentication) + requirements doc (analysis).
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Load .env from project root
load_dotenv()

# --- Project Paths ---
BASE_DIR = Path(__file__).parent.resolve()
SESSION_FILE = BASE_DIR / "session.json"
SESSIONS_DIR = BASE_DIR / "sessions"
OUTPUT_DIR = BASE_DIR / "output"
DATA_DIR = BASE_DIR / "data"
BROKER_REGISTRY_FILE = DATA_DIR / "broker_registry.json"

# Ensure directories exist
SESSIONS_DIR.mkdir(exist_ok=True)
OUTPUT_DIR.mkdir(exist_ok=True)
DATA_DIR.mkdir(exist_ok=True)

# --- NepseAlpha Credentials ---
EMAIL = os.getenv("NEPSE_EMAIL", "")
PASSWORD = os.getenv("NEPSE_PASSWORD", "")

# --- SastoShare API ---
FSK = os.getenv("SASTOSHARE_FSK", "")

# --- URLs (exact - from login.md) ---
LOGIN_URL = "https://nepsealpha.com/login"
CHART_URL = "https://nepsealpha.com/trading/chart?symbol=NEPSE"
BASE_API_URL = "https://nepsealpha.com"

# --- SastoShare Endpoint Paths ---
# These are the confirmed endpoint paths from the requirements document.
# Do NOT construct full URLs anywhere except fetcher.py.
ENDPOINT_TOP_ACCUMULATION = "/sastoshare/floorsheet/top-accumulation"
ENDPOINT_BROKER_PICKS = "/sastoshare/ajax/floorsheet/broker-picks"
ENDPOINT_BROKER_HOLDINGS = "/sastoshare/swing-traders/floor-sheet"

# The following endpoints are PLACEHOLDERS. Their paths are NOT confirmed.
# They must remain as None until the user provides the exact paths.
ENDPOINT_MARKET_SUMMARY = None        # [USER WILL PROVIDE]
ENDPOINT_TOP_GAINERS = None           # [USER WILL PROVIDE]
ENDPOINT_TOP_LOSERS = None            # [USER WILL PROVIDE]
ENDPOINT_TOP_VOLUME = None            # [USER WILL PROVIDE]
ENDPOINT_NEPSE_INDEX = None           # [USER WILL PROVIDE]
ENDPOINT_52W_HIGH_LOW = None          # [USER WILL PROVIDE]
ENDPOINT_FINANCIALS = None            # [USER WILL PROVIDE]
ENDPOINT_UPCOMING_EVENTS = None       # [USER WILL PROVIDE]

# --- API Date Ranges ---
# These are confirmed from the requirements document.
# Do NOT add any ranges not in this list.
CONFIRMED_RANGES = ["today", "1_week", "2_week"]
# Additional ranges will be added here when user confirms them.

# --- Browser Settings (from login.md) ---
HEADLESS = os.getenv("HEADLESS", "true").lower() == "true"
VIEWPORT_WIDTH = int(os.getenv("VIEWPORT_WIDTH", "1600"))
VIEWPORT_HEIGHT = int(os.getenv("VIEWPORT_HEIGHT", "900"))
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36"
)

# --- OpenAI Settings ---
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o")
OPENAI_MAX_TOKENS = int(os.getenv("OPENAI_MAX_TOKENS", "4000"))

# --- Analysis Settings ---
PRE_FILTER_TOP_N = int(os.getenv("PRE_FILTER_TOP_N", "30"))
WATCHLIST_SIZE = int(os.getenv("WATCHLIST_SIZE", "20"))
HISTORY_SESSIONS = 5
SESSION_RETENTION_DAYS = int(os.getenv("SESSION_RETENTION_DAYS", "90"))

# --- HTTP Request Headers ---
# These are injected into every API request after authentication.
# Do not hardcode cookies here - they are loaded from session.json at runtime.
API_HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "X-Requested-With": "XMLHttpRequest",
    "Referer": "https://nepsealpha.com/sastoshare/floorsheet/top-accumulation",
    "sec-ch-ua": '"Google Chrome";v="147", "Not.A/Brand";v="8", "Chromium";v="147"',
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": '"Linux"',
    "User-Agent": USER_AGENT,
}

# --- Startup Validation ---
def validate_config() -> None:
    """
    Call this at startup. Raises ValueError if any required variable is missing.
    This prevents silent failures from missing credentials.
    """
    required = {
        "NEPSE_EMAIL": EMAIL,
        "NEPSE_PASSWORD": PASSWORD,
        "SASTOSHARE_FSK": FSK,
        "OPENAI_API_KEY": OPENAI_API_KEY,
    }
    missing = [name for name, value in required.items() if not value]
    if missing:
        raise ValueError(
            f"Missing required environment variables: {', '.join(missing)}\n"
            f"Add them to your .env file and try again."
        )
```

---

## 5. File: logger.py

Create this exact file. This is referenced by login.py and every other module.

```python
"""
logger.py - Structured logging for NEPSE Intelligence Platform.
All modules import from here. Never use print() for operational messages.
"""

import logging
import sys
from pathlib import Path

BASE_DIR = Path(__file__).parent.resolve()
LOG_FILE = BASE_DIR / "nepse.log"

_logger = logging.getLogger("nepse")
_logger.setLevel(logging.DEBUG)

_formatter = logging.Formatter(
    fmt="%(asctime)s %(levelname)-8s %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)

_console = logging.StreamHandler(sys.stdout)
_console.setLevel(logging.INFO)
_console.setFormatter(_formatter)

_file = logging.FileHandler(LOG_FILE, encoding="utf-8")
_file.setLevel(logging.DEBUG)
_file.setFormatter(_formatter)

_logger.addHandler(_console)
_logger.addHandler(_file)


def info(msg: str) -> None:
    _logger.info(msg)

def debug(msg: str) -> None:
    _logger.debug(msg)

def warning(msg: str) -> None:
    _logger.warning(msg)

def error(msg: str) -> None:
    _logger.error(msg)

def success(msg: str) -> None:
    """Logs as INFO with a checkmark prefix for visual clarity."""
    _logger.info(f"✓ {msg}")
```

---

## 6. File: login.py

**CRITICAL:** This file is derived exactly from `login.md`. Every function name, every
selector, every URL, every logic branch must match the documentation precisely.
Do not change anything.

```python
"""
login.py - Authentication for nepsealpha.com.
Source of truth: login.md
Do not modify selectors, URLs, or logic without updating login.md first.
"""

import json
from playwright.async_api import BrowserContext, Page

import config
import logger


async def ensure_authenticated(context: BrowserContext, page: Page) -> bool:
    """
    Ensures the browser context is authenticated with nepsealpha.com.
    Attempts session restore first, then performs fresh login if needed.

    Parameters:
        context: Playwright BrowserContext
        page:    Playwright Page

    Returns:
        True if authenticated successfully.

    Raises:
        Exception if fresh login fails.
    """
    session_file = config.SESSION_FILE

    if session_file.exists():
        logger.info("Attempting session restore...")

        # Step 1: Load cookies from session.json
        try:
            with open(session_file, "r") as f:
                cookies = json.load(f)
        except (json.JSONDecodeError, OSError) as e:
            logger.warning(f"Session file is invalid: {e}. Deleting and re-logging in.")
            session_file.unlink(missing_ok=True)
            return await _perform_fresh_login(context, page)

        # Step 2: Add cookies to browser context
        await context.add_cookies(cookies)

        # Step 3: Navigate to protected page
        await page.goto(config.CHART_URL)
        await page.wait_for_load_state("domcontentloaded")

        # Step 4: Check if session is valid - URL check
        current_url = page.url
        if "/login" in current_url:
            logger.warning("Session expired (redirected to /login). Performing fresh login...")
            session_file.unlink(missing_ok=True)
            return await _perform_fresh_login(context, page)

        # Step 5: Check if session is valid - login form visibility
        login_form = await page.query_selector('input[name="email"]')
        if login_form:
            logger.warning("Session expired (login form visible). Performing fresh login...")
            session_file.unlink(missing_ok=True)
            return await _perform_fresh_login(context, page)

        # Step 6: Session is valid
        logger.success("Session restored from disk")
        return True

    # No session file - perform fresh login
    logger.info("No session file found. Performing fresh login...")
    return await _perform_fresh_login(context, page)


async def _perform_fresh_login(context: BrowserContext, page: Page) -> bool:
    """
    Performs a fresh credentials-based login to nepsealpha.com.
    Saves cookies to session.json on success.

    Parameters:
        context: Playwright BrowserContext
        page:    Playwright Page

    Returns:
        True if login successful.

    Raises:
        Exception if login fails.
    """
    logger.info("Performing fresh login...")

    # Step 1: Navigate to login page
    await page.goto(config.LOGIN_URL)

    # Step 2: Wait for login form
    await page.wait_for_selector(
        'input[name="email"], input[type="email"]',
        state="visible",
        timeout=15000
    )
    logger.info("Login form visible")

    # Step 3: Fill credentials from config (which reads from .env)
    await page.fill('input[name="email"], input[type="email"]', config.EMAIL)
    await page.fill('input[name="password"], input[type="password"]', config.PASSWORD)

    # Step 4: Submit form
    await page.click('button[type="submit"]')

    # Step 5: Wait for navigation away from /login
    await page.wait_for_url(
        lambda url: "/login" not in url,
        timeout=15000
    )

    # Step 6: Verify we are not still on login page
    if "/login" in page.url:
        logger.error("Login failed: still on /login after 15 seconds. Check credentials.")
        raise Exception(
            "Login failed: still on /login. Verify NEPSE_EMAIL and NEPSE_PASSWORD in .env"
        )

    # Step 7: Save all cookies to session.json
    cookies = await context.cookies()
    with open(config.SESSION_FILE, "w") as f:
        json.dump(cookies, f, indent=2)

    logger.success("Login successful. Session saved.")
    return True
```

---

## 7. File: fetcher.py

This file handles all HTTP requests to the SastoShare API.

**AGENT RULES FOR THIS FILE:**
- Only implement functions for endpoints that have confirmed paths in `config.py`
- Endpoints where `config.ENDPOINT_X = None` must have stub functions that raise `NotImplementedError`
- Never construct API URLs outside of this file
- Cookies from `session.json` are loaded and injected into every request here
- All requests use the headers defined in `config.API_HEADERS`
- Retry logic: 3 attempts with 5-second gap on any network error or non-200 response

```python
"""
fetcher.py - All SastoShare API calls for NEPSE Intelligence Platform.
Rules:
  - Never construct URLs outside this file.
  - All cookies come from session.json at runtime - never hardcoded.
  - Functions for unconfirmed endpoints raise NotImplementedError.
  - Every function retries up to 3 times on failure.
"""

import json
import asyncio
from typing import Any

import httpx

import config
import logger


def _load_cookies() -> dict[str, str]:
    """
    Loads cookies from session.json and returns them as a simple name->value dict
    suitable for httpx requests.

    Returns:
        dict of cookie name to cookie value.

    Raises:
        FileNotFoundError: if session.json does not exist.
        json.JSONDecodeError: if session.json is corrupted.
    """
    if not config.SESSION_FILE.exists():
        raise FileNotFoundError(
            "session.json not found. Run authentication first."
        )
    with open(config.SESSION_FILE, "r") as f:
        cookies_list = json.load(f)

    # Playwright stores cookies as a list of objects. Convert to name->value dict.
    return {cookie["name"]: cookie["value"] for cookie in cookies_list}


async def _get(path: str, params: dict[str, str]) -> Any:
    """
    Makes a GET request to the NepseAlpha API with retry logic.

    Parameters:
        path:   API endpoint path (e.g. config.ENDPOINT_TOP_ACCUMULATION)
        params: Query parameters dict

    Returns:
        Parsed JSON response (dict or list).

    Raises:
        Exception if all 3 retries fail.
    """
    url = config.BASE_API_URL + path
    cookies = _load_cookies()
    max_retries = 3
    delay = 5  # seconds between retries

    for attempt in range(1, max_retries + 1):
        try:
            async with httpx.AsyncClient(
                headers=config.API_HEADERS,
                cookies=cookies,
                timeout=30.0,
                follow_redirects=True,
            ) as client:
                response = await client.get(url, params=params)

            if response.status_code == 200:
                return response.json()

            if response.status_code in (401, 403):
                logger.warning(
                    f"[{path}] HTTP {response.status_code} - session may have expired. "
                    f"Delete session.json and re-run to force fresh login."
                )
                raise Exception(
                    f"HTTP {response.status_code} on {path}. "
                    f"Delete session.json and re-run."
                )

            logger.warning(
                f"[{path}] Attempt {attempt}/{max_retries} - HTTP {response.status_code}. "
                f"Retrying in {delay}s..."
            )

        except Exception as e:
            if attempt == max_retries:
                logger.error(f"[{path}] All {max_retries} attempts failed: {e}")
                raise
            logger.warning(
                f"[{path}] Attempt {attempt}/{max_retries} failed: {e}. "
                f"Retrying in {delay}s..."
            )

        await asyncio.sleep(delay)

    raise Exception(f"Failed to fetch {path} after {max_retries} attempts.")


# --- Confirmed Endpoints ---

async def fetch_top_accumulation(date_range: str) -> dict:
    """
    Fetches top broker accumulation (purchases) for the given date range.

    Parameters:
        date_range: One of config.CONFIRMED_RANGES ("today", "1_week", "2_week")

    Returns:
        dict keyed by broker ID -> list of {broker, qty, percent}
        Example: {"34": [{"broker": "SOHL", "qty": 19258577, "percent": "10.60 %"}]}

    NOTE on response structure:
        The outer key is the broker NUMBER (e.g. "34").
        The "broker" field inside each list item is the STOCK SYMBOL (e.g. "SOHL").
        This is confirmed from the sample data in the requirements document.
        Do not confuse broker ID (outer key) with stock symbol (inner "broker" field).

    Raises:
        ValueError if date_range is not in config.CONFIRMED_RANGES.
    """
    if date_range not in config.CONFIRMED_RANGES:
        raise ValueError(
            f"Invalid date_range '{date_range}'. "
            f"Must be one of: {config.CONFIRMED_RANGES}"
        )

    logger.debug(f"Fetching top accumulation - range={date_range}")
    params = {
        "fsk": config.FSK,
        "range": date_range,
        "type": "top-broker-top-purchase",
    }
    return await _get(config.ENDPOINT_TOP_ACCUMULATION, params)


async def fetch_top_distribution(date_range: str) -> dict:
    """
    Fetches top broker distribution (sales) for the given date range.

    Parameters:
        date_range: One of config.CONFIRMED_RANGES

    Returns:
        dict keyed by broker ID -> list of {broker, qty, percent}
        Same structure as fetch_top_accumulation but for selling activity.
        The "broker" field inside each item is the STOCK SYMBOL.

    Raises:
        ValueError if date_range is not in config.CONFIRMED_RANGES.
    """
    if date_range not in config.CONFIRMED_RANGES:
        raise ValueError(
            f"Invalid date_range '{date_range}'. "
            f"Must be one of: {config.CONFIRMED_RANGES}"
        )

    logger.debug(f"Fetching top distribution - range={date_range}")
    params = {
        "fsk": config.FSK,
        "range": date_range,
        "type": "top-broker-top-sales",
    }
    return await _get(config.ENDPOINT_TOP_ACCUMULATION, params)


async def fetch_broker_picks(broker_id: str, date_range: str) -> Any:
    """
    Fetches stocks that a specific broker has been active in.

    Parameters:
        broker_id:  Broker ID as string (e.g. "34", "58")
        date_range: "today" or "1_week" (confirm others with user before adding)

    Returns:
        API response - exact structure to be documented by user.
        Do not parse specific fields until response format is confirmed.
    """
    logger.debug(f"Fetching broker picks - broker={broker_id}, range={date_range}")
    params = {
        "fsk": config.FSK,
        "broker": broker_id,
        "selectedDateType": date_range,
    }
    return await _get(config.ENDPOINT_BROKER_PICKS, params)


async def fetch_broker_holdings(symbol: str, date_range: str) -> Any:
    """
    Fetches broker-level holdings for a specific stock.

    Parameters:
        symbol:     Stock ticker (e.g. "ADBL", "NHPC")
        date_range: Date type (e.g. "today")

    Returns:
        API response - exact structure to be documented by user.
    """
    logger.debug(f"Fetching broker holdings - symbol={symbol}, range={date_range}")
    params = {
        "fsk": config.FSK,
        "symbol": symbol,
        "selectedDateType": date_range,
        "last": "10000",
    }
    return await _get(config.ENDPOINT_BROKER_HOLDINGS, params)


# --- Unconfirmed Endpoints - Stubs ---
# The following functions raise NotImplementedError.
# Do NOT implement them until the user provides:
#   1. The exact endpoint path
#   2. The exact query parameters
#   3. A sample JSON response
# When user provides this: update config.py with the path, then implement here.

async def fetch_market_summary() -> Any:
    """[NOT IMPLEMENTED] Fetch LTP, volume, buy/sell qty, change for all stocks."""
    raise NotImplementedError(
        "fetch_market_summary: endpoint not yet provided by user. "
        "Share the curl command and sample response to implement this."
    )

async def fetch_top_gainers() -> Any:
    """[NOT IMPLEMENTED] Fetch top 20 gainers for today."""
    raise NotImplementedError("fetch_top_gainers: endpoint not yet provided by user.")

async def fetch_top_losers() -> Any:
    """[NOT IMPLEMENTED] Fetch top 20 losers for today."""
    raise NotImplementedError("fetch_top_losers: endpoint not yet provided by user.")

async def fetch_top_volume() -> Any:
    """[NOT IMPLEMENTED] Fetch top 20 stocks by volume for today."""
    raise NotImplementedError("fetch_top_volume: endpoint not yet provided by user.")

async def fetch_nepse_index() -> Any:
    """[NOT IMPLEMENTED] Fetch current NEPSE index value and change."""
    raise NotImplementedError("fetch_nepse_index: endpoint not yet provided by user.")

async def fetch_52w_high_low(symbol: str) -> Any:
    """[NOT IMPLEMENTED] Fetch 52-week high and low for a stock."""
    raise NotImplementedError("fetch_52w_high_low: endpoint not yet provided by user.")

async def fetch_financials(symbol: str) -> Any:
    """[NOT IMPLEMENTED] Fetch EPS, PE, book value, ROE for a stock."""
    raise NotImplementedError("fetch_financials: endpoint not yet provided by user.")

async def fetch_upcoming_events() -> Any:
    """[NOT IMPLEMENTED] Fetch upcoming rights, dividends, FPO, lock-in expiries."""
    raise NotImplementedError("fetch_upcoming_events: endpoint not yet provided by user.")
```

---

## 8. File: scorer.py

Pre-filter scoring engine. Reduces all stocks to the top 30 buy and top 30 sell
candidates before calling the AI.

**CRITICAL NOTE ON DATA STRUCTURE:**
The accumulation/distribution API response is keyed by broker ID (outer key).
Inside each broker's list, the `"broker"` field contains the STOCK SYMBOL (ticker).
This is confirmed from the sample response data in the requirements document.

```python
"""
scorer.py - Pre-filter scoring engine.
Scores all stocks from accumulation/distribution data.
Selects top N buy candidates and top N sell candidates.

IMPORTANT: In the API response:
  - Outer key (e.g. "34") = broker NUMBER
  - Inner "broker" field (e.g. "SOHL") = STOCK SYMBOL (ticker)

Scoring rules are from requirements doc v1.0, Section 3.
Do not change scoring weights without updating the requirements doc.
"""

from dataclasses import dataclass, field
from typing import Optional
import config
import logger


@dataclass
class StockScore:
    """Holds the computed score and breakdown for a single stock."""
    symbol: str
    score: float = 0.0
    signal_type: str = ""   # "buy" or "sell"
    breakdown: dict = field(default_factory=dict)

    # Raw signals populated during scoring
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
    supply_event_within_15d: bool = False
    supply_event_within_30d: bool = False
    upper_circuit_last_3d: bool = False


def _extract_stock_brokers(accum_data: dict) -> dict[str, list[str]]:
    """
    Inverts the accumulation/distribution API response.
    Input:  broker_id -> list of {broker (=stock symbol), qty, percent}
    Output: stock_symbol -> list of broker_ids accumulating/distributing it

    Parameters:
        accum_data: Raw API response dict

    Returns:
        Dict mapping stock symbol -> list of broker IDs
    """
    stock_to_brokers: dict[str, list[str]] = {}
    for broker_id, stock_list in accum_data.items():
        if not isinstance(stock_list, list):
            continue
        for entry in stock_list:
            # "broker" field in the response = stock ticker symbol
            symbol = entry.get("broker", "")
            if not symbol:
                continue
            if symbol not in stock_to_brokers:
                stock_to_brokers[symbol] = []
            stock_to_brokers[symbol].append(str(broker_id))
    return stock_to_brokers


def score_buy_candidates(
    accum_today: dict,
    accum_1w: dict,
    accum_2w: dict,
    dist_today: dict,
    top_volume_symbols: set,
    top_gainer_symbols: set,
    market_summary: dict,
    history: dict,
    supply_events: dict,
    upper_circuits: set,
) -> list:
    """
    Scores all stocks for buy potential using rules from requirements doc v1.0.

    Parameters:
        accum_today:        Raw accumulation API response for today
        accum_1w:           Raw accumulation API response for 1 week
        accum_2w:           Raw accumulation API response for 2 weeks
        dist_today:         Raw distribution API response for today
        top_volume_symbols: Set of stock symbols in top 20 by volume (empty if unavailable)
        top_gainer_symbols: Set of stock symbols in top 20 gainers (empty if unavailable)
        market_summary:     Dict of symbol -> {net_positive: bool} (empty if unavailable)
        history:            Dict of symbol -> {in_previous_session, sessions_in_last_5}
        supply_events:      Dict of symbol -> {within_15d: bool} (empty if unavailable)
        upper_circuits:     Set of symbols with recent upper circuits (empty if unavailable)

    Returns:
        List of StockScore sorted by score descending.
    """
    scores: dict[str, StockScore] = {}

    def get_or_create(symbol: str) -> StockScore:
        if symbol not in scores:
            scores[symbol] = StockScore(symbol=symbol, signal_type="buy")
        return scores[symbol]

    # Score: accumulation today (+5 base, +3 per additional broker)
    today_buyers = _extract_stock_brokers(accum_today)
    for symbol, buyers in today_buyers.items():
        s = get_or_create(symbol)
        s.in_accum_today = True
        s.broker_count_buying = len(buyers)
        s.score += 5
        s.breakdown["accum_today"] = 5
        if len(buyers) > 1:
            bonus = (len(buyers) - 1) * 3
            s.score += bonus
            s.breakdown["multi_broker_today"] = bonus

    # Score: accumulation 1 week (+4)
    w1_buyers = _extract_stock_brokers(accum_1w)
    for symbol in w1_buyers:
        s = get_or_create(symbol)
        if not s.in_accum_1w:
            s.in_accum_1w = True
            s.score += 4
            s.breakdown["accum_1w"] = 4

    # Score: accumulation 2 weeks (+3)
    w2_buyers = _extract_stock_brokers(accum_2w)
    for symbol in w2_buyers:
        s = get_or_create(symbol)
        if not s.in_accum_2w:
            s.in_accum_2w = True
            s.score += 3
            s.breakdown["accum_2w"] = 3

    # Score: volume and momentum
    for symbol in list(scores.keys()):
        s = scores[symbol]
        if symbol in top_volume_symbols:
            s.in_top_volume = True
            s.score += 2
            s.breakdown["top_volume"] = 2
        if symbol in top_gainer_symbols:
            s.in_top_gainers = True
            s.score += 2
            s.breakdown["top_gainers"] = 2

    # Score: market summary net flow (+2 if net buy positive)
    for symbol, data in market_summary.items():
        if symbol in scores:
            if data.get("net_positive") is True:
                scores[symbol].net_buy_positive = True
                scores[symbol].score += 2
                scores[symbol].breakdown["net_buy"] = 2

    # Score: historical appearances
    for symbol, data in history.items():
        if symbol in scores:
            s = scores[symbol]
            if data.get("in_previous_session"):
                s.in_previous_session = True
                s.score += 2
                s.breakdown["prev_session"] = 2
            n = data.get("sessions_in_last_5", 0)
            s.sessions_in_last_5 = n
            if n >= 3:
                s.score += 4
                s.breakdown["repeat_5sessions"] = 4

    # Penalties
    dist_symbols_today = set(_extract_stock_brokers(dist_today).keys())
    for symbol in list(scores.keys()):
        s = scores[symbol]
        if symbol in dist_symbols_today:
            s.in_dist_today = True
            s.score -= 5
            s.breakdown["penalty_dist_today"] = -5
        if supply_events.get(symbol, {}).get("within_15d"):
            s.supply_event_within_15d = True
            s.score -= 3
            s.breakdown["penalty_supply_15d"] = -3
        if symbol in upper_circuits:
            s.upper_circuit_last_3d = True
            s.score -= 2
            s.breakdown["penalty_upper_circuit"] = -2

    result = sorted(scores.values(), key=lambda x: x.score, reverse=True)
    logger.debug(f"Scored {len(result)} buy candidates.")
    return result


def score_sell_candidates(
    dist_today: dict,
    dist_1w: dict,
    dist_2w: dict,
    accum_today: dict,
    top_loser_symbols: set,
    market_summary: dict,
    history: dict,
    supply_events: dict,
) -> list:
    """
    Scores all stocks for sell/exit potential.
    Mirror logic of score_buy_candidates applied to distribution signals.

    Returns:
        List of StockScore sorted by score descending.
    """
    scores: dict[str, StockScore] = {}

    def get_or_create(symbol: str) -> StockScore:
        if symbol not in scores:
            scores[symbol] = StockScore(symbol=symbol, signal_type="sell")
        return scores[symbol]

    # Score: distribution today (+5 base, +3 per additional broker)
    today_sellers = _extract_stock_brokers(dist_today)
    for symbol, sellers in today_sellers.items():
        s = get_or_create(symbol)
        s.in_dist_today = True
        s.broker_count_selling = len(sellers)
        s.score += 5
        s.breakdown["dist_today"] = 5
        if len(sellers) > 1:
            bonus = (len(sellers) - 1) * 3
            s.score += bonus
            s.breakdown["multi_broker_dist"] = bonus

    # Score: distribution 1 week (+4)
    w1_sellers = _extract_stock_brokers(dist_1w)
    for symbol in w1_sellers:
        s = get_or_create(symbol)
        if not s.in_dist_1w:
            s.in_dist_1w = True
            s.score += 4
            s.breakdown["dist_1w"] = 4

    # Score: distribution 2 weeks (+3)
    w2_sellers = _extract_stock_brokers(dist_2w)
    for symbol in w2_sellers:
        s = get_or_create(symbol)
        if not s.in_dist_2w:
            s.in_dist_2w = True
            s.score += 3
            s.breakdown["dist_2w"] = 3

    # Score: top losers (+2)
    for symbol in list(scores.keys()):
        if symbol in top_loser_symbols:
            scores[symbol].in_top_losers = True
            scores[symbol].score += 2
            scores[symbol].breakdown["top_losers"] = 2

    # Score: market summary net sell (+2)
    for symbol, data in market_summary.items():
        if symbol in scores:
            if data.get("net_positive") is False:
                scores[symbol].score += 2
                scores[symbol].breakdown["net_sell"] = 2

    # Score: supply events (+4 within 30 days)
    for symbol in list(scores.keys()):
        if supply_events.get(symbol, {}).get("within_30d"):
            scores[symbol].supply_event_within_30d = True
            scores[symbol].score += 4
            scores[symbol].breakdown["supply_30d"] = 4

    # Score: weakening historical signal (+3)
    for symbol, data in history.items():
        if symbol in scores and data.get("signal_weakening"):
            scores[symbol].score += 3
            scores[symbol].breakdown["weakening"] = 3

    result = sorted(scores.values(), key=lambda x: x.score, reverse=True)
    logger.debug(f"Scored {len(result)} sell candidates.")
    return result


def select_candidates(
    buy_scores: list,
    sell_scores: list,
    top_n: int = None,
) -> tuple:
    """
    Selects top N buy and top N sell candidates.
    Detects stocks appearing in both lists and flags them as CAUTION.

    Returns:
        Tuple of (buy_candidates, sell_candidates, caution_symbols)
        where caution_symbols is a list of strings.
    """
    if top_n is None:
        top_n = config.PRE_FILTER_TOP_N

    top_buy = buy_scores[:top_n]
    top_sell = sell_scores[:top_n]

    buy_symbols = {s.symbol for s in top_buy}
    sell_symbols = {s.symbol for s in top_sell}
    caution = list(buy_symbols & sell_symbols)

    if caution:
        logger.warning(
            f"CAUTION: {len(caution)} stock(s) in both buy and sell lists: {caution}"
        )

    logger.info(
        f"Selected {len(top_buy)} buy candidates, "
        f"{len(top_sell)} sell candidates, "
        f"{len(caution)} caution."
    )
    return top_buy, top_sell, caution
```

---

## 9. File: session_store.py

```python
"""
session_store.py - Session data persistence.
Writes one session JSON file per run.
Reads previous sessions for historical comparison.
"""

import json
from datetime import datetime, timedelta
from pathlib import Path

import config
import logger


def make_session_filename() -> Path:
    """Returns the path for the current session file with timestamp."""
    ts = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    return config.SESSIONS_DIR / f"session_{ts}.json"


def save_session(data: dict) -> Path:
    """
    Saves full session data to a timestamped JSON file.
    Also updates the session_latest.json symlink.

    Parameters:
        data: Complete session dictionary to save.

    Returns:
        Path to the saved session file.
    """
    path = make_session_filename()
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

    # Update symlink to latest session
    latest = config.SESSIONS_DIR / "session_latest.json"
    if latest.is_symlink():
        latest.unlink()
    latest.symlink_to(path.name)

    logger.success(f"Session saved: {path.name}")
    return path


def load_latest_sessions(count: int = 5) -> list:
    """
    Loads the most recent N session files for historical comparison.
    Excludes the symlink file.

    Parameters:
        count: How many past sessions to load

    Returns:
        List of session dicts, most recent first.
        Returns empty list if no sessions exist.
    """
    session_files = sorted(
        [p for p in config.SESSIONS_DIR.glob("session_*.json") if not p.is_symlink()],
        key=lambda p: p.stat().st_mtime,
        reverse=True
    )

    loaded = []
    for f in session_files[:count]:
        try:
            with open(f, "r", encoding="utf-8") as fh:
                loaded.append(json.load(fh))
        except Exception as e:
            logger.warning(f"Could not load session file {f.name}: {e}")

    logger.debug(f"Loaded {len(loaded)} past session(s) for comparison.")
    return loaded


def cleanup_old_sessions() -> None:
    """
    Deletes session files older than config.SESSION_RETENTION_DAYS.
    """
    cutoff = datetime.now() - timedelta(days=config.SESSION_RETENTION_DAYS)
    deleted = 0
    for f in config.SESSIONS_DIR.glob("session_*.json"):
        if f.is_symlink():
            continue
        try:
            mtime = datetime.fromtimestamp(f.stat().st_mtime)
            if mtime < cutoff:
                f.unlink()
                deleted += 1
        except Exception as e:
            logger.warning(f"Could not check/delete {f.name}: {e}")

    if deleted:
        logger.info(
            f"Cleaned up {deleted} session file(s) older than "
            f"{config.SESSION_RETENTION_DAYS} days."
        )
```

---

## 10. File: history.py

```python
"""
history.py - Historical session comparison engine.
Compares current candidate list against the last N sessions.

Signal trend labels:
  "Strengthening" - appeared in 4-5 of last 5 sessions
  "Stable"        - appeared in 2-3 of last 5 sessions
  "New"           - appeared in 0 of last 5 sessions (first time)
  "Weakening"     - appeared before but sessions_in_last_5 is low
"""

import logger


def compute_signal_history(
    current_buy_symbols: list,
    current_sell_symbols: list,
    past_sessions: list,
) -> dict:
    """
    For each current candidate symbol, determines its historical signal trend.

    Parameters:
        current_buy_symbols:  List of buy candidate symbols (this run)
        current_sell_symbols: List of sell candidate symbols (this run)
        past_sessions:        List of past session dicts, most recent first

    Returns:
        dict of symbol -> {
            "in_previous_session": bool,
            "sessions_in_last_5": int,
            "signal_trend": str,
            "previous_rank": int or None,
            "signal_weakening": bool,
        }
    """
    all_current = set(current_buy_symbols + current_sell_symbols)
    result: dict = {}

    for symbol in all_current:
        appearances = 0
        in_previous = False
        previous_rank = None

        for i, session in enumerate(past_sessions):
            output = session.get("output", {})
            buy_list = output.get("buy_watchlist", [])
            sell_list = output.get("sell_watchlist", [])

            in_this_session = False

            # Check AI output watchlists
            for item in buy_list + sell_list:
                if isinstance(item, dict) and item.get("symbol") == symbol:
                    in_this_session = True
                    if i == 0:
                        in_previous = True
                        previous_rank = item.get("rank")
                    break

            # Also check pre-filter scored candidates
            if not in_this_session:
                candidates = session.get("scored_candidates", {})
                for c in candidates.get("buy", []) + candidates.get("sell", []):
                    if isinstance(c, dict) and c.get("symbol") == symbol:
                        in_this_session = True
                        if i == 0:
                            in_previous = True
                        break

            if in_this_session:
                appearances += 1

        # Determine trend
        signal_weakening = False
        if appearances == 0:
            trend = "New"
        elif appearances >= 4:
            trend = "Strengthening"
        elif appearances >= 2:
            trend = "Stable"
        else:
            trend = "Weakening"
            signal_weakening = True

        result[symbol] = {
            "in_previous_session": in_previous,
            "sessions_in_last_5": appearances,
            "signal_trend": trend,
            "previous_rank": previous_rank,
            "signal_weakening": signal_weakening,
        }

    return result


def detect_broker_flips(
    current_accum_today: dict,
    current_dist_today: dict,
    past_sessions: list,
) -> list:
    """
    Detects brokers that have switched from selling to buying (or vice versa)
    compared to the most recent past session.

    Returns:
        List of dicts: [{broker_id, symbol, from, to}]
    """
    if not past_sessions:
        return []

    flips = []
    last_session = past_sessions[0]
    last_raw = last_session.get("raw", {})
    last_accum = last_raw.get("top_accumulation", {}).get("today", {})
    last_dist = last_raw.get("top_distribution", {}).get("today", {})

    # Build: broker_id -> set of stock symbols they were buying/selling last session
    last_buying: dict = {}
    for bid, stock_list in last_accum.items():
        if isinstance(stock_list, list):
            last_buying[bid] = {e.get("broker", "") for e in stock_list}

    last_selling: dict = {}
    for bid, stock_list in last_dist.items():
        if isinstance(stock_list, list):
            last_selling[bid] = {e.get("broker", "") for e in stock_list}

    # Detect flips: was selling, now buying
    for bid, stock_list in current_accum_today.items():
        if not isinstance(stock_list, list):
            continue
        current_buying = {e.get("broker", "") for e in stock_list}
        was_selling = last_selling.get(bid, set())
        for symbol in current_buying & was_selling:
            if symbol:
                flips.append({"broker_id": bid, "symbol": symbol,
                               "from": "selling", "to": "buying"})

    # Detect flips: was buying, now selling
    for bid, stock_list in current_dist_today.items():
        if not isinstance(stock_list, list):
            continue
        current_selling = {e.get("broker", "") for e in stock_list}
        was_buying = last_buying.get(bid, set())
        for symbol in current_selling & was_buying:
            if symbol:
                flips.append({"broker_id": bid, "symbol": symbol,
                               "from": "buying", "to": "selling"})

    if flips:
        logger.info(f"Detected {len(flips)} broker flip(s).")

    return flips
```

---

## 11. File: prompt_builder.py

```python
"""
prompt_builder.py - Constructs the AI prompt payload.

Rules:
  - Only include fields that are documented here.
  - Never send raw API responses directly to the AI.
  - All data must be summarised and structured.
  - If a data field is unavailable, use null - never guess.
"""

import json
from typing import Optional

from scorer import StockScore
import config


SYSTEM_PROMPT = (
    "You are a NEPSE stock market analyst specialising in broker flow analysis.\n\n"
    "Your job is to review pre-filtered broker accumulation and distribution data "
    "and return a ranked buy watchlist and sell watchlist.\n\n"
    "You will receive data for up to 60 candidate stocks. Each stock has:\n"
    "- Broker accumulation/distribution data across today, 1 week, 2 weeks\n"
    "- Market summary (LTP, volume, buy/sell qty, change) if available\n"
    "- Historical signal (did it appear previously? is the signal strengthening?)\n"
    "- Sector classification if available\n"
    "- 52-week high/low position if available\n"
    "- Financial snapshot (EPS, PE, book value, ROE) if available\n"
    "- Upcoming corporate events if any\n\n"
    "RANKING RULES FOR BUY WATCHLIST:\n"
    "- Prefer stocks with accumulation across all 3 timeframes (today + 1W + 2W)\n"
    "- Prefer stocks where 2+ different brokers are accumulating (not just one)\n"
    "- Prefer stocks where the signal is strengthening vs last session\n"
    "- Prefer stocks with good volume confirming the accumulation\n"
    "- Prefer stocks not already extended (more than 5% below 52-week high is safer)\n"
    "- Prefer stocks with solid fundamentals (positive EPS) if data available\n"
    "- Demote stocks with supply events within 15 days\n"
    "- Demote stocks where the same broker appears in both buy and sell lists\n\n"
    "RANKING RULES FOR SELL WATCHLIST:\n"
    "- Prefer stocks with distribution across all 3 timeframes\n"
    "- Prefer stocks where 2+ brokers are distributing\n"
    "- Prefer stocks with weakening buy signals vs previous sessions\n"
    "- Prefer stocks with supply events within 30 days\n"
    "- Prefer stocks with poor fundamentals if data available\n\n"
    "CAUTION FLAGS:\n"
    "- If a stock appears strongly in both buy and sell data: flag as CAUTION\n"
    "- Do not include CAUTION stocks in either watchlist\n\n"
    "DATA AVAILABILITY NOTE:\n"
    "- Some fields may be null. This means data is not yet available, not that the value is zero.\n"
    "- Do not penalise stocks for missing data fields.\n"
    "- Do not assume any value for null fields.\n\n"
    "OUTPUT FORMAT:\n"
    "Return ONLY valid JSON. No preamble, no markdown fences, no text outside the JSON.\n"
    "The response must start with { and end with }.\n\n"
    "REQUIRED SCHEMA:\n"
    "{\n"
    '  "analysis_date": "YYYY-MM-DD",\n'
    '  "market_summary": "1-2 sentence overall market commentary",\n'
    '  "buy_watchlist": [\n'
    "    {\n"
    '      "rank": 1,\n'
    '      "symbol": "TICKER",\n'
    '      "ltp": 0.0,\n'
    '      "confidence": "High|Medium|Low",\n'
    '      "signal_trend": "Strengthening|Stable|Weakening|New",\n'
    '      "reason": "2-3 sentences of analyst reasoning",\n'
    '      "key_brokers": ["broker_name_or_id"],\n'
    '      "risk_flags": []\n'
    "    }\n"
    "  ],\n"
    '  "sell_watchlist": [\n'
    "    {\n"
    '      "rank": 1,\n'
    '      "symbol": "TICKER",\n'
    '      "ltp": 0.0,\n'
    '      "confidence": "High|Medium|Low",\n'
    '      "signal_trend": "Strengthening|Stable|Weakening|New",\n'
    '      "reason": "2-3 sentences of analyst reasoning",\n'
    '      "key_brokers": ["broker_name_or_id"],\n'
    '      "risk_flags": []\n'
    "    }\n"
    "  ],\n"
    '  "caution_stocks": [\n'
    "    {\n"
    '      "symbol": "TICKER",\n'
    '      "reason": "Why this stock is flagged as conflicted"\n'
    "    }\n"
    "  ],\n"
    '  "sector_note": "Optional 1 sentence about sector rotation if notable"\n'
    "}\n\n"
    f"Return no more than {config.WATCHLIST_SIZE} stocks in each watchlist.\n"
)


def build_payload(
    analysis_date: str,
    nepse_index: Optional[float],
    nepse_change_pct: Optional[float],
    buy_candidates: list,
    sell_candidates: list,
    caution_symbols: list,
    accum_today: dict,
    accum_1w: dict,
    accum_2w: dict,
    dist_today: dict,
    dist_1w: dict,
    dist_2w: dict,
    market_summary_by_symbol: dict,
    history_by_symbol: dict,
    financials_by_symbol: dict,
    w52_by_symbol: dict,
    supply_events_by_symbol: dict,
    sector_by_symbol: dict,
    top_gainers: list,
    top_losers: list,
    top_volume: list,
    broker_registry: dict,
) -> tuple:
    """
    Builds the system prompt string and user message JSON string for OpenAI.

    Returns:
        Tuple of (system_prompt_str, user_message_str)
    """

    def broker_label(bid: str) -> str:
        return broker_registry.get(str(bid), f"Broker {bid}")

    def get_flow_for_symbol(symbol: str, flow_data: dict) -> list:
        """Extracts all broker entries for a given stock from a flow dict."""
        entries = []
        for broker_id, stock_list in flow_data.items():
            if not isinstance(stock_list, list):
                continue
            for entry in stock_list:
                if entry.get("broker") == symbol:
                    entries.append({
                        "broker_id": str(broker_id),
                        "broker_name": broker_label(broker_id),
                        "qty": entry.get("qty"),
                        "percent": entry.get("percent"),
                    })
        return entries

    def build_profile(score: StockScore) -> dict:
        sym = score.symbol
        mkt = market_summary_by_symbol.get(sym, {})
        hist = history_by_symbol.get(sym, {})
        fin = financials_by_symbol.get(sym)
        w52 = w52_by_symbol.get(sym)
        events = supply_events_by_symbol.get(sym, {}).get("events", [])
        sector = sector_by_symbol.get(sym)

        return {
            "symbol": sym,
            "sector": sector,
            "ltp": mkt.get("ltp"),
            "change_pct": mkt.get("change_pct"),
            "volume": mkt.get("volume"),
            "buy_qty": mkt.get("buy_qty"),
            "sell_qty": mkt.get("sell_qty"),
            "in_top_volume": score.in_top_volume,
            "in_top_gainers": score.in_top_gainers,
            "in_top_losers": score.in_top_losers,
            "dist_52w_high_pct": w52.get("dist_high_pct") if w52 else None,
            "dist_52w_low_pct": w52.get("dist_low_pct") if w52 else None,
            "accumulation": {
                "today": get_flow_for_symbol(sym, accum_today),
                "1_week": get_flow_for_symbol(sym, accum_1w),
                "2_week": get_flow_for_symbol(sym, accum_2w),
            },
            "distribution": {
                "today": get_flow_for_symbol(sym, dist_today),
                "1_week": get_flow_for_symbol(sym, dist_1w),
                "2_week": get_flow_for_symbol(sym, dist_2w),
            },
            "historical": hist,
            "financials": fin,
            "supply_events": events,
            "pre_filter_score": score.score,
        }

    caution_set = set(caution_symbols)

    user_message = {
        "analysis_date": analysis_date,
        "market_context": {
            "nepse_index": nepse_index,
            "nepse_change_pct": nepse_change_pct,
        },
        "buy_candidates": [
            build_profile(s) for s in buy_candidates
            if s.symbol not in caution_set
        ],
        "sell_candidates": [
            build_profile(s) for s in sell_candidates
            if s.symbol not in caution_set
        ],
        "caution_symbols": caution_symbols,
        "top_gainers": (top_gainers or [])[:20],
        "top_losers": (top_losers or [])[:20],
        "top_volume": (top_volume or [])[:20],
        "instructions": (
            f"Return top {config.WATCHLIST_SIZE} buy stocks and "
            f"top {config.WATCHLIST_SIZE} sell stocks. "
            "Caution stocks must appear ONLY in caution_stocks field."
        ),
    }

    return SYSTEM_PROMPT, json.dumps(user_message, ensure_ascii=False)
```

---

## 12. File: ai_client.py

```python
"""
ai_client.py - OpenAI API integration.

Rules:
  - Always use the model from config.OPENAI_MODEL - never hardcode.
  - Always validate that the response is parseable JSON.
  - Retry up to 3 times on failure.
  - Save raw response to output/ for debugging if parsing fails.
"""

import json
import re
from datetime import datetime
from openai import AsyncOpenAI

import config
import logger


async def call_ai(system_prompt: str, user_message: str) -> dict:
    """
    Sends the prompt to OpenAI and returns the parsed watchlist JSON.

    Parameters:
        system_prompt: System role instructions (from prompt_builder.py)
        user_message:  JSON data payload string (from prompt_builder.py)

    Returns:
        Parsed dict matching the watchlist schema.

    Raises:
        Exception if API call fails after all retries.
    """
    client = AsyncOpenAI(api_key=config.OPENAI_API_KEY)
    max_retries = 3

    for attempt in range(1, max_retries + 1):
        try:
            logger.info(
                f"Calling OpenAI API (attempt {attempt}/{max_retries}) "
                f"- model: {config.OPENAI_MODEL}"
            )

            response = await client.chat.completions.create(
                model=config.OPENAI_MODEL,
                max_tokens=config.OPENAI_MAX_TOKENS,
                temperature=0.2,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_message},
                ],
            )

            raw_content = response.choices[0].message.content
            logger.debug(f"Raw AI response length: {len(raw_content)} chars")

            parsed = _parse_json_response(raw_content)
            logger.success("AI response parsed successfully.")
            return parsed

        except Exception as e:
            logger.error(f"OpenAI API attempt {attempt} failed: {e}")
            if attempt == max_retries:
                _save_raw_response_on_error(str(e))
                raise Exception(
                    f"OpenAI API failed after {max_retries} attempts. "
                    f"Check output/ai_error_*.txt for details."
                )
            import asyncio
            await asyncio.sleep(10)

    raise Exception("AI call failed unexpectedly.")


def _parse_json_response(raw: str) -> dict:
    """
    Extracts and parses JSON from the AI response.
    Handles cases where the model wraps JSON in markdown fences despite instructions.
    """
    cleaned = raw.strip()

    # Remove markdown fences if present
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-z]*\n?", "", cleaned)
        cleaned = re.sub(r"\n?```$", "", cleaned)
        cleaned = cleaned.strip()

    # Find JSON object if there is preamble text
    if not cleaned.startswith("{"):
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if match:
            cleaned = match.group()
        else:
            raise json.JSONDecodeError(
                "No JSON object found in AI response", cleaned, 0
            )

    parsed = json.loads(cleaned)

    # Basic schema validation - warn but do not fail on missing keys
    required_keys = ["analysis_date", "buy_watchlist", "sell_watchlist", "caution_stocks"]
    missing = [k for k in required_keys if k not in parsed]
    if missing:
        logger.warning(f"AI response missing expected keys: {missing}")

    return parsed


def _save_raw_response_on_error(error_text: str) -> None:
    """Saves error details to output directory for debugging."""
    try:
        ts = datetime.now().strftime("%Y-%m-%d_%H%M%S")
        path = config.OUTPUT_DIR / f"ai_error_{ts}.txt"
        with open(path, "w", encoding="utf-8") as f:
            f.write(error_text)
        logger.info(f"Error details saved to {path}")
    except Exception:
        pass
```

---

## 13. File: output.py

```python
"""
output.py - Terminal output and file generation.

Rules:
  - Use rich library for terminal formatting.
  - Save both JSON and HTML on every run.
  - HTML must be self-contained - no external dependencies or CDN links.
"""

import json
from datetime import datetime
from pathlib import Path

from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich import box

import config
import logger

console = Console()


def print_watchlist(watchlist_data: dict, nepse_index, nepse_change_pct) -> None:
    """
    Prints the full watchlist to the terminal.

    Parameters:
        watchlist_data:   Parsed AI response dict.
        nepse_index:      Current NEPSE index value (or None).
        nepse_change_pct: NEPSE percent change today (or None).
    """
    date_str = watchlist_data.get("analysis_date", datetime.now().strftime("%Y-%m-%d"))

    index_str = ""
    if nepse_index is not None:
        arrow = "UP" if (nepse_change_pct or 0) >= 0 else "DOWN"
        index_str = f"  |  NEPSE {arrow} {nepse_change_pct:+.2f}%"

    console.print()
    console.print(Panel(
        f"[bold blue]NEPSE INTELLIGENCE[/bold blue]  |  {date_str}{index_str}",
        box=box.DOUBLE_EDGE, style="blue",
    ))

    market_note = watchlist_data.get("market_summary", "")
    if market_note:
        console.print(f"\n[dim]{market_note}[/dim]")

    sector_note = watchlist_data.get("sector_note", "")
    if sector_note:
        console.print(f"[cyan]{sector_note}[/cyan]")

    # Buy watchlist table
    buy_list = watchlist_data.get("buy_watchlist", [])
    if buy_list:
        console.print()
        t = Table(
            title="BUY WATCHLIST", box=box.SIMPLE_HEAD,
            style="green", title_style="bold green",
        )
        t.add_column("#", style="dim", width=3)
        t.add_column("Symbol", style="bold")
        t.add_column("LTP", justify="right")
        t.add_column("Conf", style="cyan")
        t.add_column("Trend", style="yellow")
        t.add_column("Brokers")
        t.add_column("Reason", max_width=55)

        for item in buy_list:
            trend_map = {
                "Strengthening": "Up Strengthening",
                "Stable": "Stable",
                "Weakening": "Down Weakening",
                "New": "New",
            }
            t.add_row(
                str(item.get("rank", "")),
                item.get("symbol", ""),
                str(item.get("ltp") or "-"),
                item.get("confidence", ""),
                trend_map.get(item.get("signal_trend", ""), item.get("signal_trend", "")),
                ", ".join(str(b) for b in (item.get("key_brokers") or [])),
                (item.get("reason") or "")[:80],
            )
        console.print(t)

    # Sell watchlist table
    sell_list = watchlist_data.get("sell_watchlist", [])
    if sell_list:
        console.print()
        t = Table(
            title="SELL / EXIT WATCHLIST", box=box.SIMPLE_HEAD,
            style="red", title_style="bold red",
        )
        t.add_column("#", style="dim", width=3)
        t.add_column("Symbol", style="bold")
        t.add_column("LTP", justify="right")
        t.add_column("Conf", style="cyan")
        t.add_column("Trend")
        t.add_column("Brokers")
        t.add_column("Reason", max_width=55)

        for item in sell_list:
            t.add_row(
                str(item.get("rank", "")),
                item.get("symbol", ""),
                str(item.get("ltp") or "-"),
                item.get("confidence", ""),
                item.get("signal_trend", ""),
                ", ".join(str(b) for b in (item.get("key_brokers") or [])),
                (item.get("reason") or "")[:80],
            )
        console.print(t)

    # Caution stocks
    caution = watchlist_data.get("caution_stocks", [])
    if caution:
        syms = [c.get("symbol", "") for c in caution if isinstance(c, dict)]
        console.print()
        console.print(
            f"[yellow]CAUTION:[/yellow]  "
            f"{', '.join(syms)} - conflicted signals. See output JSON."
        )

    console.print()


def save_output(watchlist_data: dict, session_data: dict) -> dict:
    """
    Saves watchlist as JSON and HTML files.

    Returns:
        Dict of {"json": Path, "html": Path}
    """
    date_str = watchlist_data.get("analysis_date", datetime.now().strftime("%Y-%m-%d"))
    json_path = config.OUTPUT_DIR / f"watchlist_{date_str}.json"
    html_path = config.OUTPUT_DIR / f"watchlist_{date_str}.html"

    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(watchlist_data, f, indent=2, ensure_ascii=False)
    logger.success(f"Watchlist JSON saved: {json_path}")

    with open(html_path, "w", encoding="utf-8") as f:
        f.write(_build_html(watchlist_data, date_str))
    logger.success(f"Watchlist HTML saved: {html_path}")

    return {"json": json_path, "html": html_path}


def _build_html(data: dict, date_str: str) -> str:
    """Builds a self-contained HTML report. No external dependencies."""

    def table_rows(items: list) -> str:
        if not items:
            return (
                "<tr><td colspan='7' style='text-align:center;color:#888'>"
                "No data</td></tr>"
            )
        out = ""
        for item in items:
            brokers = ", ".join(str(b) for b in (item.get("key_brokers") or []))
            flags = ", ".join(item.get("risk_flags") or []) or "-"
            out += (
                f"<tr>"
                f"<td>{item.get('rank','')}</td>"
                f"<td><b>{item.get('symbol','')}</b></td>"
                f"<td>{item.get('ltp') or '-'}</td>"
                f"<td>{item.get('confidence','')}</td>"
                f"<td>{item.get('signal_trend','')}</td>"
                f"<td>{brokers}</td>"
                f"<td>{item.get('reason','')}</td>"
                f"<td>{flags}</td>"
                f"</tr>"
            )
        return out

    caution_html = ""
    for c in data.get("caution_stocks", []):
        if isinstance(c, dict):
            caution_html += (
                f"<li><b>{c.get('symbol','')}</b>: {c.get('reason','')}</li>"
            )

    th = (
        "<th>#</th><th>Symbol</th><th>LTP</th>"
        "<th>Confidence</th><th>Trend</th>"
        "<th>Brokers</th><th>Reason</th><th>Risk Flags</th>"
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>NEPSE Intelligence - {date_str}</title>
<style>
body{{font-family:Arial,sans-serif;background:#1a1a2e;color:#eee;margin:0;padding:20px}}
h1{{color:#4fc3f7;border-bottom:2px solid #4fc3f7;padding-bottom:8px}}
h2{{margin-top:30px}}
.green{{color:#81c784}}.red{{color:#e57373}}.yellow{{color:#fff176}}
table{{width:100%;border-collapse:collapse;margin-top:10px;font-size:14px}}
th{{background:#263238;color:#80cbc4;padding:10px 8px;text-align:left}}
td{{padding:8px;border-bottom:1px solid #37474f;vertical-align:top}}
tr:hover{{background:#1e2a35}}
.note{{color:#90a4ae;font-style:italic;margin:10px 0}}
ul{{color:#fff176}}
</style>
</head>
<body>
<h1>NEPSE Intelligence Platform - {date_str}</h1>
<p class="note">{data.get('market_summary','')}</p>
<p class="note">{data.get('sector_note','')}</p>
<h2 class="green">BUY Watchlist</h2>
<table><thead><tr>{th}</tr></thead>
<tbody>{table_rows(data.get('buy_watchlist',[]))}</tbody></table>
<h2 class="red">SELL / EXIT Watchlist</h2>
<table><thead><tr>{th}</tr></thead>
<tbody>{table_rows(data.get('sell_watchlist',[]))}</tbody></table>
{'<h2 class="yellow">Caution Stocks</h2><ul>' + caution_html + '</ul>' if caution_html else ''}
<p class="note" style="margin-top:40px">
NEPSE Intelligence v1.0 - Personal use only. Not financial advice.
</p>
</body>
</html>"""
```

---

## 14. File: run_analysis.py

```python
"""
run_analysis.py - Entry point for NEPSE Intelligence Platform.

Usage:
    python run_analysis.py

This is the ONLY file the user runs directly.
"""

import asyncio
import json
import sys
from datetime import datetime

from playwright.async_api import async_playwright

import config
import logger
import login
import fetcher
import scorer
import session_store
import history
import prompt_builder
import ai_client
import output


async def main() -> None:
    logger.info("=" * 60)
    logger.info("NEPSE Intelligence Platform - Starting")
    logger.info(f"Run time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    logger.info("=" * 60)

    # Step 1: Validate configuration
    try:
        config.validate_config()
    except ValueError as e:
        logger.error(str(e))
        sys.exit(1)

    # Step 2: Clean up old sessions
    session_store.cleanup_old_sessions()

    # Step 3: Load broker registry
    broker_registry: dict = {}
    if config.BROKER_REGISTRY_FILE.exists():
        try:
            with open(config.BROKER_REGISTRY_FILE, "r", encoding="utf-8") as f:
                broker_registry = json.load(f)
            logger.info(f"Loaded broker registry: {len(broker_registry)} entries.")
        except Exception as e:
            logger.warning(f"Could not load broker registry: {e}. Using broker IDs.")
    else:
        logger.warning(
            "broker_registry.json not found. "
            "Broker IDs will be shown as numbers. "
            "Provide data/broker_registry.json to see names."
        )

    # Step 4: Playwright authentication
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=config.HEADLESS,
            args=["--no-sandbox", "--disable-setuid-sandbox"],
        )
        context = await browser.new_context(
            viewport={
                "width": config.VIEWPORT_WIDTH,
                "height": config.VIEWPORT_HEIGHT,
            },
            user_agent=config.USER_AGENT,
        )
        page = await context.new_page()

        try:
            auth_success = await login.ensure_authenticated(context, page)
        except Exception as e:
            logger.error(f"Authentication failed: {e}")
            await browser.close()
            sys.exit(1)

        if not auth_success:
            logger.error("Authentication returned False. Check credentials in .env")
            await browser.close()
            sys.exit(1)

        await browser.close()

    logger.success("Authentication complete.")

    # Step 5: Fetch core data (confirmed endpoints only)
    raw_data: dict = {
        "top_accumulation": {},
        "top_distribution": {},
        "broker_picks": {},
        "market_summary": None,
        "top_gainers": [],
        "top_losers": [],
        "top_volume": [],
        "nepse_index": None,
        "nepse_change_pct": None,
    }

    # Accumulation and distribution for all confirmed ranges
    for date_range in config.CONFIRMED_RANGES:
        logger.info(f"Fetching accumulation - {date_range}...")
        try:
            raw_data["top_accumulation"][date_range] = \
                await fetcher.fetch_top_accumulation(date_range)
        except Exception as e:
            logger.error(f"Failed to fetch accumulation ({date_range}): {e}")
            raw_data["top_accumulation"][date_range] = {}

        logger.info(f"Fetching distribution - {date_range}...")
        try:
            raw_data["top_distribution"][date_range] = \
                await fetcher.fetch_top_distribution(date_range)
        except Exception as e:
            logger.error(f"Failed to fetch distribution ({date_range}): {e}")
            raw_data["top_distribution"][date_range] = {}

    # Broker picks for all broker IDs found in today's accumulation
    accum_today = raw_data["top_accumulation"].get("today", {})
    all_broker_ids = list(accum_today.keys())
    logger.info(f"Fetching broker picks for {len(all_broker_ids)} broker(s)...")
    broker_picks: dict = {}
    for bid in all_broker_ids:
        try:
            broker_picks[bid] = await fetcher.fetch_broker_picks(bid, "today")
        except Exception as e:
            logger.warning(f"Broker picks for {bid} failed: {e}")
            broker_picks[bid] = {}
    raw_data["broker_picks"] = broker_picks

    # Unconfirmed endpoints - skip gracefully
    for key, fn in [
        ("market_summary", fetcher.fetch_market_summary),
        ("top_gainers", fetcher.fetch_top_gainers),
        ("top_losers", fetcher.fetch_top_losers),
        ("top_volume", fetcher.fetch_top_volume),
    ]:
        try:
            raw_data[key] = await fn()
        except NotImplementedError:
            logger.warning(f"{key}: endpoint not yet provided. Skipping.")
        except Exception as e:
            logger.error(f"Failed to fetch {key}: {e}")

    # Step 6: Prepare helper sets
    # top_volume may be compact {schema, _note, data} or legacy [{symbol, ltp, ...}]
    top_volume_symbols: set = set()
    tv = raw_data.get("top_volume")
    if isinstance(tv, dict) and "data" in tv:
        for row in (tv.get("data") or []):
            if isinstance(row, list) and row:
                top_volume_symbols.add(row[0])
    elif isinstance(tv, list):
        for item in tv:
            if isinstance(item, dict) and item.get("symbol"):
                top_volume_symbols.add(item["symbol"])

    top_gainer_symbols: set = set()
    if isinstance(raw_data.get("top_gainers"), list):
        for item in raw_data["top_gainers"]:
            if isinstance(item, dict) and item.get("symbol"):
                top_gainer_symbols.add(item["symbol"])

    top_loser_symbols: set = set()
    if isinstance(raw_data.get("top_losers"), list):
        for item in raw_data["top_losers"]:
            if isinstance(item, dict) and item.get("symbol"):
                top_loser_symbols.add(item["symbol"])

    market_summary_by_symbol: dict = {}
    if isinstance(raw_data.get("market_summary"), list):
        for item in raw_data["market_summary"]:
            if isinstance(item, dict) and item.get("symbol"):
                sym = item["symbol"]
                buy_qty = item.get("buy_qty") or 0
                sell_qty = item.get("sell_qty") or 0
                market_summary_by_symbol[sym] = {
                    "ltp": item.get("close") or item.get("ltp"),
                    "change_pct": item.get("chg"),
                    "volume": item.get("volume") or (buy_qty + sell_qty),
                    "buy_qty": buy_qty,
                    "sell_qty": sell_qty,
                    "net_positive": (buy_qty > sell_qty) if (buy_qty or sell_qty) else None,
                }

    # Step 7: Load past sessions for historical comparison
    past_sessions = session_store.load_latest_sessions(config.HISTORY_SESSIONS)

    # Placeholders for endpoints not yet confirmed
    supply_events_by_symbol: dict = {}
    upper_circuits: set = set()

    dist_today = raw_data["top_distribution"].get("today", {})
    dist_1w = raw_data["top_distribution"].get("1_week", {})
    dist_2w = raw_data["top_distribution"].get("2_week", {})

    # Step 8: Initial score pass to get candidate symbols for history lookup
    init_buy = scorer.score_buy_candidates(
        accum_today=accum_today,
        accum_1w=raw_data["top_accumulation"].get("1_week", {}),
        accum_2w=raw_data["top_accumulation"].get("2_week", {}),
        dist_today=dist_today,
        top_volume_symbols=top_volume_symbols,
        top_gainer_symbols=top_gainer_symbols,
        market_summary=market_summary_by_symbol,
        history={},
        supply_events=supply_events_by_symbol,
        upper_circuits=upper_circuits,
    )
    init_sell = scorer.score_sell_candidates(
        dist_today=dist_today,
        dist_1w=dist_1w,
        dist_2w=dist_2w,
        accum_today=accum_today,
        top_loser_symbols=top_loser_symbols,
        market_summary=market_summary_by_symbol,
        history={},
        supply_events=supply_events_by_symbol,
    )
    init_buy_top, init_sell_top, _ = scorer.select_candidates(init_buy, init_sell)

    # Compute historical context for candidates
    history_by_symbol = history.compute_signal_history(
        [s.symbol for s in init_buy_top],
        [s.symbol for s in init_sell_top],
        past_sessions,
    )
    broker_flips = history.detect_broker_flips(accum_today, dist_today, past_sessions)

    # Step 9: Final score pass with history data
    logger.info("Scoring candidates...")
    buy_scores = scorer.score_buy_candidates(
        accum_today=accum_today,
        accum_1w=raw_data["top_accumulation"].get("1_week", {}),
        accum_2w=raw_data["top_accumulation"].get("2_week", {}),
        dist_today=dist_today,
        top_volume_symbols=top_volume_symbols,
        top_gainer_symbols=top_gainer_symbols,
        market_summary=market_summary_by_symbol,
        history=history_by_symbol,
        supply_events=supply_events_by_symbol,
        upper_circuits=upper_circuits,
    )
    sell_scores = scorer.score_sell_candidates(
        dist_today=dist_today,
        dist_1w=dist_1w,
        dist_2w=dist_2w,
        accum_today=accum_today,
        top_loser_symbols=top_loser_symbols,
        market_summary=market_summary_by_symbol,
        history=history_by_symbol,
        supply_events=supply_events_by_symbol,
    )

    buy_candidates, sell_candidates, caution_symbols = scorer.select_candidates(
        buy_scores, sell_scores
    )

    # Step 10: Build AI prompt
    logger.info("Building AI prompt...")
    today_str = datetime.now().strftime("%Y-%m-%d")

    system_prompt, user_message = prompt_builder.build_payload(
        analysis_date=today_str,
        nepse_index=raw_data.get("nepse_index"),
        nepse_change_pct=raw_data.get("nepse_change_pct"),
        buy_candidates=buy_candidates,
        sell_candidates=sell_candidates,
        caution_symbols=caution_symbols,
        accum_today=accum_today,
        accum_1w=raw_data["top_accumulation"].get("1_week", {}),
        accum_2w=raw_data["top_accumulation"].get("2_week", {}),
        dist_today=dist_today,
        dist_1w=dist_1w,
        dist_2w=dist_2w,
        market_summary_by_symbol=market_summary_by_symbol,
        history_by_symbol=history_by_symbol,
        financials_by_symbol={},        # [USER WILL PROVIDE endpoint]
        w52_by_symbol={},               # [USER WILL PROVIDE endpoint]
        supply_events_by_symbol=supply_events_by_symbol,
        sector_by_symbol={},            # [USER WILL PROVIDE mapping]
        top_gainers=raw_data.get("top_gainers") or [],
        top_losers=raw_data.get("top_losers") or [],
        top_volume=raw_data.get("top_volume") or [],
        broker_registry=broker_registry,
    )

    # Step 11: Call AI
    logger.info("Calling AI for analysis...")
    try:
        watchlist_data = await ai_client.call_ai(system_prompt, user_message)
    except Exception as e:
        logger.error(f"AI call failed: {e}")
        logger.warning("Outputting pre-filter scored list (no AI analysis).")
        watchlist_data = _fallback_watchlist(
            buy_candidates, sell_candidates, caution_symbols, today_str
        )

    # Step 12: Display results
    output.print_watchlist(
        watchlist_data,
        nepse_index=raw_data.get("nepse_index"),
        nepse_change_pct=raw_data.get("nepse_change_pct"),
    )

    # Step 13: Save session and output
    session_data = {
        "metadata": {
            "date": today_str,
            "time": datetime.now().strftime("%H:%M:%S"),
            "nepse_index": raw_data.get("nepse_index"),
            "nepse_change_pct": raw_data.get("nepse_change_pct"),
        },
        "raw": {
            "top_accumulation": raw_data["top_accumulation"],
            "top_distribution": raw_data["top_distribution"],
            "broker_picks": raw_data["broker_picks"],
            "market_summary": raw_data.get("market_summary"),
            "top_gainers": raw_data.get("top_gainers"),
            "top_losers": raw_data.get("top_losers"),
            "top_volume": raw_data.get("top_volume"),
        },
        "scored_candidates": {
            "buy": [{"symbol": s.symbol, "score": s.score} for s in buy_candidates],
            "sell": [{"symbol": s.symbol, "score": s.score} for s in sell_candidates],
        },
        "broker_flips": broker_flips,
        "caution_symbols": caution_symbols,
        "output": watchlist_data,
    }

    session_store.save_session(session_data)
    output.save_output(watchlist_data, session_data)

    logger.info("=" * 60)
    logger.success("Run complete.")
    logger.info("=" * 60)


def _fallback_watchlist(
    buy_candidates, sell_candidates, caution_symbols, date_str
) -> dict:
    """Returns a basic watchlist when AI is unavailable."""
    return {
        "analysis_date": date_str,
        "market_summary": (
            "AI analysis unavailable. "
            "Showing pre-filter scored list only."
        ),
        "buy_watchlist": [
            {
                "rank": i + 1,
                "symbol": s.symbol,
                "ltp": None,
                "confidence": "Unranked",
                "signal_trend": "Unknown",
                "reason": f"Pre-filter score: {s.score}. AI unavailable.",
                "key_brokers": [],
                "risk_flags": ["ai_unavailable"],
            }
            for i, s in enumerate(buy_candidates[:config.WATCHLIST_SIZE])
        ],
        "sell_watchlist": [
            {
                "rank": i + 1,
                "symbol": s.symbol,
                "ltp": None,
                "confidence": "Unranked",
                "signal_trend": "Unknown",
                "reason": f"Pre-filter score: {s.score}. AI unavailable.",
                "key_brokers": [],
                "risk_flags": ["ai_unavailable"],
            }
            for i, s in enumerate(sell_candidates[:config.WATCHLIST_SIZE])
        ],
        "caution_stocks": [
            {"symbol": s, "reason": "Appears in both lists."}
            for s in caution_symbols
        ],
        "sector_note": None,
    }


if __name__ == "__main__":
    asyncio.run(main())
```

---

## 15. Phase Completion Checklist

### Phase 1 Complete When:
- [ ] All 14 files created with exact names and paths shown in Section 1
- [ ] Virtual environment active, all dependencies installed without errors
- [ ] `.env` file created by user with real credentials (not the template)
- [ ] `python run_analysis.py` runs without import errors
- [ ] Playwright authentication succeeds — `session.json` is created
- [ ] `session.json` contains `nepsealpha_session` and `cf_clearance` cookies
- [ ] Accumulation data for `today`, `1_week`, `2_week` fetches successfully
- [ ] Distribution data fetches successfully for all three ranges
- [ ] Broker picks fetch for all broker IDs found in today's accumulation
- [ ] Session JSON file saved to `sessions/` directory
- [ ] Terminal displays scored buy and sell candidate lists
- [ ] No unhandled exceptions during a clean run

### Phase 2 Complete When:
- [ ] User provided market summary endpoint → implemented in fetcher.py
- [ ] User provided top gainers endpoint → implemented
- [ ] User provided top losers endpoint → implemented
- [ ] User provided top volume endpoint → implemented
- [ ] User provided NEPSE index endpoint → implemented
- [ ] Scoring produces non-empty buy and sell candidate lists with context data
- [ ] Caution detection working — stocks in both lists flagged correctly

### Phase 3 Complete When:
- [ ] AI call succeeds end-to-end
- [ ] Response is valid JSON matching the defined schema
- [ ] Buy and sell watchlists print to terminal with all columns
- [ ] HTML report opens correctly in Firefox or Chrome
- [ ] Fallback list activates correctly when AI is unavailable

### Phase 4 Complete When:
- [ ] Historical comparison loads last 5 sessions
- [ ] Signal trend labels (Strengthening / Stable / Weakening / New) appear in output
- [ ] Broker flip detection works and logs flips found
- [ ] Session archive grows by one file per run

### Phase 5 Complete When:
- [ ] User provided financial fundamentals endpoint → implemented
- [ ] User provided 52-week high/low endpoint → implemented
- [ ] User provided upcoming events data → implemented
- [ ] Supply risk flags appear in sell watchlist reasoning

---

## 16. Testing Each Phase

### Test Authentication Only

```bash
cd ~/nepse_intelligence
source venv/bin/activate

python -c "
import asyncio
from playwright.async_api import async_playwright
import login, config

async def test():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=config.HEADLESS)
        context = await browser.new_context(user_agent=config.USER_AGENT)
        page = await context.new_page()
        result = await login.ensure_authenticated(context, page)
        print('Auth result:', result)
        print('session.json exists:', config.SESSION_FILE.exists())
        await browser.close()

asyncio.run(test())
"
```

Expected output:
```
2026-04-25 15:30:00 INFO     Attempting session restore...
2026-04-25 15:30:01 INFO     ✓ Session restored from disk
Auth result: True
session.json exists: True
```

### Test a Single Fetch

```bash
python -c "
import asyncio
import fetcher

async def test():
    data = await fetcher.fetch_top_accumulation('today')
    broker_ids = list(data.keys())
    print('Broker IDs in response:', broker_ids[:5])
    if broker_ids:
        first_broker = broker_ids[0]
        stocks = data[first_broker]
        print(f'Broker {first_broker} first stock:', stocks[0] if stocks else 'empty')

asyncio.run(test())
"
```

### Force Fresh Login

```bash
rm session.json
python run_analysis.py
```

### Full Run

```bash
python run_analysis.py
```

---

## 17. What NOT to Build Yet

The following must NOT be implemented until the user explicitly provides the information listed:

| Feature | What Is Needed Before Building |
|---|---|
| `fetch_market_summary()` | User provides exact curl command + full sample JSON response |
| `fetch_top_gainers()` | User provides exact curl command + full sample JSON response |
| `fetch_top_losers()` | User provides exact curl command + full sample JSON response |
| `fetch_top_volume()` | User provides exact curl command + full sample JSON response |
| `fetch_nepse_index()` | User provides exact curl command + full sample JSON response |
| `fetch_52w_high_low()` | User provides exact curl command + full sample JSON response |
| `fetch_financials()` | User provides exact curl command + full sample JSON response |
| `fetch_upcoming_events()` | User provides exact curl command + full sample JSON response |
| Sector mapping | User provides broker_registry.json and symbol-to-sector mapping |
| Additional date ranges | User confirms exact strings (e.g. "1_month") |
| ML scoring (XGBoost) | Not in scope for v1.0 per requirements doc |
| Automated scheduling | Not in scope for Phase 1-5 per requirements doc |

**When user provides a new endpoint:**
1. Add the path to `config.py` under the appropriate `ENDPOINT_X` variable
2. Remove the `None` placeholder and add the actual string
3. Implement the function in `fetcher.py` replacing the `NotImplementedError` stub
4. Update this document to reflect the change

---

*NEPSE Intelligence Platform - AI Agent Build Guide v1.0 - April 2026*
*Source of truth for all implementation decisions.*
*Update this document before changing any code.*
