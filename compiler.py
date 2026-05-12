"""
compiler.py — Reads consolidated {type}_compact.json files and produces compiled.json.

Pipeline:
  output_manager compilers → per‑symbol/range intermediates
  consolidator.py          → 13 unified {type}_compact.json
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
    w52_by_symbol: dict = {}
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
            w52_by_symbol[sym] = {"high": fd.get("week_52_high"),
                                   "low": fd.get("week_52_low"),
                                   "dist_high_pct": dist_pct}
    return sector_by_symbol, financials_by_symbol, w52_by_symbol


# ══════════════════════════════════════════════════════════════════════════════
# Extraction helpers
# ══════════════════════════════════════════════════════════════════════════════

def _latest_nepse(ni: dict | None) -> tuple:
    """Extract ltp and chg from nepse_index compact: {index_history: [[date, value], ...]}."""
    if not isinstance(ni, dict):
        return None, None
    history = ni.get("index_history", [])
    if not isinstance(history, list) or len(history) < 1:
        return None, None
    # Entries are [date_str, value]
    last = history[-1]
    try:
        ltp = float(last[1]) if isinstance(last, (list, tuple)) and len(last) >= 2 else None
    except (ValueError, TypeError):
        ltp = None
    # Compute chg from last two entries
    chg = None
    if len(history) >= 2:
        prev = history[-2]
        try:
            prev_val = float(prev[1]) if isinstance(prev, (list, tuple)) and len(prev) >= 2 else None
            if prev_val and ltp and prev_val != 0:
                chg = round((ltp - prev_val) / prev_val * 100, 2)
        except (ValueError, TypeError, ZeroDivisionError):
            pass
    return ltp, chg


def _gl_lists(gl: dict | None) -> tuple:
    """gainer_loser compact → (gainers, losers). Format: {gainers: [...], losers: [...]}."""
    if not isinstance(gl, dict):
        return [], []
    return gl.get("gainers") or [], gl.get("losers") or []


def _hs_turnover(hs: dict | None) -> dict:
    """home_summary compact: {today: [...], weekly: [...], monthly: [...], _turnover_daily: ...}."""
    if not isinstance(hs, dict):
        return {}
    return hs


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


def _dc_dict(dc: dict | None) -> dict:
    """dealer_cumulative compact: {SYM: {...}}."""
    if not isinstance(dc, dict):
        return {}
    return {k: v for k, v in dc.items() if not k.startswith("_")}


def _pp_dict(pp: dict | None) -> dict:
    """price_performance compact: {SYM: {meta: ..., data: [...]}}."""
    if not isinstance(pp, dict):
        return {}
    return {k: v for k, v in pp.items() if not k.startswith("_")}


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
        "dividend_history":  _load_compact(date_str, "dividend_history"),
        "promoter_lock":     _load_compact(date_str, "promoter_lock"),
        "broker_picks":      _load_compact(date_str, "broker_picks"),
        "broker_holdings":   _load_compact(date_str, "broker_holdings"),
        "dealer_cumulative": _load_compact(date_str, "dealer_cumulative"),
        "price_summary":     _load_compact(date_str, "price_summary"),
        "price_performance": _load_compact(date_str, "price_performance"),
        "sector_growth":     _load_compact(date_str, "sector_growth"),
    }
    loaded = sum(1 for v in compacts.values() if v is not None)

    # Extract
    nepse_index, nepse_chg = _latest_nepse(compacts["nepse_index"])
    top_gainers, top_losers = _gl_lists(compacts["gainer_loser"])
    home_summary = _hs_turnover(compacts["home_summary"])
    dividend_history = _div_list(compacts["dividend_history"])
    promoter_lock = _promo_list(compacts["promoter_lock"])
    accum = _accum_dict(compacts["top_accumulation"])
    dist = _dist_dict(compacts["top_distribution"])
    broker_holdings = _bh_dict(compacts["broker_holdings"])
    dealer_cumulative = _dc_dict(compacts["dealer_cumulative"])
    price_performance = _pp_dict(compacts["price_performance"])
    sector_growth = _sg_dict(compacts["sector_growth"])

    top_volume = home_summary.get("turnover_daily", []) if isinstance(home_summary, dict) else []

    # Fallback: home_summary compact stores today as arrays [symbol, ltp, chg%, turnover]
    # Load raw for dict-format turnover_daily if compact doesn't have it
    if not top_volume:
        hs_raw = _load_raw(date_str, "home_summary.json")
        if isinstance(hs_raw, dict):
            top_volume = hs_raw.get("turnover_daily") or []
    if not isinstance(top_volume, list):
        top_volume = []

    # Financials from raw
    sector_by_symbol, financials_by_symbol, w52_by_symbol = _build_financials(date_str)

    # Financial statements raw
    financial_statements: dict[str, Any] = {}
    for fname in output_manager.list_available(date_str):
        stem = fname.removesuffix(".json")
        if stem.startswith("stock_financials__"):
            sym = stem.removeprefix("stock_financials__")
            data = _load_raw(date_str, fname)
            if data:
                financial_statements[sym] = data

    payload_kwargs = {
        "analysis_date":            date_str,
        "nepse_index":              nepse_index,
        "nepse_change_pct":         nepse_chg,
        "accum_today":              accum.get("today", {}),
        "accum_1w":                 accum.get("1_week", {}),
        "accum_2w":                 accum.get("2_week", {}),
        "dist_today":               dist.get("today", {}),
        "dist_1w":                  dist.get("1_week", {}),
        "dist_2w":                  dist.get("2_week", {}),
        "top_gainers":              top_gainers,
        "top_losers":               top_losers,
        "top_volume":               top_volume,
        "home_summary":             home_summary,
        "dividend_history":         dividend_history,
        "promoter_lock":            promoter_lock,
        "broker_holdings":          broker_holdings,
        "dealer_cumulative":        dealer_cumulative,
        "price_performance":        price_performance,
        "financial_statements":     financial_statements,
        "sector_growth":            sector_growth,
        "sector_by_symbol":         sector_by_symbol,
        "financials_by_symbol":     financials_by_symbol,
        "w52_by_symbol":            w52_by_symbol,
        "market_summary_by_symbol": {},
        "supply_events_by_symbol":  {},
        "buy_candidates":   [],
        "sell_candidates":  [],
        "caution_symbols":  [],
        "history_by_symbol": {},
        "broker_registry":  {},
    }

    logger.info(
        f"[compiler] compiled.json: {loaded}/13 compacts loaded, "
        f"{len(financials_by_symbol)} symbols with financials"
    )

    return {
        "meta": {
            "date":             date_str,
            "compacts_loaded":  loaded,
            "compacts_expected": 13,
            "_fetched_at":      _now_iso(),
        },
        "payload_kwargs": payload_kwargs,
    }
