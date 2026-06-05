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
import random
from typing import Any
import httpx

import config
import logger


_REQUEST_CONTEXT = None
_BROWSER_PAGE = None

# API Call Statistics
class CallStats:
    def __init__(self):
        self.categories = {
            "Accumulation/Distribution": 0,
            "Broker Picks": 0,
            "Broker Holdings": 0,
            "Market Summary": 0,
            "Dividend History": 0,
            "Promoter Lock": 0,
            "Dealer Cumulative": 0,
            "Stock Fundamentals": 0,
            "Price Summary": 0,
            "Price Performance": 0,
        }

    def track(self, path: str):
        if config.ENDPOINT_TOP_ACCUMULATION in path:
            self.categories["Accumulation/Distribution"] += 1
        elif config.ENDPOINT_BROKER_PICKS in path:
            self.categories["Broker Picks"] += 1
        elif config.ENDPOINT_BROKER_HOLDINGS in path:
            self.categories["Broker Holdings"] += 1
        elif config.ENDPOINT_DIVIDEND_HISTORY in path:
            self.categories["Dividend History"] += 1
        elif config.ENDPOINT_PROMOTER_LOCK in path:
            self.categories["Promoter Lock"] += 1
        elif config.ENDPOINT_BROKER_HOLDING_CHANGES in path:
            self.categories["Dealer Cumulative"] += 1
        elif config.ENDPOINT_STOCK_FUNDAMENTALS in path:
            self.categories["Stock Fundamentals"] += 1
        elif config.ENDPOINT_STOCK_FINANCIALS in path:
            self.categories["Stock Fundamentals"] += 1
        elif config.ENDPOINT_FINANCIALS_MENU in path:
            self.categories["Stock Fundamentals"] += 1
        elif config.ENDPOINT_PRICE_SUMMARY in path:
            self.categories["Price Summary"] += 1
        elif config.ENDPOINT_PRICE_PERFORMANCE in path:
            self.categories["Price Performance"] += 1
        else:
            self.categories["Market Summary"] += 1

    def get_summary(self) -> str:
        items = [f"{cat}: {count} calls" for cat, count in self.categories.items() if count > 0]
        return " | ".join(items)

stats = CallStats()


def set_request_context(request_context) -> None:
    """Stores an authenticated Playwright request context for API calls."""
    global _REQUEST_CONTEXT
    _REQUEST_CONTEXT = request_context


def set_browser_page(page) -> None:
    """Stores an authenticated browser page for same-origin API fetch calls."""
    global _BROWSER_PAGE
    _BROWSER_PAGE = page


async def close_request_context() -> None:
    """Closes and clears stored API fetch state."""
    global _REQUEST_CONTEXT, _BROWSER_PAGE
    _BROWSER_PAGE = None
    if _REQUEST_CONTEXT is None:
        return

    request_context = _REQUEST_CONTEXT
    _REQUEST_CONTEXT = None
    await request_context.dispose()


async def human_delay(min_sec: float = 1.6, max_sec: float = 6.0) -> None:
    """
    Introduces a random delay to mimic human behavior.
    Uses a distribution that favors shorter delays but allows for longer 'thinking' pauses.
    """
    # 90% of the time, use a normal range
    if random.random() < 0.9:
        delay = random.uniform(min_sec, max_sec)
    else:
        # 10% of the time, simulate a longer distraction/thinking period
        delay = random.uniform(10.0, 24.0)

    logger.debug(f"Human delay: {delay:.2f}s")
    await asyncio.sleep(delay)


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

    return {
        cookie["name"]: cookie["value"]
        for cookie in cookies_list
        if isinstance(cookie, dict) and "name" in cookie and "value" in cookie
    }


def _load_fsk_from_cookies() -> str:
    """
    Extracts the 'fsk' cookie value from session.json.
    The fsk token is set by NepseAlpha after login and is required
    as a query parameter for httpx/APIRequestContext API calls.
    """
    try:
        cookies = _load_cookies()
        return cookies.get("fsk", "")
    except FileNotFoundError:
        logger.warning("session.json not found when loading FSK token")
        return ""
    except json.JSONDecodeError:
        logger.warning("session.json is corrupted, cannot load FSK token")
        return ""


