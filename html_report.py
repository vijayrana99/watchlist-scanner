"""
html_report.py — Generates comprehensive HTML report from enriched watchlist JSON.

Reads from output/enriched/watchlist_{date}.json and produces
output/enriched/watchlist_{date}.html with full per-stock broker data,
AI analysis, financials, deal flow, accumulation, and promoter risk.
"""

import json
import re
from datetime import datetime
from pathlib import Path
from html import escape as html_escape

import config
import logger


def _fmt_num(val) -> str:
    """Format number with commas, return '-' for None."""
    if isinstance(val, (int, float)):
        return f"{val:,}"
    return "—"


def _fmt_pct(val) -> str:
    """Format percentage value."""
    if isinstance(val, (int, float)):
        return f"{val:+.2f}%"
    return "—"


def _fmt_money(val) -> str:
    """Format large NPR amounts."""
    if not isinstance(val, (int, float)):
        return "—"
    if abs(val) >= 1e7:
        return f"₹{val/1e7:.2f} Cr"
    if abs(val) >= 1e5:
        return f"₹{val/1e5:.2f} L"
    return f"₹{val:,.0f}"


def _broker_holdings_table(symbol: str, src: dict) -> str:
    """Build expandable broker holdings section with period tabs."""
    bh = src.get("broker_holdings") or {}
    ranges = bh.get("ranges") or {}
    periods = ["today", "week", "month", "3_month", "1_year"]

    # Determine if any period has data
    any_data = any(ranges.get(p, {}).get("brokers") for p in periods)
    if not any_data:
        return '<div class="empty-state">No broker holdings data available.</div>'

    # Build tab HTML
    tabs_html = '<div class="tab-group" id="holdingsTabs_' + symbol + '">'
    for i, p in enumerate(periods):
        active = " active" if i == 0 else ""
        tabs_html += f'<button class="tab-mini{active}" onclick="switchBrokerTab(\'{symbol}\',\'{p}\',this)">{p.replace("3_month","3M").replace("1_year","1Y").title()}</button>'
    tabs_html += '</div>'

    # Build content for first period
    first = _build_broker_range_table(ranges.get(periods[0], {}).get("brokers", []), periods[0])
    period_div = f'<div id="periodContent_{symbol}">{first}</div>'

    return tabs_html + period_div


def _build_broker_range_table(brokers: list, period: str) -> str:
    """Build a single range's broker table (top10 + bottom10)."""
    if not brokers:
        return '<div class="empty-state">No data for this period.</div>'

    rows_html = ""
    for row in brokers:
        if not isinstance(row, list) or len(row) < 8:
            continue
        bid, bq, ba, sq, sa, hq, ha, gp = row[0], row[1], row[2], row[3], row[4], row[5], row[6], row[7]
        net_cls = "gain-text" if (isinstance(hq, (int, float)) and hq > 0) else "loss-text"
        gain_cls = "gain-text" if (isinstance(gp, (int, float)) and gp >= 0) else "loss-text"
        rows_html += f"""<tr>
            <td class="broker-id">#{bid}</td>
            <td>{_fmt_num(bq)}</td>
            <td>{_fmt_num(ba)}</td>
            <td>{_fmt_num(sq)}</td>
            <td>{_fmt_num(sa)}</td>
            <td class="{net_cls}">{_fmt_num(hq)}</td>
            <td>{_fmt_num(ha)}</td>
            <td class="{gain_cls}">{_fmt_pct(gp)}</td>
        </tr>"""

    return f"""<div class="holdings-table-wrapper">
        <div class="section-label">Top holders & distributors ({period}) — first group = accumulators, last group = distributors</div>
        <table class="broker-table">
            <thead><tr>
                <th>Broker</th><th>Buy Qty</th><th>Buy Avg</th><th>Sell Qty</th><th>Sell Avg</th><th>Net Hold</th><th>Hold Avg</th><th>Gain %</th>
            </tr></thead>
            <tbody>{rows_html}</tbody>
        </table>
    </div>"""


def _dealer_flow_section(symbol: str, src: dict) -> str:
    """Build broker holding changes (dealer net flow) section."""
    bhc = src.get("broker_holding_changes") or {}
    periods_map = {
        "one_day": "1 Day",
        "one_week": "1 Week",
        "one_month": "1 Month",
        "six_month": "6 Months",
    }

    cards = ""
    for key, label in periods_map.items():
        period_data = bhc.get(key, {})
        if not isinstance(period_data, dict):
            continue
        buy = period_data.get("buy") or []
        sell = period_data.get("sell") or []
        if not buy and not sell:
            continue
        buyers_html = "".join(
            f'<div class="dealer-item buy">#{r[0]} : +{_fmt_num(r[1])}</div>'
            for r in buy[:5] if isinstance(r, list) and len(r) >= 2)
        sellers_html = "".join(
            f'<div class="dealer-item sell">#{r[0]} : {_fmt_num(r[1])}</div>'
            for r in sell[:5] if isinstance(r, list) and len(r) >= 2)
        cards += f"""<div class="dealer-box">
            <div class="dealer-title">Net Buyers ({label})</div>
            {buyers_html or '<div class="muted">—</div>'}
            <div class="dealer-title" style="margin-top:12px">Net Sellers ({label})</div>
            {sellers_html or '<div class="muted">—</div>'}
        </div>"""

    if not cards:
        return '<div class="empty-state">No broker holding changes data available.</div>'

    return f"""<div class="section-label">Dealer Net Flow (Institutional Footprint)</div>
    <div class="dealer-grid">{cards}</div>"""


