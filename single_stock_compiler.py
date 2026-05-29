"""
single_stock_compiler.py — Builds a complete analysis payload for a single stock.

Checks cache first, reports missing data, and assembles ALL available
information for the target symbol into one compiled JSON file.

Usage:
    from single_stock_compiler import compile_single_stock
    payload = compile_single_stock("2026-05-27", "AKJCL")
"""

from __future__ import annotations

from typing import Any
from datetime import datetime, timezone
from pathlib import Path

import config
import logger
import output_manager

# Data files to check for per-symbol (raw files)
_PER_STOCK_FILES = [
    ("stock_fundamentals__{SYM}.json", "fundamentals"),
    ("tearsheet_inertia__{SYM}.json", "inertia"),
    ("broker_holdings__{SYM}__today.json", "bh_today"),
    ("broker_holdings__{SYM}__week.json", "bh_week"),
    ("broker_holdings__{SYM}__month.json", "bh_month"),
    ("broker_holdings__{SYM}__3_month.json", "bh_3m"),
    ("broker_holdings__{SYM}__1_year.json", "bh_1y"),
    ("broker_holding_changes__{SYM}.json", "bh_changes"),
    ("price_summary__{SYM}.json", "price_summary"),
    ("price_performance__{SYM}.json", "price_perf"),
    ("stock_financials__{SYM}.json", "stock_financials"),
    ("financials_menu__{SYM}.json", "fin_menu"),
]

# Compact files per-symbol
_PER_STOCK_COMPACTS = [
    ("broker_holdings_{SYM}_compact.json", "bh_compact"),
    ("broker_holding_changes_{SYM}_compact.json", "bhc_compact"),
    ("price_summary_{SYM}_compact.json", "ps_compact"),
    ("price_performance_{SYM}_compact.json", "pp_compact"),
    ("stock_financials_{SYM}_compact.json", "sf_compact"),
]

# Global files needed for market context
_GLOBAL_FILES = [
    ("nepse_index__NEPSE.json", "nepse_index"),
    ("home_summary.json", "home_summary"),
    ("looser_gainer__gainer.json", "gainers"),
    ("looser_gainer__looser.json", "losers"),
    ("top_accumulation__today.json", "accum_today"),
    ("top_accumulation__1_week.json", "accum_1w"),
    ("top_accumulation__2_week.json", "accum_2w"),
    ("top_distribution__today.json", "dist_today"),
    ("top_distribution__1_week.json", "dist_1w"),
    ("top_distribution__2_week.json", "dist_2w"),
    ("promoter_lock.json", "promoter_lock"),
]

# Global compact files
_GLOBAL_COMPACTS = [
    ("nepse_index_compact.json", "nepse_compact"),
    ("home_summary_compact.json", "hs_compact"),
    ("gainer_loser_compact.json", "gl_compact"),
    ("top_accumulation_compact.json", "ta_compact"),
    ("top_distribution_compact.json", "td_compact"),
    ("promoter_lock_compact.json", "pl_compact"),
    ("broker_picks_compact.json", "bp_compact"),
    ("sector_growth_compact.json", "sg_compact"),
]

# Broker picks raw files (need to scan all brokers)
_BROKER_PICKS_RANGES = ["today", "week", "month", "3_month", "1_year"]


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def check_stock_data(date_str: str, symbol: str) -> dict:
    """Check what data exists for a symbol. Returns {type: {exists, size, path}}."""
    results = {}
    date_dir = output_manager._date_dir(date_str)

    for pattern, name in _PER_STOCK_FILES:
        fname = pattern.format(SYM=symbol)
        path = date_dir / fname
        if path.exists():
            results[name] = {"exists": True, "size": path.stat().st_size, "path": str(path)}
        else:
            results[name] = {"exists": False, "size": 0, "path": str(path)}

    for pattern, name in _PER_STOCK_COMPACTS:
        fname = pattern.format(SYM=symbol)
        path = date_dir / fname
        if path.exists():
            results[name] = {"exists": True, "size": path.stat().st_size, "path": str(path)}
        else:
            results[name] = {"exists": False, "size": 0, "path": str(path)}

    for fname, name in _GLOBAL_FILES + _GLOBAL_COMPACTS:
        path = date_dir / fname
        if path.exists():
            results[name] = {"exists": True, "size": path.stat().st_size, "path": str(path)}
        else:
            results[name] = {"exists": False, "size": 0, "path": str(path)}

    return results


