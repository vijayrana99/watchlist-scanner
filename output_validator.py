"""
output_validator.py — Post-parse validation of AI-generated watchlist/sell list.

Catches common AI output failures before they reach the user:
  1. Empty sell_list when pure sell candidates exist
  2. Missing mandatory risk flags (no_holdings_data, no_dealer_data)
  3. Duplicate accumulation strings across symbols (prompt_builder bug)
  4. Caution symbols leaked into watchlist

Called after ai_client returns parsed JSON, before output generation.
"""

import logger


def validate(ai_output: dict, compiled_data: dict, caution_symbols: list) -> dict:
    """
    Validates and auto-corrects the AI output.

    Returns the (possibly corrected) output dict.
    Logs all findings — warnings for issues found, info for clean run.
    """
    warnings: list[str] = []
    corrections: list[str] = []

    # --- Check 1: sell_list must not be empty if pure sell candidates exist ---
    raw_data = compiled_data.get("raw", compiled_data)
    sell_candidates = compiled_data.get("sell_candidates", [])
    caution_set = set(caution_symbols)
    pure_sell = [s for s in sell_candidates if s.get("symbol", "") not in caution_set]
    pure_sell_count = len(pure_sell)

    sell_list = ai_output.get("sell_list") or []
    if pure_sell_count > 0 and len(sell_list) == 0:
        warnings.append(
            f"SELL_LIST_EMPTY: {pure_sell_count} pure sell candidates exist "
            f"but sell_list is empty. AI likely exhausted token budget on watchlist. "
            f"Consider running with --from-compiled to retry."
        )

    # --- Check 2: mandatory risk flags based on data availability ---
    broker_holdings = compiled_data.get("broker_holdings", {})
    broker_holding_changes = compiled_data.get("broker_holding_changes", {})

    for stock in ai_output.get("watchlist", []) + sell_list:
        symbol = stock.get("symbol", "")
        flags = stock.setdefault("risk_flags", [])

        # No broker holdings data for this symbol
        if symbol not in broker_holdings or not broker_holdings.get(symbol):
            if "no_holdings_data" not in flags:
                flags.append("no_holdings_data")
                corrections.append(f"{symbol}: added missing flag no_holdings_data")

        # No dealer data for this symbol
        if symbol not in broker_holding_changes or not broker_holding_changes.get(symbol):
            if "no_dealer_data" not in flags:
                flags.append("no_dealer_data")
                corrections.append(f"{symbol}: added missing flag no_dealer_data")

    # --- Check 3: duplicate accumulation strings across symbols ---
    accum_seen: dict[str, str] = {}  # accum_string -> symbol
    for stock in ai_output.get("watchlist", []):
        accum = stock.get("accumulation", {}).get("today")
        if accum:
            if accum in accum_seen:
                existing = accum_seen[accum]
                warnings.append(
                    f"DUPLICATE_ACCUM: {stock.get('symbol')} has same accum_today "
                    f"as {existing}: {accum[:60]}... — prompt_builder data bug"
                )
            else:
                accum_seen[accum] = stock.get("symbol", "?")

    # --- Check 4: caution symbols must not appear in watchlist ---
    watchlist_symbols = {s.get("symbol") for s in ai_output.get("watchlist", [])}
    leaked = watchlist_symbols & caution_set
    if leaked:
        warnings.append(f"CAUTION_LEAKED_TO_WATCHLIST: {sorted(leaked)} — removing from watchlist")
        ai_output["watchlist"] = [
            s for s in ai_output.get("watchlist", [])
            if s.get("symbol") not in leaked
        ]

    # --- Check 5: verify at least some picks have data ---
    watchlist = ai_output.get("watchlist", [])
    if len(watchlist) > 0 and all(
        s.get("scoring", {}).get("buy_score") in (None, 0)
        for s in watchlist
    ):
        warnings.append("ALL_WATCHLIST_ZERO_SCORE: every pick has buy_score=0 or null")

    # --- Log results ---
    if warnings or corrections:
        for w in warnings:
            logger.warning(f"[validator] {w}")
        for c in corrections:
            logger.info(f"[validator] {c}")
        logger.warning(
            f"[validator] {len(warnings)} warning(s), {len(corrections)} auto-correction(s)"
        )
    else:
        logger.info("[validator] AI output passed all checks — clean")

    return ai_output
