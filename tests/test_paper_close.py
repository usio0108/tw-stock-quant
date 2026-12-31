"""模擬交易每日結算與管理頁報表：淨值、股利、股本變動；用暫存資料庫，不連外。"""
from contextlib import closing

import pytest

from backend.data import market_db
from backend.data_service import main
from backend.paper import close, db
from backend.paper.rules import Intent, Strategy
from tests.test_paper_rules import at, buy, quote, stock

PLAN = Strategy("v1", "站上季線", "跌破季線", max_weight=0.2, stop_loss=0.07)
MARKET = {"2330": stock(10000)}


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "paper.db")
    monkeypatch.setattr(market_db, "DB_PATH", tmp_path / "market.db")
    monkeypatch.setattr(market_db, "now", lambda: at("10:00", 31))
    with closing(db.connect()) as conn, closing(market_db.connect()) as market:
        yield conn, market


def prices(market, day, cents, ticker="2330", sources=("twse", "tpex"), table="raw"):
    with market:
        for source in sources:
            market.execute("INSERT INTO daily_prices_raw VALUES (?,?,?,?,?,?,1,1,1,?,'x')",
                           (ticker if source == "twse" else "6488", f"2026-12-{day}", cents, cents, cents, cents, source))


def adjusted(market, day, cents):
    with market:
        market.execute("INSERT INTO daily_prices_adjusted(ticker, trade_date, open_cents, high_cents, low_cents, close_cents, volume_shares)"
                       " VALUES ('2330',?,?,?,?,?,1)", (f"2026-12-{day}", cents, cents, cents, cents))


def bought(conn, day=28):
    """10,000 元起始，用每股 100 元買 19 股，手續費 2 元。"""
    account = db.open_account(conn, "a", "agent", PLAN, at("08:00", day), initial_cents=1_000_000)
    [order] = db.submit_decision(conn, account, "k", "計畫", [buy(0.2)], MARKET, at("08:30", day))["order_ids"]
    db.fill_order(conn, order, quote("09:01", day=day))
    return account


def settle(env, today=31, dividends=()):
    return close.settle(*env, f"2026-12-{today}", lambda ticker: list(dividends))


def equity(conn):
    return {row["trade_date"][-2:]: row["cash_cents"] + row["holdings_cents"] for row in conn.execute("SELECT * FROM daily_equity")}


def cash_dividend(day, cash, stock_dividend=0):
    return {"cash": cash, "stock": stock_dividend, "ex_cash_date": f"2026-12-{day}", "ex_stock_date": f"2026-12-{day}" if stock_dividend else None}


def test_equity_uses_official_closes_and_reruns_change_nothing(env):
    conn, market = env
    bought(conn)
    prices(market, 28, 10100)
    prices(market, 29, 10500)
    assert settle(env)["days"] == 2
    assert equity(conn) == {"28": 1_000_000 - 200 + 1900, "29": 1_000_000 - 200 + 9500}
    assert settle(env) == {"status": "ok", "days": 0, "errors": {}}


def test_today_and_days_with_only_one_market_are_not_settled(env):
    conn, market = env
    bought(conn)
    prices(market, 28, 10000)
    prices(market, 29, 10000, sources=("twse",))
    prices(market, 30, 10000)
    settle(env, today=30)
    assert list(equity(conn)) == ["28"]