def _load_raw(date_str: str, filename: str) -> Any | None:
    return output_manager.load_json(date_str, filename)


def _load_fundamentals(date_str: str, symbol: str) -> dict:
    """Merge stock_fundamentals + tearsheet_inertia for a symbol."""
    fd = _load_raw(date_str, f"stock_fundamentals__{symbol}.json") or {}
    idata = _load_raw(date_str, f"tearsheet_inertia__{symbol}.json") or {}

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
    for k in ("pb", "net_profit", "qoq_growth", "yoy_growth", "fiscal_year",
              "sector", "listed_date", "promoter_holding", "public_holding", "ltp"):
        v = idata.get(k)
        if v is not None:
            fin[k] = v

    # 52-week high/low
    if fd.get("week_52_high") is not None or fd.get("week_52_low") is not None:
        ltp = fd.get("last_traded_price") or idata.get("ltp")
        dist_pct = None
        if ltp and fd.get("week_52_high"):
            try:
                dist_pct = round(
                    (float(fd["week_52_high"]) - float(ltp))
                    / float(fd["week_52_high"]) * 100, 2
                )
            except (ValueError, ZeroDivisionError, TypeError):
                pass
        fin["week_52_high"] = fd.get("week_52_high")
        fin["week_52_low"] = fd.get("week_52_low")
        fin["dist_from_52w_high_pct"] = dist_pct

    return fin


def _expand_broker_schema(bh: dict) -> dict:
    """Rename shortcut schema fields to full names."""
    if not isinstance(bh, dict):
        return bh
    schema = bh.get("schema", [])
    mapping = {
        "buy_qty": "buy_quantity",
        "buy_avg": "buy_average_price",
        "sell_qty": "sell_quantity",
        "sell_avg": "sell_average_price",
        "hold_qty": "hold_quantity",
        "hold_avg": "hold_average_price",
        "gain_pct": "gain_percent",
    }
    bh["schema"] = [mapping.get(s, s) for s in schema]
    return bh


def _load_broker_holdings(date_str: str, symbol: str, skip_1y_if_large: bool = True) -> dict:
    """Load broker holdings from compact file, or build from raw if compact missing."""
    # Try compact first
    compact = _load_raw(date_str, f"broker_holdings_{symbol}_compact.json")
    if compact and isinstance(compact, dict):
        return _expand_broker_schema(compact)

    # Build from raw files
    ranges = {}
    range_names = ["today", "week", "month", "3_month", "1_year"]
    for rng in range_names:
        raw = _load_raw(date_str, f"broker_holdings__{symbol}__{rng}.json")
        if raw and isinstance(raw, dict):
            fs = raw.get("floor_sheet", [])
            if skip_1y_if_large and rng == "1_year" and len(fs) > 5000:
                logger.info(f"[single_stock] Skipping 1_year raw data for {symbol} ({len(fs):,} trades, too large)")
                ranges[rng] = {"ltp": raw.get("ltp"), "brokers": [], "_note": f"Skipped: {len(fs):,} trades exceeds 5000 limit"}
                continue
            brokers = _aggregate_floor_sheet(fs, raw.get("ltp"))
            ranges[rng] = {"ltp": raw.get("ltp"), "brokers": brokers}

    if not ranges:
        return {}

    schema = ["broker", "buy_quantity", "buy_average_price", "sell_quantity", "sell_average_price", "hold_quantity", "hold_average_price", "gain_percent"]
    return {"schema": schema, "ranges": ranges}