def _financials_section(symbol: str, src: dict) -> str:
    """Build financials grid."""
    fin = src.get("financials") or {}
    if not fin:
        return '<div class="empty-state">No financial data available.</div>'

    fields = [
        ("EPS", "eps"), ("P/E", "pe"), ("Book Value", "book_value"),
        ("ROE %", "roe"), ("P/B", "pb"), ("Market Cap", "market_cap"),
        ("Net Profit", "net_profit"), ("QoQ Growth %", "qoq_growth"),
        ("YoY Growth %", "yoy_growth"), ("Alpha", "alpha_annualized"),
        ("Beta (3M)", "beta_3_month"), ("Sharpe", "sharpe_ratio"),
        ("VaR 95%", "value_at_risk_95_percent"), ("Volatility 50D", "volatility_50_day"),
        ("Div Yield 1Y", "yield_1_year"), ("ATH", "all_time_high"),
        ("ATL", "all_time_low"), ("Fiscal Year", "fiscal_year"),
    ]
    items = ""
    for label, key in fields:
        val = fin.get(key)
        if val is None:
            continue
        if key in ("roe", "yoy_growth", "qoq_growth", "alpha_annualized",
                   "volatility_50_day", "yield_1_year", "value_at_risk_95_percent"):
            display = f"{val}%"
        elif key == "market_cap":
            display = _fmt_money(val)
        elif key == "net_profit":
            display = _fmt_money(val)
        elif isinstance(val, float):
            display = f"{val:.2f}"
        else:
            display = str(val)
        items += f'<div class="fund-item"><span>{label}</span><strong>{display}</strong></div>'

    return f"""<div class="section-label">Fundamentals & Valuation</div>
    <div class="fund-grid">{items}</div>"""


def _price_performance_section(symbol: str, src: dict) -> str:
    """Build price performance returns section."""
    pp = src.get("price_performance") or {}
    if not pp:
        return '<div class="empty-state">No return data available.</div>'

    period_labels = {
        "today_return": "Today", "one_week_return": "1 Week",
        "one_month_return": "1 Month", "three_month_return": "3 Months",
        "six_month_return": "6 Months", "one_year_return": "1 Year",
        "two_year_return": "2 Years", "five_year_return": "5 Years",
    }
    items = ""
    for key, label in period_labels.items():
        val = pp.get(key)
        if val is not None:
            cls = "gain-text" if isinstance(val, (int, float)) and val >= 0 else "loss-text"
            items += f'<div class="fund-item"><span>{label}</span><strong class="{cls}">{_fmt_pct(val)}</strong></div>'

    return f"""<div class="section-label">Price Performance Returns</div>
    <div class="fund-grid">{items}</div>"""


def _market_snapshot_section(symbol: str, src: dict) -> str:
    """Build market snapshot section."""
    ms = src.get("market_snapshot") or {}
    if not ms:
        return '<div class="empty-state">No market snapshot data.</div>'

    items = ""
    for period in ("today", "weekly", "monthly"):
        data = ms.get(period)
        if not data:
            continue
        if period == "today":
            ltp = data.get("last_price", "—")
            chg = data.get("day_percent_change", "—")
            turnover = data.get("session_turnover", 0)
            items += f"""<div class="fund-item">
                <span>Today</span>
                <strong>₹{ltp}</strong>
                <div class="gain-text">{_fmt_pct(chg)}</div>
                <div class="muted">Turnover: {_fmt_money(turnover)}</div>
            </div>"""
        else:
            ltp = data.get("last_price", "—")
            chg = data.get("pct_change", "—")
            vol = data.get("volume", 0)
            items += f"""<div class="fund-item">
                <span>{period.title()}</span>
                <strong>₹{ltp}</strong>
                <div class="gain-text">{_fmt_pct(chg)}</div>
                <div class="muted">Vol: {_fmt_num(vol)}</div>
            </div>"""

    return f"""<div class="section-label">Market Snapshot</div>
    <div class="fund-grid">{items}</div>"""


