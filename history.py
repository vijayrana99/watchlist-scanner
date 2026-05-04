"""
history.py - Historical session comparison engine.
Compares current candidate list against the last N sessions.

Signal trend labels:
  "Strengthening" - appeared in 4-5 of last 5 sessions
  "Stable"        - appeared in 2-3 of last 5 sessions
  "New"           - appeared in 0 of last 5 sessions (first time)
  "Weakening"     - appeared before but sessions_in_last_5 is low
"""

import logger


def compute_signal_history(
    current_buy_symbols: list,
    current_sell_symbols: list,
    past_sessions: list,
) -> dict:
    """
    For each current candidate symbol, determines its historical signal trend.

    Parameters:
        current_buy_symbols:  List of buy candidate symbols (this run)
        current_sell_symbols: List of sell candidate symbols (this run)
        past_sessions:        List of past session dicts, most recent first

    Returns:
        dict of symbol -> {
            "in_previous_session": bool,
            "sessions_in_last_5": int,
            "signal_trend": str,
            "previous_rank": int or None,
            "signal_weakening": bool,
        }
    """
    all_current = set(current_buy_symbols + current_sell_symbols)
    result: dict = {}

    for symbol in all_current:
        appearances = 0
        in_previous = False
        previous_rank = None

        for i, session in enumerate(past_sessions):
            output = session.get("output", {})
            buy_list = output.get("buy_watchlist", [])
            sell_list = output.get("sell_watchlist", [])

            in_this_session = False

            for item in buy_list + sell_list:
                if isinstance(item, dict) and item.get("symbol") == symbol:
                    in_this_session = True
                    if i == 0:
                        in_previous = True
                        previous_rank = item.get("rank")
                    break

            if not in_this_session:
                candidates = session.get("scored_candidates", {})
                for c in candidates.get("buy", []) + candidates.get("sell", []):
                    if isinstance(c, dict) and c.get("symbol") == symbol:
                        in_this_session = True
                        if i == 0:
                            in_previous = True
                        break

            if in_this_session:
                appearances += 1

        signal_weakening = False
        if appearances == 0:
            trend = "New"
        elif appearances >= 4:
            trend = "Strengthening"
        elif appearances >= 2:
            trend = "Stable"
        else:
            trend = "Weakening"
            signal_weakening = True

        result[symbol] = {
            "in_previous_session": in_previous,
            "sessions_in_last_5": appearances,
            "signal_trend": trend,
            "previous_rank": previous_rank,
            "signal_weakening": signal_weakening,
        }

    return result


def detect_broker_flips(
    current_accum_today: dict,
    current_dist_today: dict,
    past_sessions: list,
) -> list:
    """
    Detects brokers that have switched from selling to buying (or vice versa)
    compared to the most recent past session.

    Returns:
        List of dicts: [{broker_id, symbol, from, to}]
    """
    if not past_sessions:
        return []

    flips = []
    last_session = past_sessions[0]
    last_raw = last_session.get("raw", {})
    last_accum = last_raw.get("top_accumulation", {}).get("today", {})
    last_dist = last_raw.get("top_distribution", {}).get("today", {})

    last_buying: dict = {}
    for bid, stock_list in last_accum.items():
        if isinstance(stock_list, list):
            last_buying[bid] = {e.get("broker", "") for e in stock_list}

    last_selling: dict = {}
    for bid, stock_list in last_dist.items():
        if isinstance(stock_list, list):
            last_selling[bid] = {e.get("broker", "") for e in stock_list}

    for bid, stock_list in current_accum_today.items():
        if not isinstance(stock_list, list):
            continue
        current_buying = {e.get("broker", "") for e in stock_list}
        was_selling = last_selling.get(bid, set())
        for symbol in current_buying & was_selling:
            if symbol:
                flips.append({"broker_id": bid, "symbol": symbol,
                               "from": "selling", "to": "buying"})

    for bid, stock_list in current_dist_today.items():
        if not isinstance(stock_list, list):
            continue
        current_selling = {e.get("broker", "") for e in stock_list}
        was_buying = last_buying.get(bid, set())
        for symbol in current_selling & was_buying:
            if symbol:
                flips.append({"broker_id": bid, "symbol": symbol,
                               "from": "buying", "to": "selling"})

    if flips:
        logger.info(f"Detected {len(flips)} broker flip(s).")

    return flips