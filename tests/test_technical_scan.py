"""全市場還原日 K 更新與技術掃描；不連外。"""
import json
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.data import adjusted_prices_sync, market_db
from backend.data_service.main import app
from backend.data_service.sources import adjusted
from backend.screening import scan

NOW = datetime(2026, 12, 29, 2, tzinfo=timezone(timedelta(hours=8)))


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(market_db, "DB_PATH", tmp_path / "market.db")
    monkeypatch.setattr(market_db, "now", lambda: NOW)
    monkeypatch.setattr(adjusted_prices_sync, "now", lambda: NOW)

    def add(ticker, days=80, last=date(2026, 12, 28), volume=1600, fetched="2026-12-29T01:00:00+08:00"):
        close = 100 + np.arange(days) * 0.2 + np.sin(np.arange(days)) * 2
        with market_db.connect() as conn:
            conn.execute("INSERT INTO securities VALUES (?,?,NULL,'TWSE','股票','半導體業',NULL,1,'x','x','x','x')", (ticker, "名" + ticker))
            conn.execute("INSERT INTO adjusted_history VALUES (?, '2026-01-01', ?)", (ticker, fetched))
            conn.executemany("INSERT INTO daily_prices_adjusted VALUES (?,?,?,?,?,?,?)", [
                (ticker, (last - timedelta(days=days - 1 - i)).isoformat(), round(c * 100) - 10, round(c * 100) + 100,
                 round(c * 100) - 100, round(c * 100), volume if i == days - 1 else 1000) for i, c in enumerate(close)])
    return add


def test_scan_lists_only_stocks_passing_every_rule_on_the_latest_day(db):
    db("1101")
    db("1102", volume=99_999)  # 成交值較大，排前面
    db("1103", volume=1000)  # 量能不足
    db("1104", days=30)  # 掛牌太短
    db("1105", last=date(2026, 12, 20))  # 停牌
    db("1106", fetched=adjusted.EXPIRED)  # 還原基準失效
    db("1107", last=date(2026, 12, 29), days=81)  # 含當日未收完的 K 棒
    summary = scan.scan()
    assert summary["as_of"] == "2026-12-28"
    assert summary["counts"] == {"evaluated": 4, "insufficient_data": 1, "not_current": 1, "stale_adjustment": 1}
    result = TestClient(app).get("/screening/technical").json()
    assert [row["ticker"] for row in result["passed"]][:2] == ["1102", "1101"]
    assert "1103" not in {row["ticker"] for row in result["passed"]}
    row = result["passed"][1]
    assert row["name"] == "名1101" and row["industry"] == "半導體業" and row["volume_ratio"] == 1.6
    assert row["turnover"] == round(row["close"] * 1600) and result["total"] == 7


def test_incomplete_update_keeps_the_previous_scan(db):
    db("1101")
    assert scan.scan()["status"] == "ok"
    db("1102", last=date(2026, 12, 20))
    db("1103", last=date(2026, 12, 20))
    assert scan.scan()["status"] == "error"
    assert scan.latest()["total"] == 1


def test_never_scanned_is_not_an_empty_result(db):
    assert scan.latest()["as_of"] is None
    db("1101")
    assert TestClient(app).get("/screening/technical").json()["as_of"] is None


@pytest.fixture
def loads(db, monkeypatch):
    asked, answers, waits = [], {}, []

    def load(ticker, start):
        asked.append(ticker)
        answer = answers.get(ticker, [None])
        result = answer.pop(0) if len(answer) > 1 else answer[0]
        if isinstance(result, Exception):
            raise result
        return [], *(result or (False, "fresh"))
    monkeypatch.setattr(adjusted, "load", load)
    monkeypatch.setattr(adjusted_prices_sync.time, "sleep", waits.append)
    return asked, answers, waits


def test_sync_skips_todays_and_retries_after_the_quota_resets(db, loads):
    asked, answers, waits = loads
    db("1101")  # 今天已更新
    db("1102", fetched="2026-12-28T02:00:00+08:00")
    answers["1102"] = [adjusted.SourceError("Fugle 回應 HTTP 429"), None]
    answers["1103"] = [(False, "cache_only")]
    summary = adjusted_prices_sync.sync(["1101", "1102", "1103"])
    assert asked == ["1102", "1102", "1103", "1103"] and waits.count(60) == 2
    assert (summary["updated"], summary["skipped"], summary["failed"]) == (1, 1, 1)
    assert summary["errors"] == ["1103: 尾端更新失敗"]


def test_sync_stops_after_repeated_failures(loads):
    asked, answers, _ = loads
    tickers = [str(n) for n in range(1101, 1111)]
    answers.update({t: [adjusted.SourceError("down")] for t in tickers})
    assert adjusted_prices_sync.sync(tickers)["failed"] == 5
    assert len(asked) == 10


def test_missing_key_fails_without_waiting(db, monkeypatch, capsys):
    monkeypatch.delenv("FUGLE_API_KEY", raising=False)
    assert adjusted_prices_sync.main() == 1
    assert "FUGLE_API_KEY" in json.loads(capsys.readouterr().out)["errors"][0]