def _accumulation_section(symbol: str, src: dict) -> str:
    """Build accumulation/distribution mentions from per-broker data."""
    accum = src.get("accumulation") or {}
    dist = src.get("distribution") or {}

    items = ""
    for label, data, cls_prefix in [("Accumulated By", accum, "buy"), ("Distributed By", dist, "sell")]:
        for period in ("today", "1_week", "2_week"):
            entries = data.get(period, [])
            if entries:
                brokers_str = ", ".join(
                    f"#{e['broker_id']}({_fmt_num(e['quantity'])} @ {_fmt_pct(e['percent'])})"
                    for e in entries[:5])
                items += f'<div class="fund-item"><span>{label} ({period})</span><strong>{brokers_str}</strong></div>'

    if not items:
        return ""

    return f"""<div class="section-label">Accumulation / Distribution Mentions</div>
    <div class="fund-grid">{items}</div>"""


def _promoter_lock_section(symbol: str, src: dict) -> str:
    """Build promoter lock section."""
    pl = src.get("promoter_lock") or []
    if not pl:
        return ""

    rows = ""
    for entry in pl:
        exp = entry.get("end_of_lock_period", "—")
        ph = entry.get("promoter_holding", 0)
        close = entry.get("close", "—")
        sector = entry.get("formatted_sector", "—")
        rows += f"""<tr>
            <td>{exp}</td>
            <td>{_fmt_pct(ph * 100) if isinstance(ph, (int, float)) else _fmt_pct(ph)}</td>
            <td>₹{close}</td>
            <td>{html_escape(str(sector))}</td>
        </tr>"""

    return f"""<div class="section-label">Promoter Lock Data (±90 days)</div>
    <div class="holdings-table-wrapper">
        <table class="broker-table">
            <thead><tr><th>End of Lock</th><th>Promoter %</th><th>Close</th><th>Sector</th></tr></thead>
            <tbody>{rows}</tbody>
        </table>
    </div>"""


def _broker_picks_section(symbol: str, src: dict) -> str:
    """Build broker picks section."""
    bp = src.get("broker_picks") or {}
    if not bp:
        return ""

    items = ""
    for period, picks in bp.items():
        if not picks:
            continue
        brokers_str = ", ".join(f"#{p['broker_id']}" for p in picks[:5])
        items += f'<div class="fund-item"><span>Picked in {period}</span><strong>By: {brokers_str}</strong></div>'

    if not items:
        return ""

    return f"""<div class="section-label">Broker Picks</div>
    <div class="fund-grid">{items}</div>"""


def _market_position_section(symbol: str, src: dict) -> str:
    """Build market position (gainer/loser) section."""
    mp = src.get("market_position") or {}
    if not mp:
        return ""

    status_parts = []
    if mp.get("is_top_gainer"):
        status_parts.append('<span class="badge badge-confidence-high">Top Gainer</span>')
    if mp.get("is_top_loser"):
        status_parts.append('<span class="badge badge-confidence-low">Top Loser</span>')
    if not status_parts:
        status_parts.append('<span class="muted">Neither top gainer nor loser today</span>')

    return f"""<div class="section-label">Market Position</div>
    <div class="badge-group">{" ".join(status_parts)}</div>"""


def _week52_section(symbol: str, src: dict) -> str:
    """Build 52-week high/low section."""
    w52 = src.get("week_52_high_low") or {}
    if not w52:
        return ""

    high = w52.get("high", "—")
    low = w52.get("low", "—")
    dist = w52.get("dist_high_pct")

    dist_str = f"{dist:.1f}% below high" if isinstance(dist, (int, float)) else "—"
    return f"""<div class="fund-item" style="grid-column:1/-1">
        <span>52-Week Range</span>
        <strong>High: ₹{high} / Low: ₹{low}</strong>
        <div class="muted">Distance from high: {dist_str}</div>
    </div>"""


