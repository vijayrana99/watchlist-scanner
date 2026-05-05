"""
output.py - Terminal output and file generation.

Rules:
  - Use rich library for terminal formatting.
  - Save both JSON and HTML on every run.
  - HTML must be self-contained - no external dependencies or CDN links.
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


def print_watchlist(watchlist_data: dict, nepse_index, nepse_change_pct) -> None:
    """
    Prints the full watchlist to the terminal.

    Parameters:
        watchlist_data:   Parsed AI response dict.
        nepse_index:      Current NEPSE index value (or None).
        nepse_change_pct: NEPSE percent change today (or None).
    """
    date_str = watchlist_data.get("analysis_date", datetime.now().strftime("%Y-%m-%d"))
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

    market_note = watchlist_data.get("market_summary", "")
    if market_note:
        console.print(f"\n[dim]{market_note}[/dim]")

    sector_note = watchlist_data.get("sector_note", "")
    if sector_note:
        console.print(f"[cyan]{sector_note}[/cyan]")

    buy_list = watchlist_data.get("buy_watchlist", [])
    if buy_list:
        console.print()
        t = Table(
            title="BUY WATCHLIST", box=box.SIMPLE_HEAD,
            style="green", title_style="bold green",
        )
        t.add_column("#", style="dim", width=3)
        t.add_column("Symbol", style="bold")
        t.add_column("LTP", justify="right")
        t.add_column("Conf", style="cyan")
        t.add_column("Trend", style="yellow")
        t.add_column("Brokers")
        t.add_column("Reason", max_width=55)

        for item in buy_list:
            trend_map = {
                "Strengthening": "Up Strengthening",
                "Stable": "Stable",
                "Weakening": "Down Weakening",
                "New": "New",
            }
            t.add_row(
                str(item.get("rank", "")),
                item.get("symbol", ""),
                str(item.get("ltp") or "-"),
                item.get("confidence", ""),
                trend_map.get(item.get("signal_trend", ""), item.get("signal_trend", "")),
                ", ".join(str(b) for b in (item.get("key_brokers") or [])),
                (item.get("reason") or "")[:80],
            )
        console.print(t)

    sell_list = watchlist_data.get("sell_watchlist", [])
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
                item.get("confidence", ""),
                item.get("signal_trend", ""),
                ", ".join(str(b) for b in (item.get("key_brokers") or [])),
                (item.get("reason") or "")[:80],
            )
        console.print(t)

    caution = watchlist_data.get("caution_stocks", [])
    if caution:
        syms = [c.get("symbol", "") for c in caution if isinstance(c, dict)]
        console.print()
        console.print(
            f"[yellow]CAUTION:[/yellow]  "
            f"{', '.join(syms)} - conflicted signals. See output JSON."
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

    with open(html_path, "w", encoding="utf-8") as f:
        f.write(_build_html(watchlist_data, date_str))
    logger.success(f"Watchlist HTML saved: {html_path}")

    return {"json": json_path, "html": html_path}


def _build_html(data: dict, date_str: str) -> str:
    """Builds a self-contained HTML report. No external dependencies."""

    def table_rows(items: list) -> str:
        if not items:
            return (
                "<tr><td colspan='8' style='text-align:center;color:#888'>"
                "No data</td></tr>"
            )
        out = ""
        for item in items:
            brokers = ", ".join(str(b) for b in (item.get("key_brokers") or []))
            flags = ", ".join(item.get("risk_flags") or []) or "-"
            out += (
                f"<tr>"
                f"<td>{html_escape(str(item.get('rank','')))}</td>"
                f"<td><b>{html_escape(str(item.get('symbol','')))}</b></td>"
                f"<td>{html_escape(str(item.get('ltp') or '-'))}</td>"
                f"<td>{html_escape(str(item.get('confidence','')))}</td>"
                f"<td>{html_escape(str(item.get('signal_trend','')))}</td>"
                f"<td>{html_escape(str(brokers))}</td>"
                f"<td>{html_escape(str(item.get('reason','')))}</td>"
                f"<td>{html_escape(str(flags))}</td>"
                f"</tr>"
            )
        return out

    caution_html = ""
    for c in data.get("caution_stocks", []):
        if isinstance(c, dict):
            caution_html += (
                f"<li><b>{html_escape(str(c.get('symbol','')))}</b>: "
                f"{html_escape(str(c.get('reason','')))}</li>"
            )

    th = (
        "<th>#</th><th>Symbol</th><th>LTP</th>"
        "<th>Confidence</th><th>Trend</th>"
        "<th>Brokers</th><th>Reason</th><th>Risk Flags</th>"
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
<p class="note">{html_escape(str(data.get('market_summary','')))}</p>
<p class="note">{html_escape(str(data.get('sector_note','')))}</p>
<h2 class="green">BUY Watchlist</h2>
<table><thead><tr>{th}</tr></thead>
<tbody>{table_rows(data.get('buy_watchlist',[]))}</tbody></table>
<h2 class="red">SELL / EXIT Watchlist</h2>
<table><thead><tr>{th}</tr></thead>
<tbody>{table_rows(data.get('sell_watchlist',[]))}</tbody></table>
{'<h2 class="yellow">Caution Stocks</h2><ul>' + caution_html + '</ul>' if caution_html else ''}
<p class="note" style="margin-top:40px">
NEPSE Intelligence v1.0 - Personal use only. Not financial advice.
</p>
</body>
</html>"""