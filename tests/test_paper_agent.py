"""AI 帳戶的操作：經由中台端點送決策、取消與觀察；不連外。"""
from contextlib import closing

import pytest
from fastapi import HTTPException

from backend.data import market_db
from backend.data_service import main
from backend.data_service.sources import adjusted
from backend.paper import agent, db
from tests.test_paper_db import account, quote
from tests.test_paper_rules import at


@pytest.fixture
def clock(tmp_path, monkeypatch):
    state = {"now": at("08:30")}
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "paper.db")
    monkeypatch.setattr(market_db, "DB_PATH", tmp_path / "market.db")
    monkeypatch.setattr(market_db, "now", lambda: state["now"])
    monkeypatch.setattr(agent, "security", lambda ticker: {"sec_type": "ETF" if ticker == "0050" else "股票"})
    monkeypatch.setattr(adjusted, "limits", lambda ticker: {"limit_up": 110.0, "limit_down": 90.0, "limit_date": "2026-12-30"})
    monkeypatch.setattr(adjusted, "board_quote", lambda ticker, odd: {"bid": 10000, "reference": 10000})
    return state


@pytest.fixture
def conn(clock):
    with closing(db.connect()) as connection:
        yield connection


def buy(ticker="2330", weight=0.2, limit=100.0, **extra):
    return {"ticker": ticker, "side": "buy", "limit": limit, "reason": "理由", "weight": weight, **extra}


def send(account_id, *orders, key="k1", **extra):
    return main.post_paper_decision(main.PaperDecision(account_id=account_id, request_key=key, summary="計畫", orders=orders, **extra))


def refused(status, action, *args, **extra):
    with pytest.raises(HTTPException) as error:
        action(*args, **extra)
    assert error.value.status_code == status
    return error.value.detail


def orders(conn):
    return [tuple(row) for row in conn.execute("SELECT ticker, side, limit_cents, status FROM orders ORDER BY id")]


def test_a_resent_decision_does_not_order_twice(conn, monkeypatch):
    acc = account(conn)
    first = send(acc, buy())
    monkeypatch.setattr(adjusted, "limits", lambda ticker: pytest.fail("重送不該再抓報價"))
    assert send(acc, buy()) == first
    assert orders(conn) == [("2330", "buy", 10000, "pending")]


def test_one_bad_order_rejects_the_whole_decision(conn):
    acc = account(conn)
    assert "漲停價" in send(acc, buy(), buy("2317", limit=120.0))["rejected"]
    assert orders(conn) == []


@pytest.mark.parametrize("kind", ["rule", "benchmark"])
def test_other_accounts_cannot_be_operated(conn, kind):
    acc = account(conn, kind)
    assert "AI 帳戶" in refused(409, send, acc, buy())
    assert "AI 帳戶" in refused(409, main.get_paper_watch, acc)
    theirs = conn.execute("INSERT INTO decisions(account_id, request_key, request, phase, summary, context, decided_at)"
                          " VALUES (?,'x','{}','preopen','x','{}','2026-12-30T08:00:00+08:00')", (acc,)).lastrowid
    order = conn.execute("INSERT INTO orders(account_id, decision_id, ticker, side, board, shares, limit_cents, tax_ppm, reason, submitted_at)"
                         " VALUES (?,?,'2330','buy','odd',1,10000,3000,'x','2026-12-30T08:00:00+08:00')", (acc, theirs)).lastrowid
    conn.commit()
    assert "AI 帳戶" in refused(409, main.delete_paper_order, order)
    assert orders(conn) == [("2330", "buy", 10000, "pending")]


def test_the_server_clock_decides_the_phase(conn, clock):
    acc = account(conn)
    clock["now"] = at("10:30")
    assert "早上的理由" in send(acc)["rejected"]
    assert send(acc, key="k2", thesis_holds=True)["rejected"] is None
    clock["now"] = at("13:25")
    assert "已結束" in refused(409, send, acc, key="k3", thesis_holds=True)


def test_yesterdays_price_limits_are_not_used(conn, clock):
    acc = account(conn)
    clock["now"] = at("08:30", 31)
    assert "漲跌停" in refused(409, send, acc, buy())


@pytest.mark.parametrize("order, reason", [
    (buy("0050"), "普通股"), (buy(shares=10), "weight"), (buy(weight=None), "weight"), (buy(limit=100.001), "小數"),
    ({"ticker": "2330", "side": "sell", "limit": 100.0, "reason": "x", "weight": 0.1}, "shares"),
])
def test_malformed_orders_are_refused_with_a_reason(conn, order, reason):
    assert reason in refused(409, send, account(conn), order)