async def _get_with_browser_page(path: str, params: dict[str, str], headers: dict[str, str] | None = None, _cf_retries: int = 0, _pipe_retries: int = 0, _fetch_retries: int = 0) -> tuple[int, Any]:
    """
    Uses the authenticated page's native fetch.

    SastoShare accepts same-origin browser fetches for these endpoints but may
    reject Playwright APIRequestContext requests even with the same cookies.
    The FSK token is now included — config.FSK is updated with the real token
    from browser cookies after login (see run_analysis.py _create_authenticated_request_context).
    Removing FSK caused HTTP 422 on /sastoshare/swing-traders/floor-sheet (2026-05-25).
    """
    # Keep FSK param — the API requires it even with browser cookies.
    # config.FSK is updated with the real value from cookies after login.
    params = dict(params)  # shallow copy to avoid mutating caller

    if headers is None:
        headers = {
            "Accept": "application/json, text/plain, */*",
            "X-Requested-With": "XMLHttpRequest",
        }

    try:
        result = await _BROWSER_PAGE.evaluate(
            """async ({path, params, headers}) => {
            const url = new URL(path, window.location.origin);
            for (const [key, value] of Object.entries(params)) {
                url.searchParams.set(key, value);
            }

            const response = await fetch(url.toString(), {
                headers: headers,
                credentials: "same-origin",
            });
            return {
                status: response.status,
                text: await response.text(),
            };
        }""",
            {"path": path, "params": params, "headers": headers},
        )
    except Exception as e:
        msg = str(e)
        # Browser pipe closed (EPIPE / TargetClosed) — retry once after short sleep
        if (_pipe_retries < 1 and
                ("EPIPE" in msg or "Target closed" in msg or "Connection closed" in msg or
                 "Target page, context or browser has been closed" in msg)):
            logger.warning(f"Browser pipe error for {path}: {msg[:80]} — retrying after 2s...")
            await asyncio.sleep(2)
            return await _get_with_browser_page(path, params, headers, _cf_retries=_cf_retries, _pipe_retries=_pipe_retries + 1, _fetch_retries=_fetch_retries)
        # Browser fetch() failed — page state may be stale or Cloudflare blocked
        if "Failed to fetch" in msg or "NetworkError" in msg:
            if _fetch_retries >= 2:
                raise
            logger.warning(f"Browser fetch failed for {path}: {msg[:80]} — reloading page and retrying...")
            from login import apply_stealth, wait_for_cloudflare, _click_turnstile_checkbox
            try:
                await _BROWSER_PAGE.goto(config.BASE_API_URL, wait_until="domcontentloaded", timeout=30000)
            except Exception:
                try:
                    await _BROWSER_PAGE.reload(wait_until="domcontentloaded")
                except Exception:
                    await asyncio.sleep(10)
            await apply_stealth(_BROWSER_PAGE)
            await wait_for_cloudflare(_BROWSER_PAGE, timeout_ms=30000)
            await _click_turnstile_checkbox(_BROWSER_PAGE)
            await asyncio.sleep(10)
            return await _get_with_browser_page(path, params, headers, _cf_retries=_cf_retries, _fetch_retries=_fetch_retries + 1)
        raise

    if result["status"] == 200:
        try:
            return result["status"], json.loads(result["text"])
        except json.JSONDecodeError:
            return result["status"], result["text"]

    # Cloudflare detection in browser fetch
    if "<title>Just a moment...</title>" in result["text"] or "cf-browser-verification" in result["text"]:
        if _cf_retries >= 2:
            raise Exception(f"Cloudflare challenge not resolved after {_cf_retries} retries for {path}")
        logger.warning(f"Cloudflare detected during fetch of {path}. Attempting resolution...")
        from login import apply_stealth, wait_for_cloudflare, _click_turnstile_checkbox
        # Navigate to safe page to clear CF state before retry
        try:
            await _BROWSER_PAGE.goto(config.BASE_API_URL, wait_until="domcontentloaded", timeout=30000)
        except Exception:
            try:
                await _BROWSER_PAGE.reload(wait_until="domcontentloaded")
            except Exception:
                await asyncio.sleep(10)
        await apply_stealth(_BROWSER_PAGE)
        await wait_for_cloudflare(_BROWSER_PAGE, timeout_ms=30000)
        await _click_turnstile_checkbox(_BROWSER_PAGE)
        # Extra delay to avoid looking like a bot
        await asyncio.sleep(3)
        logger.info(f"Retrying fetch of {path} after Cloudflare resolution...")
        return await _get_with_browser_page(path, params, headers, _cf_retries=_cf_retries + 1)

    return result["status"], result["text"]


async def _get(path: str, params: dict[str, str], headers: dict[str, str] | None = None) -> Any:
    """
    Makes a GET request to the NepseAlpha API with retry logic.

    Parameters:
        path:   API endpoint path (e.g. config.ENDPOINT_TOP_ACCUMULATION)
        params: Query parameters dict

    Returns:
        Parsed JSON response (dict or list), or None for HTTP 422/500 (unprocessable/server error).

    Raises:
        Exception if all 3 retries fail.
    """
    url = config.BASE_API_URL + path
    max_retries = 3
    delay = 10

    # Build a loggable version of params with credentials masked.
    def _safe_params(p: dict) -> str:
        return "&".join(
            f"{k}=***" if k in ("fsk",) else f"{k}={v}"
            for k, v in p.items()
        )

    for attempt in range(1, max_retries + 1):
        try:
            # Human-like delay before firing the request (jitter)
            if attempt > 1:
                # Longer delay on retries to look like a human reconsidering
                await human_delay(6.0, 14.0)
            else:
                await human_delay(1.0, 5.0)

            if _BROWSER_PAGE is not None:
                transport = "browser-page"
                logger.debug(
                    f"API GET [{transport}] {path}?{_safe_params(params)}"
                    + (f" (attempt {attempt}/{max_retries})" if attempt > 1 else "")
                )
                status_code, response_data = await _get_with_browser_page(path, params, headers)
            elif _REQUEST_CONTEXT is not None:
                transport = "request-context"
                logger.debug(
                    f"API GET [{transport}] {path}?{_safe_params(params)}"
                    + (f" (attempt {attempt}/{max_retries})" if attempt > 1 else "")
                )
                response = await _REQUEST_CONTEXT.get(path, params=params, headers=headers)
                status_code = response.status
            else:
                transport = "httpx"
                logger.debug(
                    f"API GET [{transport}] {path}?{_safe_params(params)}"
                    + (f" (attempt {attempt}/{max_retries})" if attempt > 1 else "")
                )
                cookies = _load_cookies()
                merged_headers = {**config.API_HEADERS, **(headers or {})}
                async with httpx.AsyncClient(
                    headers=merged_headers,
                    cookies=cookies,
                    timeout=30.0,
                    follow_redirects=True,
                ) as client:
                    response = await client.get(url, params=params)
                status_code = response.status_code

            if status_code == 200:
                stats.track(path)
                logger.debug(f"API GET [{transport}] {path} → HTTP {status_code} OK")
                if _BROWSER_PAGE is not None:
                    return response_data
                if _REQUEST_CONTEXT is not None:
                    return await response.json()
                return response.json()

            if status_code in (401, 403):
                logger.warning(
                    f"[{path}] HTTP {status_code} - session may have expired. "
                    f"Delete session.json and re-run to force fresh login."
                )
                raise Exception(
                    f"HTTP {status_code} on {path}. "
                    f"Delete session.json and re-run."
                )

            if status_code in (422, 500):
                logger.warning(
                    f"[{path}] HTTP {status_code} — unprocessable/server error, not retrying. "
                    f"Skipping {path}."
                )
                return None

            logger.warning(
                f"[{path}] Attempt {attempt}/{max_retries} - HTTP {status_code}. "
                f"Retrying in {delay}s..."
            )

        except Exception as e:
            if "HTTP 401" in str(e) or "HTTP 403" in str(e):
                logger.error(f"[{path}] Authentication failed: {e}")
                raise
            if attempt == max_retries:
                logger.error(f"[{path}] All {max_retries} attempts failed: {e}")
                raise
            logger.warning(
                f"[{path}] Attempt {attempt}/{max_retries} failed: {e}. "
                f"Retrying in {delay}s..."
            )

        await asyncio.sleep(delay)

    raise Exception(f"Failed to fetch {path} after {max_retries} attempts.")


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