def _build_stock_card(item: dict, is_sell: bool) -> str:
    """Build a single expandable stock card."""
    sym = item.get("symbol", "—")
    rank = item.get("rank", 0)
    sector = item.get("sector", "—")
    confidence = item.get("confidence", "")
    flow = item.get("flow_strength", "")
    accum_trend = item.get("accumulation_trend", "")
    reason = item.get("reason", "")
    risk = item.get("risk_assessment", "")
    price_ctx = item.get("price_context", "")
    fund_rating = item.get("fundamental_rating", "")
    flags = item.get("risk_flags") or []
    price = item.get("price") or {}
    fund = item.get("fundamentals") or {}
    flow_summary = item.get("flow_summary") or {}
    promoter = item.get("promoter_lock") or {}
    src = item.get("_source_data") or {}

    ltp = price.get("ltp", "—")
    day_chg = price.get("day_change_pct") or price.get("day_percent_change")
    dist_high = price.get("dist_from_52w_high_pct")
    pe = fund.get("pe", "—")
    roe = fund.get("roe", "—")

    # Card stripe color
    stripe_color = "var(--sell)" if is_sell else "var(--buy)"

    # Badges
    badges = []
    if flow:
        badges.append(f'<span class="badge">Flow: {flow}</span>')
    if accum_trend:
        badges.append(f'<span class="badge">Trend: {accum_trend}</span>')
    conf_cls = "badge-confidence-high" if confidence == "High" else "badge-confidence-med"
    badges.append(f'<span class="badge {conf_cls}">{confidence}</span>')
    if ltp:
        badges.append(f'<span class="badge badge-score">₹{ltp}</span>')

    risk_badges = "".join(
        f'<span class="badge badge-risk">{f}</span>' for f in flags[:5])

    rank_label = "Sell Signal" if is_sell else "Buy Candidate"
    rank_cls = "rank-sell" if is_sell else ""

    # Flow summary mini
    fs_html = ""
    if flow_summary:
        parts = []
        if flow_summary.get("buying_broker_count"):
            parts.append(f'{flow_summary["buying_broker_count"]} brokers')
        if flow_summary.get("holding_concentration_pct"):
            parts.append(f'{flow_summary["holding_concentration_pct"]}% conc.')
        if flow_summary.get("avg_gain_pct"):
            parts.append(f'avg gain {_fmt_pct(flow_summary["avg_gain_pct"])}')
        fs_html = f'<div class="muted" style="font-size:0.8rem;">Flow: {", ".join(parts)}</div>'

    # Price detail
    price_detail = ""
    if day_chg is not None:
        chg_cls = "gain-text" if (isinstance(day_chg, (int, float)) and day_chg >= 0) else "loss-text"
        price_detail += f'<div class="{chg_cls}">Day: {_fmt_pct(day_chg)}</div>'
    if dist_high is not None:
        price_detail += f'<div class="muted">{dist_high}% from 52w high</div>'

    # Fund detail mini
    fund_mini = f'<div class="muted" style="font-size:0.8rem;">PE: {_fmt_num(pe)} · ROE: {_fmt_pct(roe)}</div>'

    # Promoter info
    promoter_info = ""
    if isinstance(promoter, dict) and promoter:
        exp = promoter.get("expiry_date", "—")
        days = promoter.get("days_to_expiry", "—")
        promoter_info = f'<div class="muted" style="font-size:0.8rem;">Promoter lock: {exp} ({days}d)</div>'

    # Build detail sections (collapsed by default)
    detail_id = f"detail_{sym}"

    sections_html = "".join(filter(None, [
        _financials_section(sym, src),
        _broker_holdings_table(sym, src),
        _dealer_flow_section(sym, src),
        _price_performance_section(sym, src),
        _market_snapshot_section(sym, src),
        _accumulation_section(sym, src),
        _broker_picks_section(sym, src),
        _week52_section(sym, src),
        _promoter_lock_section(sym, src),
        _market_position_section(sym, src),
    ]))

    return f"""<div class="stock-card" style="margin-bottom:1.5rem">
        <div class="card-stripe" style="background:linear-gradient(90deg, {stripe_color}, {stripe_color}88)"></div>
        <div class="card-header">
            <div class="symbol-area">
                <div class="symbol">{html_escape(sym)} <span class="rank {rank_cls}">#{rank} {rank_label}</span></div>
                <div class="sector">{html_escape(sector)}</div>
                {fs_html}
                {fund_mini}
                {promoter_info}
            </div>
            <div class="price-area">
                <div class="ltp">₹{ltp}</div>
                {price_detail}
            </div>
        </div>
        <div class="badge-group">
            {badges}
        </div>
        {risk_badges and f'<div class="badge-group">{risk_badges}</div>'}
        <div class="reason-text">💡 {html_escape(reason[:300])}</div>
        <div class="reason-text" style="font-size:0.85rem; color:var(--text3);">
            🛡️ {html_escape(risk[:200])}
        </div>
        <div class="expand-btn" data-target="{detail_id}">
            <span>🔍 View Full Broker Data & Analysis</span>
            <span>▼</span>
        </div>
        <div class="detail-panel" id="{detail_id}">
            {sections_html}
        </div>
    </div>"""


def _build_deep_dive_section(deep_dive: str) -> str:
    """Convert markdown deep dive to HTML."""
    if not deep_dive:
        return ""

    # Basic markdown → HTML conversion
    html = html_escape(deep_dive)
    # Bold
    html = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', html)
    # Section headers
    html = re.sub(r'## (\d+\. .+)', r'<h3 class="dd-header">\1</h3>', html)
    # Bullet points
    html = re.sub(r'^- (.+)$', r'<li>\1</li>', html, flags=re.MULTILINE)
    # Wrap lists
    html = re.sub(r'(<li>.*?</li>)', r'<ul>\1</ul>', html, flags=re.DOTALL)
    # Line breaks
    html = html.replace('\n\n', '</p><p>').replace('\n', '<br>')
    html = f'<p>{html}</p>'

    return f"""<div class="section">
        <div class="section-label" style="font-size:1.2rem; margin:2rem 0 1rem;">Deep Dive Report</div>
        <div class="deep-dive-content">{html}</div>
    </div>"""


