"""
single_stock_report.py — Generates JSON and HTML reports for single stock analysis.

Reads the compiled single-stock payload + AI response and produces:
  - output/enriched/single_stock_{SYM}_{DATE}.json
  - output/enriched/single_stock_{SYM}_{DATE}.html
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from html import escape as html_escape
from datetime import datetime

import config
import logger


def save_single_stock_json(compiled: dict, ai_response: dict, date_str: str, symbol: str) -> Path:
    """Save the combined compiled + AI response as JSON."""
    stock_dir = config.OUTPUT_DIR / "single-stock" / symbol
    stock_dir.mkdir(parents=True, exist_ok=True)

    output = {
        "meta": {
            "analysis_date": date_str,
            "symbol": symbol,
            "generated_at": datetime.now().isoformat(),
            "source": "Single stock deep dive analysis",
        },
        "ai_analysis": ai_response,
        "source_data": compiled.get("market_data", {}),
    }

    path = stock_dir / f"{symbol}_{date_str}_report.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    update_index()
    logger.info(f"[single_stock] JSON report saved -> {path}")
    return path


def save_single_stock_html(ai_response: dict, compiled: dict, date_str: str, symbol: str) -> Path:
    """Generate a single-stock HTML report."""
    html = _build_html(ai_response, compiled, date_str, symbol)

    stock_dir = config.OUTPUT_DIR / "single-stock" / symbol
    stock_dir.mkdir(parents=True, exist_ok=True)
    path = stock_dir / f"{symbol}_{date_str}_report.html"

    with open(path, "w", encoding="utf-8") as f:
        f.write(html)

    update_index()
    logger.info(f"[single_stock] HTML report saved -> {path}")
    return path


def _build_html(ai: dict, compiled: dict, date_str: str, symbol: str) -> str:
    """Build the full HTML report."""
    md = compiled.get("market_data", {})
    fin = md.get("financials", {})
    bh = md.get("broker_holdings", {})
    pp = md.get("price_performance", {})
    fs = bh.get("flow_summary", {})
    fs_week = bh.get("flow_summary_week", {})
    meta = compiled.get("meta", {})

    verdict = ai.get("verdict", "N/A")
    confidence = ai.get("confidence", "N/A")
    executive = ai.get("executive_summary", "")
    deep_dive = ai.get("deep_dive_report", "")
    risk_factors = ai.get("risk_factors", [])
    catalysts = ai.get("catalysts", [])
    broker_flow = ai.get("broker_flow_analysis", {})
    price_analysis = ai.get("price_analysis", {})
    fundamental = ai.get("fundamental_analysis", {})

    ltp = fin.get("ltp") or md.get("market_snapshot", {}).get("today", {}).get("last_price")
    day_chg = md.get("market_snapshot", {}).get("today", {}).get("day_percent_change")
    turnover = md.get("market_snapshot", {}).get("today", {}).get("session_turnover")
    key_levels = price_analysis.get("key_levels", {}) if isinstance(price_analysis, dict) else {}
    support = str(key_levels.get("support", "—")) if key_levels else "—"
    resistance = str(key_levels.get("resistance", "—")) if key_levels else "—"
    rsi = fin.get("rsi_14")
    macd = fin.get("macd")
    sector = md.get("sector", "Unknown")
    nepse = md.get("nepse_index")
    nepse_chg = md.get("nepse_change_pct")

    # Verdict badge color
    verdict_colors = {"BUY": "#16a34a", "HOLD": "#d97706", "SELL": "#dc2626"}
    verdict_color = verdict_colors.get(verdict, "#6b7280")

    # Build broker holdings table
    bh_html = _build_broker_holdings_table(bh)

    # Build price performance bars
    pp_html = _build_price_performance_bars(pp)

    # Build risk factors
    risk_html = _build_risk_factors(risk_factors)

    # Build catalysts
    catalyst_html = _build_catalysts(catalysts)

    # Build deep dive markdown
    dd_html = _render_markdown(deep_dive)

    # Data freshness
    freshness = meta.get("data_freshness", {})
    available = sum(1 for v in freshness.values() if v == "available")
    total = len(freshness)

    verdict_icon = {"BUY": "▲", "HOLD": "◆", "SELL": "▼"}
    vi = verdict_icon.get(verdict, "●")

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{html_escape(symbol)} — Single Stock Report — {html_escape(date_str)}</title>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Oxygen,sans-serif;background:#f1f5f9;color:#1e293b;padding:24px;max-width:1400px;margin:0 auto;line-height:1.5}}
.page-header{{display:flex;align-items:center;gap:16px;margin-bottom:8px;flex-wrap:wrap}}
.page-header h1{{font-size:1.5em;font-weight:700;color:#0f172a}}
.page-header .sector-badge{{background:#e2e8f0;color:#475569;padding:3px 10px;border-radius:4px;font-size:0.8em;font-weight:500}}
.page-header .date{{color:#94a3b8;font-size:0.85em;margin-left:auto}}
.verdict-bar{{display:flex;align-items:center;gap:14px;background:#fff;border-radius:10px;padding:14px 20px;margin:12px 0 20px;box-shadow:0 1px 3px rgba(0,0,0,0.06);border:1px solid #e2e8f0;flex-wrap:wrap}}
.verdict-tag{{display:inline-flex;align-items:center;gap:6px;padding:5px 16px;border-radius:6px;font-weight:700;font-size:1.1em;color:#fff;background:{verdict_color}}}
.verdict-meta{{color:#64748b;font-size:0.9em;display:flex;gap:16px;flex-wrap:wrap}}
.verdict-meta span{{display:flex;align-items:center;gap:4px}}
.verdict-meta strong{{color:#334155}}
.section{{background:#fff;border:1px solid #e2e8f0;border-radius:10px;padding:20px;margin-bottom:20px;box-shadow:0 1px 3px rgba(0,0,0,0.04)}}
.section h2{{font-size:1.05em;font-weight:600;color:#0f172a;margin-bottom:14px;padding-bottom:8px;border-bottom:2px solid #f1f5f9;display:flex;align-items:center;gap:8px}}
.section h2::before{{content:'';display:inline-block;width:3px;height:18px;background:#3b82f6;border-radius:2px}}
.section h3{{font-size:0.95em;font-weight:600;color:#334155;margin:14px 0 8px}}
.snap-grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(130px,1fr));gap:10px}}
.snap-card{{background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;padding:12px 10px;text-align:center}}
.snap-card .label{{color:#64748b;font-size:0.7em;text-transform:uppercase;letter-spacing:0.4px}}
.snap-card .value{{font-size:1.25em;font-weight:700;margin-top:3px;color:#0f172a}}
.snap-card .value.positive{{color:#16a34a}}
.snap-card .value.negative{{color:#dc2626}}
.snap-card .value.neutral{{color:#d97706}}
.data-grid{{display:grid;grid-template-columns:1fr 1fr 1fr;gap:12px}}
@media(max-width:860px){{.data-grid{{grid-template-columns:1fr 1fr}}}}
@media(max-width:560px){{.data-grid{{grid-template-columns:1fr}}}}
.data-card{{background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;overflow:hidden}}
.data-card .card-head{{background:#f1f5f9;padding:7px 12px;border-bottom:1px solid #e2e8f0;display:flex;align-items:center;gap:7px}}
.data-card .card-head .ch-icon{{font-size:13px;color:#64748b;flex-shrink:0}}
.data-card .card-head .ch-label{{font-size:0.71em;font-weight:600;text-transform:uppercase;letter-spacing:0.5px;color:#475569}}
.data-card table{{width:100%;border-collapse:collapse}}
.data-card td{{padding:6px 12px;border-bottom:1px solid #f1f5f9;font-size:0.83em}}
.data-card tr:last-child td{{border-bottom:none}}
.data-card td:first-child{{color:#64748b}}
.data-card td:last-child{{text-align:right;font-weight:600;font-family:'SF Mono',Consolas,monospace;font-size:0.88em;color:#0f172a}}
.data-card tr:nth-child(even) td{{background:rgba(0,0,0,0.012)}}
.fv-pos{{color:#16a34a!important}}
.fv-neg{{color:#dc2626!important}}
.fv-neu{{color:#d97706!important}}
.exec-summary{{background:#f0f6ff;border:1px solid #bfdbfe;border-left:4px solid #3b82f6;padding:14px 18px;border-radius:8px;margin-bottom:20px;color:#1e40af;line-height:1.65;font-size:0.95em}}
.exec-summary strong{{color:#1d4ed8}}
table{{width:100%;border-collapse:collapse;font-size:0.9em}}
th{{background:#f8fafc;color:#64748b;font-size:0.75em;font-weight:600;text-transform:uppercase;letter-spacing:0.3px;padding:8px 10px;border:1px solid #e2e8f0;text-align:left}}
td{{padding:7px 10px;border:1px solid #e2e8f0}}
tr:nth-child(even) td{{background:#f8fafc}}
.table-wrap{{overflow-x:auto;border:1px solid #e2e8f0;border-radius:8px}}
.tab-bar{{display:flex;gap:4px;margin-bottom:12px}}
.tab-btn{{padding:6px 16px;border:1px solid #e2e8f0;border-radius:6px;background:#fff;color:#64748b;font-size:0.85em;font-weight:500;cursor:pointer;transition:all .15s}}
.tab-btn.active{{background:#1e293b;color:#f8fafc;border-color:#1e293b}}
.tab-btn:hover:not(.active){{background:#f1f5f9}}
.two-col{{display:grid;grid-template-columns:1fr 1fr;gap:16px}}
@media(max-width:768px){{.two-col{{grid-template-columns:1fr}}}}
.pp-bar{{display:flex;align-items:center;gap:10px;margin:5px 0}}
.pp-label{{width:56px;font-size:0.85em;color:#64748b;text-align:right}}
.pp-track{{flex:1;height:22px;background:#e2e8f0;border-radius:6px;overflow:hidden}}
.pp-fill{{height:100%;border-radius:6px;min-width:3px;transition:width .3s}}
.pp-value{{width:64px;font-size:0.85em;font-weight:600;text-align:right}}
.risk-card{{border-radius:8px;padding:12px 14px;margin:6px 0;border-left:4px solid;background:#f8fafc}}
.risk-card .risk-title{{font-weight:600;font-size:0.9em}}
.risk-card .risk-detail{{color:#475569;font-size:0.85em;margin-top:3px;line-height:1.4}}
.risk-high{{border-color:#dc2626;background:#fef2f2}}
.risk-medium{{border-color:#d97706;background:#fffbeb}}
.risk-low{{border-color:#16a34a;background:#f0fdf4}}
.catalyst-card{{border-radius:8px;padding:12px 14px;margin:6px 0;background:#f8fafc;border-left:4px solid}}
.catalyst-pos{{border-color:#16a34a;background:#f0fdf4}}
.catalyst-neg{{border-color:#dc2626;background:#fef2f2}}
.catalyst-card .cat-title{{font-weight:600;font-size:0.9em}}
.catalyst-card .cat-meta{{color:#64748b;font-size:0.8em;margin:2px 0}}
.catalyst-card .cat-detail{{color:#475569;font-size:0.85em;margin-top:3px;line-height:1.4}}
#deepdive-body{{line-height:1.75;font-size:0.95em}}
#deepdive-body h2{{font-size:1.05em;font-weight:600;color:#0f172a;margin:22px 0 10px;padding-bottom:6px;border-bottom:1px solid #e2e8f0}}
#deepdive-body h3{{font-size:0.95em;font-weight:600;color:#334155;margin:16px 0 8px}}
#deepdive-body p{{margin:8px 0;color:#334155}}
#deepdive-body ul,#deepdive-body ol{{margin:6px 0 6px 20px}}
#deepdive-body li{{margin:3px 0}}
#deepdive-body strong{{color:#0f172a}}
.footer{{display:flex;justify-content:space-between;color:#94a3b8;font-size:0.75em;margin-top:24px;padding-top:12px;border-top:1px solid #e2e8f0;flex-wrap:wrap;gap:8px}}
@media print{{body{{padding:0;background:#fff}}.section{{box-shadow:none;page-break-inside:avoid}}}}
</style>
</head>
<body>

<div class="page-header">
  <h1>{html_escape(symbol)}</h1>
  <span class="sector-badge">{html_escape(sector)}</span>
  <span class="date">{html_escape(date_str)}</span>
</div>

<div class="verdict-bar">
  <span class="verdict-tag">{vi} {html_escape(str(verdict))}</span>
  <div class="verdict-meta">
    <span>Confidence: <strong>{html_escape(str(confidence))}</strong></span>
    <span>·</span>
    {f'<span>Target: <strong>{html_escape(str(ai.get("target_price","—")))}</strong></span><span>·</span>' if ai.get("target_price") else ''}
    {f'<span>Stop: <strong>{html_escape(str(ai.get("stop_loss","—")))}</strong></span><span>·</span>' if ai.get("stop_loss") else ''}
    <span>Horizon: <strong>{html_escape(str(ai.get("time_horizon","—")))}</strong></span>
  </div>
</div>

<div class="exec-summary">{html_escape(str(executive))}</div>

<div class="section">
  <h2>Key Metrics</h2>

  <!-- Row 1: Trader-Critical -->
  <div class="snap-grid" style="margin-bottom:6px">
    <div class="snap-card"><div class="label">LTP</div><div class="value">{html_escape(str(ltp)) if ltp is not None else '—'}</div></div>
    <div class="snap-card"><div class="label">Day Change</div><div class="value {'positive' if day_chg and day_chg > 0 else 'negative' if day_chg and day_chg < 0 else ''}">{f'{day_chg:+.2f}%' if day_chg is not None else '—'}</div></div>
    <div class="snap-card"><div class="label">Turnover</div><div class="value">{html_escape(str(_fmt_turnover(turnover)))}</div></div>
    <div class="snap-card"><div class="label">Support</div><div class="value">{html_escape(str(support))}</div></div>
    <div class="snap-card"><div class="label">Resistance</div><div class="value">{html_escape(str(resistance))}</div></div>
    <div class="snap-card"><div class="label">RSI (14)</div><div class="value">{html_escape(str(rsi)) if rsi is not None else '—'}</div></div>
    <div class="snap-card"><div class="label">MACD</div><div class="value" style="font-weight:600;font-size:1.1em;color:{'#16a34a' if macd and 'bull' in str(macd).lower() else '#dc2626' if macd and 'bear' in str(macd).lower() else '#0f172a'}">{html_escape(str(macd)) if macd is not None else '—'}</div></div>
  </div>

  <!-- Row 2: Fundamental Context -->
  <div style="color:#94a3b8;font-size:0.7em;text-transform:uppercase;letter-spacing:0.5px;margin:10px 0 6px">Fundamental Context</div>
  <div class="snap-grid">
    <div class="snap-card"><div class="label">P/E Ratio</div><div class="value">{html_escape(str(fin.get('pe','—')))}</div></div>
    <div class="snap-card"><div class="label">EPS</div><div class="value">{html_escape(str(fin.get('eps','—')))}</div></div>
    <div class="snap-card"><div class="label">Debt/Equity</div><div class="value">{html_escape(str(fin.get('debt_to_equity','—')))}</div></div>
    <div class="snap-card"><div class="label">YoY EPS</div><div class="value {'positive' if fin.get('yoy_earnings_growth',0) and fin['yoy_earnings_growth'] > 0 else 'negative' if fin.get('yoy_earnings_growth',0) and fin['yoy_earnings_growth'] < 0 else ''}">{f'{fin["yoy_earnings_growth"]:+.2f}%' if fin.get("yoy_earnings_growth") is not None else '—'}</div></div>
  </div>
</div>

<div class="section">
  <h2>Broker Flow Analysis</h2>
  <div style="color:#94a3b8;font-size:0.7em;text-transform:uppercase;letter-spacing:0.5px;margin-bottom:6px">Week Range</div>
  <div class="snap-grid" style="margin-bottom:14px">
    <div class="snap-card"><div class="label">Buying Brokers</div><div class="value">{fs_week.get('buying_broker_count','—')}</div></div>
    <div class="snap-card"><div class="label">Concentration</div><div class="value">{fs_week.get('holding_concentration_pct','—')}%</div></div>
    <div class="snap-card"><div class="label">Avg Gain</div><div class="value {'positive' if fs_week.get('avg_gain_week',0) and fs_week['avg_gain_week'] > 0 else 'negative' if fs_week.get('avg_gain_week',0) and fs_week['avg_gain_week'] < 0 else ''}">{f'{fs_week["avg_gain_week"]:+.2f}%' if fs_week.get('avg_gain_week') is not None else '—'}</div></div>
    <div class="snap-card"><div class="label">Top Holder</div><div class="value" style="font-size:0.95em">{_fmt_holder(fs_week)}</div></div>
  </div>

  <div style="color:#94a3b8;font-size:0.7em;text-transform:uppercase;letter-spacing:0.5px;margin:14px 0 6px">Month Range</div>
  <div class="snap-grid" style="margin-bottom:14px">
    <div class="snap-card"><div class="label">Flow Trend</div><div class="value" style="font-size:1em">{html_escape(broker_flow.get('net_flow_trend','—'))}</div></div>
    <div class="snap-card"><div class="label">Concentration</div><div class="value">{fs.get('holding_concentration_pct','—')}%</div></div>
    <div class="snap-card"><div class="label">Buying Brokers</div><div class="value">{fs.get('buying_broker_count','—')}</div></div>
    <div class="snap-card"><div class="label">Conviction</div><div class="value">{html_escape(broker_flow.get('conviction','—'))}</div></div>
  </div>

  {f'<p style="color:#475569;font-size:0.9em;margin-top:10px;padding:10px 14px;background:#f8fafc;border-radius:6px;border:1px solid #e2e8f0">{html_escape(broker_flow.get("analysis",""))}</p>' if broker_flow.get("analysis") else ''}

  <h3 style="margin-top:18px">Broker Holdings</h3>
  {bh_html}
</div>

<div class="section">
  <h2>Price Analysis</h2>
  <div class="snap-grid" style="margin-bottom:14px">
    <div class="snap-card"><div class="label">Momentum</div><div class="value">{html_escape(price_analysis.get('momentum','—'))}</div></div>
    <div class="snap-card"><div class="label">Volume</div><div class="value">{html_escape(price_analysis.get('volume_assessment','—'))}</div></div>
    <div class="snap-card"><div class="label">Support</div><div class="value">{html_escape(str(price_analysis.get('key_levels',{}).get('support','—'))) if price_analysis.get('key_levels') else '—'}</div></div>
    <div class="snap-card"><div class="label">Resistance</div><div class="value">{html_escape(str(price_analysis.get('key_levels',{}).get('resistance','—'))) if price_analysis.get('key_levels') else '—'}</div></div>
  </div>
  <h3>Price Performance</h3>
  {pp_html}

  {_build_price_comparison(pp, symbol)}

  {f'<p style="color:#475569;font-size:0.9em;margin-top:10px;padding:10px 14px;background:#f8fafc;border-radius:6px;border:1px solid #e2e8f0">{html_escape(price_analysis.get("analysis",""))}</p>' if price_analysis.get("analysis") else ''}
</div>

<div class="section">
  <h2>Fundamental Analysis</h2>
  <div class="snap-grid" style="margin-bottom:14px">
    <div class="snap-card"><div class="label">Valuation</div><div class="value">{html_escape(fundamental.get('valuation','—'))}</div></div>
    <div class="snap-card"><div class="label">Profitability</div><div class="value">{html_escape(fundamental.get('profitability','—'))}</div></div>
    <div class="snap-card"><div class="label">Growth</div><div class="value">{html_escape(fundamental.get('growth','—'))}</div></div>
  </div>
  {f'<p style="color:#475569;font-size:0.9em;padding:10px 14px;background:#f8fafc;border-radius:6px;border:1px solid #e2e8f0">{html_escape(fundamental.get("analysis",""))}</p>' if fundamental.get("analysis") else ''}
</div>

<div class="section">
  <h2>All Extracted Data</h2>
  {_build_fields_table(fin)}
</div>

<div class="section">
  <h2>Risk Factors</h2>
  {risk_html}
</div>

<div class="section">
  <h2>Catalysts</h2>
  {catalyst_html}
</div>

<div class="section">
  <h2>Deep Dive Report</h2>
  <div id="deepdive-body">{dd_html}</div>
</div>

<div class="footer">
  <span>Single Stock Report · {html_escape(symbol)} · {html_escape(date_str)}</span>
  <span>Data: {available}/{total} types · {html_escape(config.OPENROUTER_MODEL)}</span>
  <span>{html_escape(datetime.now().strftime('%Y-%m-%d %H:%M'))}</span>
</div>

</body>
</html>"""


