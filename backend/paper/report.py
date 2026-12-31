"""管理者介面要的整包資料：各帳戶的報酬率、持股與紀錄。唯讀。"""
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta

from backend.data import market_db
from backend.data.universe import security
from backend.data_service.sources import adjusted
from backend.paper import db, rules
from backend.paper.close import close_price

Price = tuple[int, str]  # (價格, 日期或報價時間)

EVENT_LIMIT = 40
ENGINE_SILENT = timedelta(minutes=5)
WEEK = 5  # 交易日；未滿一週就不換算每週買賣幾次
RULES = {
    "initial_cents": db.INITIAL_CENTS, "max_odd_tickers": rules.MAX_ODD_TICKERS, "commission_ppm": db.DEFAULT_FEES.ppm,
    "min_fee_cents": db.DEFAULT_FEES.minimum, "tax_ppm": rules.TAX_PPM["stock"],
}


def _name(ticker: str) -> str:
    info = security(ticker)
    return info["name"] if info else ticker


def _pct(value: float) -> float:
    return round(value * 100, 2)


def _benchmark_closes(conn: sqlite3.Connection, market: sqlite3.Connection) -> dict[str, float]:
    """0050 每天的還原收盤；當天的還原價要到凌晨才同步，先用結算時記下的漲跌接上去。"""
    closes: dict[str, float] = dict(market.execute(
        "SELECT trade_date, close_cents FROM daily_prices_adjusted WHERE ticker=? ORDER BY trade_date", (rules.BENCHMARK,)).fetchall())
    for day, change in conn.execute("SELECT trade_date, MAX(market_change) FROM equity_estimates GROUP BY trade_date ORDER BY trade_date").fetchall():
        if closes and day > (last := max(closes)):
            before = market.execute("SELECT MAX(trade_date) FROM daily_prices_raw WHERE trade_date<?", (day,)).fetchone()[0]
            if before is None or before <= last:  # 中間缺一天就接不上，寧可不顯示
                closes[day] = closes[last] * change
    return closes


def _with_start(points: list[dict], closes: dict[str, float]) -> list[dict]:
    """前面補上前一個交易日的 0%，每條線才會從同一個起點出發。"""
    start = max((day for day in closes if points and day < points[0]["date"]), default=None)
    return [{"date": start, "return_pct": 0.0}, *points] if start else points


def _market_curve(closes: dict[str, float], days: list[str], started_at: str) -> list[dict]:
    """同一段期間一直持有 0050 的報酬率（還原價，含股利、不含費用）。

    從第一天的前一個收盤算起；當天收盤後才開的帳戶買不到那天的漲跌，從當天收盤算起。
    """
    if not days:
        return []
    opened = datetime.fromisoformat(started_at)
    missed = opened.date().isoformat() == days[0] and opened.time() >= rules.LAST_MATCH
    base = max((day for day in closes if day < days[0] or (missed and day == days[0])), default=None)
    if base is None:
        return []
    points = [{"date": day, "return_pct": _pct(closes[day] / closes[base] - 1)} for day in days if day in closes]
    return points if missed else _with_start(points, closes)


def _live(tickers: set[str]) -> dict[str, Price]:
    """今天有成交的即時價；抓不到或還沒有成交的不列。中台快取 30 秒，頁面每分鐘更新一次。"""
    now = market_db.now()
    if now.weekday() > 4 or now.time() < rules.OPEN:
        return {}

    def fetch(ticker: str) -> tuple[str, Price] | None:
        try:
            quote = adjusted.quote(ticker)
        except adjusted.SourceError:
            return None
        if quote is None or quote["bar"] is None or quote["date"] != now.date().isoformat():
            return None
        return ticker, (round(quote["bar"]["close"] * 100), quote["book"]["quoted_at"] or quote["date"])

    with ThreadPoolExecutor(4) as pool:
        return dict(found for found in pool.map(fetch, sorted(tickers)) if found)


