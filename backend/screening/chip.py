"""籌碼面訊號：只描述誰在買、融資有沒有過熱，不是買賣建議。門檻是研究版本，尚未回測。"""

from contextlib import closing
from datetime import date, timedelta

from backend.data import market_db
from backend.data.universe import stock_universe

FOREIGN_STREAK = 5  # 外資連續買超日數
TRUST_STREAK = 3  # 投信連續買超日數
MARGIN_SURGE = 0.10  # 融資餘額 5 個交易日增加超過 10%
SURGE_DAYS = 5
MARGIN_HEAVY = 0.05  # 融資占發行股數超過 5%
LOOKBACK = timedelta(days=60)


def _streak(values: list[int | None]) -> int:
    count = 0
    for value in reversed(values):
        if value is None or value <= 0:  # None 是那天的資料沒抓到，不能當成有買
            break
        count += 1
    return count


def _days(streak: int, net: list[int | None]) -> str:
    unknown_before = streak == len(net) or net[-1 - streak] is None
    return f"{streak} 日" + ("以上" if unknown_before else "")  # 再往前沒有資料，實際可能更久


def _buying(who: str, signal: str, streak: int, net: list[int | None], shares: int | None) -> dict:
    """連買訊號。share 是連買期間合計買超占發行股數的比例，天數相同時用來比大小。"""
    return {"id": signal, "positive": True, "label": f"{who}連買 {_days(streak, net)}", "days": streak,
            "share": sum(net[-streak:]) / shares if shares else None}


def evaluate(foreign: list[int | None], trust: list[int | None], margin: list[int | None], shares: int | None) -> list[dict]:
    """單一股票的籌碼訊號。各清單舊到新、同一組交易日；法人為 None 代表那天沒抓到；margin 為 None 代表沒有融資資料。"""
    signals = []
    days = _streak(foreign)
    if days >= FOREIGN_STREAK:
        signals.append(_buying("外資", "foreign_streak", days, foreign, shares))
    days = _streak(trust)
    if days >= TRUST_STREAK:
        signals.append(_buying("投信", "trust_streak", days, trust, shares))
    if foreign and trust and (foreign[-1] or 0) > 0 and (trust[-1] or 0) > 0:
        signals.append({"id": "both_buying", "positive": True, "label": "外資投信同買"})
    now = margin[-1] if margin else None
    before = margin[-1 - SURGE_DAYS] if len(margin) > SURGE_DAYS else None
    if now is not None and before and now > before * (1 + MARGIN_SURGE):
        growth = now / before - 1
        signals.append({"id": "margin_surge", "positive": False, "label": f"融資 5 日增 {growth * 100:.0f}%",
                        "growth": growth, "balance": now})
    if now is not None and shares:
        share = now * 1000 / shares
        if share > MARGIN_HEAVY:
            signals.append({"id": "margin_heavy", "positive": False, "label": f"融資占股本 {share * 100:.1f}%"})
    return signals


def latest() -> dict:
    """最近一個兩種資料都齊全的交易日，每檔普通股的籌碼訊號；沒有資料時 as_of 是 None。"""
    empty = {"as_of": None, "stocks": {}, "names": {}}
    if not market_db.DB_PATH.exists():
        return empty
    with closing(market_db.connect()) as conn:
        newest = conn.execute("SELECT MAX(trade_date) FROM chip_daily").fetchone()[0]
        if newest is None:
            return empty
        rows = conn.execute("SELECT ticker, trade_date, foreign_net, trust_net, margin_balance FROM chip_daily"
                            " WHERE trade_date >= ?", ((date.fromisoformat(newest) - LOOKBACK).isoformat(),)).fetchall()
        shares = dict(conn.execute("SELECT ticker, shares FROM issued_shares"))
        sessions = {row[0] for row in conn.execute("SELECT DISTINCT trade_date FROM daily_prices_raw WHERE trade_date >= ?",
                                                   (min((row[1] for row in rows), default=newest),))}
    universe = stock_universe()
    markets = {stock["ticker"]: stock["market"] for stock in universe}
    data: dict[str, dict] = {}
    institutional: dict[str, set] = {"上市": set(), "上櫃": set()}
    credit: dict[str, set] = {"上市": set(), "上櫃": set()}
    for ticker, day, foreign, trust, margin in rows:
        if ticker not in markets:
            continue
        data.setdefault(ticker, {})[day] = (foreign, trust, margin)
        if foreign is not None:
            institutional[markets[ticker]].add(day)
        if margin is not None:
            credit[markets[ticker]].add(day)
    complete = set.intersection(*institutional.values(), *credit.values())
    if not complete:
        return empty
    as_of = max(complete)
    # 缺一頁的交易日也要留在序列裡，否則前後兩段會被接成假的連買
    days = sorted(day for day in sessions.union(*institutional.values(), *credit.values()) if day <= as_of)
    stocks = {}
    def net(history: list[tuple], column: int, published: set) -> list[int | None]:
        # 法人表只列當天有買賣的股票，沒列到就是買賣超為零；整頁沒抓到才是未知
        return [(row[column] or 0) if day in published else None for day, row in zip(days, history, strict=True)]

    for ticker, market in markets.items():
        history = [data.get(ticker, {}).get(day, (None, None, None)) for day in days]
        published = institutional[market]
        stocks[ticker] = evaluate(net(history, 0, published), net(history, 1, published),
                                  [row[2] for row in history], shares.get(ticker))
    return {"as_of": as_of, "stocks": {ticker: signals for ticker, signals in stocks.items() if signals},
            "names": {stock["ticker"]: stock["name"] for stock in universe if stocks[stock["ticker"]]}}