def _aggregate_floor_sheet(floor_sheet: list, ltp) -> list:
    """Aggregate floor sheet trades into per-broker summary."""
    from collections import defaultdict
    agg = defaultdict(lambda: {"buy_qty": 0, "buy_val": 0, "sell_qty": 0, "sell_val": 0})

    for t in floor_sheet:
        b = t.get("b")
        s = t.get("s")
        q = int(t.get("q", 0))
        a = float(t.get("a", 0))
        if b:
            agg[b]["buy_qty"] += q
            agg[b]["buy_val"] += a
        if s:
            agg[s]["sell_qty"] += q
            agg[s]["sell_val"] += a

    rows = []
    for bid, d in agg.items():
        bq = d["buy_qty"]
        sq = d["sell_qty"]
        hq = bq - sq
        ba = round(d["buy_val"] / bq, 2) if bq > 0 else None
        sa = round(d["sell_val"] / sq, 2) if sq > 0 else None
        ha = round((d["buy_val"] - d["sell_val"]) / hq, 2) if hq != 0 else None
        gp = round((ltp - ha) / ha * 100, 2) if ha and ha != 0 and ltp else None
        rows.append([int(bid), bq, ba, sq, sa, hq, ha, gp])

    rows.sort(key=lambda x: x[5], reverse=True)
    return rows


def _load_broker_holding_changes(date_str: str, symbol: str) -> dict:
    """Load broker holding changes from compact or raw."""
    compact = _load_raw(date_str, f"broker_holding_changes_{symbol}_compact.json")
    if compact and isinstance(compact, dict):
        return compact

    raw = _load_raw(date_str, f"broker_holding_changes__{symbol}.json")
    if raw and isinstance(raw, dict):
        sym_data = raw.get(symbol, raw)
        if isinstance(sym_data, dict):
            result = {}
            for period in ("one_day", "one_week", "one_month", "six_month"):
                if period in sym_data:
                    asc_key = f"{period}_asc"
                    buys = [[e.get("broker"), e.get("value")] for e in sym_data[period][:10]
                            if isinstance(e, dict)]
                    sells = [[e.get("broker"), e.get("value")] for e in sym_data.get(asc_key, [])[:10]
                             if isinstance(e, dict)]
                    result[period] = {"buy": buys, "sell": sells}
            return result
    return {}


def _load_price_summary(date_str: str, symbol: str) -> list:
    """Load price summary (last 30 days)."""
    compact = _load_raw(date_str, f"price_summary_{symbol}_compact.json")
    if compact and isinstance(compact, dict):
        return compact.get("data", compact.get("price_history", []))

    raw = _load_raw(date_str, f"price_summary__{symbol}.json")
    if raw and isinstance(raw, list):
        return raw[-30:]
    return []


def _load_price_performance(date_str: str, symbol: str) -> dict:
    """Load price performance returns."""
    compact = _load_raw(date_str, f"price_performance_{symbol}_compact.json")
    if compact and isinstance(compact, dict):
        schema = compact.get("schema", [])
        data = compact.get("data", [])
        if schema and data:
            return {schema[i]: data[i] for i in range(min(len(schema), len(data)))}
        return compact

    raw = _load_raw(date_str, f"price_performance__{symbol}.json")
    if raw and isinstance(raw, dict):
        return raw
    return {}


def _load_stock_financials(date_str: str, symbol: str) -> dict:
    """Load financial statements, keeping latest 3 fiscal years (single stock only)."""
    raw = _load_raw(date_str, f"stock_financials__{symbol}.json")
    if not raw or not isinstance(raw, list):
        # Fall back to compact if raw missing
        compact = _load_raw(date_str, f"stock_financials_{symbol}_compact.json")
        if compact and isinstance(compact, dict):
            return compact
        return {}

    schema = ["fiscal_year_value", "fiscal_year", "sector", "particular", "value"]
    by_year: dict[str, list] = {}
    for row in raw:
        fyv = str(row.get("fiscal_year_value", ""))
        if fyv and fyv != "72073":
            by_year.setdefault(fyv, []).append([
                fyv,
                row.get("fiscal_year"),
                row.get("sector"),
                row.get("particular"),
                row.get("value"),
            ])

    recent_3 = sorted(by_year.keys(), reverse=True)[:3]
    rows = []
    for fy in recent_3:
        rows.extend(by_year[fy])

    return {"schema": schema, "data": rows, "fiscal_years_included": recent_3}


def _load_financials_menu(date_str: str, symbol: str) -> list | None:
    """Load available fiscal years."""
    return _load_raw(date_str, f"financials_menu__{symbol}.json")


