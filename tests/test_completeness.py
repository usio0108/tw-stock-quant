"""完整性檢查與財報上傳時間回補；不連外。"""
import json
from datetime import date, datetime

import pytest

from backend.data import completeness, market_db, report_uploads_sync


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setattr(market_db, "DB_PATH", tmp_path / "market.db")
    monkeypatch.setattr(report_uploads_sync.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(report_uploads_sync, "now", lambda: datetime(2026, 12, 29))
    connection = market_db.connect()
    for ticker, market, kind, listed, active in [
            ("1101", "TWSE", "股票", "2000-01-01", 1), ("2237", "TWSE", "創新板", "2026-08-10", 1),
            ("2330", "TWSE", "股票", "2000-01-01", 1), ("6488", "TPEx", "股票", "2000-01-01", 1),
            ("0050", "TWSE", "ETF", "2000-01-01", 1), ("1258", "TWSE", "股票", "2000-01-01", 0)]:
        connection.execute("INSERT INTO securities VALUES (?,?,NULL,?,?,NULL,?,?,'x','x','x','x')",
                           (ticker, ticker, market, kind, listed, active))
    connection.commit()
    yield connection
    connection.close()


def test_lists_missing_revised_and_unknown_companies_by_market(conn):
    conn.executemany("INSERT INTO monthly_revenue(ticker, month, revenue, first_seen_at) VALUES (?, '2026-07', 1, ?)",
                     [("2330", "a"), ("2330", "b"), ("6488", "a"), ("9999", "a")])
    twse, tpex, unknown = completeness.check(conn)
    # 2237 當時還沒掛牌、0050 不是公司、1258 已下市，都不算缺
    assert (twse["expected"], twse["have"], twse["missing"], twse["revised"]) == (2, 1, ["1101"], ["2330"])
    assert (tpex["expected"], tpex["missing"]) == (1, [])
    assert unknown["not_in_securities"] == ["9999"]


def test_english_report_alone_does_not_count_as_filed(conn):
    conn.executemany("INSERT INTO report_uploads VALUES (?, '2026-09-30', ?, ?, NULL, 'a', 'a')",
                     [("2330", "IFRSs合併財報", "1"), ("1101", "IFRSs英文版-合併財報", "2")])
    assert completeness.check(conn)[0]["missing"] == ["1101", "2237"]


def test_backfill_skips_saved_companies_and_stops_when_blocked(conn, monkeypatch, capsys):
    conn.execute("INSERT INTO report_uploads VALUES ('1101', '2026-09-30', 'k', 'f', NULL, 'a', 'a')")
    conn.commit()
    asked = []
    monkeypatch.setattr(report_uploads_sync, "refresh", lambda ticker, year: asked.append((ticker, year)))
    assert report_uploads_sync.main(["2026"]) == 0
    assert asked == [("2237", 2026), ("2330", 2026), ("6488", 2026)]

    def blocked(ticker, year):
        asked.append(ticker)
        raise ValueError("blocked")

    asked.clear()
    monkeypatch.setattr(report_uploads_sync, "refresh", blocked)
    monkeypatch.setattr(report_uploads_sync, "MAX_CONSECUTIVE_ERRORS", 2)
    capsys.readouterr()
    assert report_uploads_sync.main(["2026"]) == 1
    assert len(asked) == 2 and json.loads(capsys.readouterr().out)["queried"] == 0


def test_backfill_waits_out_the_quota_and_retries_the_same_company(conn, monkeypatch, capsys):
    asked = []

    def refresh(ticker, year):
        asked.append(ticker)
        if asked.count("2330") == 1 and ticker == "2330":
            raise report_uploads_sync.QuotaExceeded("busy")

    monkeypatch.setattr(report_uploads_sync, "refresh", refresh)
    assert report_uploads_sync.main(["2026"]) == 0
    assert asked == ["1101", "2237", "2330", "2330", "6488"]
    assert json.loads(capsys.readouterr().out)["queried"] == 4


@pytest.mark.parametrize(("today", "period"), [
    (date(2026, 5, 15), None), (date(2026, 5, 16), "2026-03-31"), (date(2026, 12, 29), "2026-09-30"),
    (date(2027, 4, 1), "2026-12-31")])
def test_last_due_quarter(today, period):
    assert report_uploads_sync.last_due(2026, today) == period
