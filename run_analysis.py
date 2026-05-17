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
             home-summary  promoter-lock  sector-growth
  Per-stock: broker-holdings  dealer  fundamentals
             price-summary  price-performance  stock-financials  financials-menu
  Other    : compile  ai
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
import output_validator
import verifier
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
    # "dividend-history",  # removed — not needed for short-term analysis
    "promoter-lock",
    "sector-growth",
}

PER_STOCK_STEPS = {
    "broker-holdings",
    "broker-holding-changes",
    "fundamentals",
    "price-summary",
    "price-performance",
    "stock-financials",
    "financials-menu",
}

ALL_STEPS = GLOBAL_STEPS | PER_STOCK_STEPS | {"ai", "compile"}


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
# BROWSER / AUTH HELPERS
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
        "broker_holding_changes": {},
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
        broker_holding_changes = {}
        for key, val in tier3.items():
            if key.startswith("broker_holdings__"):
                rest = key.removeprefix("broker_holdings__")
                parts = rest.split("__", 1)
                if len(parts) == 2:
                    sym, rng = parts
                    broker_holdings.setdefault(sym, {})[rng] = val
            elif key.startswith("broker_holding_changes__"):
                sym = key.removeprefix("broker_holding_changes__")
                broker_holding_changes[sym] = val
        raw_data["broker_holdings"] = broker_holdings
        raw_data["broker_holding_changes"] = broker_holding_changes

    return raw_data


def _build_helper_sets(raw_data):
    TOP_VOLUME_N = 30
    top_volume_symbols = set()
    tv = raw_data.get("top_volume")
    if isinstance(tv, dict):
        # compact format: data is [[symbol, ...], ...]
        for row in (tv.get("data") or []):
            if isinstance(row, list) and row:
                top_volume_symbols.add(row[0])
    elif isinstance(tv, list):
        vol_sorted = sorted(
            tv,
            key=lambda x: float(x.get("turn_over_sum", 0) or 0),
            reverse=True,
        )
        for item in vol_sorted[:TOP_VOLUME_N]:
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


def _build_supply_events(div_history, promo_lock, analysis_date):
    """Populate supply_events_by_symbol from dividend and promoter lock data."""
    supply = {}
    ref_date = datetime.strptime(analysis_date, "%Y-%m-%d")

    for record in (div_history or []):
        sym = record[0] if isinstance(record, list) else record.get("symbol", "")
        calc_raw = record[7] if isinstance(record, list) else record.get("calc_date", "")
        if not sym or not calc_raw:
            continue
        try:
            ev_date = datetime.strptime(str(calc_raw)[:10], "%Y-%m-%d")
        except ValueError:
            continue
        days = (ev_date - ref_date).days
        if 0 <= days <= 30:
            s = supply.setdefault(sym, {"within_15d": False, "within_30d": False, "events": []})
            if days <= 15:
                s["within_15d"] = True
            if days <= 30:
                s["within_30d"] = True
            s["events"].append({"type": "dividend_record", "date": str(calc_raw)[:10], "days_away": days})

    for record in (promo_lock or []):
        sym = record[0] if isinstance(record, list) else record.get("symbol", "")
        expiry = record[4] if isinstance(record, list) else record.get("end_of_lock_period", "")
        if not sym or not expiry:
            continue
        try:
            ev_date = datetime.strptime(str(expiry)[:10], "%Y-%m-%d")
        except ValueError:
            continue
        days = (ev_date - ref_date).days
        if 0 <= days <= 30:
            s = supply.setdefault(sym, {"within_15d": False, "within_30d": False, "events": []})
            if days <= 15:
                s["within_15d"] = True
            if days <= 30:
                s["within_30d"] = True
            s["events"].append({"type": "promoter_lock_expiry", "date": str(expiry)[:10], "days_away": days})

    return supply


def _build_upper_circuits(gainer_loser):
    """Detect stocks at upper circuit from gainer_loser compact.
    Upper circuit = ~10% daily gain. Same-day detection only — does not
    do 3-day lookback (would require per-symbol price_summary latency).
    """
    circuits = set()
    if not isinstance(gainer_loser, dict):
        return circuits
    for row in (gainer_loser.get("gainers") or []):
        if not isinstance(row, list) or len(row) < 5:
            continue
        pct = row[4]
        try:
            if float(pct) >= 9.9:
                circuits.add(str(row[0]))
        except (ValueError, TypeError):
            pass
    return circuits


