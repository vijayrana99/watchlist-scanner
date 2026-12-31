"""
compiler.py — Reads consolidated {type}_compact.json files and produces compiled.json.

Pipeline:
  output_manager compilers → per‑symbol/range intermediates
  consolidator.py          → 12 unified {type}_compact.json
  compiler.py              → compiled.json (AI‑ready)
"""

from __future__ import annotations

from typing import Any
from datetime import datetime, timezone

import config
import logger
import output_manager


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_compact(date_str: str, type_name: str) -> dict | None:
    return output_manager.load_json(date_str, f"{type_name}_compact.json")


def _load_raw(date_str: str, filename: str) -> Any:
    return output_manager.load_json(date_str, filename)


# ══════════════════════════════════════════════════════════════════════════════
# Financials (from raw — no compacts for fundamentals/inertia)
# ══════════════════════════════════════════════════════════════════════════════

def _build_financials(date_str: str) -> tuple[dict, dict, dict]:
    sector_by_symbol: dict[str, str] = {}
    financials_by_symbol: dict = {}
    week_52_high_low: dict = {}
    available = output_manager.list_available(date_str)

    fundamentals_raw: dict[str, dict] = {}
    inertia_raw: dict[str, dict] = {}
    for fname in available:
        stem = fname.removesuffix(".json")
        if stem.startswith("stock_fundamentals__"):
            sym = stem.removeprefix("stock_fundamentals__")
            d = _load_raw(date_str, fname)
            if isinstance(d, dict):
                fundamentals_raw[sym] = d
        elif stem.startswith("tearsheet_inertia__"):
            sym = stem.removeprefix("tearsheet_inertia__")
            d = _load_raw(date_str, fname)
            if isinstance(d, dict):
                inertia_raw[sym] = d

    for sym in set(fundamentals_raw) | set(inertia_raw):
        fd = fundamentals_raw.get(sym, {})
        idata = inertia_raw.get(sym, {})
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
        for k in ("shares_outstanding", "price_relative", "f_score", "z_score",
                  "g_score", "value_rank", "growth_rank", "growth",
                  "size_concentration", "per_mw_cost", "installed_capacity_mw",
                  "normal_payback_years", "discounted_payback_years"):
            v = idata.get(k) or fd.get(k)
            if v is not None:
                fin[k] = v
        for k in ("pbv", "dividend_yield", "payout_ratio", "qoq_earnings_growth",
                  "yoy_earnings_growth", "distance_from_graham_number", "debt_to_equity",
                  "rsi_14", "mfi_14", "price_relative_strength", "percent_b",
                  "stochastic_14", "macd"):
            v = fd.get(k)
            if v is not None:
                fin[k] = v
        if fin:
            financials_by_symbol[sym] = fin
        sector = fd.get("sector") or idata.get("sector")
        if sector:
            sector_by_symbol[sym] = sector
        if fd.get("week_52_high") is not None or fd.get("week_52_low") is not None:
            ltp = fd.get("last_traded_price")
            dist_pct = None
            if ltp and fd.get("week_52_high"):
                try:
                    dist_pct = round(
                        (float(fd["week_52_high"]) - float(ltp))
                        / float(fd["week_52_high"]) * 100, 2
                    )
                except (ValueError, ZeroDivisionError, TypeError):
                    pass
            week_52_high_low[sym] = {"high": fd.get("week_52_high"),
                                   "low": fd.get("week_52_low"),
                                   "dist_high_pct": dist_pct}
    return sector_by_symbol, financials_by_symbol, week_52_high_low


# ══════════════════════════════════════════════════════════════════════════════
# Extraction helpers
# ══════════════════════════════════════════════════════════════════════════════

def _latest_nepse(ni: dict | None) -> tuple:
    """Extract ltp, chg_pct, and chg_pts from nepse_index compact: {index_history: [[date, value], ...]}."""
    if not isinstance(ni, dict):
        return None, None, None
    history = ni.get("index_history", [])
    if not isinstance(history, list) or len(history) < 1:
        return None, None, None
    # Entries are [date_str, value]
    last = history[-1]
    try:
        ltp = float(last[1]) if isinstance(last, (list, tuple)) and len(last) >= 2 else None
    except (ValueError, TypeError):
        ltp = None
    # Compute chg_pct and chg_pts from last two entries
    chg_pct = None
    chg_pts = None
    if len(history) >= 2:
        prev = history[-2]
        try:
            prev_val = float(prev[1]) if isinstance(prev, (list, tuple)) and len(prev) >= 2 else None
            if prev_val and ltp and prev_val != 0:
                chg_pct = round((ltp - prev_val) / prev_val * 100, 2)
                chg_pts = round(ltp - prev_val, 2)
        except (ValueError, TypeError, ZeroDivisionError):
            pass
    return ltp, chg_pct, chg_pts


