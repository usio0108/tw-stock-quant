"""全市場財報上傳時間回補 → data/market.db 的 report_uploads。

python -m backend.data.report_uploads_sync YYYY    報告年度；一家查一次，全市場約 2 至 3 小時
已有該年度最近一季的公司會略過，中斷後重跑同一指令即可。印一行 JSON 摘要，有錯誤 exit 1。
"""
import argparse
import json
import sys
import time
from contextlib import closing
from datetime import date

from backend.data.market_db import connect, now
from backend.data.universe import stock_universe
from backend.data_service.sources.report_uploads import QuotaExceeded, refresh

REQUEST_INTERVAL = 1
QUOTA_WAIT = 45  # 秒；約 55 秒內只能查 12 次，超過就回「查詢過量」，等額度恢復後重試同一家
MAX_QUOTA_WAITS = 10
MAX_CONSECUTIVE_ERRORS = 3
_DEADLINES = ((3, 31, 5, 15), (6, 30, 8, 14), (9, 30, 11, 14), (12, 31, 3, 31))  # 季底、一般公司申報期限


def last_due(year: int, today: date) -> str | None:
    """該年度已過一般申報期限的最後一季；都還沒到期回 None。"""
    due = [date(year, month, day).isoformat() for month, day, due_month, due_day in _DEADLINES
           if date(year + (month == 12), due_month, due_day) < today]
    return due[-1] if due else None


def _refresh_when_allowed(ticker: str, year: int) -> None:
    for _ in range(MAX_QUOTA_WAITS):
        try:
            return refresh(ticker, year)
        except QuotaExceeded:
            time.sleep(QUOTA_WAIT)
    refresh(ticker, year)


def sync(year: int, period: str) -> dict:
    with closing(connect()) as conn:
        done = {row[0] for row in conn.execute("SELECT ticker FROM report_uploads WHERE period=?", (period,))}
    tickers = [stock["ticker"] for stock in stock_universe()]
    counts = {"skipped": sum(ticker in done for ticker in tickers), "queried": 0}
    errors: list[str] = []
    streak = 0
    for ticker in tickers:
        if ticker in done:
            continue
        time.sleep(REQUEST_INTERVAL)
        try:
            _refresh_when_allowed(ticker, year)
            counts["queried"] += 1
            streak = 0
        except Exception as error:
            errors.append(f"{ticker}: {type(error).__name__}: {error}")
            streak += 1
            if streak == MAX_CONSECUTIVE_ERRORS:
                errors.append(f"連續 {MAX_CONSECUTIVE_ERRORS} 次錯誤，停止抓取；稍後重跑會從這裡繼續")
                break
    return {"status": "error" if errors else "ok", "period": period, **counts, "errors": errors}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m backend.data.report_uploads_sync")
    parser.add_argument("year", type=int, help="西元報告年度")
    year = parser.parse_args(argv).year
    today = now().date()
    if not 2013 <= year <= today.year or (period := last_due(year, today)) is None:
        parser.error("年度須為 2013 年起、至少一季已過申報期限")
    summary = sync(year, period)
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if summary["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
