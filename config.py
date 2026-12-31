"""
config.py - Central configuration for NEPSE Intelligence Platform.
All values come from .env. Nothing is hardcoded except URLs and defaults.
Source of truth: login.md (authentication) + requirements doc (analysis).
"""

import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).parent.resolve()
SESSION_FILE = BASE_DIR / "session.json"
SESSIONS_DIR = BASE_DIR / "sessions"
OUTPUT_DIR = BASE_DIR / "output"
DATA_DIR = BASE_DIR / "data"
BROKER_REGISTRY_FILE = DATA_DIR / "broker_registry.json"

SESSIONS_DIR.mkdir(exist_ok=True)
OUTPUT_DIR.mkdir(exist_ok=True)
DATA_DIR.mkdir(exist_ok=True)

EMAIL = os.getenv("NEPSE_EMAIL", "")
PASSWORD = os.getenv("NEPSE_PASSWORD", "")

FSK = os.getenv("SASTOSHARE_FSK", "")

LOGIN_URL = "https://nepsealpha.com/login"
CHART_URL = "https://nepsealpha.com/trading/chart?symbol=NEPSE"
BASE_API_URL = "https://nepsealpha.com"

ENDPOINT_TOP_ACCUMULATION = "/sastoshare/floorsheet/top-accumulation"
ENDPOINT_BROKER_PICKS = "/sastoshare/ajax/floorsheet/broker-picks"
ENDPOINT_BROKER_HOLDINGS = "/sastoshare/swing-traders/floor-sheet"
ENDPOINT_PROMOTER_LOCK = "/sastoshare/ajax/promoter_lock"
ENDPOINT_BROKER_HOLDING_CHANGES = "/sastoshare/dealers/filter/cumulative"

# Market Summary Endpoints
ENDPOINT_GAINER_LOOSER = "/sastoshare/home-summary/looser-gainer"
ENDPOINT_PRICES = "/sastoshare/home-summary/prices"
ENDPOINT_HOME_SUMMARY = "/sastoshare/home-summary/weekly-monthly-gain"

ENDPOINT_MARKET_SUMMARY = None
ENDPOINT_DIVIDEND_HISTORY = "/sastoshare/dividend-book/book-trend"
INERTIA_VERSION = "4bb971092e7e75558cf16ff447cf0941"
ENDPOINT_STOCK_FUNDAMENTALS = "/ajax/signals"
ENDPOINT_STOCK_FINANCIALS = "/sastoshare/tearsheet/filter/financials"
ENDPOINT_FINANCIALS_MENU = "/ajax/financials-menu"
ENDPOINT_PRICE_SUMMARY = "/sastoshare/tearsheet/filter/price-summary"
ENDPOINT_PRICE_PERFORMANCE = "/sastoshare/tearsheet/filter/price-performance"
ENDPOINT_UPCOMING_EVENTS = None
ENDPOINT_SECTOR_GROWTH = "/sastoshare/tearsheet/filter/growth"
ENDPOINT_TEARSHEET = "/sastoshare/tearsheet"
ENDPOINT_DIVIDEND = "/sastoshare/tearsheet/filter/dividend"
ENDPOINT_TRADER_VOLUME_SENTIMENT = "/sastoshare/ajax/buy-sell-depth"

KNOWN_SECTORS = [
    "BANKING", "DEVBANK", "HYDROPOWER", "MANUFACTURE", "FINANCE",
    "LIFEINSU", "NONLIFEINSU", "MICROFINANCE", "HOTELS", "INVESTMENT", "OTHERS",
]

CONFIRMED_RANGES = ["today", "1_week", "2_week"]
BROKER_HOLDING_RANGES = ["today", "week", "month", "3_month", "1_year"]
BROKER_PICK_RANGES = ["today", "week", "month", "3_month", "1_year"]

TOP_10_BROKERS = ["58", "42", "34", "45", "57", "49", "17", "39", "38", "48"]

