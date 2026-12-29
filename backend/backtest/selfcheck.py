"""用假資料驗證回測程式本身：純隨機資料上策略不該賺錢，埋了規律的資料上要抓得到。

python -m backend.backtest.selfcheck [--stocks 50] [--seed 42] [--dir data]

產生兩個假資料庫（market_fake.db、market_fake_plant.db），對每檔各跑一次範例策略
（technical-v1 進場、跌破月線出場），把所有交易「扣成本前」的報酬合起來算平均和 t 值。
"""
import argparse
import json
import math
import sys
from datetime import date
from pathlib import Path

from backend.backtest import data, fake_data, tools
from backend.strategies.presets import TECHNICAL_V1_MA20_EXIT

DATA_START, DATA_END = date(2016, 1, 1), date(2025, 12, 31)
PERIOD = {"start": "2017-01-01", "end": "2025-12-31"}  # 第一年當暖身
RANDOM_MAX_T = 2.0
PLANTED_MIN_T = 3.0


def _t(values: list[float]) -> float | None:
    n = len(values)
    if n < 2:
        return None
    mean = sum(values) / n
    sd = math.sqrt(sum((v - mean) ** 2 for v in values) / (n - 1))
    return mean / (sd / math.sqrt(n)) if sd > 0 else None


def evaluate_db(db: Path, period: dict = PERIOD) -> dict:
    """範例策略對資料庫裡每一檔各跑一次，合併統計。"""
    gross, strategy, hold = [], [], []
    for ticker in sorted(data.known_tickers(db)):
        result = tools.run_backtest({**TECHNICAL_V1_MA20_EXIT, "universe": [ticker], "period": period}, db)
        if not result["ok"]:
            raise RuntimeError(result["errors"])
        gross += [t["gross_return"] for t in result["trades"]]
        strategy.append(result["summary"]["total_return"])
        hold.append(result["summary"]["buy_and_hold"]["total_return"])
    n = len(gross)
    return {"stocks": len(strategy), "trades": n,
            "avg_gross_return": sum(gross) / n if n else None, "t": _t(gross),
            "avg_total_return": sum(strategy) / len(strategy),
            "avg_buy_and_hold": sum(hold) / len(hold),
            "beat_buy_and_hold": sum(s > h for s, h in zip(strategy, hold, strict=True))}


def run(directory: Path, *, seed: int = 42, stocks: int = 50,
        start: date = DATA_START, end: date = DATA_END, period: dict = PERIOD) -> dict:
    out = {}
    for name, plant in (("random", False), ("planted", True)):
        db = directory / ("market_fake.db" if not plant else "market_fake_plant.db")
        fake_data.generate(db, seed=seed, stocks=stocks, start=start, end=end, plant=plant)
        out[name] = evaluate_db(db, period)
    random, planted = out["random"], out["planted"]
    out["random"]["passed"] = random["t"] is not None and abs(random["t"]) < RANDOM_MAX_T
    out["planted"]["passed"] = (planted["t"] is not None and planted["t"] > PLANTED_MIN_T
                                and planted["avg_total_return"] > planted["avg_buy_and_hold"])
    out["passed"] = random["passed"] and planted["passed"]
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m backend.backtest.selfcheck")
    parser.add_argument("--dir", type=Path, default=data.default_db().parent)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--stocks", type=int, default=50)
    args = parser.parse_args(argv)
    result = run(args.dir, seed=args.seed, stocks=args.stocks)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
