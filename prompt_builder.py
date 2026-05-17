"""
prompt_builder.py - Constructs the AI prompt payload.
Sends top 20 turnover stocks with their data for AI ranking.
"""

import json
from typing import Optional

import logger
from system_prompt import SYSTEM_PROMPT


def build_payload(
    analysis_date: str,
    nepse_index: Optional[float],
    nepse_change_pct: Optional[float],
    top_volume: dict,
    home_summary: dict,
    sector_by_symbol: dict,
    financials_by_symbol: dict,
    week_52_high_low: dict,
    price_performance: dict = None,
    broker_holding_changes: dict = None,
    promoter_lock: dict = None,
    financial_statements: dict = None,
) -> tuple:
    """
    Builds system prompt + user message with top turnover stocks for AI ranking.
    Returns (system_prompt_str, user_message_json_str).
    """

    def _w52_lookup(sym: str) -> dict | None:
        if isinstance(week_52_high_low, dict) and "data" in week_52_high_low:
            for r in week_52_high_low.get("data", []):
                if isinstance(r, list) and r[0] == sym:
                    return {"high": r[1], "low": r[2], "dist_high_pct": r[3]}
            return None
        return (week_52_high_low or {}).get(sym)

    # Build stocks list from top_volume
    stocks = []
    tv_data = top_volume.get("data", []) if isinstance(top_volume, dict) else []
    for rank, row in enumerate(tv_data, 1):
        if not isinstance(row, list) or len(row) < 4:
            continue
        sym = row[0]
        w52 = _w52_lookup(sym)
        fin = financials_by_symbol.get(sym, {})
        perf = (price_performance or {}).get(sym, {})
        bhc = (broker_holding_changes or {}).get(sym, {})
        pl = None
        if isinstance(promoter_lock, dict) and "data" in promoter_lock:
            for r in promoter_lock.get("data", []):
                if isinstance(r, list) and r[0] == sym:
                    pl = {"end_of_lock_period": r[4], "close": r[9]}
                    break
        fs = (financial_statements or {}).get(sym)

        entry = {
            "symbol": sym,
            "turnover_rank": rank,
            "last_price": row[1],
            "percent_change": row[2],
            "turnover": row[3],
            "sector": sector_by_symbol.get(sym),
            "eps": fin.get("eps") if isinstance(fin, dict) else None,
            "pe": fin.get("pe") if isinstance(fin, dict) else None,
            "book_value": fin.get("book_value") if isinstance(fin, dict) else None,
            "roe": fin.get("roe") if isinstance(fin, dict) else None,
            "market_cap": fin.get("market_cap") if isinstance(fin, dict) else None,
        }
        if w52:
            entry["week_52_high"] = w52.get("high")
            entry["week_52_low"] = w52.get("low")
            entry["dist_52w_high_pct"] = w52.get("dist_high_pct")
        if perf:
            entry["price_performance"] = perf
        if bhc:
            entry["broker_holding_changes"] = {
                pd: {"top_buyers": bhc[pd].get("buy", [])[:3],
                     "top_sellers": bhc[pd].get("sell", [])[:3]}
                for pd in bhc if pd != "schema" and isinstance(bhc[pd], dict)
            }
        if pl:
            entry["promoter_lock"] = pl
        if fs:
            entry["financial_statements"] = fs[:20] if len(fs) > 20 else fs
        stocks.append(entry)

    market_context = {}
    if nepse_index is not None:
        market_context["nepse_index"] = nepse_index
    if nepse_change_pct is not None:
        market_context["nepse_change_pct"] = nepse_change_pct

    user_message = {
        "analysis_date": analysis_date,
        "market_context": market_context,
        "stocks": stocks,
        "home_summary": home_summary or {},
    }

    user_message_json = json.dumps(user_message, ensure_ascii=False, default=str)

    prompt_chars = len(SYSTEM_PROMPT) + len(user_message_json)
    est_tokens = prompt_chars // 3
    logger.info(f"[prompt_builder] prompt chars: {prompt_chars}, est tokens: ~{est_tokens}")
    logger.info(f"[prompt_builder] stocks in payload: {len(stocks)}")

    return SYSTEM_PROMPT, user_message_json