def _build_broker_holdings_table(bh: dict) -> str:
    """Build broker holdings HTML table."""
    ranges = bh.get("ranges", {})
    if not ranges:
        return '<p style="color:#9ca3af">No broker holdings data available.</p>'

    range_labels = {"today": "Today", "week": "Week", "month": "Month", "3_month": "3 Month"}
    tabs = []
    panels = []

    for i, (rng, rdata) in enumerate(ranges.items()):
        brokers = rdata.get("brokers", [])
        if not brokers:
            note = rdata.get("_note", "")
            panels.append(f'<div class="bh-panel{" active" if i==0 else ""}"><p style="color:#94a3b8">{html_escape(note) or "No data"}</p></div>')
            tabs.append(f'<button class="tab-btn{" active" if i==0 else ""}" onclick="bhSwitch(this,{i})">{range_labels.get(rng, rng)}</button>')
            continue

        label = range_labels.get(rng, rng)
        tabs.append(f'<button class="tab-btn{" active" if i==0 else ""}" onclick="bhSwitch(this,{i})">{label}</button>')

        holders = sorted([b for b in brokers if (b[5] or 0) > 0], key=lambda x: x[5], reverse=True)[:10]
        sellers = sorted([b for b in brokers if (b[5] or 0) < 0], key=lambda x: x[5])[:10]

        def broker_row(b):
            gc = "#16a34a" if (b[7] or 0) >= 0 else "#dc2626"
            hc = "#16a34a" if (b[5] or 0) > 0 else "#dc2626"
            return f'<tr><td>{b[0]}</td><td style="text-align:right">{_fmt_qty(b[1])}</td><td style="text-align:right">{_fmt_num(b[2])}</td><td style="text-align:right">{_fmt_qty(b[3])}</td><td style="text-align:right">{_fmt_num(b[4])}</td><td style="text-align:right;font-weight:600;color:{hc}">{_fmt_qty(b[5])}</td><td style="text-align:right">{_fmt_num(b[6])}</td><td style="text-align:right;font-weight:600;color:{gc}">{_fmt_pct(b[7])}</td></tr>'

        head = '<thead><tr><th style="text-align:left">Broker</th><th style="text-align:right">Buy Qty</th><th style="text-align:right">Buy Avg</th><th style="text-align:right">Sell Qty</th><th style="text-align:right">Sell Avg</th><th style="text-align:right">Hold Qty</th><th style="text-align:right">Hold Avg</th><th style="text-align:right">Gain %</th></tr></thead>'

        holder_rows = "".join(broker_row(b) for b in holders) if holders else '<tr><td colspan="8" style="color:#94a3b8;text-align:center">No accumulators</td></tr>'
        seller_rows = "".join(broker_row(b) for b in sellers) if sellers else '<tr><td colspan="8" style="color:#94a3b8;text-align:center">No distributors</td></tr>'

        panel = f'''<div class="bh-panel{" active" if i==0 else ""}" style="display:{"block" if i==0 else "none"}">
<div class="two-col">
<div>
  <h3 style="font-size:0.9em;font-weight:600;color:#16a34a;margin-bottom:8px">↑ Top Holders</h3>
  <div class="table-wrap"><table>{head}<tbody>{holder_rows}</tbody></table></div>
</div>
<div>
  <h3 style="font-size:0.9em;font-weight:600;color:#dc2626;margin-bottom:8px">↓ Top Sellers</h3>
  <div class="table-wrap"><table>{head}<tbody>{seller_rows}</tbody></table></div>
</div>
</div>
</div>'''
        panels.append(panel)

    return f'''<div class="tab-bar">{"".join(tabs)}</div>
{"".join(panels)}
<script>
function bhSwitch(btn, idx) {{
  btn.parentElement.querySelectorAll('.tab-btn').forEach(t => t.classList.remove('active'));
  btn.classList.add('active');
  const container = btn.parentElement.parentElement;
  container.querySelectorAll('.bh-panel').forEach((p, i) => {{
    p.style.display = i === idx ? 'block' : 'none';
  }});
}}
</script>'''