def _gl_lists(gl: dict | None) -> tuple:
    """gainer_loser compact → (gainers, losers). Format: {gainers: [...], losers: [...]}."""
    if not isinstance(gl, dict):
        return [], []
    return gl.get("gainers") or [], gl.get("losers") or []


def _hs_turnover(hs: dict | None) -> dict:
    """home_summary compact: filter today/weekly/monthly to top N by turnover."""
    if not isinstance(hs, dict):
        return {}

    # Turnover index per period: today=3 (session), weekly=5 (period), monthly=5 (period)
    period_config = {
        "today":   3,   # session_turnover
        "weekly":  5,   # period_turnover
        "monthly": 5,   # period_turnover
    }

    # Put meta + schema first, then period data
    result = {}
    for k in ("meta", "schema"):
        if k in hs:
            result[k] = hs[k]

    for period, idx in period_config.items():
        data = hs.get(period)
        if not isinstance(data, list) or not data:
            result[period] = []
            continue
        # Sort by turnover at idx (descending), keep top N
        sorted_data = sorted(
            (item for item in data if isinstance(item, list) and len(item) > idx and item[idx]),
            key=lambda x: x[idx],
            reverse=True,
        )[:config.BROKER_HOLDINGS_MAX_SYMBOLS]
        result[period] = sorted_data

    return result


def _div_list(dh: dict | None) -> list:
    """dividend_history compact: {dividend_history: [...]}."""
    if not isinstance(dh, dict):
        return []
    return dh.get("dividend_history") or []


def _promo_list(pl: dict | None) -> list:
    """promoter_lock compact: {promoter_unlock: [...]}."""
    if not isinstance(pl, dict):
        return []
    return pl.get("promoter_unlock") or []


def _accum_dict(ac: dict | None) -> dict:
    """accumulation compact: {today: {BROKER: [...]}, 1_week: {...}, 2_week: {...}}."""
    if not isinstance(ac, dict):
        return {}
    return {k: v for k, v in ac.items() if not k.startswith("_")}


def _dist_dict(dc: dict | None) -> dict:
    return _accum_dict(dc)


def _bp_dict(bp: dict | None) -> dict:
    """broker_picks compact: {brokers: {BROKER: {periods: [...], ...}}}."""
    if not isinstance(bp, dict):
        return {}
    return bp.get("brokers") or {}


def _bh_dict(bh: dict | None) -> dict:
    """broker_holdings compact: {SYM: {schema: [...], ranges: {period: [...]}}}."""
    if not isinstance(bh, dict):
        return {}
    return {k: v for k, v in bh.items() if not k.startswith("_")}


