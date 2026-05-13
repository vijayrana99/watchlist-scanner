"""
scorer.py - Pre-filter scoring engine.
Scores all stocks from accumulation/distribution data.
Selects top N buy candidates and top N sell candidates.

IMPORTANT: In the API response:
  - Outer key (e.g. "34") = broker NUMBER
  - Inner "broker" field (e.g. "SOHL") = STOCK SYMBOL (ticker)

Scoring rules are from requirements doc v1.0, Section 3.
Do not change scoring weights without updating the requirements doc.
"""

from dataclasses import dataclass, field
from typing import Optional

import config
import logger


@dataclass
class StockScore:
    """Holds the computed score and breakdown for a single stock."""
    symbol: str
    score: float = 0.0
    signal_type: str = ""
    breakdown: dict = field(default_factory=dict)

    in_accum_today: bool = False
    in_accum_1w: bool = False
    in_accum_2w: bool = False
    in_dist_today: bool = False
    in_dist_1w: bool = False
    in_dist_2w: bool = False
    broker_count_buying: int = 0
    broker_count_selling: int = 0
    in_top_volume: bool = False
    in_top_gainers: bool = False
    in_top_losers: bool = False
    net_buy_positive: Optional[bool] = None
    in_previous_session: bool = False
    sessions_in_last_5: int = 0
    supply_event_within_15d: bool = False
    supply_event_within_30d: bool = False
    upper_circuit_last_3d: bool = False


def _extract_stock_brokers(accum_data: dict) -> dict[str, list[str]]:
    """
    Inverts the accumulation/distribution API response.
    Input:  broker_id -> list of {broker (=stock symbol), qty, percent}
    Output: stock_symbol -> list of broker_ids accumulating/distributing it

    Parameters:
        accum_data: Raw API response dict

    Returns:
        Dict mapping stock symbol -> list of broker IDs
    """
    stock_to_brokers: dict[str, list[str]] = {}
    for broker_id, stock_list in accum_data.items():
        if not isinstance(stock_list, list):
            continue
        for entry in stock_list:
            symbol = entry.get("broker", "")
            if not symbol:
                continue
            if symbol not in stock_to_brokers:
                stock_to_brokers[symbol] = []
            stock_to_brokers[symbol].append(str(broker_id))
    return stock_to_brokers