def _extract_symbol_from_accumulation(accum_data: dict, symbol: str) -> dict:
    """Find which brokers are accumulating this symbol."""
    result = {}
    for period, brokers in accum_data.items():
        if not isinstance(brokers, dict):
            continue
        period_matches = {}
        for broker_id, stocks in brokers.items():
            if isinstance(stocks, list):
                for s in stocks:
                    if isinstance(s, list) and len(s) >= 3 and s[0] == symbol:
                        period_matches[broker_id] = {"qty": s[1], "pct_of_broker": s[2]}
                    elif isinstance(s, dict) and s.get("symbol") == symbol:
                        period_matches[broker_id] = {"qty": s.get("qty"), "pct_of_broker": s.get("percent")}
        if period_matches:
            result[period] = period_matches
    return result


def _extract_symbol_from_distribution(dist_data: dict, symbol: str) -> dict:
    """Find which brokers are distributing this symbol."""
    return _extract_symbol_from_accumulation(dist_data, symbol)


def _extract_symbol_from_broker_picks(bp_compact: dict, symbol: str) -> dict:
    """Find which brokers picked this symbol."""
    result = {}
    brokers = bp_compact.get("brokers", {}) if isinstance(bp_compact, dict) else {}
    for broker_id, periods in brokers.items():
        if not isinstance(periods, dict):
            continue
        broker_picks = {}
        for period, data in periods.items():
            if not isinstance(data, dict):
                continue
            for side in ("top_buy", "top_sell"):
                entries = data.get(side, [])
                for e in entries:
                    if isinstance(e, dict) and e.get("symbol") == symbol:
                        broker_picks[period] = {"side": side, **e}
            if broker_picks:
                result[broker_id] = broker_picks
    return result


def _extract_symbol_from_sector_growth(sg_compact: dict, sector: str) -> dict:
    """Get sector growth data for the stock's sector."""
    if not isinstance(sg_compact, dict):
        return {}
    # Normalize sector name: "Hydro Power" -> "HYDROPOWER"
    sector_key = sector.upper().replace(" ", "").replace("-", "")
    return sg_compact.get(sector_key, {})


def _check_gainer_loser(gl_compact: dict, symbol: str) -> dict:
    """Check if symbol is in top gainers or losers."""
    if not isinstance(gl_compact, dict):
        return {"is_gainer": False, "is_loser": False}
    gainers = gl_compact.get("gainers", [])
    losers = gl_compact.get("losers", [])
    is_gainer = any(isinstance(r, list) and r[0] == symbol for r in gainers)
    is_loser = any(isinstance(r, list) and r[0] == symbol for r in losers)
    return {"is_top_gainer": is_gainer, "is_top_loser": is_loser}


def _extract_symbol_snapshot(hs_compact: dict, symbol: str) -> dict:
    """Extract this symbol's data from home_summary compact."""
    if not isinstance(hs_compact, dict):
        return {}
    result = {}
    for period in ("today", "weekly", "monthly"):
        schema = hs_compact.get("schema", {}).get(period, [])
        data = hs_compact.get(period, [])
        if not schema or not isinstance(data, list):
            continue
        for row in data:
            if isinstance(row, list) and len(row) > 0 and row[0] == symbol:
                result[period] = dict(zip(schema, row))
    return result


