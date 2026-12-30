"""全市場普通股與 0050 的還原日 K → data/market.db 的 daily_prices_adjusted，供全市場掃描使用。

python -m backend.data.adjusted_prices_sync
一檔通常一次請求，全市場約 50 分鐘。今天已更新過的會略過，中斷後重跑即可續做。
印一行 JSON 摘要，有任何一檔失敗 exit 1。
"""
import json
import os
import sys
import time
from contextlib import closing
from datetime import datetime, timedelta
from datetime import time as clock

from backend.data.market_db import connect, log_fetch, now
from backend.data.universe import stock_universe
from backend.data_service.sources import adjusted
from backend.paper import db as paper_db
from backend.paper.rules import BENCHMARK

SPAN = timedelta(days=363)  # 和 adjusted 第一次抓的長度相同，一檔一次請求
REQUEST_INTERVAL = 1.5  # 秒；Fugle 歷史行情每分鐘 60 次，留三分之一給看盤頁
RETRY_WAIT = 60  # 秒；額度以分鐘計
MAX_CONSECUTIVE_ERRORS = 5
MARKET_FROM, MARKET_TO = clock(8, 50), clock(13, 30)  # 台北時間；盤中的額度留給模擬交易引擎


def _yield_to_market() -> None:
    current = now()
    if paper_db.DB_PATH.exists() and current.weekday() < 5 and MARKET_FROM <= current.time() < MARKET_TO:
        time.sleep((datetime.combine(current.date(), MARKET_TO, current.tzinfo) - current).total_seconds())


def _update(ticker: str) -> str | None:
    """成功回 None，失敗回原因。"""
    try:
        _, stale, status = adjusted.load(ticker, now().date() - SPAN)
    except adjusted.SourceError as error:
        return str(error)
    if stale:
        return "還原基準改變但整段重抓失敗"
    return None if status == "fresh" else "尾端更新失敗"


def sync(tickers: list[str]) -> dict:
    with closing(connect()) as conn:
        fetched = dict(conn.execute("SELECT ticker, substr(fetched_at, 1, 10) FROM adjusted_history"))
    counts = dict.fromkeys(("updated", "skipped", "failed"), 0)
    errors: list[str] = []
    streak = 0
    for ticker in tickers:
        if fetched.get(ticker) == now().date().isoformat():
            counts["skipped"] += 1
            continue
        _yield_to_market()
        time.sleep(REQUEST_INTERVAL)
        if _update(ticker):
            time.sleep(RETRY_WAIT)
            if reason := _update(ticker):
                counts["failed"] += 1
                errors.append(f"{ticker}: {reason}")
                streak += 1
                if streak == MAX_CONSECUTIVE_ERRORS:
                    errors.append(f"連續 {MAX_CONSECUTIVE_ERRORS} 檔失敗，停止抓取")
                    break
                continue
        streak = 0
        counts["updated"] += 1
    return {"status": "error" if errors else "ok", **counts, "errors": errors}


def main() -> int:
    if not os.environ.get("FUGLE_API_KEY", "").strip():
        print(json.dumps({"status": "error", "errors": ["未設定 FUGLE_API_KEY"]}, ensure_ascii=False))
        return 1
    started = now().isoformat()
    summary = sync([BENCHMARK, *(stock["ticker"] for stock in stock_universe())])  # 0050 供模擬交易比較大盤
    with closing(connect()) as conn, conn:
        log_fetch(conn, "fugle_adjusted", "historical/candles", started, now().isoformat(), summary["status"],
                  summary["updated"], "；".join(summary["errors"]) or None)
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if summary["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
