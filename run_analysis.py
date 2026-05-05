"""
run_analysis.py - Entry point for NEPSE Intelligence Platform.

Usage:
    python run_analysis.py

This is the ONLY file the user runs directly.
"""

import json
import asyncio
import sys
from datetime import datetime, timedelta
from pathlib import Path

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


def _toon_value(value) -> str:
    """Formats a scalar for compact TOON tables."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "1" if value else "0"
    return str(value).replace("|", "/").replace("\n", " ")


def _toon_json(value) -> str:
    """Formats nested data as compact JSON inside TOON cells."""
    if value is None:
        return ""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).replace("|", "/")


def _append_flow_table(lines: list[str], title: str, flow_by_range: dict) -> None:
    """Appends full accumulation/distribution API data in table form."""
    lines.extend(["", f"{title}:", "range|broker_id|symbol|qty|percent"])
    for date_range, broker_map in flow_by_range.items():
        if not isinstance(broker_map, dict):
            lines.append("|".join([_toon_value(date_range), "", "", "", ""]))
            continue
        for broker_id, stock_list in broker_map.items():
            if not isinstance(stock_list, list):
                lines.append("|".join([
                    _toon_value(date_range),
                    _toon_value(broker_id),
                    "",
                    "",
                    _toon_json(stock_list),
                ]))
                continue
            for entry in stock_list:
                if not isinstance(entry, dict):
                    lines.append("|".join([
                        _toon_value(date_range),
                        _toon_value(broker_id),
                        "",
                        "",
                        _toon_json(entry),
                    ]))
                    continue
                lines.append("|".join([
                    _toon_value(date_range),
                    _toon_value(broker_id),
                    _toon_value(entry.get("broker")),
                    _toon_value(entry.get("qty")),
                    _toon_value(entry.get("percent")),
                ]))


def _append_broker_picks(lines: list[str], broker_picks: dict) -> None:
    """
    Appends full broker-picks responses without assuming their internal schema.
    """
    lines.extend(["", "raw_broker_picks:", "broker_id|range|payload_json"])
    if not isinstance(broker_picks, dict):
        lines.append("|".join(["", "", _toon_json(broker_picks)]))
        return
    for broker_id, ranges in broker_picks.items():
        if not isinstance(ranges, dict):
            lines.append("|".join([_toon_value(broker_id), "", _toon_json(ranges)]))
            continue
        for date_range, payload in ranges.items():
            lines.append("|".join([
                _toon_value(broker_id),
                _toon_value(date_range),
                _toon_json(payload)
            ]))


def _append_broker_holdings(lines: list[str], broker_holdings: dict) -> None:
    """
    Appends full broker-holding responses without assuming response schema.
    """
    lines.extend(["", "raw_broker_holdings:", "symbol|range|payload_json"])
    if not isinstance(broker_holdings, dict):
        lines.append("|".join(["", "", _toon_json(broker_holdings)]))
        return
    for symbol, ranges in broker_holdings.items():
        if not isinstance(ranges, dict):
            lines.append("|".join([
                _toon_value(symbol),
                "",
                _toon_json(ranges),
            ]))
            continue
        for date_range, payload in ranges.items():
            lines.append("|".join([
                _toon_value(symbol),
                _toon_value(date_range),
                _toon_json(payload),
            ]))


def _append_dealer_cumulative(lines: list[str], dealer_cumulative: dict) -> None:
    """
    Appends raw dealer-cumulative (broker holding changes) responses.
    Keyed by symbol -> list of {broker, value} objects.
    """
    lines.extend(["", "raw_dealer_cumulative:", "symbol|payload_json"])
    if not isinstance(dealer_cumulative, dict):
        lines.append("|".join(["", _toon_json(dealer_cumulative)]))
        return
    for symbol, payload in dealer_cumulative.items():
        lines.append("|".join([
            _toon_value(symbol),
            _toon_json(payload),
        ]))


def _append_sequence(lines: list[str], title: str, data) -> None:
    """Appends optional list-like data without assuming item structure."""
    lines.extend(["", f"{title}:"])
    if not data:
        lines.append("[]")
        return
    if isinstance(data, list):
        lines.append("idx|payload_json")
        for idx, item in enumerate(data, start=1):
            lines.append("|".join([str(idx), _toon_json(item)]))
        return
    lines.append(_toon_json(data))


def _flow_entries_for_symbol(symbol: str, flow_data: dict) -> list[dict]:
    """Returns broker flow entries for a symbol from broker-keyed API data."""
    entries = []
    if not isinstance(flow_data, dict):
        return entries
    for broker_id, stock_list in flow_data.items():
        if not isinstance(stock_list, list):
            continue
        for entry in stock_list:
            if not isinstance(entry, dict):
                continue
            if entry.get("broker") != symbol:
                continue
            entries.append({
                "broker_id": str(broker_id),
                "qty": entry.get("qty"),
                "percent": entry.get("percent"),
            })
    return entries


def _flow_cell(entries: list[dict]) -> str:
    """Formats broker flow entries as broker_id:qty:percent cells."""
    items = []
    for entry in entries:
        percent = str(entry.get("percent") or "").replace(" ", "")
        items.append(":".join([
            _toon_value(entry.get("broker_id")),
            _toon_value(entry.get("qty")),
            _toon_value(percent),
        ]))
    return ",".join(items)


def _score_breakdown_cell(score) -> str:
    """Formats score breakdown dicts in a stable compact order."""
    return ",".join(
        f"{_toon_value(key)}={_toon_value(value)}"
        for key, value in sorted(score.breakdown.items())
    )


def build_pre_ai_archive_toon(pre_ai_payload: dict) -> str:
    """Builds a full TOON archive from the pre-AI payload."""
    raw = pre_ai_payload.get("raw_snapshot", {})
    candidates = pre_ai_payload.get("candidates", {})
    lines = [
        "format: toon",
        "archive_type: pre_ai_payload_full",
        f"analysis_date: {_toon_value(pre_ai_payload.get('analysis_date'))}",
        f"user_message_format: {_toon_value(pre_ai_payload.get('user_message_format'))}",
        "market_context:",
        f"  nepse_index: {_toon_value(raw.get('nepse_index'))}",
        f"  nepse_change_pct: {_toon_value(raw.get('nepse_change_pct'))}",
        f"caution_symbols: {','.join(_toon_value(s) for s in pre_ai_payload.get('caution_symbols', []))}",
        "",
        "candidate_scores_buy:",
        "symbol|score",
    ]

    for item in candidates.get("buy", []):
        lines.append("|".join([
            _toon_value(item.get("symbol")),
            _toon_value(item.get("score")),
        ]))

    lines.extend(["", "candidate_scores_sell:", "symbol|score"])
    for item in candidates.get("sell", []):
        lines.append("|".join([
            _toon_value(item.get("symbol")),
            _toon_value(item.get("score")),
        ]))

    lines.extend([
        "",
        "ai_user_message_toon:",
        "```toon",
        pre_ai_payload.get("user_message_toon", ""),
        "```",
    ])

    _append_flow_table(lines, "raw_top_accumulation", raw.get("top_accumulation") or {})
    _append_flow_table(lines, "raw_top_distribution", raw.get("top_distribution") or {})
    _append_broker_picks(lines, raw.get("broker_picks") or {})
    _append_broker_holdings(lines, raw.get("broker_holdings") or {})
    _append_dealer_cumulative(lines, raw.get("dealer_cumulative") or {})
    _append_sequence(lines, "raw_market_summary", raw.get("market_summary"))
    _append_sequence(lines, "raw_top_gainers", raw.get("top_gainers"))
    _append_sequence(lines, "raw_top_losers", raw.get("top_losers"))
    _append_sequence(lines, "raw_top_volume", raw.get("top_volume"))
    _append_sequence(lines, "raw_dividend_history", raw.get("dividend_history"))
    _append_sequence(lines, "raw_promoter_lock", raw.get("promoter_lock"))

    home_sum = raw.get("home_summary") or {}
    for cat, data in home_sum.items():
        _append_sequence(lines, f"raw_home_{cat}", data)

    return "\n".join(lines)


def build_broker_holdings_archive_toon(
    analysis_date: str,
    broker_holdings: dict,
    symbols: list[str],
) -> str:
    """Builds a dedicated full broker-holdings TOON archive."""
    lines = [
        "format: toon",
        "archive_type: broker_holdings_full",
        f"analysis_date: {_toon_value(analysis_date)}",
        "source_endpoint: /sastoshare/swing-traders/floor-sheet",
        "source_note: Top Broker Holding - total buy minus total sales",
        f"ranges: {','.join(config.BROKER_HOLDING_RANGES)}",
        f"symbols: {','.join(_toon_value(symbol) for symbol in symbols)}",
    ]
    _append_broker_holdings(lines, broker_holdings)
    return "\n".join(lines)


def build_dealer_cumulative_archive_toon(
    analysis_date: str,
    dealer_cumulative: dict,
    symbols: list[str],
) -> str:
    """Builds a dedicated TOON archive for dealer cumulative (broker holding changes)."""
    lines = [
        "format: toon",
        "archive_type: dealer_cumulative_full",
        f"analysis_date: {_toon_value(analysis_date)}",
        "source_endpoint: /sastoshare/dealers/filter/cumulative",
        "source_note: Net broker holding change (positive=rise, negative=fall) per stock",
        f"symbols: {','.join(_toon_value(symbol) for symbol in symbols)}",
    ]
    _append_dealer_cumulative(lines, dealer_cumulative)
    return "\n".join(lines)


def build_distribution_archive_toon(
    analysis_date: str,
    raw_data: dict,
    sell_candidates: list,
    caution_symbols: list,
    market_summary_by_symbol: dict,
    history_by_symbol: dict,
    supply_events_by_symbol: dict,
) -> str:
    """Builds a dedicated full distribution TOON archive."""
    dist_by_range = raw_data.get("top_distribution") or {}
    accum_by_range = raw_data.get("top_accumulation") or {}
    caution_set = set(caution_symbols)
    lines = [
        "format: toon",
        "archive_type: distribution_full",
        f"analysis_date: {_toon_value(analysis_date)}",
        "source_endpoint: /sastoshare/floorsheet/top-accumulation",
        "source_type: top-broker-top-sales",
        "ranges: today,1_week,2_week",
        "market_context:",
        f"  nepse_index: {_toon_value(raw_data.get('nepse_index'))}",
        f"  nepse_change_pct: {_toon_value(raw_data.get('nepse_change_pct'))}",
        f"caution_symbols: {','.join(_toon_value(s) for s in caution_symbols)}",
        "",
        "distribution_candidates:",
        (
            "symbol|score|caution|ltp|chg_pct|volume|seller_count_today|"
            "dist_today|dist_1w|dist_2w|accum_today_conflict|prev_session|"
            "sessions_5|supply_events|score_breakdown"
        ),
    ]

    for score in sell_candidates:
        sym = score.symbol
        mkt = market_summary_by_symbol.get(sym, {})
        hist = history_by_symbol.get(sym, {})
        events = supply_events_by_symbol.get(sym, {}).get("events", [])
        lines.append("|".join([
            _toon_value(sym),
            _toon_value(score.score),
            _toon_value(sym in caution_set),
            _toon_value(mkt.get("ltp")),
            _toon_value(mkt.get("change_pct")),
            _toon_value(mkt.get("volume")),
            _toon_value(score.broker_count_selling),
            _flow_cell(_flow_entries_for_symbol(sym, dist_by_range.get("today", {}))),
            _flow_cell(_flow_entries_for_symbol(sym, dist_by_range.get("1_week", {}))),
            _flow_cell(_flow_entries_for_symbol(sym, dist_by_range.get("2_week", {}))),
            _flow_cell(_flow_entries_for_symbol(sym, accum_by_range.get("today", {}))),
            _toon_value(hist.get("in_previous_session")),
            _toon_value(hist.get("sessions_in_last_5")),
            ",".join(_toon_value(event) for event in events),
            _score_breakdown_cell(score),
        ]))

    _append_flow_table(lines, "raw_top_distribution", dist_by_range)
    _append_flow_table(lines, "raw_top_accumulation_conflict_context", accum_by_range)
    _append_sequence(lines, "raw_market_summary", raw_data.get("market_summary"))
    _append_sequence(lines, "raw_top_losers", raw_data.get("top_losers"))
    _append_sequence(lines, "raw_top_volume", raw_data.get("top_volume"))

    return "\n".join(lines)


async def _launch_browser(playwright):
    """Launches Chromium with the scanner's standard settings."""
    return await playwright.chromium.launch(
        headless=config.HEADLESS,
        args=[
            "--disable-blink-features=AutomationControlled",
            "--disable-dev-shm-usage",
            "--disable-setuid-sandbox",
            "--no-sandbox",
            "--disable-gpu",
            "--disable-software-rasterizer",
            "--disable-features=GestureTapHighlight",
            "--hide-scrollbars",
            "--disable-extensions",
            "--disable-default-apps",
            "--disable-sync",
            "--metrics-recording-only",
            "--no-first-run",
        ],
    )


