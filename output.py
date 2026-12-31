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
from rich.text import Text

import config
import logger

console = Console()


def _normalise_watchlist_data(data: dict) -> dict:
    """Normalises both new and legacy schema into a consistent format for output."""
    result = {
        "analysis_date": data.get("analysis_date", datetime.now().strftime("%Y-%m-%d")),
        "market_comment": data.get("market_comment") or data.get("market_summary", ""),
        "sector_sentiment": data.get("sector_sentiment", {}),
        "watchlist": [],
        "sell_watchlist": [],
        "excluded_caution_stocks": data.get("excluded_caution_stocks") or data.get("caution_stocks", []),
    }

    if "watchlist" in data:
        result["watchlist"] = data["watchlist"]
    elif "buy_watchlist" in data:
        result["watchlist"] = data["buy_watchlist"]

    if "sell_list" in data:
        result["sell_watchlist"] = data["sell_list"]
    elif "sell_watchlist" in data:
        result["sell_watchlist"] = data["sell_watchlist"]

    return result


def print_watchlist(watchlist_data: dict, nepse_index, nepse_change_pct, date_str: str = None, nepse_change_pts=None) -> None:
    """
    Prints the full watchlist to the terminal.
    Supports both new (watchlist) and legacy (buy_watchlist/sell_watchlist) formats.
    """
    if not date_str:
        date_str = watchlist_data.get("analysis_date", datetime.now().strftime("%Y-%m-%d"))
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date_str):
        date_str = datetime.now().strftime("%Y-%m-%d")

    data = _normalise_watchlist_data(watchlist_data)

    index_str = ""
    if nepse_index is not None:
        change = nepse_change_pct if nepse_change_pct is not None else 0
        arrow = "UP" if change >= 0 else "DOWN"
        index_str = f"  |  NEPSE {arrow} {nepse_change_pct:+.2f}%"
        if nepse_change_pts is not None:
            index_str += f" ({nepse_change_pts:+.2f} pts)"

    console.print()
    console.print(Panel(
        f"[bold blue]NEPSE INTELLIGENCE[/bold blue]  |  {date_str}{index_str}",
        box=box.DOUBLE_EDGE, style="blue",
    ))

    market_note = data.get("market_comment", "")
    if market_note:
        console.print(f"\n[dim italic]{market_note}[/dim italic]")

    # Sector sentiment
    sector_sentiment = data.get("sector_sentiment", {})
    if sector_sentiment:
        console.print()
        parts = []
        if sector_sentiment.get("strong_buying"):
            parts.append(f"[green]Strong buying:[/green] {', '.join(sector_sentiment['strong_buying'])}")
        if sector_sentiment.get("mixed_flows"):
            parts.append(f"[yellow]Mixed flows:[/yellow] {', '.join(sector_sentiment['mixed_flows'])}")
        if sector_sentiment.get("net_selling"):
            parts.append(f"[red]Net selling:[/red] {', '.join(sector_sentiment['net_selling'])}")
        console.print("  ".join(parts))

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
        t.add_column("Flow", style="cyan", width=8)
        t.add_column("Accum Trend", style="magenta", width=12)
        t.add_column("Fund Rating", style="yellow", width=14)
        t.add_column("Risk Flags")
        t.add_column("Analysis", max_width=70)

        for item in buy_list:
            rank = str(item.get("rank", ""))
            sym = item.get("symbol", "")
            price = item.get("price", {})
            ltp = str(price.get("ltp") or item.get("ltp") or "-") if isinstance(price, dict) else str(item.get("ltp") or "-")

            flow_strength = item.get("flow_strength", "")
            accum_trend = item.get("accumulation_trend", "")
            fund_rating = item.get("fundamental_rating", "")
            flags = ", ".join(item.get("risk_flags") or []) or "-"

            # Build analysis from structured fields
            reason = item.get("reason", "")
            price_ctx = item.get("price_context", "")
            risk = item.get("risk_assessment", "")

            analysis_parts = []
            if reason:
                analysis_parts.append(reason[:120])
            if price_ctx:
                analysis_parts.append(f"[dim]Price: {price_ctx[:100]}[/dim]")
            if risk:
                analysis_parts.append(f"[red]Risk: {risk[:100]}[/red]")

            analysis = "\n".join(analysis_parts) if analysis_parts else ""

            t.add_row(rank, sym, ltp, flow_strength, accum_trend, fund_rating, flags, analysis)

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
        t.add_column("Flow", style="cyan", width=12)
        t.add_column("Dist Trend", style="magenta", width=12)
        t.add_column("Fund Rating", style="yellow", width=14)
        t.add_column("Risk Flags")
        t.add_column("Analysis", max_width=70)

        for item in sell_list:
            rank = str(item.get("rank", ""))
            sym = item.get("symbol", "")
            price = item.get("price", {})
            ltp = str(price.get("ltp") or item.get("ltp") or "-") if isinstance(price, dict) else str(item.get("ltp") or "-")

            flow_strength = item.get("flow_strength", "")
            dist_trend = item.get("distribution_trend", "")
            fund_rating = item.get("fundamental_rating", "")
            flags = ", ".join(item.get("risk_flags") or []) or "-"

            reason = item.get("reason", "")
            price_ctx = item.get("price_context", "")
            risk = item.get("risk_assessment", "")

            analysis_parts = []
            if reason:
                analysis_parts.append(reason[:120])
            if price_ctx:
                analysis_parts.append(f"[dim]Price: {price_ctx[:100]}[/dim]")
            if risk:
                analysis_parts.append(f"[red]Risk: {risk[:100]}[/red]")

            analysis = "\n".join(analysis_parts) if analysis_parts else ""

            t.add_row(rank, sym, ltp, flow_strength, dist_trend, fund_rating, flags, analysis)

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