def _build_price_performance_bars(pp: dict) -> str:
    """Build price performance bar chart HTML."""
    # Handle compact format: {meta: {schema: [...]}, data: [...]}
    if pp.get("meta") and pp.get("data"):
        schema = pp["meta"].get("schema", [])
        data = pp["data"]
        pp_flat = {}
        for i, k in enumerate(schema):
            if i < len(data):
                pp_flat[k] = data[i]
        pp = pp_flat
    elif isinstance(pp, list):
        # Legacy fallback
        pp = {k: v for k, v in pp} if pp else {}

    periods = [
        ("Today", pp.get("today_return")),
        ("1W", pp.get("one_week_return")),
        ("1M", pp.get("one_month_return")),
        ("3M", pp.get("three_month_return")),
        ("6M", pp.get("six_month_return")),
        ("1Y", pp.get("one_year_return")),
        ("2Y", pp.get("two_year_return")),
        ("5Y", pp.get("five_year_return")),
    ]

    bars = []
    for label, val in periods:
        if val is None:
            continue
        color = "#16a34a" if val >= 0 else "#dc2626"
        width = min(abs(val), 100)
        bars.append(f'''<div class="pp-bar">
<span class="pp-label">{label}</span>
<div class="pp-track"><div class="pp-fill" style="width:{width}%;background:{color}"></div></div>
<span class="pp-value" style="color:{color}">{val:+.2f}%</span>
</div>''')

    if not bars:
        return '<p style="color:#94a3b8">No price performance data available.</p>'

    return "<div>" + "".join(bars) + "</div>"


