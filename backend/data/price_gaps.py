"""歷史股價完整性核對（只讀 market.db）。查三件事：
gaps        官方日行情有收盤價、還原日 K 卻沒有的日子
short       還原日 K 沒有涵蓋到官方日行情那麼早，或整檔沒有
no_session  兩個市場的官方日行情整天都缺（以台積電的還原日 K 當交易日曆）

python -m backend.data.price_gaps          列出缺漏
python -m backend.data.price_gaps --fix    重抓 gaps 與 short 的股票，再核對一次
印一行 JSON 摘要，仍有缺漏 exit 1。不含今天。no_session 要用 daily_prices_sync --from 補。
"""
import argparse
import json
import sqlite3
import sys
import time
from contextlib import closing
from datetime import date

from backend.data.market_db import connect, now
from backend.data.universe import stock_universe
from backend.data_service.sources import adjusted

REQUEST_INTERVAL = 1.5  # 秒；Fugle 每分鐘上限 60 次
SHOWN = 20
CALENDAR = "2330"  # 每個交易日都有成交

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


def find_short(conn: sqlite3.Connection) -> dict[str, str]:
    """{代碼: 官方日行情最早有收盤價的日子}，還原日 K 沒涵蓋到那天的股票。"""
    covered = dict(conn.execute("SELECT ticker, covered_from FROM adjusted_history"))
    short = {}
    for stock in stock_universe():
        first = conn.execute("SELECT MIN(trade_date) FROM daily_prices_raw WHERE ticker=? AND close_cents IS NOT NULL AND trade_date < ?",
                             (stock["ticker"], now().date().isoformat())).fetchone()[0]
        if first and covered.get(stock["ticker"], "9999") > first:
            short[stock["ticker"]] = first
    return short


def missing_sessions(conn: sqlite3.Connection) -> list[str]:
    return [row[0] for row in conn.execute(
        "SELECT trade_date FROM daily_prices_adjusted a WHERE ticker=? AND trade_date < ?"
        " AND trade_date > (SELECT MIN(trade_date) FROM daily_prices_raw)"
        " AND NOT EXISTS (SELECT 1 FROM daily_prices_raw r WHERE r.trade_date = a.trade_date) ORDER BY trade_date",
        (CALENDAR, now().date().isoformat()))]


def fix(gaps: list[str], short: dict[str, str]) -> list[str]:
    errors = []
    for ticker in dict.fromkeys([*short, *gaps]):
        try:
            if ticker in short:
                adjusted.load(ticker, date.fromisoformat(short[ticker]))
            requests = adjusted.refetch(ticker) if ticker in gaps else 0
            requests += (now().date() - date.fromisoformat(short[ticker])).days // 365 + 2 if ticker in short else 0
        except adjusted.SourceError as error:
            errors.append(f"{ticker}: {error}")
            requests = 1
        time.sleep(REQUEST_INTERVAL * requests)
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m backend.data.price_gaps")
    parser.add_argument("--fix", action="store_true", help="重抓有缺漏或歷史不夠長的股票")
    args = parser.parse_args(argv)
    with closing(connect()) as conn:
        first, last, days = conn.execute("SELECT MIN(trade_date), MAX(trade_date), COUNT(DISTINCT trade_date) FROM daily_prices_raw").fetchone()
        gaps, short = find(conn), find_short(conn)
        summary: dict = {"checked": {"from": first, "to": last, "trading_days": days}}
        if args.fix and (gaps or short):
            summary |= {"refetched": len(gaps.keys() | short.keys()), "errors": fix(list(gaps), short)}
            gaps, short = find(conn), find_short(conn)
        sessions = missing_sessions(conn)
    bad = bool(gaps or short or sessions)
    summary |= {"status": "gaps" if bad else "ok",
                "gaps": {"stocks": len(gaps), "days": sum(map(len, gaps.values())), "examples": {t: gaps[t][:5] for t in list(gaps)[:SHOWN]}},
                "short": {"stocks": len(short), "examples": list(short)[:SHOWN]},
                "no_session": {"days": len(sessions), "examples": sessions[:SHOWN]}}
    print(json.dumps(summary, ensure_ascii=False))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
