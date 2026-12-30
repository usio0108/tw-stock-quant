"""事件驅動回測引擎：一天一天往前走，收盤後判斷、隔天開盤成交。

規格先用 backend.strategies.spec.validate_strategy 驗證。signal 積木先整段算好每天的 True／False
（只用到當天以前的資料），引擎逐日只讀當天的值；position 積木（例如持有天數）在逐日迴圈裡判斷。
引擎以股票代號為單位處理，不寫死只有一檔；目前的 all_in 是「用當下全部現金買整張」。
"""
import math
from dataclasses import dataclass, field

import pandas as pd

from backend.backtest.data import MarketData
from backend.strategies.blocks import evaluate
from backend.strategies.spec import describe_condition

LOT = 1000  # 一張
FEE_RATE = 0.001425  # 手續費，買賣各一次（未打折）
MIN_FEE = 20  # 券商最低手續費（元）
TAX_RATE = 0.003  # 賣出證交稅（股票；ETF 是 0.1%，第一版不處理）
LIMIT_UP_OPEN = 1.095  # 開盤 ≥ 前收 × 1.095 視為開盤漲停，買不到
LIMIT_DOWN_OPEN = 0.905  # 開盤 ≤ 前收 × 0.905 視為開盤跌停，賣不掉


def fee(amount: float) -> int:
    """手續費無條件捨去到元，最低 20 元。"""
    return max(MIN_FEE, math.floor(amount * FEE_RATE))


def tax(amount: float) -> int:
    return math.floor(amount * TAX_RATE)


def lots_affordable(cash: float, price: float) -> int:
    """現金能買幾張（含手續費）。"""
    lots = math.floor(cash / (price * LOT * (1 + FEE_RATE)))
    while lots > 0 and lots * LOT * price + fee(lots * LOT * price) > cash:
        lots -= 1
    return lots


@dataclass
class Position:
    shares: int
    price: float
    fee: int
    signal_date: pd.Timestamp
    date: pd.Timestamp
    bars_held: int = 0


@dataclass
class Order:
    side: str  # "buy" | "sell"
    signal_date: pd.Timestamp
    reasons: list[dict] = field(default_factory=list)
    deferred: int = 0  # 因漲跌停或停牌順延的次數


def _signals(df: pd.DataFrame, spec: dict) -> tuple[pd.Series, list[pd.Series | None]]:
    entry = evaluate(df, spec["entry"])
    exits = [None if "block" in node and node["block"] == "max_hold_days" else evaluate(df, node)
             for node in spec["exit"]]
    return entry, exits


