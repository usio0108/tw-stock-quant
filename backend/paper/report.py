"""管理者介面要的整包資料：各帳戶的報酬率、持股與紀錄。唯讀。"""
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta

from backend.data import market_db
from backend.data.universe import security
from backend.paper import db, rules
from backend.paper.close import close_price

EVENT_LIMIT = 40
ENGINE_SILENT = timedelta(minutes=5)
RULES = {
    "initial_cents": db.INITIAL_CENTS, "max_odd_tickers": rules.MAX_ODD_TICKERS, "commission_ppm": db.DEFAULT_FEES.ppm,
    "min_fee_cents": db.DEFAULT_FEES.minimum, "tax_ppm": rules.TAX_PPM["stock"],
}


def _name(ticker: str) -> str:
    info = security(ticker)
    return info["name"] if info else ticker


def _pct(value: float) -> float:
    return round(value * 100, 2)


def _market_curve(market: sqlite3.Connection, days: list[str]) -> list[dict]:
    """同一段期間一直持有 0050 的報酬率（還原價，含股利、不含費用）；從第一天的前一個收盤算起。"""
    if not days:
        return []
    base = market.execute("SELECT close_cents FROM daily_prices_adjusted WHERE ticker=? AND trade_date<? ORDER BY trade_date DESC LIMIT 1",
                          (rules.BENCHMARK, days[0])).fetchone()
    closes = dict(market.execute("SELECT trade_date, close_cents FROM daily_prices_adjusted WHERE ticker=? AND trade_date BETWEEN ? AND ?",
                                 (rules.BENCHMARK, days[0], days[-1])).fetchall())
    return [{"date": day, "return_pct": _pct(closes[day] / base[0] - 1)} for day in days if day in closes] if base else []


def _account(conn: sqlite3.Connection, market: sqlite3.Connection, row: sqlite3.Row) -> dict:
    account_id, now = row["id"], market_db.now()
    initial = conn.execute("SELECT cash_delta FROM ledger WHERE account_id=? AND kind='initial'", (account_id,)).fetchone()[0]
    days = conn.execute("SELECT trade_date, cash_cents, cash_cents + holdings_cents AS equity FROM daily_equity"
                        " WHERE account_id=? ORDER BY trade_date", (account_id,)).fetchall()
    peak, drawdown = initial, 0.0
    for day in days:
        peak = max(peak, day["equity"])
        drawdown = min(drawdown, day["equity"] / peak - 1)
    totals = conn.execute("SELECT COALESCE(SUM(fee_cents + tax_cents), 0), COUNT(DISTINCT order_id) FROM ledger"
                          " WHERE account_id=?", (account_id,)).fetchone()
    first_buy = conn.execute("SELECT MIN(substr(occurred_at, 1, 10)) FROM ledger WHERE account_id=? AND kind='buy'",
                             (account_id,)).fetchone()[0]
    last = days[-1] if days else None
    state = db.load_account(conn, account_id, now)
    priced = {ticker: state.frozen.get(ticker) or close_price(market, ticker, now.date().isoformat()) for ticker in state.positions}
    cost = sum(held.cost for held in state.positions.values())
    # 少一檔收盤價就算不出來，回 None 而不是當成 0
    value = None if None in priced.values() else sum(held.shares * (priced[ticker] or 0) for ticker, held in state.positions.items())
    hold = _market_curve(market, [day["trade_date"] for day in days])
    previous = days[-2]["equity"] if len(days) > 1 else initial
    return {
        "id": account_id, "name": row["name"], "kind": row["kind"], "strategy_version": row["strategy_version"],
        "buy_logic": row["buy_logic"], "sell_logic": row["sell_logic"], "max_weight": row["max_weight"], "stop_loss": row["stop_loss"],
        "started_at": row["started_at"], "initial_cents": initial, "as_of": last and last["trade_date"], "days": len(days),
        "cash_cents": state.cash, "holdings_cents": value,
        "unrealized_cents": None if value is None else value - cost,
        "unrealized_pct": None if value is None else _pct(value / cost - 1) if cost > 0 else 0.0,
        "equity_cents": last and last["equity"],
        "return_pct": last and _pct(last["equity"] / initial - 1),
        "day_change_pct": last and _pct(last["equity"] / previous - 1),
        "max_drawdown_pct": last and _pct(drawdown),
        "cash_pct": last and _pct(last["cash_cents"] / last["equity"]),
        "market_pct": hold[-1]["return_pct"] if hold and hold[-1]["date"] == days[-1]["trade_date"] else None,
        "market_curve": hold,
        "cost_pct": _pct(totals[0] / initial), "trades": totals[1],
        "curve": [{"date": day["trade_date"], "return_pct": _pct(day["equity"] / initial - 1)} for day in days
                  if first_buy and day["trade_date"] >= first_buy],  # 從第一次買進開始畫
        "holdings": _holdings(state, priced, row["stop_loss"]), "events": _events(conn, account_id), "orders": _orders(conn, account_id, now.date().isoformat()),
        "frozen": [{"ticker": f["ticker"], "name": _name(f["ticker"]), "since": f["frozen_on"], "reason": f["reason"]} for f in conn.execute(
            "SELECT * FROM frozen WHERE account_id=? AND resolved_at IS NULL ORDER BY frozen_on", (account_id,))],
    }


