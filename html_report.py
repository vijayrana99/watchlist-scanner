"""
html_report.py — Generates the NEPSE Watchlist Dashboard from enriched watchlist JSON.

Reads from output/report/watchlist_{date}.json and produces
output/report/watchlist_{date}.html using the dashboard template design.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from html import escape as html_escape
from datetime import datetime

import config
import logger


def _extract_action_summary(deep_dive: str) -> str:
    """Extract the action table from the deep dive report markdown."""
    if not deep_dive:
        return "[]"
    idx = deep_dive.find("## 7. Summary Action Table")
    if idx < 0:
        return "[]"
    section = deep_dive[idx:]
    rows = []
    for line in section.split("\n"):
        if line.startswith("| ") and " | " in line:
            cells = [c.strip() for c in line.split("|")[1:-1]]
            if len(cells) >= 2 and cells[0] not in ("Category", "---", "——", ""):
                rows.append({
                    "cat": cells[0] if len(cells) > 0 else "",
                    "symbols": cells[1] if len(cells) > 1 else "",
                    "rationale": cells[2] if len(cells) > 2 else "",
                })
        elif rows and not line.startswith("|"):
            break
    return json.dumps(rows, ensure_ascii=False)


def save_report_from_json(date_str: str) -> Path | None:
    """Load enriched JSON and generate dashboard HTML."""
    json_path = config.OUTPUT_DIR / "report" / f"watchlist_{date_str}.json"
    if not json_path.exists():
        logger.warning(f"[html_report] Enriched JSON not found: {json_path}")
        return None

    with open(json_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    return save_report(data, date_str)


def save_report(enriched_data: dict, date_str: str) -> Path:
    """Generate and save dashboard HTML."""
    html = build_html(enriched_data)
    enriched_dir = config.OUTPUT_DIR / "report"
    enriched_dir.mkdir(parents=True, exist_ok=True)
    path = enriched_dir / f"watchlist_{date_str}.html"
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    logger.info(f"[html_report] Dashboard saved → report/{path.name}")
    return path


def _read_template() -> str:
    """Read the dashboard template from sample file."""
    template_path = Path(__file__).parent / "dashboard_sample.html"
    with open(template_path, "r", encoding="utf-8") as f:
        return f.read()


def build_html(enriched_data: dict) -> str:
    """Build the full dashboard HTML by injecting enriched JSON into the template."""
    template = _read_template()

    # Serialize the enriched data as JSON for embedding (neutralize </script> sequences)
    raw_json = json.dumps(enriched_data, ensure_ascii=False).replace("</", "<\\/")

    # Extract action summary from deep dive
    deep_dive = enriched_data.get("ai_analysis", {}).get("deep_dive_report", "")
    action_rows = _extract_action_summary(deep_dive).replace("</", "<\\/")

    # Find and replace the RAW data: match from "const RAW = " through "};"
    # The sample JSON spans one or many lines, ending with "};" then newline
    match = re.search(r'const RAW = \{.*?\};', template, re.DOTALL)
    if match:
        html = template[:match.start()] + 'const RAW = ' + raw_json + ';\n' + template[match.end():]
    else:
        logger.warning("[html_report] Could not find RAW data in template, using as-is")
        html = template

    # Update the title with the analysis date
    meta = enriched_data.get("meta", {})
    date = html_escape(str(meta.get("analysis_date", datetime.now().strftime("%Y-%m-%d"))))
    html = html.replace(
        "<title>NEPSE Watchlist — May 21, 2026</title>",
        f"<title>NEPSE Watchlist — {date}</title>",
    )

    # Update "Top Holder Summary (1-Year Range)" to "Month Range"
    html = html.replace(
        "Top Holder Summary (1-Year Range)",
        "Top Holder Summary (Month Range)",
    )

    # Update "Top Holders (1-Year)" label to "Month"
    html = html.replace(
        "Top Holders (1-Year)",
        "Top Holders (Month)",
    )

    # Inject action rows from parsed deep dive
    if "ACTION_ROWS" not in html:
        html = html.replace(
            "const RAW =",
            "const ACTION_ROWS = " + action_rows + ";\nconst RAW =",
        )
    else:
        html = html.replace(
            "const ACTION_ROWS = [];",
            "const ACTION_ROWS = " + action_rows + ";",
        )

    return html