def _account(conn: sqlite3.Connection, market: sqlite3.Connection, row: sqlite3.Row, live: dict[str, Price],
             benchmark: dict[str, float]) -> dict:
    account_id, now = row["id"], market_db.now()
    initial = conn.execute("SELECT cash_delta FROM ledger WHERE account_id=? AND kind='initial'", (account_id,)).fetchone()[0]
    days = conn.execute("SELECT trade_date, cash_cents, cash_cents + holdings_cents AS equity, 0 AS provisional FROM daily_equity WHERE account_id=:id"
                        " UNION ALL SELECT trade_date, cash_cents, cash_cents + holdings_cents, 1 FROM equity_estimates WHERE account_id=:id"
                        " AND trade_date > COALESCE((SELECT MAX(trade_date) FROM daily_equity WHERE account_id=:id), '')"
                        " ORDER BY trade_date", {"id": account_id}).fetchall()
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
    priced = {ticker: state.frozen.get(ticker) or (live[ticker][0] if ticker in live else close_price(market, ticker, now.date().isoformat()))
              for ticker in state.positions}
    times = [live[ticker][1] for ticker in state.positions if ticker in live and ticker not in state.frozen]
    cost = sum(held.cost for held in state.positions.values())
    # 少一檔價格就算不出來，回 None 而不是當成 0
    value = None if None in priced.values() else sum(held.shares * (priced[ticker] or 0) for ticker, held in state.positions.items())
    hold = _market_curve(benchmark, [day["trade_date"] for day in days], row["started_at"])
    previous = days[-2]["equity"] if len(days) > 1 else initial
    return {
        "id": account_id, "name": row["name"], "kind": row["kind"], "strategy_version": row["strategy_version"],
        "buy_logic": row["buy_logic"], "sell_logic": row["sell_logic"], "max_weight": row["max_weight"], "stop_loss": row["stop_loss"],
        "started_at": row["started_at"], "initial_cents": initial, "as_of": last and last["trade_date"], "provisional": bool(last and last["provisional"]), "days": len(days),
        "cash_cents": state.cash, "holdings_cents": value,
        "priced_at": min(times) if times else None,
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
        "curve": _with_start([{"date": day["trade_date"], "return_pct": _pct(day["equity"] / initial - 1)} for day in days
                              if first_buy and day["trade_date"] >= first_buy], benchmark),  # 從第一次買進開始畫
        "holdings": _holdings(state, priced, set(live), row["stop_loss"]), "events": _events(conn, account_id), "orders": _orders(conn, account_id, now.date().isoformat()),
        "activity": _activity(conn, market, account_id, [day["trade_date"] for day in days]),
        "frozen": [{"ticker": f["ticker"], "name": _name(f["ticker"]), "since": f["frozen_on"], "reason": f["reason"]} for f in conn.execute(
            "SELECT * FROM frozen WHERE account_id=? AND resolved_at IS NULL ORDER BY frozen_on", (account_id,))],
    }


def _holdings(state: rules.Account, prices: dict[str, int | None], live: set[str], stop_loss: float | None) -> list[dict]:
    """is_live 是今天的即時價；其他是最近一次官方收盤價，凍結的持股是凍結時的估價。"""
    priced = [(ticker, held, prices[ticker]) for ticker, held in state.positions.items()]
    equity = state.cash + sum(held.shares * (price or 0) for _, held, price in priced)
    result = []
    for ticker, held, price in priced:
        average = held.cost / held.shares
        result.append({
            "ticker": ticker, "name": _name(ticker), "shares": held.shares, "average_cost": round(average / 100, 2),
            "price": price and price / 100, "is_live": ticker in live and ticker not in state.frozen,
            "value": price and held.shares * price / 100, "profit": price and (held.shares * price - held.cost) / 100, "return_pct": price and _pct(price / average - 1),
            "weight_pct": price and _pct(held.shares * price / equity),
            # 現價還要再跌多少 % 才會碰到停損；負數代表已經跌破
            "stop_distance_pct": price and stop_loss and _pct(1 - average * (1 - stop_loss) / price),
            "sellable": state.sellable(ticker), "frozen": ticker in state.frozen,
        })
    return sorted(result, key=lambda item: -(item["weight_pct"] or 0))


