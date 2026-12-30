"""回測結果：把引擎的原始紀錄整理成固定格式（摘要、交易、淨值、警告、資料來源）。

警告由程式判斷，AI 或人解讀結果時直接引用，不靠自己想到風險。
"""
import math

import pandas as pd

from backend.backtest import engine
from backend.backtest.data import MarketData
from backend.strategies.spec import describe_strategy

MIN_TRADES = 30  # 少於這個數字，結果很可能是運氣
MIN_WARMUP = 60  # 期間開始前至少要有的 K 棒數，SMA60 才會在第一天有值


def _drawdown(values: list[float], dates: list[str]) -> dict:
    series = pd.Series(values, index=dates, dtype="float64")
    peak = series.cummax()
    dd = series / peak - 1
    trough = dd.idxmin()
    return {"max_drawdown": float(dd.min()), "peak_date": str(series[:trough].idxmax()), "trough_date": str(trough)}


def _growth(first: float, last: float, start: str, end: str) -> dict:
    years = (pd.Timestamp(end) - pd.Timestamp(start)).days / 365.25
    total = last / first - 1
    cagr = (last / first) ** (1 / years) - 1 if years > 0 and last > 0 else None
    return {"total_return": total, "cagr": cagr}


def summarize(raw: dict, benchmark: list[dict]) -> dict:
    equity = raw["equity"]
    dates = [row["date"] for row in equity]
    values = [row["equity"] for row in equity]
    trades = raw["trades"]
    wins = [t["pnl"] for t in trades if t["pnl"] > 0]
    losses = [t["pnl"] for t in trades if t["pnl"] <= 0]
    avg_win = sum(wins) / len(wins) if wins else None
    avg_loss = sum(losses) / len(losses) if losses else None
    held_days = sum(1 for a, b in zip(values, [row["cash"] for row in equity], strict=True) if a != b)
    bench_values = [row["equity"] for row in benchmark]
    return {
        "capital": raw["capital"],
        "final_equity": values[-1],
        **_growth(raw["capital"], values[-1], dates[0], dates[-1]),
        **_drawdown([raw["capital"], *values], ["start", *dates]),
        "trades": len(trades),
        "win_rate": len(wins) / len(trades) if trades else None,
        "avg_win": avg_win,
        "avg_loss": avg_loss,
        "payoff_ratio": avg_win / -avg_loss if avg_win is not None and avg_loss else None,
        "avg_bars_held": sum(t["bars_held"] for t in trades) / len(trades) if trades else None,
        "avg_gross_return": sum(t["gross_return"] for t in trades) / len(trades) if trades else None,
        "total_costs": sum(t["costs"] for t in trades),
        "exposure": held_days / len(equity),
        "buy_and_hold": {
            "final_equity": bench_values[-1],
            **_growth(raw["capital"], bench_values[-1], dates[0], dates[-1]),
            "max_drawdown": _drawdown([raw["capital"], *bench_values], ["start", *dates])["max_drawdown"],
        },
    }


def warnings(raw: dict, market: MarketData, summary: dict) -> list[dict]:
    out = []

    def warn(code: str, message: str):
        out.append({"code": code, "message": message})

    if market.fake:
        warn("fake_data", "使用假資料（隨機產生），結果只能驗證程式是否正確，不代表真實市場")
    else:
        warn("survivorship", "還原日 K 只有現在仍在交易的股票，下市股不在資料裡，結果可能偏樂觀")
    if summary["trades"] == 0:
        warn("no_trades", "期間內沒有任何完成的交易，無法評估策略")
    elif summary["trades"] < MIN_TRADES:
        warn("few_trades", f"只有 {summary['trades']} 筆交易（少於 {MIN_TRADES} 筆），結果很可能是運氣")
    if raw["open_positions"]:
        warn("open_position", "期末仍持股，淨值用最後收盤價計算，未扣賣出成本，也不算在交易筆數裡")
    deferred = raw["deferred"]
    if deferred["limit"] or deferred["suspended"]:
        warn("deferred_orders", f"有訂單因開盤漲跌停順延 {deferred['limit']} 次、因停牌順延 {deferred['suspended']} 次")
    if raw["unaffordable"]:
        days = raw["unaffordable"]
        warn("unaffordable", f"有 {len(days)} 次進場訊號因資金買不起一張而放棄（第一次 {days[0]}），"
                             "結果低估策略；可提高 capital")
    start = pd.Timestamp(market.start)
    thin = [t for t, df in market.bars.items() if (df.index < start).sum() < MIN_WARMUP]
    if thin:
        warn("short_warmup", f"{'、'.join(thin)} 在期間開始前不到 {MIN_WARMUP} 根 K 棒，前段的長天期指標沒有值，條件不會成立")
    bench = summary["buy_and_hold"]
    if summary["total_return"] < bench["total_return"]:
        warn("below_buy_and_hold", f"報酬 {summary['total_return']:.1%} 低於一直持有的 {bench['total_return']:.1%}")
    return out


def _clean(value):
    """JSON 不接受 NaN／inf，換成 None。"""
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_clean(v) for v in value]
    return value


def backtest(spec: dict, market: MarketData) -> dict:
    """執行已驗證的規格，回傳完整結果（JSON 可序列化）。"""
    raw = engine.run(spec, market)
    ticker = spec["universe"][0]
    benchmark = engine.buy_and_hold(market, ticker, raw["capital"])
    summary = summarize(raw, benchmark)
    first, last = raw["equity"][0]["date"], raw["equity"][-1]["date"]
    return _clean({
        "spec": spec,
        "description": describe_strategy(spec),
        "summary": summary,
        "trades": raw["trades"],
        "open_positions": raw["open_positions"],
        "unaffordable_signals": raw["unaffordable"],
        "equity": [{**row, "buy_and_hold": bench["equity"]} for row, bench in zip(raw["equity"], benchmark, strict=True)],
        "warnings": warnings(raw, market, summary),
        "data": {"db_path": market.db_path, "fake": market.fake, "first_day": first, "last_day": last,
                 "tickers": {t: market.names.get(t, "") for t in spec["universe"]}},
    })
