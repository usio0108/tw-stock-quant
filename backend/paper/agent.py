"""AI 帳戶的操作：開戶與關閉、盤中觀察、送出決策、取消委託。/mcp 的模擬交易工具經由中台呼叫這裡。

只能操作 agent 帳戶；規則、階段與時間都由伺服器決定，呼叫端不能指定。
"""
import sqlite3
from contextlib import closing

from backend.data import market_db
from backend.data.universe import security
from backend.data_service.sources import adjusted
from backend.paper import db, rules
from backend.paper.rules import Intent, Rejected, Security, Strategy

INDEX = "IX0001"
MAX_WATCH = 12  # 一檔要兩次 Fugle 請求（報價與漲跌停），和引擎、網站共用每分鐘 60 次

MAX_ACCOUNTS = 6  # 使用中的 AI 帳戶；引擎每分鐘最多抓 20 個報價，再多會來不及撮合


def _open(conn: sqlite3.Connection, account_id: int) -> None:
    row = conn.execute("SELECT kind, active FROM accounts WHERE id=?", (account_id,)).fetchone()
    if row is None or row["kind"] != "agent" or not row["active"]:
        raise Rejected("只能操作使用中的 AI 帳戶（kind 是 agent）")


def _held(ticker: str) -> Security:
    """持股只用來算總資產，不需要漲跌停。"""
    quote = adjusted.board_quote(ticker, False)
    if quote is None:
        raise Rejected(f"查不到 {ticker} 的報價")
    return Security("stock", quote["bid"] or quote["reference"], None, None)


def _tradable(ticker: str, today: str) -> Security:
    info = security(ticker)
    if info is None or info["sec_type"] != "股票":
        raise Rejected(f"{ticker} 不是可以買賣的普通股")
    limits = adjusted.limits(ticker)
    # 休市日與開盤前來源還沒換日時，漲跌停是上一個交易日的
    if limits["limit_date"] != today:
        raise Rejected(f"{ticker} 還沒有今天的漲跌停價；今天休市，或資料來源還沒更新，請晚點再送")
    up, down = (None if value is None else round(value * 100) for value in (limits["limit_up"], limits["limit_down"]))
    return Security("stock", _held(ticker).price, up, down)


def create(name: str, buy_logic: str, sell_logic: str, max_weight: float | None, stop_loss: float | None) -> dict:
    """開新的 AI 帳戶；策略開戶後不能改，要改就關掉再開新的。名稱不能重複，重送不會多開。"""
    now = market_db.now()
    try:
        strategy = Strategy(f"mcp-{now:%Y%m%d}", buy_logic, sell_logic, max_weight, stop_loss)
    except ValueError as error:
        raise Rejected(str(error)) from error
    with closing(db.connect()) as conn:
        if conn.execute("SELECT COUNT(*) FROM accounts WHERE kind='agent' AND active=1").fetchone()[0] >= MAX_ACCOUNTS:
            raise Rejected(f"AI 帳戶最多 {MAX_ACCOUNTS} 個，請先關閉不用的")
        try:
            account_id = db.open_account(conn, name, "agent", strategy, now)
        except sqlite3.IntegrityError as error:
            raise Rejected(f"「{name}」這個名稱用過了，請換一個") from error
        return {"account_id": account_id, "name": name, "cash": db.INITIAL_CENTS / 100}


def retire(account_id: int, name: str) -> dict:
    with closing(db.connect()) as conn:
        _open(conn, account_id)
        actual = conn.execute("SELECT name FROM accounts WHERE id=?", (account_id,)).fetchone()["name"]
        if name != actual:
            raise Rejected(f"名稱不符，{account_id} 號帳戶是「{actual}」")
        return {"account_id": account_id, "name": actual, "cancelled_orders": db.retire_account(conn, account_id)}