def _build_price_comparison(pp: dict, symbol: str) -> str:
    """Build comparison table: stock vs sector vs NEPSE returns."""
    comparison = pp.get("comparison", []) if isinstance(pp, dict) else []
    if not comparison:
        return ""
    periods = ["one_month_return", "three_month_return", "six_month_return",
               "one_year_return", "two_year_return", "five_year_return"]
    labels = {"one_month_return": "1M", "three_month_return": "3M",
              "six_month_return": "6M", "one_year_return": "1Y",
              "two_year_return": "2Y", "five_year_return": "5Y"}

    rows_html = ""
    for row in comparison:
        cells = f'<td style="font-weight:500">{html_escape(row.get("label", ""))}</td>'
        for p in periods:
            v = row.get(p)
            if v is None:
                cells += '<td style="text-align:right;color:#94a3b8">—</td>'
            else:
                color = "#16a34a" if v >= 0 else "#dc2626"
                cells += f'<td style="text-align:right;color:{color};font-weight:500">{v:+.2f}%</td>'
        rows_html += f"<tr>{cells}</tr>"

    th = '<th style="text-align:left">Type</th>' + "".join(f'<th style="text-align:right">{labels[p]}</th>' for p in periods)
    return f'''<div style="margin-top:12px">
<h4 style="font-size:0.9em;font-weight:600;color:#334155;margin-bottom:8px">Returns Comparison</h4>
<div class="table-wrap"><table><thead><tr>{th}</tr></thead><tbody>{rows_html}</tbody></table></div>
</div>'''


