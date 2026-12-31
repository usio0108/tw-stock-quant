"""模擬交易盤中引擎：用假報價跑每一分鐘，不連外。"""
import sys
from contextlib import closing
from datetime import date, timedelta

import pytest

from backend.data import adjusted_prices_sync, market_db
from backend.data_service.sources import adjusted
from backend.paper import accounts, db, report, strategy
from backend.paper.engine import Engine
from backend.paper.rules import Strategy
from tests.test_paper_rules import at, buy, stock

STOP = Strategy("v1", "買", "賣", stop_loss=0.07)


class Market:
    """可以改價格的假 Fugle。"""

    def __init__(self):
        self.day, self.clock, self.price, self.reference, self.previous = 30, "09:01", {"0050": 9000, "2330": 10000}, {}, {}
        self.extra, self.asked, self.fails = {}, [], False

    def opening(self, ticker):
        if self.fails:
            raise adjusted.SourceError("HTTP 429")
        price = self.reference.get(ticker, self.previous.get(ticker, self.price[ticker]))
        return {"date": self.extra.get("date", f"2026-12-{self.day}"), "reference": price, "limit_up": price * 11 // 10, "limit_down": price * 9 // 10}

    def fetch(self, ticker, odd):
        self.asked.append((ticker, odd))
        if self.fails:
            raise adjusted.SourceError("HTTP 429")
        price = self.price[ticker]
        previous = self.previous.get(ticker, price)
        return {"date": f"2026-12-{self.day}", "quoted_at": at(self.clock, self.day).isoformat(), "bid": price - 5, "bid_size": 5000,
                "ask": price, "ask_size": 5000, "volume": 0, "previous_close": previous, "reference": self.reference.get(ticker, previous),
                "trial": False, "closed": False, "halted": False, **self.extra}


@pytest.fixture
def market():
    return Market()


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "paper.db")
    monkeypatch.setattr(market_db, "DB_PATH", tmp_path / "market.db")
    history(90)
    with closing(db.connect()) as connection:
        yield connection


def history(last, usual=80, until=date(2026, 12, 29), days=60):
    """0050 的還原收盤：前面都是 usual 元，最後一天是 last 元。"""
    with closing(market_db.connect()) as data, data:
        data.execute("DELETE FROM daily_prices_adjusted WHERE ticker='0050'")
        data.executemany("INSERT INTO daily_prices_adjusted(ticker, trade_date, open_cents, high_cents, low_cents, close_cents, volume_shares)"
                         " VALUES ('0050',?,1,1,1,?,1)",
                         [((until - timedelta(days=i)).isoformat(), (last if i == 0 else usual) * 100) for i in range(days)])


def run(engine, market, *clocks, day=30):
    market.day, engine.reference = day, market.opening
    for clock in clocks:
        market.clock = clock
        errors = engine.tick(at(clock, day))
    return errors


def holding(conn, market, plan=STOP, dividends=()):
    """29 日用 100 元買進 2330，回傳 (引擎, 帳戶)。"""
    account = db.open_account(conn, "rule", "rule", plan, at("08:00", 29), initial_cents=10_000_000)
    db.submit_decision(conn, account, "k", "計畫", [buy(0.2)], {"2330": stock(10000)}, at("08:30", 29))
    engine = Engine(conn, market.fetch, lambda ticker: list(dividends))
    run(engine, market, "09:01", day=29)
    assert db.load_account(conn, account, at("10:00", 29)).positions["2330"].shares == 199
    return engine, account


def state(conn, account, day=30):
    return db.load_account(conn, account, at("13:00", day))


def test_0050_account_buys_everything_above_the_60_day_average(conn, market):
    account = db.open_account(conn, "b", "benchmark", strategy.BENCHMARK, at("20:00", 29), initial_cents=10_000_000)
    engine = Engine(conn, market.fetch)
    run(engine, market, "08:44", "08:45", "08:46")
    assert state(conn, account).positions == {} and market.asked == []  # 開盤前掛好單，不需要盤中報價
    run(engine, market, "09:01", "09:02", "10:00")
    result = state(conn, account)
    assert result.positions["0050"].shares == 1087  # 整張加零股；限價多留的 2% 隔天再補
    assert conn.execute("SELECT COUNT(*) FROM decisions").fetchone()[0] == 1


