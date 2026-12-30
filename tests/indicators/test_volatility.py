import numpy as np
import pandas as pd

from backend.indicators.volatility import atr


def test_atr_hand_computed():
    # 真實波幅 2、4（跳空，用前收盤算）→ 種子 3；下一根 5 → (3 + 5) / 2 = 4
    high, low, close = pd.Series([11.0, 12.0, 15.0, 15.0]), pd.Series([9.0, 10.0, 13.0, 10.0]), pd.Series([10.0, 11.0, 14.0, 12.0])
    out = atr(high, low, close, 2)
    assert out.iloc[:2].isna().all()
    np.testing.assert_allclose(out.iloc[2:], [3.0, 4.0])


def test_atr_too_short_is_all_nan():
    s = pd.Series([1.0] * 10)
    assert atr(s + 1, s, s, 14).isna().all()


def test_empty_input_returns_empty_indicators():
    from backend.indicators import add_indicators

    empty = pd.Series(dtype=float)
    assert atr(empty, empty, empty).empty
    frame = pd.DataFrame(columns=["open", "high", "low", "close", "volume"], dtype=float)
    assert add_indicators(frame).empty
