"""還原日 K 缺日核對：官方日行情有收盤價、還原日 K 卻沒有的日子（只讀 market.db）。

python -m backend.data.price_gaps          列出缺漏
python -m backend.data.price_gaps --fix    把有缺漏的股票整檔重抓，再核對一次
印一行 JSON 摘要，仍有缺漏 exit 1。只檢查還原日 K 已涵蓋的區間，不含今天。
"""
import argparse
import json
import sqlite3
import sys
import time
from contextlib import closing

from backend.data.market_db import connect, now
from backend.data.universe import stock_universe
from backend.data_service.sources import adjusted

REQUEST_INTERVAL = 1.5  # 秒；Fugle 每分鐘上限 60 次
SHOWN = 20

# 內層走主鍵 (ticker, trade_date)，不必整表展開
_GAPS = """
SELECT r.ticker, r.trade_date FROM adjusted_history h
JOIN daily_prices_raw r ON r.ticker = h.ticker AND r.trade_date >= h.covered_from AND r.trade_date < ?
WHERE r.close_cents IS NOT NULL
  AND NOT EXISTS (SELECT 1 FROM daily_prices_adjusted a WHERE a.ticker = r.ticker AND a.trade_date = r.trade_date)
ORDER BY r.ticker, r.trade_date"""


def find(conn: sqlite3.Connection) -> dict[str, list[str]]:
    """{代碼: [缺的日期]}；只看現在的普通股，ETF 等不在還原日 K 的批次範圍。"""
    stocks = {stock["ticker"] for stock in stock_universe()}
    gaps: dict[str, list[str]] = {}
    for ticker, day in conn.execute(_GAPS, (now().date().isoformat(),)):
        if ticker in stocks:
            gaps.setdefault(ticker, []).append(day)
    return gaps


def fix(tickers: list[str]) -> list[str]:
    errors = []
    for ticker in tickers:
        try:
            requests = adjusted.refetch(ticker)
        except adjusted.SourceError as error:
            errors.append(f"{ticker}: {error}")
            requests = 1
        time.sleep(REQUEST_INTERVAL * requests)
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m backend.data.price_gaps")
    parser.add_argument("--fix", action="store_true", help="把有缺漏的股票整檔重抓")
    args = parser.parse_args(argv)
    with closing(connect()) as conn:
        first, last, days = conn.execute("SELECT MIN(trade_date), MAX(trade_date), COUNT(DISTINCT trade_date) FROM daily_prices_raw").fetchone()
        gaps = find(conn)
        summary: dict = {"checked": {"from": first, "to": last, "trading_days": days}}
        if args.fix and gaps:
            before = len(gaps)
            errors = fix(list(gaps))
            gaps = find(conn)
            summary |= {"refetched": before, "errors": errors}
    summary |= {"status": "gaps" if gaps else "ok", "stocks": len(gaps), "days": sum(map(len, gaps.values())),
                "examples": {ticker: gaps[ticker][:5] for ticker in list(gaps)[:SHOWN]}}
    print(json.dumps(summary, ensure_ascii=False))
    return 1 if gaps else 0


if __name__ == "__main__":
    sys.exit(main())
