"""還原日 K 缺日核對；不連外。"""
import json
from datetime import datetime, timedelta, timezone

import pytest

from backend.data import market_db, price_gaps
from backend.data_service.sources import adjusted

NOW = datetime(2026, 12, 29, 12, tzinfo=timezone(timedelta(hours=8)))


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(market_db, "DB_PATH", tmp_path / "market.db")
    for module in (market_db, price_gaps):
        monkeypatch.setattr(module, "now", lambda: NOW)
    monkeypatch.setattr(price_gaps, "stock_universe", lambda: [{"ticker": "2330"}, {"ticker": "6488"}])
    monkeypatch.setattr(price_gaps.time, "sleep", lambda seconds: None)
    with market_db.connect() as conn:
        def raw(ticker, day, close=100):
            conn.execute("INSERT INTO daily_prices_raw(ticker, trade_date, close_cents, volume_shares, turnover_twd, trades, source, fetched_at)"
                         " VALUES (?,?,?,1,1,1,'x','x')", (ticker, day, close))
        for ticker in ("2330", "6488", "0050"):
            for day in ("2026-12-23", "2026-12-24", "2026-12-25", "2026-12-28"):
                raw(ticker, day)
        raw("2330", "2026-12-29")  # 今天
        conn.execute("UPDATE daily_prices_raw SET close_cents=NULL WHERE ticker='6488' AND trade_date='2026-12-24'")  # 沒有成交
        for ticker, days in (("2330", ("23", "25", "28")), ("6488", ("23", "25", "28")), ("0050", ())):
            conn.execute("INSERT INTO adjusted_history VALUES (?,'2026-12-23','x')", (ticker,))
            conn.executemany("INSERT INTO daily_prices_adjusted VALUES (?,?,100,100,100,100,1)", [(ticker, f"2026-12-{d}") for d in days])
    return market_db.connect


def test_reports_only_real_gaps(db, capsys):
    assert price_gaps.main([]) == 1
    summary = json.loads(capsys.readouterr().out)
    assert summary["gaps"] == {"stocks": 1, "days": 1, "examples": {"2330": ["2026-12-24"]}}
    assert (summary["short"]["stocks"], summary["no_session"]["days"]) == (0, 0)


def test_fix_refetches_the_whole_stock_and_checks_again(db, monkeypatch, capsys):
    bar = {"open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "volume": 1}
    source = ["23", "24", "25", "28"]
    monkeypatch.setattr(adjusted, "_fetch_range", lambda ticker, start, end: [{"time": f"2026-12-{d}", **bar} for d in source])
    assert price_gaps.main(["--fix"]) == 0
    assert json.loads(capsys.readouterr().out)["refetched"] == 1


def test_fix_keeps_stored_days_when_the_source_returns_fewer(db, monkeypatch, capsys):
    monkeypatch.setattr(adjusted, "_fetch_range", lambda ticker, start, end: [])
    assert price_gaps.main(["--fix"]) == 1
    assert "缺少已存日期" in json.loads(capsys.readouterr().out)["errors"][0]
    with db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM daily_prices_adjusted WHERE ticker='2330'").fetchone() == (3,)


def test_missing_or_short_history_and_missing_sessions_are_reported(db, capsys):
    with db() as conn:
        conn.execute("INSERT INTO daily_prices_adjusted VALUES ('2330','2026-12-24',1,1,1,1,1)")
        conn.execute("DELETE FROM adjusted_history WHERE ticker='6488'")
        conn.execute("UPDATE adjusted_history SET covered_from='2026-12-25' WHERE ticker='2330'")
        conn.execute("DELETE FROM daily_prices_raw WHERE trade_date='2026-12-25'")
    assert price_gaps.main([]) == 1
    summary = json.loads(capsys.readouterr().out)
    assert summary["short"]["examples"] == ["2330", "6488"]
    assert summary["no_session"]["examples"] == ["2026-12-25"]
