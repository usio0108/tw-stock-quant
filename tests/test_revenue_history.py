"""月營收歷史回補：續跑、額度等待與連續失敗；不連外。"""
from datetime import date, datetime

import pytest
from fastapi import HTTPException

from backend.data import market_db, revenue_history


def rows(*months):
    return [{"revenue_year": year, "revenue_month": month, "revenue": amount} for year, month, amount in months]


@pytest.fixture
def source(monkeypatch, tmp_path):
    monkeypatch.setattr(market_db, "DB_PATH", tmp_path / "market.db")
    answers, waits, calls = {}, [], []

    def fetch(ticker, dataset, start, end):
        calls.append(ticker)
        answer = answers[ticker].pop(0)
        if isinstance(answer, int):
            raise HTTPException(answer, "失敗")
        return answer

    monkeypatch.setattr(revenue_history, "fetch_records", fetch)
    monkeypatch.setattr(revenue_history, "stock_universe", lambda: [{"ticker": ticker} for ticker in answers])
    monkeypatch.setattr(revenue_history, "now", lambda: datetime(2026, 12, 30, 12, tzinfo=market_db.now().tzinfo))
    monkeypatch.setattr(revenue_history.time, "sleep", waits.append)
    return answers, waits, calls


def stored():
    with market_db.connect() as conn:
        return conn.execute("SELECT ticker, month, revenue FROM revenue_history ORDER BY 1, 2").fetchall()


def test_stores_months_and_a_rerun_only_asks_for_what_is_missing(source):
    answers, _, calls = source
    answers |= {"1101": [rows((2026, 10, 5), (2026, 11, 7), (2026, 9, None))], "1102": [502, rows((2026, 11, 9))]}
    assert revenue_history.run()["status"] == "error"
    assert stored() == [("1101", "2026-10", 5), ("1101", "2026-11", 7)]
    assert revenue_history.run() == {"status": "ok", "stocks": 1, "missing": []}
    assert calls == ["1101", "1102", "1102"] and stored()[-1] == ("1102", "2026-11", 9)


def test_waits_for_the_hourly_limit_and_keeps_old_rows_on_failure(source):
    answers, waits, _ = source
    answers |= {"1101": [503, rows((2026, 10, 5))]}
    assert revenue_history.run()["status"] == "ok" and revenue_history.LIMIT_WAIT in waits
    answers["1101"] = [502]
    assert revenue_history.run()["status"] == "error" and stored() == [("1101", "2026-10", 5)]


def test_stops_after_repeated_failures_but_not_for_stocks_without_data(source):
    answers, _, calls = source
    answers |= {str(ticker): [404] for ticker in range(1101, 1111)}
    assert revenue_history.run()["status"] == "error" and len(calls) == 10
    calls.clear()
    answers |= {ticker: [502] for ticker in answers}
    assert revenue_history.run()["status"] == "stopped" and len(calls) == revenue_history.MAX_CONSECUTIVE_ERRORS


def test_only_expects_months_past_the_deadline():
    assert revenue_history._expected_month(date(2026, 12, 30)) == "2026-11"
    assert revenue_history._expected_month(date(2027, 1, 15)) == "2026-11"
    assert revenue_history._expected_month(date(2027, 2, 5)) == "2026-12"
