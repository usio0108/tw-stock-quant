"""策略積木庫：每塊積木是一個可組合的條件，名稱、參數範圍、中文說明、計算都在這裡註冊。

- signal 積木只看行情，進出場都能用；compute(df, **params) 回每天 True／False。
- position 積木要知道買進日期或價格，只能用在出場，由回測引擎逐日判斷。

指標一律用 backend.indicators，和網站的技術掃描、ChatStock 算出同樣的數字。
指標還沒有值的日子（例如前 59 根沒有 SMA60）一律當不成立。交叉沿用 technical-v1：
前一根「線 ≤ 訊號線」、本根「線 > 訊號線」才算，持續在上方不算新交叉。
新增積木：寫計算函式，再加進 BLOCKS。
"""
import operator
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import reduce

import numpy as np
import pandas as pd
import talib

from backend.indicators import kd, macd, rsi, sma
from backend.indicators.pattern import _PATTERNS


@dataclass(frozen=True)
class Param:
    type: type  # int 或 float
    default: int | float
    min: int | float
    max: int | float
    description: str


@dataclass(frozen=True)
class Block:
    name: str
    kind: str  # "signal" | "position"
    category: str
    describe: str  # 中文白話模板，{參數名} 會換成數值
    params: dict[str, Param] = field(default_factory=dict)
    compute: Callable[..., pd.Series] | None = None
    check: Callable[[dict], str | None] | None = None  # 參數之間的關係，錯誤時回中文訊息


def _cross_up(line: pd.Series, signal: pd.Series) -> pd.Series:
    return (line.shift() <= signal.shift()) & (line > signal)


def close_above_ma(df: pd.DataFrame, window: int) -> pd.Series:
    return df["close"] > sma(df["close"], window)


def close_below_ma(df: pd.DataFrame, window: int) -> pd.Series:
    return df["close"] < sma(df["close"], window)


def ma_above_ma(df: pd.DataFrame, fast: int, slow: int) -> pd.Series:
    return sma(df["close"], fast) > sma(df["close"], slow)


def macd_above_zero(df: pd.DataFrame) -> pd.Series:
    return macd(df["close"])[0] > 0


def macd_cross_up(df: pd.DataFrame) -> pd.Series:
    line, signal, _ = macd(df["close"])
    return _cross_up(line, signal)


def rsi_between(df: pd.DataFrame, window: int, low: float, high: float) -> pd.Series:
    value = rsi(df["close"], window)
    return (value >= low) & (value <= high)


def kd_cross_up(df: pd.DataFrame) -> pd.Series:
    k, d = kd(df["high"], df["low"], df["close"])
    return _cross_up(k, d)


def k_below(df: pd.DataFrame, value: float) -> pd.Series:
    return kd(df["high"], df["low"], df["close"])[0] < value


def volume_ratio_above(df: pd.DataFrame, window: int, ratio: float) -> pd.Series:
    baseline = df["volume"].shift().rolling(window).mean()  # 不含本根
    return (baseline > 0) & (df["volume"] / baseline > ratio)


def bullish_pattern(df: pd.DataFrame) -> pd.Series:
    arrays = [df[c].to_numpy(dtype=np.float64) for c in ("open", "high", "low", "close")]
    found = np.zeros(len(df), dtype=bool)
    for fn_name, bull, _ in _PATTERNS:
        if bull:
            found |= getattr(talib, fn_name)(*arrays) > 0
    return pd.Series(found, index=df.index)


def _fast_below_slow(params: dict) -> str | None:
    return None if params["fast"] < params["slow"] else "fast 必須小於 slow"


def _low_not_above_high(params: dict) -> str | None:
    return None if params["low"] <= params["high"] else "low 不可大於 high"


_WINDOW = Param(int, 20, 2, 250, "均線天數")