def test_a_restart_continues_without_buying_twice(conn, market):
    account = db.open_account(conn, "b", "benchmark", strategy.BENCHMARK, at("20:00", 29), initial_cents=10_000_000)
    run(Engine(conn, market.fetch), market, "09:05")
    for clock in ("09:06", "09:06", "09:07"):
        run(Engine(conn, market.fetch), market, clock)
    assert state(conn, account).positions["0050"].shares == 1087


@pytest.mark.parametrize("price, bought", [(9180, True), (9185, False)])
def test_an_opening_more_than_2_percent_higher_is_not_chased(conn, market, price, bought):
    account = db.open_account(conn, "b", "benchmark", strategy.BENCHMARK, at("20:00", 29))
    market.previous["0050"], market.price["0050"] = 9000, price
    run(Engine(conn, market.fetch), market, "08:45", "09:01", "09:02")
    assert ("0050" in state(conn, account).positions) == bought


@pytest.mark.parametrize("extra", [{"trial": True}, {"halted": True}, {"closed": True}, {"date": "2026-12-29"}, {"ask": None}])
def test_nothing_trades_on_unusable_quotes(conn, market, extra):
    account = db.open_account(conn, "b", "benchmark", strategy.BENCHMARK, at("20:00", 29), initial_cents=10_000_000)
    market.extra = extra
    run(Engine(conn, market.fetch), market, "09:05", "09:06", "09:07")
    assert state(conn, account).positions == {}


def test_stop_loss_sells_at_the_next_quote(conn, market):
    engine, account = holding(conn, market)
    market.price["2330"], market.previous["2330"] = 9400, 10000
    run(engine, market, "10:00", "10:01")
    assert "2330" in state(conn, account).positions  # 跌 6%，還沒到
    market.price["2330"] = 9200
    run(engine, market, "10:02")
    assert "2330" in state(conn, account).positions
    run(engine, market, "10:03")
    assert state(conn, account).positions == {}
    assert conn.execute("SELECT reason FROM orders WHERE decision_id IS NULL").fetchone()[0].startswith("停損")


def test_stop_loss_replaces_a_waiting_sell_order(conn, market):
    engine, account = holding(conn, market)
    from backend.paper.rules import Intent
    db.submit_decision(conn, account, "k2", "計畫", [Intent("2330", "sell", 11000, "等反彈")], {"2330": stock(10000)}, at("08:30"))
    market.price["2330"], market.previous["2330"] = 9200, 10000
    run(engine, market, "10:00", "10:01")
    assert state(conn, account).positions == {}


def test_shares_bought_today_wait_until_tomorrow_even_when_the_stop_is_hit(conn, market):
    engine, account = holding(conn, market)
    market.price["2330"] = 9100
    run(engine, market, "10:00", "10:01", day=29)
    assert "2330" in state(conn, account, 29).positions


def test_accounts_without_a_stop_are_left_alone(conn, market):
    engine, account = holding(conn, market, Strategy("v1", "買", "賣"))
    market.price["2330"], market.previous["2330"] = 9000, 10000
    run(engine, market, "10:00", "10:01")
    assert "2330" in state(conn, account).positions


def test_an_ex_dividend_drop_does_not_trigger_the_stop(conn, market):
    dividend = {"cash": 8, "stock": 0, "ex_cash_date": "2026-12-30", "ex_stock_date": None}
    engine, account = holding(conn, market, dividends=[dividend])
    market.previous["2330"], market.reference["2330"], market.price["2330"] = 10000, 9200, 9200
    run(engine, market, "10:00", "10:01")
    assert "2330" in state(conn, account).positions and state(conn, account).frozen == {}
    with conn:  # 凌晨結算入帳後，成本要跟著降
        conn.execute("INSERT INTO ledger(account_id, kind, entry_key, ticker, cash_delta, occurred_at)"
                     " VALUES (?,'dividend','d','2330',?,?)", (account, 199 * 800, at("00:00").isoformat()))
    market.previous["2330"] = market.reference["2330"] = 9200
    run(engine, market, "10:00", "10:01", day=31)
    assert "2330" in state(conn, account, 31).positions


def test_an_unexplained_reference_price_freezes_before_any_trade(conn, market):
    engine, account = holding(conn, market)
    market.previous["2330"], market.reference["2330"], market.price["2330"] = 10000, 5000, 5000
    run(engine, market, "09:01", "09:02")
    result = state(conn, account)
    assert result.frozen == {"2330": 10000} and result.positions["2330"].shares == 199
    db.resolve_freeze(conn, account, "2330", 199, 0, "一股分割成兩股", at("10:00"))
    run(engine, market, "10:01", "10:02")
    assert state(conn, account).frozen == {} and state(conn, account).positions["2330"].shares == 398


