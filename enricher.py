"""
enricher.py — Merges AI watchlist analysis with full compiled + compact source data.

The AI returns a summary per stock. This module attaches all original scraped data
from both compiled.json and the per-type compact files so every AI claim can be
verified against its source.

Output: output/enriched/watchlist_{date}.json
"""

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import logger
import config
import output_manager


def _find_row(rows: list, symbol: str, col: int = 0) -> dict | None:
    """Find a row in a positional data array by the value at column `col`."""
    for r in rows:
        if isinstance(r, list) and len(r) > col and r[col] == symbol:
            return r
    return None


def _load_compact(date_str: str, type_name: str) -> dict | None:
    """Load a _compact.json file from disk."""
    return output_manager.load_json(date_str, f"{type_name}_compact.json")


def _lookup_source(symbol: str, compiled_market_data: dict, date_str: str) -> dict:
    """
    Extracts all available source data for a single symbol from compiled.json
    and per-type compact files on disk.
    """
    source: dict[str, Any] = {}

    # ── sector ──
    sec_map = compiled_market_data.get("sector_by_symbol") or {}
    source["sector"] = sec_map.get(symbol)

    # ── broker_holdings (full per-range data + pre-computed flow_summary) ──
    bh_map = compiled_market_data.get("broker_holdings") or {}
    if symbol in bh_map:
        source["broker_holdings"] = bh_map[symbol]

    # ── broker_holding_changes (net broker flow per period) ──
    bhc_compact = _load_compact(date_str, "broker_holding_changes")
    if bhc_compact and symbol in bhc_compact:
        source["broker_holding_changes"] = bhc_compact[symbol]

    # ── financials ──
    fin_map = compiled_market_data.get("financials_by_symbol") or {}
    if symbol in fin_map:
        source["financials"] = fin_map[symbol]

    # ── market_snapshot ──
    ms = compiled_market_data.get("market_snapshot") or {}
    for period in ("today", "weekly", "monthly"):
        rows = ms.get(period) or []
        row = _find_row(rows, symbol)
        if row:
            schema = (ms.get("schema") or {}).get(period, [])
            if not schema:
                if period == "today":
                    schema = ["symbol", "last_price", "day_percent_change",
                              "session_turnover"]
                else:
                    schema = ["symbol", "last_price", "open_price",
                              "pct_change", "volume", "period_turnover",
                              "cumulative_turnover"]
            source.setdefault("market_snapshot", {})[period] = \
                dict(zip(schema, row)) if len(schema) == len(row) else row

    # ── week_52_high_low ──
    w52 = compiled_market_data.get("week_52_high_low") or {}
    w52_schema = w52.get("schema", ["symbol", "high", "low", "dist_high_pct"])
    w52_data = w52.get("data", [])
    w52_row = _find_row(w52_data, symbol)
    if w52_row:
        source["week_52_high_low"] = dict(zip(w52_schema, w52_row)) \
            if len(w52_schema) == len(w52_row) else w52_row

    # ── promoter_lock ──
    pl = compiled_market_data.get("promoter_lock") or {}
    pl_schema = pl.get("schema", [])
    pl_data = pl.get("data", [])
    pl_rows = [r for r in pl_data if isinstance(r, list)
               and len(r) > 0 and r[0] == symbol]
    if pl_rows and pl_schema:
        source["promoter_lock"] = [
            dict(zip(pl_schema, r)) for r in pl_rows
            if len(pl_schema) == len(r)
        ]

    # ── accumulation (per-broker → extract symbol mentions) ──
    accum = compiled_market_data.get("top_accumulation") or {}
    source["accumulation"] = {}
    for period in ("today", "1_week", "2_week"):
        period_data = accum.get(period, {})
        if not isinstance(period_data, dict):
            continue
        matches = []
        for broker_id, rows in period_data.items():
            if broker_id == "schema" or not isinstance(rows, list):
                continue
            for r in rows:
                if isinstance(r, list) and len(r) >= 3 and r[0] == symbol:
                    matches.append({
                        "broker_id": broker_id,
                        "symbol": r[0],
                        "quantity": r[1],
                        "percent": r[2],
                    })
        source["accumulation"][period] = matches

    # ── distribution (per-broker → extract symbol mentions) ──
    dist = compiled_market_data.get("top_distribution") or {}
    source["distribution"] = {}
    for period in ("today", "1_week", "2_week"):
        period_data = dist.get(period, {})
        if not isinstance(period_data, dict):
            continue
        matches = []
        for broker_id, rows in period_data.items():
            if broker_id == "schema" or not isinstance(rows, list):
                continue
            for r in rows:
                if isinstance(r, list) and len(r) >= 3 and r[0] == symbol:
                    matches.append({
                        "broker_id": broker_id,
                        "symbol": r[0],
                        "quantity": r[1],
                        "percent": r[2],
                    })
        source["distribution"][period] = matches

    # ── broker_picks (per-broker → find if symbol is a pick) ──
    bp = compiled_market_data.get("broker_picks")
    if not bp:
        bp = _load_compact(date_str, "broker_picks")
    if bp:
        picks_for_symbol = {}
        # broker_picks_compact: {"brokers": {"BROKER_ID": {period: [rows], ...}}}
        brokers = bp.get("brokers") or bp
        for broker_id, broker_data in brokers.items():
            if broker_id in ("schema", "_meta"):
                continue
            if not isinstance(broker_data, dict):
                continue
            for period, rows in broker_data.items():
                if not isinstance(rows, list):
                    continue
                for r in rows:
                    if isinstance(r, list) and len(r) >= 1 and r[0] == symbol:
                        picks_for_symbol.setdefault(period, []).append({
                            "broker_id": broker_id,
                            "row": r,
                        })
        if picks_for_symbol:
            source["broker_picks"] = picks_for_symbol

    # ── price_performance (returns, excluded from compiled but on disk) ──
    pp_compact = _load_compact(date_str, "price_performance")
    if pp_compact and symbol in pp_compact:
        pp_data = pp_compact[symbol]
        schema = pp_data.get("schema") or (pp_data.get("meta") or {}).get("schema", [])
        data = pp_data.get("data", [])
        if schema and data and len(schema) == len(data):
            source["price_performance"] = dict(zip(schema, data))

    # ── gainer / loser status ──
    gl_compact = _load_compact(date_str, "gainer_loser")
    if gl_compact:
        gainers = gl_compact.get("gainers") or []
        losers = gl_compact.get("losers") or []
        source["market_position"] = {
            "is_top_gainer": any(
                isinstance(r, list) and len(r) >= 1 and r[0] == symbol
                for r in gainers),
            "is_top_loser": any(
                isinstance(r, list) and len(r) >= 1 and r[0] == symbol
                for r in losers),
        }

    # ── whole compact dump (raw reference) ──
    source["_meta"] = {
        "data_sources": [
            "compiled.json (broker_holdings, financials, market_snapshot, "
            "week_52_high_low, promoter_lock, accumulation, distribution)",
            "broker_holding_changes_compact.json",
            "broker_picks_compact.json",
            "price_performance_compact.json",
            "gainer_loser_compact.json",
        ],
        "enriched_at": datetime.now().isoformat(),
    }

    return source


