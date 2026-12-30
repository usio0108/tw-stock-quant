"""不需要 agent 的帳戶怎麼下單。rule 帳戶等投資策略定下來再加。"""
import sqlite3
from datetime import datetime, time

from backend.paper import db, rules
from backend.paper.rules import Account, Intent, Quote, Security, Strategy

BENCHMARK = Strategy("hold-0050-v1", "開戶後第一個交易日把現金全部買進 0050；之後收到股利再買進。", "不賣出，一直持有。")
BENCHMARK_FROM = time(9, 5)  # 避開開盤前幾分鐘的跳動
SLACK = 1.005  # 限價比賣價高一點，下一分鐘小漲仍買得到；成交價還是當時的賣價


def benchmark(conn: sqlite3.Connection, account_id: int, account: Account, quotes: tuple[Quote, Quote], now: datetime) -> dict | None:
    """每天最多下單一次；沒買完的隔天再買。"""
    ticker = rules.BENCHMARK
    asks = [quote.ask for quote in quotes]
    if now.time() < BENCHMARK_FROM or account.pending or ticker in account.frozen or None in asks:
        return None
    ask = max(price for price in asks if price is not None)
    step = rules.tick(ask, "etf")
    limit = int(ask * SLACK) // step * step + step
    key = f"benchmark:{now.date().isoformat()}"
    if (not rules.buy_shares(account.cash, limit, account.fees, fill_up=True)
            or conn.execute("SELECT 1 FROM decisions WHERE account_id=? AND request_key=?", (account_id, key)).fetchone()):
        return None
    held = account.positions.get(ticker)
    weight = account.cash / (account.cash + (held.shares * ask if held else 0))
    return db.submit_decision(conn, account_id, key, "把可用現金買進 0050", [Intent(ticker, "buy", limit, "買滿 0050", weight=weight)],
                              {ticker: Security("etf", ask, None, None)}, now)