async def fetch_broker_picks(broker_id: str, date_range: str) -> dict:
    """
    Fetches broker-level picks (top buy/sell) for a specific broker.

    Parameters:
        broker_id:  Broker number (e.g. "58", "34")
        date_range: One of config.BROKER_PICK_RANGES

    Returns:
        dict containing:
            "top_buy":  List of 10 records sorted by buy_amount DESC
            "top_sell": List of 10 records sorted by sell_amount DESC
    """
    logger.debug(f"Fetching broker picks - broker={broker_id}, range={date_range}")
    params = {
        "fsk": config.FSK,
        "broker": broker_id,
        "selectedDateType": date_range,
    }
    data = await _get(config.ENDPOINT_BROKER_PICKS, params)

    # API returns a list of objects. We need to split into Buy and Sell.
    if not isinstance(data, list):
        # Handle case where response is wrapped in a dict
        if isinstance(data, dict):
            if "summary" in data:
                data = data["summary"]
            elif "data" in data:
                data = data["data"]
            else:
                logger.warning(
                    f"fetch_broker_picks({broker_id}, {date_range}): "
                    f"API returned unexpected dict keys: {list(data.keys())[:5]}. "
                    f"First 200 chars: {str(data)[:200]}"
                )
                return {"top_buy": [], "top_sell": []}
        else:
            logger.warning(
                f"fetch_broker_picks({broker_id}, {date_range}): "
                f"API returned non-dict/non-list type {type(data).__name__}. "
                f"Value: {str(data)[:200]}"
            )
            return {"top_buy": [], "top_sell": []}

    # Sorting logic as per docs/broker-picks.md
    # 1. Top Accumulation (Buy)
    top_buy_raw = sorted(
        data,
        key=lambda x: float(x.get("buy_amount") or 0),
        reverse=True
    )[:10]

    # 2. Top Distribution (Sell)
    top_sell_raw = sorted(
        data,
        key=lambda x: float(x.get("sell_amount") or 0),
        reverse=True
    )[:10]

    def format_item(item):
        return {
            "symbol": item.get("symbol", ""),
            "buy_qty": str(item.get("buy_qty", "0")),
            "buy_amount": str(item.get("buy_amount", "0")),
            "sell_qty": str(item.get("sell_qty", "0")),
            "sell_amount": str(item.get("sell_amount", "0")),
            "close": str(item.get("close", "")),
            "chg": item.get("chg", 0)
        }

    return {
        "top_buy": [format_item(x) for x in top_buy_raw],
        "top_sell": [format_item(x) for x in top_sell_raw]
    }


async def fetch_broker_holdings(symbol: str, date_range: str) -> Any:
    """
    Fetches broker-level holdings for a specific stock.

    Parameters:
        symbol:     Stock ticker (e.g. "ADBL", "NHPC")
        date_range: One of config.BROKER_HOLDING_RANGES

    Returns:
        API response - exact structure to be documented by user.
        Raises RuntimeError on HTTP 422/500 (server unprocessable/error).
    """
    if date_range not in config.BROKER_HOLDING_RANGES:
        raise ValueError(
            f"Invalid broker holding date_range '{date_range}'. "
            f"Must be one of: {config.BROKER_HOLDING_RANGES}"
        )

    logger.debug(f"Fetching broker holdings - symbol={symbol}, range={date_range}")
    params = {
        "fsk": config.FSK,
        "symbol": symbol,
        "selectedDateType": date_range,
        "last": "10000",
    }
    data = await _get(config.ENDPOINT_BROKER_HOLDINGS, params)
    if data is None:
        raise RuntimeError(f"HTTP 422/500 — broker holdings API rejected request for {symbol}/{date_range}")
    return data


async def fetch_top_volume() -> Any:
    """Fetches top turnover (volume) stocks for today."""
    data = await fetch_home_summary()
    if isinstance(data, dict):
        return data.get("turnover_daily", [])
    return []


async def fetch_looser_gainer(list_type: str = "gainer") -> Any:
    """
    Fetches daily top gainers or losers.
    list_type: "gainer" or "looser"
    """
    # Use the 'fs' value provided in the docs as defaults
    fs_val = "30-17-15" if list_type == "gainer" else "30-17-52"
    params = {
        "fsk": config.FSK,
        "filter": "all",
        "type": list_type,
        "fs": fs_val,
    }
    return await _get(config.ENDPOINT_GAINER_LOOSER, params)


async def fetch_nepse_index(symbol: str = "NEPSE") -> Any:
    """Fetches current NEPSE index prices and change."""
    params = {
        "fsk": config.FSK,
        "symbol": symbol,
    }
    return await _get(config.ENDPOINT_PRICES, params)


