"""
consolidator.py — Merges per‑symbol/range/sector compact intermediates into
unified {type}_compact.json files (one per API type).

Idempotent — safe to re‑run.  Merges whatever intermediates exist; logs
missing symbols rather than failing.  Each output includes a _fetched_at
timestamp for staleness detection.

Pipeline:
  output_manager compilers → per‑symbol/range compact intermediates
  consolidator.py          → 13 unified {type}_compact.json
  compiler.py              → compiled.json (AI‑ready)
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import config
import logger
import output_manager


# ══════════════════════════════════════════════════════════════════════════════
# Helpers
# ══════════════════════════════════════════════════════════════════════════════

def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _write_compact(date_str: str, type_name: str, payload: dict[str, Any]) -> Path:
    """Write a unified compact file with _fetched_at timestamp."""
    payload["_fetched_at"] = _now_iso()
    out_path = output_manager._date_dir(date_str) / f"{type_name}_compact.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
    return out_path


def _load_intermediate(date_str: str, stem: str) -> dict | list | None:
    """Load a per‑symbol/range intermediate compact file, stripping _compact suffix if needed."""
    data = output_manager.load_json(date_str, f"{stem}_compact.json")
    if data is None:
        data = output_manager.load_json(date_str, f"{stem}.json")
    return data


# ══════════════════════════════════════════════════════════════════════════════
# Range‑split merges
# ══════════════════════════════════════════════════════════════════════════════

def consolidate_top_accumulation(date_str: str) -> Path | None:
    """Merge top_accumulation_{today,1_week,2_week}_compact → top_accumulation_compact."""
    merged: dict[str, Any] = {}
    for rng in ("today", "1_week", "2_week"):
        data = _load_intermediate(date_str, f"top_accumulation_{rng}")
        if data:
            merged[rng] = data
    if not merged:
        logger.warning("[consolidator] No top_accumulation intermediates to merge.")
        return None
    path = _write_compact(date_str, "top_accumulation", merged)
    logger.info(f"[consolidator] top_accumulation_compact.json ({len(merged)} ranges)")
    return path


def consolidate_top_distribution(date_str: str) -> Path | None:
    """Merge top_distribution_{today,1_week,2_week}_compact → top_distribution_compact."""
    merged: dict[str, Any] = {}
    for rng in ("today", "1_week", "2_week"):
        data = _load_intermediate(date_str, f"top_distribution_{rng}")
        if data:
            merged[rng] = data
    if not merged:
        logger.warning("[consolidator] No top_distribution intermediates to merge.")
        return None
    path = _write_compact(date_str, "top_distribution", merged)
    logger.info(f"[consolidator] top_distribution_compact.json ({len(merged)} ranges)")
    return path


# ══════════════════════════════════════════════════════════════════════════════
# Per‑symbol merges
# ══════════════════════════════════════════════════════════════════════════════

def _merge_per_symbol(date_str: str, type_name: str) -> Path | None:
    """
    Generic per‑symbol merge.  Reads all {type_name}_{SYM}_compact.json
    intermediates and writes {type_name}_compact.json → {SYM: data}.
    """
    merged: dict[str, Any] = {}
    missing = 0
    for fname in output_manager.list_available(date_str):
        stem = fname.removesuffix(".json")
        # Match: {type_name}_{SYM}_compact   (not {type_name}_compact itself)
        prefix = f"{type_name}_"
        suffix = "_compact"
        if stem.startswith(prefix) and stem.endswith(suffix):
            sym = stem[len(prefix):-len(suffix)]
            if not sym:
                continue
            data = _load_intermediate(date_str, f"{type_name}_{sym}")
            if data:
                merged[sym] = data
            else:
                missing += 1
    if not merged:
        logger.warning(f"[consolidator] No {type_name} intermediates to merge.")
        return None
    if missing:
        logger.warning(f"[consolidator] {type_name}: {missing} symbol(s) had no intermediate data.")
    path = _write_compact(date_str, type_name, merged)
    logger.info(f"[consolidator] {type_name}_compact.json ({len(merged)} symbols)")
    return path


def consolidate_broker_holdings(date_str: str) -> Path | None:
    return _merge_per_symbol(date_str, "broker_holdings")


def consolidate_broker_holding_changes(date_str: str) -> Path | None:
    return _merge_per_symbol(date_str, "broker_holding_changes")


def consolidate_price_summary(date_str: str) -> Path | None:
    return _merge_per_symbol(date_str, "price_summary")


def consolidate_price_performance(date_str: str) -> Path | None:
    return _merge_per_symbol(date_str, "price_performance")


def consolidate_stock_financials(date_str: str) -> Path | None:
    return _merge_per_symbol(date_str, "stock_financials")


# ══════════════════════════════════════════════════════════════════════════════
# Per‑sector merge
# ══════════════════════════════════════════════════════════════════════════════

def consolidate_sector_growth(date_str: str) -> Path | None:
    """
    Merge sector_growth_{SECTOR}_compact → sector_growth_compact.
    """
    merged: dict[str, Any] = {}
    missing = 0
    for sector in config.KNOWN_SECTORS:
        data = _load_intermediate(date_str, f"sector_growth_{sector}")
        if data:
            merged[sector] = data
        else:
            missing += 1
    if not merged:
        logger.warning("[consolidator] No sector_growth intermediates to merge.")
        return None
    if missing:
        logger.warning(f"[consolidator] sector_growth: {missing} sector(s) had no intermediate data.")
    path = _write_compact(date_str, "sector_growth", merged)
    logger.info(f"[consolidator] sector_growth_compact.json ({len(merged)} sectors)")
    return path


# ══════════════════════════════════════════════════════════════════════════════
# Orchestrator
# ══════════════════════════════════════════════════════════════════════════════

def consolidate_all(date_str: str) -> dict[str, Path | None]:
    """
    Run all merge functions.  Returns {type_name: output_path_or_None}.
    Idempotent — safe to call multiple times.
    """
    logger.info(f"[consolidator] Merging compacts for {date_str}...")
    results: dict[str, Path | None] = {}

    # Range merges
    results["top_accumulation"] = consolidate_top_accumulation(date_str)
    results["top_distribution"] = consolidate_top_distribution(date_str)

    # Per‑symbol merges
    results["broker_holdings"] = consolidate_broker_holdings(date_str)
    results["broker_holding_changes"] = consolidate_broker_holding_changes(date_str)
    results["price_summary"] = consolidate_price_summary(date_str)
    results["price_performance"] = consolidate_price_performance(date_str)
    results["stock_financials"] = consolidate_stock_financials(date_str)

    # Per‑sector merge
    results["sector_growth"] = consolidate_sector_growth(date_str)

    done = sum(1 for p in results.values() if p is not None)
    skipped = len(results) - done
    logger.info(f"[consolidator] Done: {done} merged, {skipped} skipped (no data)")
    return results