def _compute_flow_summary(broker_holdings: dict) -> None:
    """
    Pre-computes flow_summary for each stock so the AI reads exact values
    instead of doing arithmetic (which LLMs get wrong).

    Count, concentration, and top holders use the MONTH range (recent flow
    matters most). Gain % is provided for BOTH month and 1_year ranges so
    the AI doesn't mix them up.
    """
    for sym, bh in broker_holdings.items():
        ranges = bh.get("ranges") or {}
        month_range = ranges.get("month", {})
        month_brokers = month_range.get("brokers", [])
        year_range = ranges.get("1_year", {})
        year_brokers = year_range.get("brokers", [])
        if not month_brokers:
            continue

        # Build year lookup: broker_id → gain_pct
        year_gain = {}
        for row in year_brokers:
            if isinstance(row, list) and len(row) >= 8:
                g = row[7]
                year_gain[row[0]] = g if isinstance(g, (int, float)) else 0

        # Collect brokers with positive hold_qty in month
        holding = []  # (id, hold_qty, gain_month, gain_1y)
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
            {
                "broker_id": h[0],
                "hold_qty": h[1],
                "gain_month": round(h[2], 2),
                "gain_1y": round(h[3], 2),
            }
            for h in holding[:3]
        ]

        top5 = holding[:5]
        avg_gain_m = round(sum(h[2] for h in top5) / len(top5), 2) if top5 else 0
        avg_gain_y = round(sum(h[3] for h in top5) / len(top5), 2) if top5 else 0

        bh["flow_summary"] = {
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


def _dc_dict(dc: dict | None) -> dict:
    """broker_holding_changes compact: {SYM: {...}}."""
    if not isinstance(dc, dict):
        return {}
    return {k: v for k, v in dc.items() if not k.startswith("_")}


def _sg_dict(sg: dict | None) -> dict:
    """sector_growth compact: {SECTOR: {cagr_data: {...}}}."""
    if not isinstance(sg, dict):
        return {}
    return {k: v for k, v in sg.items() if not k.startswith("_")}


# ══════════════════════════════════════════════════════════════════════════════
# Main compile
# ══════════════════════════════════════════════════════════════════════════════

def compile(date_str: str) -> dict:
    logger.info(f"[compiler] Building compiled.json for {date_str}...")

    compacts = {
        "top_accumulation":  _load_compact(date_str, "top_accumulation"),
        "top_distribution":  _load_compact(date_str, "top_distribution"),
        "gainer_loser":      _load_compact(date_str, "gainer_loser"),
        "nepse_index":       _load_compact(date_str, "nepse_index"),
        "home_summary":      _load_compact(date_str, "home_summary"),
        # "dividend_history":  _load_compact(date_str, "dividend_history"),  # removed
        "promoter_lock":     _load_compact(date_str, "promoter_lock"),
        "broker_picks":      _load_compact(date_str, "broker_picks"),
        "broker_holdings":   _load_compact(date_str, "broker_holdings"),
        "broker_holding_changes": _load_compact(date_str, "broker_holding_changes"),
        "price_summary":     _load_compact(date_str, "price_summary"),
        "trader_volume_sentiment": _load_compact(date_str, "trader_volume_sentiment"),
    }
    loaded = sum(1 for v in compacts.values() if v is not None)

    # Extract
    nepse_index, nepse_chg, nepse_chg_pts = _latest_nepse(compacts["nepse_index"])
    top_gainers, top_losers = _gl_lists(compacts["gainer_loser"])
    home_summary = _hs_turnover(compacts["home_summary"])
    dividend_history = []  # removed — not needed for short-term analysis
    # dividend_history = _div_list(compacts["dividend_history"])  # old
    # promoter_lock: wrap data with schema for inline compact format
    pl_compact = compacts["promoter_lock"]
    promoter_lock_data = _promo_list(pl_compact)
    promoter_lock = {
        "schema": pl_compact.get("schema", []) if isinstance(pl_compact, dict) else [],
        "_note": "NEPSE promoter lock-in expiry data — ±90-day window (recently unlocked + upcoming)",
        "data": promoter_lock_data,
    }
    accum = _accum_dict(compacts["top_accumulation"])
    dist = _dist_dict(compacts["top_distribution"])
    broker_holdings = _bh_dict(compacts["broker_holdings"])
    broker_holding_changes = _dc_dict(compacts["broker_holding_changes"])

    # Extract top turnover symbols from home_summary today for filtering per-symbol data
    top_volume_data = []
    if isinstance(home_summary, dict):
        today = home_summary.get("today", [])
        if isinstance(today, list):
            valid = [row for row in today
                     if isinstance(row, list) and len(row) >= 4 and row[3]]
            top_volume_data = sorted(valid, key=lambda x: x[3], reverse=True)[:config.BROKER_HOLDINGS_MAX_SYMBOLS]

    # Top turnover symbols for filtering per-symbol data
    top_turnover_symbols = {row[0] for row in top_volume_data}

    # Filter broker_holdings and broker_holding_changes to top turnover stocks only
    broker_holdings = {sym: data for sym, data in broker_holdings.items() if sym in top_turnover_symbols}
    _compute_flow_summary(broker_holdings)
    broker_holding_changes = {sym: data for sym, data in broker_holding_changes.items() if sym in top_turnover_symbols}

    # Financials from raw
    sector_by_symbol, financials_by_symbol, week_52_high_low = _build_financials(date_str)
    # Filter to top turnover stocks only
    sector_by_symbol = {sym: sec for sym, sec in sector_by_symbol.items() if sym in top_turnover_symbols}
    financials_by_symbol = {sym: fin for sym, fin in financials_by_symbol.items() if sym in top_turnover_symbols}
    week_52_high_low = {sym: w52 for sym, w52 in week_52_high_low.items() if sym in top_turnover_symbols}
    # Compact format: {schema, data}
    w52_schema = ["symbol", "high", "low", "dist_high_pct"]
    w52_data = [[sym, w52["high"], w52.get("low"), w52.get("dist_high_pct")]
                for sym, w52 in sorted(week_52_high_low.items())]
    week_52_high_low = {"schema": w52_schema, "data": w52_data}

    # Trader volume sentiment — filter to top turnover stocks only
    tvs_raw = compacts.get("trader_volume_sentiment")
    tvs_schema = []
    tvs_periods = {}
    if isinstance(tvs_raw, dict):
        tvs_schema = tvs_raw.get("schema", [])
        for tl, rows in tvs_raw.get("periods", {}).items():
            if isinstance(rows, list):
                tvs_periods[tl] = [r for r in rows if isinstance(r, list) and len(r) > 0 and r[0] in top_turnover_symbols]

    # Financial statements — compiled but excluded from payload (separate use case)
    # (fetch, compact, and consolidation remain active)

    market_data = {
        "analysis_date":            date_str,
        "nepse_index":              nepse_index,
        "nepse_change_pct":         nepse_chg,
        "nepse_change_pts":         nepse_chg_pts,
        "market_snapshot":             home_summary,
        "top_accumulation":         accum,
        "top_distribution":         dist,
        "promoter_lock":            promoter_lock,
        "broker_holdings":          broker_holdings,
        # "broker_holding_changes":        broker_holding_changes,  # TEST: excluded to debug AI hallucination
        "sector_by_symbol":         sector_by_symbol,
        "financials_by_symbol":     financials_by_symbol,
        "week_52_high_low":            week_52_high_low,
        "trader_volume_sentiment": {"schema": tvs_schema, "periods": tvs_periods} if tvs_periods else {},
    }

    compacts_expected = len(compacts)
    logger.info(
        f"[compiler] compiled.json: {loaded}/{compacts_expected} compacts loaded, "
        f"{len(financials_by_symbol)} symbols with financials"
    )

    return {
        "meta": {
            "date":             date_str,
            "compacts_loaded":  loaded,
            "compacts_expected": compacts_expected,
            "_fetched_at":      _now_iso(),
            "_data_notes": {
                "filtering": (
                    f"All per-symbol data (broker_holdings, financials, sector, "
                    f"week_52_high_low) is filtered to only the top "
                    f"{config.BROKER_HOLDINGS_MAX_SYMBOLS} stocks by today's turnover "
                    f"from market_snapshot.today."
                ),
                "market_snapshot": (
                    "Derived from home_summary compact. Each time period "
                    "(today/weekly/monthly) is truncated to top N stocks by turnover. "
                    "This is NOT the full market — only the most actively traded stocks."
                ),
                "nepse_change_pct": (
                    "Computed in Python from the last 2 entries in "
                    "nepse_index.index_history: (latest_value - previous_value) / "
                    "previous_value * 100. Rounded to 2 decimals."
                ),
                "nepse_change_pts": (
                    "Absolute points change (latest_value - previous_value). "
                    "Rounded to 2 decimals. Derived from the same index_history entries as nepse_change_pct."
                ),
                "top_accumulation": (
                    "Per-broker per-period format. Each period has broker IDs as keys, "
                    "each containing the stocks that broker accumulated most. "
                    "Schema per row: [symbol, quantity, percent_of_broker_total]. "
                    "Not a per-symbol summary — shows broker-level activity."
                ),
                "top_distribution": (
                    "Same structure as top_accumulation. Per-broker per-period. "
                    "Schema: [symbol, quantity, percent_of_broker_total]."
                ),
                "broker_holdings": (
                    "Per symbol, per range (today/week/month/3_month/1_year). "
                    "Rows sorted by hold_qty descending. First group = top 10 "
                    "accumulators, last group = bottom 10 distributors. "
                    "Intermediate brokers are trimmed. flow_summary is pre-computed "
                    "— read directly, do NOT recalculate. "
                    "Count/concentration/top_holders use month range (recent flow). "
                    "gain_month = gain on month position. gain_1y = gain on 1_year cost basis. "
                    "avg_gain_month = avg of top 5 month gains. avg_gain_1y = avg of top 5 1-year gains."
                ),
                "week_52_high_low": (
                    "dist_high_pct computed in Python: "
                    "(52w_high - last_traded_price) / 52w_high * 100. "
                    "Higher value = further below the 52-week high."
                ),
                "financials_by_symbol": (
                    "Merged from 2 API sources: stock fundamentals (alpha, beta, "
                    "sharpe, VaR, volatility, yield, ATH/ATL) + tearsheet inertia "
                    "(EPS, PE, BV, ROE, market cap, PB, net profit, QoQ/YoY growth). "
                    "Fields may be null if the source API returned no data."
                ),
                "promoter_lock": (
                    "Filtered to ±90 days from today. Includes both recently "
                    "unlocked (past 90 days) and upcoming expiries (next 90 days). "
                    "Fields: see inline schema array."
                ),
            },
        },
        "market_data": market_data,
    }
