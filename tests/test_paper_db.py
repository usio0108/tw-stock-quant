"""模擬交易帳本：決策、委託、成交入帳與重算；用暫存資料庫。"""
import sqlite3
from contextlib import closing

import pytest

from backend.paper import db
from backend.paper.rules import Intent, Rejected, Strategy
from tests.test_paper_rules import at, buy, quote, stock

PLAN = Strategy("v1", "買進邏輯", "賣出邏輯", max_weight=0.2)
MARKET = {t: stock(10000) for t in ("2330", "2317", "2454", "2303", "2412", "2881")}


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "paper.db")
    with closing(db.connect()) as connection:
        yield connection


def account(conn, kind="agent"):
    return db.open_account(conn, kind, kind, PLAN, at("08:00", 29), initial_cents=1_000_000)


def submit(conn, account_id, *intents, key="k1", now="08:30", day=30, **extra):
    return db.submit_decision(conn, account_id, key, "計畫", intents, MARKET, at(now, day), **extra)


def test_cash_and_holdings_are_rebuilt_from_the_ledger_after_a_restart(conn):
    acc = account(conn)
    [order_id] = submit(conn, acc, buy(0.2))["order_ids"]
    db.fill_order(conn, order_id, quote("09:01"))
    with closing(db.connect()) as again:
        state = db.load_account(again, acc, at("10:00"))
    assert state.cash == 1_000_000 - 190_000 - 200
    held = state.positions["2330"]
    assert (held.shares, held.cost, held.bought_today, state.pending) == (19, 190_200, 19, [])


def test_accounts_start_with_one_million_dollars(conn):
    acc = db.open_account(conn, "a", "agent", PLAN, at("08:00"))
    assert db.load_account(conn, acc, at("08:00")).cash == 1_000_000 * 100


def test_shares_bought_today_can_be_sold_tomorrow(conn):
    acc = account(conn)
    [order_id] = submit(conn, acc, buy(0.2))["order_ids"]
    db.fill_order(conn, order_id, quote("09:01"))
    sell = Intent("2330", "sell", 9900, "理由")
    assert "當天買進" in submit(conn, acc, sell, key="k2", now="10:30", thesis_holds=False)["rejected"]
    [sold] = submit(conn, acc, sell, key="k3", day=31)["order_ids"]
    fill = db.fill_order(conn, sold, quote("09:01", bid=10000, day=31))
    state = db.load_account(conn, acc, at("10:00", 31))
    assert (fill.fee, fill.tax) == (200, 500)
    assert state.positions == {} and state.cash == 1_000_000 - 200 - 200 - 500


def test_the_same_quote_never_fills_an_order_twice(conn):
    acc = account(conn)
    [order_id] = submit(conn, acc, buy(0.2))["order_ids"]
    assert db.fill_order(conn, order_id, quote("09:01", size=5)).shares == 5
    assert db.fill_order(conn, order_id, quote("09:01", size=5)) is None
    assert db.fill_order(conn, order_id, quote("09:02", size=100)).shares == 14
    assert db.fill_order(conn, order_id, quote("09:03", size=100)) is None
    assert db.load_account(conn, acc, at("10:00")).positions["2330"].shares == 19


def test_resending_a_decision_does_not_order_again(conn):
    acc = account(conn)
    first = submit(conn, acc, buy(0.2))
    assert submit(conn, acc, buy(0.2), now="08:40") == first
    assert conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 1
    with pytest.raises(Rejected, match="request_key"):
        submit(conn, acc, buy(0.1))


def test_one_bad_order_rejects_the_whole_decision_but_keeps_a_record(conn):
    acc = account(conn)
    result = submit(conn, acc, buy(0.2), buy(0.3, ticker="2317"))
    assert "單股上限" in result["rejected"] and result["order_ids"] == []
    assert db.load_account(conn, acc, at("08:31")).pending == []


