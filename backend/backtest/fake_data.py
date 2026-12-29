"""回測用假資料庫：和 market.db 結構相同的合成日 K，不連外。

python -m backend.backtest.fake_data [--out data/market_fake.db] [--seed 42] [--stocks 50]
                                     [--start 2016-01-01] [--end 2025-12-31] [--plant]

預設價格是隨機漫步，任何訊號都不該有效；--plant 在 technical-v1 通過後埋入漲幅，檢查回測抓不抓得到。
用來驗證回測程式本身，不是市場研究。
寫入 securities、daily_prices_raw、daily_prices_adjusted，source 一律是 'fake'，回測據此標示假資料。
"""
import argparse
import json
import math
import sqlite3
import sys
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from backend.data import market_db
from backend.data_service.sources.adjusted import tick_size
from backend.strategies.blocks import evaluate
from backend.strategies.presets import TECHNICAL_V1

SOURCE = "fake"
LIMIT = 0.10  # 漲跌停幅度
LIMIT_OPEN_PROB = 0.004  # 每檔每天開盤就鎖漲停或跌停（一字線）的機率，漲跌各半
SUSPENSIONS = 2  # 每檔停牌次數
SUSPEND_DAYS = (3, 10)  # 每次停牌的交易日數範圍
PLANT_DRIFT = 0.006  # 埋規律：訊號後每天多漲 0.6%（對數報酬）
PLANT_DAYS = 5  # 訊號後幾個交易日
PLANT_PASSES = 4  # 重算訊號、重新加漲幅的最多次數
DEFAULT_OUT = Path(market_db.DB_PATH).with_name("market_fake.db")
FETCHED_AT = "2000-01-01T00:00:00+08:00"  # 固定值，同一個 seed 產生的內容才會完全相同


def trading_days(start: date, end: date) -> list[date]:
    """週一到週五；不模擬國定假日。"""
    return [start + timedelta(days=i) for i in range((end - start).days + 1)
            if (start + timedelta(days=i)).weekday() < 5]


def tickers(count: int) -> list[tuple[str, str]]:
    """(代號, 市場)；第一檔固定 2330 上市，其餘上市、上櫃輪流。"""
    codes = [("2330", "TWSE")]
    code = 1101
    while len(codes) < count:
        if code != 2330:
            codes.append((str(code), "TWSE" if len(codes) % 2 == 0 else "TPEx"))
        code += 97
    return codes


def _tick_cents(price_cents: float) -> int:
    return round(tick_size(price_cents / 100) * 100)