def submit(account_id: int, request_key: str, summary: str, intents: list[Intent], thesis_holds: bool | None) -> dict:
    """全部接受或全部拒絕；沒有委託也會留紀錄。重送同一個 request_key 回原本的結果。"""
    for intent in intents:
        if (intent.weight is None) != (intent.side == "sell") or (intent.side == "buy" and intent.shares is not None):
            raise Rejected("買進只給 weight（資金比例），賣出只給 shares（不給就是全部可賣的）")
    with closing(db.connect()) as conn:
        _open(conn, account_id)
        market: dict[str, Security] = {}
        # 重送時不必再抓報價，直接回原本的結果
        if not conn.execute("SELECT 1 FROM decisions WHERE account_id=? AND request_key=?", (account_id, request_key)).fetchone():
            now = market_db.now()
            rules.phase(now)
            market = {ticker: _tradable(ticker, now.date().isoformat()) for ticker in dict.fromkeys(i.ticker for i in intents)}
            if any(intent.side == "buy" for intent in intents):
                account = db.load_account(conn, account_id, now)
                for ticker in account.positions.keys() - market.keys():
                    frozen = account.frozen.get(ticker)
                    market[ticker] = Security("stock", frozen, None, None) if frozen else _held(ticker)
        context = {"prices": {ticker: item.price / 100 for ticker, item in market.items()}}
        # 送單時間要在看到報價之後，成交只認更晚的報價
        return db.submit_decision(conn, account_id, request_key, summary, intents, market, market_db.now(), thesis_holds, context)


def cancel(order_id: int) -> dict:
    with closing(db.connect()) as conn:
        order = conn.execute("SELECT account_id, decision_id, status FROM orders WHERE id=?", (order_id,)).fetchone()
        if order is None:
            raise Rejected(f"沒有這筆委託：{order_id}")
        _open(conn, order["account_id"])
        if order["decision_id"] is None:
            raise Rejected("停損單由引擎執行，不能取消")
        if not db.cancel_order(conn, order["account_id"], order_id):
            raise Rejected("這筆委託已經成交、取消或失效")
        return {"order_id": order_id, "status": "cancelled"}


def _average_volume(market: sqlite3.Connection, ticker: str, today: str) -> float | None:
    rows = market.execute("SELECT volume_shares FROM daily_prices_raw WHERE ticker=? AND trade_date<? ORDER BY trade_date DESC LIMIT 5",
                          (ticker, today)).fetchall()
    return sum(row[0] for row in rows) / len(rows) if rows else None


def _look(market: sqlite3.Connection, ticker: str, today: str, index_pct: float | None) -> dict:
    """一檔的盤中狀況；抓不到就只回原因，不擋其他檔。"""
    try:
        quote = adjusted.snapshot(ticker)
        limits = adjusted.limits(ticker)
    except adjusted.SourceError as error:
        return {"ticker": ticker, "error": str(error)}
    if quote is None:
        return {"ticker": ticker, "error": "查不到這檔的報價"}
    average = _average_volume(market, ticker, today)
    change, last, low, high = quote["change_pct"], quote["last"], quote["low"], quote["high"]
    return {
        "ticker": ticker, **quote, "is_today": quote["date"] == today,
        "vs_index_pct": None if change is None or index_pct is None else round(change - index_pct, 2),
        "range_position_pct": round((last - low) / (high - low) * 100) if last and high != low else None,
        "above_average": last >= quote["average"] if last and quote["average"] else None,
        "volume_vs_5day_pct": round(quote["volume"] / average * 100) if average else None,
        "limit_up": limits["limit_up"], "limit_down": limits["limit_down"],
    }


def watch(account_id: int | None, tickers: list[str]) -> dict:
    """大盤、帳戶的持股與等待中的委託，加上指定的股票。"""
    now = market_db.now()
    today = now.date().isoformat()
    mine: list[str] = []
    if account_id is not None:
        with closing(db.connect()) as conn:
            _open(conn, account_id)
            account = db.load_account(conn, account_id, now)
            mine = [*account.positions, *(order.ticker for order in account.pending)]
    wanted = list(dict.fromkeys([*mine, *tickers]))
    try:
        index = adjusted.snapshot(INDEX)
    except adjusted.SourceError:
        index = None
    index_pct = index["change_pct"] if index and index["date"] == today else None
    with closing(market_db.connect()) as market:
        stocks = [_look(market, ticker, today, index_pct) for ticker in wanted[:MAX_WATCH]]
    return {"now": now.isoformat(timespec="seconds"), "index": index, "stocks": stocks, "skipped": wanted[MAX_WATCH:]}
