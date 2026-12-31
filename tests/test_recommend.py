"""每日推薦：用暫存的掃描結果與日 K，不連外。"""
import json
from contextlib import closing
from datetime import date, datetime, timedelta, timezone

import pytest

from backend.data import market_db
from backend.screening import recommend

RULES = json.dumps([{"id": "volume", "values": {"ratio": 1.8}}, {"id": "momentum", "values": {"rsi14": 60}},
                    {"id": "pattern", "values": {"bullish": []}}])
FUNDAMENTAL = json.dumps({"roe": {"percent": 15}, "growth": {"yoy": [1, 2, 3], "months": ["2026-11"]}, "f_score": {"low": 6, "high": 8}})


@pytest.fixture
def day(tmp_path, monkeypatch):
    """day(日期, [(代碼, 分數, 收盤元, 技術合格, 基本面狀態)])：換成這天的掃描結果，隔天凌晨算推薦。"""
    monkeypatch.setattr(market_db, "DB_PATH", tmp_path / "market.db")

    def run(as_of, *stocks):
        now = datetime.fromisoformat(as_of).replace(hour=3, tzinfo=timezone(timedelta(hours=8))) + timedelta(days=1)
        monkeypatch.setattr(market_db, "now", lambda: now)
        with closing(market_db.connect()) as conn, conn:
            conn.execute("DELETE FROM technical_scan")
            conn.execute("DELETE FROM fundamental_scan")
            for ticker, score, price, passed, status in stocks:
                conn.execute("INSERT INTO technical_scan VALUES (?,?,'evaluated',?,?,?,1000,?,NULL,'x')", (ticker, as_of, passed, score, price * 100, RULES))
                conn.execute("INSERT INTO fundamental_scan VALUES (?,?,NULL,?,'x')", (ticker, status, FUNDAMENTAL))
        assert recommend.update()["status"] == "ok"
        return recommend.latest()
    return run


def closes(ticker, last_day, last, usual=100):
    with closing(market_db.connect()) as conn, conn:
        conn.executemany("INSERT OR REPLACE INTO daily_prices_adjusted(ticker, trade_date, open_cents, high_cents, low_cents, close_cents, volume_shares)"
                         " VALUES (?,?,1,1,1,?,1)",
                         [(ticker, (date.fromisoformat(last_day) - timedelta(days=i)).isoformat(), (last if i == 0 else usual) * 100) for i in range(20)])


def tickers(stocks):
    return [stock["ticker"] for stock in stocks]


def test_buys_need_both_sides_and_rank_by_score_then_turnover(day):
    result = day("2026-12-28", ("1101", 95, 15, 1, "passed"), ("2002", 95, 18, 1, "passed"), ("2603", 100, 10, 1, "passed"),
                 ("2303", 100, 16, 1, "failed"), ("2409", 80, 12, 0, "passed"), ("2454", 100, 16, 1, "unknown"))
    assert tickers(result["buys"]) == ["2603", "2002", "1101"]
    assert (result["as_of"], result["buys"][1]["close"], result["buys"][1]["max_price"]) == ("2026-12-28", 18, 18.35)
    assert result["buys"][0]["chip"] is None  # 籌碼沒同步過，不能說成沒有訊號


def test_a_past_pick_is_sold_once_when_it_closes_below_the_average(day):
    day("2026-12-28", ("2330", 95, 100, 1, "passed"), ("1101", 95, 100, 1, "passed"))
    closes("2330", "2026-12-29", 97)
    closes("1101", "2026-12-29", 101)
    closes("2303", "2026-12-29", 50)  # 沒推薦過，不會出現在賣出
    [sell] = day("2026-12-29", ("2330", 65, 97, 0, "passed"))["sells"]
    assert (sell["ticker"], sell["close"], sell["sma20"], sell["recommended_on"]) == ("2330", 97, 99.85, "2026-12-28")
    assert tickers(day("2026-12-29", ("2330", 65, 97, 0, "passed"))["sells"]) == ["2330"]  # 同一天重跑結果相同
    assert day("2026-12-30", ("2330", 65, 97, 0, "passed"))["sells"] == []


def test_missing_scans_keep_the_previous_result(tmp_path, monkeypatch):
    monkeypatch.setattr(market_db, "DB_PATH", tmp_path / "market.db")
    market_db.connect().close()
    assert recommend.update()["status"] == "error"
    assert recommend.latest()["as_of"] is None
