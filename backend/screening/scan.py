"""全市場套用單股技術規則（technical-v1）→ data/market.db 的 technical_scan。

python -m backend.screening.scan    只讀已存的還原日 K，不連外；印一行 JSON 摘要
只評最近一個已收完的交易日；當日 K 棒一律排除，理由和單股入口相同。
"""
import json
import sys
from collections import Counter
from contextlib import closing
from datetime import timedelta

import pandas as pd

from backend.data import market_db
from backend.data.universe import industries, stock_universe
from backend.data_service.sources.adjusted import EXPIRED
from backend.screening.technical import evaluate_technical

LOOKBACK = timedelta(days=363)
MIN_COVERAGE = 0.5  # 有最新一天資料的不到一半，代表行情沒更新完，保留上次結果
PRICES = ["open", "high", "low", "close"]


def scan() -> dict:
    now = market_db.now()
    today = now.date()
    tickers = [stock["ticker"] for stock in stock_universe()]
    with closing(market_db.connect()) as conn:
        bars = pd.read_sql_query(
            "SELECT ticker, trade_date, open_cents AS open, high_cents AS high, low_cents AS low,"
            " close_cents AS close, volume_shares AS volume FROM daily_prices_adjusted"
            " WHERE trade_date >= ? AND trade_date < ? ORDER BY ticker, trade_date",
            conn, params=((today - LOOKBACK).isoformat(), today.isoformat()))
        stale = {row[0] for row in conn.execute("SELECT ticker FROM adjusted_history WHERE fetched_at=?", (EXPIRED,))}
        bars = bars[bars["ticker"].isin(tickers)]
        bars[PRICES] = bars[PRICES] / 100
        as_of = bars["trade_date"].max()
        current = set(bars.loc[bars["trade_date"] == as_of, "ticker"])
        if len(current) < len(tickers) * MIN_COVERAGE:
            return {"status": "error", "error": f"{len(tickers)} 檔中只有 {len(current)} 檔有最新資料，保留上次結果"}
        frames = dict(list(bars.groupby("ticker")))
        rows = []
        for ticker in tickers:
            if ticker in stale:
                result = evaluate_technical(pd.DataFrame(), stale_adjust=True)
            elif ticker not in current:
                result = {"status": "not_current", "reason": "最近交易日沒有成交，或行情尚未更新"}
            else:
                frame = frames[ticker]
                result = evaluate_technical(frame.set_index(pd.to_datetime(frame["trade_date"]))[[*PRICES, "volume"]])
            last = frames[ticker].iloc[-1] if ticker in current else None
            rows.append((ticker, as_of, result["status"], result.get("passed"), result.get("score"),
                         None if last is None else round(last["close"] * 100), None if last is None else int(last["volume"]),
                         json.dumps(result.get("rules", []), ensure_ascii=False), result.get("reason"),
                         now.isoformat()))
        with conn:
            conn.execute("DELETE FROM technical_scan")
            conn.executemany("INSERT INTO technical_scan VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
    return {"status": "ok", "as_of": as_of, "counts": Counter(row[2] for row in rows),
            "passed": sum(row[3] is True for row in rows)}


def latest() -> dict:
    """最近一次掃描的摘要與通過全部必要條件的股票，成交值大的在前；沒掃過時 as_of 是 None。"""
    empty = {"as_of": None, "scanned_at": None, "total": 0, "counts": {}, "passed": []}
    if not market_db.DB_PATH.exists():
        return empty
    with closing(market_db.connect()) as conn:
        counts = dict(conn.execute("SELECT status, COUNT(*) FROM technical_scan GROUP BY status"))
        if not counts:
            return empty
        as_of, scanned_at = conn.execute("SELECT as_of, scanned_at FROM technical_scan LIMIT 1").fetchone()
        rows = conn.execute("SELECT ticker, score, close_cents, volume_shares, rules FROM technical_scan"
                            " WHERE passed=1 ORDER BY close_cents * volume_shares DESC").fetchall()
    names = {stock["ticker"]: stock["name"] for stock in stock_universe()}
    sectors = industries()
    passed = []
    for ticker, score, close, volume, rules in rows:
        values = {rule["id"]: rule["values"] for rule in json.loads(rules)}
        passed.append({"ticker": ticker, "name": names.get(ticker, ticker), "industry": sectors.get(ticker), "score": score,
                       "close": close / 100, "turnover": round(close * volume / 100),
                       "volume_ratio": values["volume"]["ratio"], "rsi": values["momentum"]["rsi14"],
                       "patterns": values["pattern"]["bullish"]})
    return {"as_of": as_of, "scanned_at": scanned_at, "total": sum(counts.values()), "counts": counts, "passed": passed}


def main() -> int:
    summary = scan()
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if summary["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