def _compute_flow_summary(broker_holdings: dict) -> None:
    """Pre-compute flow_summary for the single stock."""
    ranges = broker_holdings.get("ranges", {})
    month_range = ranges.get("month", {})
    month_brokers = month_range.get("brokers", [])
    year_range = ranges.get("1_year", {})
    year_brokers = year_range.get("brokers", [])

    if not month_brokers:
        return

    year_gain = {}
    for row in year_brokers:
        if isinstance(row, list) and len(row) >= 8:
            g = row[7]
            year_gain[row[0]] = g if isinstance(g, (int, float)) else 0

    holding = []
    buying_ids = set()
    for row in month_brokers:
        if not isinstance(row, list) or len(row) < 8:
            continue
        bid = row[0]
        qty = row[5]
        gain_m = row[7] if isinstance(row[7], (int, float)) else 0
        gain_y = year_gain.get(bid, 0)
        if isinstance(qty, (int, float)) and qty > 0:
            buying_ids.add(bid)
            holding.append((bid, qty, gain_m, gain_y))

    holding.sort(key=lambda x: x[1], reverse=True)
    total = sum(h[1] for h in holding)
    concentration = round((holding[0][1] / total * 100), 1) if total > 0 and holding else 0

    top_holders = [
        {"broker_id": h[0], "hold_quantity": h[1], "gain_month": round(h[2], 2), "gain_1y": round(h[3], 2)}
        for h in holding[:5]
    ]

    top5 = holding[:5]
    avg_gain_m = round(sum(h[2] for h in top5) / len(top5), 2) if top5 else 0
    avg_gain_y = round(sum(h[3] for h in top5) / len(top5), 2) if top5 else 0

    broker_holdings["flow_summary"] = {
        "_note": (
            "Pre-computed by Python — read directly, do NOT recalculate. "
            "Count, concentration, top_holders from month range. "
            "gain_month = gain on month position. gain_1y = gain on 1-year cost basis."
        ),
        "buying_broker_count": len(buying_ids),
        "holding_concentration_pct": concentration,
        "top_holders": top_holders,
        "avg_gain_month": avg_gain_m,
        "avg_gain_1y": avg_gain_y,
    }


