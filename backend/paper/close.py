"""模擬交易每日結算。收盤後先用報價來源的收盤價算一版暫定成績；隔天開盤前再用官方收盤價校正，
股利入帳與股本變動凍結持股也在那時做。

python -m backend.paper.close                      # 補齊所有還沒結算的交易日
python -m backend.paper.close --resolve 帳戶編號 股票 股數差 現金差（元） 原因
"""
import argparse
import json
import sqlite3
import sys
from collections.abc import Callable
from contextlib import closing
from datetime import datetime, time, timedelta

from backend.data import market_db
from backend.data_service.sources import adjusted
from backend.paper import db, rules
from backend.paper.rules import Position

PRICE_LIMIT = 0.105  # 一天漲跌超過 10%（加捨入誤差），代表不是單純的買賣
FACTOR_GAP = 0.01
CLOSED_FROM = time(13, 35)  # 暫緩收盤的股票最晚 13:33 才有收盤價
CORRECT_FROM = time(6)  # 凌晨同步完官方行情與還原價之後
RETRY_MINUTES = 5


def _dividends(ticker: str) -> list[dict]:
    from backend.data_service.sources.dividends import fetch_dividends

    result: dict = fetch_dividends(ticker)
    if result["partial"]:  # 少一個來源就可能漏掉股利，等下次再結算
        raise RuntimeError(f"{ticker} 股利資料不完整")
    records: list[dict] = result["records"]
    return records


def close_price(market: sqlite3.Connection, ticker: str, day: str) -> int | None:
    """到這一天為止最近一次的官方收盤價（0.01 元）；沒成交就沿用前一次。"""
    row = market.execute("SELECT close_cents FROM daily_prices_raw WHERE ticker=? AND trade_date<=? AND close_cents IS NOT NULL"
                         " ORDER BY trade_date DESC LIMIT 1", (ticker, day)).fetchone()
    return row[0] if row else None


def _pending_days(conn: sqlite3.Connection, market: sqlite3.Connection, account: sqlite3.Row, today: str) -> list[str]:
    last = conn.execute("SELECT MAX(trade_date) FROM daily_equity WHERE account_id=?", (account["id"],)).fetchone()[0]
    # 兩個市場都有官方行情才算正式成績；當天的可能還沒公布完，隔天才算
    return [row[0] for row in market.execute(
        "SELECT trade_date FROM daily_prices_raw WHERE trade_date >= ? AND trade_date > ? AND trade_date < ?"
        " GROUP BY trade_date HAVING COUNT(DISTINCT source) >= 2 ORDER BY trade_date",
        (account["started_at"][:10], last or "", today))]


def _share_change(market: sqlite3.Connection, ticker: str, day: str, cash: int, records: list[dict]) -> str | None:
    """這一天的價格變動如果不是買賣或現金股利造成的，回傳原因。"""
    if any(r["stock"] and r["ex_stock_date"] == day for r in records):
        return "配股"
    before = market.execute("SELECT trade_date, close_cents FROM daily_prices_raw WHERE ticker=? AND trade_date<? AND close_cents IS NOT NULL"
                            " ORDER BY trade_date DESC LIMIT 1", (ticker, day)).fetchone()
    now = market.execute("SELECT close_cents FROM daily_prices_raw WHERE ticker=? AND trade_date=?", (ticker, day)).fetchone()
    if before is None or now is None or now[0] is None or before[1] <= cash:
        return None
    expected = before[1] - cash
    if abs(now[0] / expected - 1) > PRICE_LIMIT:
        return f"收盤價從 {before[1] / 100:g} 變成 {now[0] / 100:g} 元，超過漲跌幅限制"
    adjusted = dict(market.execute("SELECT trade_date, close_cents FROM daily_prices_adjusted WHERE ticker=? AND trade_date IN (?,?)",
                                   (ticker, before[0], day)).fetchall())
    if len(adjusted) == 2 and all(adjusted.values()):
        factor = (adjusted[before[0]] / before[1]) / (adjusted[day] / now[0])
        # 還原價還沒更新時 factor 是 1，不能當成異常
        if abs(factor - 1) > FACTOR_GAP and abs(factor - expected / before[1]) > FACTOR_GAP:
            return "還原價的調整幅度和現金股利不符，可能是減資或分割"
    return None


def _settle_day(conn: sqlite3.Connection, market: sqlite3.Connection, account_id: int, day: str,
                dividends: Callable[[str], list[dict]]) -> None:
    at = datetime.fromisoformat(f"{day}T00:00:00+08:00")
    entitled = db.load_account(conn, account_id, at - timedelta(days=1))  # 除息日前一天還持有的才領得到
    records = {ticker: dividends(ticker) for ticker in entitled.positions if ticker not in entitled.frozen}
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        for ticker, rows in records.items():
            held: Position = entitled.positions[ticker]
            per_share = sum(r["cash"] for r in rows if r["ex_cash_date"] == day)
            if per_share:
                conn.execute("INSERT OR IGNORE INTO ledger(account_id, kind, entry_key, ticker, cash_delta, occurred_at)"
                             " VALUES (?,'dividend',?,?,?,?)",
                             (account_id, f"dividend:{ticker}:{day}", ticker, int(round(held.shares * per_share, 6)) * 100, at.isoformat()))
            cash = round(per_share * 100)
            reason = _share_change(market, ticker, day, cash, rows)
            if reason:
                before = close_price(market, ticker, (at - timedelta(days=1)).date().isoformat())
                assert before is not None
                conn.execute("INSERT OR IGNORE INTO frozen(account_id, ticker, frozen_on, price_cents, reason) VALUES (?,?,?,?,?)",
                             (account_id, ticker, day, before - cash, reason))
        state = db.load_account(conn, account_id, at)
        holdings = 0
        for ticker, held in state.positions.items():
            price = state.frozen.get(ticker) or close_price(market, ticker, day)
            if price is None:
                raise RuntimeError(f"{ticker} 沒有收盤價")
            holdings += held.shares * price
        conn.execute("INSERT INTO daily_equity(account_id, trade_date, cash_cents, holdings_cents) VALUES (?,?,?,?)",
                     (account_id, day, state.cash, holdings))