def _activity(conn: sqlite3.Connection, market: sqlite3.Connection, account_id: int, settled: list[str]) -> dict:
    """每檔持有幾個交易日、買賣幾次。從第一次買進到全部賣出算一輪，買進隔天賣是 1 天；同一筆委託分批成交算一次。"""
    entries = conn.execute("SELECT kind, order_id, ticker, shares_delta, substr(occurred_at, 1, 10) AS day FROM ledger"
                           " WHERE account_id=? AND shares_delta != 0 ORDER BY id", (account_id,)).fetchall()
    if not entries:
        return {"stocks": [], "buys": 0, "sells": 0, "average_days": None, "per_week": None}
    sessions = {row[0] for row in market.execute("SELECT DISTINCT trade_date FROM daily_prices_raw WHERE trade_date >= ?", (entries[0]["day"],))}
    sessions |= {*settled, *(entry["day"] for entry in entries)}  # 今天的官方行情要到凌晨才有

    def held(start: str, end: str) -> int:
        return sum(start < day <= end for day in sessions)
    stocks: dict[str, dict] = {}
    for entry in entries:
        stock = stocks.setdefault(entry["ticker"], {"shares": 0, "since": None, "finished": [], "buy": set(), "sell": set()})
        if entry["kind"] in ("buy", "sell"):
            stock[entry["kind"]].add(entry["order_id"])
        stock["since"] = stock["since"] or entry["day"]
        stock["shares"] += entry["shares_delta"]
        if stock["shares"] == 0:
            stock["finished"].append(held(stock["since"], entry["day"]))
            stock["since"] = None
    finished = [days for stock in stocks.values() for days in stock["finished"]]
    buys, sells = (sum(len(stock[side]) for stock in stocks.values()) for side in ("buy", "sell"))
    rows = [{"ticker": ticker, "name": _name(ticker), "buys": len(stock["buy"]), "sells": len(stock["sell"]), "since": stock["since"],
             "held_days": held(stock["since"], max(sessions)) if stock["since"] else None, "rounds": len(stock["finished"]),
             "average_days": round(sum(stock["finished"]) / len(stock["finished"]), 1) if stock["finished"] else None}
            for ticker, stock in stocks.items()]
    return {"stocks": sorted(rows, key=lambda row: (row["since"] is None, -(row["held_days"] or 0))), "buys": buys, "sells": sells,
            "average_days": round(sum(finished) / len(finished), 1) if finished else None,
            "per_week": round((buys + sells) / len(settled) * WEEK, 1) if len(settled) >= WEEK else None}


def _orders(conn: sqlite3.Connection, account_id: int, today: str) -> list[dict]:
    """今天的委託，含還沒成交、取消與失效的。"""
    return [{"id": r["id"], "ticker": r["ticker"], "name": _name(r["ticker"]), "side": r["side"], "board": r["board"], "shares": r["shares"],
             "filled": r["filled"], "limit": r["limit_cents"] / 100, "status": r["status"], "reason": r["reason"],
             "submitted_at": r["submitted_at"]} for r in conn.execute(
        "SELECT o.*, COALESCE((SELECT SUM(ABS(l.shares_delta)) FROM ledger l WHERE l.order_id = o.id), 0) AS filled"
        " FROM orders o WHERE o.account_id=? AND substr(o.submitted_at, 1, 10)=? ORDER BY o.id", (account_id, today))]


def _events(conn: sqlite3.Connection, account_id: int) -> list[dict]:
    """決策、成交、股利與調整，新到舊；同一筆委託分幾次成交合成一列，價格是平均。"""
    events = [{"at": r["decided_at"], "kind": "decision", "phase": r["phase"], "text": r["summary"], "rejected": r["rejected"],
               "thesis_holds": None if r["thesis_holds"] is None else bool(r["thesis_holds"])} for r in conn.execute(
        "SELECT * FROM decisions WHERE account_id=? ORDER BY id DESC LIMIT ?", (account_id, EVENT_LIMIT))]
    events += [{"at": r["occurred_at"], "kind": r["kind"], "ticker": r["ticker"], "name": _name(r["ticker"]),
                "shares": r["shares"], "price": r["price"] and round(r["price"] / 100, 2),
                "cash": r["cash"] / 100, "text": r["note"] or r["reason"]} for r in conn.execute(
        "SELECT l.kind, l.ticker, l.note, o.reason, MAX(l.occurred_at) AS occurred_at, SUM(ABS(l.shares_delta)) AS shares, SUM(l.cash_delta) AS cash,"
        " SUM(ABS(l.shares_delta) * l.price_cents) * 1.0 / SUM(ABS(l.shares_delta)) AS price"
        " FROM ledger l LEFT JOIN orders o ON o.id = l.order_id WHERE l.account_id=? AND l.kind != 'initial'"
        " GROUP BY COALESCE(l.order_id, -l.id) ORDER BY MAX(l.id) DESC LIMIT ?", (account_id, EVENT_LIMIT))]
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
        now = market_db.now()
        live = _live({ticker for row in rows for ticker in db.load_account(conn, row["id"], now).positions})
        benchmark = _benchmark_closes(conn, market)
        return {"rules": RULES, "accounts": [_account(conn, market, row, live, benchmark) for row in rows],
                "engine_alert": _engine_alert(conn) if rows else None}
