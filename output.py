"""
output.py - Terminal output and file generation.

Rules:
  - Use rich library for terminal formatting.
  - Save both JSON and HTML on every run.
  - HTML must be self-contained - no external dependencies or CDN links.
  - Supports both new watchlist format and legacy buy/sell watchlist format.
"""

import json
import re
from datetime import datetime
from html import escape as html_escape
from pathlib import Path

from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich import box

import config
import logger

console = Console()


def _normalise_watchlist_data(data: dict) -> dict:
    """Normalises both new and legacy schema into a consistent format for output."""
    result = {
        "analysis_date": data.get("analysis_date", datetime.now().strftime("%Y-%m-%d")),
        "market_comment": data.get("market_comment") or data.get("market_summary", ""),
        "watchlist": [],
        "excluded_caution_stocks": data.get("excluded_caution_stocks") or data.get("caution_stocks", []),
    }

    if "watchlist" in data:
        result["watchlist"] = data["watchlist"]
    elif "buy_watchlist" in data:
        for item in data.get("buy_watchlist", []):
            entry = {
                "rank": item.get("rank"),
                "symbol": item.get("symbol", ""),
                "ltp": item.get("ltp"),
                "score": item.get("score"),
                "trend": item.get("signal_trend", ""),
                "risk_flags": item.get("risk_flags", []),
            }
            if "reason" in item:
                entry["reason"] = item["reason"]
            if "confidence" in item:
                entry["confidence"] = item["confidence"]
            result["watchlist"].append(entry)

    if "sell_watchlist" in data:
        result["sell_watchlist"] = data.get("sell_watchlist", [])
    elif "excluded_caution_stocks" not in data:
        pass

    return result


def print_watchlist(watchlist_data: dict, nepse_index, nepse_change_pct) -> None:
    """
    Prints the full watchlist to the terminal.
    Supports both new (watchlist) and legacy (buy_watchlist/sell_watchlist) formats.
    """
    data = _normalise_watchlist_data(watchlist_data)
    date_str = data["analysis_date"]
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date_str):
        date_str = datetime.now().strftime("%Y-%m-%d")

    index_str = ""
    if nepse_index is not None:
        change = nepse_change_pct if nepse_change_pct is not None else 0
        arrow = "UP" if change >= 0 else "DOWN"
        index_str = f"  |  NEPSE {arrow} {nepse_change_pct:+.2f}%"

    console.print()
    console.print(Panel(
        f"[bold blue]NEPSE INTELLIGENCE[/bold blue]  |  {date_str}{index_str}",
        box=box.DOUBLE_EDGE, style="blue",
    ))

    market_note = data.get("market_comment", "")
    if market_note:
        console.print(f"\n[dim]{market_note}[/dim]")

    buy_list = data.get("watchlist", [])
    if buy_list:
        console.print()
        t = Table(
            title="BUY WATCHLIST", box=box.SIMPLE_HEAD,
            style="green", title_style="bold green",
        )
        t.add_column("#", style="dim", width=3)
        t.add_column("Symbol", style="bold")
        t.add_column("LTP", justify="right")
        t.add_column("Score", justify="right", style="cyan")
        t.add_column("Trend", style="yellow")
        t.add_column("Risk Flags")
        t.add_column("Details", max_width=55)

        for item in buy_list:
            rank = str(item.get("rank", ""))
            sym = item.get("symbol", "")
            ltp = str(item.get("ltp") or "-")
            score_val = item.get("score")
            score_str = f"{score_val:.1f}" if isinstance(score_val, (int, float)) else str(score_val or "")
            trend = item.get("trend", "")
            flags = ", ".join(item.get("risk_flags") or []) or "-"

            details_parts = []
            if item.get("reason"):
                details_parts.append(item["reason"][:80])
            net_buy = item.get("net_weekly_buy")
            if net_buy and isinstance(net_buy, dict):
                nq = net_buy.get("net_qty")
                na = net_buy.get("net_amount")
                if nq is not None:
                    details_parts.append(f"net_qty={nq}")
                if na is not None:
                    details_parts.append(f"net_amt={na}")
            details = " | ".join(str(p) for p in details_parts) if details_parts else ""

            t.add_row(rank, sym, ltp, score_str, trend, flags, details)
        console.print(t)

    sell_list = data.get("sell_watchlist", [])
    if sell_list:
        console.print()
        t = Table(
            title="SELL / EXIT WATCHLIST", box=box.SIMPLE_HEAD,
            style="red", title_style="bold red",
        )
        t.add_column("#", style="dim", width=3)
        t.add_column("Symbol", style="bold")
        t.add_column("LTP", justify="right")
        t.add_column("Conf", style="cyan")
        t.add_column("Trend")
        t.add_column("Brokers")
        t.add_column("Reason", max_width=55)

        for item in sell_list:
            t.add_row(
                str(item.get("rank", "")),
                item.get("symbol", ""),
                str(item.get("ltp") or "-"),
                item.get("confidence") or item.get("signal_trend", ""),
                item.get("signal_trend", ""),
                ", ".join(str(b) for b in (item.get("key_brokers") or [])),
                (item.get("reason") or "")[:80],
            )
        console.print(t)

    excluded = data.get("excluded_caution_stocks", [])
    if excluded:
        syms = []
        for c in excluded:
            if isinstance(c, dict):
                syms.append(f"{c.get('symbol', '')} ({c.get('reason', 'conflicted')})")
            else:
                syms.append(str(c))
        console.print()
        console.print(
            f"[yellow]EXCLUDED CAUTION:[/yellow]  "
            f"{', '.join(syms)}"
        )

    console.print()