def test_provisional_result_after_the_close_is_corrected_before_the_next_open(env, monkeypatch):
    conn, market = env
    bought(conn, day=30)
    live = {"date": "2026-12-30", "reference": 100.0, "bar": {"close": 105.0}, "book": {"is_close": True, "quoted_at": None}}
    asked = []
    monkeypatch.setattr(close.adjusted, "quote", lambda ticker: asked.append(ticker) or live)
    with market:
        market.execute("INSERT INTO daily_prices_adjusted(ticker, trade_date, open_cents, high_cents, low_cents, close_cents, volume_shares)"
                       " VALUES ('0050','2026-12-29',1,1,1,8000,1)")

    def check(clock, day=30):
        return close.daily(conn, at(clock, day), lambda ticker: [])

    def shown():
        [account] = main.get_admin_paper()["accounts"]
        return account["as_of"], account["provisional"], account["equity_cents"], account["market_pct"]
    assert check("13:30") == check("13:36") == [] and not asked  # 還沒收盤、不是每 5 分鐘
    live["date"] = "2026-12-29"
    assert check("13:35") == [] and shown()[0] is None  # 休市
    live["date"], live["book"]["is_close"] = "2026-12-30", False
    assert "還沒有收盤價" in check("13:35")[0]
    live["book"]["is_close"] = True
    assert check("13:40") == []
    assert shown() == ("2026-12-30", True, 1_000_000 - 200 + 9500, 5.0)
    [account] = main.get_admin_paper()["accounts"]  # 帳戶和大盤都從買進前一天的 0% 出發
    assert [(p["date"], p["return_pct"]) for p in account["curve"]] == [("2026-12-29", 0.0), ("2026-12-30", 0.93)]
    assert [(p["date"], p["return_pct"]) for p in account["market_curve"]] == [("2026-12-29", 0.0), ("2026-12-30", 5.0)]
    asked.clear()
    assert check("13:45") == [] and not asked  # 算好就不再抓
    prices(market, 30, 10400)
    assert check("08:40", 31) == []
    assert shown()[:3] == ("2026-12-30", False, 1_000_000 - 200 + 7600)


def test_provisional_result_counts_todays_dividend_without_touching_the_ledger(env, monkeypatch):
    conn, _ = env
    bought(conn, day=29)
    live = {"date": "2026-12-30", "reference": 95.0, "bar": {"close": 95.0}, "book": {"is_close": True}}
    monkeypatch.setattr(close.adjusted, "quote", lambda ticker: live)
    assert close.daily(conn, at("13:35", 30), lambda ticker: [cash_dividend(30, 5)]) == []
    [row] = conn.execute("SELECT * FROM equity_estimates")
    assert row["cash_cents"] + row["holdings_cents"] == 1_000_000 - 200 - 9500 + 19 * 500
    assert conn.execute("SELECT COUNT(*) FROM ledger WHERE kind='dividend'").fetchone()[0] == 0


def test_past_days_do_not_see_later_trades(env):
    conn, market = env
    account = bought(conn)
    [order] = db.submit_decision(conn, account, "k2", "計畫", [Intent("2330", "sell", 9900, "理由")], MARKET, at("08:30", 29))["order_ids"]
    db.fill_order(conn, order, quote("09:01", bid=10000, day=29))
    prices(market, 28, 10300)
    prices(market, 29, 9100)
    settle(env)
    assert equity(conn) == {"28": 1_000_000 - 200 + 5700, "29": 1_000_000 - 200 - 200 - 500}


def test_cash_dividend_goes_to_whoever_held_the_day_before(env):
    conn, market = env
    bought(conn)
    prices(market, 28, 10000)
    prices(market, 29, 9500)
    settle(env, dividends=[cash_dividend(28, 3), cash_dividend(29, 5)])  # 28 日當天才買進，領不到
    assert equity(conn)["29"] == 1_000_000 - 200 - 9500 + 19 * 500
    assert conn.execute("SELECT COUNT(*) FROM ledger WHERE kind='dividend'").fetchone()[0] == 1


def test_missing_dividend_data_waits_instead_of_guessing(env):
    conn, market = env
    bought(conn)
    prices(market, 28, 10000)
    prices(market, 29, 9500)

    def broken(ticker):
        raise RuntimeError("股利資料不完整")
    result = close.settle(*env, "2026-12-31", broken)
    assert result["status"] == "error" and list(equity(conn)) == ["28"]
    assert settle(env)["days"] == 1


