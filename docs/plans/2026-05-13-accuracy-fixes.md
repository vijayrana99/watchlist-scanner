# Phase 1+2 Accuracy Fixes Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Fix dead scoring rules, add broker weighting, signal reversal detection, enrich AI prompt with broker flips, confidence criteria, and cross-signal verification. No architecture changes.

**Architecture:** All changes are in existing files — `run_analysis.py` (data population), `scorer.py` (new rules), `config.py` (thresholds), `system_prompt_v3_merged.py` (AI instructions), `prompt_builder.py` (payload enrichment). No new files.

**Tech Stack:** Python 3, existing scorer/history/config modules

---

### Task 1: Fix `supply_events_by_symbol` — Populate from dividend + promoter_lock

**Files:**
- Modify: `run_analysis.py` (find `supply_events_by_symbol = {}` and populate it)

**Step 1: Add population logic after `supply_events_by_symbol = {}`**

In `run_analysis.py`, after the line `supply_events_by_symbol = {}` (appears at lines 498, 813, 936), add population logic that reads from already-loaded dividend_history and promoter_lock data.

The population block should:
1. Parse dividend_history records — if `calc_date` is within 15 days → set `within_15d = true`; within 30 days → set `within_30d = true`
2. Parse promoter_lock records — if `end_of_lock_period` is within 15/30 days → same
3. Collect events into `{symbol: {within_15d: bool, within_30d: bool, events: [...]}}`

Since the populations appear in 3 places (main path, --force path, --from-compiled path), extract into a helper function `_build_supply_events(div_history, promo_lock, analysis_date)`.

**Step 2: Add helper function**

```python
from datetime import datetime, timedelta

def _build_supply_events(div_history, promo_lock, analysis_date):
    """Populates supply_events_by_symbol from dividend and promoter lock data."""
    supply = {}
    ref_date = datetime.strptime(analysis_date, "%Y-%m-%d")

    for record in (div_history or []):
        sym = record[0] if isinstance(record, list) else record.get("symbol", "")
        calc_raw = record[7] if isinstance(record, list) else record.get("calc_date", "")
        if not sym or not calc_raw:
            continue
        try:
            ev_date = datetime.strptime(str(calc_raw)[:10], "%Y-%m-%d")
        except ValueError:
            continue
        days = (ev_date - ref_date).days
        if 0 <= days <= 30:
            s = supply.setdefault(sym, {"within_15d": False, "within_30d": False, "events": []})
            if days <= 15:
                s["within_15d"] = True
            if days <= 30:
                s["within_30d"] = True
            s["events"].append({"type": "dividend_record", "date": str(calc_raw)[:10], "days_away": days})

    for record in (promo_lock or []):
        sym = record[0] if isinstance(record, list) else record.get("symbol", "")
        expiry = record[4] if isinstance(record, list) else record.get("end_of_lock_period", "")
        if not sym or not expiry:
            continue
        try:
            ev_date = datetime.strptime(str(expiry)[:10], "%Y-%m-%d")
        except ValueError:
            continue
        days = (ev_date - ref_date).days
        if 0 <= days <= 30:
            s = supply.setdefault(sym, {"within_15d": False, "within_30d": False, "events": []})
            if days <= 15:
                s["within_15d"] = True
            if days <= 30:
                s["within_30d"] = True
            s["events"].append({"type": "promoter_lock_expiry", "date": str(expiry)[:10], "days_away": days})

    return supply
```

**Step 3: Call the helper in all 3 paths**
Replace all 3 `supply_events_by_symbol = {}` with:

```python
supply_events_by_symbol = _build_supply_events(
    raw_data.get("dividend_history", []),
    raw_data.get("promoter_lock", []),
    date_str,
)
```

**Step 4: Syntax check**

Run: `python3 -m py_compile run_analysis.py`
Expected: OK

---

### Task 2: Limit `top_volume_symbols` to Top 30

**Files:**
- Modify: `run_analysis.py` → `_build_helper_sets()` function

**Step 1: Replace volume filter logic**

In `_build_helper_sets()`, change:

```python
# Before:
if isinstance(raw_data.get("top_volume"), list):
    for item in raw_data["top_volume"]:
        if isinstance(item, dict) and item.get("symbol"):
            top_volume_symbols.add(item["symbol"])
```

To:

```python
# After — limit to top 30 by turnover to avoid signal dilution
TOP_VOLUME_N = 30
if isinstance(raw_data.get("top_volume"), list):
    vol_sorted = sorted(
        raw_data["top_volume"],
        key=lambda x: float(x.get("turn_over_sum", 0) or 0),
        reverse=True
    )
    for item in vol_sorted[:TOP_VOLUME_N]:
        if isinstance(item, dict) and item.get("symbol"):
            top_volume_symbols.add(item["symbol"])
```

