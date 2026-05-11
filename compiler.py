"""
compiler.py - Reads all per-call output files for a given date and produces a
              single compiled.json for the AI agent.

Rules:
  - Never fetches data. Only reads from output/{date}/*.json.
  - compiled.json and watchlist.json (derived files) are excluded.
  - Strips None values to minimise token count (but preserves [] and {}).
  - Returns a structured dict whose "payload_kwargs" key maps directly to
    prompt_builder.build_payload() keyword arguments.
"""

from typing import Any

import config
import logger
import output_manager


_EXCLUDED_STEMS = {"compiled", "watchlist"}


def _strip_empty(obj: Any) -> Any:
    """Recursively removes None values only. Preserves [] and {} (they mean
    'searched but found nothing' vs None = 'not searched')."""
    if isinstance(obj, dict):
        return {
            k: _strip_empty(v)
            for k, v in obj.items()
            if v is not None
        }
    if isinstance(obj, list):
        return [_strip_empty(i) for i in obj if i is not None]
    return obj


def compile(date_str: str) -> dict:
    """
    Loads all per-call JSON files for date_str and returns a compiled dict
    with two top-level keys:

      "raw"            - all loaded file data keyed by stem (for debugging)
      "payload_kwargs" - keyword arguments for prompt_builder.build_payload()

    The following keys in payload_kwargs are NOT populated (computed at runtime):
      buy_candidates, sell_candidates, caution_symbols,
      history_by_symbol, broker_registry
    """
    available = output_manager.list_available(date_str)

    # Load all raw files, no stripping
    raw: dict[str, Any] = {}
    steps_present: set[str] = set()

    for filename in available:
        stem = filename.removesuffix(".json")
        if stem in _EXCLUDED_STEMS:
            continue
        data = output_manager.load_json(date_str, filename)
        if data is not None:
            raw[stem] = data
            endpoint_name = stem.split("__")[0]
            steps_present.add(endpoint_name)

    logger.info(
        f"[compiler] Loaded {len(raw)} files for {date_str}. "
        f"Steps present: {sorted(steps_present)}"
    )

    # Build payload_kwargs mapped to prompt_builder.build_payload() params

    # NEPSE index
    nepse_raw = raw.get("nepse_index__NEPSE", {})
    nepse_index = None
    nepse_change_pct = None
    if isinstance(nepse_raw, dict):
        nepse_index = nepse_raw.get("ltp")
        nepse_change_pct = nepse_raw.get("chg")

    # Accumulation / Distribution (CONFIRMED_RANGES)
    accum_today = raw.get("top_accumulation__today") or {}
    accum_1w    = raw.get("top_accumulation__1_week") or {}
    accum_2w    = raw.get("top_accumulation__2_week") or {}
    dist_today  = raw.get("top_distribution__today") or {}
    dist_1w     = raw.get("top_distribution__1_week") or {}
    dist_2w     = raw.get("top_distribution__2_week") or {}

    # Market lists
    top_gainers = raw.get("looser_gainer__gainer")
    top_losers  = raw.get("looser_gainer__looser")
    if not isinstance(top_gainers, list):
        top_gainers = []
    if not isinstance(top_losers, list):
        top_losers = []

    # Home summary
    home_summary = raw.get("home_summary") or {}

    # Top volume (from home_summary's turnover_daily)
    top_volume = raw.get("top_volume")
    if not isinstance(top_volume, list):
        top_volume = home_summary.get("turnover_daily", []) if isinstance(home_summary, dict) else []

    # Dividend history and promoter lock
    dividend_history = raw.get("dividend_history")
    promoter_lock    = raw.get("promoter_lock")
    if not isinstance(dividend_history, list):
        dividend_history = []
    if not isinstance(promoter_lock, list):
        promoter_lock = []

    # Dealer cumulative — merge per-symbol files
    dealer_cumulative: dict[str, Any] = {}
    for stem, data in raw.items():
        if stem.startswith("dealer_cumulative__"):
            sym = stem.removeprefix("dealer_cumulative__")
            dealer_cumulative[sym] = data

    # Price performance — merge per-symbol files
    price_performance: dict[str, Any] = {}
    for stem, data in raw.items():
        if stem.startswith("price_performance__"):
            sym = stem.removeprefix("price_performance__")
            price_performance[sym] = data

    # Sector by symbol — extracted from stock_fundamentals + tearsheet_inertia
    sector_by_symbol: dict[str, str] = {}
    financials_by_symbol: dict = {}
    w52_by_symbol: dict = {}

    # Collect raw HTML fundamentals (stats + 52w)
    fundamentals_raw: dict[str, dict] = {}
    for stem, data in raw.items():
        if stem.startswith("stock_fundamentals__"):
            sym = stem.removeprefix("stock_fundamentals__")
            if isinstance(data, dict):
                fundamentals_raw[sym] = data

    # Collect Inertia tearsheet data (financial fields)
    inertia_raw: dict[str, dict] = {}
    for stem, data in raw.items():
        if stem.startswith("tearsheet_inertia__"):
            sym = stem.removeprefix("tearsheet_inertia__")
            if isinstance(data, dict):
                inertia_raw[sym] = data

    # Merge both sources into financials_by_symbol
    all_symbols = set(fundamentals_raw) | set(inertia_raw)
    for sym in all_symbols:
        fd = fundamentals_raw.get(sym, {})
        idata = inertia_raw.get(sym, {})
        fin = {}
        # HTML stats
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
        if fin:
            financials_by_symbol[sym] = fin

        # Sector — HTML preferred, Inertia fallback
        sector = fd.get("sector") or idata.get("sector")
        if sector:
            sector_by_symbol[sym] = sector

        # 52-week high/low — HTML parser only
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
            w52_by_symbol[sym] = {
                "high": fd.get("week_52_high"),
                "low": fd.get("week_52_low"),
                "dist_high_pct": dist_pct,
            }

    # Financial statements — merge per-symbol files
    financial_statements: dict[str, Any] = {}
    for stem, data in raw.items():
        if stem.startswith("stock_financials__"):
            sym = stem.removeprefix("stock_financials__")
            financial_statements[sym] = data

    # Placeholders for unimplemented / always-empty
    market_summary_by_symbol: dict = {}
    supply_events_by_symbol: dict = {}

    payload_kwargs = {
        "analysis_date":            date_str,
        "nepse_index":              nepse_index,
        "nepse_change_pct":         nepse_change_pct,
        "accum_today":              accum_today,
        "accum_1w":                 accum_1w,
        "accum_2w":                 accum_2w,
        "dist_today":               dist_today,
        "dist_1w":                  dist_1w,
        "dist_2w":                  dist_2w,
        "top_gainers":              top_gainers,
        "top_losers":               top_losers,
        "top_volume":               top_volume,
        "home_summary":             home_summary,
        "dividend_history":         dividend_history,
        "promoter_lock":            promoter_lock,
        "dealer_cumulative":        dealer_cumulative,
        "price_performance":        price_performance,
        "financial_statements":     financial_statements,
        "sector_by_symbol":         sector_by_symbol,
        "financials_by_symbol":     financials_by_symbol,
        "w52_by_symbol":            w52_by_symbol,
        "market_summary_by_symbol": market_summary_by_symbol,
        "supply_events_by_symbol":  supply_events_by_symbol,
        # Runtime-computed (filled by run_analysis.py before calling build_payload)
        "buy_candidates":   [],
        "sell_candidates":  [],
        "caution_symbols":  [],
        "history_by_symbol": {},
        "broker_registry":  {},
    }

    return {
        "meta": {
            "date":          date_str,
            "files_loaded":  len(raw),
            "steps_present": sorted(steps_present),
        },
        "raw":            raw,
        "payload_kwargs": payload_kwargs,
    }
