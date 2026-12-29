"""回測假資料庫：結構和 market.db 相同、K 棒合理、有漲跌停與停牌、同一個 seed 結果相同。"""
import sqlite3
from contextlib import closing
from datetime import date

import pandas as pd
import pytest

from backend.backtest import fake_data
from backend.data import market_db

TABLES = ("securities", "daily_prices_raw", "daily_prices_adjusted")


@pytest.fixture(scope="module")
def full_db(tmp_path_factory):
    out = tmp_path_factory.mktemp("fake") / "market_fake.db"
    summary = fake_data.generate(out)  # 預設：50 檔、10 年
    return out, summary


def _bars(path) -> pd.DataFrame:
    with closing(sqlite3.connect(path)) as conn:
        return pd.read_sql_query("SELECT * FROM daily_prices_adjusted ORDER BY ticker, trade_date", conn)


def test_tables_match_the_real_market_db(full_db, tmp_path, monkeypatch):
    out, _ = full_db
    monkeypatch.setattr(market_db, "DB_PATH", tmp_path / "market.db")
    with closing(market_db.connect()) as real, closing(sqlite3.connect(out)) as fake:
        for table in TABLES:
            assert (fake.execute(f"PRAGMA table_info({table})").fetchall()
                    == real.execute(f"PRAGMA table_info({table})").fetchall())


def test_default_size_and_markets(full_db):
    out, summary = full_db
    assert summary["stocks"] == 50 and summary["start"] == "2016-01-01" and summary["end"] == "2025-12-31"
    with closing(sqlite3.connect(out)) as conn:
        securities = dict(conn.execute("SELECT ticker, market FROM securities").fetchall())
        assert conn.execute("SELECT DISTINCT source FROM daily_prices_raw").fetchall() == [("fake",)]
        assert conn.execute("SELECT COUNT(*) FROM daily_prices_raw").fetchone()[0] == summary["rows"]
    assert len(securities) == 50 and securities["2330"] == "TWSE"
    assert set(securities.values()) == {"TWSE", "TPEx"}
    assert summary["days"] == len(fake_data.trading_days(date(2016, 1, 1), date(2025, 12, 31)))


def test_every_bar_is_a_valid_candle_within_price_limits(full_db):
    bars = _bars(full_db[0])
    assert (bars[["open_cents", "high_cents", "low_cents", "close_cents"]] > 0).all().all()
    assert (bars["high_cents"] >= bars[["open_cents", "close_cents"]].max(axis=1)).all()
    assert (bars["low_cents"] <= bars[["open_cents", "close_cents"]].min(axis=1)).all()
    assert (bars["volume_shares"] > 0).all()
    prev = bars.groupby("ticker")["close_cents"].shift()
    rows = bars[prev.notna()]
    bounds = [fake_data.limits(int(p)) for p in prev[prev.notna()]]
    for column in ("open_cents", "high_cents", "low_cents", "close_cents"):
        assert all(low <= v <= high for v, (low, high) in zip(rows[column], bounds, strict=True))
    assert (rows["close_cents"] / prev[prev.notna()] - 1).abs().max() <= 0.10 + 1e-9


def test_has_locked_limit_opens_and_suspensions(full_db):
    out, summary = full_db
    bars = _bars(out)
    prev = bars.groupby("ticker")["close_cents"].shift()
    flat = (bars["open_cents"] == bars["high_cents"]) & (bars["low_cents"] == bars["close_cents"]) & (
        bars["open_cents"] == bars["close_cents"])
    up = flat & (bars["close_cents"] > prev)
    down = flat & (bars["close_cents"] < prev)
    assert up.sum() > 50 and down.sum() > 50
    per_ticker = bars.groupby("ticker").size()
    assert (per_ticker < summary["days"]).all()  # 每檔都有停牌日


def test_same_seed_same_content_and_different_seed_differs(tmp_path):
    kwargs = {"stocks": 3, "start": date(2020, 1, 1), "end": date(2021, 12, 31)}
    a, b, c = (tmp_path / f"{n}.db" for n in "abc")
    fake_data.generate(a, seed=7, **kwargs)
    fake_data.generate(b, seed=7, **kwargs)
    fake_data.generate(c, seed=8, **kwargs)
    assert _bars(a).equals(_bars(b))
    assert not _bars(a).equals(_bars(c))
    fake_data.generate(a, seed=8, **kwargs)  # 覆蓋既有檔案
    assert _bars(a).equals(_bars(c))


def test_refuses_to_overwrite_the_real_market_db():
    with pytest.raises(ValueError, match="拒絕覆蓋"):
        fake_data.generate(market_db.DB_PATH)
    assert not market_db.DB_PATH.exists()