async def _new_scanner_context(browser):
    """Creates a browser context configured for SastoShare API calls."""
    context = await browser.new_context(
        viewport={
            "width": config.VIEWPORT_WIDTH,
            "height": config.VIEWPORT_HEIGHT,
        },
        user_agent=config.USER_AGENT,
        base_url=config.BASE_API_URL,
        locale="en-US",
        timezone_id="Asia/Kathmandu",
        permissions=["geolocation"],
    )
    await context.set_extra_http_headers(config.API_HEADERS)
    return context


async def _sastoshare_api_session_is_valid(page) -> bool:
    """Checks the confirmed accumulation endpoint using the current session."""
    result = await page.evaluate(
        """async ({fsk}) => {
            const url = new URL(
                "/sastoshare/floorsheet/top-accumulation",
                window.location.origin
            );
            url.searchParams.set("fsk", fsk);
            url.searchParams.set("range", "today");
            url.searchParams.set("type", "top-broker-top-purchase");

            const response = await fetch(url.toString(), {
                headers: {
                    "Accept": "application/json, text/plain, */*",
                    "X-Requested-With": "XMLHttpRequest",
                },
                credentials: "same-origin",
            });
            return {status: response.status};
        }""",
        {"fsk": config.FSK},
    )
    return result["status"] not in (401, 403)


