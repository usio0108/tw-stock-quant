"""埋規律的假資料與整套自我驗證：隨機資料上策略不賺錢，埋了規律的資料上抓得到。"""
import sqlite3
from contextlib import closing
from datetime import date

import pandas as pd
import pytest

from backend.backtest import fake_data, selfcheck

SMALL = {"seed": 42, "stocks": 12, "start": date(2016, 1, 1), "end": date(2021, 12, 31),
         "period": {"start": "2017-01-01", "end": "2021-12-31"}}


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    return selfcheck.run(tmp_path_factory.mktemp("selfcheck"), **SMALL)


def test_planted_data_keeps_valid_candles_and_differs_from_random(tmp_path):
    kwargs = {"seed": 5, "stocks": 2, "start": date(2018, 1, 1), "end": date(2020, 12, 31)}
    fake_data.generate(tmp_path / "r.db", **kwargs)
    fake_data.generate(tmp_path / "p.db", plant=True, **kwargs)
    with closing(sqlite3.connect(tmp_path / "r.db")) as r, closing(sqlite3.connect(tmp_path / "p.db")) as p:
        query = "SELECT * FROM daily_prices_adjusted ORDER BY ticker, trade_date"
        random, planted = pd.read_sql_query(query, r), pd.read_sql_query(query, p)
    assert list(random["trade_date"]) == list(planted["trade_date"])  # 停牌日相同，只有價格不同
    assert not random.equals(planted)
    prev = planted.groupby("ticker")["close_cents"].shift()
    rows = planted[prev.notna()]
    assert all(low <= c <= high for c, (low, high) in
               zip(rows["close_cents"], (fake_data.limits(int(v)) for v in prev.dropna()), strict=True))
    assert (planted["high_cents"] >= planted[["open_cents", "close_cents"]].max(axis=1)).all()


def test_random_data_shows_no_edge(result):
    assert result["random"]["trades"] > 200
    assert abs(result["random"]["t"]) < selfcheck.RANDOM_MAX_T


def test_planted_pattern_is_found(result):
    planted = result["planted"]
    assert planted["t"] > selfcheck.PLANTED_MIN_T
    assert planted["avg_gross_return"] > result["random"]["avg_gross_return"]
    assert planted["avg_total_return"] > planted["avg_buy_and_hold"]
    assert result["passed"]
