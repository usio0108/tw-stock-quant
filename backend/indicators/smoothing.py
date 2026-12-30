"""RSI 與 ATR 共用的 Wilder 平滑。"""

import pandas as pd


def wilder(values: pd.Series, window: int) -> pd.Series:
    """種子＝第 1..window 根的平均，之後遞迴平滑；種子之前為 NaN。第 0 根沒有前收盤，不使用。"""
    # 用一般串列跑迴圈：逐格讀寫 Series 會慢數十倍
    raw = values.tolist()
    out = [float("nan")] * len(raw)
    out[window] = values.iloc[1 : window + 1].mean()
    for i in range(window + 1, len(raw)):
        out[i] = (out[i - 1] * (window - 1) + raw[i]) / window
    return pd.Series(out, index=values.index, dtype="float64")