def compile_single_stock(date_str: str, symbol: str) -> dict:
    """
    Build a complete analysis payload for a single stock.
    Loads all available data from cache, skips 1_year broker holdings if too large.
    """
    logger.info(f"[single_stock] Compiling data for {symbol} on {date_str}...")

    # Check what's available
    status = check_stock_data(date_str, symbol)
    available = sum(1 for v in status.values() if v["exists"])
    total = len(status)
    missing = [k for k, v in status.items() if not v["exists"]]

    if missing:
        logger.info(f"[single_stock] {available}/{total} data types found. Missing: {', '.join(missing[:10])}")
        if len(missing) > 10:
            logger.info(f"[single_stock] ... and {len(missing) - 10} more")
    else:
        logger.info(f"[single_stock] All {total} data types found for {symbol}")

    # Load fundamentals
    fundamentals = _load_fundamentals(date_str, symbol)
    sector = fundamentals.get("sector", "Unknown")

    # Load broker holdings
    broker_holdings = _load_broker_holdings(date_str, symbol)
    if broker_holdings:
        _compute_flow_summary(broker_holdings)

    # Load broker holding changes
    broker_holding_changes = _load_broker_holding_changes(date_str, symbol)

    # Load price data
    price_summary_raw = _load_price_summary(date_str, symbol)
    price_summary = {
        "schema": ["date", "close_price", "volume"],
        "_note": "Daily price and volume history. Last 30 trading days.",
        "data": price_summary_raw,
    } if price_summary_raw else []
    price_performance = _load_price_performance(date_str, symbol)

    # Load financial statements
    stock_financials = _load_stock_financials(date_str, symbol)
    fin_menu = _load_financials_menu(date_str, symbol)

    # Load global market context
    nepse_raw = _load_raw(date_str, "nepse_index__NEPSE.json") or []
    if isinstance(nepse_raw, list) and nepse_raw:
        last = nepse_raw[-1]
        nepse_index = last.get("value")
        if len(nepse_raw) >= 2:
            prev = nepse_raw[-2]
            try:
                nepse_chg = round((last["value"] - prev["value"]) / prev["value"] * 100, 2)
            except (ValueError, ZeroDivisionError, TypeError):
                nepse_chg = None
        else:
            nepse_chg = None
    elif isinstance(nepse_raw, dict):
        nepse_index = nepse_raw.get("ltp")
        nepse_chg = nepse_raw.get("chg")
    else:
        nepse_index = None
        nepse_chg = None

    hs_raw = _load_raw(date_str, "home_summary.json") or {}
    symbol_snapshot = _extract_symbol_snapshot(
        _load_raw(date_str, "home_summary_compact.json") or {}, symbol
    )

    # Load accumulation/distribution for this symbol
    accum_data = {}
    for rng in ("today", "1_week", "2_week"):
        raw = _load_raw(date_str, f"top_accumulation__{rng}.json")
        if raw and isinstance(raw, dict):
            accum_data[rng] = raw

    dist_data = {}
    for rng in ("today", "1_week", "2_week"):
        raw = _load_raw(date_str, f"top_distribution__{rng}.json")
        if raw and isinstance(raw, dict):
            dist_data[rng] = raw

    symbol_accum = _extract_symbol_from_accumulation(accum_data, symbol)
    symbol_dist = _extract_symbol_from_distribution(dist_data, symbol)

    # Load broker picks for this symbol
    bp_compact = _load_raw(date_str, "broker_picks_compact.json") or {}
    symbol_bp = _extract_symbol_from_broker_picks(bp_compact, symbol)

    # Load sector growth
    sg_compact = _load_raw(date_str, "sector_growth_compact.json") or {}
    sector_growth = _extract_symbol_from_sector_growth(sg_compact, sector)

    # Check gainer/loser status
    gl_compact = _load_raw(date_str, "gainer_loser_compact.json") or {}
    gl_status = _check_gainer_loser(gl_compact, symbol)

    # Load promoter lock for this symbol
    pl_raw = _load_raw(date_str, "promoter_lock.json") or []
    pl_compact = _load_raw(date_str, "promoter_lock_compact.json") or {}
    promoter_lock_data = pl_compact.get("promoter_unlock", []) if isinstance(pl_compact, dict) else []
    symbol_promoter = [r for r in promoter_lock_data if isinstance(r, list) and len(r) > 0 and r[0] == symbol]

    # Build payload
    market_data = {
        "symbol": symbol,
        "sector": sector,
        "nepse_index": nepse_index,
        "nepse_change_pct": nepse_chg,
        "financials": fundamentals,
        "broker_holdings": broker_holdings,
        "broker_holding_changes": broker_holding_changes,
        "price_summary": price_summary,
        "price_performance": price_performance,
        "stock_financials": stock_financials,
        "financials_menu": fin_menu,
        "market_snapshot": symbol_snapshot,
        "top_accumulation": symbol_accum,
        "top_distribution": symbol_dist,
        "broker_picks": symbol_bp,
        "sector_growth": sector_growth,
        "is_top_gainer": gl_status.get("is_top_gainer", False),
        "is_top_loser": gl_status.get("is_top_loser", False),
        "promoter_lock": symbol_promoter,
    }

    # Compute data freshness
    freshness = {}
    for name, info in status.items():
        if info["exists"]:
            freshness[name] = "available"
        else:
            freshness[name] = "missing"

    return {
        "meta": {
            "analysis_date": date_str,
            "symbol": symbol,
            "generated_at": _now_iso(),
            "data_freshness": freshness,
            "data_summary": {
                "total_data_types": total,
                "available": available,
                "missing": len(missing),
                "missing_list": missing,
            },
        },
        "market_data": market_data,
    }


# ══════════════════════════════════════════════════════════════════════════════
# ON-DEMAND FETCH — Fetches missing data for a single stock via browser
# ══════════════════════════════════════════════════════════════════════════════

_STOCK_PER_STEP_NAMES = {
    "fundamentals",
    "broker-holdings",
    "broker-holding-changes",
    "price-summary",
    "price-performance",
    "stock-financials",
    "financials-menu",
}