def _build_risk_factors(risks: list) -> str:
    if not risks:
        return '<p style="color:#94a3b8">No risk factors identified.</p>'
    items = []
    for r in risks:
        sev = r.get("severity", "Medium").lower()
        items.append(f'<div class="risk-card risk-{sev}"><div class="risk-title">{html_escape(r.get("factor",""))} <span style="font-weight:400;color:#64748b">[{sev.upper()}]</span></div><div class="risk-detail">{html_escape(r.get("detail",""))}</div></div>')
    return "".join(items)


def _build_catalysts(cats: list) -> str:
    if not cats:
        return '<p style="color:#94a3b8">No catalysts identified.</p>'
    items = []
    for c in cats:
        impact = c.get("impact", "Neutral").lower()
        cls = "catalyst-pos" if impact == "positive" else "catalyst-neg"
        items.append(f'<div class="catalyst-card {cls}"><div class="cat-title">{html_escape(c.get("catalyst",""))} <span style="font-weight:400;color:#64748b">[{html_escape(impact.upper())}]</span></div><div class="cat-meta">Timeframe: {html_escape(c.get("timeframe","—"))}</div><div class="cat-detail">{html_escape(c.get("detail",""))}</div></div>')
    return "".join(items)


def _render_markdown(md: str) -> str:
    """Simple markdown to HTML converter."""
    if not md:
        return '<p style="color:#9ca3af">No report available.</p>'

    html = md
    # Headers
    html = re.sub(r'^## (.+)$', r'<h2>\1</h2>', html, flags=re.MULTILINE)
    html = re.sub(r'^### (.+)$', r'<h3>\1</h3>', html, flags=re.MULTILINE)
    # Bold
    html = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', html)
    # Italic
    html = re.sub(r'\*(.+?)\*', r'<em>\1</em>', html)
    # Line breaks
    html = html.replace('\n', '<br>')
    # Clean up double breaks after headers
    html = html.replace('</h2><br>', '</h2>')
    html = html.replace('</h3><br>', '</h3>')
    return html