async def fetch_home_summary() -> Any:
    """
    Fetches the home summary containing weekly/monthly gainers, losers, and turnover data.
    """
    params = {"fsk": config.FSK}
    return await _get(config.ENDPOINT_HOME_SUMMARY, params)


async def fetch_market_summary() -> Any:
    """[NOT IMPLEMENTED] Fetch LTP, volume, buy/sell qty, change for all stocks."""
    raise NotImplementedError(
        "fetch_market_summary: endpoint not yet provided by user. "
        "Share the curl command and sample response to implement this."
    )


async def fetch_top_gainers() -> Any:
    """Fetches top gainers for today."""
    return await fetch_looser_gainer("gainer")


async def fetch_top_losers() -> Any:
    """Fetches top losers for today."""
    return await fetch_looser_gainer("looser")


async def fetch_52w_high_low(symbol: str) -> Any:
    """[NOT IMPLEMENTED] Fetch 52-week high and low for a stock."""
    raise NotImplementedError("fetch_52w_high_low: endpoint not yet provided by user.")


async def fetch_financials(symbol: str) -> Any:
    """[NOT IMPLEMENTED] Fetch EPS, PE, book value, ROE for a stock."""
    raise NotImplementedError("fetch_financials: endpoint not yet provided by user.")

async def fetch_dividend_history() -> list[dict]:
    """
    Fetches the dividend history for all stocks for the last 10 years.
    Returns:
        list of dividend history records.
    """
    params = {
        "xs": "2245-58213",  # Random token from the curl
    }
    headers = {
        "X-Inertia": "true",
        "X-Inertia-Version": config.INERTIA_VERSION,
        "Accept": "application/json",
    }
    data = await _get(config.ENDPOINT_DIVIDEND_HISTORY, params, headers=headers)

    if isinstance(data, dict) and "props" in data:
        return data["props"].get("book_trend", [])

    return []


async def fetch_dividend(symbol: str) -> dict:
    """
    Fetches dividend history for a single stock.
    Uses the per-stock dividend endpoint: /sastoshare/tearsheet/filter/dividend
    """
    logger.debug(f"Fetching dividend for {symbol}...")
    params = {"fsk": config.FSK, "symbol": symbol}
    data = await _get(config.ENDPOINT_DIVIDEND, params)
    if isinstance(data, dict):
        return data
    return {}


_TRADER_VOLUME_PERIODS = ["1D", "1W", "1M", "3M"]


async def fetch_trader_volume_sentiment(time_line: str = "1D") -> dict:
    """
    Fetches trader volume sentiment data for a given time period.
    time_line: "1D", "1W", "1M", or "3M"
    """
    logger.debug(f"Fetching trader volume sentiment for {time_line}...")
    params = {
        "fsk": config.FSK,
        "metric": "amount",
        "time_line": time_line,
    }
    data = await _get(config.ENDPOINT_TRADER_VOLUME_SENTIMENT, params)
    if isinstance(data, dict):
        return data
    return {}


async def fetch_promoter_lock() -> list[dict]:
    """
    Fetches promoter lock-in period information for all stocks.
    """
    params = {"fsk": config.FSK}
    data = await _get(config.ENDPOINT_PROMOTER_LOCK, params)
    
    if isinstance(data, list):
        return data
    if isinstance(data, dict) and "data" in data:
        return data["data"]
    
    return []

async def fetch_broker_holding_changes(symbol: str = None) -> dict:
    """
    Fetches cumulative dealer (broker) holdings changes.
    """
    params = {"fsk": config.FSK}
    if symbol:
        params["symbol"] = symbol
        
    data = await _get(config.ENDPOINT_BROKER_HOLDING_CHANGES, params)
    if isinstance(data, dict):
        return data
    logger.warning(
        f"fetch_broker_holding_changes({symbol}): "
        f"API returned non-dict type {type(data).__name__}. "
        f"Value: {str(data)[:200]}"
    )
    return {}

async def fetch_stock_fundamentals(symbol: str) -> dict:
    """
    Fetches stock fundamentals (EPS, PE, sector, 52-week high/low, etc.)
    from the NepseAlpha signals page.
    """
    logger.debug(f"Fetching fundamentals for {symbol}...")
    path = f"{config.ENDPOINT_STOCK_FUNDAMENTALS}/{symbol}"
    params = {"fsk": config.FSK}
    data = await _get(path, params)
    if isinstance(data, dict) and "html" in data:
        return _parse_fundamentals_html(data["html"])
    return {}


