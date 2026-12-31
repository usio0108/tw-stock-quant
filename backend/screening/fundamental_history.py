"""補齊基本面掃描需要的歷史 → data/market.db；全新安裝靠它才有基本面名單。

python -m backend.screening.fundamental_history
官方 OpenAPI 只有最新一季財報與最新一月營收，缺的向 FinMind 逐檔補。先補營收沒有衰退的股票，
因為衰退的不可能過關；補完就重算名單，再補其餘的。資料齊全時幾乎不發請求。
加上 --all 則為回測補齊每一檔 2019 年起的損益、資產負債與現金流，一檔三次請求。
隨時可以中斷，重跑會接著做；凌晨 1 點自己停，讓每日同步先跑。最後印一行 JSON 摘要，沒補完 exit 1。
"""
import argparse
import json
import sqlite3
import sys
import time
from collections import defaultdict
from contextlib import closing
from datetime import date, datetime, timedelta

from fastapi import HTTPException

from backend.data import backfill, market_db, revenue_history
from backend.data.announcements_sync import run_logged
from backend.data.financials_sync import FIELDS
from backend.data.universe import stock_universe
from backend.data_service.sources.fundamental import fetch_records
from backend.indicators.fundamental import previous_month, previous_quarter
from backend.screening import fundamental_scan

SOURCE = "finmind_statements"
FULL_SOURCE = "finmind_full_history"
START = date(2019, 1, 1)  # 一次請求抓多長都算一次額度
STOP_HOUR = 1
ASK_AGAIN = timedelta(days=30)  # 來源本來就沒有的（剛上市、半年報公司）不用每天問
QUARTER_ENDS = ("03-31", "06-30", "09-30", "12-31")


def _periods(today: date) -> set[str]:
    """掃描會用到的期別：最近五季，加上 F-score 的三個年底。"""
    quarters = [fundamental_scan.due_quarter(today)]
    while len(quarters) < 5:
        quarters.append(previous_quarter(quarters[-1]))
    year = fundamental_scan.due_year(today)
    return {*quarters, *(f"{y}-12-31" for y in (year, year - 1, year - 2))}


def _recent(revenues: dict) -> list[tuple]:
    """最近三個月的（本月, 去年同月）；沒有的是 None。"""
    months = [f"{max(revenues)}-01"] if revenues else []
    while months and len(months) < 3:
        months.append(previous_month(months[-1]))
    return [revenues.get(month[:7], (None, None)) for month in months]


def _declining(revenues: dict) -> bool:
    return any(now is not None and prior and now <= prior for now, prior in _recent(revenues))


def pending(conn: sqlite3.Connection) -> dict[str, list[str]]:
    """還要向 FinMind 補的股票，營收沒有衰退的在前。"""
    now = market_db.now()
    reports, revenues = fundamental_scan.load(conn)
    asked = {row[0] for row in conn.execute(
        "SELECT endpoint FROM fetch_log WHERE source IN ('finmind', ?) AND started_at >= ?"
        " AND (status <> 'error' OR error LIKE '%404:%')", (SOURCE, (now - ASK_AGAIN).isoformat()))}
    needed = _periods(now.date())
    tickers = sorted((stock["ticker"] for stock in stock_universe()), key=lambda t: _declining(revenues.get(t, {})))
    return {
        "revenue": [t for t in tickers if f"TaiwanStockMonthRevenue/{t}" not in asked
                    and (len(recent := _recent(revenues.get(t, {}))) < 3 or any(None in pair for pair in recent))],
        "statements": [t for t in tickers if f"statements/{t}" not in asked and not needed <= reports.get(t, {}).keys()],
        "declining": [t for t in tickers if _declining(revenues.get(t, {}))],
    }


def _records(ticker: str, dataset, today: date) -> dict[str, dict]:
    try:
        rows = fetch_records(ticker, dataset, START, today)
    except HTTPException as error:
        if error.status_code == 404:
            return {}
        raise
    table: dict[str, dict] = defaultdict(dict)
    for row in rows:
        table[row["date"]][row["type"]] = row["value"]
    return table