def _build_sector_sentiment(sector_data: dict) -> str:
    """Build sector sentiment badges."""
    if not sector_data:
        return ""
    parts = []
    if sector_data.get("strong_buying"):
        parts.append(f'<span class="badge badge-confidence-high">Strong buying: {", ".join(sector_data["strong_buying"])}</span>')
    if sector_data.get("mixed_flows"):
        parts.append(f'<span class="badge badge-confidence-med">Mixed: {", ".join(sector_data["mixed_flows"])}</span>')
    if sector_data.get("net_selling"):
        parts.append(f'<span class="badge badge-confidence-low">Selling: {", ".join(sector_data["net_selling"])}</span>')
    if parts:
        return f'<div class="badge-group" style="margin-bottom:1rem">{" ".join(parts)}</div>'
    return ""


# ════════════════════════════════════════════════════════════════════════
# CSS (shared across all reports)
# ════════════════════════════════════════════════════════════════════════

CSS = """
:root {
  --bg: #f5f7fc;
  --surface: #ffffff;
  --surface2: #f0f2f8;
  --surface3: #e9ecf3;
  --border: rgba(0,0,0,0.06);
  --border2: rgba(0,0,0,0.12);
  --text: #10121c;
  --text2: #3c425c;
  --text3: #6b7292;
  --buy: #007a55;
  --buy-dim: rgba(0,122,85,0.08);
  --sell: #c8183a;
  --sell-dim: rgba(200,24,58,0.08);
  --caution: #b86b00;
  --caution-dim: rgba(184,107,0,0.08);
  --accent: #2d4cdb;
  --accent-dim: rgba(45,76,219,0.08);
  --shadow-sm: 0 2px 8px rgba(0,0,0,0.04);
  --shadow-md: 0 8px 24px rgba(0,0,0,0.08);
  --radius-card: 20px;
  --radius-sm: 12px;
  --font-sans: 'Inter', system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif;
  --font-mono: 'SF Mono', 'JetBrains Mono', monospace;
}
[data-theme="dark"] {
  --bg: #0b0e17;
  --surface: #131722;
  --surface2: #191e2c;
  --surface3: #1f2538;
  --border: rgba(255,255,255,0.06);
  --border2: rgba(255,255,255,0.12);
  --text: #f0f3fa;
  --text2: #b7bfdb;
  --text3: #7b85a7;
  --buy: #00d68f;
  --buy-dim: rgba(0,214,143,0.12);
  --sell: #ff6b8b;
  --sell-dim: rgba(255,107,139,0.12);
  --caution: #ffbc3c;
  --caution-dim: rgba(255,188,60,0.12);
  --accent: #7e9aff;
  --accent-dim: rgba(126,154,255,0.12);
}
* { margin:0; padding:0; box-sizing:border-box; }
body {
  background:var(--bg); color:var(--text);
  font-family:var(--font-sans); line-height:1.5;
  transition:background 0.25s,color 0.25s;
  padding-bottom:3rem;
}
.theme-toggle {
  position:fixed; top:20px; right:24px; z-index:100;
  background:var(--surface); backdrop-filter:blur(8px);
  border:1px solid var(--border2); border-radius:48px;
  padding:8px 20px; display:flex; align-items:center; gap:12px;
  cursor:pointer; font-family:var(--font-mono); font-size:0.85rem;
  font-weight:500; color:var(--text2); transition:all 0.2s;
  box-shadow:var(--shadow-sm);
}
.theme-toggle:hover { border-color:var(--accent); color:var(--accent); }
.toggle-track { width:36px; height:18px; background:var(--border2); border-radius:20px; position:relative; }
.toggle-thumb {
  width:14px; height:14px; background:white; border-radius:50%;
  position:absolute; top:2px; left:3px; transition:0.2s;
}
[data-theme="dark"] .toggle-thumb { left:19px; background:var(--accent); }
.container { max-width:1440px; margin:0 auto; padding:0 28px; }
.header { padding:2rem 0 1.5rem; border-bottom:1px solid var(--border); margin-bottom:2rem; }
.header-row { display:flex; justify-content:space-between; align-items:flex-end; flex-wrap:wrap; gap:1.5rem; }
.brand h1 {
  font-size:2rem; font-weight:700;
  background:linear-gradient(135deg, var(--text), var(--accent));
  background-clip:text; -webkit-background-clip:text; color:transparent;
  letter-spacing:-0.02em;
}
.brand p { font-family:var(--font-mono); font-size:0.85rem; color:var(--text3); margin-top:6px; }
.date-badge { background:var(--surface2); padding:6px 16px; border-radius:40px; font-family:var(--font-mono); font-size:0.8rem; border:1px solid var(--border); }
.market-note { margin-top:1rem; background:var(--surface2); border-radius:var(--radius-sm); padding:1rem 1.5rem; font-style:italic; color:var(--text2); border-left:3px solid var(--accent); font-size:0.95rem; }
.stat-grid { display:flex; gap:1rem; flex-wrap:wrap; margin-bottom:2rem; }
.stat-card { background:var(--surface); border-radius:var(--radius-sm); padding:1rem 1.5rem; flex:1; min-width:120px; border:1px solid var(--border); box-shadow:var(--shadow-sm); }
.stat-number { font-size:2rem; font-weight:700; font-family:var(--font-mono); }
.stat-label { font-size:0.75rem; text-transform:uppercase; letter-spacing:1px; color:var(--text3); }
.section-divider { border-top:2px solid var(--border2); margin:2rem 0 1.5rem; }
.section-title { font-size:1.3rem; font-weight:700; margin-bottom:1rem; }
.stock-card {
  background:var(--surface); border-radius:var(--radius-card);
  border:1px solid var(--border); overflow:hidden;
  transition:all 0.2s; box-shadow:var(--shadow-sm);
}
.stock-card:hover { transform:translateY(-2px); box-shadow:var(--shadow-md); }
.card-stripe { height:4px; }
.card-header { padding:1.6rem 2rem; display:flex; justify-content:space-between; flex-wrap:wrap; gap:1rem; border-bottom:1px solid var(--border); }
.symbol-area .symbol { font-size:2rem; font-weight:800; letter-spacing:-0.02em; display:inline-flex; align-items:center; gap:10px; }
.rank { background:var(--buy-dim); color:var(--buy); padding:2px 10px; border-radius:40px; font-size:0.85rem; font-weight:600; }
.rank-sell { background:var(--sell-dim); color:var(--sell); }
.sector { font-family:var(--font-mono); font-size:0.8rem; color:var(--text3); margin-top:6px; }
.price-area { text-align:right; }
.ltp { font-size:1.8rem; font-weight:700; font-family:var(--font-mono); }
.badge-group { display:flex; flex-wrap:wrap; gap:8px; margin:1rem 2rem 0; }
.badge { padding:4px 12px; border-radius:40px; font-size:0.75rem; font-weight:500; background:var(--surface2); border:1px solid var(--border); }
.badge-confidence-high { background:var(--buy-dim); color:var(--buy); }
.badge-confidence-med { background:var(--caution-dim); color:var(--caution); }
.badge-confidence-low { background:var(--sell-dim); color:var(--sell); }
.badge-score { background:var(--accent-dim); color:var(--accent); font-family:var(--font-mono); }
.badge-risk { background:var(--sell-dim); color:var(--sell); }
.reason-text { padding:0 2rem 1rem; color:var(--text2); font-size:0.9rem; }
.muted { color:var(--text3); font-size:0.8rem; }
.gain-text { color:var(--buy); font-weight:500; }
.loss-text { color:var(--sell); font-weight:500; }
.expand-btn {
  padding:1rem 2rem; cursor:pointer; display:flex; justify-content:space-between;
  background:var(--surface); font-weight:500; color:var(--accent);
  font-family:var(--font-mono); font-size:0.85rem;
  border-top:1px solid var(--border); transition:background 0.1s;
}
.expand-btn:hover { background:var(--surface2); }
.detail-panel { display:none; padding:2rem; background:var(--surface2); border-top:1px solid var(--border); }
.detail-panel.open { display:block; animation:fadeSlide 0.25s ease; }
@keyframes fadeSlide { from{opacity:0;transform:translateY(-8px);} to{opacity:1;transform:translateY(0);} }
.tab-group { display:flex; gap:4px; background:var(--surface3); padding:4px; border-radius:48px; width:fit-content; margin-bottom:1.5rem; }
.tab-mini { padding:6px 18px; border-radius:40px; font-size:0.8rem; font-weight:600; background:transparent; border:none; cursor:pointer; color:var(--text2); transition:0.1s; }
.tab-mini.active { background:var(--surface); color:var(--text); box-shadow:var(--shadow-sm); }
.tab-mini:hover { color:var(--accent); }
.holdings-table-wrapper { overflow-x:auto; margin-bottom:1.5rem; }
.broker-table { width:100%; border-collapse:collapse; font-family:var(--font-mono); font-size:0.8rem; }
.broker-table th { text-align:left; padding:0.5rem 0.5rem; color:var(--text3); font-weight:500; border-bottom:1px solid var(--border); }
.broker-table td { padding:0.4rem 0.5rem; border-bottom:1px solid var(--border); color:var(--text2); }
.broker-id { font-weight:600; color:var(--accent); }
.dealer-grid { display:grid; grid-template-columns:repeat(auto-fit, minmax(240px, 1fr)); gap:1rem; margin:1rem 0; }
.dealer-box { background:var(--surface); border-radius:12px; padding:1rem; }
.dealer-title { font-weight:700; margin-bottom:0.5rem; font-size:0.85rem; }
.dealer-item { padding:2px 0; font-family:var(--font-mono); font-size:0.8rem; }
.dealer-item.buy { color:var(--buy); }
.dealer-item.sell { color:var(--sell); }
.fund-grid { display:grid; grid-template-columns:repeat(auto-fill, minmax(180px, 1fr)); gap:0.8rem; margin:1rem 0; }
.fund-item { background:var(--surface); padding:0.7rem 1rem; border-radius:12px; }
.fund-item span { display:block; font-size:0.7rem; text-transform:uppercase; letter-spacing:0.5px; color:var(--text3); margin-bottom:4px; }
.fund-item strong { font-family:var(--font-mono); }
.section-label { font-weight:600; margin:1.5rem 0 0.8rem; font-size:0.95rem; }
.empty-state { padding:1rem; color:var(--text3); font-style:italic; }
.deep-dive-content { font-size:0.9rem; line-height:1.7; color:var(--text2); }
.deep-dive-content h3 { color:var(--text); margin:2rem 0 0.5rem; font-size:1.1rem; }
.deep-dive-content p { margin-bottom:1rem; }
.deep-dive-content ul { margin:0.5rem 0 1rem 1.5rem; }
.deep-dive-content li { margin-bottom:0.3rem; }
.footer-note { text-align:center; margin-top:3rem; font-size:0.75rem; color:var(--text3); }
"""


