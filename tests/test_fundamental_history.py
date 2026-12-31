"""全新安裝補齊基本面歷史：從只有最新一季、最新一月開始；不連外。"""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException

from backend.data import market_db, revenue_history
from backend.data_service import admin
from backend.screening import fundamental_history as history
from backend.screening import fundamental_scan

NOW = datetime(2026, 12, 30, 9, tzinfo=timezone(timedelta(hours=8)))
QUARTERS = [f"{year}-{end}" for year in range(2019, 2027) for end in history.QUARTER_ENDS][:-1]


def statement(ticker, dataset):
    amounts = {"income_statement": lambda n: {"Revenue": 200 + n, "GrossProfit": 80 + n, "IncomeAfterTaxes": 40.0, "EquityAttributableToOwnersOfParent": 40.0},
               "balance_sheet": lambda n: {"TotalAssets": 1000, "CurrentAssets": 400 + n, "CurrentLiabilities": 200, "Equity": 500}}[dataset]
    return [{"stock_id": ticker, "date": day, "type": name, "value": value} for n, day in enumerate(QUARTERS) for name, value in amounts(n).items()]


@pytest.fixture
def fresh(tmp_path, monkeypatch):
    """1101 成長、1102 最新月衰退、1103 剛上市沒有歷史。"""
    monkeypatch.setattr(market_db, "DB_PATH", tmp_path / "market.db")
    clock = {"now": NOW}
    for module in (market_db, revenue_history):
        monkeypatch.setattr(module, "now", lambda: clock["now"])
    monkeypatch.setattr(revenue_history.time, "sleep", lambda seconds: None)
    with market_db.connect() as conn:
        for ticker, revenue in {"1101": 120, "1102": 80, "1103": 150}.items():
            conn.execute("INSERT INTO securities VALUES (?,?,NULL,'TWSE','股票','水泥工業',NULL,1,'x','x','x','x')", (ticker, "名" + ticker))
            conn.execute("INSERT INTO monthly_revenue VALUES (?,'2026-11',?,NULL,'2026-12-11',100)", (ticker, revenue))
            conn.execute("INSERT INTO financial_summaries(ticker, period, net_income_ytd, parent_net_income_ytd, equity, fetched_at)"
                         " VALUES (?,'2026-09-30',121,121,500,'official')", (ticker,))
    calls = []

    def fetch(ticker, dataset, start, end):
        calls.append((ticker, dataset))
        if ticker == "1103":
            raise HTTPException(404, "沒有資料")
        if dataset == "monthly_revenue":
            return [{"revenue_year": y, "revenue_month": m, "revenue": 100 * (1.1 if y == 2026 else 1)} for y in (2025, 2026) for m in range(1, 13) if (y, m) <= (2026, 11)]
        if dataset == "cash_flow":
            return [{"type": "CashFlowsFromOperatingActivities", "date": f"{y}-12-31", "value": 999} for y in (2024, 2025)]
        return statement(ticker, dataset)

    for module in (history, revenue_history, fundamental_scan):
        monkeypatch.setattr(module, "fetch_records", fetch)
    monkeypatch.setattr(fundamental_scan, "_filing_facts", lambda ticker, year: {"2025": {"long_term_debt": 0, "equity_issued": False}, "2024": {"long_term_debt": 0}})
    return calls, clock


def test_a_fresh_install_gets_a_list_and_asks_only_once(fresh):
    calls, _ = fresh
    assert fundamental_scan.scan()["counts"].get("passed") is None
    history.run()
    assert fundamental_scan.latest()["statuses"] == {"1101": "passed", "1102": "failed", "1103": "unknown"}
    assert calls.index(("1101", "balance_sheet")) < calls.index(("1102", "monthly_revenue"))  # 衰退的排最後
    calls.clear()
    assert history.run() == {"status": "ok", "steps": []} and calls == []  # 查無資料的也不重問


def test_quarters_become_year_to_date_and_official_numbers_stay(fresh):
    history.run()
    with market_db.connect() as conn:
        rows = dict(conn.execute("SELECT period, net_income_ytd FROM financial_summaries WHERE ticker='1101'"))
        assets = conn.execute("SELECT assets, fetched_at FROM financial_summaries WHERE ticker='1101' AND period='2026-09-30'").fetchone()
    assert (rows["2025-03-31"], rows["2025-12-31"]) == (40, 160)
    assert rows["2026-09-30"] == 121 and assets == (1000, "official")  # 官方數字不動，只補空的
    assert history._year_to_date({"2025-06-30": {"Revenue": 5}}, "2025-06-30", "Revenue") is None  # 少一季不能當累計


def test_full_history_adds_cash_flow_for_every_stock_and_resumes(fresh, monkeypatch):
    calls, clock = fresh
    monkeypatch.setattr(history.backfill, "now", lambda: clock["now"])
    assert history.run_all() == {"status": "ok", "stocks": 3, "missing": []}
    with market_db.connect() as conn:
        rows = {period: rest for period, *rest in conn.execute(
            "SELECT period, net_income_ytd, assets, operating_cash_flow_ytd FROM financial_summaries WHERE ticker='1101'")}
    assert rows["2019-12-31"] == [160, 1000, None] and rows["2025-12-31"] == [160, 1000, 999]
    assert rows["2026-09-30"][0] == 121  # 官方數字不動
    assert [item for item in admin.status()["backfill"] if item["label"] == "完整財報歷史"][0]["done"] == 3
    calls.clear()
    assert history.run_all()["stocks"] == 0 and calls == []


def test_history_fills_only_what_the_official_revenue_lacks(fresh):
    with market_db.connect() as conn:
        conn.executemany("INSERT INTO revenue_history VALUES ('1101',?,?,'x')", [("2026-11", 999), ("2025-11", 60), ("2026-10", 90), ("2025-10", 80)])
        assert fundamental_scan.load(conn)[1]["1101"] == {"2026-11": (120, 100), "2026-10": (90, 80), "2025-11": (60, None), "2025-10": (80, None)}
        conn.execute("UPDATE monthly_revenue SET prior_year_revenue=NULL")
        assert fundamental_scan.load(conn)[1]["1101"]["2026-11"] == (120, 60)


def test_stops_before_the_nightly_sync_and_resumes(fresh, monkeypatch):
    calls, clock = fresh
    real = revenue_history.store

    def slow(conn, ticker, today):
        clock["now"] += timedelta(hours=20)
        return real(conn, ticker, today)

    monkeypatch.setattr(revenue_history, "store", slow)
    assert history.run()["status"] == "paused" and len(calls) == 1
    clock["now"] = NOW + timedelta(days=1)
    monkeypatch.setattr(revenue_history, "store", real)
    history.run()
    assert calls.count(("1101", "monthly_revenue")) == 1 and fundamental_scan.latest()["statuses"]["1101"] == "passed"


def test_progress_counts_stocks_that_no_longer_need_statements(fresh):
    def progress():
        with market_db.connect() as conn:
            return admin._backfill(conn)[1]["done"]
    assert progress() == 0
    history.run()
    assert progress() == 3