async def _create_authenticated_request_context():
    """
    Creates an authenticated Playwright API request context.

    The returned Playwright and browser instances must stay alive while the
    request context is used. The request context belongs to the authenticated
    browser context, which keeps the current single-login session intact.
    """
    playwright = await async_playwright().start()
    browser = None

    try:
        for attempt in range(1, 3):
            browser = await _launch_browser(playwright)
            context = await _new_scanner_context(browser)
            page = await context.new_page()

            # Increase timeout for Cloudflare protection
            page.set_default_timeout(60000)
            page.set_default_navigation_timeout(60000)

            auth_success = await login.ensure_authenticated(context, page)
            if not auth_success:
                raise Exception("Authentication returned False. Check credentials in .env")

            await page.goto(
                config.BASE_API_URL + config.ENDPOINT_TOP_ACCUMULATION,
                wait_until="domcontentloaded",
            )

            if await _sastoshare_api_session_is_valid(page):
                logger.success("Authentication complete.")
                cookie_fsk = fetcher._load_fsk_from_cookies()
                if cookie_fsk:
                    config.FSK = cookie_fsk
                return playwright, browser, page

            if attempt == 1 and config.SESSION_FILE.exists():
                logger.warning(
                    "Restored session cannot access SastoShare API. "
                    "Forcing fresh login to refresh the active token."
                )
                config.SESSION_FILE.unlink(missing_ok=True)
                await browser.close()
                browser = None
                continue

            raise Exception("SastoShare API rejected authenticated session with 401/403")

    except Exception:
        if browser is not None and browser.is_connected():
            await browser.close()
        await playwright.stop()
        raise


