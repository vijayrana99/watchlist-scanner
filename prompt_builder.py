"""
prompt_builder.py - Constructs the AI prompt payload.

Rules:
  - Build JSON input matching the system prompt's expected schema.
  - All data must be extracted from the pipeline—not guessed.
  - If a field is unavailable, use null—never fabricate values.
"""
import json
import os
from typing import Optional

from scorer import StockScore
import config
import logger

from system_prompt import SYSTEM_PROMPT, BUY_SYSTEM_PROMPT  # noqa: E402



def build_payload(
    analysis_date: str,
    nepse_index: Optional[float],
    nepse_change_pct: Optional[float],
    buy_candidates: list,
    sell_candidates: list,
    caution_symbols: list,
    accum_today: dict,
    accum_1w: dict,
    accum_2w: dict,
    dist_today: dict,
    dist_1w: dict,
    dist_2w: dict,
    market_summary_by_symbol: dict,
    history_by_symbol: dict,
    financials_by_symbol: dict,
    w52_by_symbol: dict,
    supply_events_by_symbol: dict,
    sector_by_symbol: dict,
    top_gainers: list,
    top_losers: list,
    top_volume: list,
    home_summary: dict,
    broker_registry: dict,
    dividend_history: list = None,
    promoter_lock: list = None,
    broker_holding_changes: dict = None,
    price_performance: dict = None,
    financial_statements: dict = None,
    broker_flips: list = None,
) -> tuple:
    """
    Builds the system prompt string and user message JSON string for OpenRouter.

    Returns:
        Tuple of (system_prompt_str, user_message_json_str)
    """

    def broker_label(bid: str) -> str:
        return broker_registry.get(str(bid), f"Broker {bid}")

    def _format_flow(symbol: str, flow_data: dict, broker_reg: dict) -> str:
        entries = []
        for broker_id, stock_list in flow_data.items():
            if not isinstance(stock_list, list):
                continue
            for entry in stock_list:
                if entry.get("broker") == symbol:
                    percent = str(entry.get("percent") or "").replace(" ", "")
                    entries.append(f"{broker_id}:{entry.get('qty', '')}:{percent}")
        return ",".join(entries)

    def _format_dividends_symbol(symbol: str, div_hist: list = None) -> str:
        if not div_hist:
            return None
        items = []
        for entry in div_hist:
            if entry.get("symbol") == symbol:
                items.append(
                    f"{entry.get('fiscal_year', '')}:{entry.get('bonus', '')}:{entry.get('cash', '')}:{entry.get('total', '')}"
                )
        return ";".join(items) if items else None

    caution_set = set(caution_symbols)

    # --- 1. accumulation_candidates ---
    accumulation_candidates = []
    for score in buy_candidates:
        if score.symbol in caution_set and score not in caution_symbols:
            continue
        sym = score.symbol
        mkt = market_summary_by_symbol.get(sym, {})
        fin = financials_by_symbol.get(sym, {})
        w52 = w52_by_symbol.get(sym)
        perf = (price_performance or {}).get(sym, {})
        events = supply_events_by_symbol.get(sym, {}).get("events", [])

        accum_today_str = _format_flow(sym, accum_today, broker_registry)
        accum_1w_str = _format_flow(sym, accum_1w, broker_registry)
        accum_2w_str = _format_flow(sym, accum_2w, broker_registry)

        entry = {
            "symbol": sym,
            "score": score.score,
            "sector": sector_by_symbol.get(sym),
            "ltp": mkt.get("ltp"),
            "chg_pct": mkt.get("change_pct"),
            "volume": mkt.get("volume"),
            "buyer_count_today": score.broker_count_buying,
            "accum_today": accum_today_str or None,
            "accum_1w": accum_1w_str or None,
            "accum_2w": accum_2w_str or None,
            "prev_session": history_by_symbol.get(sym, {}).get("in_previous_session"),
            "sessions_5": history_by_symbol.get(sym, {}).get("sessions_in_last_5"),
            "dist_52w_high_pct": w52.get("dist_high_pct") if w52 else None,
            "eps": fin.get("eps") if isinstance(fin, dict) else None,
            "pe": fin.get("pe") if isinstance(fin, dict) else None,
            "book_value": fin.get("book_value") if isinstance(fin, dict) else None,
            "roe": fin.get("roe") if isinstance(fin, dict) else None,
            "market_cap": fin.get("market_cap") if isinstance(fin, dict) else None,
            "dividend_history_fiscal_years": _format_dividends_symbol(sym, dividend_history),
            "events": events if events else None,
            "score_breakdown": score.breakdown if hasattr(score, "breakdown") else None,
        }
        accumulation_candidates.append(entry)

    # Detect duplicate accumulation strings across symbols (prompt_builder data bug check)
    accum_today_map: dict[str, str] = {}
    for candidate in accumulation_candidates:
        accum = candidate.get("accum_today")
        if accum and accum in accum_today_map:
            logger.error(
                f"[prompt_builder] DUPLICATE accum_today: {candidate['symbol']} has "
                f"same accum string as {accum_today_map[accum]}: {accum[:80]}..."
            )
        elif accum:
            accum_today_map[accum] = candidate["symbol"]

    # --- 2. sell_candidates_summary ---
    sell_candidates_summary = []
    for score in sell_candidates:
        sym = score.symbol
        entry = {
            "symbol": sym,
            "score": score.score,
            "seller_count_today": score.broker_count_selling,
            "dist_today": score.in_dist_today,
            "dist_1w": score.in_dist_1w,
            "dist_2w": score.in_dist_2w,
            "score_breakdown": score.breakdown if hasattr(score, "breakdown") else None,
        }
        sell_candidates_summary.append(entry)

    # --- 3. broker_picks ---
    broker_picks = {}
    raw_broker_picks = (home_summary or {}).get("broker_picks", {})
    if isinstance(raw_broker_picks, dict):
        broker_picks = raw_broker_picks

    # --- 4. dividend_history ---
    dividend_list = dividend_history if dividend_history else []

    # --- 5. market_summary ---
    # top_volume may be compact {_s, data} or legacy [dict, ...]
    if isinstance(top_volume, dict) and "data" in top_volume:
        # compact format: convert arrays to dicts for AI compatibility
        tv_schema = top_volume.get("schema", [])
        volume_list = [
            dict(zip(tv_schema, row))
            for row in top_volume.get("data", [])
            if isinstance(row, list)
        ]
        # Map compact names → legacy dict keys expected by system prompt
        _field_map = {"last_price": "ltp", "turnover": "turn_over_sum"}
        for item in volume_list:
            for old_k, new_k in _field_map.items():
                if old_k in item:
                    item[new_k] = item.pop(old_k)
    elif isinstance(top_volume, list):
        volume_list = top_volume
    else:
        volume_list = []

    market_context = {}
    if nepse_index is not None:
        market_context["nepse_index"] = nepse_index
    if nepse_change_pct is not None:
        market_context["nepse_change_pct"] = nepse_change_pct

    user_message = {
        "analysis_date": analysis_date,
        "market_context": market_context,
        "caution_symbols": list(caution_symbols),
        "accumulation_candidates": accumulation_candidates,
        "sell_candidates_summary": sell_candidates_summary,
        "broker_picks": broker_picks,
        "broker_flips": broker_flips or [],
        "dividend_history": dividend_list,
        "top_volume": volume_list,
        "market_summary": home_summary or {},
    }

    flip_count = len(broker_flips or [])
    if flip_count:
        logger.info(f"[prompt_builder] broker_flips in payload: {flip_count} flips")

    user_message_json = json.dumps(user_message, ensure_ascii=False, default=str)

    prompt_chars = len(BUY_SYSTEM_PROMPT) + len(user_message_json)
    est_tokens = prompt_chars // 3
    logger.info(f"[call_b] prompt chars: {prompt_chars}, est tokens: ~{est_tokens}")

    return BUY_SYSTEM_PROMPT, user_message_json