def _fmt_qty(val) -> str:
    if val is None:
        return "—"
    if abs(val) >= 100000:
        return f"{val/100000:.2f}L"
    if abs(val) >= 1000:
        return f"{val/1000:.1f}K"
    return f"{val:,}"


def _fmt_num(val, decimals=1) -> str:
    if val is None:
        return "—"
    return f"{val:.{decimals}f}"


def _fmt_pct(val) -> str:
    if val is None:
        return "—"
    sign = "+" if val >= 0 else ""
    return f"{sign}{val:.2f}%"


def _fmt_market_cap(val) -> str:
    if val is None:
        return "—"
    if val >= 1e9:
        return f"{val/1e9:.1f}B"
    if val >= 1e6:
        return f"{val/1e6:.1f}M"
    return f"{val:,}"


def _fmt_turnover(val) -> str:
    if val is None:
        return "—"
    if val >= 1e7:
        return f"NPR {val/1e7:.1f}Cr"
    if val >= 1e5:
        return f"NPR {val/1e5:.1f}L"
    return f"NPR {val:,.0f}"


def _fmt_holder(fs: dict) -> str:
    top = fs.get("top_holders", [])
    if not top:
        return "—"
    h = top[0]
    bid = h.get("broker_id", "?")
    qty = h.get("hold_quantity", 0)
    if isinstance(qty, (int, float)) and qty >= 1000:
        return f"#{bid} ({qty/1000:.1f}K)"
    return f"#{bid} ({qty})"