def settle(conn: sqlite3.Connection, market: sqlite3.Connection, today: str,
           dividends: Callable[[str], list[dict]] = _dividends) -> dict:
    """依日期補齊每個帳戶；一個帳戶失敗就停在那一天，下次接著做，不影響其他帳戶。"""
    days, errors = 0, {}
    for account in conn.execute("SELECT id, name, started_at FROM accounts WHERE active=1 ORDER BY id").fetchall():
        try:
            for day in _pending_days(conn, market, account, today):
                _settle_day(conn, market, account["id"], day, dividends)
                days += 1
        except Exception as error:
            errors[account["name"]] = f"{type(error).__name__}: {error}"
    return {"status": "error" if errors else "ok", "days": days, "errors": errors}


def _estimate(conn: sqlite3.Connection, market: sqlite3.Connection, account_id: int, day: str, change: float,
              dividends: Callable[[str], list[dict]]) -> None:
    """只記一筆暫定成績，不動帳本；當天除息的股利先加進現金，免得看起來像虧損。"""
    at = datetime.fromisoformat(f"{day}T00:00:00+08:00")
    entitled, state = db.load_account(conn, account_id, at - timedelta(days=1)), db.load_account(conn, account_id, at)
    cash, holdings = state.cash, 0
    for ticker, held in entitled.positions.items():
        if ticker not in entitled.frozen:
            per_share = sum(r["cash"] for r in dividends(ticker) if r["ex_cash_date"] == day)
            cash += int(round(held.shares * per_share, 6)) * 100
    for ticker, held in state.positions.items():
        price = state.frozen.get(ticker)
        if price is None:
            quote = adjusted.quote(ticker)
            if quote and quote["date"] == day and quote["bar"]:
                if not quote["book"]["is_close"]:
                    raise RuntimeError(f"{ticker} 還沒有收盤價")
                price = round(quote["bar"]["close"] * 100)
            else:
                price = close_price(market, ticker, day)  # 今天沒有成交，沿用前一次
        if price is None:
            raise RuntimeError(f"{ticker} 沒有收盤價")
        holdings += held.shares * price
    with conn:
        conn.execute("INSERT OR REPLACE INTO equity_estimates VALUES (?,?,?,?,?)", (account_id, day, cash, holdings, change))


def daily(conn: sqlite3.Connection, now: datetime, dividends: Callable[[str], list[dict]] = _dividends) -> list[str]:
    """引擎每分鐘呼叫：開盤前後校正前幾天的成績，收盤後算今天的暫定成績。已經算好就不發請求；回傳錯誤訊息。"""
    today = now.date().isoformat()
    if now.minute % RETRY_MINUTES or now.time() < CORRECT_FROM:
        return []
    with closing(market_db.connect()) as market:
        if now.time() < CLOSED_FROM:
            return [f"{name} 校正失敗：{error}" for name, error in settle(conn, market, today, dividends)["errors"].items()]
        waiting = conn.execute("SELECT id, name FROM accounts a WHERE active=1 AND NOT EXISTS (SELECT 1 FROM equity_estimates e"
                               " WHERE e.account_id=a.id AND e.trade_date=?) ORDER BY id", (today,)).fetchall()
        if now.weekday() > 4 or not waiting:
            return []
        try:
            index = adjusted.quote(rules.BENCHMARK)
        except adjusted.SourceError as error:
            return [f"還不能結算：{error}"]
        if index is None or index["date"] != today or not index["bar"]:
            return []  # 休市
        if not index["book"]["is_close"]:
            return ["還不能結算：0050 還沒有收盤價"]
        errors = []
        for account in waiting:
            try:
                _estimate(conn, market, account["id"], today, index["bar"]["close"] / index["reference"], dividends)
            except Exception as error:
                errors.append(f"{account['name']} 結算失敗：{type(error).__name__}: {error}")
        return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resolve", nargs=5, metavar=("ACCOUNT", "TICKER", "SHARES", "CASH", "NOTE"))
    args = parser.parse_args()
    if not db.DB_PATH.exists():
        print(json.dumps({"status": "ok", "days": 0, "message": "還沒有模擬帳戶"}, ensure_ascii=False))
        return 0
    with closing(db.connect()) as conn, closing(market_db.connect()) as market:
        if args.resolve:
            account, ticker, shares, cash, note = args.resolve
            db.resolve_freeze(conn, int(account), ticker, int(shares), int(cash) * 100, note, market_db.now())
            result = {"status": "ok"}
        else:
            result = settle(conn, market, market_db.now().date().isoformat())
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
