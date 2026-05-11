# Broker Holdings — Implementation Notes

## API Endpoint
```
GET /sastoshare/swing-traders/floor-sheet?fsk={token}&symbol={SYM}&selectedDateType={week|month|3_month|1_year}&last=10000
```

Ranges: `today`, `week`, `month`, `3_month`, `1_year`  
Note: `week` = previous completed trading week, does NOT include today's trades.

## Output Files

| File | Purpose |
|------|---------|
| `broker_holdings__{SYM}__{range}.json` | Raw API response, trimmed to 10 entries (for AI prompt) |
| `broker_holdings_{SYM}_compact.json` | Full aggregation across all trades, sorted by hold_qty descending |

## Compact Schema
```json
["broker", "buy_qty", "buy_avg", "sell_qty", "sell_avg", "hold_qty", "hold_avg", "gain_pct"]
```

## Calculation Formulas
```
hold_qty = buy_qty - sell_qty          (net positive holding)
buy_avg  = buy_val / buy_qty           (weighted average buy price)
sell_avg = sell_val / sell_qty         (weighted average sell price, or null)
hold_avg = (buy_val - sell_val) / hold_qty
gain_pct = (ltp - hold_avg) / hold_avg × 100
```

## Pipeline (Fixed May 2026)
Previously, the raw API response was trimmed to first 5 + last 5 trades in `fetcher.py` BEFORE compaction. This meant the compact file was computed from only 10 of potentially thousands of trades, producing incorrect aggregates.

**Fixed flow:**
```
API (full response)
  → compile_broker_holdings(data_by_range=full)  [correct aggregation]
  → trim_floor_sheet() → save raw JSON            [compact for AI]
```

### `compile_broker_holdings(data_by_range)`
Accepts optional `data_by_range` parameter (dict of period → API response). When provided, uses the full API response directly instead of reading from saved trimmed files. Falls back to reading from disk when not provided (offline re-runs).

### Cloudflare Turnstile Resolution
Added `playwright-stealth` integration to bypass Cloudflare Turnstile challenges:
- `login.py`: `apply_stealth(page)` applies anti-detection evasion
- `run_analysis.py`: calls `apply_stealth()` after page creation
- The SastoShare API works with `credentials: "same-origin"` browser fetch (no FSK param needed in page context)