def _parse_fundamentals_html(html: str) -> dict:
    """
    Parses the HTML from /ajax/signals/{symbol} which contains a statistical
    performance table with: Alpha, Beta, Sharpe, VAR, 50D vol, 1Y Yield,
    52-week high/low, LTP, All Time High/Low.
    Also extracts sector from page text.
    """
    from bs4 import BeautifulSoup
    import re

    soup = BeautifulSoup(html, "html.parser")
    result: dict = {}

    def _pct(v):
        if v is None or str(v).strip() in ("", "-", ".", "N/A", "null"):
            return None
        m = re.search(r'([\-\d.]+)', str(v).replace(',', ''))
        if m:
            try:
                return float(m.group(1))
            except (ValueError, TypeError):
                pass
        return None

    def _num(v):
        if v is None or str(v).strip() in ("", "-", ".", "N/A", "null"):
            return None
        try:
            return float(str(v).replace(',', '').replace('%', '').strip())
        except (ValueError, TypeError):
            return None

    # Find the performance table: first <table> inside .box
    table = soup.find("table")
    if table:
        tbody = table.find("tbody")
        if tbody:
            cells = tbody.find_all("td")
            if len(cells) >= 10:
                result["alpha_annualized"]   = _pct(cells[0].get_text(strip=True) if len(cells) > 0 else None)
                result["beta_3_month"]        = _num(cells[1].get_text(strip=True) if len(cells) > 1 else None)
                result["sharpe_ratio"]       = _num(cells[2].get_text(strip=True) if len(cells) > 2 else None)
                result["value_at_risk_95_percent"]           = _pct(cells[3].get_text(strip=True) if len(cells) > 3 else None)
                result["volatility_50_day"]     = _pct(cells[4].get_text(strip=True) if len(cells) > 4 else None)
                result["yield_1_year"]        = _pct(cells[5].get_text(strip=True) if len(cells) > 5 else None)
                # cell[6] = 52-week high/low parsed below via regex
                # cell[7] = LTP
                ltp_raw = cells[7].get_text(strip=True) if len(cells) > 7 else None
                if ltp_raw:
                    result["last_traded_price"] = _num(ltp_raw)
                result["all_time_high"]      = _num(cells[8].get_text(strip=True) if len(cells) > 8 else None)
                result["all_time_low"]       = _num(cells[9].get_text(strip=True) if len(cells) > 9 else None)

    # 52-week high/low — regex on NPR.XXX/NPR.XXX pattern
    for cell in soup.find_all("td"):
        text = cell.get_text(strip=True)
        m = re.search(r'NPR\.?\s*([\d.]+)\s*/\s*NPR\.?\s*([\d.]+)', text)
        if m:
            try:
                result["week_52_high"] = float(m.group(1))
                result["week_52_low"] = float(m.group(2))
            except ValueError:
                pass
            break

    # Sector — search page for JSON or text
    for div in soup.find_all("div"):
        txt = div.get_text(strip=True)
        if txt and "sector" in txt.lower() and len(txt) < 100:
            m = re.search(r'"sector"\s*:\s*"([^"]+)"', txt)
            if m:
                result["sector"] = m.group(1)
                break
    for cell in soup.find_all(["td", "th", "span", "div"]):
        text = cell.get_text(strip=True)
        if "sector" in text.lower() and ":" in text:
            val = text.split(":", 1)[1].strip()
            if val and len(val) < 60:
                result["sector"] = val
                break

    # Parse additional tables (Fundamental Signal, Technical Signal)
    tables = soup.find_all("table")
    for ti, tbl in enumerate(tables):
        if ti == 0:
            continue
        rows = tbl.find_all("tr")
        for row in rows:
            cells = row.find_all("td")
            if len(cells) < 2:
                continue
            label = cells[0].get_text(strip=True)
            raw_val = cells[1].get_text(strip=True) if len(cells) > 1 else ""
            if not label or not raw_val or raw_val in ("-", ".", "N/A"):
                continue
            key = _indicator_to_key(label)
            if key:
                num = _num(raw_val)
                result[key] = num if num is not None else raw_val

    logger.debug(f"Parsed fundamentals ({len(result)} fields): {result}")
    return result


_INDICATOR_MAP = {
    "pbv": "pbv",
    "dividend yield": "dividend_yield",
    "payout ratio": "payout_ratio",
    "qoq earnings growth": "qoq_earnings_growth",
    "yoy earnings growth": "yoy_earnings_growth",
    "distance from graham number": "distance_from_graham_number",
    "debt to equity": "debt_to_equity",
    "rsi 14": "rsi_14",
    "mfi 14": "mfi_14",
    "price relative strength": "price_relative_strength",
    "%b": "percent_b",
    "stochastic 14": "stochastic_14",
    "macd": "macd",
}

def _indicator_to_key(label: str) -> str | None:
    """Map indicator display name to clean field key."""
    cleaned = label.strip().lower().replace("®", "").replace("™", "").strip()
    return _INDICATOR_MAP.get(cleaned)