def test_orders_can_be_cancelled_once_but_stops_cannot(conn, clock):
    acc = account(conn)
    [first] = send(acc, buy())["order_ids"]
    assert main.delete_paper_order(first)["status"] == "cancelled"
    assert "已經成交、取消" in refused(409, main.delete_paper_order, first)
    [second] = send(acc, buy(), key="k2")["order_ids"]
    db.fill_order(conn, second, quote("09:01"))
    clock["now"] = at("10:00", 31)
    [stop] = db.place_stop(conn, acc, "2330", 9000, "停損", clock["now"])
    assert "停損" in refused(409, main.delete_paper_order, stop)


def test_source_failure_places_nothing(conn, monkeypatch):
    def fail(ticker, odd):
        raise adjusted.SourceError("Fugle 回應 HTTP 429")
    monkeypatch.setattr(adjusted, "board_quote", fail)
    assert "429" in refused(503, send, account(conn), buy())
    assert orders(conn) == []


def test_watch_shows_holdings_first_and_survives_one_bad_quote(conn, clock, monkeypatch):
    def fetch(path):
        symbol = path.rsplit("/", 1)[1]
        if symbol == "2317":
            raise adjusted.SourceError("Fugle 回應 HTTP 500")
        payload = {"symbol": symbol, "name": symbol, "date": "2026-12-30", "previousClose": 100, "closePrice": 99, "openPrice": 100,
                   "highPrice": 101, "lowPrice": 97, "lastUpdated": 1798682216105977}
        return payload if symbol == "IX0001" else payload | {"closePrice": 100, "avgPrice": 99.5, "bids": [{"price": 0, "size": 1}],
                                                             "total": {"tradeVolume": 5}}
    monkeypatch.setattr(adjusted, "_get", fetch)
    acc = account(conn)
    send(acc, buy())
    with closing(market_db.connect()) as market:
        market.executemany("INSERT INTO daily_prices_raw VALUES ('2330',?,1,1,1,1,?,1,1,'x','x')",
                           [("2026-12-28", 5000), ("2026-12-29", 15000), ("2026-12-30", 999999)])
        market.commit()
    result = main.get_paper_watch(acc, ["2317", "2330"])
    mine, broken = result["stocks"]
    assert broken == {"ticker": "2317", "error": "Fugle 回應 HTTP 500"}
    assert (mine["ticker"], mine["vs_index_pct"], mine["range_position_pct"], mine["above_average"], mine["volume_vs_5day_pct"], mine["bid"]) \
        == ("2330", 1.0, 75, True, 50, None)
    assert (mine["limit_up"], mine["is_today"], result["skipped"]) == (110.0, True, [])


def new(name="動能", **extra):
    return main.post_paper_account(main.NewPaperAccount(name=name, buy_logic="買", sell_logic="賣", **extra))


def test_accounts_can_be_added_up_to_a_limit_with_unique_names(conn):
    first = new(stop_loss=0.08)
    assert first["cash"] == 1_000_000 and send(first["account_id"], buy())["rejected"] is None
    assert "用過了" in refused(409, new)
    assert "停損" in refused(409, new, "x", stop_loss=2)
    assert "買進邏輯" in refused(409, main.post_paper_account, main.NewPaperAccount(name="y", buy_logic=" ", sell_logic="賣"))
    for number in range(agent.MAX_ACCOUNTS - 1):
        new(f"帳戶{number}")
    assert "最多" in refused(409, new, "再一個")


def test_closing_keeps_the_history_and_cancels_orders(conn):
    acc = new()["account_id"]
    send(acc, buy())
    assert "名稱不符" in refused(409, main.delete_paper_account, acc, "別的")
    assert main.delete_paper_account(acc, "動能") == {"account_id": acc, "name": "動能", "cancelled_orders": 1}
    assert orders(conn) == [("2330", "buy", 10000, "cancelled")]
    assert conn.execute("SELECT COUNT(*) FROM decisions WHERE account_id=?", (acc,)).fetchone()[0] == 1
    assert main.get_admin_paper()["accounts"] == []
    assert "AI 帳戶" in refused(409, send, acc, buy(), key="k2")
    assert "AI 帳戶" in refused(409, main.delete_paper_account, acc, "動能")
    assert "用過了" in refused(409, new)


@pytest.mark.parametrize("kind", ["rule", "benchmark"])
def test_automatic_accounts_cannot_be_closed(conn, kind):
    acc = account(conn, kind)
    assert "AI 帳戶" in refused(409, main.delete_paper_account, acc, kind)
