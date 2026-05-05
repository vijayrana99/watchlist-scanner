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
        elif config.ENDPOINT_DEALER_CUMULATIVE in path:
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


async def human_delay(min_sec: float = 0.8, max_sec: float = 3.0) -> None:
    """
    Introduces a random delay to mimic human behavior.
    Uses a distribution that favors shorter delays but allows for longer 'thinking' pauses.
    """
    # 90% of the time, use a normal range
    if random.random() < 0.9:
        delay = random.uniform(min_sec, max_sec)
    else:
        # 10% of the time, simulate a longer distraction/thinking period
        delay = random.uniform(5.0, 12.0)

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

    return {cookie["name"]: cookie["value"] for cookie in cookies_list}


def _load_fsk_from_cookies() -> str:
    """
    Extracts the 'fsk' cookie value from session.json.
    The fsk token is set by NepseAlpha after login and is required
    as a query parameter for httpx/APIRequestContext API calls.
    """
    try:
        cookies = _load_cookies()
        return cookies.get("fsk", "")
    except (FileNotFoundError, json.JSONDecodeError):
        return ""


def _load_fsk_from_cookies() -> str:
    """
    Extracts the 'fsk' cookie value from session.json.
    The fsk token is set by NepseAlpha after login and is required
    as a query parameter for httpx/APIRequestContext API calls.
    """
    try:
        cookies = _load_cookies()
        return cookies.get("fsk", "")
    except (FileNotFoundError, json.JSONDecodeError):
        return ""


async def _get_with_browser_page(path: str, params: dict[str, str], headers: dict[str, str] = None) -> tuple[int, Any]:
    """
    Uses the authenticated page's native fetch.

    SastoShare accepts same-origin browser fetches for these endpoints but may
    reject Playwright APIRequestContext requests even with the same cookies.
    """
    if headers is None:
        headers = {
            "Accept": "application/json, text/plain, */*",
            "X-Requested-With": "XMLHttpRequest",
        }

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

    if result["status"] == 200:
        try:
            return result["status"], json.loads(result["text"])
        except json.JSONDecodeError:
            return result["status"], result["text"]

    # Cloudflare detection in browser fetch
    if "<title>Just a moment...</title>" in result["text"] or "cf-browser-verification" in result["text"]:
        logger.warning(f"Cloudflare detected during fetch of {path}. Waiting...")
        from login import wait_for_cloudflare
        await wait_for_cloudflare(_BROWSER_PAGE)
        # Retry once after waiting
        logger.info(f"Retrying fetch of {path} after Cloudflare wait...")
        return await _get_with_browser_page(path, params, headers)

    return result["status"], result["text"]


async def _get(path: str, params: dict[str, str], headers: dict[str, str] = None) -> Any:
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
    max_retries = 3
    delay = 5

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
                await human_delay(3.0, 7.0)
            else:
                await human_delay(0.5, 2.5)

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
                return {"top_buy": [], "top_sell": []}
        else:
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

    # Trim to first 5 (highest accumulation) + last 5 (highest distribution).
    # The response is {"floor_sheet": [...]}.  Middle entries are noise that
    # cause the system to freeze when processing large date ranges (week/month/year).
    if isinstance(data, dict) and isinstance(data.get("floor_sheet"), list):
        fs = data["floor_sheet"]
        if len(fs) > 10:
            data = dict(data)  # shallow copy to avoid mutating the cached response
            data["floor_sheet"] = fs[:5] + fs[-5:]
            logger.debug(
                f"Broker holdings floor_sheet trimmed {len(fs)} → 10 entries "
                f"(symbol={symbol}, range={date_range})"
            )
    elif isinstance(data, list) and len(data) > 10:
        # Defensive: handle bare-list format if API ever changes.
        data = data[:5] + data[-5:]
        logger.debug(
            f"Broker holdings list trimmed to first 5 + last 5 "
            f"(symbol={symbol}, range={date_range})"
        )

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
    """Fetches top 20 gainers for today."""
    return await fetch_looser_gainer("gainer")


async def fetch_top_losers() -> Any:
    """Fetches top 20 losers for today."""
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

async def fetch_dealer_cumulative(symbol: str = None) -> dict:
    """
    Fetches cumulative dealer (broker) holdings changes.
    """
    params = {"fsk": config.FSK}
    if symbol:
        params["symbol"] = symbol
        
    data = await _get(config.ENDPOINT_DEALER_CUMULATIVE, params)
    if isinstance(data, dict):
        return data
    return {}

