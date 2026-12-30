"""模擬交易帳本：決策、委託、成交入帳與重算；用暫存資料庫。"""
import sqlite3
from contextlib import closing

import pytest

from backend.paper import db
from backend.paper.rules import Intent, Rejected
from tests.test_paper_rules import at, buy, quote, stock

MARKET = {t: stock(10000) for t in ("2330", "2317", "2454", "2303", "2412", "2881")}


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "paper.db")
    with closing(db.connect()) as connection:
        yield connection


def account(conn, kind="intraday"):
    return db.open_account(conn, kind, kind, "v1", at("08:00", 29), initial_cents=1_000_000)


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


def test_accounts_start_with_100000_dollars(conn):
    acc = db.open_account(conn, "a", "intraday", "v1", at("08:00"))
    assert db.load_account(conn, acc, at("08:00")).cash == 100_000 * 100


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


def test_orders_in_one_decision_share_the_same_cash(conn):
    acc = account(conn)
    five = [buy(0.2, ticker=t) for t in list(MARKET)[:5]]
    assert "現金不足" in submit(conn, acc, *five, buy(0.2, ticker="2881"))["rejected"]
    assert len(submit(conn, acc, *five, key="k2")["order_ids"]) == 5


def test_cancelling_releases_the_cash_but_keeps_what_was_filled(conn):
    acc = account(conn)
    [order_id] = submit(conn, acc, buy(0.2))["order_ids"]
    db.fill_order(conn, order_id, quote("09:01", size=5))
    other = db.open_account(conn, "other", "intraday", "v1", at("08:00"))
    assert not db.cancel_order(conn, other, order_id)
    assert db.cancel_order(conn, acc, order_id)
    assert not db.cancel_order(conn, acc, order_id)
    assert db.fill_order(conn, order_id, quote("09:02")) is None
    state = db.load_account(conn, acc, at("10:00"))
    assert (state.reserved(), state.positions["2330"].shares) == (0, 5)


def test_intraday_buy_limit_counts_earlier_decisions(conn):
    acc = account(conn)
    submit(conn, acc, buy(0.1), buy(0.1, ticker="2317"), now="09:20", thesis_holds=True)
    third = submit(conn, acc, buy(0.1, ticker="2454"), key="k2", now="10:30", thesis_holds=True)
    assert "最多新買 2 檔" in third["rejected"]


def test_decision_time_rules(conn):
    acc, morning = account(conn), account(conn, "preopen")
    assert "09:00 前" in submit(conn, morning, now="09:00")["rejected"]
    assert "是否還成立" in submit(conn, acc, now="10:30")["rejected"]
    assert submit(conn, acc, key="hold", now="10:30", thesis_holds=True)["rejected"] is None  # 不動作也留紀錄
    with pytest.raises(Rejected, match="已結束"):
        submit(conn, acc, key="late", now="13:25")


def test_ledger_rows_cannot_be_changed_or_deleted(conn):
    account(conn)
    for statement in ("UPDATE ledger SET cash_delta = 0", "DELETE FROM ledger"):
        with pytest.raises(sqlite3.IntegrityError, match="只能新增"):
            conn.execute(statement)
