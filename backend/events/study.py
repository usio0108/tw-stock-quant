"""事件研究：籌碼訊號出現之後，股價有沒有比同一天的其他股票好（只讀 market.db，不連外）。

python -m backend.events.study [--from YYYY-MM-DD]
規則在看到結果之前就定好，理由與限制見 docs/reference/event-study.md；結果是研究證據，不是買賣建議。
"""
import argparse
import sys
from contextlib import closing
from datetime import date

import numpy as np
import pandas as pd

from backend.data import market_db
from backend.data.universe import stock_universe
from backend.screening.chip import FOREIGN_STREAK, MARGIN_SURGE, SURGE_DAYS, TRUST_STREAK

HORIZONS = (5, 10, 20)  # 持有交易日數
COST = 0.001425 * 2 + 0.003  # 買賣手續費（未打折）＋賣出證交稅
MIN_TURNOVER = 10_000_000  # 近 20 日平均成交值（元）；太冷門的買不到
MIN_MARGIN_LOTS = 500  # 融資原本只有幾張時，增幅沒有意義
LIMIT_UP_OPEN = 1.095  # 隔天開盤就接近漲停，視為買不到
MIN_T, MIN_MONTHS, MIN_YEAR_SHARE = 3.0, 24, 0.75

# 代號: (名稱, 預期方向)；方向先寫死，不看結果再決定
SIGNALS = {
    "foreign_streak": (f"外資連買滿 {FOREIGN_STREAK} 日", 1),
    "trust_streak": (f"投信連買滿 {TRUST_STREAK} 日", 1),
    "both_buying": ("外資投信開始同買", 1),
    "margin_surge": (f"融資 {SURGE_DAYS} 日增逾 {MARGIN_SURGE:.0%}", -1),
}


def _wide(conn, sql: str, start: str, tickers: list[str], values: list[str]) -> dict[str, pd.DataFrame]:
    rows = pd.read_sql_query(sql, conn, params=(start,), dtype={"ticker": "category", "trade_date": "category"})
    rows = rows[rows["ticker"].isin(tickers)]
    return {value: rows.pivot(index="trade_date", columns="ticker", values=value).astype("float64").rename(index=str, columns=str)
            for value in values}


def load(start: str) -> dict:
    """日期 × 股票的矩陣。交易日以官方日行情為準。"""
    universe = {stock["ticker"]: stock["market"] for stock in stock_universe()}
    tickers = list(universe)
    with closing(market_db.connect()) as conn:
        prices = _wide(conn, "SELECT ticker, trade_date, open_cents AS open, close_cents AS close FROM daily_prices_adjusted"
                       " WHERE trade_date >= ?", start, tickers, ["open", "close"])
        turnover = _wide(conn, "SELECT ticker, trade_date, turnover_twd AS turnover FROM daily_prices_raw WHERE trade_date >= ?",
                         start, tickers, ["turnover"])["turnover"]
        chip = _wide(conn, "SELECT ticker, trade_date, foreign_net, trust_net, margin_balance FROM chip_daily WHERE trade_date >= ?",
                     start, tickers, ["foreign_net", "trust_net", "margin_balance"])
    days, columns = turnover.index, prices["close"].columns
    data = {name: frame.reindex(index=days, columns=columns) for name, frame in {**prices, "turnover": turnover, **chip}.items()}
    for name in ("foreign_net", "trust_net"):
        frame = data[name]
        for market in set(universe.values()):
            members = [ticker for ticker in columns if universe[ticker] == market]
            published = frame[members].notna().any(axis=1)
            # 法人表只列有買賣的股票，沒列到就是零；整個市場都沒有才是缺資料
            frame.loc[published, members] = frame.loc[published, members].fillna(0)
    return data


