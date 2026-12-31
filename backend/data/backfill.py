"""一次補齊多年歷史：官方日行情 → 法人與融資 → 本益比與淨值比 → 還原日 K，供回測與事件研究使用。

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

from backend.data import chip_sync, daily_prices_sync, valuation_sync
from backend.data.market_db import connect, now
from backend.data.universe import stock_universe
from backend.data_service.sources import adjusted

PAUSE_FROM, PAUSE_TO = clock(1, 30), clock(5, 0)  # 台北時間；每日同步 02:00 開始，約 1 個多小時
BATCH_DAYS = 10
ATTEMPTS = 3
BLOCKED_ERRORS = 3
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


def _by_day(name: str, days: list[date], sync_days: Callable[[list[date]], list[str]], missing: list[str]) -> None:
    """sync_days 回傳這批的錯誤；重試後仍補不到的加進 missing。"""
    failed_batches = 0
    for at in range(0, len(days), BATCH_DAYS):
        batch = days[at:at + BATCH_DAYS]
        for attempt in range(ATTEMPTS):
            _yield_to_nightly()
            errors = sync_days(batch)
            if not errors:
                break
            if attempt < ATTEMPTS - 1:
                _log(f"{name} {batch[-1]}～{batch[0]} 有 {len(errors)} 個錯誤，{RETRY_WAIT // 60} 分鐘後重試：{errors[0]}")
                time.sleep(RETRY_WAIT)
        missing += errors
        # 零星幾頁壞掉就記下來往下補；連兩批都大量失敗才是來源擋連線
        failed_batches = failed_batches + 1 if len(errors) >= BLOCKED_ERRORS else 0
        if failed_batches == 2:
            raise Unreachable(f"{name} 停在 {batch[0]}：{errors[0]}")
        _log(f"{name} 補到 {batch[-1]}（{min(at + BATCH_DAYS, len(days))}/{len(days)} 天）")


def _trading_days(conn: sqlite3.Connection, start: date) -> list[date]:
    """官方日行情有資料的日子，新到舊；先補行情就不必為假日多問四次籌碼。"""
    return [date.fromisoformat(row[0]) for row in conn.execute(
        "SELECT DISTINCT trade_date FROM daily_prices_raw WHERE trade_date >= ? ORDER BY trade_date DESC", (start.isoformat(),))]


def _adjusted(tickers: list[str], start: date, missing: list[str]) -> None:
    with closing(connect()) as conn:
        covered = {ticker: date.fromisoformat(day) for ticker, day in conn.execute("SELECT ticker, covered_from FROM adjusted_history")}
    todo = [ticker for ticker in tickers if covered.get(ticker, date.max) > start]
    streak = 0
    for done, ticker in enumerate(todo, 1):
        _yield_to_nightly()
        years = math.ceil((min(covered.get(ticker, date.max), now().date()) - start).days / 365)
        for wait in (FUGLE_RETRY_WAIT, 0):
            try:
                rows, _, _ = adjusted.load(ticker, start)
                streak, error = 0, None
                if not rows:
                    missing.append(f"{ticker}: Fugle 沒有還原日 K")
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


def run(years: int) -> dict:
    today = now().date()
    start = today - timedelta(days=365 * years)
    missing: list[str] = []
    try:
        with closing(connect()) as conn:
            # 今天的資料還沒公布完，留給每日同步
            _by_day("日行情", _candidate_days(start, today - timedelta(days=1)),
                    lambda days: daily_prices_sync.sync_days(conn, days)["errors"], missing)
            _by_day("法人與融資", _trading_days(conn, start), lambda days: chip_sync.sync_days(conn, days)["errors"], missing)
            _by_day("本益比與淨值比", _trading_days(conn, start), lambda days: valuation_sync.sync_days(conn, days)["errors"], missing)
        _adjusted([stock["ticker"] for stock in stock_universe()], start, missing)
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