async def fetch_tearsheet_inertia(symbol: str) -> dict:
    """Extracts financial data from the already-loaded tearsheet page DOM.

    The page was already navigated to /sastoshare/tearsheet/{symbol} by
    run_analysis.py before calling this function.  We extract EPS, PE, Book
    Value, ROE, Market Cap, sector, etc. from the page text directly instead
    of making a second Inertia AJAX request (which the site now rejects with
    HTTP 409).

    Requires _BROWSER_PAGE to be set and currently showing the tearsheet page.
    """
    if _BROWSER_PAGE is None:
        logger.warning("No browser page available for tearsheet DOM scrape")
        return {}

    import re

    try:
        body_text: str = await _BROWSER_PAGE.evaluate(
            "() => document.body ? document.body.innerText : ''"
        )
    except Exception as e:
        logger.warning(f"Failed to read tearsheet page text for {symbol}: {e}")
        return {}

    if not body_text:
        logger.warning(f"Empty page body for tearsheet [{symbol}]")
        return {}

    result: dict = {}

    def _sf(val: str | None) -> float | None:
        if val is None:
            return None
        try:
            return float(val.replace(",", "").replace("%", "").strip())
        except (ValueError, TypeError):
            return None

    # --- Market Capitalization ---
    m = re.search(r"Market Capitalization\s+NPR\s+([\d,]+(?:\.\d+)?)", body_text)
    if m:
        result["market_cap"] = _sf(m.group(1))

    # --- Sector ---
    m = re.search(r"Sector:\s*(.+)", body_text)
    if m:
        result["sector"] = m.group(1).strip()

    # --- Listed Date ---
    m = re.search(r"Listed Date\s+([A-Z][a-z]{2}\s+\d{1,2}(?:st|nd|rd|th)?,\s*\d{4})", body_text)
    if m:
        result["listed_date"] = m.group(1)

    # --- Promoter / Public holdings ---
    m = re.search(r"Promoter Holding\s+([\d.]+)\s*%", body_text)
    if m:
        result["promoter_holding"] = _sf(m.group(1))
    m = re.search(r"Public Holding\s+([\d.]+)\s*%", body_text)
    if m:
        result["public_holding"] = _sf(m.group(1))

    # --- Financials table row ---
    # The table header: Symbol  Fiscal Year  QoQ Growth  YoY Growth  Margin TTM  Book Value  EPSTTM  ROETTM  PETTM  PB  PSTTM  LTP
    # The data row follows the header line
    fin_match = re.search(
        r"QoQ Growth\s+YoY Growth\s+Margin TTM\s+Book Value\s+EPSTTM\s+ROETTM\s+PETTM\s+PB\s+PSTTM\s+LTP",
        body_text,
    )
    if fin_match:
        remainder = body_text[fin_match.end():]
        data_line = remainder.strip().split("\n")[0] if remainder else ""
        cols = [c.strip() for c in data_line.split("\t")]
        if len(cols) >= 11 and cols[0] == symbol:
            result["fiscal_year"] = cols[1] if cols[1] else None
            result["qoq_growth"] = _sf(cols[2])
            result["yoy_growth"] = _sf(cols[3])
            # cols[4] = Margin TTM (not extracted)
            result["book_value"] = _sf(cols[5])
            result["eps"] = _sf(cols[6])
            result["roe"] = _sf(cols[7])
            result["pe"] = _sf(cols[8])
            result["pb"] = _sf(cols[9])
            # cols[10] = PS TTM (not extracted)
            ltp_val = _sf(cols[11])
            if ltp_val is not None:
                result["ltp"] = ltp_val

    # --- Shares outstanding (for market cap fallback) ---
    m = re.search(r"Shares Outstanding\s+([\d,]+(?:\.\d+)?)\s+Nos", body_text)
    if m:
        shares = _sf(m.group(1))
        result["shares_outstanding"] = shares
        if shares and result.get("ltp") and "market_cap" not in result:
            result["market_cap"] = shares * result["ltp"]

    # --- Additional fields from page text ---
    # Price Relative
    m = re.search(r"Price Relative\s+([\d.]+)", body_text)
    if m:
        result["price_relative"] = _sf(m.group(1))

    # F-Score, Z-Score, G-Score
    m = re.search(r"F-Score[:\s]+(\d+)", body_text)
    if m:
        result["f_score"] = int(m.group(1))
    m = re.search(r"Z-Score[:\s]+([\d.]+)", body_text)
    if m:
        result["z_score"] = _sf(m.group(1))
    m = re.search(r"G-Score[:\s]+(\d+)", body_text)
    if m:
        result["g_score"] = int(m.group(1))

    # Value Rank, Growth Rank
    m = re.search(r"Value Rank[:\s]+([a-zA-Z])", body_text)
    if m:
        result["value_rank"] = m.group(1)
    m = re.search(r"Growth Rank[:\s]+([a-zA-Z])", body_text)
    if m:
        result["growth_rank"] = m.group(1)

    # Hydropower-specific fields (support both format variants)
    m = re.search(r"(?:Per MW Cost|Cost/MW)[:\s]*([\d.]+)\s*Cr", body_text)
    if m:
        result["per_mw_cost"] = _sf(m.group(1))
    m = re.search(r"Installed Capacity[:\s]+([\d.]+)\s*MW", body_text)
    if m:
        result["installed_capacity_mw"] = _sf(m.group(1))
    m = re.search(r"Normal Pay(?:back|\s+Back)[:\s]+([\d.]+)\s*Years?", body_text)
    if m:
        result["normal_payback_years"] = _sf(m.group(1))
    m = re.search(r"Discounted(?: Pay)?(?:back|\s+Back)[:\s]+([\d.]+)\s*Years?", body_text)
    if m:
        result["discounted_payback_years"] = _sf(m.group(1))

    # Growth (raw field from master data)
    m = re.search(r"\bGrowth[:\s]+([\d.]+)", body_text)
    if m:
        result["growth"] = _sf(m.group(1))

    # Size Concentration (from master data)
    m = re.search(r"Size Concentration[:\s]+([a-zA-Z])", body_text)
    if m:
        result["size_concentration"] = m.group(1)

    logger.info(f"Tearsheet [{symbol}]: {len(result)} fields total")
    return result


async def fetch_price_summary(symbol: str) -> list:
    """
    Fetches price history for a stock.
    Returns list of {volume, close, date}.
    """
    logger.debug(f"Fetching price summary for {symbol}...")
    params = {"fsk": config.FSK, "symbol": symbol}
    data = await _get(config.ENDPOINT_PRICE_SUMMARY, params)
    return data if isinstance(data, list) else []


async def fetch_price_performance(symbol: str, sector: str = "") -> dict:
    """
    Fetches price performance (1M, 3M, 6M, 1Y returns) for a stock.
    """
    logger.debug(f"Fetching price performance for {symbol}...")
    params = {"fsk": config.FSK, "symbol": symbol}
    if sector:
        params["sector"] = sector
    data = await _get(config.ENDPOINT_PRICE_PERFORMANCE, params)
    if isinstance(data, dict):
        return data
    if isinstance(data, list) and len(data) > 0:
        return {"monthly_trend": data}
    return {}


async def fetch_stock_financials(symbol: str) -> list:
    """
    Fetches detailed financial statement data for a stock.
    Returns list of {sector, symbol, particular, fiscal_year, value} items.
    """
    logger.debug(f"Fetching financials for {symbol}...")
    params = {"fsk": config.FSK, "symbol": symbol}
    data = await _get(config.ENDPOINT_STOCK_FINANCIALS, params)
    return data if isinstance(data, list) else []


async def fetch_financials_menu(symbol: str) -> dict:
    """
    Fetches the financials menu HTML for a stock and parses it.
    Returns dict with parsed fields (fiscal_years, etc.).
    """
    logger.debug(f"Fetching financials menu for {symbol}...")
    path = f"{config.ENDPOINT_FINANCIALS_MENU}/{symbol}"
    params = {"chart": "none", "login": "1", "fsk": config.FSK}
    data = await _get(path, params)
    if isinstance(data, dict) and "html" in data:
        return _parse_financials_menu_html(data["html"])
    return {}


