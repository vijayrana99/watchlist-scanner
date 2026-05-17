"""
verifier.py — Stage 3 AI verification pass.

Takes the proposed watchlist/sell_list from Stage 2, challenges each buy
candidate with its bearish signals only, and returns confirmed/removed/downgraded
decisions. Runs as a focused, low-token verification pass.

Architecture:
  Scorer → Stage 2 AI (existing) → Stage 3 Verifier → Output Validator → Output
"""

import json

import config
import logger
import ai_client


VERIFIER_SYSTEM_PROMPT = """\
You are a NEPSE trade verification analyst. You receive a proposed watchlist
and ONLY the bearish/negative evidence for each stock. Your job is to confirm,
remove, or downgrade each stock from the final watchlist.

## Decision Rules

**REMOVE from watchlist if ANY of these apply:**
- sell_score >= 20 AND dist_today == true (active distribution today)
- dist_today AND dist_1w both true (multi-period active distribution)
- broker_holding_changes confirms net selling in 3+ periods
- bearish_broker_flips contains a top-tier broker (58, 42, 34)
- promoter_lock ending within 30 days
- signal_reversal in score_breakdown (was accumulating, now distributing)

**DOWNGRADE confidence to Low if ANY:**
- sell_score >= 15
- broker_holding_changes confirms net selling in 1-2 periods
- bearish_broker_flips contains any broker
- penalty_dist_today in score_breakdown
- single_broker_only flag present

**CONFIRM if none of the above apply.**

## Output

Return ONLY valid JSON. No markdown fences:
{
  "confirmed": ["SYMBOL1", "SYMBOL2"],
  "removed": [{"symbol": "SOHL", "reason": "dist_today + dist_1w active, 9 sellers today"}],
  "downgraded": [{"symbol": "NICA", "new_confidence": "Low", "reason": "sell_score 17"}]
}

All symbols must appear in exactly one of confirmed/removed/downgraded.
If removed, explain the specific rule that triggered removal.
"""


def build_verification_payload(
    proposed_watchlist: list,
    sell_candidates: list,
    broker_holding_changes: dict,
    broker_flips: list,
    promoter_lock: list,
    analysis_date: str,
) -> str:
    """Builds a focused verification payload with only bearish evidence per stock."""
    # Index sell candidates by symbol for quick lookup
    sell_by_symbol: dict = {}
    for s in sell_candidates:
        sym = s.get("symbol")
        if sym:
            sell_by_symbol[sym] = s

    # Index flips by symbol (bearish only: buying→selling)
    bearish_flips: dict[str, list] = {}
    for flip in (broker_flips or []):
        if flip.get("to") == "selling":
            sym = flip.get("symbol", "")
            bearish_flips.setdefault(sym, []).append(flip)

    # Index promoter_lock by symbol, compute days until expiry
    from datetime import datetime
    ref_date = datetime.strptime(analysis_date, "%Y-%m-%d")
    promo_by_symbol: dict = {}
    for record in (promoter_lock or []):
        sym = record[0] if isinstance(record, list) else record.get("symbol", "")
        expiry = record[4] if isinstance(record, list) else record.get("end_of_lock_period", "")
        if sym and expiry:
            try:
                days = (datetime.strptime(str(expiry)[:10], "%Y-%m-%d") - ref_date).days
                promo_by_symbol[sym] = {"lock_expiry": str(expiry)[:10], "days_until_expiry": days}
            except ValueError:
                pass

    proposals = []
    for stock in proposed_watchlist:
        sym = stock.get("symbol")
        score = stock.get("scoring", {})
        sell = sell_by_symbol.get(sym, {})

        proposals.append({
            "symbol": sym,
            "rank": stock.get("rank"),
            "buy_score": stock.get("score"),
            "proposed_confidence": stock.get("trend", "Medium"),
            "bearish_evidence": {
                "sell_score": sell.get("sell_score") or sell.get("score"),
                "dist_today": sell.get("dist_today", False),
                "dist_1w": sell.get("dist_1w", False),
                "dist_2w": sell.get("dist_2w", False),
                "seller_count_today": sell.get("seller_count_today", 0),
                "score_breakdown": score.get("score_breakdown", {}),
                "signal_reversal": score.get("score_breakdown", {}).get("signal_reversal"),
                "penalty_dist_today": score.get("score_breakdown", {}).get("penalty_dist_today"),
                "single_broker_only": "single_broker_only" in stock.get("risk_flags", []),
                "dealer_net_selling_summary": _summarize_broker_hc(sym, broker_holding_changes),
                "bearish_broker_flips": bearish_flips.get(sym, []),
                "promoter_lock": promo_by_symbol.get(sym),
            },
        })

    return json.dumps({
        "proposed_watchlist": proposals,
    }, ensure_ascii=False, default=str)


def _summarize_broker_hc(symbol: str, broker_holding_changes: dict) -> dict:
    """Summarizes dealer net flow — returns list of periods with net selling."""
    selling_periods = []
    stock_data = broker_holding_changes.get(symbol, broker_holding_changes)
    if not isinstance(stock_data, dict):
        stock_data = stock_data.get(symbol, stock_data)

    if not isinstance(stock_data, dict):
        return {"net_selling_periods": [], "note": "no dealer data"}

    periods = ["one_day", "one_week", "one_month", "six_month"]
    for pd in periods:
        entries = stock_data.get(pd, [])
        if not entries:
            continue
        # compact format: [[broker, net_shares], ...]
        # dict format: [{broker, value}, ...]
        net = 0
        for e in entries:
            val = e[1] if isinstance(e, list) else e.get("value", 0)
            try:
                net += float(val)
            except (ValueError, TypeError):
                pass
        if net < 0:
            selling_periods.append({"period": pd, "net_shares": round(net)})

    return {"net_selling_periods": selling_periods}


async def verify(
    proposed_watchlist: list,
    sell_candidates: list,
    broker_holding_changes: dict,
    broker_flips: list,
    promoter_lock: list,
    analysis_date: str,
) -> dict:
    """
    Runs the Stage 3 verification AI call.

    Returns: {"confirmed": [...], "removed": [...], "downgraded": [...]}
    """
    if not proposed_watchlist:
        logger.info("[verifier] No watchlist to verify — skipping Stage 3")
        return {"confirmed": [], "removed": [], "downgraded": []}

    payload = build_verification_payload(
        proposed_watchlist, sell_candidates, broker_holding_changes,
        broker_flips, promoter_lock, analysis_date,
    )

    logger.info(f"[verifier] Stage 3: verifying {len(proposed_watchlist)} buy pick(s)")

    try:
        response = await ai_client.call_ai(VERIFIER_SYSTEM_PROMPT, payload)
        confirmed = response.get("confirmed", [])
        removed = response.get("removed", [])
        downgraded = response.get("downgraded", [])

        logger.info(
            f"[verifier] Stage 3 result: {len(confirmed)} confirmed, "
            f"{len(removed)} removed, {len(downgraded)} downgraded"
        )
        return {"confirmed": confirmed, "removed": removed, "downgraded": downgraded}

    except Exception as e:
        logger.warning(f"[verifier] Stage 3 call failed: {e} — keeping all picks")
        return {
            "confirmed": [s.get("symbol") for s in proposed_watchlist],
            "removed": [],
            "downgraded": [],
        }