BLOCKS: dict[str, Block] = {b.name: b for b in [
    Block("close_above_ma", "signal", "均線", "收盤站上 {window} 日均線",
          {"window": _WINDOW}, close_above_ma),
    Block("close_below_ma", "signal", "均線", "收盤跌破 {window} 日均線",
          {"window": _WINDOW}, close_below_ma),
    Block("ma_above_ma", "signal", "均線", "{fast} 日均線在 {slow} 日均線之上",
          {"fast": Param(int, 20, 2, 249, "短均線天數"), "slow": Param(int, 60, 3, 250, "長均線天數")},
          ma_above_ma, _fast_below_slow),
    Block("macd_above_zero", "signal", "MACD", "MACD 線大於 0（12,26,9）", {}, macd_above_zero),
    Block("macd_cross_up", "signal", "MACD", "MACD 線剛向上穿過訊號線（12,26,9）", {}, macd_cross_up),
    Block("rsi_between", "signal", "RSI", "RSI{window} 介於 {low} 到 {high}（含邊界）",
          {"window": Param(int, 14, 2, 100, "RSI 天數"), "low": Param(float, 40, 0, 100, "下限"),
           "high": Param(float, 70, 0, 100, "上限")}, rsi_between, _low_not_above_high),
    Block("kd_cross_up", "signal", "KD", "K 剛向上穿過 D（9,3,3）", {}, kd_cross_up),
    Block("k_below", "signal", "KD", "K 值小於 {value}（9,3,3）",
          {"value": Param(float, 80, 0, 100, "門檻")}, k_below),
    Block("volume_ratio_above", "signal", "成交量", "成交量大於前 {window} 日均量的 {ratio} 倍",
          {"window": Param(int, 5, 1, 60, "均量天數（不含當天）"), "ratio": Param(float, 1.5, 0, 20, "倍數")},
          volume_ratio_above),
    Block("bullish_pattern", "signal", "K 線型態", "當天出現偏多 K 線型態（晨星、錘子線、多頭吞噬）",
          {}, bullish_pattern),
    Block("max_hold_days", "position", "持有", "持有滿 {days} 個交易日",
          {"days": Param(int, 20, 1, 1000, "交易日數")}),
]}


def with_defaults(name: str, params: dict) -> dict:
    """補上沒填的參數預設值（不驗證）。"""
    return {key: params.get(key, p.default) for key, p in BLOCKS[name].params.items()}


def describe(name: str, params: dict) -> str:
    values = {k: (int(v) if float(v).is_integer() else v) for k, v in with_defaults(name, params).items()}
    return BLOCKS[name].describe.format(**values)


def compute(df: pd.DataFrame, name: str, params: dict | None = None) -> pd.Series:
    """signal 積木每天的結果（bool Series，指標沒有值的日子是 False）。"""
    block = BLOCKS[name]
    if block.compute is None:
        raise ValueError(f"{name} 是 position 積木，要由回測引擎逐日判斷")
    return block.compute(df, **with_defaults(name, params or {})).fillna(False).astype(bool)


def evaluate(df: pd.DataFrame, node: dict) -> pd.Series:
    """條件樹每天的結果。node 是 {"all": [...]}、{"any": [...]}、{"not": node} 或 {"block": 名稱, 參數...}；
    呼叫前應先用 backend.strategies.spec 驗證。"""
    if "all" in node:
        return reduce(operator.and_, (evaluate(df, child) for child in node["all"]))
    if "any" in node:
        return reduce(operator.or_, (evaluate(df, child) for child in node["any"]))
    if "not" in node:
        return ~evaluate(df, node["not"])
    params = {k: v for k, v in node.items() if k != "block"}
    return compute(df, node["block"], params)


def list_blocks() -> list[dict]:
    """全部積木的說明，JSON 可序列化；給人看的文件與給 AI 的工具說明都從這裡產生。"""
    return [{"name": b.name, "kind": b.kind, "category": b.category, "describe": b.describe,
             "params": {k: {"type": p.type.__name__, "default": p.default, "min": p.min, "max": p.max,
                            "description": p.description} for k, p in b.params.items()}}
            for b in BLOCKS.values()]