async def fetch_for_stock(page, date_str: str, symbol: str, force: bool = False) -> None:
    """
    Fetch all per-stock data for a single symbol via the browser page.

    Skips data that already exists in cache (unless force=True).
    Saves raw files + runs compact compilers for each data type.
    """
    import asyncio
    import fetcher

    logger.info(f"[single_stock] Fetching data for {symbol} on {date_str}...")

    status = check_stock_data(date_str, symbol)
    per_stock_missing = [k for k, v in status.items() if not v["exists"]
                         and not k.startswith("bh_1y_compact")  # don't check compacts individually
                         and not k.endswith("_compact")]

    if not force:
        still_needed = [k for k, v in status.items() if not v["exists"]
                        and not k.startswith(("bh_1y",))  # skip 1_year compact
                        and not k.endswith("_compact")]
        per_stock_missing = [k for k in status if k in [v[1] for v in _PER_STOCK_FILES]
                             and not status[k]["exists"]]
    else:
        per_stock_missing = [v[1] for v in _PER_STOCK_FILES]

    if not per_stock_missing and not force:
        logger.info(f"[single_stock] All data already cached for {symbol}")
        return

    logger.info(f"[single_stock] Fetching {len(per_stock_missing)} data types for {symbol}")

    # Navigate to tearsheet page for fundamentals + inertia
    try:
        await page.goto(
            config.BASE_API_URL + f"/sastoshare/tearsheet/{symbol}",
            wait_until="domcontentloaded", timeout=30000,
        )
        await fetcher.human_delay(4.0, 10.0)
    except Exception as e:
        logger.warning(f"[single_stock] Tearsheet navigation for {symbol}: {e}")

    # --- Fundamentals ---
    if force or not status.get("fundamentals", {}).get("exists"):
        try:
            fund_data = await fetcher.fetch_stock_fundamentals(symbol)
            output_manager.save_json(fund_data, date_str, f"stock_fundamentals__{symbol}.json", force=True)
            logger.info(f"[single_stock] fundamentals -> saved")
        except Exception as e:
            logger.warning(f"[single_stock] fundamentals failed: {e}")

    # --- Tearsheet inertia (DOM scrape, needs page on tearsheet) ---
    if force or not status.get("inertia", {}).get("exists"):
        try:
            inertia_data = await fetcher.fetch_tearsheet_inertia(symbol)
            output_manager.save_json(inertia_data, date_str, f"tearsheet_inertia__{symbol}.json", force=True)
            logger.info(f"[single_stock] inertia -> saved")
        except Exception as e:
            logger.warning(f"[single_stock] inertia failed: {e}")

    # --- Broker holdings (5 ranges, sequential with delays) ---
    if force or not any(status.get(name, {}).get("exists") for name in ["bh_today", "bh_week", "bh_month", "bh_3m"]):
        logger.info(f"[single_stock] Fetching broker holdings for {symbol}...")
        broker_holdings = {}
        for date_range in config.BROKER_HOLDING_RANGES:
            try:
                if date_range == "1_year":
                    await asyncio.sleep(6)
                elif date_range == "3_month":
                    await fetcher.human_delay(4.0, 8.0)
                else:
                    await asyncio.sleep(1.0)
                holdings = await fetcher.fetch_broker_holdings(symbol, date_range)
                broker_holdings[date_range] = holdings
                output_manager.save_json(holdings, date_str, f"broker_holdings__{symbol}__{date_range}.json", force=True)
            except Exception as e:
                logger.warning(f"[single_stock] broker holdings {date_range} failed: {e}")
                broker_holdings[date_range] = {"floor_sheet": [], "ltp": None}
        output_manager.compile_broker_holdings(date_str, symbol, force=True, data_by_range=broker_holdings)
        logger.info(f"[single_stock] broker holdings -> saved + compiled")

    # --- Broker holding changes ---
    if force or not status.get("bh_changes", {}).get("exists"):
        try:
            await asyncio.sleep(1.0)
            bhc = await fetcher.fetch_broker_holding_changes(symbol)
            output_manager.save_json(bhc, date_str, f"broker_holding_changes__{symbol}.json", force=True)
            output_manager.compile_broker_holding_changes(date_str, symbol, force=True)
            logger.info(f"[single_stock] broker holding changes -> saved + compiled")
        except Exception as e:
            logger.warning(f"[single_stock] broker holding changes failed: {e}")

    # --- Price summary ---
    if force or not status.get("price_summary", {}).get("exists"):
        try:
            await fetcher.human_delay(2.0, 4.0)
            ps = await fetcher.fetch_price_summary(symbol)
            output_manager.save_json(ps, date_str, f"price_summary__{symbol}.json", force=True)
            output_manager.compile_price_summary(date_str, symbol, force=True)
            logger.info(f"[single_stock] price summary -> saved + compiled")
        except Exception as e:
            logger.warning(f"[single_stock] price summary failed: {e}")

    # --- Price performance ---
    if force or not status.get("price_perf", {}).get("exists"):
        try:
            await fetcher.human_delay(2.0, 4.0)
            pp = await fetcher.fetch_price_performance(symbol)
            output_manager.save_json(pp, date_str, f"price_performance__{symbol}.json", force=True)
            output_manager.compile_price_performance(date_str, symbol, force=True)
            logger.info(f"[single_stock] price performance -> saved + compiled")
        except Exception as e:
            logger.warning(f"[single_stock] price performance failed: {e}")

    # --- Stock financials ---
    if force or not status.get("stock_financials", {}).get("exists"):
        try:
            await fetcher.human_delay(2.0, 4.0)
            sf = await fetcher.fetch_stock_financials(symbol)
            output_manager.save_json(sf, date_str, f"stock_financials__{symbol}.json", force=True)
            output_manager.compile_stock_financials(date_str, symbol, force=True)
            logger.info(f"[single_stock] stock financials -> saved + compiled")
        except Exception as e:
            logger.warning(f"[single_stock] stock financials failed: {e}")

    # --- Financials menu ---
    if force or not status.get("fin_menu", {}).get("exists"):
        try:
            await fetcher.human_delay(2.0, 4.0)
            fm = await fetcher.fetch_financials_menu(symbol)
            output_manager.save_json(fm, date_str, f"financials_menu__{symbol}.json", force=True)
            logger.info(f"[single_stock] financials menu -> saved")
        except Exception as e:
            logger.warning(f"[single_stock] financials menu failed: {e}")

    logger.success(f"[single_stock] Fetch complete for {symbol}")


