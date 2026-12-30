"""回測資料載入：暖身資料、期間邊界、單位換算、只讀不寫。"""
import sqlite3
from contextlib import closing
from datetime import date

import pandas as pd
import pytest

from backend.backtest import data, fake_data


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    path = tmp_path_factory.mktemp("data") / "fake.db"
    fake_data.generate(path, seed=1, stocks=2, start=date(2020, 1, 1), end=date(2021, 12, 31))
    return path


def test_loads_warmup_before_start_and_stops_at_end(db):
    market = data.load(["2330"], date(2021, 6, 1), date(2021, 6, 30), db, warmup=60)
    df = market.bars["2330"]
    assert list(df.columns) == data.COLUMNS
    assert df.index.is_monotonic_increasing and df.index.is_unique
    assert (df.index < "2021-06-01").sum() == 60
    assert df.index[-1] <= pd.Timestamp("2021-06-30")
    assert market.fake and market.names["2330"] == "測試股2330"


def test_warmup_is_whatever_exists_before_the_first_day(db):
    df = data.load(["2330"], date(2020, 1, 1), date(2020, 3, 31), db).bars["2330"]
    assert df.index[0].date() == date(2020, 1, 1)


def test_prices_are_in_dollars(db):
    df = data.load(["2330"], date(2021, 1, 4), date(2021, 1, 4), db, warmup=0).bars["2330"]
    with closing(sqlite3.connect(db)) as conn:
        row = conn.execute("SELECT open_cents, close_cents, volume_shares FROM daily_prices_adjusted"
                           " WHERE ticker='2330' AND trade_date='2021-01-04'").fetchone()
    assert (df["open"].iloc[0], df["close"].iloc[0], df["volume"].iloc[0]) == (row[0] / 100, row[1] / 100, row[2])


def test_unknown_ticker_or_missing_file_is_an_error(db, tmp_path):
    with pytest.raises(ValueError, match="沒有日 K"):
        data.load(["9999"], date(2021, 1, 1), date(2021, 2, 1), db)
    with pytest.raises(FileNotFoundError, match="fake_data"):
        data.load(["2330"], date(2021, 1, 1), date(2021, 2, 1), tmp_path / "nope.db")


def test_missing_adjusted_table_is_explained(tmp_path):
    import sqlite3 as sq

    from backend.backtest import tools
    path = tmp_path / "raw_only.db"
    with closing(sq.connect(path)) as conn:
        conn.execute("CREATE TABLE securities (ticker TEXT, name TEXT)")
    with pytest.raises(data.DataUnavailable, match="daily_prices_adjusted"):
        data.known_tickers(path)
    result = tools.run_backtest({"name": "x"}, path)
    assert result["ok"] is False and "backfill" in result["errors"][0]["message"]


def test_reading_never_writes(db):
    before = db.stat().st_mtime_ns
    data.load(["2330"], date(2021, 1, 1), date(2021, 2, 1), db)
    data.known_tickers(db)
    assert db.stat().st_mtime_ns == before
    assert not db.with_name(db.name + "-wal").exists()