def _parse_financials_menu_html(html: str) -> dict:
    """Extracts available fiscal years from the financials menu HTML."""
    result = {"fiscal_years": []}
    import re
    for m in re.finditer(
        r'<option\s+value="(\d+)"[^>]*>\s*(\d+-\d+)',
        html
    ):
        result["fiscal_years"].append({
            "value": m.group(1),
            "label": m.group(2),
        })
    logger.debug(f"Parsed {len(result['fiscal_years'])} fiscal years from financials menu.")
    return result


async def fetch_sector_growth(sector: str) -> list[dict]:
    """
    Fetches 3-year and 5-year CAGR data for all stocks in a given sector.
    sector: sector name (e.g. "BANKING", "HYDROPOWER", "MANUFACTURE")
    Returns list of {order, symbol, particular, _3yr_cagr, _5yr_cagr}
    """
    logger.debug(f"Fetching sector growth for {sector}...")
    params = {"fsk": config.FSK, "symbol": sector}
    data = await _get(config.ENDPOINT_SECTOR_GROWTH, params)
    return data if isinstance(data, list) else []


async def fetch_upcoming_events() -> Any:
    """[NOT IMPLEMENTED] Fetch upcoming rights, dividends, FPO, lock-in expiries."""
    raise NotImplementedError("fetch_upcoming_events: endpoint not yet provided by user.")


# ══════════════════════════════════════════════════════════════════════════════
# Concurrent fetch orchestrators (architecture upgrade v1.1)
#
# All calls go through the browser page transport (_BROWSER_PAGE.evaluate).
# nepsealpha.com's Cloudflare WAF rejects non-browser requests, so httpx
# concurrency is not viable.  Calls are gathered concurrently but serialize
# through Playwright's single-page queue.  The semaphore prevents overload,
# and return_exceptions=True prevents cascade failures.
# ══════════════════════════════════════════════════════════════════════════════

# Semaphore to cap concurrent browser-page requests.
_semaphore: asyncio.Semaphore | None = None


def _get_semaphore() -> asyncio.Semaphore:
    global _semaphore
    if _semaphore is None:
        _semaphore = asyncio.Semaphore(config.CONCURRENCY_LIMIT)
    return _semaphore


# ══════════════════════════════════════════════════════════════════════════════
# TIER 1 — Global independent APIs (browser transport, gathered concurrently)
# ══════════════════════════════════════════════════════════════════════════════

async def fetch_all_global(
    steps_requested: set[str] | None = None,
) -> dict[str, Any]:
    """Fires all Tier-1 global API calls concurrently via browser-page transport.

    All calls serialize through Playwright's single-page queue (_BROWSER_PAGE.evaluate).
    The semaphore prevents overload; return_exceptions=True prevents cascade failures.

    Returns dict keyed by canonical stem:
      top_accumulation__today, top_distribution__today, looser_gainer__gainer,
      nepse_index__NEPSE, home_summary, dividend_history, promoter_lock
    """
    tasks: list = []
    keys: list[str] = []

    def _should(step: str) -> bool:
        return steps_requested is None or step in steps_requested

    if _should("top-accumulation"):
        for r in config.CONFIRMED_RANGES:
            tasks.append(_limited_accumulation(r, "top-broker-top-purchase"))
            keys.append(f"top_accumulation__{r}")
        for r in config.CONFIRMED_RANGES:
            tasks.append(_limited_accumulation(r, "top-broker-top-sales"))
            keys.append(f"top_distribution__{r}")

    if _should("looser-gainer"):
        tasks.append(_limited_looser_gainer("gainer"))
        keys.append("looser_gainer__gainer")
        tasks.append(_limited_looser_gainer("looser"))
        keys.append("looser_gainer__looser")

    if _should("nepse-index"):
        tasks.append(_limited_nepse_index("NEPSE"))
        keys.append("nepse_index__NEPSE")

    if _should("home-summary"):
        tasks.append(_limited_home_summary())
        keys.append("home_summary")

    # if _should("dividend-history"):  # removed — not needed for short-term analysis
    #     tasks.append(_limited_dividend_history())
    #     keys.append("dividend_history")

    if _should("promoter-lock"):
        tasks.append(_limited_promoter_lock())
        keys.append("promoter_lock")

    if not tasks:
        return {}

    logger.info(
        f"[fetcher] Tier-1: {len(tasks)} global calls "
        f"(semaphore={config.CONCURRENCY_LIMIT})"
    )

    results = await asyncio.gather(*tasks, return_exceptions=True)

    out: dict[str, Any] = {}
    for key, result in zip(keys, results):
        if isinstance(result, Exception):
            logger.error(f"[fetcher] Tier-1 failed [{key}]: {result}")
            out[key] = []
        else:
            out[key] = result

    succeeded = sum(1 for v in out.values() if v)
    logger.info(f"[fetcher] Tier-1 done: {succeeded}/{len(tasks)} ok")
    return out


async def _limited_accumulation(date_range: str, acc_type: str) -> Any:
    async with _get_semaphore():
        params = {"fsk": config.FSK, "range": date_range, "type": acc_type}
        return await _get(config.ENDPOINT_TOP_ACCUMULATION, params)


async def _limited_looser_gainer(list_type: str) -> Any:
    async with _get_semaphore():
        return await fetch_looser_gainer(list_type)


async def _limited_nepse_index(symbol: str) -> Any:
    async with _get_semaphore():
        return await fetch_nepse_index(symbol)


async def _limited_home_summary() -> Any:
    async with _get_semaphore():
        return await fetch_home_summary()


async def _limited_dividend_history() -> Any:
    async with _get_semaphore():
        return await fetch_dividend_history()


