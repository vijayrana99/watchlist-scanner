"""
run_analysis.py - Entry point for NEPSE Intelligence Platform.

Usage:
    python run_analysis.py                                      # run everything
    python run_analysis.py --steps top-accumulation            # single step
    python run_analysis.py --steps top-accumulation broker-picks looser-gainer
    python run_analysis.py --steps price-summary --symbols NICA NABIL
    python run_analysis.py --steps ai                          # re-run AI only
    python run_analysis.py --steps ai --date 2026-05-07        # AI on past data
    python run_analysis.py --force                             # ignore cached files

Step names (use with --steps):
  Global   : top-accumulation  broker-picks  looser-gainer  nepse-index
             home-summary  dividend-history  promoter-lock  sector-growth
  Per-stock: broker-holdings  dealer  fundamentals
             price-summary  price-performance  stock-financials  financials-menu
  AI       : ai
"""

import argparse
import asyncio
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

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
import output_manager
import compiler
import consolidator

# ══════════════════════════════════════════════════════════════════════════════
# CLI STEP REGISTRY
# ══════════════════════════════════════════════════════════════════════════════

GLOBAL_STEPS = {
    "top-accumulation",
    "broker-picks",
    "looser-gainer",
    "nepse-index",
    "home-summary",
    "dividend-history",
    "promoter-lock",
    "sector-growth",
}

PER_STOCK_STEPS = {
    "broker-holdings",
    "dealer",
    "fundamentals",
    "price-summary",
    "price-performance",
    "stock-financials",
    "financials-menu",
}

ALL_STEPS = GLOBAL_STEPS | PER_STOCK_STEPS | {"ai"}


# ══════════════════════════════════════════════════════════════════════════════
# CLI ARGUMENT PARSER
# ══════════════════════════════════════════════════════════════════════════════

