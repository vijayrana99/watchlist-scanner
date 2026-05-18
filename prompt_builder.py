"""
prompt_builder.py - Constructs the AI prompt payload.
Sends top 20 turnover stocks with full broker flow + fundamentals for AI ranking.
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
    accumulation_today: dict,
    accumulation_1_week: dict,
    accumulation_2_week: dict,
    distribution_today: dict,
    distribution_1_week: dict,
    distribution_2_week: dict,
    broker_holdings: dict,
    sector_by_symbol: dict,
    financials_by_symbol: dict,
    week_52_high_low: dict,
    price_performance: dict = None,
    broker_holding_changes: dict = None,
    promoter_lock: dict = None,
    financial_statements: dict = None,
) -> tuple:
    """Builds system prompt + user message. Returns (system_prompt_str, user_message_json_str)."""

    def _w52_lookup(sym: str) -> dict | None:
        if isinstance(week_52_high_low, dict) and "data" in week_52_high_low:
            for r in week_52_high_low.get("data", []):
                if isinstance(r, list) and r[0] == sym:
                    return {"high": r[1], "low": r[2], "dist_high_pct": r[3]}
            return None
        return (week_52_high_low or {}).get(sym)

    def _extract_pp(perf_data: dict) -> dict:
        """Extract returns from price_performance compact {meta: {schema, ...}, ...}."""
        if not isinstance(perf_data, dict):
            return {}
        schema = (perf_data.get("meta") or {}).get("schema", [])
        data = perf_data.get("monthly_trend") or perf_data.get("data", [])
        if not data or not isinstance(data, list) or not schema:
            return {}
        latest = data[0] if isinstance(data[0], list) else {}
        if isinstance(latest, list):
            return {schema[i]: latest[i] for i in range(min(len(schema), len(latest)))}
        return latest

    def _parse_financials(fs_data: list) -> dict:
        """Convert compact financials [[fy, fy_val, sector, particular, value], ...] to key-value."""
        if not isinstance(fs_data, list):
            return {}
        result = {}
        for row in fs_data:
            if isinstance(row, list) and len(row) >= 5:
                result[row[3]] = row[4]  # particular → value
        return result

    def _accum_groups(sym: str, data: dict) -> list:
        """Extract broker IDs accumulating this symbol from {broker_id: [[sym, qty, pct], ...]}."""
        groups = []
        if not isinstance(data, dict):
            return groups
        for broker_id, entries in data.items():
            if broker_id == "schema":
                continue
            if not isinstance(entries, list):
                continue
            for e in entries:
                if isinstance(e, list) and len(e) >= 1 and e[0] == sym:
                    groups.append(broker_id)
                    break
        return groups[:5]

    def _bh_extract(sym: str, bh_data: dict) -> dict | None:
        """Extract broker_holdings per-range detail for a symbol."""
        if not isinstance(bh_data, dict):
            return None
        ranges = bh_data.get(sym, {})
        if not isinstance(ranges, dict):
            return None
        result = {}
        for rng_key in ("week", "month", "3_month", "1_year"):
            rng_data = ranges.get(rng_key)
            if isinstance(rng_data, dict):
                rows = rng_data.get("ranges", rng_data.get(rng_key, []))
                if isinstance(rows, list):
                    result[rng_key] = rows[:10]  # top 10 brokers per range
        return result if result else None

    def _home_summary_readable(hs: dict) -> dict:
        """Make home_summary compact readable: {today: [{symbol, price, chg, turnover}, ...]}."""
        if not isinstance(hs, dict):
            return {}
        result = {}
        schema = hs.get("schema", {})
        for period in ("today", "weekly", "monthly"):
            data = hs.get(period, [])
            if not isinstance(data, list):
                continue
            period_schema = schema.get(period, [])
            if period_schema:
                result[period] = [dict(zip(period_schema, row)) for row in data[:20]
                                  if isinstance(row, list)]
        return result

    # Build stocks list
    stocks = []
    if isinstance(top_volume, dict):
        tv_data = top_volume.get("data", [])
    elif isinstance(top_volume, list):
        tv_data = [[r.get("symbol"), r.get("ltp"), r.get("percent_change"), r.get("turn_over_sum")]
                   for r in top_volume if isinstance(r, dict)]
    else:
        tv_data = []

    for rank, row in enumerate(tv_data, 1):
        if not isinstance(row, list) or len(row) < 4:
            continue
        sym = row[0]
        w52 = _w52_lookup(sym)
        fin = financials_by_symbol.get(sym, {})
        perf_raw = (price_performance or {}).get(sym, {})
        bhc = (broker_holding_changes or {}).get(sym, {})
        pl = None
        if isinstance(promoter_lock, dict) and "data" in promoter_lock:
            for r in promoter_lock.get("data", []):
                if isinstance(r, list) and r[0] == sym:
                    pl = {"end_of_lock_period": r[4], "close": r[9]}
                    if len(r) >= 5:
                        pl["promoter_holding_pct"] = r[3] if len(r) > 3 else None
                        pl["public_holding_pct"] = r[2] if len(r) > 2 else None
                    break
        fs_raw = (financial_statements or {}).get(sym)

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

        # Price performance — extract from compact
        pp = _extract_pp(perf_raw)
        if pp:
            entry["price_performance"] = pp

        # Broker holding changes — net flows per period
        if bhc:
            bhc_out = {}
            for pd in ("one_day", "one_week", "one_month", "six_month"):
                if pd not in bhc:
                    continue
                pd_data = bhc[pd]
                if isinstance(pd_data, dict) and "buy" in pd_data:
                    bhc_out[pd] = {"buy": pd_data.get("buy", [])[:5], "sell": pd_data.get("sell", [])[:5]}
                elif isinstance(pd_data, list):
                    buys = [[e["broker"], e["value"]] for e in pd_data[:5] if isinstance(e, dict)]
                    sells = []
                    asc_key = f"{pd}_asc"
                    if asc_key in bhc and isinstance(bhc[asc_key], list):
                        sells = [[e["broker"], e["value"]] for e in bhc[asc_key][:5] if isinstance(e, dict)]
                    bhc_out[pd] = {"buy": buys, "sell": sells}
            if bhc_out:
                entry["broker_holding_changes"] = bhc_out

        # Accumulation/distribution groups
        accum_groups = _accum_groups(sym, accumulation_today)
        if accum_groups:
            entry["accumulation_groups_today"] = accum_groups
        accum_1w = _accum_groups(sym, accumulation_1_week)
        if accum_1w:
            entry["accumulation_groups_1w"] = accum_1w
        accum_2w = _accum_groups(sym, accumulation_2_week)
        if accum_2w:
            entry["accumulation_groups_2w"] = accum_2w
        dist_groups = _accum_groups(sym, distribution_today)
        if dist_groups:
            entry["distribution_groups_today"] = dist_groups
        dist_1w = _accum_groups(sym, distribution_1_week)
        if dist_1w:
            entry["distribution_groups_1w"] = dist_1w
        dist_2w = _accum_groups(sym, distribution_2_week)
        if dist_2w:
            entry["distribution_groups_2w"] = dist_2w

        # Broker holdings detail
        bh_detail = _bh_extract(sym, broker_holdings)
        if bh_detail:
            entry["broker_holdings"] = bh_detail

        # Promoter lock
        if pl:
            entry["promoter_lock"] = pl

        # Financial statements
        if fs_raw:
            entry["financial_statements"] = _parse_financials(fs_raw)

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
        "home_summary": _home_summary_readable(home_summary),
    }

    user_message_json = json.dumps(user_message, ensure_ascii=False, default=str)

    prompt_chars = len(SYSTEM_PROMPT) + len(user_message_json)
    est_tokens = prompt_chars // 3
    logger.info(f"[prompt_builder] prompt chars: {prompt_chars}, est tokens: ~{est_tokens}")
    logger.info(f"[prompt_builder] stocks in payload: {len(stocks)}")

    return SYSTEM_PROMPT, user_message_json
