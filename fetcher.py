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


async def _get_with_browser_page(path: str, params: dict[str, str], headers: dict[str, str] | None = None, _cf_retries: int = 0) -> tuple[int, Any]:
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
        if _cf_retries >= 2:
            raise Exception(f"Cloudflare challenge not resolved after {_cf_retries} retries for {path}")
        logger.warning(f"Cloudflare detected during fetch of {path}. Attempting resolution...")
        try:
            await _BROWSER_PAGE.reload(wait_until="domcontentloaded")
        except Exception as e:
            logger.warning(f"Page reload failed for {path}: {e} — sleeping instead")
            await asyncio.sleep(10)
        # Try clicking Turnstile checkbox if present after reload
        from login import _click_turnstile_checkbox
        await _click_turnstile_checkbox(_BROWSER_PAGE)
        await asyncio.sleep(3)
        # Retry after reload/sleep
        logger.info(f"Retrying fetch of {path} after Cloudflare wait...")
        return await _get_with_browser_page(path, params, headers, _cf_retries=_cf_retries + 1)

    return result["status"], result["text"]


async def _get(path: str, params: dict[str, str], headers: dict[str, str] | None = None) -> Any:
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
    Parses the HTML response from the fundamentals/signals endpoint using BeautifulSoup.
    Extracts EPS, PE ratio, sector, 52-week high/low, book value, ROE, market cap.
    """
    result: dict = {}

    from bs4 import BeautifulSoup
    import re

    soup = BeautifulSoup(html, "html.parser")

    # Helper: find the td in the same table row as a th containing label_text.
    # Returns the text content of that td.
    def _cell_for_header(label_text: str) -> str | None:
        th = soup.find("th", string=re.compile(re.escape(label_text), re.IGNORECASE))
        if th:
            tr = th.find_parent("tr")
            if tr:
                # Get column index of this th
                cols = tr.find_all(["th", "td"])
                try:
                    idx = cols.index(th)
                except ValueError:
                    return None
                # Find the tbody tr in the same table
                table = tr.find_parent("table")
                if table:
                    body_tr = table.find("tbody")
                    if body_tr:
                        data_tr = body_tr.find("tr")
                        if data_tr:
                            data_cells = data_tr.find_all("td")
                            if idx < len(data_cells):
                                return data_cells[idx].get_text(strip=True)
        return None

    # Helper: extract first float from a string like "NPR. 334.90" or "Rs. 25.50"
    def _extract_number(text: str) -> float | None:
        if not text:
            return None
        m = re.search(r'([\d,]+\.?\d*)', text.replace(',', ''))
        if m:
            try:
                return float(m.group(1))
            except ValueError:
                pass
        return None

    # 52-week high/low — look for "NPR.XXX/NPR.XXX" pattern in any td
    for cell in soup.find_all("td"):
        text = cell.get_text(strip=True)
        m = re.search(r'NPR\.?\s*([\d.]+)\s*/\s*NPR\.?\s*([\d.]+)', text)
        if m:
            try:
                result["w52_high"] = float(m.group(1))
                result["w52_low"] = float(m.group(2))
            except ValueError:
                pass
            break

    # LTP — find cell in same row as "LTP" header
    ltp_raw = _cell_for_header("LTP")
    if ltp_raw:
        num = _extract_number(ltp_raw)
        if num:
            result["ltp"] = num

    # Sector — search all text
    for cell in soup.find_all(["td", "th", "span", "div"]):
        text = cell.get_text(strip=True)
        if "sector" in text.lower() and ":" in text:
            val = text.split(":", 1)[1].strip()
            if val and len(val) < 60:
                result["sector"] = val
                break
    for div in soup.find_all("div"):
        txt = div.get_text(strip=True)
        if txt and "sector" in txt.lower() and len(txt) < 100:
            m = re.search(r'"sector"\s*:\s*"([^"]+)"', txt)
            if m:
                result["sector"] = m.group(1)

    # EPS
    eps_raw = _cell_for_header("EPS") or _cell_for_header("Earning Per Share") or _cell_for_header("Earnings Per Share")
    if eps_raw:
        num = _extract_number(eps_raw)
        if num is not None:
            result["eps"] = num

    # PE Ratio
    pe_raw = _cell_for_header("PE Ratio") or _cell_for_header("P/E") or _cell_for_header("Price to Earning")
    if pe_raw:
        num = _extract_number(pe_raw)
        if num is not None:
            result["pe"] = num

    # Book Value
    bv_raw = _cell_for_header("Book Value") or _cell_for_header("BookValue")
    if bv_raw:
        num = _extract_number(bv_raw)
        if num is not None:
            result["book_value"] = num

    # ROE
    roe_raw = _cell_for_header("ROE") or _cell_for_header("Return on Equity")
    if roe_raw:
        num = _extract_number(roe_raw)
        if num is not None:
            result["roe"] = num

    # Market Cap
    mc_raw = _cell_for_header("Market Cap") or _cell_for_header("MarketCap")
    if mc_raw:
        num = _extract_number(mc_raw)
        if num is not None:
            result["market_cap"] = num

    logger.debug(f"Parsed fundamentals ({len(result)} fields): {result}")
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
