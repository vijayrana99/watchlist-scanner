"""
output_manager.py - Saves and loads per-API-call JSON files under output/YYYY-MM-DD/.

Rules:
  - One file per logical API call. Filename derived from the fetch key.
  - Key format uses double-underscore (__) as delimiter: endpoint__param1__param2
  - If the file already exists and force=False, the save is silently skipped.
  - Never raises on save failure -- logs errors and continues.
  - compiled.json and watchlist.json are always force-overwritten (derived files).

Directory layout:
  output/
  └── 2026-05-08/
      ├── top_accumulation__today.json
      ├── top_distribution__today.json
      ├── broker_picks__34__today.json
      ├── broker_holdings__NICA__today.json
      ├── looser_gainer__gainer.json
      ├── nepse_index__NEPSE.json
      ├── home_summary.json
      ├── dividend_history.json
      ├── promoter_lock.json
      ├── broker_holding_changes__NICA.json
      ├── stock_fundamentals__NICA.json
      ├── price_summary__NICA.json
      ├── price_performance__NICA.json
      ├── stock_financials__NICA.json
      ├── financials_menu__NICA.json
      ├── compiled.json          <- aggregated AI input (always overwritten)
      └── watchlist.json         <- AI output (always overwritten)
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import config
import logger


_ALWAYS_OVERWRITE = {"compiled.json", "watchlist.json", "watchlist_enriched.json"}


def _date_dir(date_str: str) -> Path:
    d = config.OUTPUT_DIR / date_str
    d.mkdir(parents=True, exist_ok=True)
    return d


def save_json(
    data: Any,
    date_str: str,
    filename: str,
    force: bool = False,
) -> Path:
    """
    Saves data as compact JSON to output/{date_str}/{filename}.

    Skips if file already exists and force=False (except for derived files
    like compiled.json and watchlist.json which are always overwritten).
    """
    path = _date_dir(date_str) / filename

    if path.exists() and not force and filename not in _ALWAYS_OVERWRITE:
        logger.debug(f"[output_manager] Skip (exists): {filename}")
        return path

    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        logger.debug(f"[output_manager] Saved: {filename}")
    except OSError as e:
        logger.error(f"[output_manager] Could not save {filename}: {e}")

    return path


def save_batch(
    batch: dict[str, Any],
    date_str: str,
    force: bool = False,
) -> None:
    """Saves each key in batch as {key}.json in output/{date_str}/."""
    for key, data in batch.items():
        save_json(data, date_str, f"{key}.json", force=force)
    logger.info(
        f"[output_manager] Batch saved: {len(batch)} files -> output/{date_str}/"
    )


def load_json(date_str: str, filename: str) -> Any | None:
    """Loads a previously saved JSON file. Returns None if not found or parse error."""
    path = _date_dir(date_str) / filename
    if not path.exists():
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        logger.error(f"[output_manager] Could not load {filename}: {e}")
        return None


def list_available(date_str: str) -> list[str]:
    """Returns sorted list of all .json filenames for the given date."""
    d = _date_dir(date_str)
    return sorted(p.name for p in d.glob("*.json"))


def date_dir_exists(date_str: str) -> bool:
    """Returns True if the output directory for this date already exists."""
    return (config.OUTPUT_DIR / date_str).exists()


def compile_broker_picks(date_str: str, force: bool = False) -> Path | None:
    """
    Reads all broker_picks__BROKER__PERIOD.json files for date_str and
    writes a single token-optimised broker_picks_compact.json.

    Output schema:
      {
        "_meta": {"schema": [...], "periods": [...], "brokers": [...]},
        "brokers": {"34": {"week": [[...], ...], ...}, ...}
      }

    Each row is a columnar array (no repeated field names).
    Merges top_buy + top_sell by symbol into one combined row.
    Amounts in thousands.  Empty periods/entries skipped.
    """
    available = list_available(date_str)
    broker_files = [f for f in available if f.startswith("broker_picks__")]

    if not broker_files:
        logger.warning("[output_manager] No broker-picks files found to compile.")
        return None

    # Schema: columns for each row
    schema = ["symbol", "close_price", "percent_change", "buy_quantity", "buy_amount_k", "sell_quantity", "sell_amount_k"]

    periods: set[str] = set()
    broker_ids: set[str] = set()
    brokers: dict[str, dict[str, list]] = {}

    for fname in broker_files:
        stem = fname.removesuffix(".json")
        parts = stem.split("__")
        if len(parts) != 3:
            continue
        bid, period = parts[1], parts[2]

        data = load_json(date_str, fname)
        if not data:
            continue

        top_buy = data.get("top_buy", []) or []
        top_sell = data.get("top_sell", []) or []

        if not top_buy and not top_sell:
            continue

        # Merge buy and sell by symbol
        by_sym: dict[str, dict] = {}
        for entry in top_buy:
            sym = entry.get("symbol", "")
            if sym:
                by_sym[sym] = {
                    "symbol": sym,
                    "close": entry.get("close"),
                    "chg": entry.get("chg"),
                    "buy_qty": int(float(entry.get("buy_qty") or 0)),
                    "buy_amt": int(float(entry.get("buy_amount") or 0)),
                    "sell_qty": 0,
                    "sell_amt": 0,
                }
        for entry in top_sell:
            sym = entry.get("symbol", "")
            if sym not in by_sym:
                by_sym[sym] = {
                    "symbol": sym,
                    "close": entry.get("close"),
                    "chg": entry.get("chg"),
                    "buy_qty": 0,
                    "buy_amt": 0,
                }
            by_sym[sym]["sell_qty"] = int(float(entry.get("sell_qty") or 0))
            by_sym[sym]["sell_amt"] = int(float(entry.get("sell_amount") or 0))

        rows = []
        for entry in by_sym.values():
            rows.append([
                entry["symbol"],
                entry["close"],
                entry["chg"],
                entry["buy_qty"],
                entry["buy_amt"] // 1000,
                entry["sell_qty"],
                entry["sell_amt"] // 1000,
            ])

        brokers.setdefault(bid, {})[period] = rows
        broker_ids.add(bid)
        periods.add(period)

    if not brokers:
        logger.warning("[output_manager] No broker-picks data to compile.")
        return None

    compiled = {
        "_meta": {
            "schema": schema,
            "periods": sorted(periods),
            "brokers": sorted(broker_ids),
            "units": {"quantity": "shares", "amount_k": "NPR in thousands"},
            "note": "Top 10 buy/sell picks per broker per period. buy_amount and sell_amount are in NPR thousands.",
        },
        "brokers": brokers,
    }

    out_path = _date_dir(date_str) / "broker_picks_compact.json"
    try:
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(compiled, f, ensure_ascii=False, separators=(",", ":"))
        logger.info(
            f"[output_manager] broker_picks_compact.json: "
            f"{len(brokers)} brokers, {len(periods)} periods, "
            f"{sum(len(v) for b in brokers.values() for v in b.values())} rows"
        )
    except OSError as e:
        logger.error(f"[output_manager] Could not save broker_picks_compact.json: {e}")
        return None

    return out_path


def compile_gainer_loser(date_str: str, force: bool = False) -> Path | None:
    """
    Reads looser_gainer__gainer.json and looser_gainer__looser.json for date_str
    and writes a single token-optimised gainer_loser_compact.json.

    Schema: ["symbol", "avg_50d_vol", "shares_out", "price", "pct_chg", "vol", "pub_hold"]
    """
    gainers_raw = load_json(date_str, "looser_gainer__gainer.json")
    losers_raw = load_json(date_str, "looser_gainer__looser.json")

    if not isinstance(gainers_raw, list) and not isinstance(losers_raw, list):
        logger.warning("[output_manager] No gainer/loser data to compile.")
        return None

    schema = ["symbol", "avg_50_day_volume", "outstanding_shares", "price", "percent_change", "volume", "public_holding"]

    def _row(entry: dict) -> list:
        tp = entry.get("todayprice") or {}
        sgi = entry.get("stock_general_info") or {}

        def _n(v):
            if v is None:
                return None
            try:
                return float(v)
            except (ValueError, TypeError):
                return v

        return [
            entry.get("symbol"),
            _n(entry.get("_50_d_avg_volume")),
            _n(entry.get("shares_outstanding")),
            _n(tp.get("today_price")),
            tp.get("percent_change"),
            tp.get("actual_volume"),
            _n(sgi.get("public_holding")),
        ]

    gainers = sorted(
        [_row(e) for e in (gainers_raw if isinstance(gainers_raw, list) else [])],
        key=lambda r: float(r[4] or 0), reverse=True,
    )
    losers = sorted(
        [_row(e) for e in (losers_raw if isinstance(losers_raw, list) else [])],
        key=lambda r: float(r[4] or 0),
    )

    compiled = {
        "_s": schema,
        "_note": "Daily top movers — today's data, or last trading day if market closed",
        "gainers": gainers,
        "losers": losers,
    }

    out_path = _date_dir(date_str) / "gainer_loser_compact.json"
    try:
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(compiled, f, ensure_ascii=False, separators=(",", ":"))
        logger.info(
            f"[output_manager] gainer_loser_compact.json: "
            f"{len(gainers)} gainers, {len(losers)} losers"
        )
    except OSError as e:
        logger.error(f"[output_manager] Could not save gainer_loser_compact.json: {e}")
        return None

    return out_path


def compile_nepse_index(date_str: str, force: bool = False) -> Path | None:
    """
    Reads nepse_index__NEPSE.json and writes a token-optimised
    nepse_index_compact.json with historical time series.

    Schema: ["date", "index_value"]
    """
    raw = load_json(date_str, "nepse_index__NEPSE.json")
    if not isinstance(raw, list) or not raw:
        logger.warning("[output_manager] No NEPSE index data to compile.")
        return None

    schema = ["date", "index_value"]

    rows = []
    for entry in raw:
        val = entry.get("value")
        try:
            val = float(val)
        except (ValueError, TypeError):
            pass
        rows.append([entry.get("time"), val])

    compiled = {
        "_s": schema,
        "_note": "Historical NEPSE composite index time series. date = trading day, index_value = NEPSE index point",
        "index_history": rows,
    }

    out_path = _date_dir(date_str) / "nepse_index_compact.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(compiled, f, ensure_ascii=False, separators=(",", ":"))
    logger.info(
        f"[output_manager] nepse_index_compact.json: {len(rows)} records"
    )
    return out_path


def compile_home_summary(date_str: str, force: bool = False) -> Path | None:
    """
    Reads home_summary.json and writes home_summary_compact.json
    with today, weekly, and monthly market data in columnar format.

    Merges weekly/monthly with turnover_weekly/turnover_monthly for
    cumulative turnover.  Sorted by percent_change descending within
    each section.
    """
    raw = load_json(date_str, "home_summary.json")
    if not isinstance(raw, dict):
        logger.warning("[output_manager] No home_summary data to compile.")
        return None

    def _n(v):
        if v is None:
            return None
        try:
            return float(v)
        except (ValueError, TypeError):
            return v

    # --- Today (from turnover_daily) ---
    today_rows = []
    for r in (raw.get("turnover_daily") or []):
        today_rows.append([
            r.get("symbol"),
            _n(r.get("ltp")),
            _n(r.get("percent_change")),
            _n(r.get("turn_over_sum")),
        ])
    today_rows.sort(key=lambda r: float(r[2] or 0), reverse=True)

    # --- Weekly (merge weekly + turnover_weekly) ---
    cum_weekly = {
        r["symbol"]: r.get("turn_over_sum")
        for r in (raw.get("turnover_weekly") or [])
        if r.get("symbol")
    }
    weekly_rows = []
    for r in (raw.get("weekly") or []):
        sym = r.get("symbol", "")
        weekly_rows.append([
            sym,
            _n(r.get("current_price")),
            _n(r.get("previous_price")),
            _n(r.get("percent_change")),
            r.get("volume"),
            _n(r.get("turnover")),
            _n(cum_weekly.get(sym)),
        ])
    weekly_rows.sort(key=lambda r: float(r[3] or 0), reverse=True)

    # --- Monthly (merge monthly + turnover_monthly) ---
    cum_monthly = {
        r["symbol"]: r.get("turn_over_sum")
        for r in (raw.get("turnover_monthly") or [])
        if r.get("symbol")
    }
    monthly_rows = []
    for r in (raw.get("monthly") or []):
        sym = r.get("symbol", "")
        monthly_rows.append([
            sym,
            _n(r.get("current_price")),
            _n(r.get("previous_price")),
            _n(r.get("percent_change")),
            r.get("volume"),
            _n(r.get("turnover")),
            _n(cum_monthly.get(sym)),
        ])
    monthly_rows.sort(key=lambda r: float(r[3] or 0), reverse=True)

    compiled = {
        "meta": {
            "trading_date": date_str,
            "note": "Prices reflect last traded session.",
            "section_guide": {
                "today": "Last traded day data. percent_change is vs previous trading day close.",
                "weekly": "Rolling 7-day window. previous_price is price at week start. percent_change is vs week-open.",
                "monthly": "Rolling 30-day window. previous_price is price at month start. percent_change is vs month-open.",
            },
        },
        "schema": {
            "today":   ["symbol", "last_price", "day_percent_change", "session_turnover"],
            "weekly":  ["symbol", "last_price", "week_open_price", "week_pct_change", "volume", "period_turnover", "cumulative_turnover"],
            "monthly": ["symbol", "last_price", "month_open_price", "month_pct_change", "volume", "period_turnover", "cumulative_turnover"],
        },
        "today":   today_rows,
        "weekly":  weekly_rows,
        "monthly": monthly_rows,
    }

    out_path = _date_dir(date_str) / "home_summary_compact.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(compiled, f, ensure_ascii=False, separators=(",", ":"))
    logger.info(
        f"[output_manager] home_summary_compact.json: "
        f"{len(today_rows)} today, {len(weekly_rows)} weekly, {len(monthly_rows)} monthly"
    )
    return out_path


TRADER_VOLUME_SENTIMENT_SCHEMA = [
    "symbol",
    "bulk_transactions", "bulk_transactions_percent",
    "match_amount", "match_amount_percent",
    "mkt_buy", "mkt_buy_percent",
    "mkt_sell", "mkt_sell_percent",
    "mkt_ratio",
    "buy_amount", "buy_amount_percent",
    "sell_amount", "sell_amount_percent",
    "amount_ratio",
    "traded_amount",
    "total_transactions",
    "bull_percentage",
    "bear_percentage",
]


def normalize_trader_volume_sentiment(raw: Any, period: str) -> dict | None:
    """
    Normalizes either a raw /sastoshare/ajax/buy-sell-depth response (list of dicts)
    or an already-compacted {schema, data} dict into the canonical columnar format.
    """
    if not isinstance(raw, dict) or "data" not in raw:
        return None

    data = raw.get("data")
    if not isinstance(data, list):
        return None

    # Already normalized columnar format
    if raw.get("schema") and (not data or isinstance(data[0], list)):
        return raw

    rows = []
    for item in data:
        if not isinstance(item, dict):
            continue
        try:
            bulk_t = float(item.get("bulk_trans", 0))
            match_v = float(item.get("match_val", 0))
            mkt_b = float(item.get("buy_mkt", 0))
            mkt_s = float(item.get("sell_mkt", 0))
            buy_v = float(item.get("buy_val", 0))
            sell_v = float(item.get("sell_val", 0))
            traded_v = float(item.get("traded_val", 0))
            total_t = float(item.get("total_trans", 0))
        except (ValueError, TypeError):
            continue
        if traded_v == 0:
            continue
        rows.append([
            item.get("symbol", ""),
            bulk_t, round(bulk_t / traded_v * 100, 1),
            match_v, round(match_v / traded_v * 100, 1),
            mkt_b, round(mkt_b / traded_v * 100, 1),
            mkt_s, round(mkt_s / traded_v * 100, 1),
            round(mkt_b / mkt_s, 2) if mkt_s else None,
            buy_v, round(buy_v / traded_v * 100, 1),
            sell_v, round(sell_v / traded_v * 100, 1),
            round(buy_v / sell_v, 2) if sell_v else None,
            traded_v,
            int(total_t),
            None,  # bull_percentage - formula TBD
            None,  # bear_percentage - formula TBD
        ])

    return {
        "schema": list(TRADER_VOLUME_SENTIMENT_SCHEMA),
        "data": rows,
        "period": period,
        "_note": "All amounts in NPR. bull_percentage and bear_percentage TBD - formula pending",
    }


def compile_trader_volume_sentiment(date_str: str, force: bool = False) -> Path | None:
    """
    Reads trader_volume_sentiment_{1D,1W,1M,3M}.json files and writes
    trader_volume_sentiment_compact.json with all periods merged.
    Handles both raw API dicts and pre-normalized columnar files.
    """
    out_path = _date_dir(date_str) / "trader_volume_sentiment_compact.json"
    if out_path.exists() and not force:
        return out_path

    periods = ["1D", "1W", "1M", "3M"]
    merged = {}
    schema = None
    for tl in periods:
        raw = load_json(date_str, f"trader_volume_sentiment_{tl}.json")
        normalized = normalize_trader_volume_sentiment(raw, tl)
        if normalized and normalized.get("data"):
            if schema is None:
                schema = normalized.get("schema", [])
            merged[tl] = normalized["data"]
    if not merged:
        logger.warning("[output_manager] No trader volume sentiment data to compile.")
        return None
    compact = {"schema": schema or list(TRADER_VOLUME_SENTIMENT_SCHEMA), "periods": merged}
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(compact, f, ensure_ascii=False, separators=(",", ":"))
    total = sum(len(v) for v in merged.values())
    logger.info(f"[output_manager] trader_volume_sentiment_compact.json: {total} total rows across {len(merged)} periods")
    return out_path


def compile_dividend_history(date_str: str, force: bool = False) -> Path | None:
    """Reads dividend_history.json and writes dividend_history_compact.json."""
    raw = load_json(date_str, "dividend_history.json")
    if not isinstance(raw, list) or not raw:
        logger.warning("[output_manager] No dividend history data to compile.")
        return None

    schema = ["symbol", "fiscal_year", "bonus_dividend", "cash_dividend", "total_dividend",
              "payout_ratio", "year_over_year_growth", "calculation_date"]

    def _n(v):
        if v is None:
            return None
        try:
            return float(v)
        except (ValueError, TypeError):
            return v

    rows = []
    for r in raw:
        rows.append([
            r.get("symbol"),
            r.get("fiscal_year"),
            _n(r.get("bonus")),
            _n(r.get("cash")),
            _n(r.get("total")),
            r.get("payout_ratio"),
            r.get("yoy_growth"),
            r.get("calc_date"),
        ])

    compiled = {
        "meta": {
            "description": "Historical dividend data for NEPSE-listed companies. Values are percentages of face value (Rs. 100).",
            "field_notes": {
                "bonus_dividend": "Stock dividend as percentage of face value",
                "cash_dividend": "Cash dividend as percentage of face value",
                "total_dividend": "Sum of bonus and cash dividends",
                "payout_ratio": "Dividend payout ratio (percentage)",
                "year_over_year_growth": "Year-over-year growth of total dividend (percentage)",
                "calculation_date": "Date this record was calculated",
            },
        },
        "schema": schema,
        "dividend_history": rows,
    }

    out_path = _date_dir(date_str) / "dividend_history_compact.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(compiled, f, ensure_ascii=False, separators=(",", ":"))
    logger.info(
        f"[output_manager] dividend_history_compact.json: {len(rows)} records"
    )
    return out_path


def compile_promoter_lock(date_str: str, force: bool = False) -> Path | None:
    """
    Reads promoter_lock.json, keeps records with lock expiry within a
    6-month window (±3 months from today), and writes promoter_lock_compact.json.

    Includes both upcoming expiries (next 90 days) and recently unlocked
    (last 90 days). Far-future and long-expired locks are dropped.
    """
    raw = load_json(date_str, "promoter_lock.json")
    if not isinstance(raw, list) or not raw:
        logger.warning("[output_manager] No promoter lock data to compile.")
        return None

    schema = [
        "symbol", "listed_date", "public_holding", "promoter_holding",
        "end_of_lock_period", "price_before_1_month",
        "price_after_1_month", "mf_lock_date",
        "shares_outstanding", "close", "formatted_sector",
    ]

    def _n(v):
        if v is None:
            return None
        try:
            return float(v)
        except (ValueError, TypeError):
            return v

    from datetime import datetime, timedelta
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    three_months_ahead = today + timedelta(days=90)
    three_months_ago = today - timedelta(days=90)

    rows = []
    dropped = 0

    for r in raw:
        expiry = r.get("end_of_lock_period")
        if not expiry:
            dropped += 1
            continue
        try:
            exp_date = datetime.strptime(expiry, "%Y-%m-%d")
        except ValueError:
            dropped += 1
            continue

        # Keep ±90 days window: recently unlocked or upcoming expiry
        if exp_date < three_months_ago or exp_date > three_months_ahead:
            dropped += 1
            continue

        md = r.get("master_data") or {}
        pr = r.get("price") or {}
        si = r.get("stockinfo") or {}

        rows.append([
            r.get("symbol"),
            r.get("listed_date"),
            _n(r.get("public_holding")),
            _n(r.get("promoter_holding")),
            expiry,
            r.get("price_before_1_month"),
            r.get("price_after_1_month"),
            r.get("mf_lock_date"),
            _n(md.get("shares_outstanding")),
            pr.get("close"),
            si.get("formatted_sector"),
        ])

    compiled = {
        "meta": {
            "description": "NEPSE promoter lock-in expiry data. Holdings are decimal fractions (0.8 = 80%). Price change fields are decimal returns around the lock expiry date.",
            "field_notes": {
                "symbol": "Stock ticker symbol",
                "listed_date": "Date the stock was listed on NEPSE",
                "public_holding": "Fraction of shares held by public",
                "promoter_holding": "Fraction of shares held by promoters",
                "end_of_lock_period": "Date promoter lock-in period ends",
                "price_before_1_month": "Price return 1 month before lock expiry (decimal)",
                "price_after_1_month": "Price return 1 month after lock expiry (decimal)",
                "mf_lock_date": "Date mutual fund lock-in ends (if applicable)",
                "shares_outstanding": "Total shares outstanding",
                "close": "Latest closing price (NPR)",
                "formatted_sector": "Market sector",
            },
        },
        "schema": schema,
        "promoter_unlock": rows,
    }

    out_path = _date_dir(date_str) / "promoter_lock_compact.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(compiled, f, ensure_ascii=False, separators=(",", ":"))
    logger.info(
        f"[output_manager] promoter_lock_compact.json: "
        f"{len(rows)} records ({dropped} dropped — only next-90-day expiries kept)"
    )
    return out_path


def compile_top_accumulation(date_str: str, force: bool = False) -> list[Path]:
    """
    Reads top_accumulation__{period}.json and top_distribution__{period}.json
    for each CONFIRMED_RANGE and writes token-optimised compact versions.

    Raw format:
        {"42": [{"broker": "HFIN", "qty": 16335777, "percent": "11.64 %"}, ...]}

    Compact format:
        {"schema": ["symbol", "quantity", "percent"], "42": [["HFIN", 16335777, 11.64], ...]}
    """
    import config as _cfg
    paths: list[Path] = []

    for prefix in ("top_accumulation", "top_distribution"):
        for period in _cfg.CONFIRMED_RANGES:
            fname = f"{prefix}__{period}.json"
            data = load_json(date_str, fname)
            if not isinstance(data, dict) or not data:
                logger.warning(f"[output_manager] No {prefix}__{period} data to compile.")
                continue

            compact: dict = {"schema": ["symbol", "quantity", "percent"]}
            total_rows = 0
            for broker_id, entries in sorted(data.items()):
                if not isinstance(entries, list):
                    continue
                rows = []
                for entry in entries:
                    if not isinstance(entry, dict):
                        continue
                    sym = entry.get("broker", "")
                    qty = entry.get("qty")
                    pct_raw = str(entry.get("percent", "0"))
                    pct = _safe_num(pct_raw)
                    if sym:
                        rows.append([sym, qty, pct])
                if rows:
                    compact[broker_id] = rows
                    total_rows += len(rows)

            out_path = _date_dir(date_str) / f"{prefix}_{period}_compact.json"
            with open(out_path, "w", encoding="utf-8") as f:
                json.dump(compact, f, ensure_ascii=False, separators=(",", ":"))

            logger.info(
                f"[output_manager] {prefix}_{period}_compact.json: "
                f"{len(compact) - 1} brokers, {total_rows} rows"
            )
            paths.append(out_path)

    return paths


def _safe_num(raw: str) -> float:
    """Parse a string like '11.64 %' or '-2.31' into a float. Returns 0.0 on failure."""
    if not isinstance(raw, str):
        try:
            return float(raw)
        except (ValueError, TypeError):
            return 0.0
    cleaned = raw.replace("%", "").replace(",", "").strip()
    try:
        return float(cleaned)
    except (ValueError, TypeError):
        return 0.0


def trim_floor_sheet(data: dict, head: int = 5, tail: int = 5) -> dict:
    """Trim floor_sheet to first `head` + last `tail` entries for compact storage."""
    if not isinstance(data, dict):
        return data
    fs = data.get("floor_sheet")
    if not isinstance(fs, list) or len(fs) <= head + tail:
        return data
    trimmed = dict(data)
    trimmed["floor_sheet"] = fs[:head] + fs[-tail:]
    return trimmed


def compile_broker_holdings(
    date_str: str, symbol: str, force: bool = False, data_by_range: dict | None = None,
) -> Path | None:
    """
    Writes broker_holdings_{symbol}_compact.json aggregating per‑broker positions.

    When data_by_range is provided (dict mapping period → API response), uses it
    directly — this avoids the bug where trimmed raw files lose middle trades.
    Otherwise falls back to reading from saved broker_holdings__{symbol}__{range}.json.

    Aggregates per‑broker net positions, weighted‑average costs, and gains:

    Raw format:
        {"floor_sheet": [{"a":"3250","b":"50","s":"49","q":"10","date":"2026-04-16"},...], "ltp": 310}

    Compact (broker‑summary) format:
        {"schema":["broker","buy_qty","buy_avg","sell_qty","sell_avg","hold_qty","hold_avg","gain_pct"],
         "ranges":{"month":{"ltp":310,"brokers":[[50,44307,308.36,1150,309.29,43157,308.34,0.54],...]}, ...}}

    Metrics (per range):
        hold_qty = buy_qty - sell_qty        (net positive holding)
        buy_avg  = buy_val / buy_qty
        sell_avg = sell_val / sell_qty  (or null if zero sells)
        hold_avg = (buy_val - sell_val) / hold_qty
        gain_pct = (ltp - hold_avg) / hold_avg * 100

    Sorted by hold_qty descending; top 10 (highest holders) + bottom 10
    (highest distributors/sellers) included per range.
    """
    import config as _cfg
    ranges: dict = {}
    total_brokers = 0
    any_data = False

    for period in _cfg.BROKER_HOLDING_RANGES:
        if data_by_range and period in data_by_range:
            data = data_by_range[period]
        else:
            fname = f"broker_holdings__{symbol}__{period}.json"
            data = load_json(date_str, fname)
        if not isinstance(data, dict):
            continue
        fs = data.get("floor_sheet", [])
        if not isinstance(fs, list) or not fs:
            continue
        ltp = data.get("ltp")
        if ltp is None:
            continue

        # ---- aggregate per broker ----
        brokers: dict[str, dict] = {}
        for t in fs:
            if not isinstance(t, dict):
                continue
            b = t.get("b")
            s = t.get("s")
            try:
                q = int(t.get("q", 0))
                a = int(t.get("a", 0))
            except (ValueError, TypeError):
                continue
            if not b or not s or q <= 0:
                continue
            # buyer side
            brokers.setdefault(b, {"buy_qty": 0, "buy_val": 0, "sell_qty": 0, "sell_val": 0})
            brokers[b]["buy_qty"] += q
            brokers[b]["buy_val"] += a
            # seller side
            brokers.setdefault(s, {"buy_qty": 0, "buy_val": 0, "sell_qty": 0, "sell_val": 0})
            brokers[s]["sell_qty"] += q
            brokers[s]["sell_val"] += a

        # ---- compute derived metrics (include all brokers, positive and negative) ----
        rows = []
        for bro, v in brokers.items():
            net = v["buy_qty"] - v["sell_qty"]
            if net == 0 and v["buy_qty"] == 0 and v["sell_qty"] == 0:
                continue
            buy_avg = round(v["buy_val"] / v["buy_qty"], 2) if v["buy_qty"] else None
            sell_avg = round(v["sell_val"] / v["sell_qty"], 2) if v["sell_qty"] else None
            hold_avg = round((v["buy_val"] - v["sell_val"]) / net, 2) if net else None
            gain = round((ltp - hold_avg) / hold_avg * 100, 2) if hold_avg else None
            rows.append([
                int(bro),
                v["buy_qty"],
                buy_avg,
                v["sell_qty"] or 0,
                sell_avg,
                net,
                hold_avg,
                gain,
            ])

        if not rows:
            continue

        # sort by hold_qty descending, keep top 10 + bottom 10
        rows.sort(key=lambda r: r[5], reverse=True)
        top10 = rows[:10]
        bottom10 = rows[-10:] if len(rows) > 10 else []
        # deduplicate if < 20 total (top and bottom overlap)
        seen = set()
        final = []
        for r in top10 + bottom10:
            key = r[0]
            if key not in seen:
                seen.add(key)
                final.append(r)
        ranges[period] = {"ltp": ltp, "brokers": final}
        total_brokers += len(final)
        any_data = True

    if not any_data:
        logger.warning(f"[output_manager] No broker holdings data for {symbol}.")
        return None

    compiled = {
        "schema": ["broker", "buy_qty", "buy_avg", "sell_qty", "sell_avg", "hold_qty", "hold_avg", "gain_pct"],
        "ranges": ranges,
    }

    out_path = _date_dir(date_str) / f"broker_holdings_{symbol}_compact.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(compiled, f, ensure_ascii=False, separators=(",", ":"))

    logger.info(
        f"[output_manager] broker_holdings_{symbol}_compact.json: "
        f"{len(ranges)} ranges, {total_brokers} brokers"
    )
    return out_path


def compile_broker_holding_changes(date_str: str, symbol: str, force: bool = False) -> Path | None:
    """
    Reads broker_holding_changes__{symbol}.json and writes
    broker_holding_changes_{symbol}_compact.json — per-period net buy/sell arrays.
    Schema: [broker_id, net_shares] where positive=buying, negative=selling.
    """
    data = load_json(date_str, f"broker_holding_changes__{symbol}.json")
    if not isinstance(data, dict):
        logger.warning(f"[output_manager] No broker_holding_changes data for {symbol}.")
        return None

    stock_data = data.get(symbol, data)
    periods = ["one_day", "one_week", "one_month", "six_month"]
    schema = ["broker", "net_shares"]
    result: dict = {"schema": schema}
    total_rows = 0

    for pd in periods:
        # Net buying (descending — positive values)
        buy_rows = []
        for entry in (stock_data.get(pd) or []):
            if isinstance(entry, dict) and entry.get("broker"):
                buy_rows.append([str(entry["broker"]), entry.get("value")])
                total_rows += 1

        # Net selling (ascending — negative values)
        sell_rows = []
        for entry in (stock_data.get(f"{pd}_asc") or []):
            if isinstance(entry, dict) and entry.get("broker"):
                sell_rows.append([str(entry["broker"]), entry.get("value")])
                total_rows += 1

        if buy_rows or sell_rows:
            result[pd] = {"buy": buy_rows, "sell": sell_rows}

    if not any(k in periods for k in result):
        logger.warning(f"[output_manager] No broker_holding_changes data for {symbol}.")
        return None

    out_path = _date_dir(date_str) / f"broker_holding_changes_{symbol}_compact.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, separators=(",", ":"))
    logger.info(
        f"[output_manager] broker_holding_changes_{symbol}_compact.json: "
        f"{total_rows} flow rows"
    )
    return out_path


def compile_price_summary(date_str: str, symbol: str, force: bool = False) -> Path | None:
    """
    Reads price_summary__{symbol}.json, filters to last 30 days,
    and writes price_summary_{symbol}_compact.json.
    """
    from datetime import datetime, timedelta
    cutoff = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=30)

    data = load_json(date_str, f"price_summary__{symbol}.json")
    if not isinstance(data, list):
        logger.warning(f"[output_manager] No price_summary data for {symbol}.")
        return None

    rows = []
    dropped = 0
    for r in data:
        dt_str = r.get("date", "")
        try:
            if datetime.strptime(dt_str[:10], "%Y-%m-%d") < cutoff:
                dropped += 1
                continue
        except ValueError:
            pass
        rows.append([dt_str[:10], r.get("close"), r.get("volume")])

    if not rows:
        logger.warning(f"[output_manager] No recent price_summary data for {symbol}.")
        return None

    result = {
        "meta": {
            "symbol": symbol,
            "description": "Daily price and volume history. Filtered to last 30 trading days.",
            "schema": ["date", "close_price", "volume"],
        },
        "price_history": rows,
    }

    out_path = _date_dir(date_str) / f"price_summary_{symbol}_compact.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, separators=(",", ":"))
    logger.info(
        f"[output_manager] price_summary_{symbol}_compact.json: "
        f"{len(rows)} rows ({dropped} older than 30 days dropped)"
    )
    return out_path


def compile_sector_growth(date_str: str, sector: str, force: bool = False) -> Path | None:
    """
    Reads sector_growth__{sector}.json and writes sector_growth_{sector}_compact.json.

    Optimized format: per-stock dict of {particular: [3yr_cagr, 5yr_cagr]}.
    Drops symbols and particulars where all values are null.
    """
    data = load_json(date_str, f"sector_growth__{sector}.json")
    if not isinstance(data, list) or not data:
        logger.warning(f"[output_manager] No sector growth data for {sector}.")
        return None

    def _n(v):
        if v is None or str(v) == "NaN":
            return None
        try:
            return round(float(v), 5)
        except (ValueError, TypeError):
            return None

    cagr_data: dict[str, dict[str, list]] = {}
    particulars_order: dict[int, str] = {}
    all_syms: set[str] = set()
    has_data: set[str] = set()  # particulars that have at least one non-null value anywhere

    for r in data:
        sym = r.get("symbol", "")
        part = r.get("particular", "")
        order = r.get("order")
        yr3 = _n(r.get("_3yr_cagr"))
        yr5 = _n(r.get("_5yr_cagr"))

        all_syms.add(sym)
        if order is not None:
            particulars_order[int(order)] = part

        if yr3 is None and yr5 is None:
            continue

        has_data.add(part)
        cagr_data.setdefault(sym, {})[part] = [yr3, yr5]

    # Detect all-zero/nil particulars (like SharePremium where all values are 0 or null)
    for part in list(has_data):
        all_nil = True
        for sym_data in cagr_data.values():
            vals = sym_data.get(part, [None, None])
            if vals[0] != 0.0 and vals[0] is not None:
                all_nil = False
                break
            if vals[1] != 0.0 and vals[1] is not None:
                all_nil = False
                break
        if all_nil:
            has_data.discard(part)
            for sym_data in cagr_data.values():
                sym_data.pop(part, None)

    # Omitted: particulars that NEVER have data across any symbol
    all_parts = {v for v in particulars_order.values()}
    omitted_particulars = sorted(all_parts - has_data)

    # Drop symbols with no data
    omitted_symbols = sorted(all_syms - set(cagr_data.keys()))
    for sym in omitted_symbols:
        cagr_data.pop(sym, None)

    if not cagr_data:
        logger.warning(f"[output_manager] No sector growth data for {sector} after filtering.")
        return None

    result = {
        "meta": {
            "description": f"NEPSE {sector} sector financial metric CAGR. Values are decimal growth rates (0.15 = 15% CAGR).",
            "field_notes": {"3yr_cagr": "3-year compound annual growth rate", "5yr_cagr": "5-year compound annual growth rate"},
            "particulars_order": {k: v for k, v in sorted(particulars_order.items()) if v not in omitted_particulars},
            "omitted_symbols": omitted_symbols,
            "omitted_particulars": sorted(omitted_particulars),
            "omission_reason": "All values null — no data available",
        },
        "schema": ["3yr_cagr", "5yr_cagr"],
        "cagr_data": cagr_data,
    }

    out_path = _date_dir(date_str) / f"sector_growth_{sector}_compact.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, separators=(",", ":"))
    logger.info(
        f"[output_manager] sector_growth_{sector}_compact.json: "
        f"{len(cagr_data)} symbols, {sum(len(v) for v in cagr_data.values())} rows"
    )
    return out_path


def compile_price_performance(date_str: str, symbol: str, force: bool = False) -> Path | None:
    """
    Reads price_performance__{symbol}.json and writes
    price_performance_{symbol}_compact.json.

    The raw API returns a monthly_trend array with mixed symbols
    (NEPSE index + the requested stock). The compact extracts only
    the stock's row and keeps return fields as a flat array.
    """
    data = load_json(date_str, f"price_performance__{symbol}.json")
    if not isinstance(data, dict) or not data:
        return None

    mt = data.get("monthly_trend", [])
    if not isinstance(mt, list) or not mt:
        return None

    # Find the row matching the requested symbol
    stock_row = None
    for row in mt:
        if row.get("symbol") == symbol:
            stock_row = row
            break

    if not stock_row:
        logger.warning(f"[output_manager] {symbol} not found in price_performance__{symbol}.json")
        return None

    fields = [
        "today_return", "one_week_return", "one_month_return",
        "three_month_return", "six_month_return", "one_year_return",
        "two_year_return", "five_year_return",
    ]

    def _pct(v):
        if v is None or str(v).strip() in ("", "-", "null", "N/A"):
            return None
        try:
            return round(float(v), 2)
        except (ValueError, TypeError):
            return None

    values = [_pct(stock_row.get(f)) for f in fields]

    result = {
        "meta": {
            "symbol": symbol,
            "description": "Price performance returns for various time periods (%).",
            "schema": fields,
        },
        "data": values,
    }

    out_path = _date_dir(date_str) / f"price_performance_{symbol}_compact.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, separators=(",", ":"))
    logger.info(f"[output_manager] price_performance_{symbol}_compact.json: {len(fields)} fields")
    return out_path


def compile_stock_financials(date_str: str, symbol: str, force: bool = False) -> Path | None:
    """
    Reads stock_financials__{symbol}.json, keeps only last 2 fiscal years
    (excluding 72073), and writes stock_financials_{symbol}_compact.json.
    """
    data = load_json(date_str, f"stock_financials__{symbol}.json")
    if not isinstance(data, list) or not data:
        logger.warning(f"[output_manager] No stock_financials data for {symbol}.")
        return None

    schema = ["fiscal_year_value", "fiscal_year", "sector", "particular", "value"]
    by_year: dict[str, list] = {}
    for row in data:
        fyv = str(row.get("fiscal_year_value", ""))
        if fyv and fyv != "72073":
            by_year.setdefault(fyv, []).append([
                fyv,
                row.get("fiscal_year"),
                row.get("sector"),
                row.get("particular"),
                row.get("value"),
            ])

    recent_years = sorted(by_year.keys(), reverse=True)[:1]
    rows = []
    for fy in recent_years:
        rows.extend(by_year[fy])

    if not rows:
        logger.warning(f"[output_manager] No stock_financials data for {symbol} after filtering.")
        return None

    compiled = {"schema": schema, "data": rows}

    out_path = _date_dir(date_str) / f"stock_financials_{symbol}_compact.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(compiled, f, ensure_ascii=False, separators=(",", ":"))
    logger.info(
        f"[output_manager] stock_financials_{symbol}_compact.json: "
        f"{len(rows)} records, years={recent_years}"
    )
    return out_path
