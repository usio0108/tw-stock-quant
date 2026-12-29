"""量能類指標：均量線 / 量比。"""

import pandas as pd


def volume_sma(volume: pd.Series, window: int) -> pd.Series:
    return volume.rolling(window).mean()


def volume_ratio(volume: pd.Series, window: int = 5) -> float | None:
    """最新一根成交量 ÷ 前 window 根平均量（不含最新那根）。

    前面不足 window 根，或平均為 0（停牌）時沒有比較基準，回 None。
    """
    if len(volume) <= window:
        return None
    avg = float(volume.iloc[-window - 1 : -1].mean())
    return float(volume.iloc[-1]) / avg if avg > 0 else None
