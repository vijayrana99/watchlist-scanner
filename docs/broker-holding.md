# Broker Holdings — API Reference

## Endpoint
```
GET /sastoshare/swing-traders/floor-sheet?symbol={SYM}&selectedDateType={RANGE}&last=10000&fsk={TOKEN}
```

## Parameters
| Param | Values | Notes |
|-------|--------|-------|
| `symbol` | Stock ticker (e.g. `ADBL`) | |
| `selectedDateType` | `today`, `week`, `month`, `3_month`, `1_year` | `week` = Mon-Fri of current/last completed week |
| `last` | `10000` | Maximum trades to return |
| `fsk` | SastoShare FSK token | **Optional** when using browser `credentials: same-origin`; omit to get live data |

**Important:** The `fsk` query param can return stale/cached data if the token is wrong or a placeholder. Browser-page fetches should omit `fsk` and rely on browser cookies instead. See `fetcher.py:_get_with_browser_page()`.

## Response
```json
{
  "floor_sheet": [
    {"a": "79335", "b": "22", "s": "47", "q": "258", "date": "2026-05-04"},
    ...
  ],
  "ltp": 312
}
```

| Field | Description |
|-------|-------------|
| `a` | Total transaction amount (NPR) |
| `b` | Buyer broker ID |
| `s` | Seller broker ID |
| `q` | Quantity (shares) |
| `date` | Trade date (YYYY-MM-DD) |
| `ltp` | Last traded price |

## Output Files

| File | Content |
|------|---------|
| `broker_holdings__{SYM}__{RANGE}.json` | Full API response (all trades) |
| `broker_holdings_{SYM}_compact.json` | Per-broker aggregation, sorted by hold_qty descending |

## Compact Schema
```
["broker", "buy_qty", "buy_avg", "sell_qty", "sell_avg", "hold_qty", "hold_avg", "gain_pct"]
```

### Formulas
```
hold_qty = buy_qty - sell_qty
buy_avg  = Σ(buy_val) / buy_qty
sell_avg = Σ(sell_val) / sell_qty        (null if zero sells)
hold_avg = (Σ(buy_val) - Σ(sell_val)) / hold_qty
gain_pct = (ltp - hold_avg) / hold_avg × 100
```

## Curl Examples
```bash
# Today
curl 'https://nepsealpha.com/sastoshare/swing-traders/floor-sheet?symbol=JBBL&selectedDateType=today&last=10000&fsk=TOKEN' \
  -H 'Accept: application/json, text/plain, */*' \
  -H 'X-Requested-With: XMLHttpRequest' \
  -H 'Referer: https://nepsealpha.com/sastoshare/floorsheet/broker-holding'

# 1 Week
curl 'https://nepsealpha.com/sastoshare/swing-traders/floor-sheet?symbol=JBBL&selectedDateType=week&last=10000&fsk=TOKEN' \
  -H 'Accept: application/json, text/plain, */*' \
  -H 'X-Requested-With: XMLHttpRequest' \
  -H 'Referer: https://nepsealpha.com/sastoshare/floorsheet/broker-holding'

# 1 Month
curl 'https://nepsealpha.com/sastoshare/swing-traders/floor-sheet?symbol=JBBL&selectedDateType=month&last=10000&fsk=TOKEN' \
  -H 'Accept: application/json, text/plain, */*' \
  -H 'X-Requested-With: XMLHttpRequest' \
  -H 'Referer: https://nepsealpha.com/sastoshare/floorsheet/broker-holding'

# 3 Months
curl 'https://nepsealpha.com/sastoshare/swing-traders/floor-sheet?symbol=JBBL&selectedDateType=3_month&last=10000&fsk=TOKEN' \
  -H 'Accept: application/json, text/plain, */*' \
  -H 'X-Requested-With: XMLHttpRequest' \
  -H 'Referer: https://nepsealpha.com/sastoshare/floorsheet/broker-holding'

# 1 Year
curl 'https://nepsealpha.com/sastoshare/swing-traders/floor-sheet?symbol=JBBL&selectedDateType=1_year&last=10000&fsk=TOKEN' \
  -H 'Accept: application/json, text/plain, */*' \
  -H 'X-Requested-With: XMLHttpRequest' \
  -H 'Referer: https://nepsealpha.com/sastoshare/floorsheet/broker-holding'
```
