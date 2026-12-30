"""模擬交易規則：股數、費用、限價、成交條件與風險上限。"""
from datetime import datetime, timedelta, timezone

import pytest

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

TW = timezone(timedelta(hours=8))
FEES = Fees()


def at(clock, day=30):
    hour, minute = map(int, clock.split(":"))
    return datetime(2026, 12, day, hour, minute, tzinfo=TW)


def stock(price, up=None, down=None, kind="stock"):
    return Security(kind, price, up or price * 11 // 10, down or price * 9 // 10)


def order(side="buy", shares=10, limit=10000, board="odd", **extra):
    return Order("2330", side, board, shares, limit, 3000, at("09:30"), **extra)


def quote(clock="09:31", bid=9990, ask=10000, size=500, board="odd", day=30, **extra):
    return Quote(board, at(clock, day), bid, size, ask, size, **extra)


def buy(weight, limit=10000, ticker="2330"):
    return Intent(ticker, "buy", limit, "理由", weight=weight)


def plan(intent, account, prices, now="08:30"):
    return rules.plan(intent, account, {t: stock(p) for t, p in prices.items()}, at(now))


@pytest.mark.parametrize("budget, limit, shares", [
    (200_000, 10_000, 19),            # 20 股剛好 2,000 元，但付不出手續費
    (200_000, 217_500, 0),            # 一股 2,175 元，買不起
    (10_020_000, 10_000, 1000),       # 100,200 元買得起一張（手續費 142 元）
    (10_010_000, 10_000, 999),        # 差一點付不出一張的手續費，改買零股
    (19_000_000, 10_000, 1000),       # 買得起 1.9 張：只買一張，不補零股
])
def test_buys_whole_lots_when_affordable_and_odd_lots_otherwise(budget, limit, shares):
    assert rules.buy_shares(budget, limit, FEES) == shares


def test_a_sale_splits_into_lots_and_the_odd_remainder():
    account = Account("agent", FEES, 0, {"2330": Position(2500, 100)})
    orders = plan(Intent("2330", "sell", 10000, "理由"), account, {"2330": 10000})
    assert [(o.board, o.shares) for o in orders] == [("lot", 2000), ("odd", 500)]


@pytest.mark.parametrize("amount, minimum, fee", [
    (200_000, 100, 200), (200_000, 2000, 2000), (50_000, 100, 100), (10_000_000, 100, 14_200)])
def test_commission_is_cut_to_whole_dollars_with_a_minimum(amount, minimum, fee):
    assert Fees(minimum=minimum).commission(amount) == fee


@pytest.mark.parametrize("kind, limit, ok", [
    ("stock", 999, True), ("stock", 1001, False), ("stock", 4995, True), ("stock", 9995, False), ("stock", 57100, True),
    ("stock", 57150, False), ("stock", 217500, True), ("stock", 217600, False), ("etf", 4999, True), ("etf", 9145, True),
    ("etf", 9146, False)])
def test_limit_price_must_be_on_a_tick(kind, limit, ok):
    security = Security(kind, limit, None, None)
    if ok:
        rules.check_limit(limit, security)
    else:
        with pytest.raises(Rejected, match="跳動單位"):
            rules.check_limit(limit, security)


@pytest.mark.parametrize("limit, message", [(11050, "漲停"), (8990, "跌停"), (0, "大於 0")])
def test_limit_price_must_be_inside_the_daily_range(limit, message):
    with pytest.raises(Rejected, match=message):
        rules.check_limit(limit, Security("stock", 10000, 11000, 9000))


def test_buy_takes_the_ask_and_sell_takes_the_bid():
    assert rules.match(order(), quote(ask=9950), FEES) == Fill(10, 9950, 100, 0)
    assert rules.match(order("sell", limit=9900), quote(bid=9950), FEES) == Fill(10, 9950, 100, 200)


@pytest.mark.parametrize("case", [
    quote("09:30"), quote("09:29"),          # 送單當下或之前就看得到的報價
    quote(day=31), quote("13:25"),           # 隔天、收盤集合競價
    quote(ask=10050), quote(ask=None),       # 太貴；鎖漲停沒有人賣
    quote(size=0), quote(trial=True), quote(halted=True), quote(board="lot"),
])
def test_quotes_that_must_not_fill_a_buy(case):
    assert rules.match(order(), case, FEES) is None


def test_a_sell_cannot_fill_without_bids_or_below_its_limit():
    assert rules.match(order("sell"), quote(bid=None), FEES) is None
    assert rules.match(order("sell"), quote(bid=9990), FEES) is None


def test_partial_fills_pay_the_same_total_as_one_fill():
    whole = rules.match(order("sell", 900, 10000), quote(bid=10000, size=900), FEES)
    first = rules.match(order("sell", 900, 10000), quote(bid=10000, size=7), FEES)
    rest = rules.match(order("sell", 900, 10000, filled=7, filled_amount=first.amount, charged=first.fee),
                       quote(bid=10000, size=900), FEES)
    assert (first.shares, rest.shares) == (7, 893)
    assert (first.fee + rest.fee, first.tax + rest.tax) == (whole.fee, whole.tax)


def test_single_stock_cap_counts_holdings_and_pending_orders():
    account = Account("agent", FEES, 900_000, {"2330": Position(10, 100_000)}, max_weight=0.2)
    assert plan(buy(0.10), account, {"2330": 10000})[0].shares == 9
    with pytest.raises(Rejected, match="單股上限"):
        plan(buy(0.11), account, {"2330": 10000})
    account.pending = [order(shares=5)]
    with pytest.raises(Rejected, match="單股上限"):
        plan(buy(0.10), account, {"2330": 10000})


def test_cash_reserved_by_pending_orders_cannot_be_spent_twice():
    account = Account("agent", FEES, 200_000, {"2317": Position(80, 800_000)}, [order(shares=15)])
    with pytest.raises(Rejected, match="現金不足"):
        plan(buy(0.10, ticker="2454"), account, {"2317": 10000, "2454": 10000})


def test_todays_purchase_and_shares_already_on_sale_cannot_be_sold():
    account = Account("agent", FEES, 0, {"2330": Position(30, 300_000, bought_today=10)}, [order("sell", 5)])
    assert account.sellable("2330") == 15
    with pytest.raises(Rejected, match="可賣 15 股"):
        plan(Intent("2330", "sell", 10000, "理由", shares=16), account, {"2330": 10000})


def test_only_one_stock_may_be_held_as_an_odd_lot():
    account = Account("agent", FEES, 100_000_000, {"2317": Position(10, 100_000), "2454": Position(2000, 20_000_000)})
    prices = {"2330": 10000, "2317": 10000, "2454": 10000}
    with pytest.raises(Rejected, match="零股最多 1 檔，目前已有 2317"):
        plan(buy(0.01), account, prices)
    assert plan(buy(0.2), account, prices)[0].shares == 2000  # 整張不限檔數
    assert plan(buy(0.01, ticker="2317"), account, prices)[0].board == "odd"  # 同一檔可以再買
    account.positions.pop("2317")
    account.pending = [Order("2881", "buy", "odd", 5, 10000, 3000, at("08:30"))]
    with pytest.raises(Rejected, match="2881"):
        plan(buy(0.01), account, prices)


def test_without_a_cap_one_stock_can_take_all_the_cash():
    assert plan(buy(1), Account("agent", FEES, 1_000_000), {"2330": 10000})[0].shares == 99


@pytest.mark.parametrize("bad", [{"max_weight": 0}, {"stop_loss": 1.5}, {"buy_logic": " "}])
def test_a_strategy_needs_its_logic_and_sane_limits(bad):
    with pytest.raises(ValueError):
        Strategy(**{"version": "v1", "buy_logic": "買", "sell_logic": "賣", **bad})


def test_etf_is_for_the_benchmark_account_only():
    market = {"0050": Security("etf", 9150, 10065, 8235)}
    with pytest.raises(Rejected, match="普通股"):
        rules.plan(buy(0.1, 9150, "0050"), Account("agent", FEES, 1_000_000), market, at("08:30"))
    with pytest.raises(Rejected, match="只能買 0050"):
        plan(buy(0.1), Account("benchmark", FEES, 1_000_000), {"2330": 10000})
    orders = rules.plan(buy(1, 9150, "0050"), Account("benchmark", FEES, 1_000_000), market, at("08:30"))
    assert [(o.shares, o.tax_ppm) for o in orders] == [(109, 1000)]
    orders = rules.plan(buy(1, 9150, "0050"), Account("benchmark", FEES, 10_000_000), market, at("08:30"))
    assert [(o.board, o.shares) for o in orders] == [("lot", 1000), ("odd", 91)]  # 基準要買滿，不留閒錢


def test_missing_price_of_a_holding_blocks_buying():
    account = Account("agent", FEES, 1_000_000, {"2317": Position(10, 100_000)})
    with pytest.raises(Rejected, match="缺少持股現價.*2317"):
        plan(buy(0.1), account, {"2330": 10000})
