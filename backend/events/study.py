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
from backend.data.price_gaps import missing_sessions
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
    foreign, trust, margin = data["foreign_net"], data["trust_net"], data["margin_balance"]

    def streak(net: pd.DataFrame, days: int) -> tuple[pd.DataFrame, pd.DataFrame]:
        return (net > 0).astype("float64").rolling(days).sum() == days, net.notna().astype("float64").rolling(days).sum() == days

    before = margin.shift(SURGE_DAYS)
    # (成立, 資料齊全到足以判斷)
    states = {
        "foreign_streak": streak(foreign, FOREIGN_STREAK),
        "trust_streak": streak(trust, TRUST_STREAK),
        "both_buying": ((foreign > 0) & (trust > 0), foreign.notna() & trust.notna()),
        "margin_surge": ((before > 0) & (margin > before * (1 + MARGIN_SURGE)) & (margin >= MIN_MARGIN_LOTS),
                         margin.notna() & before.notna()),
    }
    # 前一天資料不齊就不知道是不是剛成立，不算事件
    return {name: state & known.shift(1, fill_value=False) & ~state.shift(1, fill_value=True) for name, (state, known) in states.items()}


def excess_returns(data: dict, horizon: int) -> pd.DataFrame:
    """訊號日隔天開盤買、第 horizon 個交易日收盤賣（停牌就等復牌），減去同一天所有可交易股票的平均。買不到的留空。"""
    opened, close = data["open"], data["close"]
    entry = opened.shift(-1)
    liquid = data["turnover"].fillna(0).rolling(20).mean() >= MIN_TURNOVER
    tradable = liquid & entry.notna() & (entry < close.ffill() * LIMIT_UP_OPEN)
    returns = (close.bfill().shift(-horizon) / entry - 1).where(tradable)
    return returns.sub(returns.mean(axis=1), axis=0)


def _t_value(monthly: pd.Series) -> float:
    """月底的事件持有到下個月，相鄰兩個月會重疊；把正的相關加進變異數（Newey-West，落後一期）。"""
    if len(monthly) < 3:
        return 0.0
    gaps = monthly - monthly.mean()
    variance = gaps.var(ddof=1) + max((gaps.values[1:] * gaps.values[:-1]).sum() / (len(gaps) - 1), 0.0)
    return float(monthly.mean() / np.sqrt(variance / len(monthly))) if variance > 0 else 0.0


def summarize(event: pd.DataFrame, excess: pd.DataFrame, direction: int) -> dict | None:
    values = excess.where(event).stack()
    if values.empty:
        return None
    days = values.index.get_level_values(0)
    # 同一個月的事件互相影響，不能當成獨立樣本；以月平均為單位算 t 值
    monthly = values.groupby(days.str[:7]).mean()
    yearly = values.groupby(days.str[:4]).mean()
    t = _t_value(monthly)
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
    with closing(market_db.connect()) as conn:
        missing = missing_sessions(conn)
    if missing:
        print(f"官方日行情缺 {len(missing)} 個交易日（{'、'.join(missing[:5])}…），持有天數會算錯；請先補齊再驗證")
        return 1
    print(report(run(parser.parse_args(argv).start.isoformat())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