def _floor_tick(cents: float) -> int:
    step = _tick_cents(cents)
    return max(step, int(cents // step) * step)


def _ceil_tick(cents: float) -> int:
    step = _tick_cents(cents)
    return max(step, int(math.ceil(cents / step)) * step)


def _near_tick(cents: float) -> int:
    step = _tick_cents(cents)
    return max(step, int(round(cents / step)) * step)


def limits(prev_close: int) -> tuple[int, int]:
    """(跌停, 漲停)，單位 0.01 元；漲停往下、跌停往上取到跳動單位，不會超過 ±10%。"""
    return _ceil_tick(prev_close * (1 - LIMIT)), _floor_tick(prev_close * (1 + LIMIT))


def _clamp(value: int, low: int, high: int) -> int:
    return min(max(value, low), high)


def _draws(rng: np.random.Generator, days: int) -> dict:
    """一檔股票全部的隨機數；先抽好，埋規律時才能用同一組數字重建價格。"""
    return {"vol": rng.uniform(0.012, 0.03),  # 日波動率
            "base_volume": rng.uniform(2e5, 2e7),
            "first": _near_tick(rng.uniform(20, 600) * 100),
            "limit": rng.random(days), "gap": rng.normal(0, 1, days), "ret": rng.normal(0, 1, days),
            "high": np.abs(rng.normal(0, 1, days)), "low": np.abs(rng.normal(0, 1, days)),
            "volume": rng.lognormal(0, 0.4, days)}


def _build(d: dict, suspended: set[int], drift: np.ndarray) -> list[tuple[int, ...] | None]:
    """依隨機數產生 K 棒；drift 是每天額外加在收盤報酬（對數）上的幅度。"""
    vol, prev = d["vol"], d["first"]
    bars: list[tuple[int, ...] | None] = []
    for i in range(len(drift)):
        if i in suspended:
            bars.append(None)
            continue
        down, up = limits(prev)
        draw = d["limit"][i]
        if draw < LIMIT_OPEN_PROB:
            price = up if draw < LIMIT_OPEN_PROB / 2 else down
            o = h = low = c = price
        else:
            o = _clamp(_near_tick(prev * math.exp(d["gap"][i] * vol * 0.3)), down, up)
            c = _clamp(_near_tick(prev * math.exp(d["ret"][i] * vol + drift[i])), down, up)
            h = _clamp(_near_tick(max(o, c) * (1 + d["high"][i] * vol * 0.5)), max(o, c), up)
            low = _clamp(_near_tick(min(o, c) * (1 - d["low"][i] * vol * 0.5)), down, min(o, c))
        move = abs(c / prev - 1)
        volume = max(1000, int(d["base_volume"] * d["volume"][i] * (1 + 20 * move)) // 1000 * 1000)
        bars.append((o, h, low, c, volume))
        prev = c
    return bars


def _plant(d: dict, suspended: set[int], bars: list) -> list:
    """technical-v1 通過後的 PLANT_DAYS 個交易日，每天收盤多漲 PLANT_DRIFT；其餘日子平均扣回，一直持有仍是隨機漫步。

    加了漲幅之後訊號會跟著變，所以用新價格重算訊號、重新加，最多 PLANT_PASSES 次；
    最後少數訊號後面可能沒有加到，回測要能在這種「大致對齊」的資料上抓到規律。
    """
    rows = [i for i, bar in enumerate(bars) if bar is not None]
    drift = np.zeros(len(bars))
    for _ in range(PLANT_PASSES):
        df = pd.DataFrame([bars[i] for i in rows], columns=["open", "high", "low", "close", "volume"], dtype="float64")
        hits = np.flatnonzero(evaluate(df, TECHNICAL_V1).to_numpy())
        boost = np.zeros(len(bars))
        for k in hits:
            boost[rows[k + 1: k + 1 + PLANT_DAYS]] = PLANT_DRIFT
        new = boost - boost[rows].mean()
        new[[i for i in range(len(bars)) if bars[i] is None]] = 0
        if np.array_equal(new, drift):
            break
        drift = new
        bars = _build(d, suspended, drift)
    return bars


def simulate(rng: np.random.Generator, days: int, suspended: set[int],
             plant: bool = False) -> list[tuple[int, ...] | None]:
    """每天一列 (open, high, low, close, volume)，停牌日是 None。價格單位 0.01 元，量單位股。"""
    d = _draws(rng, days)
    bars = _build(d, suspended, np.zeros(days))
    return _plant(d, suspended, bars) if plant else bars


def _suspended_days(rng: np.random.Generator, days: int) -> set[int]:
    out: set[int] = set()
    if days < 100 + SUSPEND_DAYS[1] * 2:  # 期間太短就不停牌
        return out
    for _ in range(SUSPENSIONS):
        length = int(rng.integers(SUSPEND_DAYS[0], SUSPEND_DAYS[1] + 1))
        first = int(rng.integers(100, days - length))  # 開頭留 100 天，指標才有暖身資料
        out.update(range(first, first + length))
    return out


def generate(out: Path, *, seed: int = 42, stocks: int = 50,
             start: date = date(2016, 1, 1), end: date = date(2025, 12, 31), plant: bool = False) -> dict:
    """產生假資料庫（既有檔案整個覆蓋），回傳摘要。拒絕寫到真正的 market.db。"""
    out = Path(out)
    if out.resolve() == Path(market_db.DB_PATH).resolve():
        raise ValueError(f"拒絕覆蓋真正的資料庫 {out}")
    if start >= end:
        raise ValueError("start 必須早於 end")
    for suffix in ("", "-wal", "-shm"):
        Path(f"{out}{suffix}").unlink(missing_ok=True)
    out.parent.mkdir(parents=True, exist_ok=True)

    rng = np.random.default_rng(seed)
    days = trading_days(start, end)
    codes = tickers(stocks)
    rows = 0
    with closing(sqlite3.connect(out)) as conn, conn:
        conn.executescript(market_db._SCHEMA)
        for ticker, market in codes:
            conn.execute(
                "INSERT INTO securities(ticker, name, isin, market, sec_type, industry, isin_listed_on, active,"
                " first_seen_on, last_seen_on, source, fetched_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (ticker, f"測試股{ticker}", None, market, "股票", "測試", start.isoformat(), 1,
                 start.isoformat(), end.isoformat(), SOURCE, FETCHED_AT))
            bars = simulate(rng, len(days), _suspended_days(rng, len(days)), plant)
            raw, adjusted = [], []
            for day, bar in zip(days, bars, strict=True):
                if bar is None:
                    continue
                o, h, low, c, volume = bar
                adjusted.append((ticker, day.isoformat(), o, h, low, c, volume))
                raw.append((ticker, day.isoformat(), o, h, low, c, volume, volume * c // 100,
                            max(1, volume // 2000), SOURCE, FETCHED_AT))
            conn.executemany("INSERT INTO daily_prices_adjusted VALUES (?,?,?,?,?,?,?)", adjusted)
            conn.executemany(
                "INSERT INTO daily_prices_raw(ticker, trade_date, open_cents, high_cents, low_cents, close_cents,"
                " volume_shares, turnover_twd, trades, source, fetched_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)", raw)
            rows += len(adjusted)
        conn.execute("INSERT INTO fetch_log(source, endpoint, started_at, finished_at, status, row_count, error)"
                     " VALUES (?,?,?,?,?,?,?)",
                     (SOURCE, f"fake_data?seed={seed}&stocks={stocks}&plant={int(plant)}", FETCHED_AT, FETCHED_AT, "ok", rows, None))
    return {"out": str(out), "seed": seed, "plant": plant, "stocks": len(codes), "days": len(days),
            "start": days[0].isoformat(), "end": days[-1].isoformat(), "rows": rows}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m backend.backtest.fake_data", description="產生回測用假資料庫")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--stocks", type=int, default=50)
    parser.add_argument("--start", type=date.fromisoformat, default=date(2016, 1, 1))
    parser.add_argument("--end", type=date.fromisoformat, default=date(2025, 12, 31))
    parser.add_argument("--plant", action="store_true", help="埋規律：technical-v1 通過後幾天多漲")
    args = parser.parse_args(argv)
    if args.stocks < 1:
        parser.error("--stocks 至少 1")
    try:
        summary = generate(args.out, seed=args.seed, stocks=args.stocks, start=args.start, end=args.end,
                           plant=args.plant)
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