async def fetch_stock_fundamentals(symbol: str) -> dict:
    """
    Fetches stock fundamentals (EPS, PE, sector, 52-week high/low, etc.)
    from the NepseAlpha signals page.

    Returns parsed dict with keys: eps, pe, book_value, roe, market_cap,
    sector, w52_high, w52_low, etc.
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
    Parses the HTML response from the fundamentals/signals endpoint.
    Extracts EPS, PE ratio, sector, 52-week high/low, book value, ROE, market cap.
    """
    result: dict = {}

    import re

    # Extract 52-week high/low: "NPR.334.90/NPR.269.08"
    m = re.search(r'52\s*Weeks?\s*High/Low[^<]*</th>\s*<td[^>]*>\s*NPR\.?([\d.]+)/NPR\.?([\d.]+)', html, re.IGNORECASE | re.DOTALL)
    if m:
        result["w52_high"] = float(m.group(1))
        result["w52_low"] = float(m.group(2))

    # Fallback: match loose NPR pattern with 52 week context
    if "w52_high" not in result:
        m = re.search(r'NPR\.(\d+\.?\d*)\s*/\s*NPR\.(\d+\.?\d*)', html)
        if m:
            result["w52_high"] = float(m.group(1))
            result["w52_low"] = float(m.group(2))

    # Extract LTP
    m = re.search(r'LTP[^<]*</th>\s*<td[^>]*>\s*NPR\.?\s*([\d.]+)', html, re.IGNORECASE | re.DOTALL)
    if m:
        result["ltp"] = float(m.group(1))

    # Sector - usually appears in a separate section
    m = re.search(r'Sector[^:<]*[:]?\s*</[^>]*>\s*<[^>]*>\s*([A-Za-z\s&/]+?)<', html, re.IGNORECASE | re.DOTALL)
    if m:
        sector = m.group(1).strip()
        if sector and len(sector) < 50:
            result["sector"] = sector

    # EPS: number prefixed by Rs. or just a number in the fundamentals table
    # Look for tables/sections mentioning EPS
    m = re.search(r'EPS[^<]*</span>|<td[^>]*>EPS[^<]*</td>\s*<td[^>]*>\s*Rs\.?\s*([\d.-]+)', html, re.IGNORECASE | re.DOTALL)
    if not m:
        m = re.search(r'EPS[^<]*</th>\s*<td[^>]*>\s*Rs\.?\s*([\d.-]+)', html, re.IGNORECASE | re.DOTALL)
    if not m:
        m = re.search(r'EPS.*?(\d+\.?\d*)', html, re.IGNORECASE)
    if m:
        try:
            result["eps"] = float(m.group(1))
        except ValueError:
            pass

    # PE Ratio
    m = re.search(r'PE\s*Ratio[^<]*</th>\s*<td[^>]*>\s*([\d.]+)', html, re.IGNORECASE | re.DOTALL)
    if not m:
        m = re.search(r'PE\s*Ratio[^:]*:\s*([\d.]+)', html, re.IGNORECASE)
    if m:
        try:
            result["pe"] = float(m.group(1))
        except ValueError:
            pass

    # Book Value
    m = re.search(r'Book\s*Value[^<]*</th>\s*<td[^>]*>\s*Rs\.?\s*([\d.]+)', html, re.IGNORECASE | re.DOTALL)
    if m:
        try:
            result["book_value"] = float(m.group(1))
        except ValueError:
            pass

    # ROE
    m = re.search(r'ROE[^<]*</th>\s*<td[^>]*>\s*([\d.-]+)', html, re.IGNORECASE | re.DOTALL)
    if m:
        try:
            result["roe"] = float(m.group(1))
        except ValueError:
            pass

    # Market Cap
    m = re.search(r'Market\s*Cap[^<]*</th>\s*<td[^>]*>\s*([\d.]+)', html, re.IGNORECASE | re.DOTALL)
    if m:
        try:
            result["market_cap"] = float(m.group(1))
        except ValueError:
            pass

    logger.debug(f"Parsed fundamentals: {result}")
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

async def fetch_upcoming_events() -> Any:
    """[NOT IMPLEMENTED] Fetch upcoming rights, dividends, FPO, lock-in expiries."""
    raise NotImplementedError("fetch_upcoming_events: endpoint not yet provided by user.")