def test_orders_in_one_decision_share_the_same_cash_and_odd_lot_slot(conn):
    acc = db.open_account(conn, "big", "agent", Strategy("v1", "買", "賣"), at("08:00"), initial_cents=30_000_000)
    lots = [buy(0.4), buy(0.4, ticker="2317")]
    assert "現金不足" in submit(conn, acc, *lots, buy(0.4, ticker="2454"))["rejected"]
    assert "零股最多" in submit(conn, acc, buy(0.1), buy(0.1, ticker="2317"), key="k2")["rejected"]
    assert len(submit(conn, acc, *lots, buy(0.1, ticker="2454"), key="k3")["order_ids"]) == 3


def test_cancelling_releases_the_cash_but_keeps_what_was_filled(conn):
    acc = account(conn)
    [order_id] = submit(conn, acc, buy(0.2))["order_ids"]
    db.fill_order(conn, order_id, quote("09:01", size=5))
    other = db.open_account(conn, "other", "rule", PLAN, at("08:00"))
    assert not db.cancel_order(conn, other, order_id)
    assert db.cancel_order(conn, acc, order_id)
    assert not db.cancel_order(conn, acc, order_id)
    assert db.fill_order(conn, order_id, quote("09:02")) is None
    state = db.load_account(conn, acc, at("10:00"))
    assert (state.reserved(), state.positions["2330"].shares) == (0, 5)


def test_decision_time_rules(conn):
    acc = account(conn)
    assert "是否還成立" in submit(conn, acc, now="10:30")["rejected"]
    assert submit(conn, acc, key="hold", now="10:30", thesis_holds=True)["rejected"] is None  # 不動作也留紀錄
    with pytest.raises(Rejected, match="已結束"):
        submit(conn, acc, key="late", now="13:25")


def test_ledger_rows_cannot_be_changed_or_deleted(conn):
    account(conn)
    for statement in ("UPDATE ledger SET cash_delta = 0", "DELETE FROM ledger"):
        with pytest.raises(sqlite3.IntegrityError, match="只能新增"):
            conn.execute(statement)


def test_two_ai_accounts_may_run_together_but_other_kinds_may_not(conn):
    first, second = (db.open_account(conn, name, "agent", PLAN, at("08:00")) for name in ("a", "b"))
    submit(conn, first, buy(0.1))
    assert db.load_account(conn, second, at("08:31")).pending == []
    db.open_account(conn, "r1", "rule", PLAN, at("08:00"))
    with pytest.raises(sqlite3.IntegrityError):
        db.open_account(conn, "r2", "rule", PLAN, at("08:00"))


def test_the_same_resting_orders_are_not_bought_again_every_minute(conn):
    """冷門股：賣單一直是同樣 5 股，市場沒有成交，就只能買到 5 股。"""
    acc = account(conn)
    [order_id] = submit(conn, acc, buy(0.2))["order_ids"]
    assert db.fill_order(conn, order_id, quote("09:01", size=5, volume=100)).shares == 5
    assert db.fill_order(conn, order_id, quote("09:02", size=5, volume=100)) is None
    assert db.fill_order(conn, order_id, quote("09:03", size=5, volume=102)).shares == 2  # 真的成交 2 股，換上新的 2 股
    assert db.fill_order(conn, order_id, quote("09:04", size=8, volume=102)).shares == 3  # 有人多掛 3 股
    assert db.fill_order(conn, order_id, quote("09:05", ask=9950, size=5, volume=102)).shares == 5  # 另一個價位是另一批單
    assert db.fill_order(conn, order_id, quote("09:06", size=500, volume=9000)).shares == 4
    assert db.load_account(conn, acc, at("10:00")).positions["2330"].shares == 19


def test_taking_liquidity_in_one_account_does_not_limit_another(conn):
    first, second = account(conn), db.open_account(conn, "b", "rule", PLAN, at("08:00", 29), initial_cents=1_000_000)
    orders = [submit(conn, acc, buy(0.2))["order_ids"][0] for acc in (first, second)]
    assert [db.fill_order(conn, order, quote("09:01", size=5)).shares for order in orders] == [5, 5]