def test_unfilled_orders_expire_at_the_close(conn, market):
    account = db.open_account(conn, "a", "agent", Strategy("v1", "買", "賣"), at("08:00"), initial_cents=10_000_000)
    db.submit_decision(conn, account, "k", "計畫", [buy(0.2, limit=9500)], {"2330": stock(10000)}, at("08:30"))
    engine = Engine(conn, market.fetch)
    run(engine, market, "09:01", "13:24")
    assert conn.execute("SELECT status FROM orders").fetchone()[0] == "pending"
    run(engine, market, "13:25")
    assert conn.execute("SELECT status FROM orders").fetchone()[0] == "expired"


def test_source_errors_are_reported_and_retried(conn, market):
    account = db.open_account(conn, "b", "benchmark", strategy.BENCHMARK, at("20:00", 29), initial_cents=10_000_000)
    engine = Engine(conn, market.fetch)
    market.fails = True
    assert "429" in run(engine, market, "09:05")[0]
    market.fails = False
    run(engine, market, "09:06", "09:07")
    assert "0050" in state(conn, account).positions


def test_no_requests_outside_trading_hours_or_without_accounts(conn, market):
    engine = Engine(conn, market.fetch)
    run(engine, market, "10:00")
    db.open_account(conn, "b", "benchmark", strategy.BENCHMARK, at("20:00", 29), initial_cents=10_000_000)
    run(engine, market, "08:59", "13:25")
    engine.tick(at("10:00", 27))  # 週日
    assert market.asked == []


def test_page_warns_when_the_engine_is_silent_during_trading(conn, monkeypatch):
    db.open_account(conn, "b", "benchmark", strategy.BENCHMARK, at("08:00", 29), initial_cents=10_000_000)
    monkeypatch.setattr(market_db, "now", lambda: at("10:00"))
    assert "沒有在執行" in report._engine_alert(conn)
    db.beat(conn, at("09:59"), None)
    assert report._engine_alert(conn) is None
    db.beat(conn, at("09:59"), "HTTP 429")
    assert "429" in report._engine_alert(conn)
    monkeypatch.setattr(market_db, "now", lambda: at("20:00"))
    assert report._engine_alert(conn) is None


def test_opening_and_retiring_an_account(conn, monkeypatch, capsys):
    def command(*args):
        monkeypatch.setattr(sys, "argv", ["accounts", *args])
        return accounts.main()
    assert command("retire", "benchmark") == 1
    assert command("open", "benchmark") == 0
    assert command("open", "benchmark") == 1
    assert command("retire", "benchmark") == 0
    monkeypatch.setattr(market_db, "now", lambda: at("23:59", 31))
    assert command("open", "benchmark") == 0


def test_board_quote_units_and_market_orders(monkeypatch):
    payload = {"symbol": "2330", "type": "ODDLOT", "date": "2026-12-30", "lastUpdated": 1798608600000000, "referencePrice": 2140,
               "previousClose": 2140, "bids": [{"price": 0, "size": 9}], "asks": [{"price": 2175, "size": 50}],
               "tradingHalt": {"isHalted": True}, "isTrial": True}
    monkeypatch.setattr(adjusted, "_get", lambda path: payload if "oddlot" in path else {**payload, "type": "EQUITY"})
    odd, lot = adjusted.board_quote("2330", True), adjusted.board_quote("2330", False)
    assert (odd["ask"], odd["ask_size"], lot["ask_size"], odd["bid"]) == (217500, 50, 50000, None)
    assert odd["trial"] and odd["halted"] and odd["quoted_at"] == "2026-12-30T13:30:00+08:00"
    monkeypatch.setattr(adjusted, "_get", lambda path: {**payload, "type": "EQUITY"})
    with pytest.raises(adjusted.SourceError):
        adjusted.board_quote("2330", True)  # 要零股卻回整股


