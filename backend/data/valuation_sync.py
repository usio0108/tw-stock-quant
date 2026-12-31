"""每日本益比、股價淨值比、殖利率（證交所／櫃買中心整批）→ data/market.db 的 daily_valuation。

python -m backend.data.valuation_sync    同步最近 14 個日曆日；更早的用 backend.data.backfill
印一行 JSON 摘要，任何一頁失敗 exit 1。NULL＝交易所不計算（例如虧損沒有本益比）。
"""
import json
import sqlite3
import sys
import time
from contextlib import closing
from datetime import date, timedelta

from backend.data.announcements_sync import run_logged
from backend.data.daily_prices_sync import (
    DEFAULT_DAYS,
    MAX_CONSECUTIVE_ERRORS,
    REQUEST_INTERVAL,
    _fetch,
)
from backend.data.market_db import connect, is_final, is_trading_day, now
from backend.data_service.sources.valuation import _number

MARKETS = {
    "上市": ("twse_valuation", "https://www.twse.com.tw/rwd/zh/afterTrading/BWIBBU_d?date={:%Y%m%d}&selectType=ALL&response=json", "證券代號"),
    "上櫃": ("tpex_valuation", "https://www.tpex.org.tw/www/zh-tw/afterTrading/peQryDate?date={:%Y/%m/%d}&response=json", "股票代號"),
}


def parse(payload: dict, code: str, day: date) -> list[tuple]:
    """(ticker, 本益比, 淨值比, 殖利率 %)；休市回空 list。"""
    stat = payload.get("stat", "")
    if "沒有符合條件" in stat:
        return []
    if stat.lower() != "ok":
        raise ValueError(f"估值回應異常：{stat!r}")
    table = payload if "data" in payload else payload["tables"][0]
    if not table["data"]:
        return []
    if payload.get("date") != f"{day:%Y%m%d}":
        raise ValueError(f"回應日期 {payload.get('date')} 與請求的 {day:%Y%m%d} 不符")
    if table.get("totalCount", len(table["data"])) != len(table["data"]):
        raise ValueError("資料被截斷")
    rows = [dict(zip(table["fields"], row, strict=True)) for row in table["data"]]
    # 本益比與淨值比不會是 0，來源用 0 表示沒有
    return [(row[code].strip(), _number(row["本益比"]) or None, _number(row["股價淨值比"]) or None, _number(row["殖利率(%)"])) for row in rows]


def sync_days(conn: sqlite3.Connection, days: list[date]) -> dict:
    counts = dict.fromkeys(("pages", "skipped", "rows"), 0)
    errors: list[str] = []
    streak = dict.fromkeys(MARKETS, 0)

    def store(url: str, code: str, day: date):
        def work(started: str) -> int:
            rows = parse(_fetch(url), code, day)
            conn.executemany("INSERT OR REPLACE INTO daily_valuation VALUES (?,?,?,?,?)",
                             [(ticker, day.isoformat(), *values) for ticker, *values in rows])
            return len(rows)
        return work

    for day in days:
        for market, (source, template, code) in MARKETS.items():
            if streak[market] >= MAX_CONSECUTIVE_ERRORS:
                continue
            url = template.format(day)
            if is_final(conn, url, day):
                counts["skipped"] += 1
                continue
            time.sleep(REQUEST_INTERVAL)
            try:
                rows = run_logged(conn, source, url, store(url, code, day))
            except Exception as error:
                errors.append(f"{market}估值 {day}: {type(error).__name__}: {error}")
                streak[market] += 1
                continue
            streak[market] = 0
            counts["pages"] += 1
            counts["rows"] += rows
            if not rows and day < now().date() and is_trading_day(conn, day):
                errors.append(f"{market}估值 {day}: 當天有交易，這一頁卻是空的")
    return {"status": "error" if errors else "ok", **counts, "errors": errors}


def main() -> int:
    today = now().date()
    with closing(connect()) as conn:
        summary = sync_days(conn, [today - timedelta(days=i) for i in reversed(range(DEFAULT_DAYS))])
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if summary["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
