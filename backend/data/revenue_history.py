"""逐檔補月營收歷史 → data/market.db 的 revenue_history，供訊號驗證使用。

python -m backend.data.revenue_history
資料來自 FinMind，一檔一次請求。可以隨時中斷，重跑會略過已經有最新月份的股票。
每 50 檔印一行進度；最後印一行 JSON 摘要，有任何一檔補不到 exit 1。
和官方彙總表的 monthly_revenue 分開存：那張記錄公布時間，也用來核對 FinMind 的數字。
"""
import json
import os
import sqlite3
import sys
import time
from collections.abc import Callable
from contextlib import closing
from datetime import date, datetime

from fastapi import HTTPException

from backend.data.announcements_sync import run_logged
from backend.data.market_db import connect, now
from backend.data.universe import stock_universe
from backend.data_service.sources.fundamental import fetch_records

START = date(2019, 1, 1)  # 比股價早三年，年增率與 12 個月新高才算得出來
LIMIT_WAIT = 900  # 秒；額度每小時重算
LIMIT_RETRIES = 6
MAX_CONSECUTIVE_ERRORS = 5


def interval() -> float:
    """FinMind 每小時上限：有 token 600 次、匿名 300 次；留兩成給網站。"""
    return 7.5 if os.environ.get("FINMIND_TOKEN", "").strip() else 15


def _expected_month(today: date) -> str:
    """此刻一定已公布的最新營收月份；每月 10 日是公布期限，多留幾天給來源更新。"""
    back = 1 if today.day >= 20 else 2
    year, month = divmod(today.year * 12 + today.month - 1 - back, 12)
    return f"{year}-{month + 1:02d}"


def store(conn: sqlite3.Connection, ticker: str, today: date) -> int:
    def work(started: str) -> int:
        rows = {f"{row['revenue_year']}-{row['revenue_month']:02d}": row["revenue"]
                for row in fetch_records(ticker, "monthly_revenue", START, today) if row["revenue"] is not None}
        conn.execute("DELETE FROM revenue_history WHERE ticker=?", (ticker,))
        conn.executemany("INSERT INTO revenue_history(ticker, month, revenue, fetched_at) VALUES (?,?,?,?)",
                         [(ticker, month, int(revenue), started) for month, revenue in rows.items()])
        return len(rows)
    return run_logged(conn, "finmind", f"TaiwanStockMonthRevenue/{ticker}", work)


def fetch_each(todo: list[str], work: Callable[[str], object], label: str, until: datetime | None = None) -> dict:
    """逐檔呼叫 work：依額度限速，額度用完就等，連續失敗就停；到了 until 先停下。"""
    missing: list[str] = []
    streak = 0
    for done, ticker in enumerate(todo, 1):
        for attempt in range(LIMIT_RETRIES + 1):
            if until and now() >= until:
                return {"status": "paused", "stocks": len(todo), "left": len(todo) - done + 1, "missing": missing}
            time.sleep(interval())
            try:
                work(ticker)
                streak, error = 0, None
            except HTTPException as failure:
                error = f"{ticker}: {failure.detail}"
                if failure.status_code == 503 and attempt < LIMIT_RETRIES:
                    print(f"{now():%m-%d %H:%M} FinMind 額度用完，{LIMIT_WAIT // 60} 分鐘後再試", flush=True)
                    time.sleep(LIMIT_WAIT)
                    continue
                streak = 0 if failure.status_code == 404 else streak + 1  # 查無資料不是來源故障
            break
        if error:
            missing.append(error)
            if streak == MAX_CONSECUTIVE_ERRORS:
                return {"status": "stopped", "reason": f"連續 {streak} 檔失敗", "missing": missing}
        if done % 50 == 0 or done == len(todo):
            print(f"{now():%m-%d %H:%M} {label} {done}/{len(todo)} 檔", flush=True)
    return {"status": "error" if missing else "ok", "stocks": len(todo), "missing": missing}


def run() -> dict:
    today = now().date()
    with closing(connect()) as conn:
        latest = dict(conn.execute("SELECT ticker, MAX(month) FROM revenue_history GROUP BY ticker"))
        todo = [stock["ticker"] for stock in stock_universe() if latest.get(stock["ticker"], "") < _expected_month(today)]
        return fetch_each(todo, lambda ticker: store(conn, ticker, today), "月營收")


if __name__ == "__main__":
    summary = run()
    print(json.dumps(summary, ensure_ascii=False))
    sys.exit(0 if summary["status"] == "ok" else 1)