# ════════════════════════════════════════════════════════════════════════
# Main builder
# ════════════════════════════════════════════════════════════════════════

def build_html(enriched_data: dict) -> str:
    """Build full HTML string from enriched JSON data."""
    meta = enriched_data.get("meta") or {}
    ai = enriched_data.get("ai_analysis") or {}

    date = meta.get("analysis_date", "—")
    nepse_idx = meta.get("nepse_index", "—")
    nepse_chg = meta.get("nepse_change_pct")
    market_comment = ai.get("market_comment", "")
    deep_dive = ai.get("deep_dive_report", "")
    sector_sentiment = ai.get("sector_sentiment") or {}
    buy = ai.get("buy") or []
    sell = ai.get("sell") or []

    # NEPSE index display
    nepse_str = f"NEPSE {_fmt_num(nepse_idx)}"
    if isinstance(nepse_chg, (int, float)):
        cls = "gain-text" if nepse_chg >= 0 else "loss-text"
        nepse_str += f' <span class="{cls}">{_fmt_pct(nepse_chg)}</span>'

    # Stats
    pe_values = [item.get("fundamentals", {}).get("pe") for item in buy + sell
                 if isinstance(item.get("fundamentals", {}).get("pe"), (int, float))]
    avg_pe = _fmt_num(sum(pe_values) / len(pe_values)) if pe_values else "—"

    stat_html = f"""
    <div class="stat-card"><div class="stat-number" style="color:var(--buy)">{len(buy)}</div><div class="stat-label">Buy Candidates</div></div>
    <div class="stat-card"><div class="stat-number" style="color:var(--sell)">{len(sell)}</div><div class="stat-label">Sell Signals</div></div>
    <div class="stat-card"><div class="stat-number">{nepse_idx}</div><div class="stat-label">NEPSE Index</div></div>
    <div class="stat-card"><div class="stat-number">{avg_pe}</div><div class="stat-label">Avg P/E</div></div>
    """

    # Sector sentiment
    sec_html = _build_sector_sentiment(sector_sentiment)

    # Buy cards
    buy_cards = "".join(_build_stock_card(item, False) for item in buy) if buy else '<div class="empty-state">No buy recommendations.</div>'
    sell_cards = "".join(_build_stock_card(item, True) for item in sell) if sell else '<div class="empty-state">No sell signals.</div>'

    # Deep dive
    dd_html = _build_deep_dive_section(deep_dive)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover">