def _year_to_date(quarters: dict[str, dict], period: str, name: str) -> int | None:
    """FinMind 是單季，資料表存年初起累計；少一季就不算。"""
    values = [quarters.get(f"{period[:5]}{end}", {}).get(name) for end in QUARTER_ENDS if end <= period[5:]]
    return None if None in values else int(sum(values))


def store_statements(conn: sqlite3.Connection, ticker: str, today: date, full: bool = False) -> int:
    def work(started: str) -> int:
        income = _records(ticker, "income_statement", today)
        time.sleep(revenue_history.interval())
        balance = _records(ticker, "balance_sheet", today)
        cash = {}
        if full:
            time.sleep(revenue_history.interval())
            cash = _records(ticker, "cash_flow", today)
        columns = [*FIELDS["income_statement"], *FIELDS["balance_sheet"], "operating_cash_flow_ytd"]
        rows = []
        for period in sorted(income.keys() | balance.keys() | cash.keys()):
            values = [_year_to_date(income, period, name) for name in FIELDS["income_statement"].values()]
            values += [None if (value := balance.get(period, {}).get(name)) is None else int(value)
                       for name in FIELDS["balance_sheet"].values()]
            flow = cash.get(period, {}).get("CashFlowsFromOperatingActivities")  # 來源本來就是年初起累計
            values.append(None if flow is None else int(flow))
            if any(value is not None for value in values):
                rows.append((ticker, period, started, *values))
        # 已經有的官方數字不覆蓋，只補空的
        conn.executemany(
            f"INSERT INTO financial_summaries(ticker, period, fetched_at, {', '.join(columns)}) VALUES (?,?,?{',?' * len(columns)})"
            f" ON CONFLICT(ticker, period) DO UPDATE SET {', '.join(f'{c}=COALESCE({c}, excluded.{c})' for c in columns)}", rows)
        return len(rows)
    return run_logged(conn, FULL_SOURCE if full else SOURCE, f"statements/{ticker}", work)


def _next_stop(now: datetime) -> datetime:
    stop = now.replace(hour=STOP_HOUR, minute=0, second=0, microsecond=0)
    return stop if stop > now else stop + timedelta(days=1)


def run() -> dict:
    start = market_db.now()
    today, until = start.date(), _next_stop(start)
    steps = []
    with closing(market_db.connect()) as conn:
        for growing_only in (True, False):
            done = 0
            for kind, label, store in (("revenue", "月營收歷史", revenue_history.store), ("statements", "財報歷史", store_statements)):
                todo = pending(conn)  # 補完營收才知道哪些真的在成長，財報要重新排
                declining = set(todo["declining"]) if growing_only else set()
                tickers = [ticker for ticker in todo[kind] if ticker not in declining]
                if not tickers:
                    continue
                result = revenue_history.fetch_each(tickers, lambda ticker, store=store: store(conn, ticker, today), label, until)
                steps.append({"step": label, **result})
                done += len(tickers)
                if result["status"] in ("stopped", "paused"):
                    return {"status": result["status"], "steps": steps}
            if done:
                summary = fundamental_scan.scan()
                steps.append({"step": "重算名單", **summary})
    return {"status": "ok" if all(step["status"] == "ok" for step in steps) else "error", "steps": steps}


def full_done(conn: sqlite3.Connection) -> set[str]:
    """已經補過完整歷史的股票，含來源查無資料的。"""
    return {row[0].removeprefix("statements/") for row in conn.execute(
        "SELECT DISTINCT endpoint FROM fetch_log WHERE source=? AND status <> 'error'", (FULL_SOURCE,))}


def run_all() -> dict:
    today = market_db.now().date()
    with closing(market_db.connect()) as conn:
        done = full_done(conn)
        todo = [stock["ticker"] for stock in stock_universe() if stock["ticker"] not in done]

        def work(ticker: str) -> int:
            backfill._yield_to_nightly()
            return store_statements(conn, ticker, today, full=True)
        return revenue_history.fetch_each(todo, work, "完整財報歷史")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(prog="python -m backend.screening.fundamental_history")
    parser.add_argument("--all", action="store_true", help="為回測補齊每一檔 2019 年起的財報")
    summary = run_all() if parser.parse_args().all else run()
    print(json.dumps(summary, ensure_ascii=False))
    sys.exit(0 if summary["status"] == "ok" else 1)
