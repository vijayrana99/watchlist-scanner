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
    python run_analysis.py --stock NICA --compile-only         # single stock, no AI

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
import session_store
from system_prompt import SYSTEM_PROMPT
from system_prompt_single import SINGLE_STOCK_SYSTEM_PROMPT
import enricher
import html_report
import ai_client
import output
import output_manager
import compiler
import consolidator
import single_stock_compiler
import single_stock_report

from dataclasses import dataclass


@dataclass
class StockCandidate:
    symbol: str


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
    parser.add_argument(
        "--stock", default=None, nargs="+", metavar="SYMBOL",
        help="Analyze one or more stocks (comma or space separated, e.g. --stock SMHL,TAMOR or --stock SMHL TAMOR).",
    )
    parser.add_argument(
        "--compile-only", action="store_true", default=False,
        help="With --stock: compile payload only, skip AI call and report.",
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

async def _extract_fsk_from_page(page) -> str:
    """Extract the FSK token from the page's JavaScript.

    The FSK is generated dynamically by NepseAlpha and embedded in XHR calls.
    It's not stored in cookies — we intercept it from the page's internal state
    by observing what the site's own fetch calls use.
    """
    fsk = await page.evaluate("""async () => {
        // Try common JS global locations
        try { if (typeof fsk !== 'undefined') return String(fsk); } catch(e) {}
        try { if (typeof window.fsk !== 'undefined') return String(window.fsk); } catch(e) {}
        // Extract by observing a network request the page makes
        // The site's JS uses the FSK in live market polling and other XHR calls.
        // We can find it by examining what the page just loaded.
        const scripts = document.querySelectorAll('script');
        for (const s of scripts) {
            const txt = s.textContent || s.innerHTML;
            // Look for pattern like: fsk:"XXXXXXX" or fsk='XXXXXXX' or fsk=XXXXXXX
            const m = txt.match(/fsk[^a-zA-Z0-9]{0,5}['"]([a-zA-Z0-9]{6,12})['"]/);
            if (m) return m[1];
            // Also try: var fsk = '...' or const fsk = '...'
            const m2 = txt.match(/(?:var|let|const)\\s+fsk\\s*=\\s*['"]([a-zA-Z0-9]{6,12})['"]/);
            if (m2) return m2[1];
        }
        // Check inline scripts and event handlers in the full HTML
        const html = document.documentElement.innerHTML;
        const m3 = html.match(/[&?]fsk=([a-zA-Z0-9]{6,12})/);
        if (m3) return m3[1];
        return '';
    }""")
    return fsk or ""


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
                extracted_fsk = await _extract_fsk_from_page(page)
                if extracted_fsk:
                    config.FSK = extracted_fsk
                    logger.info(f"FSK token extracted from page: {extracted_fsk[:4]}***")
                else:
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
    week_52_high_low = {}
    sector_by_symbol = {}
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
            f"compiled.json saved: {len(compiled['market_data'])} keys, "
            f"{compiled['meta']['compacts_loaded']}/{compiled['meta']['compacts_expected']} compacts"
        )
        if args.symbols:
            logger.warning("--symbols has no effect on compile step.")
        sys.exit(0)

    # --- Single stock deep dive analysis ---
    if args.stock:
        symbols = []
        for s in args.stock:
            for part in s.split(","):
                part = part.strip().upper()
                if part:
                    symbols.append(part)
        from pathlib import Path as _Path
        single_dir = config.OUTPUT_DIR / "single-stock"
        single_dir.mkdir(parents=True, exist_ok=True)

        # Global context: fetch once, reuse for all symbols
        global_fetched = False
        playwright = None
        browser = None
        page = None

        try:
            for sym_idx, symbol in enumerate(symbols, 1):
                logger.info("=" * 60)
                logger.info(f"Single Stock Deep Dive [{sym_idx}/{len(symbols)}]: {symbol}")
                logger.info(f"Date: {date_str}")
                logger.info("=" * 60)

                stock_dir = single_dir / symbol
                stock_dir.mkdir(parents=True, exist_ok=True)
                compiled_path = f"{symbol}_{date_str}_compiled.json"
                cached_compiled_path = stock_dir / compiled_path

                # From-compiled: skip fetch + compile, load cached payload, send to AI
                if args.from_compiled:
                    logger.info("[1/3] Loading cached compiled payload...")
                    if cached_compiled_path.exists():
                        with open(cached_compiled_path) as f:
                            compiled = json.load(f)
                    else:
                        logger.error(f"compiled payload not found: {cached_compiled_path}")
                        logger.error("Run without --from-compiled first to generate it.")
                        continue
                    logger.info("[2/3] Calling AI...")
                    pk = compiled["market_data"]
                    user_message = json.dumps(pk, ensure_ascii=False, default=str)
                    model = config.SINGLE_STOCK_MODEL
                    try:
                        ai_response = await ai_client.call_ai(SINGLE_STOCK_SYSTEM_PROMPT, user_message, date_str=date_str, model=model)
                    except Exception as e:
                        logger.error(f"  AI call failed: {e}")
                        ai_response = {"verdict": "ERROR", "confidence": "Low", "executive_summary": f"AI call failed: {e}", "deep_dive_report": ""}
                    logger.info("[3/3] Saving reports...")
                    single_stock_report.save_single_stock_json(compiled, ai_response, date_str, symbol)
                    single_stock_report.save_single_stock_html(ai_response, compiled, date_str, symbol)
                    logger.success(f"{symbol}: {ai_response.get('verdict', 'N/A')} ({ai_response.get('confidence', 'N/A')})")
                    continue

                # Step 1: Check cache
                logger.info("[1/5] Checking cache...")
                status = single_stock_compiler.check_stock_data(date_str, symbol)
                available = sum(1 for v in status.values() if v["exists"])
                total = len(status)

                # Compile-only: skip fetch and AI, just compile from cache
                if args.compile_only:
                    logger.info(f"[2/5] Compile-only mode (skip fetch, no AI)...")
                    compiled = single_stock_compiler.compile_single_stock(date_str, symbol)
                    with open(cached_compiled_path, "w", encoding="utf-8") as f:
                        json.dump(compiled, f, ensure_ascii=False, separators=(",", ":"))
                    logger.success(f"Compile-only. Payload saved -> {cached_compiled_path}")
                    continue

                # Step 2: Fetch missing data if needed
                per_stock_keys = {"fundamentals", "inertia", "bh_today", "bh_week",
                                  "bh_month", "bh_3m", "bh_changes", "price_summary",
                                  "price_perf", "stock_financials", "fin_menu", "dividend"}
                per_stock_missing = any(not status.get(k, {}).get("exists") for k in per_stock_keys)
                missing_count = total - available

                if per_stock_missing or args.force:
                    if not global_fetched:
                        logger.info(f"[2/5] Per-stock data missing or --force. Launching browser...")
                        playwright, browser, page = await _create_authenticated_request_context()
                        fetcher.set_browser_page(page)
                        # Fetch global context once for all symbols
                        await single_stock_compiler.fetch_global_context(page, date_str, force=args.force)
                        global_fetched = True
                    else:
                        logger.info(f"[2/5] Fetching per-stock data for {symbol}...")

                    await single_stock_compiler.fetch_for_stock(page, date_str, symbol, force=args.force)
                else:
                    logger.info(f"[2/5] Data: {available}/{total} — per-stock cached, {missing_count} global files missing (skipped, not needed)")

                # Step 3: Compile payload (or load cached)
                cached_compiled = None
                if not args.force and cached_compiled_path.exists():
                    with open(cached_compiled_path) as f:
                        cached_compiled = json.load(f)

                if cached_compiled and not args.force:
                    logger.info("[3/5] Loading cached compiled payload...")
                    compiled = cached_compiled
                else:
                    logger.info("[3/5] Compiling payload...")
                    compiled = single_stock_compiler.compile_single_stock(date_str, symbol)
                    with open(cached_compiled_path, "w", encoding="utf-8") as f:
                        json.dump(compiled, f, ensure_ascii=False, separators=(",", ":"))
                    logger.info(f"  Saved -> {cached_compiled_path}")

                data_summary = compiled["meta"]["data_summary"]
                if data_summary["missing_list"]:
                    logger.warning(f"  Missing: {', '.join(data_summary['missing_list'][:8])}")
                    if len(data_summary["missing_list"]) > 8:
                        logger.warning(f"  ... and {len(data_summary['missing_list']) - 8} more")

                # Step 4: Send to AI with single stock model
                logger.info("[4/5] Calling AI...")
                pk = compiled["market_data"]
                user_message = json.dumps(pk, ensure_ascii=False, default=str)
                model = config.SINGLE_STOCK_MODEL
                logger.info(f"  Model: {model} | {len(SINGLE_STOCK_SYSTEM_PROMPT)} sys chars, {len(user_message)} user chars")

                try:
                    ai_response = await ai_client.call_ai(SINGLE_STOCK_SYSTEM_PROMPT, user_message, date_str=date_str, model=model)
                except Exception as e:
                    logger.error(f"  AI call failed: {e}")
                    ai_response = {"verdict": "ERROR", "confidence": "Low", "executive_summary": f"AI call failed: {e}", "deep_dive_report": ""}

                # Step 5: Save reports
                logger.info("[5/5] Saving reports...")
                json_path = single_stock_report.save_single_stock_json(compiled, ai_response, date_str, symbol)
                html_path = single_stock_report.save_single_stock_html(ai_response, compiled, date_str, symbol)

                verdict = ai_response.get("verdict", "N/A")
                confidence = ai_response.get("confidence", "N/A")
                executive = ai_response.get("executive_summary", "")
                logger.success(f"{symbol}: {verdict} ({confidence})")
                if executive:
                    logger.info(f"  Summary: {executive[:160]}...")
        finally:
            if browser is not None or playwright is not None:
                fetcher.set_browser_page(None)
                await fetcher.close_request_context()
                if browser is not None and browser.is_connected():
                    await browser.close()
                if playwright is not None:
                    await playwright.stop()
                logger.success("Browser closed.")

        logger.success(f"Batch complete: {len(symbols)} stock(s) analyzed.")
        sys.exit(0)

    # ══════════════════════════════════════════════════════════════════════════
    # FETCH PHASE
    # ══════════════════════════════════════════════════════════════════════════

    # ══════════════════════════════════════════════════════════════════════════
    # FETCH PHASE
    # ══════════════════════════════════════════════════════════════════════════

    if fetch_steps:
        playwright, browser, page = await _create_authenticated_request_context()
        fetcher.set_browser_page(page)

        try:
                # --- Tier 1: Global independent APIs (concurrent via browser) ---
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

            # --- Trader volume sentiment (always fetched, not a step) ---
            for tl in ("1D", "1W", "1M", "3M"):
                fname = f"trader_volume_sentiment_{tl}.json"
                if args.force or not (output_manager._date_dir(date_str) / fname).exists():
                    try:
                        data = await fetcher.fetch_trader_volume_sentiment(tl)
                        compact = output_manager.normalize_trader_volume_sentiment(data, tl)
                        if compact is not None:
                            output_manager.save_json(compact, date_str, fname, force=True)
                            logger.info(f"Trader volume sentiment {tl} -> saved ({len(compact['data'])} symbols)")
                    except Exception as e:
                        logger.warning(f"Trader volume sentiment {tl} failed: {e}")
                    await fetcher.human_delay(1.6, 3.0)
            output_manager.compile_trader_volume_sentiment(date_str, force=True)
            logger.info("Trader volume sentiment compact saved.")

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

            # Build buy candidates from top turnover (scorer bypass)
            buy_candidates = [StockCandidate(symbol=sym) for sym in holding_symbols]
            sell_candidates = []
            caution_symbols = []
            broker_flips = []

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
                logger.debug("Fetching stock fundamentals for watchlist symbols...")
                for i, sym in enumerate(fund_symbols):
                    if i > 0:
                        await fetcher.human_delay(6.0, 12.0)  # delay to avoid rate-limiting
                    try:
                        await page.goto(
                            config.BASE_API_URL + f"/sastoshare/tearsheet/{sym}",
                            wait_until="domcontentloaded", timeout=30000)
                        await login.wait_for_cloudflare(page, timeout_ms=15000)
                        await asyncio.sleep(2)
                        if not await login.verify_page_loaded(page, expected_path_fragment=f"/tearsheet/{sym}"):
                            # Navigate to safe page to clear CF state, then retry
                            await page.goto(config.BASE_API_URL, wait_until="domcontentloaded", timeout=15000)
                            await login.wait_for_cloudflare(page, timeout_ms=30000)
                            await asyncio.sleep(6)
                            await page.goto(
                                config.BASE_API_URL + f"/sastoshare/tearsheet/{sym}",
                                wait_until="domcontentloaded", timeout=30000)
                            await login.wait_for_cloudflare(page, timeout_ms=15000)
                            if not await login.verify_page_loaded(page, expected_path_fragment=f"/tearsheet/{sym}"):
                                logger.warning(f"Tearsheet page did not load for {sym} -- skipping")
                                continue
                        await fetcher.human_delay(2.0, 5.0)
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
                                week_52_high_low[sym] = {"high": w52_source["week_52_high"], "low": w52_source.get("week_52_low"), "dist_high_pct": dist_pct}
                            sector = fd.get("sector") or idata.get("sector")
                            if sector:
                                sector_by_symbol[sym] = sector
                    except Exception as e:
                        logger.warning(f"Failed to fetch fundamentals for {sym}: {e}")
                        # Abort any pending navigation to prevent cascading failures
                        try:
                            await page.evaluate("() => window.stop()")
                        except Exception:
                            pass

                # --- Per-symbol: broker holdings navigation (browser, sequential) ---
            if "broker-holdings" in per_stock_needed and holding_symbols:
                logger.debug(f"Fetching broker holdings for {len(holding_symbols)} symbol(s)...")
                try:
                    await page.goto(config.BASE_API_URL + "/sastoshare/floorsheet/broker-holding", wait_until="domcontentloaded")
                    await login.wait_for_cloudflare(page, timeout_ms=15000)
                except Exception as e:
                    logger.warning(f"Could not open broker holding page: {e}")
                broker_holdings = {}
                consecutive_all_422 = 0
                for symbol in holding_symbols:
                    try:
                        await page.goto(config.BASE_API_URL + "/sastoshare/floorsheet/broker-holding", wait_until="domcontentloaded")
                        await login.wait_for_cloudflare(page, timeout_ms=15000)
                        await fetcher.human_delay(4.0, 10.0)
                    except Exception as e:
                        logger.warning(f"Failed to navigate for {symbol}: {e}")
                        try:
                            await page.evaluate("() => window.stop()")
                        except Exception:
                            pass
                    broker_holdings[symbol] = {}
                    ranges_with_422 = 0
                    ranges_total = len(config.BROKER_HOLDING_RANGES)
                    for j, date_range in enumerate(config.BROKER_HOLDING_RANGES):
                        if j > 0:
                            await asyncio.sleep(1.0)  # gentle gap between range queries
                        if date_range == "1_year":
                            await asyncio.sleep(60)  # 1-year data is large — let server breathe
                        elif date_range == "3_month":
                            await fetcher.human_delay(3.0, 6.0)  # extra pacing for heavy ranges
                        try:
                            broker_holdings[symbol][date_range] = await fetcher.fetch_broker_holdings(symbol, date_range)
                        except RuntimeError as e:
                            if "HTTP 422" in str(e):
                                ranges_with_422 += 1
                                broker_holdings[symbol][date_range] = {"floor_sheet": [], "ltp": None}
                                logger.warning(f"Broker holdings 422 for {symbol}/{date_range} — API unprocessable, skipping this range")
                            else:
                                broker_holdings[symbol][date_range] = {"error": str(e)}
                                if "HTTP 401" in str(e) or "HTTP 403" in str(e):
                                    logger.error("Stopping after auth failure on broker holdings.")
                                    sys.exit(1)
                        except Exception as e:
                            broker_holdings[symbol][date_range] = {"error": str(e)}
                            if "HTTP 401" in str(e) or "HTTP 403" in str(e):
                                logger.error("Stopping after auth failure on broker holdings.")
                                sys.exit(1)
                    if ranges_with_422 >= ranges_total:
                        consecutive_all_422 += 1
                        if consecutive_all_422 >= 2:
                            logger.warning(f"Broker holdings API returning 422 for ALL ranges on {consecutive_all_422} consecutive symbol(s) — stopping to avoid wasting requests")
                            break
                    else:
                        consecutive_all_422 = 0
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
                    await fetcher.human_delay(2.0, 6.0)
                raw_data["broker_holding_changes"] = broker_holding_changes
                for sym, data in broker_holding_changes.items():
                    output_manager.save_json(data, date_str, f"broker_holding_changes__{sym}.json", force=args.force)
                for sym in broker_holding_changes:
                    output_manager.compile_broker_holding_changes(date_str, sym, force=args.force)



            # --- Tier 3: Concurrent per-stock APIs (price-summary, price-performance, financials) ---
            tier3_steps = per_stock_needed - {"fundamentals", "broker-holdings", "dividend-history", "promoter-lock", "broker-holding-changes"}
            tier3 = {}
            if tier3_steps and fund_symbols:
                logger.info(f"Tier-3: {len(fund_symbols)} symbols, steps={sorted(tier3_steps)}")
                tier3 = await fetcher.fetch_all_per_stock(fund_symbols, tier3_steps, sector_by_symbol)
                output_manager.save_batch(tier3, date_str, force=args.force)
                for sym in fund_symbols:
                    output_manager.compile_price_summary(date_str, sym, force=args.force)
                    output_manager.compile_price_performance(date_str, sym, force=args.force)


                # Extract stock_financials from tier3 results
                for key, val in tier3.items():
                    if key.startswith("stock_financials__"):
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

        finally:
            fetcher.set_browser_page(None)
            await fetcher.close_request_context()
            if browser is not None and browser.is_connected():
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
            pk = compiled["market_data"]
            logger.info(f"[from-compiled] NEPSE: {pk['nepse_index']} ({pk['nepse_change_pct']}%)")

        elif not fetch_steps:
            # Compile from existing intermediates — AI reads compiled.json
            consolidator.consolidate_all(date_str)
            logger.info("[steps-ai] Compile complete, proceeding to AI...")

        # Build prompt — always from compiled.json for consistent compact format
        today_str = date_str
        logger.debug("Building AI prompt from compiled.json...")

        if not args.from_compiled:
            compiled = compiler.compile(date_str)
            output_manager.save_json(compiled, date_str, "compiled.json", force=True)
            pk = compiled["market_data"]

        # Call AI — send compiled.json payload directly for full data
        logger.info("Calling AI for buy/sell ranking...")
        try:
            buy_system_prompt = SYSTEM_PROMPT
            buy_user_message = json.dumps(pk, ensure_ascii=False, default=str)
            logger.info(
                f"[ai] Sending compiled.json directly: {len(buy_system_prompt)} sys chars, "
                f"{len(buy_user_message)} user chars, ~{(len(buy_system_prompt)+len(buy_user_message))//3} tokens"
            )
            watchlist_data = await ai_client.call_ai(buy_system_prompt, buy_user_message, date_str=date_str)

        except Exception as e:
            logger.error(f"AI call failed: {e}")
            logger.warning("Outputting empty watchlist (no AI analysis).")
            watchlist_data = {"watchlist": [], "market_comment": f"AI call failed: {e}"}

        output_manager.save_json(watchlist_data, date_str, "watchlist.json", force=True)

        # Enrich: attach full compiled source data per stock for verification
        try:
            enriched_path = enricher.save_enriched(compiled, watchlist_data, date_str)
            logger.info(f"[enricher] Enriched watchlist saved → {enriched_path.name}")
            html_path = html_report.save_report_from_json(date_str)
            if html_path:
                logger.info(f"[html_report] HTML report saved → {html_path.name}")
        except Exception as e:
            logger.warning(f"[enricher] Enrichment skipped: {e}")

        output.print_watchlist(
            watchlist_data,
            nepse_index=pk["nepse_index"],
            nepse_change_pct=pk["nepse_change_pct"],
            nepse_change_pts=pk.get("nepse_change_pts"),
            date_str=date_str,
        )

        session_data = {
            "metadata": {
                "date": today_str,
                "time": datetime.now().strftime("%H:%M:%S"),
                "nepse_index": pk["nepse_index"],
                "nepse_change_pct": pk["nepse_change_pct"],
            },
            "output": watchlist_data,
        }
        session_store.save_session(session_data)

        logger.info("-" * 60)
        logger.success("Run complete.")
        logger.info("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())
