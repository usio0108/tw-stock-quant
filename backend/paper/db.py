"""模擬交易帳本（data/paper.db）。永久資料，刪掉無法重建。

ledger 只新增、不修改；現金、持股與委託的已成交股數都由它算出，不另外存。
"""
import json
import sqlite3
from collections.abc import Iterable
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from backend.paper import rules
from backend.paper.rules import (
    Account,
    Fees,
    Fill,
    Intent,
    Order,
    Position,
    Quote,
    Rejected,
    Security,
    Strategy,
)

DB_PATH = Path(__file__).resolve().parents[2] / "data" / "paper.db"
DEFAULT_FEES = Fees()
INITIAL_CENTS = 1_000_000 * 100

_SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts(
    id               INTEGER PRIMARY KEY,
    name             TEXT NOT NULL UNIQUE,
    kind             TEXT NOT NULL CHECK(kind IN ('agent','rule','benchmark')),  -- benchmark 只能買 0050
    strategy_version TEXT NOT NULL,  -- 模型、提示詞或規則的版本；改了就開新帳戶
    buy_logic        TEXT NOT NULL,  -- 給人看的買進邏輯
    sell_logic       TEXT NOT NULL,
    max_weight       REAL,           -- 單股上限；NULL＝不設上限
    stop_loss        REAL,           -- 停損幅度；NULL＝由策略自己決定
    fee_ppm          INTEGER NOT NULL,
    min_fee_cents    INTEGER NOT NULL,
    started_at       TEXT NOT NULL,
    active           INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0, 1))
);
-- agent 可以有多個，各用不同策略；其他類型同時只能有一個
DROP INDEX IF EXISTS accounts_one_active;
CREATE UNIQUE INDEX IF NOT EXISTS accounts_one_active_kind ON accounts(kind) WHERE active = 1 AND kind != 'agent';
CREATE TABLE IF NOT EXISTS decisions(
    id           INTEGER PRIMARY KEY,
    account_id   INTEGER NOT NULL REFERENCES accounts(id),
    request_key  TEXT NOT NULL,      -- 呼叫端產生；重送同一個不會重複下單
    request      TEXT NOT NULL,
    phase        TEXT NOT NULL CHECK(phase IN ('preopen','intraday')),
    summary      TEXT NOT NULL,
    thesis_holds INTEGER CHECK(thesis_holds IN (0, 1)),  -- 盤中：早上的理由是否還成立
    context      TEXT NOT NULL,      -- 當時看到的資料（JSON）
    decided_at   TEXT NOT NULL,
    rejected     TEXT,               -- 整筆被拒的原因；NULL＝接受
    UNIQUE(account_id, request_key)
);
CREATE TABLE IF NOT EXISTS orders(
    id           INTEGER PRIMARY KEY,
    account_id   INTEGER NOT NULL REFERENCES accounts(id),
    decision_id  INTEGER REFERENCES decisions(id),  -- NULL＝引擎停損
    ticker       TEXT NOT NULL,
    side         TEXT NOT NULL CHECK(side IN ('buy','sell')),
    board        TEXT NOT NULL CHECK(board IN ('lot','odd')),
    shares       INTEGER NOT NULL CHECK(shares > 0),
    limit_cents  INTEGER NOT NULL CHECK(limit_cents > 0),
    tax_ppm      INTEGER NOT NULL,
    reason       TEXT NOT NULL,
    submitted_at TEXT NOT NULL,
    status       TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','filled','cancelled','expired'))
);
CREATE INDEX IF NOT EXISTS orders_pending ON orders(account_id) WHERE status = 'pending';
CREATE TABLE IF NOT EXISTS ledger(
    id           INTEGER PRIMARY KEY,
    account_id   INTEGER NOT NULL REFERENCES accounts(id),
    kind         TEXT NOT NULL CHECK(kind IN ('initial','buy','sell','dividend','adjustment')),
    entry_key    TEXT NOT NULL,      -- 同一件事只能入帳一次
    order_id     INTEGER REFERENCES orders(id),
    ticker       TEXT,
    shares_delta INTEGER NOT NULL DEFAULT 0,
    price_cents  INTEGER,
    fee_cents    INTEGER NOT NULL DEFAULT 0,
    tax_cents    INTEGER NOT NULL DEFAULT 0,
    cash_delta   INTEGER NOT NULL,   -- 已扣費用與稅（0.01 元）
    quote        TEXT,               -- 成交當時的報價（JSON）
    note         TEXT,               -- 人工調整的原因
    occurred_at  TEXT NOT NULL,
    UNIQUE(account_id, entry_key)
);
CREATE TABLE IF NOT EXISTS daily_equity(
    account_id     INTEGER NOT NULL REFERENCES accounts(id),
    trade_date     TEXT NOT NULL,
    cash_cents     INTEGER NOT NULL,
    holdings_cents INTEGER NOT NULL,  -- 官方收盤價；凍結的持股用凍結時的估價
    PRIMARY KEY(account_id, trade_date)
);
-- 收盤後先算的暫定成績；daily_equity 有同一天的正式成績後就不再使用
CREATE TABLE IF NOT EXISTS equity_estimates(
    account_id     INTEGER NOT NULL REFERENCES accounts(id),
    trade_date     TEXT NOT NULL,
    cash_cents     INTEGER NOT NULL,
    holdings_cents INTEGER NOT NULL,  -- 報價來源的收盤價
    market_change  REAL NOT NULL,     -- 0050 當天收盤 ÷ 參考價；參考價已扣掉股利
    PRIMARY KEY(account_id, trade_date)
);
-- 配股、減資、分割，或價格變動無法用股利解釋的持股；人工確認後才恢復買賣
CREATE TABLE IF NOT EXISTS frozen(
    account_id  INTEGER NOT NULL REFERENCES accounts(id),
    ticker      TEXT NOT NULL,
    frozen_on   TEXT NOT NULL,
    price_cents INTEGER NOT NULL,
    reason      TEXT NOT NULL,
    resolved_at TEXT,
    PRIMARY KEY(account_id, ticker, frozen_on)
);
-- 盤中引擎最近一次執行；管理頁用來判斷引擎有沒有在跑
CREATE TABLE IF NOT EXISTS engine_status(
    id      INTEGER PRIMARY KEY CHECK(id = 1),
    beat_at TEXT NOT NULL,
    error   TEXT
);
-- 已經叫醒過外部 AI 的時段（2027-01-04-0840），重啟後不重複叫
CREATE TABLE IF NOT EXISTS wakeups(
    slot     TEXT PRIMARY KEY,
    fired_at TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS ledger_no_update BEFORE UPDATE ON ledger
    BEGIN SELECT RAISE(ABORT, 'ledger 只能新增'); END;
CREATE TRIGGER IF NOT EXISTS ledger_no_delete BEFORE DELETE ON ledger
    BEGIN SELECT RAISE(ABORT, 'ledger 只能新增'); END;
"""


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.executescript(_SCHEMA)
    return conn


def open_account(conn: sqlite3.Connection, name: str, kind: str, strategy: Strategy, now: datetime,
                 initial_cents: int = INITIAL_CENTS, fees: Fees = DEFAULT_FEES) -> int:
    if initial_cents <= 0:
        raise ValueError("起始資金必須大於 0")
    with conn:
        account_id = conn.execute(
            "INSERT INTO accounts(name, kind, strategy_version, buy_logic, sell_logic, max_weight, stop_loss, fee_ppm, min_fee_cents,"
            " started_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (name, kind, strategy.version, strategy.buy_logic, strategy.sell_logic, strategy.max_weight, strategy.stop_loss, fees.ppm, fees.minimum, now.isoformat())).lastrowid
        assert account_id is not None
        conn.execute("INSERT INTO ledger(account_id, kind, entry_key, cash_delta, occurred_at) VALUES (?,'initial','initial',?,?)",
                     (account_id, initial_cents, now.isoformat()))
    return account_id


def retire_account(conn: sqlite3.Connection, account_id: int) -> int:
    """停用帳戶並取消掛單，回傳取消幾筆；決策、成交與淨值都保留。"""
    with conn:
        conn.execute("UPDATE accounts SET active=0 WHERE id=?", (account_id,))
        return conn.execute("UPDATE orders SET status='cancelled' WHERE account_id=? AND status='pending'", (account_id,)).rowcount


_ORDERS = """
SELECT o.*, COALESCE(SUM(ABS(l.shares_delta)), 0) AS filled,
       COALESCE(SUM(ABS(l.shares_delta) * l.price_cents), 0) AS filled_amount,
       COALESCE(SUM(l.fee_cents), 0) AS charged
FROM orders o LEFT JOIN ledger l ON l.order_id = o.id
"""


def _order(row: sqlite3.Row) -> Order:
    return Order(row["ticker"], row["side"], row["board"], row["shares"], row["limit_cents"], row["tax_ppm"],
                 datetime.fromisoformat(row["submitted_at"]), row["filled"], row["filled_amount"], row["charged"])


def load_account(conn: sqlite3.Connection, account_id: int, now: datetime) -> Account:
    """從 ledger 重算到 now 當天為止的現金與持股；給過去的日期就是當天收盤後的狀態。"""
    row = conn.execute("SELECT * FROM accounts WHERE id=?", (account_id,)).fetchone()
    if row is None:
        raise ValueError(f"沒有這個帳戶：{account_id}")
    account = Account(row["kind"], Fees(row["fee_ppm"], row["min_fee_cents"]), cash=0, max_weight=row["max_weight"])
    today = now.date().isoformat()
    for entry in conn.execute("SELECT * FROM ledger WHERE account_id=? AND substr(occurred_at, 1, 10) <= ? ORDER BY occurred_at, id", (account_id, today)):
        account.cash += entry["cash_delta"]
        if entry["kind"] == "dividend" and entry["ticker"] in account.positions:
            account.positions[entry["ticker"]].cost -= entry["cash_delta"]  # 除息後股價跟著降，成本也要降，才不會誤觸停損
        delta = entry["shares_delta"]
        if not delta:
            continue
        held = account.positions.setdefault(entry["ticker"], Position())
        if entry["kind"] == "buy":
            held.cost -= entry["cash_delta"]
            if entry["occurred_at"][:10] == today:
                held.bought_today += delta
        elif entry["kind"] == "sell":
            held.cost -= held.cost * -delta // held.shares
        held.shares += delta
        if not held.shares:
            del account.positions[entry["ticker"]]
    account.pending = [_order(r) for r in conn.execute(
        _ORDERS + "WHERE o.account_id=? AND o.status='pending' GROUP BY o.id ORDER BY o.id", (account_id,))]
    account.frozen = {r["ticker"]: r["price_cents"] for r in conn.execute(
        "SELECT ticker, price_cents FROM frozen WHERE account_id=? AND resolved_at IS NULL AND frozen_on <= ?", (account_id, today))}
    return account


def submit_decision(conn: sqlite3.Connection, account_id: int, request_key: str, summary: str, intents: Iterable[Intent],
                    market: dict[str, Security], now: datetime, thesis_holds: bool | None = None,
                    context: dict | None = None) -> dict:
    """記下決策並建立委託，全部接受或全部拒絕；沒有委託也會留紀錄。重送同一個 request_key 回原本的結果。"""
    intents = list(intents)
    request = json.dumps({"summary": summary, "thesis_holds": thesis_holds, "intents": [asdict(i) for i in intents]},
                         ensure_ascii=False, sort_keys=True)
    phase = rules.phase(now)
    with conn:
        conn.execute("BEGIN IMMEDIATE")  # 先鎖再讀，兩個請求才不會同時用掉同一筆現金
        previous = conn.execute("SELECT id, request FROM decisions WHERE account_id=? AND request_key=?",
                                (account_id, request_key)).fetchone()
        if previous:
            if previous["request"] != request:
                raise Rejected("這個 request_key 已經用在另一個決策")
            return _outcome(conn, previous["id"])
        account = load_account(conn, account_id, now)
        orders: list[tuple[Order, str]] = []
        rejected = None
        try:
            _check_decision(conn, account_id, account, phase, summary, thesis_holds)
            for intent in intents:
                planned = rules.plan(intent, account, market, now)
                account.pending += planned  # 同一次決策的後面幾筆要看得到前面已保留的錢
                orders += [(order, intent.reason) for order in planned]
        except Rejected as error:
            orders, rejected = [], str(error)
        decision_id = conn.execute(
            "INSERT INTO decisions(account_id, request_key, request, phase, summary, thesis_holds, context, decided_at, rejected)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (account_id, request_key, request, phase, summary, thesis_holds,
             json.dumps(context or {}, ensure_ascii=False), now.isoformat(), rejected)).lastrowid
        assert decision_id is not None
        conn.executemany(
            "INSERT INTO orders(account_id, decision_id, ticker, side, board, shares, limit_cents, tax_ppm, reason, submitted_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            [(account_id, decision_id, o.ticker, o.side, o.board, o.shares, o.limit, o.tax_ppm, reason, now.isoformat())
             for o, reason in orders])
        return _outcome(conn, decision_id)


def _check_decision(conn: sqlite3.Connection, account_id: int, account: Account, phase: str, summary: str,
                    thesis_holds: bool | None) -> None:
    if not conn.execute("SELECT active FROM accounts WHERE id=?", (account_id,)).fetchone()["active"]:
        raise Rejected("帳戶已停用")
    if not summary.strip():
        raise Rejected("決策要寫理由")
    if account.kind == "agent" and phase == "intraday" and thesis_holds is None:
        raise Rejected("盤中決策要回答早上的理由是否還成立")


def _outcome(conn: sqlite3.Connection, decision_id: int) -> dict:
    rejected = conn.execute("SELECT rejected FROM decisions WHERE id=?", (decision_id,)).fetchone()["rejected"]
    ids = [r["id"] for r in conn.execute("SELECT id FROM orders WHERE decision_id=? ORDER BY id", (decision_id,))]
    return {"decision_id": decision_id, "rejected": rejected, "order_ids": ids}


def fill_order(conn: sqlite3.Connection, order_id: int, quote: Quote) -> Fill | None:
    """用一次報價撮合一張委託並入帳；同一個報價時間只會成交一次。"""
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(_ORDERS + "WHERE o.id=? AND o.status='pending' GROUP BY o.id", (order_id,)).fetchone()
        if row is None or conn.execute("SELECT 1 FROM frozen WHERE account_id=? AND ticker=? AND resolved_at IS NULL",
                                       (row["account_id"], row["ticker"])).fetchone():
            return None
        quoted_at = quote.quoted_at.isoformat()
        entry_key = f"fill:{order_id}:{quoted_at}"
        if conn.execute("SELECT 1 FROM ledger WHERE account_id=? AND entry_key=?", (row["account_id"], entry_key)).fetchone():
            return None
        fees = conn.execute("SELECT fee_ppm, min_fee_cents FROM accounts WHERE id=?", (row["account_id"],)).fetchone()
        price = quote.ask if row["side"] == "buy" else quote.bid
        earlier = [(r["shares"], r["volume"] or 0) for r in conn.execute(
            "SELECT ABS(l.shares_delta) AS shares, json_extract(l.quote, '$.volume') AS volume FROM ledger l JOIN orders o ON o.id = l.order_id"
            " WHERE l.account_id=? AND l.ticker=? AND o.side=? AND o.board=? AND l.price_cents=? AND substr(l.occurred_at, 1, 10)=? ORDER BY l.id",
            (row["account_id"], row["ticker"], row["side"], row["board"], price, quoted_at[:10]))]
        fill = rules.match(_order(row), quote, Fees(*fees), rules.still_taken(earlier, quote.volume))
        if fill is None:
            return None
        sign = 1 if row["side"] == "buy" else -1
        conn.execute(
            "INSERT INTO ledger(account_id, kind, entry_key, order_id, ticker, shares_delta, price_cents, fee_cents, tax_cents,"
            " cash_delta, quote, occurred_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (row["account_id"], row["side"], entry_key, order_id, row["ticker"], sign * fill.shares, fill.price, fill.fee,
             fill.tax, -sign * fill.amount - fill.fee - fill.tax,
             json.dumps({**asdict(quote), "quoted_at": quoted_at}), quoted_at))
        if fill.shares == row["shares"] - row["filled"]:
            conn.execute("UPDATE orders SET status='filled' WHERE id=?", (order_id,))
        return fill


def cancel_order(conn: sqlite3.Connection, account_id: int, order_id: int) -> bool:
    """取消還沒成交的部分；已成交的保留。不是等待中的委託回 False。"""
    with conn:
        return conn.execute("UPDATE orders SET status='cancelled' WHERE id=? AND account_id=? AND status='pending'",
                            (order_id, account_id)).rowcount == 1


def resolve_freeze(conn: sqlite3.Connection, account_id: int, ticker: str, shares_delta: int, cash_delta: int, note: str,
                   now: datetime) -> None:
    """人工確認股本變動：補上股數與現金的差額，恢復買賣。"""
    if not note.strip():
        raise ValueError("要寫調整原因")
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        held = load_account(conn, account_id, now).positions.get(ticker)
        if held is None or held.shares + shares_delta < 0:
            raise ValueError("調整後股數不可為負")
        resolved = conn.execute("UPDATE frozen SET resolved_at=? WHERE account_id=? AND ticker=? AND resolved_at IS NULL",
                                (now.isoformat(), account_id, ticker)).rowcount
        if not resolved:
            raise ValueError(f"{ticker} 沒有待確認的凍結")
        conn.execute("INSERT INTO ledger(account_id, kind, entry_key, ticker, shares_delta, cash_delta, note, occurred_at)"
                     " VALUES (?,'adjustment',?,?,?,?,?,?)",
                     (account_id, f"adjustment:{ticker}:{now.isoformat()}", ticker, shares_delta, cash_delta, note, now.isoformat()))


def expire_orders(conn: sqlite3.Connection, before: datetime) -> int:
    """限價單當日有效；把這個時間之前送出、還沒成交完的委託設為失效。"""
    with conn:
        return conn.execute("UPDATE orders SET status='expired' WHERE status='pending' AND submitted_at < ?",
                            (before.isoformat(),)).rowcount


def place_stop(conn: sqlite3.Connection, account_id: int, ticker: str, limit: int, reason: str, now: datetime) -> list[int]:
    """引擎停損：取消這檔其他等待中的委託，賣出全部可賣的股數。已經有停損單就不重複下。"""
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT 1 FROM orders WHERE account_id=? AND ticker=? AND status='pending' AND decision_id IS NULL",
                        (account_id, ticker)).fetchone():
            return []
        conn.execute("UPDATE orders SET status='cancelled' WHERE account_id=? AND ticker=? AND status='pending'", (account_id, ticker))
        account = load_account(conn, account_id, now)
        if ticker in account.frozen:
            return []
        tax = rules.TAX_PPM["etf" if ticker == rules.BENCHMARK else "stock"]
        return [conn.execute(
            "INSERT INTO orders(account_id, ticker, side, board, shares, limit_cents, tax_ppm, reason, submitted_at)"
            " VALUES (?,?,'sell',?,?,?,?,?,?)", (account_id, ticker, board, shares, limit, tax, reason, now.isoformat())).lastrowid or 0
            for board, shares in rules.split(max(account.sellable(ticker), 0))]


def freeze(conn: sqlite3.Connection, account_id: int, ticker: str, day: str, price: int, reason: str) -> None:
    with conn:
        conn.execute("INSERT OR IGNORE INTO frozen(account_id, ticker, frozen_on, price_cents, reason) VALUES (?,?,?,?,?)",
                     (account_id, ticker, day, price, reason))


def beat(conn: sqlite3.Connection, now: datetime, error: str | None) -> None:
    with conn:
        conn.execute("INSERT INTO engine_status(id, beat_at, error) VALUES (1,?,?)"
                     " ON CONFLICT(id) DO UPDATE SET beat_at=excluded.beat_at, error=excluded.error", (now.isoformat(), error))
