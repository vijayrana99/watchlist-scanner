"""Unit tests covering core pipeline data transforms, reporting, and bug fixes."""

import json
import sys
import tempfile
import types
import unittest
from pathlib import Path

# Allow running unit tests even in minimal environments without optional deps installed
if "dotenv" not in sys.modules:
    try:
        import dotenv  # noqa: F401
    except ImportError:
        _dotenv = types.ModuleType("dotenv")
        _dotenv.load_dotenv = lambda *a, **kw: False
        sys.modules["dotenv"] = _dotenv

if "rich" not in sys.modules:
    try:
        import rich  # noqa: F401
    except ImportError:
        for _mod_name in ("rich", "rich.console", "rich.table", "rich.panel", "rich.box", "rich.text"):
            _m = types.ModuleType(_mod_name)
            sys.modules[_mod_name] = _m
        sys.modules["rich.console"].Console = lambda *a, **kw: object()
        sys.modules["rich.table"].Table = object
        sys.modules["rich.panel"].Panel = object
        sys.modules["rich.text"].Text = object
        sys.modules["rich"].box = sys.modules["rich.box"]

import config
import compiler
import html_report
import output
import output_manager
import single_stock_compiler
import single_stock_report


class TestPipelineFixes(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self._orig_output_dir = config.OUTPUT_DIR
        config.OUTPUT_DIR = Path(self._tmpdir.name)

    def tearDown(self):
        config.OUTPUT_DIR = self._orig_output_dir
        self._tmpdir.cleanup()

    def test_trader_volume_sentiment_normalization_from_raw_and_compact(self):
        raw_api = {
            "data": [
                {
                    "symbol": "NICA",
                    "bulk_trans": 1000,
                    "match_val": 500,
                    "buy_mkt": 600,
                    "sell_mkt": 400,
                    "buy_val": 1200,
                    "sell_val": 800,
                    "traded_val": 2000,
                    "total_trans": 25,
                }
            ]
        }
        normalized = output_manager.normalize_trader_volume_sentiment(raw_api, "1D")
        self.assertIsNotNone(normalized)
        self.assertEqual(normalized["schema"], output_manager.TRADER_VOLUME_SENTIMENT_SCHEMA)
        self.assertEqual(len(normalized["data"]), 1)
        self.assertEqual(normalized["data"][0][0], "NICA")
        self.assertEqual(normalized["data"][0][9], 1.5)  # mkt_ratio = 600 / 400

        # Idempotent on already-normalized columnar data
        again = output_manager.normalize_trader_volume_sentiment(normalized, "1D")
        self.assertEqual(again, normalized)

    def test_trader_volume_sentiment_bulk_compile_and_single_stock_load(self):
        date_str = "2026-05-28"
        # Simulate raw API file written by bulk run
        raw_api = {
            "data": [
                {
                    "symbol": "NABIL",
                    "bulk_trans": 200,
                    "match_val": 100,
                    "buy_mkt": 300,
                    "sell_mkt": 150,
                    "buy_val": 600,
                    "sell_val": 400,
                    "traded_val": 1000,
                    "total_trans": 10,
                }
            ]
        }
        output_manager.save_json(raw_api, date_str, "trader_volume_sentiment_1D.json", force=True)

        compact_path = output_manager.compile_trader_volume_sentiment(date_str, force=True)
        self.assertIsNotNone(compact_path)
        compact = json.loads(compact_path.read_text(encoding="utf-8"))
        self.assertIn("1D", compact["periods"])
        self.assertEqual(compact["periods"]["1D"][0][0], "NABIL")

        # Single-stock loader also reads the same file cleanly
        loaded = single_stock_compiler._load_trader_volume_sentiment(date_str, "NABIL")
        self.assertIn("1D", loaded)
        self.assertEqual(loaded["1D"]["symbol"], "NABIL")
        self.assertEqual(loaded["1D"]["traded_amount"], 1000.0)

    def test_output_normalise_sell_list_and_legacy_sell_watchlist(self):
        modern = output._normalise_watchlist_data(
            {"watchlist": [{"symbol": "NICA"}], "sell_list": [{"symbol": "ADBL"}]}
        )
        self.assertEqual(len(modern["watchlist"]), 1)
        self.assertEqual(len(modern["sell_watchlist"]), 1)
        self.assertEqual(modern["sell_watchlist"][0]["symbol"], "ADBL")

        legacy = output._normalise_watchlist_data(
            {"buy_watchlist": [{"symbol": "NICA"}], "sell_watchlist": [{"symbol": "SCB"}]}
        )
        self.assertEqual(legacy["watchlist"][0]["symbol"], "NICA")
        self.assertEqual(legacy["sell_watchlist"][0]["symbol"], "SCB")

    def test_html_report_escapes_script_close_tag(self):
        enriched = {
            "meta": {"analysis_date": "2026-05-28"},
            "ai_analysis": {
                "market_comment": "Breakout test </script><script>alert(1)</script>",
                "deep_dive_report": "## 7. Summary Action Table\n| Category | Symbols | Rationale |\n| --- | --- | --- |\n| Buy | NICA | </script>safe |\n",
                "buy": [],
                "sell": [],
            },
        }
        html = html_report.build_html(enriched)
        self.assertNotIn("</script><script>alert(1)</script>", html)
        self.assertIn("<\\/script>", html)

    def test_single_stock_report_updates_index_with_html_link_and_escapes(self):
        date_str = "2026-05-28"
        symbol = "TESTSYM"
        compiled = {
            "meta": {"analysis_date": date_str, "symbol": symbol, "data_freshness": {}},
            "market_data": {
                "symbol": symbol,
                "sector": "Hydropower",
                "financials": {"ltp": 500, "pe": 20, "macd": "<script>x</script>"},
                "broker_holdings": {},
                "price_performance": {},
                "market_snapshot": {},
            },
        }
        ai_resp = {
            "verdict": "BUY",
            "confidence": "High",
            "target_price": "<b>600</b>",
            "stop_loss": 450,
            "time_horizon": "Short-term",
            "executive_summary": "Solid flow.",
            "deep_dive_report": "## 1. Executive Summary\nDetails.",
        }
        single_stock_report.save_single_stock_json(compiled, ai_resp, date_str, symbol)
        html_path = single_stock_report.save_single_stock_html(ai_resp, compiled, date_str, symbol)

        html_content = html_path.read_text(encoding="utf-8")
        self.assertNotIn("<script>x</script>", html_content)
        self.assertIn("&lt;script&gt;x&lt;/script&gt;", html_content)
        self.assertIn("&lt;b&gt;600&lt;/b&gt;", html_content)

        index_path = config.OUTPUT_DIR / "single-stock" / "index.html"
        self.assertTrue(index_path.exists())
        index_html = index_path.read_text(encoding="utf-8")
        self.assertIn(f'{symbol}/{symbol}_{date_str}_report.html', index_html)
        self.assertIn(f'{symbol}/{symbol}_{date_str}_report.json', index_html)

    def test_compiler_compacts_expected_matches_loaded_keys(self):
        result = compiler.compile("2026-05-28")
        self.assertEqual(result["meta"]["compacts_expected"], 11)
        self.assertEqual(result["meta"]["compacts_loaded"], 0)


if __name__ == "__main__":
    unittest.main()