HEADLESS = os.getenv("HEADLESS", "true").lower() == "true"
VIEWPORT_WIDTH = int(os.getenv("VIEWPORT_WIDTH", "1600"))
VIEWPORT_HEIGHT = int(os.getenv("VIEWPORT_HEIGHT", "900"))
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36"
)

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "openai/gpt-oss-120b")
SINGLE_STOCK_MODEL = os.getenv("SINGLE_STOCK_MODEL") or OPENROUTER_MODEL
OPENROUTER_MAX_TOKENS = int(os.getenv("OPENROUTER_MAX_TOKENS", "8000"))
OPENROUTER_REASONING_EFFORT = os.getenv("OPENROUTER_REASONING_EFFORT", "high").strip()
OPENROUTER_BASE_URL = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")

PRE_FILTER_TOP_N = int(os.getenv("PRE_FILTER_TOP_N", "50"))
WATCHLIST_SIZE = int(os.getenv("WATCHLIST_SIZE", "10"))
BROKER_HOLDINGS_MAX_SYMBOLS = int(os.getenv("BROKER_HOLDINGS_MAX_SYMBOLS", "10"))
HISTORY_SESSIONS = 5
SESSION_RETENTION_DAYS = int(os.getenv("SESSION_RETENTION_DAYS", "90"))
CONCURRENCY_LIMIT = int(os.getenv("CONCURRENCY_LIMIT", "3"))

CONTEXT_OPTIONS = {
    "viewport": {"width": VIEWPORT_WIDTH, "height": VIEWPORT_HEIGHT},
    "user_agent": USER_AGENT,
    "base_url": BASE_API_URL,
    "locale": "en-US",
    "timezone_id": "Asia/Kathmandu",
    "permissions": ["geolocation"],
}

# Broker tier weights for accumulation/distribution signal quality
BROKER_TIER_WEIGHTS = {
    "58": 2.0, "42": 2.0, "34": 2.0,           # Tier 1 — highest influence
    "45": 1.5, "57": 1.5, "49": 1.5, "17": 1.5,  # Tier 2 — significant
    "39": 1.0, "38": 1.0, "48": 1.0,           # Tier 3 — standard
}
DEFAULT_BROKER_WEIGHT = 0.5  # for brokers outside the top 10

# PE ratio thresholds — aligned between scorer and AI
PE_BUY_MAX = 30     # above this, buy scorer bonus (+1) doesn't apply
PE_SELL_MIN = 40    # above this, sell scorer bonus (+1) applies; matches AI high_pe risk flag

API_HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "X-Requested-With": "XMLHttpRequest",
    "Referer": "https://nepsealpha.com/sastoshare/floorsheet/top-accumulation",
    "sec-ch-ua-full-version-list": '"Google Chrome";v="147.0.7727.101", "Not.A/Brand";v="8.0.0.0", "Chromium";v="147.0.7727.101"',
    "sec-ch-ua": '"Google Chrome";v="147", "Not.A/Brand";v="8", "Chromium";v="147"',
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-bitness": '"64"',
    "sec-ch-ua-model": '""',
    "sec-ch-ua-arch": '"x86"',
    "sec-ch-ua-platform": '"Linux"',
    "sec-ch-ua-full-version": '"147.0.7727.101"',
    "sec-ch-ua-platform-version": '""',
    "Sec-Fetch-Dest": "empty",
    "Sec-Fetch-Mode": "cors",
    "Sec-Fetch-Site": "same-origin",
    "User-Agent": USER_AGENT,
}


def validate_config() -> None:
    """
    Call this at startup. Raises ValueError if any required variable is missing.
    This prevents silent failures from missing credentials.
    """
    required = {
        "NEPSE_EMAIL": EMAIL,
        "NEPSE_PASSWORD": PASSWORD,
        "SASTOSHARE_FSK": FSK,
        "OPENROUTER_API_KEY": OPENROUTER_API_KEY,
    }
    missing = [name for name, value in required.items() if not value]
    if missing:
        raise ValueError(
            f"Missing required environment variables: {', '.join(missing)}\n"
            f"Add them to your .env file and try again."
        )