async def _limited_promoter_lock() -> Any:
    async with _get_semaphore():
        return await fetch_promoter_lock()


# ══════════════════════════════════════════════════════════════════════════════
# TIER 2 — Broker picks (depends on broker IDs from Tier 1)
# ══════════════════════════════════════════════════════════════════════════════

async def fetch_all_broker_picks(
    broker_ids: list[str],
    steps_requested: set[str] | None = None,
) -> dict[str, Any]:
    """Fires broker_picks for every broker_id x every BROKER_PICK_RANGE concurrently.

    Returns dict keyed as broker_picks__{broker_id}__{range}.
    """
    if steps_requested is not None and "broker-picks" not in steps_requested:
        return {}
    if not broker_ids:
        return {}

    tasks: list = []
    keys: list[str] = []
    for bid in broker_ids:
        for r in config.BROKER_PICK_RANGES:
            tasks.append(_limited_broker_picks(bid, r))
            keys.append(f"broker_picks__{bid}__{r}")

    total = len(tasks)
    logger.info(
        f"[fetcher] Tier-2: {total} broker-picks calls "
        f"({len(broker_ids)} brokers x {len(config.BROKER_PICK_RANGES)} ranges)"
    )

    results = await asyncio.gather(*tasks, return_exceptions=True)

    out: dict[str, Any] = {}
    for key, result in zip(keys, results):
        if isinstance(result, Exception):
            logger.error(f"[fetcher] broker_picks failed [{key}]: {result}")
            out[key] = {}
        else:
            out[key] = result

    succeeded = sum(1 for v in out.values() if v)
    logger.info(f"[fetcher] Tier-2 done: {succeeded}/{total} ok")
    return out


async def _limited_broker_picks(broker_id: str, date_range: str) -> Any:
    async with _get_semaphore():
        return await fetch_broker_picks(broker_id, date_range)


# ══════════════════════════════════════════════════════════════════════════════
# TIER 3 — Per-stock APIs (browser transport, gathered concurrently)
# ══════════════════════════════════════════════════════════════════════════════

async def fetch_all_per_stock(
    symbols: list[str],
    steps_requested: set[str] | None = None,
    sector_by_symbol: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Fires all per-stock API calls for the given symbols concurrently via browser-page transport.

    fetch_stock_fundamentals() runs through the browser path and requires prior
    page navigation.  Callers must handle that separately BEFORE invoking this
    function.  Sector data from fundamentals should be passed in via
    sector_by_symbol so fetch_price_performance gets the right sector param.

    Returns dict keyed as:
      broker_holdings__{sym}__{range}, broker_holding_changes__{sym},
      price_summary__{sym}, price_performance__{sym},
      stock_financials__{sym}, financials_menu__{sym}
    """
    if steps_requested is None:
        steps_requested = {
            "broker-holdings", "broker-holding-changes", "price-summary",
            "price-performance", "stock-financials", "financials-menu",
        }

    per_stock_steps = {
        "broker-holdings", "broker-holding-changes", "price-summary",
        "price-performance", "stock-financials", "financials-menu",
    }
    active = steps_requested & per_stock_steps
    if not active or not symbols:
        return {}

    if sector_by_symbol is None:
        sector_by_symbol = {}

    logger.info(f"[fetcher] Tier-3: {len(symbols)} symbols, steps={sorted(active)}")

    tasks: list = []
    keys: list[str] = []

    for sym in symbols:
        sector = sector_by_symbol.get(sym, "")

        if "broker-holdings" in active:
            for r in config.BROKER_HOLDING_RANGES:
                tasks.append(_limited_broker_holdings(sym, r))
                keys.append(f"broker_holdings__{sym}__{r}")

        if "broker-holding-changes" in active:
            tasks.append(_limited_broker_holding_changes(sym))
            keys.append(f"broker_holding_changes__{sym}")

        if "price-summary" in active:
            tasks.append(_limited_price_summary(sym))
            keys.append(f"price_summary__{sym}")

        if "price-performance" in active:
            tasks.append(_limited_price_performance(sym, sector))
            keys.append(f"price_performance__{sym}")

        if "stock-financials" in active:
            tasks.append(_limited_stock_financials(sym))
            keys.append(f"stock_financials__{sym}")

        if "financials-menu" in active:
            tasks.append(_limited_financials_menu(sym))
            keys.append(f"financials_menu__{sym}")

    if not tasks:
        return {}

    logger.info(f"[fetcher] Tier-3: {len(tasks)} per-stock calls")

    results = await asyncio.gather(*tasks, return_exceptions=True)

    out: dict[str, Any] = {}
    for key, result in zip(keys, results):
        if isinstance(result, Exception):
            logger.error(f"[fetcher] Tier-3 failed [{key}]: {result}")
            out[key] = {}
        else:
            out[key] = result

    succeeded = sum(1 for v in out.values() if v)
    logger.info(f"[fetcher] Tier-3 done: {succeeded}/{len(tasks)} ok")
    return out


async def _limited_price_summary(symbol: str) -> Any:
    async with _get_semaphore():
        return await fetch_price_summary(symbol)


async def _limited_price_performance(symbol: str, sector: str) -> Any:
    async with _get_semaphore():
        return await fetch_price_performance(symbol, sector)


async def _limited_stock_financials(symbol: str) -> Any:
    async with _get_semaphore():
        return await fetch_stock_financials(symbol)


async def _limited_financials_menu(symbol: str) -> Any:
    async with _get_semaphore():
        return await fetch_financials_menu(symbol)


async def _limited_broker_holding_changes(symbol: str) -> Any:
    async with _get_semaphore():
        return await fetch_broker_holding_changes(symbol)


async def _limited_broker_holdings(symbol: str, date_range: str) -> Any:
    async with _get_semaphore():
        return await fetch_broker_holdings(symbol, date_range)
