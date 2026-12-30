"""動能類指標：RSI / KD。"""

import pandas as pd

from .smoothing import wilder


def rsi(close: pd.Series, window: int = 14) -> pd.Series:
    """RSI，用 Wilder's smoothing（TA-Lib、TradingView、券商看盤軟體的標準算法）。

    種子＝前 window 根漲跌幅的簡單平均，之後遞迴平滑（等價於 alpha=1/window 的 EMA）。
    用簡單移動平均算出來的數字會跟看盤軟體差 2～5，使用者對照時會以為系統算錯。
    資料不足一個 window 時整段回 NaN，由呼叫端決定怎麼呈現。
    """
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = (-delta).clip(lower=0)

    if len(close) <= window:
        return pd.Series(index=close.index, dtype="float64")

    rs = wilder(gain, window) / wilder(loss, window)
    # 全段沒下跌時 avg_loss=0 → rs=inf → RSI=100，是定義上的正確值
    return 100 - 100 / (1 + rs)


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