def parse_args():
    parser = argparse.ArgumentParser(
        prog="run_analysis.py",
        description="NEPSE Intelligence Platform -- fetch, score, and analyse NEPSE data.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Examples:
  python run_analysis.py
  python run_analysis.py --steps top-accumulation
  python run_analysis.py --steps top-accumulation broker-picks looser-gainer
  python run_analysis.py --steps price-summary stock-financials --symbols NICA NABIL
  python run_analysis.py --steps ai
  python run_analysis.py --steps ai --date 2026-05-07
  python run_analysis.py --force""",
    )
    parser.add_argument(
        "--steps", nargs="+", metavar="STEP", default=None,
        choices=sorted(ALL_STEPS),
        help="One or more step names to run. Omit to run all.",
    )
    parser.add_argument(
        "--symbols", nargs="+", metavar="SYMBOL", default=None,
        help="Override candidate symbols for per-stock steps.",
    )
    parser.add_argument(
        "--force", action="store_true", default=False,
        help="Re-fetch and overwrite output files even if they already exist.",
    )
    parser.add_argument(
        "--date", default=None, metavar="YYYY-MM-DD",
        help="Target date for reading/writing output files. Defaults to today.",
    )
    parser.add_argument(
        "--from-compiled", action="store_true", default=False,
        help="Skip compilation/scoring — load compiled.json directly for AI analysis.",
    )
    return parser.parse_args()


# ══════════════════════════════════════════════════════════════════════════════
# TOON FORMAT HELPERS (unchanged from original)
# ══════════════════════════════════════════════════════════════════════════════

def _toon_value(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "1" if value else "0"
    return str(value).replace("|", "/").replace("\n", " ")

def _toon_json(value):
    if value is None:
        return ""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).replace("|", "/")

def _append_flow_table(lines, title, flow_by_range):
    lines.extend(["", f"{title}:", "range|broker_id|symbol|qty|percent"])
    for date_range, broker_map in flow_by_range.items():
        if not isinstance(broker_map, dict):
            lines.append("|".join([_toon_value(date_range), "", "", "", ""]))
            continue
        for broker_id, stock_list in broker_map.items():
            if not isinstance(stock_list, list):
                lines.append("|".join([_toon_value(date_range), _toon_value(broker_id), "", "", _toon_json(stock_list)]))
                continue
            for entry in stock_list:
                if not isinstance(entry, dict):
                    lines.append("|".join([_toon_value(date_range), _toon_value(broker_id), "", "", _toon_json(entry)]))
                    continue
                lines.append("|".join([
                    _toon_value(date_range), _toon_value(broker_id),
                    _toon_value(entry.get("broker")), _toon_value(entry.get("qty")),
                    _toon_value(entry.get("percent")),
                ]))

def _append_broker_picks(lines, broker_picks):
    lines.extend(["", "raw_broker_picks:", "broker_id|range|payload_json"])
    if not isinstance(broker_picks, dict):
        lines.append("|".join(["", "", _toon_json(broker_picks)]))
        return
    for broker_id, ranges in broker_picks.items():
        if not isinstance(ranges, dict):
            lines.append("|".join([_toon_value(broker_id), "", _toon_json(ranges)]))
            continue
        for date_range, payload in ranges.items():
            lines.append("|".join([_toon_value(broker_id), _toon_value(date_range), _toon_json(payload)]))

def _append_broker_holdings(lines, broker_holdings):
    lines.extend(["", "raw_broker_holdings:", "symbol|range|payload_json"])
    if not isinstance(broker_holdings, dict):
        lines.append("|".join(["", "", _toon_json(broker_holdings)]))
        return
    for symbol, ranges in broker_holdings.items():
        if not isinstance(ranges, dict):
            lines.append("|".join([_toon_value(symbol), "", _toon_json(ranges)]))
            continue
        for date_range, payload in ranges.items():
            lines.append("|".join([_toon_value(symbol), _toon_value(date_range), _toon_json(payload)]))

def _append_dealer_cumulative(lines, dealer_cumulative):
    lines.extend(["", "raw_dealer_cumulative:", "symbol|payload_json"])
    if not isinstance(dealer_cumulative, dict):
        lines.append("|".join(["", _toon_json(dealer_cumulative)]))
        return
    for symbol, payload in dealer_cumulative.items():
        lines.append("|".join([_toon_value(symbol), _toon_json(payload)]))

def _append_sequence(lines, title, data):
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

def _flow_entries_for_symbol(symbol, flow_data):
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
            entries.append({"broker_id": str(broker_id), "qty": entry.get("qty"), "percent": entry.get("percent")})
    return entries

def _flow_cell(entries):
    items = []
    for entry in entries:
        percent = str(entry.get("percent") or "").replace(" ", "")
        items.append(":".join([_toon_value(entry.get("broker_id")), _toon_value(entry.get("qty")), _toon_value(percent)]))
    return ",".join(items)

def _score_breakdown_cell(score):
    return ",".join(f"{_toon_value(key)}={_toon_value(value)}" for key, value in sorted(score.breakdown.items()))


# ══════════════════════════════════════════════════════════════════════════════
# TOON ARCHIVE BUILDERS (unchanged from original)
# ══════════════════════════════════════════════════════════════════════════════

def build_pre_ai_archive_toon(pre_ai_payload):
    raw = pre_ai_payload.get("raw_snapshot", {})
    candidates = pre_ai_payload.get("candidates", {})
    lines = [
        "format: toon", "archive_type: pre_ai_payload_full",
        f"analysis_date: {_toon_value(pre_ai_payload.get('analysis_date'))}",
        f"user_message_format: {_toon_value(pre_ai_payload.get('user_message_format'))}",
        "market_context:", f"  nepse_index: {_toon_value(raw.get('nepse_index'))}",
        f"  nepse_change_pct: {_toon_value(raw.get('nepse_change_pct'))}",
        f"caution_symbols: {','.join(_toon_value(s) for s in pre_ai_payload.get('caution_symbols', []))}",
        "", "candidate_scores_buy:", "symbol|score",
    ]
    for item in candidates.get("buy", []):
        lines.append("|".join([_toon_value(item.get("symbol")), _toon_value(item.get("score"))]))
    lines.extend(["", "candidate_scores_sell:", "symbol|score"])
    for item in candidates.get("sell", []):
        lines.append("|".join([_toon_value(item.get("symbol")), _toon_value(item.get("score"))]))
    lines.extend(["", "", "ai_user_message_toon:", "```toon", pre_ai_payload.get("user_message_toon", ""), "```"])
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

def build_broker_holdings_archive_toon(analysis_date, broker_holdings, symbols):
    lines = [
        "format: toon", "archive_type: broker_holdings_full",
        f"analysis_date: {_toon_value(analysis_date)}",
        "source_endpoint: /sastoshare/swing-traders/floor-sheet",
        "source_note: Top Broker Holding - total buy minus total sales",
        f"ranges: {','.join(config.BROKER_HOLDING_RANGES)}",
        f"symbols: {','.join(_toon_value(symbol) for symbol in symbols)}",
    ]
    _append_broker_holdings(lines, broker_holdings)
    return "\n".join(lines)

def build_dealer_cumulative_archive_toon(analysis_date, dealer_cumulative, symbols):
    lines = [
        "format: toon", "archive_type: dealer_cumulative_full",
        f"analysis_date: {_toon_value(analysis_date)}",
        "source_endpoint: /sastoshare/dealers/filter/cumulative",
        "source_note: Net broker holding change per stock",
        f"symbols: {','.join(_toon_value(symbol) for symbol in symbols)}",
    ]
    _append_dealer_cumulative(lines, dealer_cumulative)
    return "\n".join(lines)

def build_distribution_archive_toon(analysis_date, raw_data, sell_candidates, caution_symbols, market_summary_by_symbol, history_by_symbol, supply_events_by_symbol):
    dist_by_range = raw_data.get("top_distribution") or {}
    accum_by_range = raw_data.get("top_accumulation") or {}
    caution_set = set(caution_symbols)
    lines = [
        "format: toon", "archive_type: distribution_full",
        f"analysis_date: {_toon_value(analysis_date)}",
        "source_endpoint: /sastoshare/floorsheet/top-accumulation",
        "source_type: top-broker-top-sales", "ranges: today,1_week,2_week",
        "market_context:", f"  nepse_index: {_toon_value(raw_data.get('nepse_index'))}",
        f"  nepse_change_pct: {_toon_value(raw_data.get('nepse_change_pct'))}",
        f"caution_symbols: {','.join(_toon_value(s) for s in caution_symbols)}",
        "", "distribution_candidates:",
        "symbol|score|caution|ltp|chg_pct|volume|seller_count_today|dist_today|dist_1w|dist_2w|accum_today_conflict|prev_session|sessions_5|supply_events|score_breakdown",
    ]
    for score in sell_candidates:
        sym = score.symbol
        mkt = market_summary_by_symbol.get(sym, {})
        hist = history_by_symbol.get(sym, {})
        events = supply_events_by_symbol.get(sym, {}).get("events", [])
        lines.append("|".join([
            _toon_value(sym), _toon_value(score.score), _toon_value(sym in caution_set),
            _toon_value(mkt.get("ltp")), _toon_value(mkt.get("change_pct")), _toon_value(mkt.get("volume")),
            _toon_value(score.broker_count_selling),
            _flow_cell(_flow_entries_for_symbol(sym, dist_by_range.get("today", {}))),
            _flow_cell(_flow_entries_for_symbol(sym, dist_by_range.get("1_week", {}))),
            _flow_cell(_flow_entries_for_symbol(sym, dist_by_range.get("2_week", {}))),
            _flow_cell(_flow_entries_for_symbol(sym, accum_by_range.get("today", {}))),
            _toon_value(hist.get("in_previous_session")), _toon_value(hist.get("sessions_in_last_5")),
            ",".join(_toon_value(event) for event in events), _score_breakdown_cell(score),
        ]))
    _append_flow_table(lines, "raw_top_distribution", dist_by_range)
    _append_flow_table(lines, "raw_top_accumulation_conflict_context", accum_by_range)
    _append_sequence(lines, "raw_market_summary", raw_data.get("market_summary"))
    _append_sequence(lines, "raw_top_losers", raw_data.get("top_losers"))
    _append_sequence(lines, "raw_top_volume", raw_data.get("top_volume"))
    return "\n".join(lines)


# ══════════════════════════════════════════════════════════════════════════════
# BROWSER / AUTH HELPERS (unchanged from original)
# ══════════════════════════════════════════════════════════════════════════════

async def _launch_browser(playwright):
    return await playwright.chromium.launch(
        headless=config.HEADLESS,
        args=[
            "--disable-blink-features=AutomationControlled", "--disable-dev-shm-usage",
            "--disable-setuid-sandbox", "--no-sandbox", "--disable-gpu",
            "--disable-software-rasterizer", "--disable-features=GestureTapHighlight",
            "--hide-scrollbars", "--disable-extensions", "--disable-default-apps",
            "--disable-sync", "--metrics-recording-only", "--no-first-run",
        ],
    )

async def _new_scanner_context(browser):
    context = await browser.new_context(
        viewport={"width": config.VIEWPORT_WIDTH, "height": config.VIEWPORT_HEIGHT},
        user_agent=config.USER_AGENT, base_url=config.BASE_API_URL,
        locale="en-US", timezone_id="Asia/Kathmandu", permissions=["geolocation"],
    )
    await context.set_extra_http_headers(config.API_HEADERS)
    return context

async def _sastoshare_api_session_is_valid(page):
    result = await page.evaluate(
        """async ({fsk}) => {
            const url = new URL("/sastoshare/floorsheet/top-accumulation", window.location.origin);
            url.searchParams.set("fsk", fsk);
            url.searchParams.set("range", "today");
            url.searchParams.set("type", "top-broker-top-purchase");
            const response = await fetch(url.toString(), {
                headers: {"Accept": "application/json, text/plain, */*", "X-Requested-With": "XMLHttpRequest"},
                credentials: "same-origin",
            });
            return {status: response.status};
        }""", {"fsk": config.FSK})
    return result["status"] not in (401, 403)

async def _create_authenticated_request_context():
    playwright = await async_playwright().start()
    browser = None
    try:
        for attempt in range(1, 3):
            browser = await _launch_browser(playwright)
            context = await _new_scanner_context(browser)
            page = await context.new_page()
            await login.apply_stealth(page)
            page.set_default_timeout(60000)
            page.set_default_navigation_timeout(60000)
            auth_success = await login.ensure_authenticated(context, page)
            if not auth_success:
                raise Exception("Authentication returned False. Check credentials in .env")
            await page.goto(config.BASE_API_URL + config.ENDPOINT_TOP_ACCUMULATION, wait_until="domcontentloaded")
            if await _sastoshare_api_session_is_valid(page):
                logger.success("Authentication complete.")
                cookie_fsk = fetcher._load_fsk_from_cookies()
                if cookie_fsk:
                    config.FSK = cookie_fsk
                return playwright, browser, page
            if attempt == 1 and config.SESSION_FILE.exists():
                logger.warning("Restored session cannot access SastoShare API. Forcing fresh login.")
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


# ══════════════════════════════════════════════════════════════════════════════
# DATA HELPERS
# ══════════════════════════════════════════════════════════════════════════════

def _assemble_raw_data(tier1, tier2, tier3=None):
    """Builds a raw_data dict from tier results, matching the original structure."""
    raw_data = {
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
    for key, val in (tier1 or {}).items():
        if key.startswith("top_accumulation__"):
            rng = key.removeprefix("top_accumulation__")
            raw_data["top_accumulation"][rng] = val or {}
        elif key.startswith("top_distribution__"):
            rng = key.removeprefix("top_distribution__")
            raw_data["top_distribution"][rng] = val or {}
        elif key == "looser_gainer__gainer":
            raw_data["top_gainers"] = val if isinstance(val, list) else []
        elif key == "looser_gainer__looser":
            raw_data["top_losers"] = val if isinstance(val, list) else []
        elif key == "nepse_index__NEPSE":
            if isinstance(val, dict):
                raw_data["nepse_index"] = val.get("ltp")
                raw_data["nepse_change_pct"] = val.get("chg")
        elif key == "home_summary":
            if isinstance(val, dict):
                raw_data["home_summary"] = val
                raw_data["top_volume"] = val.get("turnover_daily", [])
        elif key == "dividend_history":
            raw_data["dividend_history"] = val if isinstance(val, list) else []
        elif key == "promoter_lock":
            raw_data["promoter_lock"] = val if isinstance(val, list) else []

    if tier2:
        broker_picks = {}
        for key, val in tier2.items():
            if key.startswith("broker_picks__"):
                parts = key.removeprefix("broker_picks__").split("__", 1)
                if len(parts) == 2:
                    bid, rng = parts
                    broker_picks.setdefault(bid, {})[rng] = val
        raw_data["broker_picks"] = broker_picks

    if tier3:
        broker_holdings = {}
        dealer_cumulative = {}
        for key, val in tier3.items():
            if key.startswith("broker_holdings__"):
                rest = key.removeprefix("broker_holdings__")
                parts = rest.split("__", 1)
                if len(parts) == 2:
                    sym, rng = parts
                    broker_holdings.setdefault(sym, {})[rng] = val
            elif key.startswith("dealer_cumulative__"):
                sym = key.removeprefix("dealer_cumulative__")
                dealer_cumulative[sym] = val
        raw_data["broker_holdings"] = broker_holdings
        raw_data["dealer_cumulative"] = dealer_cumulative

    return raw_data


def _build_helper_sets(raw_data):
    top_volume_symbols = set()
    if isinstance(raw_data.get("top_volume"), list):
        for item in raw_data["top_volume"]:
            if isinstance(item, dict) and item.get("symbol"):
                top_volume_symbols.add(item["symbol"])
    top_gainer_symbols = set()
    if isinstance(raw_data.get("top_gainers"), list):
        for item in raw_data["top_gainers"]:
            if isinstance(item, dict) and item.get("symbol"):
                top_gainer_symbols.add(item["symbol"])
    top_loser_symbols = set()
    if isinstance(raw_data.get("top_losers"), list):
        for item in raw_data["top_losers"]:
            if isinstance(item, dict) and item.get("symbol"):
                top_loser_symbols.add(item["symbol"])
    return top_volume_symbols, top_gainer_symbols, top_loser_symbols


def _build_market_summary_by_symbol(raw_data):
    market_summary_by_symbol = {}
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
                    "buy_qty": buy_qty, "sell_qty": sell_qty,
                    "net_positive": (buy_qty > sell_qty) if (buy_qty or sell_qty) else None,
                }
    return market_summary_by_symbol


def _load_raw_data_from_files(date_str):
    """Reconstructs raw_data from per-call JSON files (for --steps ai mode)."""
    raw_data = {
        "top_accumulation": {}, "top_distribution": {},
        "broker_picks": {}, "broker_holdings": {},
        "dealer_cumulative": {},
        "market_summary": None, "top_gainers": [], "top_losers": [],
        "top_volume": [], "nepse_index": None, "nepse_change_pct": None,
        "home_summary": {}, "dividend_history": [], "promoter_lock": [],
    }
    for r in config.CONFIRMED_RANGES:
        raw_data["top_accumulation"][r] = output_manager.load_json(date_str, f"top_accumulation__{r}.json") or {}
        raw_data["top_distribution"][r] = output_manager.load_json(date_str, f"top_distribution__{r}.json") or {}
    raw_data["top_gainers"] = output_manager.load_json(date_str, "looser_gainer__gainer.json") or []
    raw_data["top_losers"] = output_manager.load_json(date_str, "looser_gainer__looser.json") or []
    nepse = output_manager.load_json(date_str, "nepse_index__NEPSE.json") or {}
    if isinstance(nepse, dict):
        raw_data["nepse_index"] = nepse.get("ltp")
        raw_data["nepse_change_pct"] = nepse.get("chg")
    home = output_manager.load_json(date_str, "home_summary.json") or {}
    if isinstance(home, dict):
        raw_data["home_summary"] = home
        raw_data["top_volume"] = home.get("turnover_daily", [])
    raw_data["dividend_history"] = output_manager.load_json(date_str, "dividend_history.json") or []
    raw_data["promoter_lock"] = output_manager.load_json(date_str, "promoter_lock.json") or []

    broker_picks = {}
    for fname in output_manager.list_available(date_str):
        if fname.startswith("broker_picks__"):
            stem = fname.removesuffix(".json")
            parts = stem.removeprefix("broker_picks__").split("__", 1)
            if len(parts) == 2:
                bid, rng = parts
                broker_picks.setdefault(bid, {})[rng] = output_manager.load_json(date_str, fname) or {}
    raw_data["broker_picks"] = broker_picks

    broker_holdings = {}
    dealer_cumulative = {}
    for fname in output_manager.list_available(date_str):
        if fname.startswith("broker_holdings__"):
            stem = fname.removesuffix(".json")
            rest = stem.removeprefix("broker_holdings__")
            parts = rest.split("__", 1)
            if len(parts) == 2:
                sym, rng = parts
                broker_holdings.setdefault(sym, {})[rng] = output_manager.load_json(date_str, fname) or {}
        elif fname.startswith("dealer_cumulative__"):
            sym = fname.removesuffix(".json").removeprefix("dealer_cumulative__")
            dealer_cumulative[sym] = output_manager.load_json(date_str, fname) or {}
    raw_data["broker_holdings"] = broker_holdings
    raw_data["dealer_cumulative"] = dealer_cumulative
    return raw_data


def _fallback_watchlist(buy_candidates, sell_candidates, caution_symbols, date_str):
    return {
        "analysis_date": date_str,
        "market_comment": "AI analysis unavailable. Showing pre-filter scored list only.",
        "watchlist": [
            {"rank": i + 1, "symbol": s.symbol, "ltp": None, "score": s.score,
             "trend": "Unknown", "risk_flags": ["ai_unavailable"]}
            for i, s in enumerate(buy_candidates[:config.WATCHLIST_SIZE])
        ],
        "excluded_caution_stocks": [
            {"symbol": s, "reason": "Appears in both lists."} for s in caution_symbols
        ],
    }


# ══════════════════════════════════════════════════════════════════════════════
# MAIN
# ══════════════════════════════════════════════════════════════════════════════

async def main():
    args = parse_args()
    date_str = args.date or datetime.now().strftime("%Y-%m-%d")
    steps_to_run = set(args.steps) if args.steps else set(ALL_STEPS)
    fetch_steps = steps_to_run - {"ai"}

    logger.info("=" * 60)
    logger.info("NEPSE Intelligence Platform - Starting")
    logger.info(f"Date  : {date_str}")
    logger.info(f"Steps : {', '.join(sorted(steps_to_run))}")
    logger.info(f"Force : {args.force}")
    if args.symbols:
        logger.info(f"Symbols (CLI override): {args.symbols}")
    logger.info("=" * 60)

    # Validate config
    try:
        config.validate_config()
    except ValueError as e:
        logger.error(str(e)); sys.exit(1)

    session_store.cleanup_old_sessions()

    # Load broker registry
    broker_registry = {}
    if config.BROKER_REGISTRY_FILE.exists():
        try:
            with open(config.BROKER_REGISTRY_FILE, "r", encoding="utf-8") as f:
                broker_registry = json.load(f)
            logger.info(f"Loaded broker registry: {len(broker_registry)} entries.")
        except Exception as e:
            logger.warning(f"Could not load broker registry: {e}. Using broker IDs.")
    else:
        logger.warning("broker_registry.json not found. Broker IDs will be shown as numbers.")

    # Shared state
    buy_candidates = []
    sell_candidates = []
    caution_symbols = []
    history_by_symbol = {}
    raw_data = {}
    financials_by_symbol = {}
    w52_by_symbol = {}
    sector_by_symbol = {}
    price_performance_by_symbol = {}
    financial_statements_by_symbol = {}
    market_summary_by_symbol = {}
    broker_flips = []
    holding_symbols = []
    dealer_symbols = []
    watchlist_symbols = set()

    # ══════════════════════════════════════════════════════════════════════════
    # FETCH PHASE
    # ══════════════════════════════════════════════════════════════════════════

    if fetch_steps:
        playwright, browser, page = await _create_authenticated_request_context()
        fetcher.set_browser_page(page)

        # --- Tier 1: Global independent APIs (concurrent via httpx) ---
        tier1_steps = steps_to_run & GLOBAL_STEPS
        tier1 = {}
        if tier1_steps:
            logger.info(f"Tier-1: fetching {sorted(tier1_steps)} ({config.CONCURRENCY_LIMIT} concurrent)...")
            tier1 = await fetcher.fetch_all_global(tier1_steps)
            output_manager.save_batch(tier1, date_str, force=args.force)
            if "looser-gainer" in steps_to_run:
                output_manager.compile_gainer_loser(date_str, force=args.force)
            if "nepse-index" in steps_to_run:
                output_manager.compile_nepse_index(date_str, force=args.force)
            if "home-summary" in steps_to_run:
                output_manager.compile_home_summary(date_str, force=args.force)
            if "dividend-history" in steps_to_run:
                output_manager.compile_dividend_history(date_str, force=args.force)
            if "promoter-lock" in steps_to_run:
                output_manager.compile_promoter_lock(date_str, force=args.force)
            if "top-accumulation" in steps_to_run:
                output_manager.compile_top_accumulation(date_str, force=args.force)
            logger.success(f"Tier-1 complete: {len(tier1)} results.")

        # --- Sector growth fetch ---
        if "sector-growth" in steps_to_run:
            sectors = args.symbols if args.symbols else config.KNOWN_SECTORS
            for sector in sectors:
                try:
                    data = await fetcher.fetch_sector_growth(sector)
                    output_manager.save_json(data, date_str, f"sector_growth__{sector}.json", force=args.force)
                    output_manager.compile_sector_growth(date_str, sector, force=args.force)
                    logger.success(f"Sector growth: {sector} ({len(data)} records)")
                except Exception as e:
                    logger.error(f"Failed to fetch sector growth for {sector}: {e}")

        # --- Tier 2: Broker picks (concurrent via httpx) ---
        tier2 = {}
        if "broker-picks" in steps_to_run:
            accum_today = tier1.get("top_accumulation__today")
            if not accum_today:
                accum_today = output_manager.load_json(date_str, "top_accumulation__today.json") or {}
            broker_ids_for_picks = list(accum_today.keys())
            if broker_ids_for_picks:
                logger.info(f"Tier-2: broker picks for {len(broker_ids_for_picks)} brokers...")
                tier2 = await fetcher.fetch_all_broker_picks(broker_ids_for_picks, steps_to_run)
                output_manager.save_batch(tier2, date_str, force=args.force)
                output_manager.compile_broker_picks(date_str, force=args.force)
                logger.success(f"Tier-2 complete: {len(tier2)} results.")
            else:
                logger.warning("Tier-2: no broker IDs from accumulation. Skipping broker-picks.")

        # Assemble raw_data for scoring
        raw_data = _assemble_raw_data(tier1, tier2)
        top_volume_symbols, top_gainer_symbols, top_loser_symbols = _build_helper_sets(raw_data)
        market_summary_by_symbol = _build_market_summary_by_symbol(raw_data)

        # --- Scoring ---
        accum_today = raw_data["top_accumulation"].get("today", {})
        accum_1w = raw_data["top_accumulation"].get("1_week", {})
        accum_2w = raw_data["top_accumulation"].get("2_week", {})
        dist_today = raw_data["top_distribution"].get("today", {})
        dist_1w = raw_data["top_distribution"].get("1_week", {})
        dist_2w = raw_data["top_distribution"].get("2_week", {})

        past_sessions = session_store.load_latest_sessions(config.HISTORY_SESSIONS)
        supply_events_by_symbol = {}
        upper_circuits = set()

        init_buy = scorer.score_buy_candidates(
            accum_today=accum_today, accum_1w=accum_1w, accum_2w=accum_2w,
            dist_today=dist_today, top_volume_symbols=top_volume_symbols,
            top_gainer_symbols=top_gainer_symbols, market_summary=market_summary_by_symbol,
            history={}, supply_events=supply_events_by_symbol, upper_circuits=upper_circuits,
        )
        init_sell = scorer.score_sell_candidates(
            dist_today=dist_today, dist_1w=dist_1w, dist_2w=dist_2w,
            accum_today=accum_today, top_loser_symbols=top_loser_symbols,
            market_summary=market_summary_by_symbol, history={},
            supply_events=supply_events_by_symbol,
        )
        init_buy_top, init_sell_top, _ = scorer.select_candidates(init_buy, init_sell)

        history_by_symbol = history.compute_signal_history(
            [s.symbol for s in init_buy_top], [s.symbol for s in init_sell_top], past_sessions)
        broker_flips = history.detect_broker_flips(accum_today, dist_today, past_sessions)

        logger.debug("Final scoring with history...")
        buy_scores = scorer.score_buy_candidates(
            accum_today=accum_today, accum_1w=accum_1w, accum_2w=accum_2w,
            dist_today=dist_today, top_volume_symbols=top_volume_symbols,
            top_gainer_symbols=top_gainer_symbols, market_summary=market_summary_by_symbol,
            history=history_by_symbol, supply_events=supply_events_by_symbol,
            upper_circuits=upper_circuits,
        )
        sell_scores = scorer.score_sell_candidates(
            dist_today=dist_today, dist_1w=dist_1w, dist_2w=dist_2w,
            accum_today=accum_today, top_loser_symbols=top_loser_symbols,
            market_summary=market_summary_by_symbol, history=history_by_symbol,
            supply_events=supply_events_by_symbol,
        )
        buy_candidates, sell_candidates, caution_symbols = scorer.select_candidates(buy_scores, sell_scores)

        for score in buy_candidates:
            if score.symbol not in holding_symbols:
                holding_symbols.append(score.symbol)
            if len(holding_symbols) >= config.BROKER_HOLDINGS_MAX_SYMBOLS:
                break

        watchlist_symbols = {s.symbol for s in buy_candidates + sell_candidates}
        if args.symbols:
            watchlist_symbols = set(args.symbols)
        fund_symbols = args.symbols if args.symbols else list(watchlist_symbols)

        # Also populate holding_symbols from CLI if no scoring candidates available
        if args.symbols and not holding_symbols:
            holding_symbols = args.symbols[:config.BROKER_HOLDINGS_MAX_SYMBOLS]

        # --- Per-symbol: fundamentals navigation (browser, sequential) ---
        per_stock_needed = steps_to_run & PER_STOCK_STEPS
        if "fundamentals" in per_stock_needed and fund_symbols:
            logger.debug("Fetching stock fundamentals for watchlist symbols...")
            for i, sym in enumerate(fund_symbols):
                if i > 0:
                    await fetcher.human_delay(1.0, 3.0)
                try:
                    await page.goto(
                        config.BASE_API_URL + f"/sastoshare/tearsheet/{sym}",
                        wait_until="domcontentloaded", timeout=30000)
                    await login.wait_for_cloudflare(page, timeout_ms=15000)
                    await asyncio.sleep(1)
                    if not await login.verify_page_loaded(page, expected_path_fragment=f"/tearsheet/{sym}"):
                        logger.warning(f"Tearsheet page did not load for {sym} -- skipping")
                        continue
                    await fetcher.human_delay(1.0, 2.5)
                    fund_data = await fetcher.fetch_stock_fundamentals(sym)
                    output_manager.save_json(fund_data, date_str, f"stock_fundamentals__{sym}.json", force=args.force)

                    # Inertia tearsheet for financial fields (EPS, PE, BV, ROE, Market Cap)
                    inertia_data = await fetcher.fetch_tearsheet_inertia(sym)
                    output_manager.save_json(inertia_data, date_str, f"tearsheet_inertia__{sym}.json", force=args.force)

                    if fund_data or inertia_data:
                        fd = fund_data or {}
                        idata = inertia_data or {}
                        fin = {}
                        # HTML stats fields
                        for k in ("alpha_annualized", "beta_3_month", "sharpe_ratio",
                                  "value_at_risk_95_percent", "volatility_50_day", "yield_1_year",
                                  "all_time_high", "all_time_low"):
                            v = fd.get(k)
                            if v is not None:
                                fin[k] = v
                        # Financial fields — Inertia preferred, HTML as fallback
                        for k in ("eps", "pe", "book_value", "roe", "market_cap"):
                            v = idata.get(k) or fd.get(k)
                            if v is not None:
                                fin[k] = v
                        # Inertia-only extras
                        for k in ("pb", "net_profit", "qoq_growth", "yoy_growth", "fiscal_year"):
                            v = idata.get(k)
                            if v is not None:
                                fin[k] = v
                        financials_by_symbol[sym] = fin

                        # 52-week high/low — HTML parser only (Inertia doesn't provide)
                        w52_source = fd if fd.get("week_52_high") is not None else {}
                        if w52_source.get("week_52_high") is not None:
                            ltp_v = w52_source.get("last_traded_price")
                            dist_pct = None
                            if ltp_v and w52_source["week_52_high"]:
                                try:
                                    dist_pct = round((float(w52_source["week_52_high"]) - float(ltp_v)) / float(w52_source["week_52_high"]) * 100, 2)
                                except (ValueError, ZeroDivisionError, TypeError):
                                    pass
                            w52_by_symbol[sym] = {"high": w52_source["week_52_high"], "low": w52_source.get("week_52_low"), "dist_high_pct": dist_pct}

                        # Sector — HTML preferred, Inertia as fallback
                        sector = fd.get("sector") or idata.get("sector")
                        if sector:
                            sector_by_symbol[sym] = sector
                except Exception as e:
                    logger.warning(f"Failed to fetch fundamentals for {sym}: {e}")

            # --- Per-symbol: broker holdings navigation (browser, sequential) ---
        if "broker-holdings" in per_stock_needed and holding_symbols:
            logger.debug(f"Fetching broker holdings for {len(holding_symbols)} symbol(s)...")
            try:
                await page.goto(config.BASE_API_URL + "/sastoshare/floorsheet/broker-holding", wait_until="domcontentloaded")
            except Exception as e:
                logger.warning(f"Could not open broker holding page: {e}")
            broker_holdings = {}
            for symbol in holding_symbols:
                try:
                    await page.goto(config.BASE_API_URL + "/sastoshare/floorsheet/broker-holding", wait_until="domcontentloaded")
                    await fetcher.human_delay(2.0, 5.0)
                except Exception as e:
                    logger.warning(f"Failed to navigate for {symbol}: {e}")
                broker_holdings[symbol] = {}
                for date_range in config.BROKER_HOLDING_RANGES:
                    try:
                        broker_holdings[symbol][date_range] = await fetcher.fetch_broker_holdings(symbol, date_range)
                    except Exception as e:
                        logger.warning(f"Broker holdings for {symbol} ({date_range}) failed: {e}")
                        broker_holdings[symbol][date_range] = {"error": str(e)}
                        if "HTTP 401" in str(e) or "HTTP 403" in str(e):
                            logger.error("Stopping after auth failure on broker holdings.")
                            sys.exit(1)
            raw_data["broker_holdings"] = broker_holdings
            for sym, ranges in broker_holdings.items():
                output_manager.compile_broker_holdings(date_str, sym, force=args.force, data_by_range=ranges)
                for rng, data in ranges.items():
                    output_manager.save_json(data, date_str, f"broker_holdings__{sym}__{rng}.json", force=args.force)

        # --- Dividend history ---
        if "dividend-history" in per_stock_needed:
            logger.debug(f"Fetching dividend history for {len(watchlist_symbols)} symbol(s)...")
            try:
                await page.goto(config.BASE_API_URL + "/sastoshare/dividend-book/book-trend", wait_until="domcontentloaded")
                await fetcher.human_delay(1.5, 3.0)
                all_div = await fetcher.fetch_dividend_history()
                raw_data["dividend_history"] = [item for item in all_div if item.get("symbol") in watchlist_symbols]
                output_manager.save_json(raw_data["dividend_history"], date_str, "dividend_history.json", force=args.force)
            except Exception as e:
                logger.error(f"Failed to fetch dividend history: {e}")

        # --- Promoter lock ---
        if "promoter-lock" in per_stock_needed:
            logger.debug("Fetching promoter lock-in information...")
            try:
                await page.goto(config.BASE_API_URL + "/sastoshare/promoter-lock", wait_until="domcontentloaded")
                await fetcher.human_delay(1.5, 3.0)
                all_lock = await fetcher.fetch_promoter_lock()
                six_months = datetime.now() + timedelta(days=182)
                filtered = []
                for item in all_lock:
                    ld = item.get("end_of_lock_period")
                    if ld:
                        try:
                            if datetime.strptime(ld, "%Y-%m-%d") > six_months:
                                filtered.append(item)
                        except ValueError:
                            continue
                raw_data["promoter_lock"] = filtered
                output_manager.save_json(filtered, date_str, "promoter_lock.json", force=args.force)
            except Exception as e:
                logger.error(f"Failed to fetch promoter lock: {e}")

        # --- Dealer cumulative navigation ---
        if "dealer" in per_stock_needed and fund_symbols:
            logger.debug(f"Fetching dealer cumulative for {len(fund_symbols)} symbol(s)...")
            try:
                await page.goto(config.BASE_API_URL + "/sastoshare/dealers/cumulative", wait_until="domcontentloaded")
            except Exception as e:
                logger.warning(f"Could not open dealer cumulative page: {e}")
            dealer_cumulative = {}
            for sym in fund_symbols:
                try:
                    dealer_cumulative[sym] = await fetcher.fetch_dealer_cumulative(sym)
                except Exception as e:
                    logger.warning(f"Dealer cumulative for {sym} failed: {e}")
                    dealer_cumulative[sym] = {}
                    if "HTTP 401" in str(e) or "HTTP 403" in str(e):
                        logger.error("Stopping after auth failure on dealer cumulative.")
                        sys.exit(1)
                await fetcher.human_delay(1.0, 3.0)
            raw_data["dealer_cumulative"] = dealer_cumulative
            for sym, data in dealer_cumulative.items():
                output_manager.save_json(data, date_str, f"dealer_cumulative__{sym}.json", force=args.force)
            dealer_symbols = fund_symbols
            for sym in dealer_cumulative:
                output_manager.compile_dealer_cumulative(date_str, sym, force=args.force)



        # --- Tier 3: Concurrent per-stock APIs (price-summary, price-performance, financials) ---
        tier3_steps = per_stock_needed - {"fundamentals", "broker-holdings", "dividend-history", "promoter-lock", "dealer"}
        if tier3_steps and fund_symbols:
            logger.info(f"Tier-3: {len(fund_symbols)} symbols, steps={sorted(tier3_steps)}")
            tier3 = await fetcher.fetch_all_per_stock(fund_symbols, tier3_steps, sector_by_symbol)
            output_manager.save_batch(tier3, date_str, force=args.force)
            for sym in fund_symbols:
                output_manager.compile_price_summary(date_str, sym, force=args.force)
                output_manager.compile_price_performance(date_str, sym, force=args.force)


            # Extract price_performance from tier3 results
            for key, val in tier3.items():
                if key.startswith("price_performance__"):
                    sym = key.removeprefix("price_performance__")
                    price_performance_by_symbol[sym] = val
                elif key.startswith("stock_financials__"):
                    sym = key.removeprefix("stock_financials__")
                    financial_statements_by_symbol[sym] = val

        # --- Per-symbol: price summary loop (might already be in tier3, handle both) ---
        if "price-summary" in per_stock_needed and fund_symbols and not tier3:
            # Only run if not already handled by Tier 3
            for sym in fund_symbols:
                try:
                    ps_data = await fetcher.fetch_price_summary(sym)
                    if ps_data and isinstance(ps_data, list) and len(ps_data) > 0:
                        latest = ps_data[0]
                        if sym not in market_summary_by_symbol:
                            market_summary_by_symbol[sym] = {}
                        if latest.get("close"):
                            market_summary_by_symbol[sym]["ltp"] = float(latest["close"])
                except Exception as e:
                    logger.warning(f"Failed to fetch price summary for {sym}: {e}")

        # Cleanup browser
        fetcher.set_browser_page(None)
        await fetcher.close_request_context()
        await browser.close()
        await playwright.stop()
        logger.success("Fetch phase complete. Browser closed.")

    # --- Consolidate (skip when using --from-compiled) ---
    if not args.from_compiled:
        consolidator.consolidate_all(date_str)

    # ══════════════════════════════════════════════════════════════════════════
    # AI PHASE
    # ══════════════════════════════════════════════════════════════════════════

    if "ai" in steps_to_run:
        if args.from_compiled:
            logger.info("[from-compiled] Loading compiled.json directly...")
            compiled = output_manager.load_json(date_str, "compiled.json")
            if not compiled:
                logger.error("compiled.json not found. Run without --from-compiled first to generate it.")
                sys.exit(1)
            pk = compiled["payload_kwargs"]

            # Extract all fields prompt_builder needs
            nepse_index_val = pk["nepse_index"]
            nepse_change_pct_val = pk["nepse_change_pct"]
            accum_today = pk["accum_today"]
            accum_1w = pk["accum_1w"]
            accum_2w = pk["accum_2w"]
            dist_today = pk["dist_today"]
            dist_1w = pk["dist_1w"]
            dist_2w = pk["dist_2w"]
            top_gainers = pk["top_gainers"]
            top_losers = pk["top_losers"]
            top_volume = pk["top_volume"]
            home_summary = pk["home_summary"]
            dividend_history = pk["dividend_history"]
            promoter_lock = pk["promoter_lock"]
            broker_holdings = pk["broker_holdings"]
            dealer_cumulative = pk["dealer_cumulative"]
            price_performance_by_symbol = pk["price_performance"]
            financial_statements_by_symbol = pk["financial_statements"]
            financials_by_symbol = pk["financials_by_symbol"]
            w52_by_symbol = pk["w52_by_symbol"]
            sector_by_symbol = pk["sector_by_symbol"]
            buy_candidates = []
            sell_candidates = []
            caution_symbols = []

            # Rebuild raw_data-like dict for prompt_builder compatibility
            raw_data = {
                "nepse_index": nepse_index_val,
                "nepse_change_pct": nepse_change_pct_val,
                "top_accumulation": {"today": accum_today, "1_week": accum_1w, "2_week": accum_2w},
                "top_distribution": {"today": dist_today, "1_week": dist_1w, "2_week": dist_2w},
                "top_gainers": top_gainers, "top_losers": top_losers,
                "top_volume": top_volume, "home_summary": home_summary,
                "dividend_history": dividend_history, "promoter_lock": promoter_lock,
                "broker_picks": {}, "broker_holdings": broker_holdings,
                "dealer_cumulative": dealer_cumulative, "market_summary": None,
            }

            logger.info(f"[from-compiled] NEPSE: {nepse_index_val} ({nepse_change_pct_val}%)")
            market_summary_by_symbol = {}
            history_by_symbol = {}
            supply_events_by_symbol = {}
            broker_flips = []

            logger.info(f"[from-compiled] Sending to model: {config.OPENROUTER_MODEL}")

        elif not fetch_steps:
            # Load data from saved files
            output_manager.compile_broker_picks(date_str, force=args.force)
            output_manager.compile_gainer_loser(date_str, force=args.force)
            output_manager.compile_nepse_index(date_str, force=args.force)
            output_manager.compile_home_summary(date_str, force=args.force)
            output_manager.compile_dividend_history(date_str, force=args.force)
            output_manager.compile_promoter_lock(date_str, force=args.force)
            output_manager.compile_top_accumulation(date_str, force=args.force)
            # Compile per-symbol files for all available symbols
            for fname in output_manager.list_available(date_str):
                if fname.startswith("dealer_cumulative__"):
                    sym = fname.removeprefix("dealer_cumulative__").removesuffix(".json")
                    output_manager.compile_dealer_cumulative(date_str, sym, force=args.force)
                elif fname.startswith("price_summary__"):
                    sym = fname.removeprefix("price_summary__").removesuffix(".json")
                    output_manager.compile_price_summary(date_str, sym, force=args.force)
                elif fname.startswith("price_performance__"):
                    sym = fname.removeprefix("price_performance__").removesuffix(".json")
                    output_manager.compile_price_performance(date_str, sym, force=args.force)
                elif fname.startswith("sector_growth__"):
                    sector = fname.removeprefix("sector_growth__").removesuffix(".json")
                    output_manager.compile_sector_growth(date_str, sector, force=args.force)
                elif fname.startswith("broker_holdings__"):
                    sym = fname.removeprefix("broker_holdings__").split("__")[0]
                    output_manager.compile_broker_holdings(date_str, sym, force=args.force)
            consolidator.consolidate_all(date_str)
            raw_data = _load_raw_data_from_files(date_str)
            top_volume_symbols, top_gainer_symbols, top_loser_symbols = _build_helper_sets(raw_data)
            market_summary_by_symbol = _build_market_summary_by_symbol(raw_data)

            accum_today = raw_data["top_accumulation"].get("today", {})
            accum_1w = raw_data["top_accumulation"].get("1_week", {})
            accum_2w = raw_data["top_accumulation"].get("2_week", {})
            dist_today = raw_data["top_distribution"].get("today", {})
            dist_1w = raw_data["top_distribution"].get("1_week", {})
            dist_2w = raw_data["top_distribution"].get("2_week", {})

            past_sessions = session_store.load_latest_sessions(config.HISTORY_SESSIONS)
            supply_events_by_symbol = {}
            upper_circuits = set()

            init_buy = scorer.score_buy_candidates(
                accum_today=accum_today, accum_1w=accum_1w, accum_2w=accum_2w,
                dist_today=dist_today, top_volume_symbols=top_volume_symbols,
                top_gainer_symbols=top_gainer_symbols, market_summary=market_summary_by_symbol,
                history={}, supply_events=supply_events_by_symbol, upper_circuits=upper_circuits,
            )
            init_sell = scorer.score_sell_candidates(
                dist_today=dist_today, dist_1w=dist_1w, dist_2w=dist_2w,
                accum_today=accum_today, top_loser_symbols=top_loser_symbols,
                market_summary=market_summary_by_symbol, history={},
                supply_events=supply_events_by_symbol,
            )
            init_buy_top, init_sell_top, _ = scorer.select_candidates(init_buy, init_sell)

            history_by_symbol = history.compute_signal_history(
                [s.symbol for s in init_buy_top], [s.symbol for s in init_sell_top], past_sessions)
            broker_flips = history.detect_broker_flips(accum_today, dist_today, past_sessions)

            logger.debug("Final scoring with history...")
            buy_scores = scorer.score_buy_candidates(
                accum_today=accum_today, accum_1w=accum_1w, accum_2w=accum_2w,
                dist_today=dist_today, top_volume_symbols=top_volume_symbols,
                top_gainer_symbols=top_gainer_symbols, market_summary=market_summary_by_symbol,
                history=history_by_symbol, supply_events=supply_events_by_symbol,
                upper_circuits=upper_circuits,
            )
            sell_scores = scorer.score_sell_candidates(
                dist_today=dist_today, dist_1w=dist_1w, dist_2w=dist_2w,
                accum_today=accum_today, top_loser_symbols=top_loser_symbols,
                market_summary=market_summary_by_symbol, history=history_by_symbol,
                supply_events=supply_events_by_symbol,
            )
            buy_candidates, sell_candidates, caution_symbols = scorer.select_candidates(buy_scores, sell_scores)

            watchlist_symbols = {s.symbol for s in buy_candidates + sell_candidates}

            # Load per-symbol data from files
            for sym in watchlist_symbols:
                fd = output_manager.load_json(date_str, f"stock_fundamentals__{sym}.json") or {}
                idata = output_manager.load_json(date_str, f"tearsheet_inertia__{sym}.json") or {}

                if fd or idata:
                    fin = {}
                    # HTML stats fields
                    for k in ("alpha_annualized", "beta_3_month", "sharpe_ratio",
                              "value_at_risk_95_percent", "volatility_50_day", "yield_1_year",
                              "all_time_high", "all_time_low"):
                        v = fd.get(k)
                        if v is not None:
                            fin[k] = v
                    # Financial fields — Inertia preferred, HTML fallback
                    for k in ("eps", "pe", "book_value", "roe", "market_cap"):
                        v = idata.get(k) or fd.get(k)
                        if v is not None:
                            fin[k] = v
                    # Inertia-only extras
                    for k in ("pb", "net_profit", "qoq_growth", "yoy_growth", "fiscal_year"):
                        v = idata.get(k)
                        if v is not None:
                            fin[k] = v
                    financials_by_symbol[sym] = fin

                    if fd.get("week_52_high") is not None:
                        ltp_v = fd.get("last_traded_price")
                        dist_pct = None
                        if ltp_v and fd["week_52_high"]:
                            try:
                                dist_pct = round((float(fd["week_52_high"]) - float(ltp_v)) / float(fd["week_52_high"]) * 100, 2)
                            except (ValueError, ZeroDivisionError, TypeError):
                                pass
                        w52_by_symbol[sym] = {"high": fd["week_52_high"], "low": fd.get("week_52_low"), "dist_high_pct": dist_pct}

                    sector = fd.get("sector") or idata.get("sector")
                    if sector:
                        sector_by_symbol[sym] = sector

                pp = output_manager.load_json(date_str, f"price_performance__{sym}.json") or {}
                if pp:
                    mt = pp.get("monthly_trend", [])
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

                fs = output_manager.load_json(date_str, f"stock_financials__{sym}.json")
                if fs:
                    financial_statements_by_symbol[sym] = fs

        # Build prompt
        today_str = date_str
        logger.debug("Building AI prompt...")
        system_prompt, user_message = prompt_builder.build_payload(
            analysis_date=today_str,
            nepse_index=raw_data.get("nepse_index"),
            nepse_change_pct=raw_data.get("nepse_change_pct"),
            buy_candidates=buy_candidates,
            sell_candidates=sell_candidates,
            caution_symbols=caution_symbols,
            accum_today=raw_data["top_accumulation"].get("today", {}),
            accum_1w=raw_data["top_accumulation"].get("1_week", {}),
            accum_2w=raw_data["top_accumulation"].get("2_week", {}),
            dist_today=raw_data["top_distribution"].get("today", {}),
            dist_1w=raw_data["top_distribution"].get("1_week", {}),
            dist_2w=raw_data["top_distribution"].get("2_week", {}),
            market_summary_by_symbol=market_summary_by_symbol,
            history_by_symbol=history_by_symbol,
            financials_by_symbol=financials_by_symbol,
            w52_by_symbol=w52_by_symbol,
            supply_events_by_symbol=supply_events_by_symbol or {},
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

        # Save pre-AI payloads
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

        # Distribution TOON archive
        distribution_toon_path = config.OUTPUT_DIR / f"distribution_payload_{today_str}.toon"
        with open(distribution_toon_path, "w", encoding="utf-8") as f:
            f.write(build_distribution_archive_toon(
                analysis_date=today_str, raw_data=raw_data, sell_candidates=sell_candidates,
                caution_symbols=caution_symbols, market_summary_by_symbol=market_summary_by_symbol,
                history_by_symbol=history_by_symbol, supply_events_by_symbol=supply_events_by_symbol or {},
            ))
        logger.debug(f"Saved distribution TOON archive: {distribution_toon_path}")

        # Broker holdings TOON archive
        bh_symbols = [s.symbol for s in buy_candidates[:config.BROKER_HOLDINGS_MAX_SYMBOLS]]
        broker_holdings_toon_path = config.OUTPUT_DIR / f"broker_holdings_payload_{today_str}.toon"
        with open(broker_holdings_toon_path, "w", encoding="utf-8") as f:
            f.write(build_broker_holdings_archive_toon(
                analysis_date=today_str, broker_holdings=raw_data.get("broker_holdings", {}),
                symbols=bh_symbols,
            ))
        logger.debug(f"Saved broker holdings TOON archive: {broker_holdings_toon_path}")

        # Dealer cumulative TOON archive
        dc_symbols = list(raw_data.get("dealer_cumulative", {}).keys())
        dealer_cumulative_toon_path = config.OUTPUT_DIR / f"dealer_cumulative_payload_{today_str}.toon"
        with open(dealer_cumulative_toon_path, "w", encoding="utf-8") as f:
            f.write(build_dealer_cumulative_archive_toon(
                analysis_date=today_str, dealer_cumulative=raw_data.get("dealer_cumulative", {}),
                symbols=dc_symbols,
            ))
        logger.debug(f"Saved dealer cumulative TOON archive: {dealer_cumulative_toon_path}")

        # Save compiled.json
        compiled = compiler.compile(date_str)
        output_manager.save_json(compiled, date_str, "compiled.json", force=True)

        # Call AI
        logger.info("Calling AI for analysis...")
        try:
            watchlist_data = await ai_client.call_ai(system_prompt, user_message)
        except Exception as e:
            logger.error(f"AI call failed: {e}")
            logger.warning("Outputting pre-filter scored list (no AI analysis).")
            watchlist_data = _fallback_watchlist(buy_candidates, sell_candidates, caution_symbols, today_str)

        output_manager.save_json(watchlist_data, date_str, "watchlist.json", force=True)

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

        logger.info("-" * 60)
        logger.success("Run complete.")
        logger.info("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())
