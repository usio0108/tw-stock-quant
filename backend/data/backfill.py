"""一次補齊多年歷史：官方日行情 → 法人與融資 → 還原日 K，供回測與事件研究使用。

python -m backend.data.backfill [--years 5]
可以隨時中斷，重跑會略過已經抓過的。01:30–05:00 暫停，讓每日同步先跑。
每段印一行進度；最後印一行 JSON 摘要，有任何一頁補不到 exit 1，再跑一次只會重試那些。
"""
import argparse
import json
import math
import os
import sqlite3
import sys
import time
from collections.abc import Callable
from contextlib import closing
from datetime import date, datetime, timedelta
from datetime import time as clock

from backend.data import chip_sync, daily_prices_sync
from backend.data.market_db import connect, now
from backend.data.universe import stock_universe
from backend.data_service.sources import adjusted

PAUSE_FROM, PAUSE_TO = clock(1, 30), clock(5, 0)  # 台北時間；每日同步 02:00 開始，約 1 個多小時
BATCH_DAYS = 10
ATTEMPTS = 3
RETRY_WAIT = 600  # 秒；官方網站暫時擋連線時多等一會
FUGLE_INTERVAL = 1.5  # 秒；每分鐘上限 60 次，留三分之一給看盤頁
FUGLE_RETRY_WAIT = 60
MAX_CONSECUTIVE_ERRORS = 5


class Unreachable(Exception):
    """來源連續失敗，繼續試只會更糟。"""


def _log(message: str) -> None:
    print(f"{now():%m-%d %H:%M} {message}", flush=True)


def _yield_to_nightly() -> None:
    current = now()
    if PAUSE_FROM <= current.time() < PAUSE_TO:
        _log(f"暫停到 {PAUSE_TO:%H:%M}，讓每日同步先跑")
        time.sleep((datetime.combine(current.date(), PAUSE_TO, current.tzinfo) - current).total_seconds())


def _candidate_days(start: date, end: date) -> list[date]:
    """新到舊，略過週日；週六可能補行交易。由新往舊補，已有的日期才會一直是連續的。"""
    days = [end - timedelta(days=i) for i in range((end - start).days + 1)]
    return [day for day in days if day.weekday() != 6]


def _by_day(name: str, days: list[date], sync_days: Callable[[list[date]], tuple[bool, list[str]]]) -> list[str]:
    """sync_days 回 (這批有沒有任何一頁成功或已經有了, 錯誤)。回傳最後仍補不到的項目。"""
    missing: list[str] = []
    for at in range(0, len(days), BATCH_DAYS):
        batch = days[at:at + BATCH_DAYS]
        for attempt in range(ATTEMPTS):
            _yield_to_nightly()
            reachable, errors = sync_days(batch)
            if not errors:
                break
            if attempt < ATTEMPTS - 1:
                _log(f"{name} {batch[-1]}～{batch[0]} 有 {len(errors)} 個錯誤，{RETRY_WAIT // 60} 分鐘後重試：{errors[0]}")
                time.sleep(RETRY_WAIT)
        else:
            if not reachable:
                raise Unreachable(f"{name} 停在 {batch[0]}：{errors[0]}")
            missing += errors
        _log(f"{name} 補到 {batch[-1]}（{min(at + BATCH_DAYS, len(days))}/{len(days)} 天）")
    return missing


def _prices(conn: sqlite3.Connection, days: list[date]) -> tuple[bool, list[str]]:
    result = daily_prices_sync.sync_days(conn, days)
    return any(m["ok"] + m["empty"] + m["skipped"] for m in result["markets"].values()), result["errors"]


def _chip(conn: sqlite3.Connection, days: list[date]) -> tuple[bool, list[str]]:
    result = chip_sync.sync_days(conn, days)
    return result["pages"] + result["holidays"] + result["skipped"] > 0, result["errors"]


def _trading_days(conn: sqlite3.Connection, start: date) -> list[date]:
    """官方日行情有資料的日子，新到舊；先補行情就不必為假日多問四次籌碼。"""
    return [date.fromisoformat(row[0]) for row in conn.execute(
        "SELECT DISTINCT trade_date FROM daily_prices_raw WHERE trade_date >= ? ORDER BY trade_date DESC", (start.isoformat(),))]


def _adjusted(tickers: list[str], start: date) -> list[str]:
    with closing(connect()) as conn:
        covered = {ticker: date.fromisoformat(day) for ticker, day in conn.execute("SELECT ticker, covered_from FROM adjusted_history")}
    todo = [ticker for ticker in tickers if covered.get(ticker, date.max) > start]
    missing: list[str] = []
    streak = 0
    for done, ticker in enumerate(todo, 1):
        _yield_to_nightly()
        years = math.ceil((min(covered.get(ticker, date.max), now().date()) - start).days / 365)
        for wait in (FUGLE_RETRY_WAIT, 0):
            try:
                adjusted.load(ticker, start)
                streak, error = 0, None
            except adjusted.SourceError as failure:
                error = f"{ticker}: {failure}"
            time.sleep(FUGLE_INTERVAL * (years + 1))  # 一年一次請求，外加核對尾端一次
            if error is None:
                break
            time.sleep(wait)
        if error:
            missing.append(error)
            streak += 1
            if streak == MAX_CONSECUTIVE_ERRORS:
                raise Unreachable(f"還原日 K 連續 {streak} 檔失敗：{error}")
        if done % 50 == 0 or done == len(todo):
            _log(f"還原日 K {done}/{len(todo)} 檔")
    return missing


def run(years: int) -> dict:
    today = now().date()
    start = today - timedelta(days=365 * years)
    missing: list[str] = []
    try:
        with closing(connect()) as conn:
            # 今天的資料還沒公布完，留給每日同步
            missing += _by_day("日行情", _candidate_days(start, today - timedelta(days=1)), lambda days: _prices(conn, days))
            missing += _by_day("法人與融資", _trading_days(conn, start), lambda days: _chip(conn, days))
        missing += _adjusted([stock["ticker"] for stock in stock_universe()], start)
    except Unreachable as error:
        return {"status": "stopped", "from": start.isoformat(), "reason": str(error), "missing": missing}
    return {"status": "error" if missing else "ok", "from": start.isoformat(), "missing": missing}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m backend.data.backfill")
    parser.add_argument("--years", type=int, default=5, choices=range(1, 11), metavar="1-10", help="往回補幾年，預設 5")
    args = parser.parse_args(argv)
    if not os.environ.get("FUGLE_API_KEY", "").strip():
        print(json.dumps({"status": "error", "reason": "未設定 FUGLE_API_KEY"}, ensure_ascii=False))
        return 1
    summary = run(args.years)
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if summary["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
