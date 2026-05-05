"""
prompt_builder.py - Constructs the AI prompt payload.

Rules:
  - Only include fields that are documented here.
  - Never send raw API responses directly to the AI.
  - All data must be summarised and structured.
  - If a data field is unavailable, use null - never guess.
"""
from typing import Optional

from scorer import StockScore
import config
import logger


SYSTEM_PROMPT = (
    "You are a NEPSE stock market analyst specialising in broker flow analysis.\n\n"
    "Your job is to review pre-filtered broker accumulation and distribution data "
    "and return a ranked buy watchlist and sell watchlist.\n\n"
    "You will receive data for up to 60 candidate stocks. Each stock has:\n"
    "- Broker accumulation/distribution data across today, 1 week, 2 weeks\n"
    "- Market summary (LTP, volume, buy/sell qty, change) if available\n"
    "- Historical signal (did it appear previously? is the signal strengthening?)\n"
    "- Sector classification if available\n"
    "- 52-week high/low position if available\n"
    "- Financial snapshot (EPS, PE, book value, ROE, market cap) if available\n"
    "- Price performance (today, 1W, 1M, 3M, 6M, 1Y returns) if available\n"
    "- Financial statement highlights (net profit, revenue, etc.) if available\n"
    "- Dividend history (bonus, cash, payout ratio over last 10 years) if available\n"
    "- Upcoming corporate events if any\n\n"
    "RANKING RULES FOR BUY WATCHLIST:\n"
    "- Prefer stocks with accumulation across all 3 timeframes (today + 1W + 2W)\n"
    "- Prefer stocks where 2+ different brokers are accumulating (not just one)\n"
    "- Prefer stocks where the signal is strengthening vs last session\n"
    "- Prefer stocks with good volume confirming the accumulation\n"
    "- Prefer stocks not already extended (more than 5% below 52-week high is safer)\n"
    "- Prefer stocks with solid fundamentals (positive EPS, reasonable PE) and consistent dividend history if data available\n"
    "- Consider price performance trends (positive 1M/3M/6M returns reinforcing the signal)\n"
    "- Demote stocks with supply events within 15 days\n"
    "- Demote stocks where the same broker appears in both buy and sell lists\n\n"
    "RANKING RULES FOR SELL WATCHLIST:\n"
    "- Prefer stocks with distribution across all 3 timeframes\n"
    "- Prefer stocks where 2+ brokers are distributing\n"
    "- Prefer stocks with weakening buy signals vs previous sessions\n"
    "- Prefer stocks with supply events within 30 days\n"
    "- Prefer stocks with poor fundamentals if data available\n\n"
    "CAUTION FLAGS:\n"
    "- If a stock appears strongly in both buy and sell data: flag as CAUTION\n"
    "- Do not include CAUTION stocks in either watchlist\n\n"
    "DATA AVAILABILITY NOTE:\n"
    "- Some fields may be null. This means data is not yet available, not that the value is zero.\n"
    "- Do not penalise stocks for missing data fields.\n"
    "- Do not assume any value for null fields.\n\n"
    "INPUT FORMAT:\n"
    "- The user message is compact TOON-like text, not JSON.\n"
    "- Accumulation rows keep today, 1 week, and 2 week data separate.\n"
    "- Broker flow cells use broker_id:qty:percent format (e.g., 34:50000:2.5%). Empty cells mean no data.\n"
    "- Distribution is intentionally limited in this pass; use caution_symbols "
    "to avoid conflicted buy picks.\n\n"
    "COLUMN DESCRIPTIONS (accumulation_candidates table):\n"
    "  symbol: stock ticker\n"
    "  score: pre-filter score (higher = stronger buy signal)\n"
    "  sector: industry sector (e.g., Commercial Bank, Hydro Power)\n"
    "  ltp: last traded price (NPR)\n"
    "  chg_pct: daily change percent (may be empty if unavailable)\n"
    "  volume: trading volume (may be empty if unavailable)\n"
    "  buyer_count_today: number of distinct brokers buying today\n"
    "  accum_today: broker accumulation today (broker_id:qty:percent, comma-separated)\n"
    "  accum_1w: broker accumulation over 1 week (same format)\n"
    "  accum_2w: broker accumulation over 2 weeks (same format)\n"
    "  top_volume: 1 if stock is in top volume list, else 0\n"
    "  top_gainer: 1 if stock is a top gainer, else 0\n"
    "  prev_session: 1 if stock appeared in previous session, else 0\n"
    "  sessions_5: number of sessions this stock appeared in last 5 (0-5)\n"
    "  dist_52w_high_pct: percent below 52-week high (null if unavailable)\n"
    "  eps: earnings per share (null if unavailable)\n"
    "  pe: price-to-earnings ratio (null if unavailable)\n"
    "  book_value: book value per share (null if unavailable)\n"
    "  roe: return on equity percent (null if unavailable)\n"
    "  market_cap: market capitalisation (null if unavailable)\n"
    "  dividend_history: fiscal_year:bonus: cash:total, semicolon-separated per year\n"
    "  promoter_lock: promoter lock-in end date (YYYY-MM-DD) if stock is locked\n"
    "  holding_changes: dealer holding changes (B{id}:+{gain}|B{id}:{loss})\n"
    "  events: upcoming corporate events or dates\n"
    "  financial_highlights: key financial metrics (Particular=Value(FiscalYear))\n"
    "  today_return: percent return today\n"
    "  1w_return: percent return over 1 week\n"
    "  1m_return: percent return over 1 month\n"
    "  3m_return: percent return over 3 months\n"
    "  6m_return: percent return over 6 months\n"
    "  1y_return: percent return over 1 year\n"
    "  score_breakdown: individual scoring components (rule=points, comma-separated)\n\n"
    "SELL CANDIDATES SUMMARY COLUMNS:\n"
    "  dist_today/dist_1w/dist_2w: presence flags (1 = has distribution data)\n"
    "  seller_count_today: number of distinct brokers selling today\n\n"
    "COLUMN DESCRIPTIONS (accumulation_candidates table):\n"
    "  symbol: stock ticker\n"
    "  score: pre-filter score (higher = stronger buy signal)\n"
    "  sector: industry sector (e.g., Commercial Bank, Hydro Power)\n"
    "  ltp: last traded price (NPR)\n"
    "  chg_pct: daily change percent (may be empty if unavailable)\n"
    "  volume: trading volume (may be empty if unavailable)\n"
    "  buyer_count_today: number of distinct brokers buying today\n"
    "  accum_today: broker accumulation today (broker_id:qty:percent, comma-separated)\n"
    "  accum_1w: broker accumulation over 1 week (same format)\n"
    "  accum_2w: broker accumulation over 2 weeks (same format)\n"
    "  top_volume: 1 if stock is in top volume list, else 0\n"
    "  top_gainer: 1 if stock is a top gainer, else 0\n"
    "  prev_session: 1 if stock appeared in previous session, else 0\n"
    "  sessions_5: number of sessions this stock appeared in last 5 (0-5)\n"
    "  dist_52w_high_pct: percent below 52-week high (null if unavailable)\n"
    "  eps: earnings per share (null if unavailable)\n"
    "  pe: price-to-earnings ratio (null if unavailable)\n"
    "  book_value: book value per share (null if unavailable)\n"
    "  roe: return on equity percent (null if unavailable)\n"
    "  market_cap: market capitalisation (null if unavailable)\n"
    "  dividend_history: fiscal_year:bonus: cash:total, semicolon-separated per year\n"
    "  promoter_lock: promoter lock-in end date (YYYY-MM-DD) if stock is locked\n"
    "  holding_changes: dealer holding changes (B{id}:+{gain}|B{id}:{loss})\n"
    "  events: upcoming corporate events or dates\n"
    "  financial_highlights: key financial metrics (Particular=Value(FiscalYear))\n"
    "  today_return: percent return today\n"
    "  1w_return: percent return over 1 week\n"
    "  1m_return: percent return over 1 month\n"
    "  3m_return: percent return over 3 months\n"
    "  6m_return: percent return over 6 months\n"
    "  1y_return: percent return over 1 year\n"
    "  score_breakdown: individual scoring components (rule=points, comma-separated)\n\n"
    "SELL CANDIDATES SUMMARY COLUMNS:\n"
    "  dist_today/dist_1w/dist_2w: presence flags (1 = has distribution data)\n"
    "  seller_count_today: number of distinct brokers selling today\n\n"
    "OUTPUT FORMAT:\n"
    "Return ONLY valid JSON. No preamble, no markdown fences, no text outside the JSON.\n"
    "The response must start with { and end with }.\n\n"
    "REQUIRED SCHEMA:\n"
    "{\n"
    '  "analysis_date": "YYYY-MM-DD",\n'
    '  "market_summary": "1-2 sentence overall market commentary",\n'
    '  "buy_watchlist": [\n'
    "    {\n"
    '      "rank": 1,\n'
    '      "symbol": "TICKER",\n'
    '      "ltp": 0.0,\n'
    '      "confidence": "High|Medium|Low",\n'
    '      "signal_trend": "Strengthening|Stable|Weakening|New",\n'
    '      "reason": "2-3 sentences of analyst reasoning",\n'
    '      "key_brokers": ["broker_name_or_id"],\n'
    '      "risk_flags": []\n'
    "    }\n"
    "  ],\n"
    '  "sell_watchlist": [\n'
    "    {\n"
    '      "rank": 1,\n'
    '      "symbol": "TICKER",\n'
    '      "ltp": 0.0,\n'
    '      "confidence": "High|Medium|Low",\n'
    '      "signal_trend": "Strengthening|Stable|Weakening|New",\n'
    '      "reason": "2-3 sentences of analyst reasoning",\n'
    '      "key_brokers": ["broker_name_or_id"],\n'
    '      "risk_flags": []\n'
    "    }\n"
    "  ],\n"
    '  "caution_stocks": [\n'
    "    {\n"
    '      "symbol": "TICKER",\n'
    '      "reason": "Why this stock is flagged as conflicted"\n'
    "    }\n"
    "  ],\n"
    '  "sector_note": "Optional 1 sentence about sector rotation if notable"\n'
    "}\n\n"
    f"Return no more than {config.WATCHLIST_SIZE} stocks in each watchlist.\n"
)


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
    dealer_cumulative: dict = None,
    price_performance: dict = None,
    financial_statements: dict = None,
) -> tuple:
    """
    Builds the system prompt string and user message JSON string for OpenAI.

    Returns:
        Tuple of (system_prompt_str, user_message_toon_str)
    """

    def broker_label(bid: str) -> str:
        return broker_registry.get(str(bid), f"Broker {bid}")

    # Group dividend history by symbol
    dividend_by_symbol = {}
    if dividend_history:
        for entry in dividend_history:
            sym = entry.get("symbol")
            if sym:
                if sym not in dividend_by_symbol:
                    dividend_by_symbol[sym] = []
                dividend_by_symbol[sym].append(entry)

    # Group promoter lock by symbol
    lock_by_symbol = {}
    if promoter_lock:
        for entry in promoter_lock:
            sym = entry.get("symbol")
            if sym:
                # Store the most relevant lock date (or just the first one found)
                lock_by_symbol[sym] = entry.get("end_of_lock_period")

    # Build dealer cumulative top-5 rises/falls per symbol
    # Response: {symbol: {timeframe: [{broker, value}]}} where positive=rise, negative=fall
    dealer_by_symbol: dict = {}
    if dealer_cumulative:
        for sym, payload in dealer_cumulative.items():
            entries = []
            if isinstance(payload, list):
                entries = payload
            elif isinstance(payload, dict):
                # Unwrap the outer symbol key if present
                inner = payload.get(sym, payload)
                if isinstance(inner, list):
                    entries = inner
                elif isinstance(inner, dict):
                    # Combine entries from one_day (rises) and one_day_asc (falls)
                    for key in ("one_day", "one_day_asc"):
                        if isinstance(inner.get(key), list):
                            entries.extend(inner[key])
            if not entries:
                continue
            rises = sorted(
                [e for e in entries if isinstance(e, dict) and (e.get("value") or 0) > 0],
                key=lambda x: x.get("value", 0),
                reverse=True,
            )[:5]
            falls = sorted(
                [e for e in entries if isinstance(e, dict) and (e.get("value") or 0) < 0],
                key=lambda x: x.get("value", 0),
            )[:5]
            dealer_by_symbol[sym] = {"rises": rises, "falls": falls}
            logger.debug(
                f"Dealer changes for {sym}: "
                f"{len(rises)} rise(s), {len(falls)} fall(s) "
                f"(extracted from {len(entries)} total entry/entries)"
            )

    def get_flow_for_symbol(symbol: str, flow_data: dict) -> list:
        entries = []
        for broker_id, stock_list in flow_data.items():
            if not isinstance(stock_list, list):
                continue
            for entry in stock_list:
                if entry.get("broker") == symbol:
                    entries.append({
                        "broker_id": str(broker_id),
                        "broker_name": broker_label(broker_id),
                        "qty": entry.get("qty"),
                        "percent": entry.get("percent"),
                    })
        return entries

    def format_value(value) -> str:
        if value is None:
            return ""
        if isinstance(value, bool):
            return "1" if value else "0"
        return str(value).replace("|", "/").replace("\n", " ")

    def format_list(values: list) -> str:
        return ",".join(format_value(value) for value in values)

    def format_flow(entries: list) -> str:
        flow_items = []
        for entry in entries:
            percent = str(entry.get("percent") or "").replace(" ", "")
            flow_items.append(
                ":".join([
                    format_value(entry.get("broker_id")),
                    format_value(entry.get("qty")),
                    format_value(percent),
                ])
            )
        return ",".join(flow_items)

    def format_dividends(entries: list) -> str:
        if not entries:
            return ""
        items = []
        for entry in entries:
            items.append(
                ":".join([
                    format_value(entry.get("fiscal_year")),
                    format_value(entry.get("bonus")),
                    format_value(entry.get("cash")),
                    format_value(entry.get("total")),
                ])
            )
        return ",".join(items)

    def format_dealer_changes(sym: str) -> str:
        """Formats top-5 rises and top-5 falls as 'B{id}:+qty,...|B{id}:-qty,...'."""
        data = dealer_by_symbol.get(sym)
        if not data:
            return ""
        rise_parts = [
            f"B{e.get('broker')}:+{e.get('value')}"
            for e in data["rises"]
        ]
        fall_parts = [
            f"B{e.get('broker')}:{e.get('value')}"
            for e in data["falls"]
        ]
        parts = rise_parts + fall_parts
        return ",".join(parts)

    def format_breakdown(score: StockScore) -> str:
        return ",".join(
            f"{format_value(key)}={format_value(value)}"
            for key, value in sorted(score.breakdown.items())
        )

    def extract_financial_highlights(sym: str) -> str:
        """Extracts key financial metrics (latest fiscal year) for a symbol."""
        stmts = (financial_statements or {}).get(sym, [])
        if not stmts:
            return ""
        # Group by particular, find latest fiscal year value
        by_particular: dict = {}
        for item in stmts:
            p = item.get("particular", "")
            fy_label = item.get("fiscal_year", "")
            val = item.get("value", "0")
            # Track the most recent entry per particular
            # fiscal_year format like "082-083" — compare by first 2 digits
            if p not in by_particular or fy_label > by_particular[p].get("fy", ""):
                by_particular[p] = {"fy": fy_label, "value": val}
        # Format key highlights only
        key_particulars = [
            "NetProfit", "TotalRevenue", "EarningPerShare",
            "NetWorth", "TotalAssets", "TotalDeposits", "TotalLoans",
        ]
        parts = []
        for kp in key_particulars:
            entry = by_particular.get(kp)
            if entry:
                parts.append(f"{kp}={entry['value']}({entry['fy']})")
        return ",".join(parts)

    def build_accumulation_row(score: StockScore) -> list:
        sym = score.symbol
        mkt = market_summary_by_symbol.get(sym, {})
        hist = history_by_symbol.get(sym, {})
        fin = financials_by_symbol.get(sym)
        w52 = w52_by_symbol.get(sym)
        events = supply_events_by_symbol.get(sym, {}).get("events", [])
        sector = sector_by_symbol.get(sym)
        perf = (price_performance or {}).get(sym, {})

        return [
            sym,
            score.score,
            sector,
            mkt.get("ltp"),
            mkt.get("change_pct"),
            mkt.get("volume"),
            score.broker_count_buying,
            format_flow(get_flow_for_symbol(sym, accum_today)),
            format_flow(get_flow_for_symbol(sym, accum_1w)),
            format_flow(get_flow_for_symbol(sym, accum_2w)),
            score.in_top_volume,
            score.in_top_gainers,
            hist.get("in_previous_session"),
            hist.get("sessions_in_last_5"),
            w52.get("dist_high_pct") if w52 else None,
            fin.get("eps") if isinstance(fin, dict) else None,
            fin.get("pe") if isinstance(fin, dict) else None,
            fin.get("book_value") if isinstance(fin, dict) else None,
            fin.get("roe") if isinstance(fin, dict) else None,
            fin.get("market_cap") if isinstance(fin, dict) else None,
            format_dividends(dividend_by_symbol.get(sym, [])),
            lock_by_symbol.get(sym),
            format_dealer_changes(sym),
            format_list(events),
            extract_financial_highlights(sym),
            perf.get("today_return"),
            perf.get("one_week_return"),
            perf.get("one_month_return"),
            perf.get("three_month_return"),
            perf.get("six_month_return"),
            perf.get("one_year_return"),
            format_breakdown(score),
        ]

    def build_sell_summary_row(score: StockScore) -> list:
        return [
            score.symbol,
            score.score,
            score.broker_count_selling,
            score.in_dist_today,
            score.in_dist_1w,
            score.in_dist_2w,
            format_breakdown(score),
        ]

    caution_set = set(caution_symbols)
    accumulation_headers = [
        "symbol",
        "score",
        "sector",
        "ltp",
        "chg_pct",
        "volume",
        "buyer_count_today",
        "accum_today",
        "accum_1w",
        "accum_2w",
        "top_volume",
        "top_gainer",
        "prev_session",
        "sessions_5",
        "dist_52w_high_pct",
        "eps",
        "pe",
        "book_value",
        "roe",
        "market_cap",
        "dividend_history",
        "promoter_lock",
        "holding_changes",
        "events",
        "financial_highlights",
        "today_return",
        "1w_return",
        "1m_return",
        "3m_return",
        "6m_return",
        "1y_return",
        "score_breakdown",
    ]
    sell_summary_headers = [
        "symbol",
        "score",
        "seller_count_today",
        "dist_today",
        "dist_1w",
        "dist_2w",
        "score_breakdown",
    ]

    accumulation_rows = [
        build_accumulation_row(s) for s in buy_candidates
        if s.symbol not in caution_set
    ]
    sell_summary_rows = [
        build_sell_summary_row(s) for s in sell_candidates
        if s.symbol not in caution_set
    ]

    lines = [
        "format: toon",
        f"analysis_date: {analysis_date}",
        "market_context:",
        f"  nepse_index: {format_value(nepse_index)}",
        f"  nepse_change_pct: {format_value(nepse_change_pct)}",
        f"watchlist_size: {config.WATCHLIST_SIZE}",
        f"caution_symbols: {format_list(caution_symbols)}",
        "",
        "accumulation_candidates:",
        "|".join(accumulation_headers),
    ]

    for row in accumulation_rows:
        lines.append("|".join(format_value(value) for value in row))

    lines.extend([
        "",
        "sell_candidates_summary:",
        "|".join(sell_summary_headers),
    ])

    for row in sell_summary_rows:
        lines.append("|".join(format_value(value) for value in row))

    if top_gainers:
        lines.append("")
        lines.append(f"top_gainers: {format_list(top_gainers[:20])}")
    if top_losers:
        lines.append("")
        lines.append(f"top_losers: {format_list(top_losers[:20])}")
    if top_volume:
        lines.append("")
        lines.append(f"top_volume: {format_list(top_volume[:20])}")

    if home_summary:
        lines.append("")
        lines.append("market_trends:")
        for cat, stocks in home_summary.items():
            if stocks:
                # Format as symbol:change% or just symbol depending on data
                stock_strings = []
                for s in stocks:
                    sym = s.get("symbol")
                    chg = s.get("pc") or s.get("turn_over_sum") or s.get("turnover")
                    if chg:
                        stock_strings.append(f"{sym}:{chg}")
                    else:
                        stock_strings.append(sym)
                lines.append(f"  {cat}: {','.join(stock_strings)}")

    lines.extend([
        "",
        "instructions:",
        f"  return_top_buy: {config.WATCHLIST_SIZE}",
        f"  return_top_sell: {config.WATCHLIST_SIZE}",
        "  caution_stocks_only: true",
        "  focus: accumulation candidates are finalized first; distribution is summary-only",
    ])

    return SYSTEM_PROMPT, "\n".join(lines)
