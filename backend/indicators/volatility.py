"""波動類指標：ATR。"""

import pandas as pd
import talib


def atr(high: pd.Series, low: pd.Series, close: pd.Series, window: int = 14) -> pd.Series:
    """ATR（Wilder's smoothing）；資料不足 window+1 根時為 NaN。"""
    return talib.ATR(high, low, close, window)