**Step 2: Syntax check**

Run: `python3 -m py_compile run_analysis.py`

---

### Task 3: Populate `upper_circuits` from gainer_loser

**Files:**
- Modify: `run_analysis.py` (near `upper_circuits = set()`)

**Step 1: Add a helper `_build_upper_circuits(gainer_loser_compact)`**

```python
def _build_upper_circuits(gainer_loser):
    """Detect stocks at upper circuit from gainer_loser compact.
    Upper circuit = ~10% daily gain. Only catches same-day — does not
    do 3-day lookback (requires per-symbol price_summary which adds latency).
    """
    circuits = set()
    if not isinstance(gainer_loser, dict):
        return circuits
    for row in (gainer_loser.get("gainers") or []):
        if not isinstance(row, list) or len(row) < 5:
            continue
        pct = row[4]
        try:
            if float(pct) >= 9.9:
                circuits.add(str(row[0]))
        except (ValueError, TypeError):
            pass
    return circuits
```

**Step 2: Call in all 3 scoring paths**

Replace `upper_circuits = set()` with:

The gainer_loser compact needs to be loaded first. In the main and --force paths, the gainer_loser is already loaded as `compacts["gainer_loser"]`. In the `--from-compiled` path, it's in `gainer_loser_compact`.

Actually, `upper_circuits` is set BEFORE compacts are loaded in the main path. It's initialized at line 499. The compacts for scoring are loaded from files a few lines earlier. Let me check the exact flow.

In the main path (line ~499):
```python
upper_circuits = set()
```

But `raw_data` is already populated by this point. The gainer data is in `raw_data["top_gainers"]`. So I should use that:

```python
# Populate upper_circuits from gainer_loser raw data
upper_circuits = set()
for item in (raw_data.get("top_gainers") or []):
    if isinstance(item, dict):
        sym = item.get("symbol", "")
        pct = (item.get("todayprice") or {}).get("percent_change", 0)
        try:
            if float(pct) >= 9.9:
                upper_circuits.add(sym)
        except (ValueError, TypeError):
            pass
```

This needs to be done in all 3 scoring paths. Add the same block after each `upper_circuits = set()`.

**Step 3: Syntax check**

---

### Task 4: Pass Broker Flips to AI

**Files:**
- Modify: `history.py` — return flips from `compute_signal_history()`
- Modify: `prompt_builder.py` — add `broker_flips` to payload
- Modify: `system_prompt_v3_merged.py` — add flip interpretation rule

**Step 1: Modify `compute_signal_history()` to also return flips**

In `run_analysis.py`, broker flips are currently computed separately via `history.detect_broker_flips()`. We need to pass them through to the prompt builder. 

Change the call pattern: currently `history_by_symbol = history.compute_signal_history(...)`. Add flips computation and pass it to prompt_builder.

In `run_analysis.py` (main path ~line 515-533):

```python
# After history compute
history_by_symbol = history.compute_signal_history(...)
broker_flips = history.detect_broker_flips(
    raw_data["top_accumulation"].get("today", {}),
    raw_data["top_distribution"].get("today", {}),
    past_sessions,
)
```

Then in the `prompt_builder.build_payload()` call (~line 1049), add `broker_flips=broker_flips`.

**Step 2: Add `broker_flips` parameter to `prompt_builder.build_payload()`**

Add parameter:
```python
broker_flips: list = None,
```

Add to user_message:
```python
"broker_flips": broker_flips or [],
```

**Step 3: Add flip interpretation to system prompt**

In `system_prompt_v3_merged.py`, add after Section 2 (Input Structure):

```
### 2.9 `broker_flips[]` (top-level)

Detected broker position reversals vs prior session:
- `{broker_id, symbol, from: "selling"|"buying", to: "buying"|"selling"}`
- A top-tier broker reversing from selling to buying is a strong bullish signal
```

Add to Section 7 (Risk Flags):
```
| `broker_flip_bullish` | Top-tier broker (58,42,34) flip from selling → buying |
| `broker_flip_bearish` | Top-tier broker (58,42,34) flip from buying → selling |
```

**Step 4: Syntax check**

---

### Task 5: Add Broker Significance + Confidence Criteria to System Prompt

**Files:**
- Modify: `system_prompt_v3_merged.py`

**Step 1: Add broker significance section**

Add before Section 4 (Ranking Rules):