def run(spec: dict, market: MarketData) -> dict:
    """執行已驗證的規格，回傳原始紀錄：trades、equity、orders 順延次數；摘要由 report 產生。"""
    start, end = pd.Timestamp(market.start), pd.Timestamp(market.end)
    capital = float(spec["sizing"]["capital"])
    tickers = spec["universe"]
    frames = {t: market.bars[t] for t in tickers}
    signals = {t: _signals(df, spec) for t, df in frames.items()}
    days = sorted(set().union(*(df.index[(df.index >= start) & (df.index <= end)] for df in frames.values())))

    cash = capital
    positions: dict[str, Position] = {}
    orders: dict[str, Order] = {}
    last_close: dict[str, float] = {}
    trades: list[dict] = []
    equity: list[dict] = []
    deferred = {"limit": 0, "suspended": 0}
    unaffordable: list[str] = []  # 錢不夠買一張而放棄的訊號日

    for day in days:
        for ticker in tickers:
            df = frames[ticker]
            if ticker not in orders:
                continue
            order = orders[ticker]
            if day not in df.index:
                order.deferred += 1
                deferred["suspended"] += 1
                continue
            i = df.index.get_loc(day)
            open_, prev_close = float(df["open"].iloc[i]), float(df["close"].iloc[i - 1]) if i > 0 else None
            if order.side == "buy":
                if prev_close is not None and open_ >= prev_close * LIMIT_UP_OPEN:
                    order.deferred += 1
                    deferred["limit"] += 1
                    continue
                lots = lots_affordable(cash, open_)
                del orders[ticker]
                if lots == 0:
                    unaffordable.append(order.signal_date.date().isoformat())
                    continue
                shares = lots * LOT
                buy_fee = fee(shares * open_)
                cash -= shares * open_ + buy_fee
                positions[ticker] = Position(shares, open_, buy_fee, order.signal_date, day)
            else:
                if prev_close is not None and open_ <= prev_close * LIMIT_DOWN_OPEN:
                    order.deferred += 1
                    deferred["limit"] += 1
                    continue
                del orders[ticker]
                pos = positions.pop(ticker)
                amount = pos.shares * open_
                sell_fee, sell_tax = fee(amount), tax(amount)
                cash += amount - sell_fee - sell_tax
                cost = pos.shares * pos.price + pos.fee
                pnl = amount - sell_fee - sell_tax - cost
                trades.append({
                    "ticker": ticker,
                    "entry_signal_date": pos.signal_date.date().isoformat(),
                    "entry_date": pos.date.date().isoformat(),
                    "entry_price": pos.price,
                    "shares": pos.shares,
                    "exit_signal_date": order.signal_date.date().isoformat(),
                    "exit_date": day.date().isoformat(),
                    "exit_price": open_,
                    "costs": pos.fee + sell_fee + sell_tax,
                    "pnl": round(pnl, 2),
                    "return": pnl / cost,
                    "gross_return": open_ / pos.price - 1,
                    "bars_held": pos.bars_held,
                    "exit_reasons": order.reasons,
                })

        for ticker in tickers:
            df = frames[ticker]
            if day not in df.index:
                continue
            i = df.index.get_loc(day)
            last_close[ticker] = float(df["close"].iloc[i])
            if ticker in positions:
                positions[ticker].bars_held += 1
            if ticker in orders:
                continue
            entry, exits = signals[ticker]
            if ticker in positions:
                pos = positions[ticker]
                reasons = []
                for node, series in zip(spec["exit"], exits, strict=True):
                    hit = pos.bars_held >= node["days"] if series is None else bool(series.iloc[i])
                    if hit:
                        reasons.append({"block": node.get("block"), "label": describe_condition(node, top=True)})
                if reasons:
                    orders[ticker] = Order("sell", day, reasons)
            elif bool(entry.iloc[i]):
                orders[ticker] = Order("buy", day)

        holdings = sum(p.shares * last_close[t] for t, p in positions.items())
        equity.append({"date": day.date().isoformat(), "cash": round(cash, 2), "equity": round(cash + holdings, 2)})

    open_positions = [{"ticker": t, "entry_date": p.date.date().isoformat(), "entry_price": p.price,
                       "shares": p.shares, "last_close": last_close[t], "bars_held": p.bars_held,
                       "unrealized": round(p.shares * (last_close[t] - p.price) - p.fee, 2)}
                      for t, p in positions.items()]
    return {"trades": trades, "equity": equity, "open_positions": open_positions,
            "pending_orders": [{"ticker": t, "side": o.side, "signal_date": o.signal_date.date().isoformat()}
                               for t, o in orders.items()],
            "deferred": deferred, "unaffordable": unaffordable, "capital": capital}


def buy_and_hold(market: MarketData, ticker: str, capital: float) -> list[dict]:
    """比較基準：期間第一天開盤用全部資金買整張，一直持有；每日淨值（期末不扣賣出成本，和策略一致）。"""
    df = market.bars[ticker]
    df = df[(df.index >= pd.Timestamp(market.start)) & (df.index <= pd.Timestamp(market.end))]
    price = float(df["open"].iloc[0])
    shares = lots_affordable(capital, price) * LOT
    cash = capital - shares * price - (fee(shares * price) if shares else 0)
    return [{"date": day.date().isoformat(), "equity": round(cash + shares * float(close), 2)}
            for day, close in df["close"].items()]