def save_output(watchlist_data: dict, session_data: dict) -> dict:
    """
    Saves watchlist as JSON and HTML files.

    Returns:
        Dict of {"json": Path, "html": Path}
    """
    date_str = watchlist_data.get("analysis_date", datetime.now().strftime("%Y-%m-%d"))
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date_str):
        date_str = datetime.now().strftime("%Y-%m-%d")
    json_path = config.OUTPUT_DIR / f"watchlist_{date_str}.json"
    html_path = config.OUTPUT_DIR / f"watchlist_{date_str}.html"

    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(watchlist_data, f, indent=2, ensure_ascii=False)
    logger.success(f"Watchlist JSON saved: {json_path}")

    data = _normalise_watchlist_data(watchlist_data)
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(_build_html(data, date_str))
    logger.success(f"Watchlist HTML saved: {html_path}")

    return {"json": json_path, "html": html_path}


def _build_html(data: dict, date_str: str) -> str:
    """Builds a self-contained HTML report. No external dependencies."""

    def format_risk_flags(flags):
        if not flags:
            return "-"
        if isinstance(flags, list):
            return ", ".join(str(f) for f in flags)
        return str(flags)

    def format_net_buy(item):
        nb = item.get("net_weekly_buy")
        if nb and isinstance(nb, dict):
            parts = []
            if nb.get("net_qty") is not None:
                parts.append(f"Qty: {nb['net_qty']}")
            if nb.get("net_amount") is not None:
                parts.append(f"Amt: {nb['net_amount']}")
            return ", ".join(parts) if parts else "-"
        return "-"

    def buy_table_rows(items: list) -> str:
        if not items:
            return "<tr><td colspan='9' style='text-align:center;color:#888'>No data</td></tr>"
        out = ""
        for item in items:
            out += (
                f"<tr>"
                f"<td>{html_escape(str(item.get('rank','')))}</td>"
                f"<td><b>{html_escape(str(item.get('symbol','')))}</b></td>"
                f"<td>{html_escape(str(item.get('ltp') or '-'))}</td>"
                f"<td>{html_escape(str(item.get('score') or '-'))}</td>"
                f"<td>{html_escape(str(item.get('trend') or item.get('signal_trend','')))}</td>"
                f"<td>{html_escape(format_risk_flags(item.get('risk_flags')))}</td>"
                f"<td>{html_escape(format_net_buy(item))}</td>"
                f"<td>{html_escape(str(item.get('reason','')))}</td>"
                f"</tr>"
            )
        return out

    excluded_html = ""
    for c in data.get("excluded_caution_stocks", []):
        if isinstance(c, dict):
            excluded_html += (
                f"<li><b>{html_escape(str(c.get('symbol','')))}</b>: "
                f"{html_escape(str(c.get('reason','')))}</li>"
            )

    th = (
        "<th>#</th><th>Symbol</th><th>LTP</th><th>Score</th>"
        "<th>Trend</th><th>Risk Flags</th><th>Net Weekly Buy</th><th>Reason</th>"
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>NEPSE Intelligence - {html_escape(date_str)}</title>
<style>
body{{font-family:Arial,sans-serif;background:#1a1a2e;color:#eee;margin:0;padding:20px}}
h1{{color:#4fc3f7;border-bottom:2px solid #4fc3f7;padding-bottom:8px}}
h2{{margin-top:30px}}
.green{{color:#81c784}}.red{{color:#e57373}}.yellow{{color:#fff176}}
table{{width:100%;border-collapse:collapse;margin-top:10px;font-size:14px}}
th{{background:#263238;color:#80cbc4;padding:10px 8px;text-align:left}}
td{{padding:8px;border-bottom:1px solid #37474f;vertical-align:top}}
tr:hover{{background:#1e2a35}}
.note{{color:#90a4ae;font-style:italic;margin:10px 0}}
ul{{color:#fff176}}
</style>
</head>
<body>
<h1>NEPSE Intelligence Platform - {date_str}</h1>
<p class="note">{html_escape(str(data.get('market_comment','')))}</p>
<h2 class="green">BUY Watchlist</h2>
<table><thead><tr>{th}</tr></thead>
<tbody>{buy_table_rows(data.get('watchlist',[]))}</tbody></table>
{'<h2 class="yellow">Excluded Caution Stocks</h2><ul>' + excluded_html + '</ul>' if excluded_html else ''}
<p class="note" style="margin-top:40px">
NEPSE Intelligence v1.0 - Personal use only. Not financial advice.
</p>
</body>
</html>"""