def signals(data: dict) -> dict[str, pd.DataFrame]:
    """每個訊號「剛成立」的那一天；持續成立的日子不重複計。"""
    foreign, trust, margin = data["foreign_net"] > 0, data["trust_net"] > 0, data["margin_balance"]

    def reached(buying: pd.DataFrame, days: int) -> pd.DataFrame:
        return buying.astype("float64").rolling(days).sum() == days

    states = {
        "foreign_streak": reached(foreign, FOREIGN_STREAK),
        "trust_streak": reached(trust, TRUST_STREAK),
        "both_buying": foreign & trust,
        "margin_surge": (margin > margin.shift(SURGE_DAYS) * (1 + MARGIN_SURGE)) & (margin >= MIN_MARGIN_LOTS),
    }
    # 第一天無從得知前一天的狀態，不算事件
    return {name: state & ~state.shift(1, fill_value=True) for name, state in states.items()}


def excess_returns(data: dict, horizon: int) -> pd.DataFrame:
    """訊號日隔天開盤買、第 horizon 個交易日收盤賣，減去同一天所有可交易股票的平均。買不到的留空。"""
    opened, close = data["open"], data["close"]
    held = close.ffill()  # 停牌時沿用最後成交價
    entry = opened.shift(-1)
    liquid = data["turnover"].fillna(0).rolling(20).mean() >= MIN_TURNOVER
    tradable = liquid & entry.notna() & (entry < held * LIMIT_UP_OPEN)
    returns = (held.shift(-horizon) / entry - 1).where(tradable)
    return returns.sub(returns.mean(axis=1), axis=0)


def summarize(event: pd.DataFrame, excess: pd.DataFrame, direction: int) -> dict | None:
    values = excess.where(event).stack()
    if values.empty:
        return None
    days = values.index.get_level_values(0)
    # 同一個月的事件互相影響，不能當成獨立樣本；以月平均為單位算 t 值
    monthly = values.groupby(days.str[:7]).mean()
    yearly = values.groupby(days.str[:4]).mean()
    spread = monthly.std(ddof=1)
    t = monthly.mean() / (spread / np.sqrt(len(monthly))) if len(monthly) > 1 and spread > 0 else 0.0
    mean = values.mean()
    same = (np.sign(yearly) == direction).mean()
    stable = direction * t >= MIN_T and len(monthly) >= MIN_MONTHS and same >= MIN_YEAR_SHARE and direction * mean > 0
    if not stable:
        verdict = "看不出效果"
    elif direction > 0:
        verdict = "有效" if mean > COST else "有效但不夠付成本"
    else:
        verdict = "有效（避開用）"
    return {"events": len(values), "months": len(monthly), "mean": mean, "win": (values > 0).mean(), "t": t,
            "years": yearly.to_dict(), "verdict": verdict}


def run(start: str) -> dict:
    data = load(start)
    events = signals(data)
    results = {}
    for horizon in HORIZONS:
        excess = excess_returns(data, horizon)
        for name, (_, direction) in SIGNALS.items():
            results[name, horizon] = summarize(events[name], excess, direction)
    days = data["close"].index
    return {"from": days[0], "to": days[-1], "days": len(days), "stocks": data["close"].shape[1],
            "chip_days": int(data["foreign_net"].notna().any(axis=1).sum()), "results": results}


def report(study: dict) -> str:
    lines = [f"期間 {study['from']}～{study['to']}，{study['days']} 個交易日（有籌碼資料 {study['chip_days']} 日），{study['stocks']} 檔",
             f"數字是「比同一天其他股票多漲多少」；隔天開盤買、收盤賣，來回成本 {COST:.3%} 尚未扣"]
    for name, (label, direction) in SIGNALS.items():
        lines.append(f"\n[{label}] 預期{'比較會漲' if direction > 0 else '比較會跌'}")
        for horizon in HORIZONS:
            r = study["results"][name, horizon]
            if r is None:
                lines.append(f"  {horizon:>2} 日  沒有事件")
                continue
            years = " ".join(f"{year[2:]}:{value:+.2%}" for year, value in r["years"].items())
            lines.append(f"  {horizon:>2} 日  平均 {r['mean']:+.2%}  贏過平均 {r['win']:.0%}  t={r['t']:+.1f}  {r['events']:,} 次  {r['verdict']}  | {years}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m backend.events.study")
    parser.add_argument("--from", dest="start", type=date.fromisoformat, default=date(2000, 1, 1), help="起日，預設用全部歷史")
    print(report(run(parser.parse_args(argv).start.isoformat())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