FIELD_GROUPS = [
    ("Company Profile", [
        ("sector", "Sector", "text"),
        ("fiscal_year", "Fiscal Year", "text"),
        ("listed_date", "Listed Date", "text"),
        ("promoter_holding", "Promoter Holding", "%"),
        ("public_holding", "Public Holding", "%"),
    ]),
    ("Market & Trading", [
        ("ltp", "LTP", "currency"),
        ("shares_outstanding", "Shares Outstanding", "shares"),
        ("market_cap", "Market Cap", "currency"),
    ]),
    ("Valuation", [
        ("pe", "P/E Ratio", "x"),
        ("pb", "P/B Ratio", "x"),
        ("book_value", "Book Value", "number"),
        ("distance_from_graham_number", "Dist. from Graham No.", "%"),
    ]),
    ("Profitability", [
        ("roe", "ROE", "%"),
        ("eps", "EPS", "number"),
        ("payout_ratio", "Payout Ratio", "%"),
        ("dividend_yield", "Dividend Yield", "%"),
    ]),
    ("Growth", [
        ("yoy_growth", "YoY Growth", "%"),
        ("yoy_earnings_growth", "YoY Earnings Growth", "%"),
        ("qoq_growth", "QoQ Growth", "%"),
        ("qoq_earnings_growth", "QoQ Earnings Growth", "%"),
        ("growth", "Growth (Raw)", "number"),
    ]),
    ("Hydropower Operating Metrics", [
        ("per_mw_cost", "Per MW Cost", "cr"),
        ("installed_capacity_mw", "Installed Capacity", "mw"),
        ("normal_payback_years", "Normal Payback", "years"),
        ("discounted_payback_years", "Discounted Payback", "years"),
    ]),
    ("Technical Indicators", [
        ("rsi_14", "RSI (14)", "number"),
        ("mfi_14", "MFI (14)", "number"),
        ("stochastic_14", "Stochastic (14)", "number"),
        ("macd", "MACD", "text"),
        ("percent_b", "%B", "number"),
        ("price_relative_strength", "Price Rel. Strength", "number"),
        ("price_relative", "Price Relative", "number"),
    ]),
    ("Risk & Volatility", [
        ("beta_3_month", "Beta (3M)", "number"),
        ("alpha_annualized", "Alpha (Annualized)", "number"),
        ("sharpe_ratio", "Sharpe Ratio", "number"),
        ("value_at_risk_95_percent", "VaR (95%)", "number"),
        ("debt_to_equity", "Debt/Equity", "x"),
        ("volatility_50_day", "Volatility (50D)", "number"),
        ("yield_1_year", "Yield (1Y)", "%"),
    ]),
    ("Rankings & Scores", [
        ("f_score", "F-Score", "score"),
        ("z_score", "Z-Score", "number"),
        ("g_score", "G-Score", "score"),
        ("value_rank", "Value Rank", "rank"),
        ("growth_rank", "Growth Rank", "rank"),
        ("size_concentration", "Size Concentration", "rank"),
    ]),
    ("52-Week Range", [
        ("week_52_high", "52W High", "currency"),
        ("week_52_low", "52W Low", "currency"),
        ("dist_from_52w_high_pct", "Dist. from 52W High", "%"),
    ]),
]


def _fmt_field_val(val, fmt: str) -> str:
    """Format a field value for display using fv-pos/fv-neg/fv-neu classes."""
    if val is None:
        return "—"
    if fmt == "currency":
        if isinstance(val, (int, float)):
            if abs(val) >= 1e9:
                return f'NPR {val/1e9:.2f}B'
            elif abs(val) >= 1e7:
                return f'NPR {val/1e7:.2f}Cr'
            elif abs(val) >= 1e3:
                return f'NPR {val:,.2f}'
            return f"NPR {val}"
        return html_escape(str(val))
    if fmt == "%":
        v = float(val)
        cls = "fv-pos" if v > 0 else ("fv-neg" if v < 0 else "fv-neu")
        return f'<span class="{cls}">{v:+.2f}%</span>'
    if fmt == "cr":
        return f"{float(val):.2f} Cr."
    if fmt == "mw":
        return f"{float(val):.2f} MW"
    if fmt == "years":
        return f"{float(val):.2f} Years"
    if fmt == "x":
        v = float(val)
        return f"{v:.2f}x"
    if fmt == "shares":
        return f"{int(val):,}"
    if fmt == "score":
        return f"{int(val)}/9"
    if fmt == "rank":
        return html_escape(val.upper() if isinstance(val, str) else str(val))
    if fmt == "number":
        v = float(val)
        if v > 0:
            return f'<span class="fv-pos">{v:.2f}</span>'
        elif v < 0:
            return f'<span class="fv-neg">{v:.2f}</span>'
        return f"{v:.2f}"
    return html_escape(str(val))


CARD_ICONS = {
    "Company Profile": '<svg class="ch-icon" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 9h18M9 21V9"/></svg>',
    "Market & Trading": '<svg class="ch-icon" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="22 7 13.5 15.5 8.5 10.5 2 17"/><polyline points="16 7 22 7 22 13"/></svg>',
    "Valuation": '<svg class="ch-icon" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="12" y1="1" x2="12" y2="23"/><path d="M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6"/></svg>',
    "Profitability": '<svg class="ch-icon" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg>',
    "Growth": '<svg class="ch-icon" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="23 6 13.5 15.5 8.5 10.5 1 18"/><polyline points="17 6 23 6 23 12"/></svg>',
    "Hydropower Operating Metrics": '<svg class="ch-icon" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M13 2L3 14h9l-1 8 10-12h-9l1-8z"/></svg>',
    "Technical Indicators": '<svg class="ch-icon" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="20" x2="18" y2="10"/><line x1="12" y1="20" x2="12" y2="4"/><line x1="6" y1="20" x2="6" y2="14"/></svg>',
    "Risk & Volatility": '<svg class="ch-icon" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>',
    "Rankings & Scores": '<svg class="ch-icon" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/></svg>',
    "52-Week Range": '<svg class="ch-icon" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="23 6 13.5 15.5 8.5 10.5 1 18"/><polyline points="17 6 23 6 23 12"/></svg>',
}