```
## 3.5 Broker Significance

Top-tier brokers (highest market influence): 58, 42, 34
Mid-tier brokers: 45, 57, 49, 17
Standard brokers: 39, 38, 48

When evaluating accumulation strength:
- 1 top-tier broker accumulating > 10% of daily turnover is equivalent
  in significance to 3 standard brokers combined.
- Always note specific broker IDs in your reason field, e.g.
  "Broker 58 accumulating 12.15% is a strong signal."
- A broker_flip from a top-tier broker (selling→buying) is a
  strong bullish signal. A top-tier broker flip (buying→selling)
  is a strong bearish signal.
```

**Step 2: Add confidence criteria**

Add to Section 4 (Ranking Rules):

```
### 4.0 Confidence Rating Criteria

High — ALL must be true:
- Accumulation in 2+ timeframes (today + at least 1w or 2w)
- buyer_count_today >= 2
- broker_holding_changes confirms net buying in at least 1 period
- sessions_5 >= 3
- No distribution_today, distribution_1w, or distribution_2w

Medium — ANY:
- Accumulation today only (single timeframe) but with multi_broker_today
- buyer_count_today == 1 with multi-timeframe confirmation
- Conflicting broker_holding_changes signals across periods (buying in some, selling in others)
- sessions_5 between 1-2

Low — ANY:
- penalty_dist_today in score_breakdown
- sell_score >= 15 (despite being a buy candidate)
- No holdings data AND no dealer data
- sessions_5 == 0 (new signal, no history)
- signal_reversal flag present
```

**Step 3: Syntax check**

Run: `python3 -m py_compile system_prompt_v3_merged.py`

---

### Task 6: Add Signal Reversal Detection to Scorer

**Files:**
- Modify: `scorer.py` → `score_buy_candidates()`

**Step 1: Add reversal detection**

After the distribution penalty block (after line ~185 in scorer.py), add:

```python
# Signal reversal detection: was accumulating in 2w but now distributing today
if s.in_accum_2w and s.in_dist_today:
    s.score -= 4
    s.breakdown["signal_reversal"] = -4
```

**Step 2: Add trend confirmation bonus**

After the reversal detection, add:

```python
# Trend confirmation: accumulating across all 3 timeframes
if s.in_accum_today and s.in_accum_1w and s.in_accum_2w:
    s.score += 3
    s.breakdown["trend_confirmation"] = +3
```

**Step 3: Syntax check**

Run: `python3 -m py_compile scorer.py`

---

### Task 7: Align PE Thresholds

**Files:**
- Modify: `scorer.py` → `score_sell_candidates()` (change `pe > 50` to `pe > 40`)
- Modify: `config.py` → add PE threshold constants

**Step 1: Change sell scorer PE threshold**

In `scorer.py` line 290:
```python
# Before:
if pe is not None and pe > 50:

# After:
if pe is not None and pe > 40:
```

**Step 2: Add to config.py**

```python
PE_BUY_MAX = 30    # above this, buy bonus doesn't apply
PE_SELL_MIN = 40   # above this, sell bonus applies (aligned with AI risk flag)
PE_AI_RISK = 40    # AI high_pe risk flag threshold
```

**Step 3: Syntax check**

---

### Task 8: Increase `PRE_FILTER_TOP_N` to 50

**Files:**
- Modify: `config.py`

**Step 1: Change the value**

```python
PRE_FILTER_TOP_N = int(os.getenv("PRE_FILTER_TOP_N", "50"))  # was 30
```

---

### Task 9: Add Cross-Signal Verification Rules to System Prompt

**Files:**
- Modify: `system_prompt_v3_merged.py`

**Step 1: Add cross-signal verification section**

After Section 4 (Ranking Rules), add:

```
## 4.X Cross-Signal Verification (mandatory for every buy candidate)

For every stock in the watchlist, verify these checks before finalizing:

CHECK 1 — Dealer Confirmation:
  Does broker_holding_changes show net buying (positive values) in at least 1 period?
  If ALL periods show net selling: downgrade confidence 1 level and
  add 'dealer_contra' to risk_flags.

CHECK 2 — Broker Pick Consistency:
  Does the accumulating broker appear in broker_picks.top_buy for the
  same symbol in any period (week/month/3_month)?
  If no confirmation: note 'no_pick_confirmation' in reason field.

CHECK 3 — Recency Priority:
  If accum_2w non-null AND dist_today true: this is a REVERSAL.
  Weight today distribution 3x over 2-week accumulation.
  Add 'signal_reversal' to risk_flags. Downgrade or remove from watchlist.

If 2 of 3 checks fail → confidence Low (regardless of buy score).
If all 3 fail → remove from watchlist entirely.
```

---