def score_buy_candidates(
    accum_today: dict,
    accum_1w: dict,
    accum_2w: dict,
    dist_today: dict,
    top_volume_symbols: set,
    top_gainer_symbols: set,
    market_summary: dict,
    history: dict,
    supply_events: dict,
    upper_circuits: set,
    financials: dict = None,
) -> list:
    """
    Scores all stocks for buy potential using rules from requirements doc v1.0.

    Parameters:
        accum_today:        Raw accumulation API response for today
        accum_1w:           Raw accumulation API response for 1 week
        accum_2w:           Raw accumulation API response for 2 weeks
        dist_today:         Raw distribution API response for today
        top_volume_symbols: Set of stock symbols in top 20 by volume (empty if unavailable)
        top_gainer_symbols: Set of stock symbols in top 20 gainers (empty if unavailable)
        market_summary:     Dict of symbol -> {net_positive: bool} (empty if unavailable)
        history:            Dict of symbol -> {in_previous_session, sessions_in_last_5}
        supply_events:      Dict of symbol -> {within_15d: bool} (empty if unavailable)
        upper_circuits:     Set of symbols with recent upper circuits (empty if unavailable)

    Returns:
        List of StockScore sorted by score descending.
    """
    scores: dict[str, StockScore] = {}

    def get_or_create(symbol: str) -> StockScore:
        if symbol not in scores:
            scores[symbol] = StockScore(symbol=symbol, signal_type="buy")
        return scores[symbol]

    today_buyers = _extract_stock_brokers(accum_today)
    for symbol, buyers in today_buyers.items():
        s = get_or_create(symbol)
        s.in_accum_today = True
        s.broker_count_buying = len(buyers)
        s.score += 5
        s.breakdown["accum_today"] = 5
        weighted_count = sum(
            config.BROKER_TIER_WEIGHTS.get(str(bid), config.DEFAULT_BROKER_WEIGHT)
            for bid in buyers
        )
        if weighted_count > 1:
            bonus = int((weighted_count - 1) * 3)
            s.score += bonus
            s.breakdown["multi_broker_today"] = bonus

    w1_buyers = _extract_stock_brokers(accum_1w)
    for symbol in w1_buyers:
        s = get_or_create(symbol)
        if not s.in_accum_1w:
            s.in_accum_1w = True
            s.score += 4
            s.breakdown["accum_1w"] = 4

    w2_buyers = _extract_stock_brokers(accum_2w)
    for symbol in w2_buyers:
        s = get_or_create(symbol)
        if not s.in_accum_2w:
            s.in_accum_2w = True
            s.score += 3
            s.breakdown["accum_2w"] = 3

    for symbol in list(scores.keys()):
        s = scores[symbol]
        if symbol in top_volume_symbols:
            s.in_top_volume = True
            s.score += 2
            s.breakdown["top_volume"] = 2
        if symbol in top_gainer_symbols:
            s.in_top_gainers = True
            s.score += 2
            s.breakdown["top_gainers"] = 2

    for symbol, data in market_summary.items():
        if symbol in scores:
            if data.get("net_positive") is True:
                scores[symbol].net_buy_positive = True
                scores[symbol].score += 2
                scores[symbol].breakdown["net_buy"] = 2

    for symbol, data in history.items():
        if symbol in scores:
            s = scores[symbol]
            if data.get("in_previous_session"):
                s.in_previous_session = True
                s.score += 2
                s.breakdown["prev_session"] = 2
            n = data.get("sessions_in_last_5", 0)
            s.sessions_in_last_5 = n
            if n >= 3:
                s.score += 4
                s.breakdown["repeat_5sessions"] = 4

    dist_symbols_today = set(_extract_stock_brokers(dist_today).keys())
    for symbol in list(scores.keys()):
        s = scores[symbol]
        if symbol in dist_symbols_today:
            s.in_dist_today = True
            s.score -= 5
            s.breakdown["penalty_dist_today"] = -5
        if supply_events.get(symbol, {}).get("within_15d"):
            s.supply_event_within_15d = True
            s.score -= 3
            s.breakdown["penalty_supply_15d"] = -3
        if symbol in upper_circuits:
            s.upper_circuit_last_3d = True
            s.score -= 2
            s.breakdown["penalty_upper_circuit"] = -2
        # Signal reversal: was accumulating in 2w but now distributing today
        if s.in_accum_2w and s.in_dist_today:
            s.score -= 4
            s.breakdown["signal_reversal"] = -4
        # Trend confirmation: accumulating across all 3 timeframes
        if s.in_accum_today and s.in_accum_1w and s.in_accum_2w:
            s.score += 3
            s.breakdown["trend_confirmation"] = 3

    if financials:
        for symbol in list(scores.keys()):
            s = scores[symbol]
            fin = financials.get(symbol, {})
            eps = fin.get("eps")
            pe = fin.get("pe")
            if eps is not None and eps > 0:
                s.score += 1
                s.breakdown["pos_eps"] = 1
            if pe is not None and 0 < pe < config.PE_BUY_MAX:
                s.score += 1
                s.breakdown["pe_reasonable"] = 1

    result = sorted(scores.values(), key=lambda x: x.score, reverse=True)
    logger.debug(f"Scored {len(result)} buy candidates.")
    return result