@pytest.mark.parametrize("after, dividends, factors", [
    (13000, [], None),                              # 減資後股價跳高
    (9100, [cash_dividend(29, 0, 1)], None),        # 配股
    (10500, [], (10500, 10500)),                    # 漲跌幅內的小額減資，靠還原價認出
])
def test_share_changes_freeze_the_holding_until_a_person_confirms(env, after, dividends, factors):
    conn, market = env
    account = bought(conn)
    prices(market, 28, 10000)
    prices(market, 29, after)
    if factors:
        adjusted(market, 28, factors[0])
        adjusted(market, 29, factors[1])
    settle(env, dividends=dividends)
    assert equity(conn)["29"] == 1_000_000 - 200  # 用凍結前的價格估值
    rejected = db.submit_decision(conn, account, "k3", "計畫", [Intent("2330", "sell", 10000, "理由")], MARKET, at("08:30", 30))["rejected"]
    assert "人工確認" in rejected

    db.resolve_freeze(conn, account, "2330", -4, 0, "減資換發", at("10:00", 30))
    state = db.load_account(conn, account, at("10:00", 30))
    assert (state.positions["2330"].shares, state.frozen) == (15, {})


def test_an_ordinary_dividend_does_not_freeze(env):
    conn, market = env
    bought(conn)
    prices(market, 28, 10000)
    prices(market, 29, 9500)
    adjusted(market, 28, 9500)
    adjusted(market, 29, 9500)
    settle(env, dividends=[cash_dividend(29, 5)])
    assert conn.execute("SELECT COUNT(*) FROM frozen").fetchone()[0] == 0


def test_admin_report_without_accounts_creates_no_database(env, tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "none.db")
    report = main.get_admin_paper()
    assert report["accounts"] == [] and report["rules"]["initial_cents"] == 100_000_000
    assert not db.DB_PATH.exists()


def test_admin_report_lists_todays_orders_before_they_fill(env, monkeypatch):
    conn, _ = env
    monkeypatch.setattr(market_db, "now", lambda: at("08:40"))
    account = db.open_account(conn, "a", "agent", PLAN, at("08:00"))
    db.submit_decision(conn, account, "k", "計畫", [buy(0.2, limit=9950)], MARKET, at("08:30"))
    [order] = main.get_admin_paper()["accounts"][0]["orders"]
    assert (order["name"], order["board"], order["shares"], order["filled"], order["limit"], order["status"]) == (
        "台積電", "lot", 2000, 0, 99.5, "pending")
    db.fill_order(conn, order["id"], quote("09:01", ask=9900, size=1000, board="lot"))
    [order] = main.get_admin_paper()["accounts"][0]["orders"]
    assert (order["filled"], order["status"]) == (1000, "pending")


def test_admin_report_figures(env):
    conn, market = env
    bought(conn)
    [before] = main.get_admin_paper()["accounts"]
    assert before["return_pct"] is None and before["curve"] == []
    assert before["cash_cents"] == 1_000_000 - 190_000 - 200 and before["unrealized_pct"] is None  # 還沒有收盤價
    prices(market, 28, 12000)
    prices(market, 29, 11000)
    settle(env)
    [account] = main.get_admin_paper()["accounts"]
    assert (account["return_pct"], account["day_change_pct"], account["max_drawdown_pct"]) == (1.88, -1.83, -1.83)
    assert (account["buy_logic"], account["max_weight"], account["stop_loss"]) == ("站上季線", 0.2, 0.07)
    # 現金不隨股價變動；未實現損益只看持股：19 股 × 110 元 − 成本 1,902 元
    assert (account["cash_cents"], account["holdings_cents"], account["unrealized_cents"]) == (809_800, 209_000, 18_800)
    assert account["unrealized_pct"] == 9.88
    [held] = account["holdings"]
    assert (held["name"], held["shares"], held["price"], held["sellable"]) == ("台積電", 19, 110, 19)
    assert held["return_pct"] == 9.88 and held["stop_distance_pct"] == 15.37
    assert [event["kind"] for event in account["events"]] == ["buy", "decision"]