### Task 10: Pass Raw `floor_sheet` for Top 15 Buy Candidates

**Files:**
- Modify: `prompt_builder.py`

**Step 1: Add raw holdings to payload for top candidates**

In `build_payload()`, after building `accumulation_candidates`, add:

```python
# Pass raw floor_sheets for top 15 buy candidates for broker pattern analysis
raw_holdings_top = {}
for entry in accumulation_candidates[:15]:
    sym = entry["symbol"]
    # broker_holdings is passed as a param — get raw data
    raw_holdings_top[sym] = broker_holdings_raw.get(sym, {})
```

Need to pass `broker_holdings_raw` as a parameter. Add `broker_holdings_raw: dict = None` parameter and include in payload:

```python
"raw_holdings_top15": raw_holdings_top,
```

**Step 2: Add `broker_holdings_raw` to `prompt_builder.build_payload()` signature**

```python
def build_payload(
    ...,
    broker_holdings_raw: dict = None,
) -> tuple:
```

**Step 3: Pass it from `run_analysis.py`**

---

### Task 11: Add Broker Tier Weighting to Config + Scorer

**Files:**
- Modify: `config.py` → add tier constants
- Modify: `scorer.py` → use tier weights in multi-broker bonus

**Step 1: Add to config.py**

```python
# Broker tier weights for accumulation signal quality
BROKER_TIER_WEIGHTS = {
    "58": 2.0, "42": 2.0, "34": 2.0,          # Tier 1 — highest influence
    "45": 1.5, "57": 1.5, "49": 1.5, "17": 1.5,  # Tier 2 — significant
    "39": 1.0, "38": 1.0, "48": 1.0,          # Tier 3 — standard
}
DEFAULT_BROKER_WEIGHT = 0.5  # for unlisted brokers
```

**Step 2: Modify `score_buy_candidates()` multi-broker bonus**

```python
# Before (line 119-122):
if len(buyers) > 1:
    bonus = (len(buyers) - 1) * 3
    s.score += bonus
    s.breakdown["multi_broker_today"] = bonus

# After — weighted:
weighted_count = sum(
    config.BROKER_TIER_WEIGHTS.get(str(bid), config.DEFAULT_BROKER_WEIGHT)
    for bid in buyers
)
if weighted_count > 1:
    bonus = int((weighted_count - 1) * 3)
    s.score += bonus
    s.breakdown["multi_broker_today"] = bonus
```

**Step 3: Same modification for `score_sell_candidates()` multi-broker bonus**

```python
# Before (line 237-240):
if len(sellers) > 1:
    bonus = (len(sellers) - 1) * 3

# After — weighted:
weighted_count = sum(
    config.BROKER_TIER_WEIGHTS.get(str(bid), config.DEFAULT_BROKER_WEIGHT)
    for bid in sellers
)
if weighted_count > 1:
    bonus = int((weighted_count - 1) * 3)
    s.score += bonus
    s.breakdown["multi_broker_dist"] = bonus
```

---

### Task 12: Run Syntax Check on All Modified Files

```bash
python3 -m py_compile config.py scorer.py run_analysis.py history.py prompt_builder.py system_prompt_v3_merged.py
```

Expected: All pass.

---

### Task 13: Verification — Run Pipeline and Compare Output

**Step 1: Run full pipeline with --force**

```bash
python3 run_analysis.py --force 2>&1
```

Check: No crashes, no new error types.

**Step 2: Check for supply event penalties in output**

Search the output for `supply_15d` or `supply_30d` in score_breakdown:
```bash
grep -r "supply_15d\|supply_30d\|signal_reversal\|upper_circuit\|trend_confirmation" output/$(date +%Y-%m-%d)/
```

If any of these keys appear → the dead rules are now firing.

**Step 3: Check scoring impact**

Run scorer standalone comparison:
```bash
python3 -c "
# Quick check that new rules affect scores
import scorer, config
import json
# Load today's accum/dist
with open('output/$(date +%Y-%m-%d)/top_accumulation__today.json') as f:
    acc = json.load(f)
with open('output/$(date +%Y-%m-%d)/top_distribution__today.json') as f:
    dist = json.load(f)
scores = scorer.score_buy_candidates(acc, {}, {}, dist, set(), set(), {}, {}, {}, set())
print(f'Scored {len(scores)} buy candidates')
for s in scores[:5]:
    print(f'{s.symbol}: score={s.score} breakdown={s.breakdown}')
"
```

---

### Task 14: Commit

```bash
git add -A
git commit -m "feat: Phase 1+2 accuracy fixes — dead rules, broker weighting, signal reversal, enriched AI prompt"
```