def score_sell_candidates(
    dist_today: dict,
    dist_1w: dict,
    dist_2w: dict,
    accum_today: dict,
    top_loser_symbols: set,
    market_summary: dict,
    history: dict,
    supply_events: dict,
    financials: dict = None,
) -> list:
    """
    Scores all stocks for sell/exit potential.
    Mirror logic of score_buy_candidates applied to distribution signals.

    Returns:
        List of StockScore sorted by score descending.
    """
    scores: dict[str, StockScore] = {}

    def get_or_create(symbol: str) -> StockScore:
        if symbol not in scores:
            scores[symbol] = StockScore(symbol=symbol, signal_type="sell")
        return scores[symbol]

    today_sellers = _extract_stock_brokers(dist_today)
    for symbol, sellers in today_sellers.items():
        s = get_or_create(symbol)
        s.in_dist_today = True
        s.broker_count_selling = len(sellers)
        s.score += 5
        s.breakdown["dist_today"] = 5
        weighted_count = sum(
            config.BROKER_TIER_WEIGHTS.get(str(bid), config.DEFAULT_BROKER_WEIGHT)
            for bid in sellers
        )
        if weighted_count > 1:
            bonus = int((weighted_count - 1) * 3)
            s.score += bonus
            s.breakdown["multi_broker_dist"] = bonus

    w1_sellers = _extract_stock_brokers(dist_1w)
    for symbol in w1_sellers:
        s = get_or_create(symbol)
        if not s.in_dist_1w:
            s.in_dist_1w = True
            s.score += 4
            s.breakdown["dist_1w"] = 4

    w2_sellers = _extract_stock_brokers(dist_2w)
    for symbol in w2_sellers:
        s = get_or_create(symbol)
        if not s.in_dist_2w:
            s.in_dist_2w = True
            s.score += 3
            s.breakdown["dist_2w"] = 3

    for symbol in list(scores.keys()):
        if symbol in top_loser_symbols:
            scores[symbol].in_top_losers = True
            scores[symbol].score += 2
            scores[symbol].breakdown["top_losers"] = 2

    for symbol, data in market_summary.items():
        if symbol in scores:
            if data.get("net_positive") is False:
                scores[symbol].score += 2
                scores[symbol].breakdown["net_sell"] = 2

    for symbol in list(scores.keys()):
        if supply_events.get(symbol, {}).get("within_30d"):
            scores[symbol].supply_event_within_30d = True
            scores[symbol].score += 4
            scores[symbol].breakdown["supply_30d"] = 4

    for symbol, data in history.items():
        if symbol in scores and data.get("signal_weakening"):
            scores[symbol].score += 3
            scores[symbol].breakdown["weakening"] = 3

    if financials:
        for symbol in list(scores.keys()):
            s = scores[symbol]
            fin = financials.get(symbol, {})
            eps = fin.get("eps")
            pe = fin.get("pe")
            if eps is not None and eps <= 0:
                s.score += 1
                s.breakdown["neg_eps"] = 1
            if pe is not None and pe > config.PE_SELL_MIN:
                s.score += 1
                s.breakdown["pe_high"] = 1

    result = sorted(scores.values(), key=lambda x: x.score, reverse=True)
    logger.debug(f"Scored {len(result)} sell candidates.")
    return result


def select_candidates(
    buy_scores: list,
    sell_scores: list,
    top_n: int = None,
) -> tuple:
    """
    Selects top N buy and top N sell candidates.
    Detects stocks appearing in both lists and flags them as CAUTION.

    Returns:
        Tuple of (buy_candidates, sell_candidates, caution_symbols)
        where caution_symbols is a list of strings.
    """
    if top_n is None:
        top_n = config.PRE_FILTER_TOP_N

    top_buy = buy_scores[:top_n]
    top_sell = sell_scores[:top_n]

    buy_symbols = {s.symbol for s in top_buy}
    sell_symbols = {s.symbol for s in top_sell}
    caution = list(buy_symbols & sell_symbols)

    if caution:
        logger.warning(
            f"CAUTION: {len(caution)} stock(s) in both buy and sell lists: {caution}"
        )

    logger.info(
        f"Selected {len(top_buy)} buy candidates, "
        f"{len(top_sell)} sell candidates, "
        f"{len(caution)} caution."
    )
    return top_buy, top_sell, caution