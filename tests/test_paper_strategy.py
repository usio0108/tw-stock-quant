"""投資策略帳戶：用暫存的選股名單與假報價跑一整天，不連外。"""
import json
from contextlib import closing
from datetime import date, timedelta

import pytest

from backend.data import market_db
from backend.paper import db, strategy
from backend.paper.engine import Engine
from backend.paper.rules import Security
from tests.test_paper_engine import Market, run, state
from tests.test_paper_rules import at, buy, stock


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "paper.db")
    monkeypatch.setattr(market_db, "DB_PATH", tmp_path / "market.db")
    with closing(db.connect()) as conn, closing(market_db.connect()) as data:
        market = Market()
        yield conn, data, market, Engine(conn, market.fetch, lambda ticker: [])


def listed(data, market, *stocks, as_of="2026-12-29"):
    """stocks：(代碼, 分數, 價格元, 技術合格, 基本面狀態)"""
    with data:
        data.execute("DELETE FROM technical_scan")
        data.execute("DELETE FROM fundamental_scan")
        for ticker, score, price, passed, status in stocks:
            market.price[ticker] = price * 100
            data.execute("INSERT INTO technical_scan VALUES (?,?,'evaluated',?,?,?,1000,'[]',NULL,'x')", (ticker, as_of, passed, score, price * 100))
            data.execute("INSERT INTO fundamental_scan VALUES (?,?,NULL,?,'x')", (ticker, status, json.dumps({})))


def closes(data, ticker, last, usual=100):
    with data:
        data.executemany("INSERT INTO daily_prices_adjusted(ticker, trade_date, open_cents, high_cents, low_cents, close_cents, volume_shares)"
                         " VALUES (?,?,1,1,1,?,1)",
                         [(ticker, (date(2026, 12, 29) - timedelta(days=i)).isoformat(), (last if i == 0 else usual) * 100) for i in range(20)])


def account(conn):
    return db.open_account(conn, "rule", "rule", strategy.RULE, at("20:00", 28), initial_cents=10_000_000)


def decisions(conn):
    return conn.execute("SELECT summary, rejected FROM decisions ORDER BY id").fetchall()


def holding(conn, engine, market):
    acc = account(conn)
    db.submit_decision(conn, acc, "k", "計畫", [buy(0.2)], {"2330": stock(10000)}, at("08:30", 29))
    run(engine, market, "09:01", day=29)
    return acc


def test_buys_only_stocks_on_both_lists_best_score_first(env):
    conn, data, market, engine = env
    acc = account(conn)
    listed(data, market, ("1101", 60, 15, 1, "passed"), ("2002", 90, 18, 1, "passed"), ("2303", 95, 16, 1, "failed"), ("2409", 99, 12, 0, "passed"))
    run(engine, market, "08:44")
    assert decisions(conn) == []
    run(engine, market, "08:45")
    assert len(decisions(conn)) == 1 and state(conn, acc).positions == {}
    run(engine, market, "09:01")
    assert {ticker: held.shares for ticker, held in state(conn, acc).positions.items()} == {"1101": 1000, "2002": 1000}
    assert [row["ticker"] for row in conn.execute("SELECT ticker FROM orders ORDER BY id")] == ["2002", "1101"]


def test_decides_once_a_day_even_after_a_restart(env):
    conn, data, market, engine = env
    account(conn)
    listed(data, market, ("2002", 90, 18, 1, "passed"))
    run(engine, market, "09:05", "09:06")
    run(Engine(conn, market.fetch, lambda ticker: []), market, "09:07", "10:00")
    assert len(decisions(conn)) == 1


def test_a_second_odd_lot_is_skipped_but_a_cheaper_stock_is_still_bought(env):
    conn, data, market, engine = env
    acc = account(conn)
    listed(data, market, ("2330", 90, 2000, 1, "passed"), ("2454", 80, 1400, 1, "passed"), ("1101", 70, 15, 1, "passed"))
    run(engine, market, "09:05", "09:06")
    assert {ticker: held.shares for ticker, held in state(conn, acc).positions.items()} == {"2330": 9, "1101": 1000}
    [decision] = decisions(conn)
    assert decision["rejected"] is None and "跳過：2454 零股最多 1 檔" in decision["summary"]


@pytest.mark.parametrize("stocks, as_of", [((), "2026-12-29"), ((("2002", 90, 18, 1, "passed"),), "2026-12-10")])
def test_an_empty_or_outdated_list_buys_nothing_but_leaves_a_record(env, stocks, as_of):
    conn, data, market, engine = env
    acc = account(conn)
    listed(data, market, *stocks, as_of=as_of)
    run(engine, market, "09:05", "09:06")
    assert state(conn, acc).positions == {} and "買進 0 檔" in decisions(conn)[0]["summary"]


def test_sells_the_day_after_closing_below_the_20_day_average(env):
    conn, data, market, engine = env
    acc = holding(conn, engine, market)
    closes(data, "2330", last=97)
    market.previous["2330"], market.price["2330"] = 9700, 9700
    run(engine, market, "09:05", "09:06")
    assert state(conn, acc).positions == {}
    assert "跌破 20 日均線" in conn.execute("SELECT reason FROM orders WHERE side='sell'").fetchone()[0]


def test_holds_above_the_average_and_when_history_is_missing(env):
    conn, data, market, engine = env
    acc = holding(conn, engine, market)
    run(engine, market, "09:05", "09:06")
    closes(data, "2330", last=101)
    run(engine, market, "09:05", "09:06", day=31)
    assert state(conn, acc, 31).positions["2330"].shares == 199


def test_waits_when_the_market_is_closed_or_quotes_fail(env):
    conn, data, market, engine = env
    account(conn)
    listed(data, market, ("2002", 90, 18, 1, "passed"))
    market.extra = {"date": "2026-12-29"}
    run(engine, market, "09:05")
    market.extra, market.fails = {}, True
    run(engine, market, "09:06")
    assert decisions(conn) == []
    market.fails = False
    run(engine, market, "09:07")
    assert len(decisions(conn)) == 1


@pytest.mark.parametrize("price, up, limit", [(9900, None, 10050), (49900, None, 50800), (217500, None, 221500), (9900, 10000, 10000)])
def test_buy_limits_stay_on_a_valid_tick_and_below_limit_up(price, up, limit):
    assert strategy._limit(Security("stock", price, up, None)) == limit


def test_a_missing_reference_price_waits_before_the_open_but_is_skipped_after(env):
    conn, data, market, engine = env
    account(conn)
    listed(data, market, ("2002", 90, 18, 1, "passed"), ("1101", 60, 15, 1, "passed"))
    known = market.opening
    market.opening = lambda ticker: None if ticker == "2002" else known(ticker)
    run(engine, market, "08:45", "08:59")
    assert decisions(conn) == []
    run(engine, market, "09:01")
    assert "跳過：2002" in decisions(conn)[0]["summary"]
    assert [row["ticker"] for row in conn.execute("SELECT ticker FROM orders")] == ["1101"]
