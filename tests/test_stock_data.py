"""Offline check of main's existing stock JSON contract."""
import importlib.util
import io
import json
import unittest
from contextlib import redirect_stdout
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "stock_data", Path(__file__).resolve().parents[1] / "backend/api/get_stock_data.py"
)
stock_data = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stock_data)


class StockDataTest(unittest.TestCase):
    def test_backend_package_and_existing_database_location(self):
        from backend.data_service import store
        from backend.data_service.main import health, search_stocks

        self.assertEqual(store.DB_PATH, Path(__file__).resolve().parents[1] / "data/cache.db")
        self.assertEqual(health(), {"status": "ok"})
        self.assertEqual(search_stocks("2330")[0]["ticker"], "2330")

    def test_existing_contract_without_market_network(self):
        candles = [
            {"time": (date(2026, 1, 1) + timedelta(days=i)).isoformat(),
             "open": 100 + i, "high": 102 + i, "low": 99 + i, "close": 101 + i}
            for i in range(80)
        ]
        raw = {"candles": candles,
               "volume": [{"time": c["time"], "value": 1000, "color": "#EF5350"} for c in candles],
               "limit_up": 198, "limit_down": 162, "no_price_limit": False, "limit_date": "2026-03-21", "source_status": "fresh"}
        output = io.StringIO()
        with patch.object(stock_data, "_fetch_candles", return_value=raw), \
             patch("sys.argv", ["get_stock_data.py", "2330"]), redirect_stdout(output):
            stock_data.main()
        result = json.loads(output.getvalue())
        self.assertEqual(result["ticker"], "2330")
        self.assertEqual(result["candles"], candles)
        self.assertEqual(len(result["sma20"]), 61)
        self.assertEqual(len(result["rsi"]), 66)
        self.assertEqual(result["latest"]["price"], 180)
        self.assertEqual(result["patterns"], [])
        self.assertFalse(result["stale_adjust"])
        self.assertEqual(len(result["kd"]["k"]), 72)
        self.assertEqual(len(result["kd"]["d"]), 72)
        self.assertEqual(len(result["atr14"]), 66)
        self.assertEqual(result["atr14"][-1]["value"], 3)

    def _latest(self, closes, **extra):
        times = [(date(2026, 1, 1) + timedelta(days=i)).isoformat() for i in range(len(closes))]
        raw = {"candles": [{"time": t, "open": c, "high": c, "low": c, "close": c} for t, c in zip(times, closes, strict=True)],
               "volume": [{"time": t, "value": 1000, "color": "x"} for t in times], "source_status": "fresh",
               "limit_up": None, "limit_down": None, "no_price_limit": False, "limit_date": None, **extra}
        output = io.StringIO()
        with patch.object(stock_data, "_fetch_candles", return_value=raw), \
             patch("sys.argv", ["get_stock_data.py", "2330"]), redirect_stdout(output):
            stock_data.main()
        return json.loads(output.getvalue())

    def test_daily_change_uses_the_reference_price_not_the_previous_bar(self):
        quote = {"date": "2026-01-02", "price": 105, "reference": 100}
        latest = self._latest([110, 105], quote=quote)["latest"]
        self.assertEqual((latest["price"], latest["change"], latest["change_pct"]), (105, 5, 5))
        self.assertEqual((latest["bar_change"], latest["bar_change_pct"]), (-5, -4.55))
        latest = self._latest([105])["latest"]  # 取不到報價、也沒有前一根
        self.assertEqual((latest["price"], latest["change"], latest["bar_change"]), (105, None, None))

    def test_missing_indicators_are_null_not_neutral(self):
        latest = self._latest([100] * 80)["latest"]
        self.assertIsNone(latest["rsi"])
        self.assertEqual((latest["macd_position"], latest["macd_cross"]), ("equal", "none"))
        latest = self._latest([100] * 75 + [101, 102, 103, 104, 105])["latest"]
        self.assertEqual((latest["macd_position"], latest["macd_cross"]), ("above", "none"))
        self.assertIsNone(self._latest([100] * 3)["latest"]["volume_ratio"])

    def test_earlier_bars_feed_the_indicators_but_are_not_displayed(self):
        closes = [100 + i % 7 for i in range(120)]
        full, cropped = self._latest(closes), self._latest(closes, display_from="2026-04-21")
        self.assertEqual(len(cropped["candles"]), 10)
        self.assertEqual(cropped["sma60"], full["sma60"][-10:])
        self.assertEqual(cropped["latest"], full["latest"])

    def test_stale_adjustment_stops_calculation(self):
        output = io.StringIO()
        with patch.object(stock_data, "_fetch_candles", return_value={"stale_adjust": True}), \
             patch.object(stock_data, "add_indicators") as calculate, \
             patch("sys.argv", ["get_stock_data.py", "2330"]), redirect_stdout(output):
            stock_data.main()
        result = json.loads(output.getvalue())
        self.assertTrue(result["stale_adjust"])
        self.assertIn("error", result)
        self.assertNotIn("candles", result)
        calculate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