def test_curve_starts_at_the_first_purchase_and_stop_is_optional(env):
    conn, market = env
    account = db.open_account(conn, "a", "agent", Strategy("v1", "買", "賣"), at("08:00", 28), initial_cents=10_000_000)
    for day in (28, 29, 30):
        prices(market, day, 10000)
    [order] = db.submit_decision(conn, account, "k", "計畫", [buy(0.2)], MARKET, at("08:30", 29))["order_ids"]
    db.fill_order(conn, order, quote("09:01", day=29))
    settle(env)
    [result] = main.get_admin_paper()["accounts"]
    assert [point["date"] for point in result["curve"]] == ["2026-12-29", "2026-12-30"]
    assert result["holdings"][0]["stop_distance_pct"] is None and result["max_weight"] is None


def test_holdings_use_todays_live_price_and_fall_back_to_the_last_close(env, monkeypatch):
    conn, market = env
    bought(conn)
    prices(market, 30, 11000)
    live = {"date": "2026-12-31", "bar": {"close": 90.0}, "book": {"quoted_at": "2026-12-31T10:00:00+08:00"}}
    monkeypatch.setattr(main.adjusted, "quote", lambda ticker: live)
    [account] = main.get_admin_paper()["accounts"]
    [held] = account["holdings"]
    # 19 股 × 90 元 − 成本 1,902 元
    assert (held["price"], held["is_live"], held["value"], held["profit"], account["unrealized_cents"]) == (90, True, 1710, -192, -19_200)
    assert account["priced_at"] == "2026-12-31T10:00:00+08:00"

    def fail(ticker):
        raise main.adjusted.SourceError("429")
    for broken in (fail, lambda ticker: live | {"date": "2026-12-30"}, lambda ticker: live | {"bar": None}):
        monkeypatch.setattr(main.adjusted, "quote", broken)
        [account] = main.get_admin_paper()["accounts"]
        assert (account["holdings"][0]["price"], account["holdings"][0]["is_live"], account["priced_at"]) == (110, False, None)


def test_partial_fills_of_one_order_are_one_event(env):
    conn, _ = env
    account = db.open_account(conn, "a", "agent", PLAN, at("08:00", 28), initial_cents=300_000_000)
    [order] = db.submit_decision(conn, account, "k", "計畫", [buy(0.1)], MARKET, at("08:30", 28))["order_ids"]
    db.fill_order(conn, order, quote("09:01", ask=9900, size=1000, board="lot", day=28))
    db.fill_order(conn, order, quote("09:02", ask=10000, size=1000, board="lot", day=28))
    [event, _decision] = main.get_admin_paper()["accounts"][0]["events"]
    assert (event["shares"], event["price"], event["at"]) == (2000, 99.5, "2026-12-28T09:02:00+08:00")


def test_activity_counts_trading_days_held_and_orders(env):
    conn, market = env
    account = bought(conn, day=24)  # 25–27 日休市
    for day in (24, 28, 29, 30):
        prices(market, day, 10000)

    def activity():
        return main.get_admin_paper()["accounts"][0]["activity"]
    [stock_row] = activity()["stocks"]
    assert (stock_row["since"], stock_row["held_days"], stock_row["average_days"]) == ("2026-12-24", 3, None)
    [order] = db.submit_decision(conn, account, "s", "計畫", [Intent("2330", "sell", 9900, "理由")], MARKET, at("08:30", 29))["order_ids"]
    db.fill_order(conn, order, quote("09:01", bid=10000, size=9, day=29))  # 分兩次賣完，算一次賣出
    assert activity()["stocks"][0]["rounds"] == 0
    db.fill_order(conn, order, quote("09:02", bid=10000, day=29))
    result = activity()
    [stock_row] = result["stocks"]
    assert (stock_row["since"], stock_row["held_days"], stock_row["average_days"], stock_row["rounds"]) == (None, None, 2, 1)
    assert (result["buys"], result["sells"], result["average_days"], result["per_week"]) == (1, 1, 2, None)
    settle(env)
    assert activity()["per_week"] is None  # 只結算 4 天
    prices(market, 31, 10000)
    close.settle(conn, market, "2027-01-01", lambda ticker: [])
    assert activity()["per_week"] == 2