<title>NEPSE Watchlist · {date}</title>
<style>{CSS}</style>
</head>
<body>
<button class="theme-toggle" id="themeToggle">
  <span>🌓</span>
  <div class="toggle-track"><div class="toggle-thumb"></div></div>
  <span id="themeLabel">Light</span>
</button>

<div class="container">
  <div class="header">
    <div class="header-row">
      <div class="brand">
        <h1>NEPSE · FlowIntel</h1>
        <p>Broker-level accumulation & institutional footprint</p>
      </div>
      <div class="date-badge">📅 {html_escape(str(date))} &nbsp;|&nbsp; {nepse_str}</div>
    </div>
    {sec_html}
    <div class="market-note">{html_escape(market_comment)}</div>
  </div>

  <div class="stat-grid">{stat_html}</div>

  {f'<div class="section-divider"></div><div class="section-title" style="color:var(--buy)">Buy Watchlist</div>' if buy else ''}
  {buy_cards}

  {f'<div class="section-divider"></div><div class="section-title" style="color:var(--sell)">Sell / Exit Watchlist</div>' if sell else ''}
  {sell_cards}

  {dd_html}

  <div class="footer-note">
    ⚡ AI analysis enriched with full broker transaction data · Institutional footprints & net dealer positioning
    <br>Generated: {meta.get("generated_at", "—")}
  </div>
</div>

<script>
// Theme toggle
(function(){{
  const root = document.documentElement;
  const btn = document.getElementById('themeToggle');
  const label = document.getElementById('themeLabel');
  if(localStorage.getItem('theme')==='dark'){{
    root.setAttribute('data-theme','dark'); label.innerText='Dark';
  }} else {{ label.innerText='Light'; }}
  btn.addEventListener('click',()=>{{
    if(root.getAttribute('data-theme')==='dark'){{
      root.removeAttribute('data-theme'); localStorage.setItem('theme','light'); label.innerText='Light';
    }} else {{
      root.setAttribute('data-theme','dark'); localStorage.setItem('theme','dark'); label.innerText='Dark';
    }}
  }});
}})();