def _load_raw_data_from_files(date_str):
    """Reconstructs raw_data from per-call JSON files (for --steps ai mode)."""
    raw_data = {
        "top_accumulation": {}, "top_distribution": {},
        "broker_picks": {}, "broker_holdings": {},
        "broker_holding_changes": {},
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
    broker_holding_changes = {}
    for fname in output_manager.list_available(date_str):
        if fname.startswith("broker_holdings__"):
            stem = fname.removesuffix(".json")
            rest = stem.removeprefix("broker_holdings__")
            parts = rest.split("__", 1)
            if len(parts) == 2:
                sym, rng = parts
                broker_holdings.setdefault(sym, {})[rng] = output_manager.load_json(date_str, fname) or {}
        elif fname.startswith("broker_holding_changes__"):
            sym = fname.removesuffix(".json").removeprefix("broker_holding_changes__")
            broker_holding_changes[sym] = output_manager.load_json(date_str, fname) or {}
    raw_data["broker_holdings"] = broker_holdings
    raw_data["broker_holding_changes"] = broker_holding_changes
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
    fetch_steps = steps_to_run - {"ai", "compile"}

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
    broker_holding_changes = {}
    broker_flips = []
    holding_symbols = []
    watchlist_symbols = set()

    # --- Compile-only step (no API calls, no AI — reads existing compacts) ---
    if "compile" in steps_to_run and "ai" not in steps_to_run and not fetch_steps:
        if not args.from_compiled:
            consolidator.consolidate_all(date_str)
        compiled = compiler.compile(date_str)
        output_manager.save_json(compiled, date_str, "compiled.json", force=True)
        logger.success(
            f"compiled.json saved: {len(compiled['payload_kwargs'])} keys, "
            f"{compiled['meta']['compacts_loaded']}/{compiled['meta']['compacts_expected']} compacts"
        )
        if args.symbols:
            logger.warning("--symbols has no effect on compile step.")
        sys.exit(0)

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
            # if "dividend-history" in steps_to_run:  # removed — not needed for short-term analysis
            #     output_manager.compile_dividend_history(date_str, force=args.force)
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

        # --- Scoring REMOVED — using top turnover stocks instead ---
        # accum_today = raw_data["top_accumulation"].get("today", {})
        # accum_1w = raw_data["top_accumulation"].get("1_week", {})
        # accum_2w = raw_data["top_accumulation"].get("2_week", {})
        # dist_today = raw_data["top_distribution"].get("today", {})
        # dist_1w = raw_data["top_distribution"].get("1_week", {})
        # dist_2w = raw_data["top_distribution"].get("2_week", {})
        #
        # past_sessions = session_store.load_latest_sessions(config.HISTORY_SESSIONS)
        # supply_events_by_symbol = _build_supply_events(
        #     raw_data.get("dividend_history", []),
        #     raw_data.get("promoter_lock", []),
        #     date_str,
        # )
        # upper_circuits = set()
        # for item in (raw_data.get("top_gainers") or []):
        #     sym = None; pct = 0
        #     if isinstance(item, dict):
        #         sym = item.get("symbol", "")
        #         pct = (item.get("todayprice") or {}).get("percent_change", 0)
        #     elif isinstance(item, list) and len(item) >= 5:
        #         sym = str(item[0]) if item[0] else ""
        #         pct = item[4]
        #     try:
        #         if sym and float(pct) >= 9.9:
        #             upper_circuits.add(sym)
        #     except (ValueError, TypeError):
        #         pass
        #
        # init_buy = scorer.score_buy_candidates(
        #     accum_today=accum_today, accum_1w=accum_1w, accum_2w=accum_2w,
        #     dist_today=dist_today, top_volume_symbols=top_volume_symbols,
        #     top_gainer_symbols=top_gainer_symbols, market_summary=market_summary_by_symbol,
        #     history={}, supply_events=supply_events_by_symbol, upper_circuits=upper_circuits,
        # )
        # init_sell = scorer.score_sell_candidates(
        #     dist_today=dist_today, dist_1w=dist_1w, dist_2w=dist_2w,
        #     accum_today=accum_today, top_loser_symbols=top_loser_symbols,
        #     market_summary=market_summary_by_symbol, history={},
        #     supply_events=supply_events_by_symbol,
        # )
        # init_buy_top, init_sell_top, _ = scorer.select_candidates(init_buy, init_sell)
        #
        # history_by_symbol = history.compute_signal_history(
        #     [s.symbol for s in init_buy_top], [s.symbol for s in init_sell_top], past_sessions)
        # broker_flips = history.detect_broker_flips(accum_today, dist_today, past_sessions)
        #
        # logger.debug("Final scoring with history...")
        # buy_scores = scorer.score_buy_candidates(
        #     accum_today=accum_today, accum_1w=accum_1w, accum_2w=accum_2w,
        #     dist_today=dist_today, top_volume_symbols=top_volume_symbols,
        #     top_gainer_symbols=top_gainer_symbols, market_summary=market_summary_by_symbol,
        #     history=history_by_symbol, supply_events=supply_events_by_symbol,
        #     upper_circuits=upper_circuits,
        # )
        # sell_scores = scorer.score_sell_candidates(
        #     dist_today=dist_today, dist_1w=dist_1w, dist_2w=dist_2w,
        #     accum_today=accum_today, top_loser_symbols=top_loser_symbols,
        #     market_summary=market_summary_by_symbol, history=history_by_symbol,
        #     supply_events=supply_events_by_symbol,
        # )
        # buy_candidates, sell_candidates, caution_symbols = scorer.select_candidates(buy_scores, sell_scores)

        # Build buy candidates from top turnover (scorer bypass)
        buy_candidates = [scorer.StockScore(symbol=sym) for sym in holding_symbols]
        sell_candidates = []
        caution_symbols = []
        broker_flips = []

        # --- Populate holding_symbols from top turnover stocks ---
        # (Previously used buy_candidates by scorer score — commented out for now)
        # for score in buy_candidates:
        #     if score.symbol not in holding_symbols:
        #         holding_symbols.append(score.symbol)
        #     if len(holding_symbols) >= config.BROKER_HOLDINGS_MAX_SYMBOLS:
        #         break
        tv_raw = raw_data.get("top_volume")
        if isinstance(tv_raw, dict):
            # compact format: extract symbols from data array (col 0 = symbol)
            for row in (tv_raw.get("data") or []):
                if isinstance(row, list) and row and row[0] not in holding_symbols:
                    holding_symbols.append(row[0])
                if len(holding_symbols) >= config.BROKER_HOLDINGS_MAX_SYMBOLS:
                    break
        elif isinstance(tv_raw, list):
            # legacy dict format: sort by turnover descending
            tv_sorted = sorted(
                (item for item in tv_raw if isinstance(item, dict) and item.get("turn_over_sum")),
                key=lambda x: x["turn_over_sum"],
                reverse=True,
            )
            for item in tv_sorted:
                sym = item.get("symbol")
                if sym and sym not in holding_symbols:
                    holding_symbols.append(sym)
                if len(holding_symbols) >= config.BROKER_HOLDINGS_MAX_SYMBOLS:
                    break

        watchlist_symbols = set(holding_symbols)
        if args.symbols:
            watchlist_symbols = set(args.symbols)
        fund_symbols = args.symbols if args.symbols else list(watchlist_symbols)

        # Also populate holding_symbols from CLI if no scoring candidates available
        if args.symbols and not holding_symbols:
            holding_symbols = args.symbols[:config.BROKER_HOLDINGS_MAX_SYMBOLS]

        # --- Per-symbol: fundamentals navigation (browser, sequential) ---
        per_stock_needed = steps_to_run & PER_STOCK_STEPS
        if "fundamentals" in per_stock_needed and fund_symbols:
            SYMBOLS_PER_CONTEXT = 10
            logger.debug("Fetching stock fundamentals for watchlist symbols...")
            for batch_start in range(0, len(fund_symbols), SYMBOLS_PER_CONTEXT):
                batch = fund_symbols[batch_start:batch_start + SYMBOLS_PER_CONTEXT]
                # Fresh context per batch — isolates EPIPE to 10 symbols max
                try:
                    ctx = await browser.new_context(**config.CONTEXT_OPTIONS)
                except Exception as e:
                    logger.warning(f"Failed to create fresh context for batch {batch_start}: {e} — skipping batch")
                    continue
                try:
                    batch_page = await ctx.new_page()
                    await login.apply_stealth(batch_page)
                    batch_page.set_default_timeout(60000)
                    batch_page.set_default_navigation_timeout(60000)
                    fetcher.set_browser_page(batch_page)
                except Exception as e:
                    logger.warning(f"Failed to create page for batch {batch_start}: {e}")
                    await ctx.close()
                    continue

                for i, sym in enumerate(batch):
                    if i > 0:
                        await fetcher.human_delay(1.0, 3.0)
                    try:
                        await batch_page.goto(
                            config.BASE_API_URL + f"/sastoshare/tearsheet/{sym}",
                            wait_until="domcontentloaded", timeout=30000)
                        await login.wait_for_cloudflare(batch_page, timeout_ms=15000)
                        await asyncio.sleep(1)
                        if not await login.verify_page_loaded(batch_page, expected_path_fragment=f"/tearsheet/{sym}"):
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
                            for k in ("alpha_annualized", "beta_3_month", "sharpe_ratio",
                                      "value_at_risk_95_percent", "volatility_50_day", "yield_1_year",
                                      "all_time_high", "all_time_low"):
                                v = fd.get(k)
                                if v is not None:
                                    fin[k] = v
                            for k in ("eps", "pe", "book_value", "roe", "market_cap"):
                                v = idata.get(k) or fd.get(k)
                                if v is not None:
                                    fin[k] = v
                            for k in ("pb", "net_profit", "qoq_growth", "yoy_growth", "fiscal_year"):
                                v = idata.get(k)
                                if v is not None:
                                    fin[k] = v
                            financials_by_symbol[sym] = fin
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
                            sector = fd.get("sector") or idata.get("sector")
                            if sector:
                                sector_by_symbol[sym] = sector
                    except Exception as e:
                        logger.warning(f"Failed to fetch fundamentals for {sym}: {e}")
                        # Abort any pending navigation to prevent cascading failures
                        try:
                            await batch_page.evaluate("() => window.stop()")
                        except Exception:
                            pass

                # Close batch context — prevents EPIPE propagation across batches
                await ctx.close()

            # Restore main page reference for subsequent browser sections
            fetcher.set_browser_page(page)

            # --- Per-symbol: broker holdings navigation (browser, sequential) ---
        if "broker-holdings" in per_stock_needed and holding_symbols:
            logger.debug(f"Fetching broker holdings for {len(holding_symbols)} symbol(s)...")
            try:
                await page.goto(config.BASE_API_URL + "/sastoshare/floorsheet/broker-holding", wait_until="domcontentloaded")
                await login.wait_for_cloudflare(page, timeout_ms=15000)
            except Exception as e:
                logger.warning(f"Could not open broker holding page: {e}")
            broker_holdings = {}
            for symbol in holding_symbols:
                try:
                    await page.goto(config.BASE_API_URL + "/sastoshare/floorsheet/broker-holding", wait_until="domcontentloaded")
                    await login.wait_for_cloudflare(page, timeout_ms=15000)
                    await fetcher.human_delay(2.0, 5.0)
                except Exception as e:
                    logger.warning(f"Failed to navigate for {symbol}: {e}")
                    try:
                        await page.evaluate("() => window.stop()")
                    except Exception:
                        pass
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

        # --- Dividend history (REMOVED — not needed for short-term analysis) ---
        # if "dividend-history" in per_stock_needed:
        #     logger.debug(f"Fetching dividend history for {len(watchlist_symbols)} symbol(s)...")
        #     try:
        #         await page.goto(config.BASE_API_URL + "/sastoshare/dividend-book/book-trend", wait_until="domcontentloaded")
        #         await login.wait_for_cloudflare(page, timeout_ms=15000)
        #         await fetcher.human_delay(1.5, 3.0)
        #         all_div = await fetcher.fetch_dividend_history()
        #         raw_data["dividend_history"] = [item for item in all_div if item.get("symbol") in watchlist_symbols]
        #         output_manager.save_json(raw_data["dividend_history"], date_str, "dividend_history.json", force=args.force)
        #     except Exception as e:
        #         logger.error(f"Failed to fetch dividend history: {e}")

        # --- Promoter lock ---
        if "promoter-lock" in per_stock_needed:
            logger.debug("Fetching promoter lock-in information...")
            try:
                await page.goto(config.BASE_API_URL + "/sastoshare/promoter-lock", wait_until="domcontentloaded")
                await login.wait_for_cloudflare(page, timeout_ms=15000)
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
        if "broker-holding-changes" in per_stock_needed and fund_symbols:
            logger.debug(f"Fetching broker holding changes for {len(fund_symbols)} symbol(s)...")
            try:
                await page.goto(config.BASE_API_URL + "/sastoshare/dealers/cumulative", wait_until="domcontentloaded")
                await login.wait_for_cloudflare(page, timeout_ms=15000)
            except Exception as e:
                logger.warning(f"Could not open broker holding changes page: {e}")
            for sym in fund_symbols:
                try:
                    broker_holding_changes[sym] = await fetcher.fetch_broker_holding_changes(sym)
                except Exception as e:
                    logger.warning(f"Broker holding changes for {sym} failed: {e}")
                    broker_holding_changes[sym] = {}
                    if "HTTP 401" in str(e) or "HTTP 403" in str(e):
                        logger.error("Stopping after auth failure on broker holding changes.")
                        sys.exit(1)
                await fetcher.human_delay(1.0, 3.0)
            raw_data["broker_holding_changes"] = broker_holding_changes
            for sym, data in broker_holding_changes.items():
                output_manager.save_json(data, date_str, f"broker_holding_changes__{sym}.json", force=args.force)
            for sym in broker_holding_changes:
                output_manager.compile_broker_holding_changes(date_str, sym, force=args.force)



        # --- Tier 3: Concurrent per-stock APIs (price-summary, price-performance, financials) ---
        tier3_steps = per_stock_needed - {"fundamentals", "broker-holdings", "dividend-history", "promoter-lock", "broker-holding-changes"}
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
                    output_manager.compile_stock_financials(date_str, sym, force=args.force)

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
            accum_today = pk["accumulation_today"]
            accum_1w = pk["accumulation_1_week"]
            accum_2w = pk["accumulation_2_week"]
            dist_today = pk["distribution_today"]
            dist_1w = pk["distribution_1_week"]
            dist_2w = pk["distribution_2_week"]
            top_gainers = pk.get("top_gainers") or []
            top_losers = pk.get("top_losers") or []
            top_volume = pk["top_volume"]
            home_summary = pk["home_summary"]
            dividend_history = pk["dividend_history"]
            promoter_lock = pk["promoter_lock"]
            broker_holdings = pk["broker_holdings"]
            broker_holding_changes = pk["broker_holding_changes"]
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
                "broker_holding_changes": broker_holding_changes, "market_summary": None,
            }

            logger.info(f"[from-compiled] NEPSE: {nepse_index_val} ({nepse_change_pct_val}%)")
            market_summary_by_symbol = {}
            history_by_symbol = {}
            supply_events_by_symbol = _build_supply_events(
                dividend_history,  # may be compact or dict — helper handles both
                promoter_lock,     # may be compact or dict — helper handles both
                date_str,
            )

            # Convert compact dividend_history [symbol, fy, bonus, cash, total, ...] → dicts
            _div_schema = ["symbol", "fiscal_year", "bonus", "cash", "total",
                           "payout_ratio", "yoy_growth", "calc_date"]
            dividend_history = [
                {_div_schema[i]: v for i, v in enumerate(row) if i < len(_div_schema)}
                for row in (dividend_history if isinstance(dividend_history, list) else [])
                if isinstance(row, list) and row
            ]
            raw_data["dividend_history"] = dividend_history

            # Convert compact [symbol, qty, percent] arrays → dicts scorer expects
            def _compact_to_dict(data: dict) -> dict:
                result = {}
                for broker_id, entries in data.items():
                    if broker_id == "schema":
                        continue
                    if not isinstance(entries, list):
                        continue
                    result[broker_id] = []
                    for entry in entries:
                        if not isinstance(entry, list) or len(entry) < 3:
                            continue
                        result[broker_id].append({
                            "broker": entry[0],
                            "qty": entry[1],
                            "percent": entry[2],
                        })
                return result

            accum_today = _compact_to_dict(accum_today)
            accum_1w = _compact_to_dict(accum_1w)
            accum_2w = _compact_to_dict(accum_2w)
            dist_today = _compact_to_dict(dist_today)
            dist_1w = _compact_to_dict(dist_1w)
            dist_2w = _compact_to_dict(dist_2w)

            raw_data["top_accumulation"] = {"today": accum_today, "1_week": accum_1w, "2_week": accum_2w}
            raw_data["top_distribution"] = {"today": dist_today, "1_week": dist_1w, "2_week": dist_2w}

            # Build helper sets for scoring
            # top_volume may be compact {schema, _note, data} or legacy [{symbol, ltp, ...}]
            if isinstance(top_volume, dict):
                # compact format: data is [[symbol, ltp, pct_chg, turnover], ...]
                tv_data = top_volume.get("data", [])
                top_volume_symbols = {row[0] for row in tv_data if isinstance(row, list) and row}
            elif isinstance(top_volume, list):
                top_volume_symbols = {item["symbol"] for item in top_volume if isinstance(item, dict) and item.get("symbol")}
            else:
                top_volume_symbols = set()
            top_gainer_symbols = {item[0] for item in top_gainers if isinstance(item, list) and item}
            top_loser_symbols = {item[0] for item in top_losers if isinstance(item, list) and item}
            upper_circuits = set()
            for item in (top_gainers or []):
                if isinstance(item, list) and len(item) >= 5:
                    try:
                        if float(item[4] or 0) >= 9.9:
                            upper_circuits.add(str(item[0]))
                    except (ValueError, TypeError):
                        pass

            # --- Scoring REMOVED — using top turnover stocks instead ---
            # past_sessions = session_store.load_latest_sessions(config.HISTORY_SESSIONS)
            # init_buy = scorer.score_buy_candidates(
            #     accum_today=accum_today, accum_1w=accum_1w, accum_2w=accum_2w,
            #     dist_today=dist_today, top_volume_symbols=top_volume_symbols,
            #     top_gainer_symbols=top_gainer_symbols, market_summary=market_summary_by_symbol,
            #     history={}, supply_events=supply_events_by_symbol, upper_circuits=upper_circuits,
            # )
            # init_sell = scorer.score_sell_candidates(
            #     dist_today=dist_today, dist_1w=dist_1w, dist_2w=dist_2w,
            #     accum_today=accum_today, top_loser_symbols=top_loser_symbols,
            #     market_summary=market_summary_by_symbol, history={},
            #     supply_events=supply_events_by_symbol,
            # )
            # init_buy_top, init_sell_top, _ = scorer.select_candidates(init_buy, init_sell)
            #
            # history_by_symbol = history.compute_signal_history(
            #     [s.symbol for s in init_buy_top], [s.symbol for s in init_sell_top], past_sessions)
            # broker_flips = history.detect_broker_flips(accum_today, dist_today, past_sessions)
            #
            # buy_scores = scorer.score_buy_candidates(
            #     accum_today=accum_today, accum_1w=accum_1w, accum_2w=accum_2w,
            #     dist_today=dist_today, top_volume_symbols=top_volume_symbols,
            #     top_gainer_symbols=top_gainer_symbols, market_summary=market_summary_by_symbol,
            #     history=history_by_symbol, supply_events=supply_events_by_symbol,
            #     upper_circuits=upper_circuits,
            # )
            # sell_scores = scorer.score_sell_candidates(
            #     dist_today=dist_today, dist_1w=dist_1w, dist_2w=dist_2w,
            #     accum_today=accum_today, top_loser_symbols=top_loser_symbols,
            #     market_summary=market_summary_by_symbol, history=history_by_symbol,
            #     supply_events=supply_events_by_symbol,
            # )
            # buy_candidates, sell_candidates, caution_symbols = scorer.select_candidates(buy_scores, sell_scores)

            # Build buy candidates from top turnover (scorer bypass)
            buy_candidates = [scorer.StockScore(symbol=sym) for sym in top_volume_symbols]
            sell_candidates = []
            caution_symbols = []
            broker_flips = []

            logger.info(f"[from-compiled] Caution symbols ({len(caution_symbols)}): {sorted(caution_symbols)}")
            if caution_symbols:
                logger.warning(
                    "[from-compiled] Caution list may differ from full pipeline run "
                    "due to compact-to-dict conversion differences (Gap #10). "
                    "If stocks like BARUN/NICA/ULHC appear as buy candidates here "
                    "but were flagged as caution on --force, the root cause is "
                    "array-to-dict conversion in _load_compiled_accum_dist() "
                    "losing broker-symbol associations. Compare against --force output "
                    "before trusting --from-compiled caution lists."
                )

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
                if fname.startswith("broker_holding_changes__"):
                    sym = fname.removeprefix("broker_holding_changes__").removesuffix(".json")
                    output_manager.compile_broker_holding_changes(date_str, sym, force=args.force)
                elif fname.startswith("price_summary__"):
                    sym = fname.removeprefix("price_summary__").removesuffix(".json")
                    output_manager.compile_price_summary(date_str, sym, force=args.force)
                elif fname.startswith("price_performance__"):
                    sym = fname.removeprefix("price_performance__").removesuffix(".json")
                    output_manager.compile_price_performance(date_str, sym, force=args.force)
                elif fname.startswith("stock_financials__"):
                    sym = fname.removeprefix("stock_financials__").removesuffix(".json")
                    output_manager.compile_stock_financials(date_str, sym, force=args.force)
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

            # --- Scoring REMOVED — using top turnover stocks instead ---
            # past_sessions = session_store.load_latest_sessions(config.HISTORY_SESSIONS)
            # supply_events_by_symbol = _build_supply_events(
            #     raw_data.get("dividend_history", []),
            #     raw_data.get("promoter_lock", []),
            #     date_str,
            # )
            # upper_circuits = set()
            # for item in (raw_data.get("top_gainers") or []):
            #     sym = None; pct = 0
            #     if isinstance(item, dict):
            #         sym = item.get("symbol", "")
            #         pct = (item.get("todayprice") or {}).get("percent_change", 0)
            #     elif isinstance(item, list) and len(item) >= 5:
            #         sym = str(item[0]) if item[0] else ""
            #         pct = item[4]
            #     try:
            #         if sym and float(pct) >= 9.9:
            #             upper_circuits.add(sym)
            #     except (ValueError, TypeError):
            #         pass
            #
            # init_buy = scorer.score_buy_candidates(
            #     accum_today=accum_today, accum_1w=accum_1w, accum_2w=accum_2w,
            #     dist_today=dist_today, top_volume_symbols=top_volume_symbols,
            #     top_gainer_symbols=top_gainer_symbols, market_summary=market_summary_by_symbol,
            #     history={}, supply_events=supply_events_by_symbol, upper_circuits=upper_circuits,
            # )
            # init_sell = scorer.score_sell_candidates(
            #     dist_today=dist_today, dist_1w=dist_1w, dist_2w=dist_2w,
            #     accum_today=accum_today, top_loser_symbols=top_loser_symbols,
            #     market_summary=market_summary_by_symbol, history={},
            #     supply_events=supply_events_by_symbol,
            # )
            # init_buy_top, init_sell_top, _ = scorer.select_candidates(init_buy, init_sell)
            #
            # history_by_symbol = history.compute_signal_history(
            #     [s.symbol for s in init_buy_top], [s.symbol for s in init_sell_top], past_sessions)
            # broker_flips = history.detect_broker_flips(accum_today, dist_today, past_sessions)
            #
            # logger.debug("Final scoring with history...")
            # buy_scores = scorer.score_buy_candidates(
            #     accum_today=accum_today, accum_1w=accum_1w, accum_2w=accum_2w,
            #     dist_today=dist_today, top_volume_symbols=top_volume_symbols,
            #     top_gainer_symbols=top_gainer_symbols, market_summary=market_summary_by_symbol,
            #     history=history_by_symbol, supply_events=supply_events_by_symbol,
            #     upper_circuits=upper_circuits,
            # )
            # sell_scores = scorer.score_sell_candidates(
            #     dist_today=dist_today, dist_1w=dist_1w, dist_2w=dist_2w,
            #     accum_today=accum_today, top_loser_symbols=top_loser_symbols,
            #     market_summary=market_summary_by_symbol, history=history_by_symbol,
            #     supply_events=supply_events_by_symbol,
            # )
            # buy_candidates, sell_candidates, caution_symbols = scorer.select_candidates(buy_scores, sell_scores)

            # Build buy candidates from top turnover (scorer bypass)
            buy_candidates = [scorer.StockScore(symbol=sym) for sym in top_volume_symbols]
            sell_candidates = []
            caution_symbols = []
            broker_flips = []

            watchlist_symbols = set(top_volume_symbols)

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
        logger.debug("Building AI prompts...")

        # Save compiled.json
        compiled = compiler.compile(date_str)
        output_manager.save_json(compiled, date_str, "compiled.json", force=True)

        # Call AI — split into Call A (sell+caution) and Call B (buy watchlist)
        logger.info("Calling AI for analysis (split sell/caution + buy)...")
        try:
            # --- Call A: Sell + Caution (small payload, runs first) ---
            sell_system_prompt, sell_user_message = prompt_builder.build_sell_caution_payload(
                analysis_date=today_str,
                sell_candidates=sell_candidates,
                caution_symbols=caution_symbols,
                dividend_history=raw_data.get("dividend_history"),
            )
            sell_data = await ai_client.call_ai(sell_system_prompt, sell_user_message)

            # --- Call B: Buy Watchlist (full payload, current prompt) ---
            buy_system_prompt, buy_user_message = prompt_builder.build_payload(
                analysis_date=today_str,
                nepse_index=raw_data.get("nepse_index"),
                nepse_change_pct=raw_data.get("nepse_change_pct"),
                buy_candidates=buy_candidates[:30],  # top 30 for Call B only (token budget, was 40)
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
                broker_holding_changes=raw_data.get("broker_holding_changes"),
                price_performance=price_performance_by_symbol,
                financial_statements=financial_statements_by_symbol,
                broker_flips=broker_flips,
            )
            watchlist_data = await ai_client.call_ai(buy_system_prompt, buy_user_message)

            # --- Merge Call A + Call B ---
            watchlist_data["sell_list"] = sell_data.get("sell_list", [])
            watchlist_data["excluded_caution_stocks"] = sell_data.get("excluded_caution_stocks", [])
            if not watchlist_data.get("market_comment"):
                watchlist_data["market_comment"] = sell_data.get("market_comment", "")

            # Stage 3: Verification — challenge buy picks with bearish signals
            if watchlist_data.get("watchlist"):
                verification = await verifier.verify(
                    proposed_watchlist=watchlist_data["watchlist"],
                    sell_candidates=[
                        {"symbol": s.symbol, "score": s.score,
                         "sell_score": s.score, "dist_today": s.in_dist_today,
                         "dist_1w": s.in_dist_1w, "dist_2w": s.in_dist_2w,
                         "seller_count_today": s.broker_count_selling}
                        for s in sell_candidates
                    ],
                    broker_holding_changes=raw_data.get("broker_holding_changes", {}),
                    broker_flips=broker_flips,
                    promoter_lock=raw_data.get("promoter_lock", []),
                    analysis_date=date_str,
                )

                # Apply verification results
                removed_symbols = {r if isinstance(r, str) else r.get("symbol", "")
                                   for r in verification.get("removed", [])}
                downgraded = {d if isinstance(d, str) else d.get("symbol", ""): d
                             for d in verification.get("downgraded", [])}

                watchlist_data["watchlist"] = [
                    s for s in watchlist_data["watchlist"]
                    if s.get("symbol") not in removed_symbols
                ]
                for s in watchlist_data["watchlist"]:
                    sym = s.get("symbol")
                    if sym in downgraded and isinstance(downgraded[sym], dict):
                        s["confidence"] = downgraded[sym].get("new_confidence", "Low")
                        s.setdefault("risk_flags", []).append("verifier_downgraded")

                for r in verification.get("removed", []):
                    if isinstance(r, dict):
                        watchlist_data.setdefault("sell_list", []).append({
                            "symbol": r.get("symbol", "?"),
                            "rank": 0, "trend": "Distributing", "confidence": "High",
                            "risk_flags": ["verifier_removed"],
                            "reason": r.get("reason", "Removed by Stage 3 verifier"),
                            "scoring": {"sell_score": 0, "score_breakdown": {}, "seller_count_today": 0,
                                       "dist_today": True, "dist_1w": True, "dist_2w": False},
                            "price": {"ltp": None, "percent_change": None},
                            "dividend_history": [],
                        })

            # Post-parse validation
            watchlist_data = output_validator.validate(
                watchlist_data,
                {
                    "sell_candidates": [
                        {"symbol": s.symbol, "score": s.score, "dist_today": s.in_dist_today,
                         "dist_1w": s.in_dist_1w, "dist_2w": s.in_dist_2w,
                         "seller_count_today": s.broker_count_selling}
                        for s in sell_candidates
                    ],
                    "broker_holdings": raw_data.get("broker_holdings", {}),
                    "broker_holding_changes": raw_data.get("broker_holding_changes", {}),
                },
                caution_symbols,
            )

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
