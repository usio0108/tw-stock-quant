"""趨勢類指標：SMA / EMA / MACD。"""

import math

import pandas as pd


def sma(series: pd.Series, window: int) -> pd.Series:
    return series.rolling(window).mean()


def ema(series: pd.Series, span: int) -> pd.Series:
    return series.ewm(span=span, adjust=False).mean()


def macd(
    close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9
) -> tuple[pd.Series, pd.Series, pd.Series]:
    """回傳 (macd_line, signal_line, histogram)。"""
    line = ema(close, fast) - ema(close, slow)
    sig = ema(line, signal)
    return line, sig, line - sig


def crossover(line: pd.Series, signal: pd.Series) -> str | None:
    """最後一根剛發生的交叉："golden"／"dead"／"none"；最後兩根有任何無效值時回 None。"""
    pairs = [*line.iloc[-2:], *signal.iloc[-2:]]
    if len(pairs) < 4 or not all(math.isfinite(value) for value in pairs):
        return None
    before, now, signal_before, signal_now = pairs
    if before <= signal_before and now > signal_now:
        return "golden"
    if before >= signal_before and now < signal_now:
        return "dead"
    return "none"
