"""動能類指標：RSI / KD。"""

import pandas as pd
import talib


def rsi(close: pd.Series, window: int = 14) -> pd.Series:
    """RSI（Wilder's smoothing，和券商看盤軟體相同）；資料不足一個 window 時為 NaN。"""
    # 股價還沒動過時 RSI 無定義（0/0），TA-Lib 會回 0，看起來像超賣
    return talib.RSI(close, window).where(close.diff().abs().cumsum() > 0)


def kd(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    window: int = 9,
) -> tuple[pd.Series, pd.Series]:
    """台股版 KD（9,3,3）：K = ⅔×前K + ⅓×RSV，D = ⅔×前D + ⅓×K，起始值 50。

    跟 TA-Lib 的 STOCH 不同——後者預設 (5,3,3) 且用簡單平均平滑，算出來會跟台灣券商
    看盤軟體差好幾點。這裡刻意照台灣慣例寫，讓使用者對照券商 App 時數字一致。
    前 window-1 根沒有完整區間，回 NaN。
    """
    lowest = low.rolling(window).min()
    highest = high.rolling(window).max()
    span = highest - lowest
    # 區間內最高＝最低時 RSV 無定義（0/0＝NaN），該根留空；K、D 保留前次有效值，恢復後接著算。
    # 填 50 會在價格沒變時算出假的金叉
    rsv = (close - lowest) / span * 100

    k = [float("nan")] * len(close)
    d = k.copy()
    prev_k = prev_d = 50.0
    for i, value in enumerate(rsv.tolist()):
        if pd.isna(value):
            continue
        prev_k = prev_k * 2 / 3 + value / 3
        prev_d = prev_d * 2 / 3 + prev_k / 3
        k[i] = prev_k
        d[i] = prev_d
    return pd.Series(k, index=close.index, dtype="float64"), pd.Series(d, index=close.index, dtype="float64")
