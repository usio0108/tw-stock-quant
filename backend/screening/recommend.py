"""每日推薦：今天可以買哪些、哪些該賣 → data/market.db 的 recommendations，一天一列。

python -m backend.screening.recommend    只讀已存的掃描結果與還原日 K，不連外；印一行 JSON 摘要
買進＝技術面與基本面都合格；賣出＝以前推薦買進、還沒推薦賣出，而收盤跌破 20 日均線。
推薦和任何帳戶無關，不看現金與持股；帳戶自己決定要不要照做、買多少。
"""
import json
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timedelta

from backend.data import market_db
from backend.data.universe import stock_universe
from backend.data_service.sources.adjusted import EXPIRED
from backend.paper.rules import tick
from backend.screening import chip, fundamental_scan, scan

EMPTY = {"as_of": None, "computed_at": None, "buys": [], "sells": []}
MAX_DATA_AGE = timedelta(days=12)  # 連假最長約 12 天；更舊的名單或收盤價代表同步壞了
SLACK = 1.02  # 買進最高追到比收盤（或當天參考價）高多少


def buy_limit(price: int) -> int:
    """最高買進價（0.01 元），向下對齊股票的跳動單位。"""
    raised = int(price * SLACK)
    return raised - raised % tick(raised, "stock")


def recent_closes(conn: sqlite3.Connection, ticker: str, today: str, days: int) -> list[int]:
    """今天以前最近幾天的還原收盤，新到舊；天數不足、太舊或還原價待更新時回空清單。"""
    if conn.execute("SELECT 1 FROM adjusted_history WHERE ticker=? AND fetched_at=?", (ticker, EXPIRED)).fetchone():
        return []
    rows = conn.execute("SELECT trade_date, close_cents FROM daily_prices_adjusted WHERE ticker=? AND trade_date<?"
                        " ORDER BY trade_date DESC LIMIT ?", (ticker, today, days)).fetchall()
    if len(rows) < days or datetime.fromisoformat(today) - datetime.fromisoformat(rows[0][0]) > MAX_DATA_AGE:
        return []
    return [row[1] for row in rows]


def below_sma20(conn: sqlite3.Connection, ticker: str, today: str) -> tuple[float, float] | None:
    """最近一次收盤跌破 20 日均線時回 (收盤, 均線)；資料不足時不判斷。"""
    closes = recent_closes(conn, ticker, today, 20)
    average = sum(closes) / 20
    return (closes[0] / 100, average / 100) if closes and closes[0] < average else None


def _buys() -> list[dict]:
    """兩面都合格的股票；技術分數高的在前，同分時成交值大的在前。"""
    funds = {stock["ticker"]: stock for stock in fundamental_scan.latest()["passed"]}
    signals = chip.latest()
    both = [stock for stock in scan.latest()["passed"] if stock["ticker"] in funds]
    both.sort(key=lambda stock: (-stock["score"], -stock["turnover"], stock["ticker"]))
    return [{**{key: stock[key] for key in ("ticker", "name", "industry", "score", "close", "turnover", "volume_ratio", "rsi")},
             "max_price": buy_limit(round(stock["close"] * 100)) / 100,
             **{key: funds[stock["ticker"]][key] for key in ("roe", "revenue_yoy", "f_score")},
             "chip": signals["stocks"].get(stock["ticker"], []) if signals["as_of"] else None} for stock in both]


def _open(conn: sqlite3.Connection, before: str) -> dict[str, str]:
    """推薦過買進、還沒推薦賣出的股票 → 這一輪第一次推薦的日期。"""
    active: dict[str, str] = {}
    for day, buys, sells in conn.execute("SELECT as_of, buys, sells FROM recommendations WHERE as_of < ? ORDER BY as_of", (before,)):
        for stock in json.loads(buys):
            active.setdefault(stock["ticker"], day)
        for stock in json.loads(sells):
            active.pop(stock["ticker"], None)
    return active


def update() -> dict:
    """依最近一次掃描重算那一天的推薦；同一天重跑只會覆蓋那一列。"""
    now = market_db.now()
    as_of = scan.latest()["as_of"]
    if as_of is None or fundamental_scan.latest()["scanned_at"] is None:
        return {"status": "error", "error": "技術面或基本面還沒掃描過"}
    buys = _buys()
    bought = {stock["ticker"] for stock in buys}
    names = {stock["ticker"]: stock["name"] for stock in stock_universe()}
    sells = []
    with closing(market_db.connect()) as conn:
        for ticker, since in _open(conn, as_of).items():
            if ticker not in bought and (broken := below_sma20(conn, ticker, now.date().isoformat())):
                sells.append({"ticker": ticker, "name": names.get(ticker, ticker), "close": broken[0],
                              "sma20": round(broken[1], 2), "recommended_on": since})
        with conn:
            conn.execute("INSERT OR REPLACE INTO recommendations VALUES (?,?,?,?)",
                         (as_of, json.dumps(buys, ensure_ascii=False), json.dumps(sells, ensure_ascii=False), now.isoformat()))
    return {"status": "ok", "as_of": as_of, "buys": len(buys), "sells": len(sells)}


def load(conn: sqlite3.Connection) -> dict:
    """最近一天的推薦；沒算過時 as_of 是 None。"""
    row = conn.execute("SELECT as_of, buys, sells, computed_at FROM recommendations ORDER BY as_of DESC LIMIT 1").fetchone()
    return {"as_of": row[0], "computed_at": row[3], "buys": json.loads(row[1]), "sells": json.loads(row[2])} if row else EMPTY


def latest() -> dict:
    if not market_db.DB_PATH.exists():
        return EMPTY
    with closing(market_db.connect()) as conn:
        return load(conn)


def main() -> int:
    summary = update()
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if summary["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