def _holdings(state: rules.Account, prices: dict[str, int | None], stop_loss: float | None) -> list[dict]:
    """持股用最近一次官方收盤價；不是盤中價。"""
    priced = [(ticker, held, prices[ticker]) for ticker, held in state.positions.items()]
    equity = state.cash + sum(held.shares * (price or 0) for _, held, price in priced)
    result = []
    for ticker, held, price in priced:
        average = held.cost / held.shares
        result.append({
            "ticker": ticker, "name": _name(ticker), "shares": held.shares, "average_cost": round(average / 100, 2),
            "price": price and price / 100, "return_pct": price and _pct(price / average - 1),
            "weight_pct": price and _pct(held.shares * price / equity),
            # 現價還要再跌多少 % 才會碰到停損；負數代表已經跌破
            "stop_distance_pct": price and stop_loss and _pct(1 - average * (1 - stop_loss) / price),
            "sellable": state.sellable(ticker), "frozen": ticker in state.frozen,
        })
    return sorted(result, key=lambda item: -(item["weight_pct"] or 0))


def _orders(conn: sqlite3.Connection, account_id: int, today: str) -> list[dict]:
    """今天的委託，含還沒成交、取消與失效的。"""
    return [{"id": r["id"], "ticker": r["ticker"], "name": _name(r["ticker"]), "side": r["side"], "board": r["board"], "shares": r["shares"],
             "filled": r["filled"], "limit": r["limit_cents"] / 100, "status": r["status"], "reason": r["reason"],
             "submitted_at": r["submitted_at"]} for r in conn.execute(
        "SELECT o.*, COALESCE((SELECT SUM(ABS(l.shares_delta)) FROM ledger l WHERE l.order_id = o.id), 0) AS filled"
        " FROM orders o WHERE o.account_id=? AND substr(o.submitted_at, 1, 10)=? ORDER BY o.id", (account_id, today))]


def _events(conn: sqlite3.Connection, account_id: int) -> list[dict]:
    """決策、成交、股利與調整，新到舊。"""
    events = [{"at": r["decided_at"], "kind": "decision", "phase": r["phase"], "text": r["summary"], "rejected": r["rejected"],
               "thesis_holds": None if r["thesis_holds"] is None else bool(r["thesis_holds"])} for r in conn.execute(
        "SELECT * FROM decisions WHERE account_id=? ORDER BY id DESC LIMIT ?", (account_id, EVENT_LIMIT))]
    events += [{"at": r["occurred_at"], "kind": r["kind"], "ticker": r["ticker"], "name": _name(r["ticker"]),
                "shares": abs(r["shares_delta"]), "price": r["price_cents"] and r["price_cents"] / 100,
                "cash": r["cash_delta"] / 100, "text": r["note"] or r["reason"]} for r in conn.execute(
        "SELECT l.*, o.reason FROM ledger l LEFT JOIN orders o ON o.id = l.order_id"
        " WHERE l.account_id=? AND l.kind != 'initial' ORDER BY l.id DESC LIMIT ?", (account_id, EVENT_LIMIT))]
    return sorted(events, key=lambda event: event["at"], reverse=True)[:EVENT_LIMIT]


def _engine_alert(conn: sqlite3.Connection) -> str | None:
    """交易時間引擎停了或抓不到報價時的警告；假日也可能是平日，所以只看引擎有沒有在跑。"""
    now = market_db.now()
    if now.weekday() > 4 or not rules.OPEN <= now.time() < rules.LAST_MATCH:
        return None
    status = conn.execute("SELECT beat_at, error FROM engine_status").fetchone()
    if status is None or now - datetime.fromisoformat(status["beat_at"]) > ENGINE_SILENT:
        return "交易引擎沒有在執行，委託不會成交，停損也不會觸發"
    return f"交易引擎有錯誤：{status['error']}" if status["error"] else None


def build() -> dict:
    if not db.DB_PATH.exists():
        return {"rules": RULES, "accounts": [], "engine_alert": None}
    with closing(db.connect()) as conn, closing(market_db.connect()) as market:
        rows = conn.execute("SELECT * FROM accounts WHERE active=1 ORDER BY id").fetchall()
        return {"rules": RULES, "accounts": [_account(conn, market, row) for row in rows],
                "engine_alert": _engine_alert(conn) if rows else None}
