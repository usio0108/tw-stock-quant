"""市場環境判斷；不連外。"""
from datetime import date, datetime, timedelta, timezone

import pandas as pd
import pytest

from backend.data import market_db
from backend.data_service import main
from backend.screening import market_context as context

DAYS = [(date(2026, 8, 1) + timedelta(days=i)).isoformat() for i in range(100)]


def series(value, last=None):
    values = pd.Series([float(value)] * len(DAYS), index=DAYS)
    if last is not None:
        values.iloc[-5:] = last
    return values


def judge(index_last=110, foreign=1, fx=33, fx_last=None, rate=4, rate_last=None, breadth=0.5):
    return context.evaluate(series(100, index_last), series(foreign), series(fx, fx_last), series(rate, rate_last),
                            series(breadth)).iloc[-1]


@pytest.mark.parametrize(("inputs", "state"), [
    ({}, "多頭"), ({"foreign": -1}, "多頭"), ({"foreign": -1, "breadth": 0.29}, "盤整"),
    ({"index_last": 90}, "盤整"), ({"index_last": 90, "foreign": -1}, "盤整"),
    ({"index_last": 90, "foreign": -1, "fx_last": 33.6}, "空頭"), ({"index_last": 90, "foreign": -1, "fx_last": 33.4}, "盤整"),
    ({"index_last": 90, "breadth": 0.2, "rate_last": 4.4}, "空頭"), ({"index_last": 90, "breadth": 0.2, "rate_last": 4.2}, "盤整")])
def test_state_follows_the_index_and_the_number_of_risks(inputs, state):
    assert judge(**inputs)["raw"] == state


def test_new_state_needs_three_days_in_a_row():
    bull, bear = "多頭", "空頭"
    assert context.confirm([bull, bear, bear, bull, bear, bear, bear, bull]) == [bull] * 6 + [bear] * 2
    assert context.confirm([bull, bear, bear, None, bear, bear, bear]) == [bull] * 3 + [None, bull, bull, bear]
    assert context.confirm([None, None]) == [None, None]


def test_yield_of_the_same_evening_is_not_used():
    rates = series(4)
    rates.iloc[-1] = 5  # 台股收盤時美股還沒收
    table = context.evaluate(series(100, 110), series(1), series(33), rates, series(0.5))
    assert table["us10y_20d"].iloc[-1] == 0


def test_foreign_holiday_uses_the_previous_value_but_a_long_gap_is_unknown():
    fx = series(33)
    assert context.evaluate(series(100, 110), series(1), fx.drop(DAYS[-3:]), series(4), series(0.5))["raw"].iloc[-1] == "多頭"
    assert context.evaluate(series(100, 110), series(1), fx.drop(DAYS[-8:]), series(4), series(0.5))["raw"].iloc[-1] is None


@pytest.fixture
def sources(tmp_path, monkeypatch):
    monkeypatch.setattr(market_db, "DB_PATH", tmp_path / "market.db")
    monkeypatch.setattr(market_db, "now", lambda: datetime.fromisoformat(DAYS[-1]).replace(tzinfo=timezone(timedelta(hours=8))))
    rising = pd.Series([100.0 + i for i in range(len(DAYS))], index=DAYS)
    rising.iloc[-5:] = 90
    monkeypatch.setattr(context, "_index", lambda start, end: rising)
    monkeypatch.setattr(context, "_foreign", lambda start: series(-1))
    monkeypatch.setattr(context, "_yahoo", lambda symbol: series(33))
    monkeypatch.setattr(context, "_breadth", lambda start: series(0.2))


def test_update_excludes_today_and_failure_keeps_the_last_result(sources, monkeypatch):
    assert main.get_market_context()["as_of"] is None
    assert context.main() == 0
    result = main.get_market_context()
    assert (result["as_of"], result["state"], result["since"]) == (DAYS[-2], "空頭", DAYS[-3])  # 跌破後第三天才切換
    assert {risk["id"]: risk["active"] for risk in result["risks"]} == {"foreign": True, "usdtwd": False, "us10y": False, "breadth": True}

    def down(symbol):
        raise OSError("down")
    monkeypatch.setattr(context, "_yahoo", down)
    assert context.main() == 1
    assert main.get_market_context()["as_of"] == DAYS[-2]
    monkeypatch.setattr(context, "_yahoo", lambda symbol: series(33))
    monkeypatch.setattr(context, "_foreign", lambda start: pd.Series(dtype=float))  # HTTP 200 但沒有資料
    assert context.main() == 1
    assert main.get_market_context()["state"] == "空頭"


def test_breadth_counts_common_stocks_above_their_own_average(tmp_path, monkeypatch):
    monkeypatch.setattr(market_db, "DB_PATH", tmp_path / "market.db")
    with market_db.connect() as conn:
        for ticker, last in (("1101", 200), ("1102", 50), ("0050", 50)):
            conn.execute("INSERT INTO securities VALUES (?,?,NULL,'TWSE',?,NULL,NULL,1,'x','x','x','x')",
                         (ticker, ticker, "ETF" if ticker == "0050" else "股票"))
            conn.executemany("INSERT INTO daily_prices_adjusted VALUES (?,?,1,1,1,?,1)",
                             [(ticker, day, last if day == DAYS[-1] else 100) for day in DAYS])
    breadth = context._breadth(date(2026, 1, 1))
    assert breadth.iloc[-1] == 0.5 and pd.isna(breadth.iloc[0])