def enrich(compiled: dict, watchlist_data: dict, date_str: str) -> dict:
    """
    Attaches full source data to each stock in the AI watchlist response.

    Parameters:
        compiled: The full compiled.json dict
        watchlist_data: Parsed AI response with "watchlist" and "sell_list"
        date_str: Analysis date for loading compact files from disk

    Returns:
        Enriched dict ready for JSON serialization.
    """
    market_data = compiled.get("market_data") or {}
    meta = compiled.get("meta") or {}

    buy = watchlist_data.get("watchlist") or []
    sell = watchlist_data.get("sell_list") or []

    enriched_buy = []
    for item in buy:
        sym = item.get("symbol")
        if sym:
            item["_source_data"] = _lookup_source(sym, market_data, date_str)
        enriched_buy.append(item)

    enriched_sell = []
    for item in sell:
        sym = item.get("symbol")
        if sym:
            item["_source_data"] = _lookup_source(sym, market_data, date_str)
        enriched_sell.append(item)

    return {
        "meta": {
            "analysis_date": meta.get("date"),
            "nepse_index": market_data.get("nepse_index"),
            "nepse_change_pct": market_data.get("nepse_change_pct"),
            "nepse_change_pts": market_data.get("nepse_change_pts"),
            "generated_at": datetime.now().isoformat(),
            "source": "AI analysis enriched with compiled + compact source data.",
        },
        "ai_analysis": {
            "market_comment": watchlist_data.get("market_comment", ""),
            "sector_sentiment": watchlist_data.get("sector_sentiment", {}),
            "deep_dive_report": watchlist_data.get("deep_dive_report", ""),
            "buy": enriched_buy,
            "sell": enriched_sell,
        },
    }


def save_enriched(compiled: dict, watchlist_data: dict, date_str: str) -> Path:
    """
    Saves the enriched watchlist to output/enriched/watchlist_{date}.json.

    Returns the output path.
    """
    enriched = enrich(compiled, watchlist_data, date_str)
    enriched_dir = config.OUTPUT_DIR / "enriched"
    enriched_dir.mkdir(parents=True, exist_ok=True)
    path = enriched_dir / f"watchlist_{date_str}.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(enriched, f, indent=2, ensure_ascii=False)
    logger.info(f"[enricher] Enriched watchlist saved → enriched/{path.name}")
    return path