// Expand/collapse
document.querySelectorAll('.expand-btn').forEach(btn => {{
  btn.addEventListener('click', () => {{
    const targetId = btn.getAttribute('data-target');
    const panel = document.getElementById(targetId);
    if(!panel) return;
    const isOpen = panel.classList.contains('open');
    if(isOpen) {{
      panel.classList.remove('open');
      btn.querySelector('span:last-child').innerHTML = '▼';
    }} else {{
      panel.classList.add('open');
      btn.querySelector('span:last-child').innerHTML = '▲';
    }}
  }});
}});

// Period tabs — simple inline onclick approach
function switchBrokerTab(sym, period, btn) {{
  // Deactivate siblings
  const parent = btn.parentElement;
  parent.querySelectorAll('.tab-mini').forEach(t => t.classList.remove('active'));
  btn.classList.add('active');

  const contentDiv = document.getElementById('periodContent_' + sym);
  if(!contentDiv) return;

  const dataMap = window._brokerData && window._brokerData[sym];
  if(!dataMap) return;

  const brokers = dataMap[period] || [];
  if(brokers.length === 0) {{
    contentDiv.innerHTML = '<div class=\"empty-state\">No data for this period.</div>';
    return;
  }}

  var rows = '';
  brokers.forEach(function(row) {{
    if(!Array.isArray(row) || row.length < 8) return;
    var bid = row[0], bq = row[1], ba = row[2], sq = row[3], sa = row[4], hq = row[5], ha = row[6], gp = row[7];
    var netCls = (typeof hq === 'number' && hq > 0) ? 'gain-text' : 'loss-text';
    var gainCls = (typeof gp === 'number' && gp >= 0) ? 'gain-text' : 'loss-text';
    var fmt = function(n) {{ return (typeof n === 'number') ? n.toLocaleString() : '—'; }};
    var pct = function(v) {{ return (typeof v === 'number') ? (v>0?'+':'')+v.toFixed(2)+'%' : '—'; }};
    rows += '<tr><td class=\"broker-id\">#'+bid+'</td>'+
      '<td>'+fmt(bq)+'</td><td>'+fmt(ba)+'</td><td>'+fmt(sq)+'</td>'+
      '<td>'+fmt(sa)+'</td><td class=\"'+netCls+'\">'+fmt(hq)+'</td>'+
      '<td>'+fmt(ha)+'</td><td class=\"'+gainCls+'\">'+pct(gp)+'</td></tr>';
  }});

  contentDiv.innerHTML = '<div class=\"holdings-table-wrapper\">'+
    '<div class=\"section-label\">Top holders & distributors ('+period+')</div>'+
    '<table class=\"broker-table\"><thead><tr>'+
    '<th>Broker</th><th>Buy Qty</th><th>Buy Avg</th><th>Sell Qty</th><th>Sell Avg</th>'+
    '<th>Net Hold</th><th>Hold Avg</th><th>Gain %</th>'+
    '</tr></thead><tbody>'+rows+'</tbody></table></div>';
}}
</script>

<!-- Pre-load broker data for period switching -->
<script>
""" + _inline_broker_data(enriched_data) + """
</script>
</body>
</html>"""


def _inline_broker_data(enriched_data: dict) -> str:
    """Generate JS data block for period tab switching — valid JS assignments."""
    parts = []
    ai = enriched_data.get("ai_analysis") or {}
    for item in ai.get("buy", []) + ai.get("sell", []):
        sym = item.get("symbol")
        src = (item.get("_source_data") or {}).get("broker_holdings") or {}
        ranges = src.get("ranges") or {}
        if ranges:
            data = {p: ranges[p]["brokers"] for p in ("today","week","month","3_month","1_year") if p in ranges}
            parts.append(f'window._brokerData["{sym}"] = {json.dumps(data)};')
    return "window._brokerData = {};\n" + "\n".join(parts) if parts else "window._brokerData = {};"


def save_report(enriched_data: dict, date_str: str) -> Path:
    """Generate and save HTML report to output/enriched/watchlist_{date}.html."""
    html = build_html(enriched_data)
    enriched_dir = config.OUTPUT_DIR / "enriched"
    enriched_dir.mkdir(parents=True, exist_ok=True)
    path = enriched_dir / f"watchlist_{date_str}.html"
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    logger.info(f"[html_report] HTML report saved → enriched/{path.name}")
    return path


def save_report_from_json(date_str: str) -> Path | None:
    """Load enriched JSON and generate HTML."""
    json_path = config.OUTPUT_DIR / "enriched" / f"watchlist_{date_str}.json"
    if not json_path.exists():
        logger.warning(f"[html_report] Enriched JSON not found: {json_path}")
        return None
    with open(json_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return save_report(data, date_str)