async def fetch_global_context(page, date_str: str, force: bool = False) -> None:
    """
    Fetch global market data needed for single stock analysis.
    Only fetches what's actually used: NEPSE, home summary, gainer/loser, promoter lock.
    Skips top accumulation/distribution (only tracks top 10 turnover stocks).
    """
    import asyncio
    import fetcher

    def _needs(fname: str) -> bool:
        path = output_manager._date_dir(date_str) / fname
        if force or not path.exists():
            return True
        return False

    # --- NEPSE index ---
    if _needs("nepse_index__NEPSE.json"):
        try:
            data = await fetcher.fetch_nepse_index()
            output_manager.save_json(data, date_str, "nepse_index__NEPSE.json", force=True)
            output_manager.compile_nepse_index(date_str, force=True)
            logger.info(f"[single_stock] NEPSE index -> saved")
        except Exception as e:
            logger.warning(f"[single_stock] NEPSE index failed: {e}")
        await fetcher.human_delay(3.0, 6.0)

    # --- Home summary ---
    if _needs("home_summary.json"):
        try:
            data = await fetcher.fetch_home_summary()
            output_manager.save_json(data, date_str, "home_summary.json", force=True)
            output_manager.compile_home_summary(date_str, force=True)
            logger.info(f"[single_stock] home summary -> saved")
        except Exception as e:
            logger.warning(f"[single_stock] home summary failed: {e}")
        await fetcher.human_delay(3.0, 6.0)

    # --- Gainer/loser ---
    for lt in ("gainer", "looser"):
        fname = f"looser_gainer__{lt}.json"
        if _needs(fname):
            try:
                data = await fetcher.fetch_looser_gainer(lt)
                output_manager.save_json(data, date_str, fname, force=True)
                if lt == "gainer":
                    output_manager.compile_gainer_loser(date_str, force=True)
                logger.info(f"[single_stock] {lt} -> saved")
            except Exception as e:
                logger.warning(f"[single_stock] {lt} failed: {e}")
            await fetcher.human_delay(2.0, 4.0)

    # --- Promoter lock ---
    if _needs("promoter_lock.json"):
        try:
            data = await fetcher.fetch_promoter_lock()
            output_manager.save_json(data, date_str, "promoter_lock.json", force=True)
            output_manager.compile_promoter_lock(date_str, force=True)
            logger.info(f"[single_stock] promoter lock -> saved")
        except Exception as e:
            logger.warning(f"[single_stock] promoter lock failed: {e}")

    logger.success(f"[single_stock] Global context fetch complete")