async def main() -> None:
    logger.debug("=" * 60)
    logger.debug("NEPSE Intelligence Platform - Starting")
    logger.debug(f"Run time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    logger.debug("=" * 60)

    try:
        config.validate_config()
    except ValueError as e:
        logger.error(str(e))
        sys.exit(1)

    session_store.cleanup_old_sessions()

    broker_registry: dict = {}
    if config.BROKER_REGISTRY_FILE.exists():
        try:
            with open(config.BROKER_REGISTRY_FILE, "r", encoding="utf-8") as f:
                broker_registry = json.load(f)
            logger.debug(f"Loaded broker registry: {len(broker_registry)} entries.")
        except Exception as e:
            logger.warning(f"Could not load broker registry: {e}. Using broker IDs.")
    else:
        logger.warning(
            "broker_registry.json not found. "
            "Broker IDs will be shown as numbers. "
            "Provide data/broker_registry.json to see names."
        )

    try:
        playwright, browser, browser_page = \
            await _create_authenticated_request_context()
    except Exception as e:
        logger.error(f"Authentication failed: {e}")
        sys.exit(1)

    fetcher.set_browser_page(browser_page)

    raw_data: dict = {
        "top_accumulation": {},
        "top_distribution": {},
        "broker_picks": {},
        "broker_holdings": {},
        "dealer_cumulative": {},
        "market_summary": None,
        "top_gainers": [],
        "top_losers": [],
        "top_volume": [],
        "nepse_index": None,
        "nepse_change_pct": None,
        "home_summary": {},
        "dividend_history": [],
        "promoter_lock": [],
    }

    logger.debug("Fetching NEPSE Index...")
    try:
        index_data = await fetcher.fetch_nepse_index("NEPSE")
        if isinstance(index_data, dict):
            raw_data["nepse_index"] = index_data.get("ltp")
            raw_data["nepse_change_pct"] = index_data.get("chg")
    except Exception as e:
        logger.warning(f"Failed to fetch NEPSE index: {e}")

    logger.debug("Fetching Home Summary (Weekly/Monthly/Turnover)...")
    try:
        home_summary = await fetcher.fetch_home_summary()
        if isinstance(home_summary, dict):
            # 1. Process Performance Data (Weekly/Monthly)
            for cat in ["weekly", "monthly"]:
                data = home_summary.get(cat, [])
                if isinstance(data, list):
                    # Sort by percent change 'pc'
                    sorted_data = sorted(data, key=lambda x: float(x.get("pc") or 0), reverse=True)
                    raw_data["home_summary"][f"{cat}_gainers"] = sorted_data[:15]
                    raw_data["home_summary"][f"{cat}_losers"] = sorted_data[-15:]

            # 2. Process Turnover Data
            for cat in ["turnover_daily", "turnover_weekly", "turnover_monthly"]:
                data = home_summary.get(cat, [])
                if isinstance(data, list):
                    # Sort by 'turn_over_sum' descending
                    sorted_data = sorted(data, key=lambda x: float(x.get("turn_over_sum") or 0), reverse=True)
                    raw_data["home_summary"][cat] = sorted_data[:15]
    except Exception as e:
        logger.warning(f"Failed to fetch home summary: {e}")

    for date_range in config.CONFIRMED_RANGES:
        logger.debug(f"Fetching accumulation - {date_range}...")
        try:
            raw_data["top_accumulation"][date_range] = \
                await fetcher.fetch_top_accumulation(date_range)
            logger.debug(
                f"Accumulation {date_range}: "
                f"{len(raw_data['top_accumulation'][date_range])} broker bucket(s)"
            )
        except Exception as e:
            logger.error(f"Failed to fetch accumulation ({date_range}): {e}")
            raw_data["top_accumulation"][date_range] = {}
            if "HTTP 401" in str(e) or "HTTP 403" in str(e):
                logger.error("Stopping after authentication failure on accumulation fetch.")
                sys.exit(1)

        logger.debug(f"Fetching distribution - {date_range}...")
        try:
            raw_data["top_distribution"][date_range] = \
                await fetcher.fetch_top_distribution(date_range)
            logger.debug(
                f"Distribution {date_range}: "
                f"{len(raw_data['top_distribution'][date_range])} broker bucket(s)"
            )
        except Exception as e:
            logger.error(f"Failed to fetch distribution ({date_range}): {e}")
            raw_data["top_distribution"][date_range] = {}
            if "HTTP 401" in str(e) or "HTTP 403" in str(e):
                logger.error("Stopping after authentication failure on distribution fetch.")
                sys.exit(1)

    logger.debug(f"Fetching top 10 broker picks across {len(config.BROKER_PICK_RANGES)} range(s)...")
    broker_picks: dict = {}
    for bid in config.TOP_10_BROKERS:
        broker_picks[bid] = {}
        for date_range in config.BROKER_PICK_RANGES:
            try:
                broker_picks[bid][date_range] = await fetcher.fetch_broker_picks(bid, date_range)
            except Exception as e:
                logger.warning(f"Broker picks for {bid} ({date_range}) failed: {e}")
                broker_picks[bid][date_range] = {"top_buy": [], "top_sell": []}
                if "HTTP 401" in str(e) or "HTTP 403" in str(e):
                    logger.error("Stopping after authentication failure on broker picks fetch.")
                    sys.exit(1)
    raw_data["broker_picks"] = broker_picks

    # Moved dividend history fetch to after candidate selection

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

    top_volume_symbols: set = set()
    if isinstance(raw_data.get("top_volume"), list):
        for item in raw_data["top_volume"]:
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

    past_sessions = session_store.load_latest_sessions(config.HISTORY_SESSIONS)

    supply_events_by_symbol: dict = {}
    upper_circuits: set = set()
    financials_by_symbol: dict = {}
    w52_by_symbol: dict = {}
    sector_by_symbol: dict = {}
    price_performance_by_symbol: dict = {}
    financials_by_symbol: dict = {}
    w52_by_symbol: dict = {}
    sector_by_symbol: dict = {}
    price_performance_by_symbol: dict = {}

    accum_today = raw_data["top_accumulation"].get("today", {})
    dist_today = raw_data["top_distribution"].get("today", {})
    dist_1w = raw_data["top_distribution"].get("1_week", {})
    dist_2w = raw_data["top_distribution"].get("2_week", {})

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
        financials=None,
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
        financials=None,
    )
    init_buy_top, init_sell_top, _ = scorer.select_candidates(init_buy, init_sell)

    history_by_symbol = history.compute_signal_history(
        [s.symbol for s in init_buy_top],
        [s.symbol for s in init_sell_top],
        past_sessions,
    )
    broker_flips = history.detect_broker_flips(accum_today, dist_today, past_sessions)

    logger.debug("Scoring candidates...")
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
        financials=financials_by_symbol,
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
        financials=financials_by_symbol,
    )

    buy_candidates, sell_candidates, caution_symbols = scorer.select_candidates(
        buy_scores, sell_scores
    )

    # Symbols to fetch holdings for (ordered by score)
    holding_symbols = []
    for score in buy_candidates + sell_candidates:
        if score.symbol not in holding_symbols:
            holding_symbols.append(score.symbol)
        if len(holding_symbols) >= config.BROKER_HOLDINGS_MAX_SYMBOLS:
            break

    logger.debug(
        f"Fetching broker holdings for {len(holding_symbols)} symbol(s) "
        f"across {len(config.BROKER_HOLDING_RANGES)} range(s)..."
    )
    try:
        await browser_page.goto(
            config.BASE_API_URL + "/sastoshare/floorsheet/broker-holding",
            wait_until="domcontentloaded",
        )
    except Exception as e:
        logger.warning(f"Could not open broker holding page before fetches: {e}")

    broker_holdings: dict = {}
    for symbol in holding_symbols:
        logger.debug(f"Navigating to broker holdings page for {symbol}...")
        try:
            # Navigate to the actual page to simulate human click and set Referer
            await browser_page.goto(
                config.BASE_API_URL + f"/sastoshare/floorsheet/broker-holding",
                wait_until="domcontentloaded",
            )
            # Short delay to 'look' at the page before firing XHRs
            await fetcher.human_delay(2.0, 5.0)
        except Exception as e:
            logger.warning(f"Failed to navigate for {symbol}: {e}")

        broker_holdings[symbol] = {}
        for date_range in config.BROKER_HOLDING_RANGES:
            try:
                broker_holdings[symbol][date_range] = \
                    await fetcher.fetch_broker_holdings(symbol, date_range)
            except Exception as e:
                logger.warning(
                    f"Broker holdings for {symbol} ({date_range}) failed: {e}"
                )
                broker_holdings[symbol][date_range] = {"error": str(e)}
                if "HTTP 401" in str(e) or "HTTP 403" in str(e):
                    logger.error(
                        "Stopping after authentication failure on broker holdings fetch."
                    )
                    sys.exit(1)
    raw_data["broker_holdings"] = broker_holdings

    # Fetch and filter Dividend History for watchlist symbols only
    watchlist_symbols = {s.symbol for s in buy_candidates + sell_candidates}
    logger.debug(f"Fetching dividend history for {len(watchlist_symbols)} watchlist symbol(s)...")
    try:
        await browser_page.goto(
            config.BASE_API_URL + "/sastoshare/dividend-book/book-trend",
            wait_until="domcontentloaded",
        )
        await fetcher.human_delay(1.5, 3.0)
        all_dividend_data = await fetcher.fetch_dividend_history()
        # Filter to only include watchlist symbols
        raw_data["dividend_history"] = [
            item for item in all_dividend_data 
            if item.get("symbol") in watchlist_symbols
        ]
        logger.debug(f"Filtered dividend history: {len(raw_data['dividend_history'])} record(s)")
    except Exception as e:
        logger.error(f"Failed to fetch/filter dividend history: {e}")

    # Fetch and filter Promoter Lock for all stocks
    logger.debug("Fetching promoter lock-in information...")
    try:
        # Navigate to set cookies
        await browser_page.goto(
            config.BASE_API_URL + "/sastoshare/promoter-lock",
            wait_until="domcontentloaded",
        )
        await fetcher.human_delay(1.5, 3.0)
        all_lock_data = await fetcher.fetch_promoter_lock()
        
        # Filter: end_of_lock_period > 6 months from today
        six_months_from_now = datetime.now() + timedelta(days=182)
        filtered_lock = []
        for item in all_lock_data:
            lock_date_str = item.get("end_of_lock_period")
            if lock_date_str:
                try:
                    lock_date = datetime.strptime(lock_date_str, "%Y-%m-%d")
                    if lock_date > six_months_from_now:
                        filtered_lock.append(item)
                except ValueError:
                    continue
        
        raw_data["promoter_lock"] = filtered_lock
        logger.debug(f"Filtered promoter lock (>6m): {len(filtered_lock)} record(s)")
    except Exception as e:
        logger.error(f"Failed to fetch/filter promoter lock: {e}")

    # Fetch dealer cumulative (broker holding changes) for all watchlist symbols
    dealer_symbols = list(watchlist_symbols)
    logger.debug(
        f"Fetching dealer cumulative for {len(dealer_symbols)} symbol(s)..."
    )
    try:
        await browser_page.goto(
            config.BASE_API_URL + "/sastoshare/dealers/cumulative",
            wait_until="domcontentloaded",
        )
        await fetcher.human_delay(1.5, 3.0)
    except Exception as e:
        logger.warning(f"Could not open dealer cumulative page before fetches: {e}")

    dealer_cumulative: dict = {}
    for i, symbol in enumerate(dealer_symbols):
        if i > 0:
            await fetcher.human_delay(1.0, 3.0)
        try:
            dealer_cumulative[symbol] = await fetcher.fetch_dealer_cumulative(symbol)
        except Exception as e:
            logger.warning(f"Dealer cumulative for {symbol} failed: {e}")
            dealer_cumulative[symbol] = {"error": str(e)}
            if "HTTP 401" in str(e) or "HTTP 403" in str(e):
                logger.error(
                    "Stopping after authentication failure on dealer cumulative fetch."
                )
                sys.exit(1)
    raw_data["dealer_cumulative"] = dealer_cumulative

    logger.debug("Fetching stock fundamentals for watchlist symbols...")

    async def _fetch_single_fundamentals(sym: str) -> None:
        try:
            # Navigate to the tearsheet page first to establish session for this endpoint
            await browser_page.goto(
                config.BASE_API_URL + f"/sastoshare/tearsheet/{sym}",
                wait_until="domcontentloaded",
                timeout=30000,
            )
            # Wait for CF on the tearsheet page; click Turnstile if present
            await login.wait_for_cloudflare(browser_page, timeout_ms=15000)
            await asyncio.sleep(1)

            # Verify the tearsheet page actually loaded (not login redirect or CF block)
            if not await login.verify_page_loaded(browser_page, expected_path_fragment=f"/tearsheet/{sym}"):
                logger.warning(f"Tearsheet page did not load correctly for {sym} — skipping fundamentals")
                return

            await fetcher.human_delay(1.0, 2.5)

            fund_data = await fetcher.fetch_stock_fundamentals(sym)
            if fund_data:
                financials_by_symbol[sym] = {
                    "eps": fund_data.get("eps"),
                    "pe": fund_data.get("pe"),
                    "book_value": fund_data.get("book_value"),
                    "roe": fund_data.get("roe"),
                    "market_cap": fund_data.get("market_cap"),
                }
                if fund_data.get("w52_high") is not None:
                    ltp = fund_data.get("ltp")
                    dist_pct = None
                    if ltp and fund_data["w52_high"]:
                        dist_pct = round(
                            (fund_data["w52_high"] - float(ltp)) / fund_data["w52_high"] * 100, 2
                        )
                    w52_by_symbol[sym] = {
                        "high": fund_data["w52_high"],
                        "low": fund_data.get("w52_low"),
                        "dist_high_pct": dist_pct,
                    }
                if fund_data.get("sector"):
                    sector_by_symbol[sym] = fund_data["sector"]
                if fund_data.get("ltp") and sym not in market_summary_by_symbol:
                    market_summary_by_symbol[sym] = {
                        "ltp": float(fund_data["ltp"]),
                        "change_pct": None,
                        "volume": None,
                    }

            pp_data = await fetcher.fetch_price_performance(sym, fund_data.get("sector", "") if fund_data else "")
            if pp_data:
                mt = pp_data.get("monthly_trend", [])
                if mt and isinstance(mt, list):
                    latest = mt[0]
                    price_performance_by_symbol[sym] = {
                        "today_return": latest.get("today_return"),
                        "one_week_return": latest.get("one_week_return"),
                        "one_month_return": latest.get("one_month_return"),
                        "three_month_return": latest.get("three_month_return"),
                        "six_month_return": latest.get("six_month_return"),
                        "one_year_return": latest.get("one_year_return"),
                    }

            ps_data = await fetcher.fetch_price_summary(sym)
            if ps_data and isinstance(ps_data, list) and len(ps_data) > 0:
                latest = ps_data[0]
                if sym not in market_summary_by_symbol or not market_summary_by_symbol[sym].get("ltp"):
                    if latest.get("close"):
                        if sym not in market_summary_by_symbol:
                            market_summary_by_symbol[sym] = {}
                        market_summary_by_symbol[sym]["ltp"] = float(latest["close"])
        except Exception as e:
            logger.warning(f"Failed to fetch fundamentals/performance for {sym}: {e}")

    fund_symbols = list({s.symbol for s in buy_candidates + sell_candidates})
    for i, sym in enumerate(fund_symbols):
        if i > 0:
            await fetcher.human_delay(1.0, 3.0)
        await _fetch_single_fundamentals(sym)
    logger.debug(
        f"Fundamentals: {len(financials_by_symbol)} symbol(s), "
        f"{len(sector_by_symbol)} with sector, "
        f"{len(w52_by_symbol)} with 52-week data, "
        f"{len(price_performance_by_symbol)} with performance data."
    )

    logger.debug("Fetching detailed financial statements for watchlist symbols...")
    financial_statements_by_symbol: dict = {}

    async def _fetch_single_financials(sym: str) -> None:
        try:
            fin_data = await fetcher.fetch_stock_financials(sym)
            if fin_data:
                financial_statements_by_symbol[sym] = fin_data
        except Exception as e:
            logger.warning(f"Failed to fetch financial statements for {sym}: {e}")

    for i, sym in enumerate(watchlist_symbols):
        if i > 0:
            await fetcher.human_delay(1.0, 3.0)
        await _fetch_single_financials(sym)
    logger.debug(
        f"Financial statements: {len(financial_statements_by_symbol)} symbol(s)"
    )

    logger.debug("Building AI prompt...")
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
        financials_by_symbol=financials_by_symbol,
        w52_by_symbol=w52_by_symbol,
        supply_events_by_symbol=supply_events_by_symbol,
        sector_by_symbol=sector_by_symbol,
        top_gainers=raw_data.get("top_gainers", []),
        top_losers=raw_data.get("top_losers", []),
        top_volume=raw_data.get("top_volume", []),
        home_summary=raw_data.get("home_summary", {}),
        broker_registry=broker_registry,
        dividend_history=raw_data.get("dividend_history"),
        promoter_lock=raw_data.get("promoter_lock"),
        dealer_cumulative=raw_data.get("dealer_cumulative"),
        price_performance=price_performance_by_symbol,
        financial_statements=financial_statements_by_symbol,
    )

    pre_ai_payload = {
        "analysis_date": today_str,
        "user_message_format": "toon",
        "system_prompt": system_prompt,
        "user_message_toon": user_message,
        "candidates": {
            "buy": [{"symbol": s.symbol, "score": s.score} for s in buy_candidates],
            "sell": [{"symbol": s.symbol, "score": s.score} for s in sell_candidates],
        },
        "caution_symbols": caution_symbols,
        "raw_snapshot": {
            "top_accumulation": raw_data["top_accumulation"],
            "top_distribution": raw_data["top_distribution"],
            "broker_picks": raw_data["broker_picks"],
            "broker_holdings": raw_data["broker_holdings"],
            "dealer_cumulative": raw_data["dealer_cumulative"],
            "market_summary": raw_data.get("market_summary"),
            "top_gainers": raw_data.get("top_gainers"),
            "top_losers": raw_data.get("top_losers"),
            "top_volume": raw_data.get("top_volume"),
            "nepse_index": raw_data.get("nepse_index"),
            "nepse_change_pct": raw_data.get("nepse_change_pct"),
            "home_summary": raw_data.get("home_summary"),
            "dividend_history": raw_data.get("dividend_history"),
            "promoter_lock": raw_data.get("promoter_lock"),
        },
    }

    pre_ai_path = config.OUTPUT_DIR / f"pre_ai_payload_{today_str}.json"
    with open(pre_ai_path, "w", encoding="utf-8") as f:
        json.dump(pre_ai_payload, f, indent=2, ensure_ascii=False)
    logger.debug(f"Saved pre-AI payload: {pre_ai_path}")

    pre_ai_toon_path = config.OUTPUT_DIR / f"pre_ai_payload_{today_str}.toon"
    with open(pre_ai_toon_path, "w", encoding="utf-8") as f:
        f.write(build_pre_ai_archive_toon(pre_ai_payload))
    logger.debug(f"Saved full pre-AI TOON archive: {pre_ai_toon_path}")

    ai_input_toon_path = config.OUTPUT_DIR / f"ai_input_{today_str}.toon"
    with open(ai_input_toon_path, "w", encoding="utf-8") as f:
        f.write(user_message)
    logger.debug(f"Saved compact AI TOON input: {ai_input_toon_path}")

    distribution_toon_path = config.OUTPUT_DIR / f"distribution_payload_{today_str}.toon"
    with open(distribution_toon_path, "w", encoding="utf-8") as f:
        f.write(build_distribution_archive_toon(
            analysis_date=today_str,
            raw_data=raw_data,
            sell_candidates=sell_candidates,
            caution_symbols=caution_symbols,
            market_summary_by_symbol=market_summary_by_symbol,
            history_by_symbol=history_by_symbol,
            supply_events_by_symbol=supply_events_by_symbol,
        ))
    logger.debug(f"Saved distribution TOON archive: {distribution_toon_path}")

    broker_holdings_toon_path = \
        config.OUTPUT_DIR / f"broker_holdings_payload_{today_str}.toon"
    with open(broker_holdings_toon_path, "w", encoding="utf-8") as f:
        f.write(build_broker_holdings_archive_toon(
            analysis_date=today_str,
            broker_holdings=raw_data["broker_holdings"],
            symbols=holding_symbols,
        ))
    logger.debug(f"Saved broker holdings TOON archive: {broker_holdings_toon_path}")

    dealer_cumulative_toon_path = \
        config.OUTPUT_DIR / f"dealer_cumulative_payload_{today_str}.toon"
    with open(dealer_cumulative_toon_path, "w", encoding="utf-8") as f:
        f.write(build_dealer_cumulative_archive_toon(
            analysis_date=today_str,
            dealer_cumulative=raw_data["dealer_cumulative"],
            symbols=dealer_symbols,
        ))
    logger.debug(f"Saved dealer cumulative TOON archive: {dealer_cumulative_toon_path}")

    logger.debug("Calling AI for analysis...")
    try:
        watchlist_data = await ai_client.call_ai(system_prompt, user_message)
    except Exception as e:
        logger.error(f"AI call failed: {e}")
        logger.warning("Outputting pre-filter scored list (no AI analysis).")
        watchlist_data = _fallback_watchlist(
            buy_candidates, sell_candidates, caution_symbols, today_str
        )

    output.print_watchlist(
        watchlist_data,
        nepse_index=raw_data.get("nepse_index"),
        nepse_change_pct=raw_data.get("nepse_change_pct"),
    )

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
            "broker_holdings": raw_data["broker_holdings"],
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

    await fetcher.close_request_context()
    await browser.close()
    await playwright.stop()

    logger.info("-" * 60)
    logger.success(f"Run complete. API Summary: {fetcher.stats.get_summary()}")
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