SELL_CAUTION_SYSTEM_PROMPT = """\
You are a NEPSE sell/caution classifier. Output ONLY valid JSON.

Input: sell_candidates_summary[] (scored distribution candidates) and
       caution_symbols[] (pre-flagged conflicted stocks).

OUTPUT ORDER (MANDATORY):
1. excluded_caution_stocks[] — ALL caution_symbols, ranked by sell_score desc
2. sell_list[] — ALL pure sell candidates NOT in caution_symbols

sell_list format (SHORT — 8 fields):
{
  "rank": 1,
  "symbol": "SKHEL",
  "trend": "Distributing",
  "confidence": "High|Medium|Low",
  "risk_flags": ["distribution_today", ...],
  "reason": "1 sentence",
  "scoring": {"sell_score": N, "score_breakdown": {}, "seller_count_today": N,
              "dist_today": bool, "dist_1w": bool, "dist_2w": bool},
  "price": {"ltp": null, "percent_change": null},
  "dividend_history": []
}

CRITICAL: Never return empty sell_list[] if pure sell candidates exist.
CRITICAL: Output excluded_caution_stocks[] FIRST, sell_list[] SECOND.
No markdown fences. No preamble. Only the JSON object.
"""


def build_sell_caution_payload(
    analysis_date: str,
    sell_candidates: list,
    caution_symbols: list,
    dividend_history: list = None,
):
    sell_summary = []
    for s in sell_candidates:
        sym = s.symbol if hasattr(s, "symbol") else s.get("symbol", "")
        entry = {
            "symbol": sym,
            "score": s.score if hasattr(s, "score") else s.get("score", 0),
            "seller_count_today": s.broker_count_selling if hasattr(s, "broker_count_selling") else s.get("seller_count_today", 0),
            "dist_today": s.in_dist_today if hasattr(s, "in_dist_today") else s.get("dist_today", False),
            "dist_1w": s.in_dist_1w if hasattr(s, "in_dist_1w") else s.get("dist_1w", False),
            "dist_2w": s.in_dist_2w if hasattr(s, "in_dist_2w") else s.get("dist_2w", False),
            "score_breakdown": s.breakdown if hasattr(s, "breakdown") else s.get("score_breakdown", {}),
        }
        sell_summary.append(entry)

    user_message = {
        "analysis_date": analysis_date,
        "caution_symbols": list(caution_symbols),
        "sell_candidates_summary": sell_summary,
        "dividend_history": dividend_history or [],
    }

    return SELL_CAUTION_SYSTEM_PROMPT, json.dumps(user_message, ensure_ascii=False, default=str)