def _build_fields_table(fin: dict) -> str:
    """Build the All Extracted Data section as a 2-column card grid."""
    if not fin:
        return '<p style="color:#9ca3af">No extracted data available.</p>'

    cards = []
    for group_name, fields in FIELD_GROUPS:
        rows = []
        for key, label, fmt in fields:
            val = fin.get(key)
            if val is None:
                continue
            formatted = _fmt_field_val(val, fmt)
            rows.append(f"<tr><td>{html_escape(label)}</td><td>{formatted}</td></tr>")

        if not rows:
            continue

        icon = CARD_ICONS.get(group_name, "")
        cards.append(f'''<div class="data-card">
<div class="card-head">
{icon}
<span class="ch-label">{html_escape(group_name)}</span>
</div>
<table>{"".join(rows)}</table>
</div>''')

    if not cards:
        return '<p style="color:#9ca3af">No extracted data available.</p>'

    return f'<div class="data-grid">{"".join(cards)}</div>'


def update_index() -> None:
    """Regenerate output/single-stock/index.html from all stock report JSONs."""
    base = config.OUTPUT_DIR / "single-stock"
    if not base.exists():
        return

    rows = []
    for stock_dir in sorted(base.iterdir()):
        if not stock_dir.is_dir() or stock_dir.name == "index.html":
            continue
        reports = sorted(stock_dir.glob(f"{stock_dir.name}_*_report.json"), reverse=True)
        if not reports:
            continue
        latest = reports[0]
        date_str = latest.stem.split("_")[-2] if "_" in latest.stem else "?"
        try:
            with open(latest) as f:
                data = json.load(f)
        except (json.JSONDecodeError, OSError):
            continue

        ai = data.get("ai_analysis", {})
        verdict = ai.get("verdict", "—")
        confidence = ai.get("confidence", "—")
        target = ai.get("target_price", "—")
        stop = ai.get("stop_loss", "—")
        horizon = ai.get("time_horizon", "—")

        html_path = stock_dir / f"{stock_dir.name}_{date_str}_report.html"
        json_path = stock_dir / f"{stock_dir.name}_{date_str}_report.json"
        has_html = f'<a href="{stock_dir.name}/{html_path.name}">HTML</a>' if html_path.exists() else "—"
        has_json = f'<a href="{stock_dir.name}/{json_path.name}">JSON</a>' if json_path.exists() else "—"

        vc = {"BUY": "#16a34a", "HOLD": "#d97706", "SELL": "#dc2626"}.get(verdict, "#6b7280")
        cc = {"High": "#16a34a", "Medium": "#d97706", "Low": "#dc2626"}.get(confidence, "#6b7280")

        rows.append(f"""<tr>
<td style="font-weight:700">{html_escape(stock_dir.name)}</td>
<td style="color:#94a3b8">{html_escape(str(date_str))}</td>
<td style="color:{vc};font-weight:700">{html_escape(str(verdict))}</td>
<td style="color:{cc}">{html_escape(str(confidence))}</td>
<td style="text-align:right">{html_escape(str(target))}</td>
<td style="text-align:right">{html_escape(str(stop))}</td>
<td style="font-size:0.85em;color:#64748b">{html_escape(str(horizon))}</td>
<td style="text-align:center">{has_html} {has_json}</td>
</tr>""")

    if not rows:
        return

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Single Stock Reports — Index</title>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Oxygen,sans-serif;background:#f1f5f9;color:#1e293b;padding:24px;max-width:1200px;margin:0 auto;line-height:1.5}}
h1{{font-size:1.3em;font-weight:700;color:#0f172a;margin-bottom:4px}}
.sub{{color:#94a3b8;font-size:0.85em;margin-bottom:16px}}
table{{width:100%;border-collapse:collapse;font-size:0.88em;background:#fff;border-radius:8px;overflow:hidden;box-shadow:0 1px 3px rgba(0,0,0,0.06)}}
th{{background:#1e293b;color:#f1f5f9;font-size:0.7em;font-weight:600;text-transform:uppercase;letter-spacing:0.5px;padding:10px 12px;text-align:left}}
td{{padding:9px 12px;border-bottom:1px solid #f1f5f9}}
tr:last-child td{{border-bottom:none}}
tr:hover td{{background:#f8fafc}}
a{{color:#3b82f6;text-decoration:none;font-weight:500}}
a:hover{{text-decoration:underline}}
.count{{color:#64748b;font-size:0.85em;margin-top:8px}}
@media(max-width:700px){{th,td{{font-size:0.78em;padding:7px 8px}}}}
</style>
</head>
<body>
<h1>Single Stock Reports</h1>
<p class="sub">Generated {datetime.now().strftime('%Y-%m-%d %H:%M')}</p>
<table>
<thead><tr>
<th>Symbol</th><th>Date</th><th>Verdict</th><th>Confidence</th><th style="text-align:right">Target</th><th style="text-align:right">Stop</th><th>Horizon</th><th style="text-align:center">Links</th>
</tr></thead>
<tbody>{"".join(rows)}</tbody>
</table>
<p class="count">{len(rows)} report(s)</p>
</body>
</html>"""

    path = base / "index.html"
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    logger.info(f"[single_stock] Index updated -> {path}")