def test_price_sync_waits_for_the_close_only_when_accounts_exist(conn, monkeypatch, tmp_path):
    waits = []
    monkeypatch.setattr(adjusted_prices_sync.time, "sleep", waits.append)
    monkeypatch.setattr(adjusted_prices_sync, "now", lambda: at("13:00"))
    adjusted_prices_sync._yield_to_market()
    assert waits == [1800]
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "none.db")
    adjusted_prices_sync._yield_to_market()
    assert waits == [1800]


@pytest.mark.parametrize("last, held", [(79, False), (81, False), (82, True)])
def test_0050_account_waits_until_the_close_is_2_percent_above(conn, market, last, held):
    account = db.open_account(conn, "b", "benchmark", strategy.BENCHMARK, at("20:00", 29))
    history(last)
    run(Engine(conn, market.fetch), market, "09:05", "09:06")
    assert ("0050" in state(conn, account).positions) == held
    assert conn.execute("SELECT COUNT(*) FROM decisions").fetchone()[0] == 1  # 不買也留紀錄


@pytest.mark.parametrize("last, held", [(79, True), (78, False)])
def test_0050_account_sells_everything_2_percent_below(conn, market, last, held):
    account = db.open_account(conn, "b", "benchmark", strategy.BENCHMARK, at("20:00", 29))
    engine = Engine(conn, market.fetch)
    run(engine, market, "09:05", "09:06")
    history(last, until=date(2026, 12, 30))
    run(engine, market, "09:05", "09:06", day=31)
    result = state(conn, account, 31)
    assert ("0050" in result.positions) == held
    if not held:
        assert result.cash > 98_000_000  # 只少了手續費、稅與買賣價差


@pytest.mark.parametrize("missing", [{"days": 59}, {"until": date(2026, 12, 1)}])
def test_0050_account_does_nothing_without_recent_history(conn, market, missing):
    account = db.open_account(conn, "b", "benchmark", strategy.BENCHMARK, at("20:00", 29))
    history(90, **missing)
    run(Engine(conn, market.fetch), market, "09:05", "09:06")
    assert state(conn, account).positions == {}
    assert "還沒更新" in conn.execute("SELECT summary FROM decisions").fetchone()[0]


def test_an_account_opened_with_an_older_strategy_stops_and_warns(conn, market):
    account = db.open_account(conn, "b", "benchmark", Strategy("hold-0050-v1", "買", "不賣"), at("20:00", 29))
    errors = run(Engine(conn, market.fetch), market, "09:05", "09:06")
    assert "重新開戶" in errors[0] and state(conn, account).positions == {}


def test_report_compares_with_simply_holding_0050(conn):
    account = db.open_account(conn, "b", "benchmark", strategy.BENCHMARK, at("08:00", 29))
    with conn:
        conn.execute("INSERT INTO daily_equity VALUES (?, '2026-12-29', 101000000, 0)", (account,))
    [result] = report.build()["accounts"]
    assert (result["return_pct"], result["market_pct"]) == (1.0, 12.5)


@pytest.mark.parametrize("started_at, expected", [("2026-12-30T08:30:00+08:00", 0.77), ("2026-12-30T17:21:00+08:00", 0.0)])
def test_an_account_opened_after_the_close_is_not_compared_with_that_day(started_at, expected):
    closes = {"2026-12-29": 9080, "2026-12-30": 9150}
    assert report._market_curve(closes, ["2026-12-30"], started_at) == [{"date": "2026-12-30", "return_pct": expected}]


def test_todays_market_return_does_not_wait_for_the_overnight_sync(conn, monkeypatch):
    monkeypatch.setattr(market_db, "now", lambda: at("15:00", 30))
    account = db.open_account(conn, "b", "benchmark", strategy.BENCHMARK, at("08:00", 30))
    with conn:
        conn.execute("INSERT INTO daily_equity VALUES (?, '2026-12-30', 100000000, 0)", (account,))
    with closing(market_db.connect()) as data, data:  # 今天除息：前一天官方收盤 100 元、參考價 98 元、收盤 98.98 元
        data.executemany("INSERT INTO daily_prices_raw VALUES ('0050',?,1,1,1,?,1,1,1,'twse','x')", [("2026-12-29", 10000), ("2026-12-30", 9898)])
    quote = {"date": "2026-12-30", "reference": 9800}
    monkeypatch.setattr(adjusted, "reference", lambda ticker: quote)
    assert report.build()["accounts"][0]["market_pct"] == 1.0
    quote["date"] = "2026-12-29"
    assert report.build()["accounts"][0]["market_pct"] is None
