"""策略積木：手算小資料、邊界、和網站 technical-v1 逐日一致。"""
import json
from datetime import date

import numpy as np
import pandas as pd
import pytest

from backend.backtest import data, fake_data
from backend.screening.technical import evaluate_technical
from backend.strategies import blocks
from backend.strategies.presets import TECHNICAL_V1


def candles(close, volume=None):
    close = [float(c) for c in close]
    index = pd.date_range("2024-01-01", periods=len(close), freq="B")
    return pd.DataFrame({"open": close, "high": close, "low": close, "close": close,
                         "volume": volume or [1000.0] * len(close)}, index=index)


def flags(series):
    return [bool(v) for v in series]


def test_close_above_and_below_ma_treat_equal_and_missing_as_false():
    df = candles([1, 2, 3, 4, 5])
    assert flags(blocks.compute(df, "close_above_ma", {"window": 3})) == [False, False, True, True, True]
    assert flags(blocks.compute(df, "close_below_ma", {"window": 3})) == [False] * 5
    flat = candles([3, 3, 3, 3])
    assert not blocks.compute(flat, "close_above_ma", {"window": 3}).any()
    assert not blocks.compute(flat, "close_below_ma", {"window": 3}).any()


def test_ma_above_ma():
    df = candles([3, 2, 1, 2, 3, 4])  # SMA2 1.5 vs SMA3 1.67 在第 4 根不成立
    assert flags(blocks.compute(df, "ma_above_ma", {"fast": 2, "slow": 3})) == [False] * 4 + [True, True]


def test_cross_only_counts_the_bar_it_happens_and_needs_values():
    line = pd.Series([0.0, 1, 2, 3, 1, 2])
    signal = pd.Series([1.0] * 6)
    # 第 2 根等於訊號線不算；第 3 根剛穿過；之後持續在上不算；第 6 根再穿過
    assert flags(blocks._cross_up(line, signal)) == [False, False, True, False, False, True]
    assert flags(blocks._cross_up(pd.Series([np.nan, 2.0]), pd.Series([1.0, 1.0]))) == [False, False]


def test_k_and_kd_blocks_use_kd(monkeypatch):
    df = candles([1, 2, 3, 4])
    monkeypatch.setattr(blocks, "kd", lambda h, low, c: (pd.Series([np.nan, 20, 80, 79.9], index=c.index),
                                                         pd.Series([np.nan, 30, 50, 85], index=c.index)))
    assert flags(blocks.compute(df, "k_below", {"value": 80})) == [False, True, False, True]
    assert flags(blocks.compute(df, "kd_cross_up")) == [False, False, True, False]


def test_rsi_between_is_inclusive():
    df = candles(list(range(1, 21)))  # 一路上漲，RSI = 100
    assert flags(blocks.compute(df, "rsi_between", {"window": 14, "low": 40, "high": 100})) == [False] * 14 + [True] * 6
    assert not blocks.compute(df, "rsi_between", {"window": 14, "low": 40, "high": 99.9}).any()


def test_macd_above_zero():
    df = candles([10.0] * 5 + [11, 12, 13])
    assert flags(blocks.compute(df, "macd_above_zero")) == [False] * 5 + [True] * 3


def test_volume_ratio_excludes_today_and_needs_a_baseline():
    df = candles([1.0] * 7, volume=[100.0] * 5 + [150, 200])
    # 第 6 根 150/100 = 1.5 不算；第 7 根 200 / 平均(100×4, 150) = 1.82
    assert flags(blocks.compute(df, "volume_ratio_above", {"window": 5, "ratio": 1.5})) == [False] * 6 + [True]
    zero = candles([1.0] * 6, volume=[0.0] * 5 + [10])
    assert not blocks.compute(zero, "volume_ratio_above").any()


def test_condition_tree():
    df = candles([1, 2, 3, 4, 5])
    above = {"block": "close_above_ma", "window": 3}
    below = {"block": "close_below_ma", "window": 3}
    assert flags(blocks.evaluate(df, {"all": [above, {"not": below}]})) == [False, False, True, True, True]
    assert flags(blocks.evaluate(df, {"any": [below, {"not": above}]})) == [True, True, False, False, False]


def test_position_blocks_cannot_be_computed_as_signals():
    with pytest.raises(ValueError, match="position"):
        blocks.compute(candles([1, 2]), "max_hold_days", {"days": 3})


def test_list_and_describe():
    listed = blocks.list_blocks()
    json.dumps(listed, ensure_ascii=False)
    assert len(listed) == 11
    assert {b["name"] for b in listed if b["kind"] == "position"} == {"max_hold_days"}
    assert all(b["describe"] and b["category"] for b in listed)
    assert blocks.describe("ma_above_ma", {"fast": 5}) == "5 日均線在 60 日均線之上"
    assert blocks.describe("rsi_between", {"low": 30.0, "high": 72.5}) == "RSI14 介於 30 到 72.5（含邊界）"


@pytest.fixture(scope="module")
def fake_bars(tmp_path_factory):
    path = tmp_path_factory.mktemp("blocks") / "fake.db"
    fake_data.generate(path, seed=3, stocks=3, start=date(2020, 1, 1), end=date(2020, 12, 31))
    tickers = list(data.known_tickers(path))
    return data.load(tickers, date(2020, 1, 1), date(2020, 12, 31), path).bars


def test_technical_v1_blocks_match_the_website_scan_every_day(fake_bars):
    rule_nodes = {
        "trend": {"all": TECHNICAL_V1["all"][:2]},
        "macd": TECHNICAL_V1["all"][2],
        "momentum": TECHNICAL_V1["all"][3],
        "volume": TECHNICAL_V1["all"][4],
        "pattern": {"block": "bullish_pattern"},
    }
    compared = passed = 0
    for df in fake_bars.values():
        combined = blocks.evaluate(df, TECHNICAL_V1)
        rules = {key: blocks.evaluate(df, node) for key, node in rule_nodes.items()}
        for i in range(59, len(df)):
            result = evaluate_technical(df.iloc[: i + 1])
            if result["status"] != "evaluated":
                continue
            compared += 1
            passed += result["passed"]
            assert bool(combined.iloc[i]) == result["passed"], df.index[i]
            for rule in result["rules"]:
                assert bool(rules[rule["id"]].iloc[i]) == rule["passed"], (df.index[i], rule["id"])
    assert compared > 500 and passed > 5