def save_output(watchlist_data: dict, session_data: dict, date_str: str = None) -> dict:
    """
    Saves watchlist as JSON and HTML files.

    Returns:
        Dict of {"json": Path, "html": Path}
    """
    if not date_str:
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

    def fmt_num(val, suffix: str = "") -> str:
        """Format a number for display, returning '-' for None/non-numeric."""
        if isinstance(val, (int, float)):
            return f"{val:,}{suffix}"
        return "-"

    def fmt_pct(val) -> str:
        """Format a percentage value, returning '-' for None/non-numeric."""
        if isinstance(val, (int, float)):
            return f"{val:+.2f}%"
        return "-"

    def format_risk_flags(flags):
        if not flags:
            return "-"
        if isinstance(flags, list):
            return ", ".join(str(f) for f in flags)
        return str(flags)

    def _stock_card(item: dict, is_sell: bool = False) -> str:
        sym = html_escape(str(item.get("symbol", "")))
        rank = html_escape(str(item.get("rank", "")))
        confidence = html_escape(str(item.get("confidence", "")))
        reason = html_escape(str(item.get("reason", "")))
        flow_strength = html_escape(str(item.get("flow_strength", "")))
        accum_trend = html_escape(str(item.get("accumulation_trend", "") or item.get("distribution_trend", "")))
        fund_rating = html_escape(str(item.get("fundamental_rating", "")))
        price_ctx = html_escape(str(item.get("price_context", "")))
        risk_assess = html_escape(str(item.get("risk_assessment", "")))
        risk_flags_str = format_risk_flags(item.get("risk_flags"))
        sector = html_escape(str(item.get("sector", "")))

        price = item.get("price") or {}
        fund = item.get("fundamentals") or {}
        flow = item.get("flow_summary") or {}
        pl = item.get("promoter_lock") or {}

        card_class = "sell-card" if is_sell else "buy-card"
        badge_class = "sell-badge" if is_sell else "buy-badge"
        badge_text = "SELL" if is_sell else "BUY"

        parts = [f'<div class="{card_class}">']

        # Header row
        parts.append(f'<div class="stock-header">')
        parts.append(f'<span class="{badge_class}">#{rank} {badge_text}</span>')
        parts.append(f'<span class="symbol">{sym}</span>')
        parts.append(f'<span class="sector-tag">{sector}</span>')
        parts.append(f'<span class="confidence">Confidence: {confidence}</span>')
        parts.append('</div>')

        # Reason
        if reason:
            parts.append(f'<div class="reason">{reason}</div>')

        # Metrics row
        parts.append('<div class="metrics-row">')

        # Price block
        ltp = price.get("ltp", "-")
        chg = price.get("percent_change", 0)
        if chg is None:
            chg = 0
        chg_class = "positive" if chg >= 0 else "negative"
        parts.append('<div class="metric-block">')
        parts.append('<div class="metric-label">Price</div>')
        parts.append(f'<div class="metric-value">Rs {ltp if ltp is not None else "-"} <span class="{chg_class}">({fmt_pct(chg)})</span></div>')
        parts.append(f'<div class="metric-detail">1W: {fmt_pct(price.get("week_return_pct"))} | 1M: {fmt_pct(price.get("month_return_pct"))}</div>')
        parts.append(f'<div class="metric-detail">3M: {fmt_pct(price.get("three_month_return_pct"))} | 1Y: {fmt_pct(price.get("one_year_return_pct"))}</div>')
        parts.append('</div>')

        # Flow block
        parts.append('<div class="metric-block">')
        parts.append('<div class="metric-label">Broker Flow</div>')
        parts.append(f'<div class="metric-value">{flow_strength} ({accum_trend})</div>')
        parts.append(f'<div class="metric-detail">1D: {fmt_num(flow.get("one_day_net"))} | 1W: {fmt_num(flow.get("one_week_net"))}</div>')
        parts.append(f'<div class="metric-detail">1M: {fmt_num(flow.get("one_month_net"))} | 6M: {fmt_num(flow.get("six_month_net"))}</div>')
        bc = flow.get("buying_broker_count", "-")
        sc = flow.get("selling_broker_count", "-")
        parts.append(f'<div class="metric-detail">{bc if bc is not None else "-"} buyers | {sc if sc is not None else "-"} sellers</div>')
        parts.append('</div>')

        # Fundamentals block
        parts.append('<div class="metric-block">')
        parts.append('<div class="metric-label">Fundamentals</div>')
        parts.append(f'<div class="metric-value">{fund_rating}</div>')
        parts.append(f'<div class="metric-detail">EPS: {fund.get("eps", "-")} | PE: {fund.get("pe", "-")}</div>')
        parts.append(f'<div class="metric-detail">BV: {fund.get("book_value", "-")} | ROE: {fund.get("roe", "-")}%</div>')
        mc = fund.get("market_cap")
        parts.append(f'<div class="metric-detail">Mkt Cap: {fmt_num(mc)}</div>')
        parts.append('</div>')
        parts.append('</div>')

        # Price context
        if price_ctx:
            parts.append(f'<div class="price-context"><strong>Price Context:</strong> {price_ctx}</div>')

        # Risk assessment
        if risk_assess:
            parts.append(f'<div class="risk-assessment"><strong>Risk:</strong> {risk_assess}</div>')

        # Bottom row: risk flags + promoter lock
        parts.append('<div class="bottom-row">')
        parts.append(f'<div><strong>Risk Flags:</strong> {risk_flags_str}</div>')
        if pl.get("expiry_date") or pl.get("end_of_lock_period"):
            expiry = pl.get("expiry_date") or pl.get("end_of_lock_period", "-")
            days = pl.get("days_to_expiry", "-")
            parts.append(f'<div><strong>Promoter Lock:</strong> Expires {expiry} ({days} days)</div>')
        parts.append('</div>')

        parts.append('</div>')
        return "\n".join(parts)

    buy_cards = "\n".join(_stock_card(item) for item in data.get("watchlist", []))
    sell_cards = "\n".join(_stock_card(item, is_sell=True) for item in data.get("sell_watchlist", []))

    # Sector sentiment HTML
    sector_html = ""
    ss = data.get("sector_sentiment", {})
    if ss:
        sector_parts = []
        if ss.get("strong_buying"):
            sector_parts.append(f'<span class="sector-buy">Strong Buying: {", ".join(ss["strong_buying"])}</span>')
        if ss.get("mixed_flows"):
            sector_parts.append(f'<span class="sector-mixed">Mixed: {", ".join(ss["mixed_flows"])}</span>')
        if ss.get("net_selling"):
            sector_parts.append(f'<span class="sector-sell">Net Selling: {", ".join(ss["net_selling"])}</span>')
        if sector_parts:
            sector_html = '<div class="sector-sentiment">' + " | ".join(sector_parts) + '</div>'

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>NEPSE Intelligence - {html_escape(date_str)}</title>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:Arial,sans-serif;background:#0d1117;color:#c9d1d9;padding:24px;line-height:1.6}}
h1{{color:#58a6ff;border-bottom:2px solid #30363d;padding-bottom:12px;margin-bottom:8px}}
.market-comment{{color:#8b949e;font-style:italic;margin:12px 0 20px 0;line-height:1.7}}
.sector-sentiment{{background:#161b22;border:1px solid #30363d;border-radius:8px;padding:12px 16px;margin:16px 0;font-size:14px}}
.sector-buy{{color:#3fb950}}
.sector-mixed{{color:#d29922}}
.sector-sell{{color:#f85149}}
h2{{margin:28px 0 16px 0;padding-bottom:6px;border-bottom:1px solid #30363d}}
h2.green{{color:#3fb950}}
h2.red{{color:#f85149}}
.buy-card,.sell-card{{background:#161b22;border:1px solid #30363d;border-radius:10px;padding:20px;margin-bottom:16px}}
.buy-card{{border-left:4px solid #3fb950}}
.sell-card{{border-left:4px solid #f85149}}
.buy-badge,.sell-badge{{display:inline-block;padding:2px 10px;border-radius:12px;font-size:13px;font-weight:bold;margin-right:10px}}
.buy-badge{{background:#1a3a2a;color:#3fb950}}
.sell-badge{{background:#3a1a1a;color:#f85149}}
.symbol{{font-size:20px;font-weight:bold;color:#e6edf3;margin-right:8px}}
.sector-tag{{background:#21262d;color:#8b949e;padding:2px 8px;border-radius:6px;font-size:12px;margin-right:12px}}
.confidence{{font-size:13px;color:#8b949e}}
.stock-header{{display:flex;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:14px}}
.reason{{color:#c9d1d9;margin-bottom:16px;line-height:1.7;font-size:14px}}
.metrics-row{{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:14px;margin-bottom:14px}}
.metric-block{{background:#0d1117;border:1px solid #21262d;border-radius:8px;padding:12px}}
.metric-label{{font-size:11px;color:#8b949e;text-transform:uppercase;margin-bottom:4px;font-weight:bold}}
.metric-value{{font-size:15px;font-weight:bold;color:#e6edf3;margin-bottom:6px}}
.metric-detail{{font-size:12px;color:#8b949e;line-height:1.6}}
.positive{{color:#3fb950}}
.negative{{color:#f85149}}
.price-context{{background:#1a2a1a;border:1px solid #2d3a2d;border-radius:8px;padding:10px 14px;margin-bottom:10px;font-size:13px;color:#a5d6a7;line-height:1.6}}
.risk-assessment{{background:#2a1a1a;border:1px solid #3d2a2a;border-radius:8px;padding:10px 14px;margin-bottom:10px;font-size:13px;color:#ef9a9a;line-height:1.6}}
.bottom-row{{display:flex;flex-wrap:wrap;gap:20px;font-size:12px;color:#8b949e}}
.footer{{margin-top:40px;padding-top:16px;border-top:1px solid #30363d;font-size:12px;color:#484f58}}
</style>
</head>
<body>
<h1>NEPSE Intelligence Platform — {html_escape(date_str)}</h1>
<div class="market-comment">{html_escape(str(data.get('market_comment', '')))}</div>
{sector_html}
<h2 class="green">BUY Watchlist</h2>
{buy_cards or '<p style="color:#8b949e">No buy signals generated.</p>'}
<h2 class="red">SELL / EXIT Watchlist</h2>
{sell_cards or '<p style="color:#8b949e">No sell signals generated.</p>'}
<div class="footer">
NEPSE Intelligence v1.0 — Personal use only. Not financial advice.
</div>
</body>
</html>"""
