import numpy as np
import pandas as pd
import pytest

from backend.indicators.momentum import kd, rsi
from backend.indicators.trend import crossover


def test_rsi_hand_computed():
    # 種子：漲 2、跌 1 → 平均漲 1、跌 0.5 → RSI 66.67；再漲 1 → 平均漲 1、跌 0.25 → RSI 80
    out = rsi(pd.Series([10.0, 12.0, 11.0, 12.0]), 2)
    assert out.iloc[:2].isna().all()
    np.testing.assert_allclose(out.iloc[2:], [200 / 3, 80.0])


def test_rsi_is_missing_until_the_price_moves():
    out = rsi(pd.Series([100.0] * 30 + [101.0]), 14)
    assert out.iloc[:30].isna().all() and out.iloc[30] == 100.0


def test_rsi_too_short_is_all_nan():
    assert rsi(pd.Series([1.0, 2.0, 3.0]), 14).isna().all()


def test_rsi_all_up_is_100():
    out = rsi(pd.Series(np.arange(1.0, 31.0)), 14)
    assert out.iloc[-1] == 100.0


def test_kd_hand_computed():
    # 9 根全部同一區間 high=110 low=90，close 第 9 根=100 → RSV=50，K/D 從 50 起算保持 50；
    # 第 10 根 close=110（區間頂）→ RSV=100 → K = 50*2/3 + 100/3 = 66.67，D = 50*2/3 + 66.67/3 = 55.56
    high = pd.Series([110.0] * 10)
    low = pd.Series([90.0] * 10)
    close = pd.Series([100.0] * 9 + [110.0])
    k, d = kd(high, low, close, window=9)
    assert k.iloc[:8].isna().all()
    assert k.iloc[8] == 50.0 and d.iloc[8] == 50.0
    assert abs(k.iloc[9] - 66.6667) < 1e-3
    assert abs(d.iloc[9] - 55.5556) < 1e-3


def test_kd_stays_in_range(ohlcv):
    k, d = kd(ohlcv["high"], ohlcv["low"], ohlcv["close"])
    assert k.dropna().between(0, 100).all()
    assert d.dropna().between(0, 100).all()


def test_kd_is_missing_while_price_is_locked_and_resumes_from_the_last_value():
    price = pd.Series([110.0] * 9 + [100.0] * 9 + [101.0])  # 第 18 根起，近 9 根完全沒波動
    k, d = kd(price, price, price)
    assert k.iloc[:9].isna().all() and pd.isna(k.iloc[17]) and pd.isna(d.iloc[17])
    assert k.iloc[18] == pytest.approx(k.iloc[16] * 2 / 3 + 100 / 3)  # 接著前次有效值算
    assert crossover(k, d) is None  # 相鄰兩根有一根無效，不算交叉


def test_kd_matches_seeded_rma_reference(ohlcv):
    # 獨立向量參考：先補 50 種子，再用 alpha=1/3 遞迴平滑。
    low = ohlcv["low"].rolling(9).min()
    high = ohlcv["high"].rolling(9).max()
    rsv = ((ohlcv["close"] - low) / (high - low) * 100).iloc[8:]
    seeded = pd.concat([pd.Series([50.0]), rsv.reset_index(drop=True)], ignore_index=True)
    expected_k = seeded.ewm(alpha=1/3, adjust=False).mean()
    expected_d = expected_k.ewm(alpha=1/3, adjust=False).mean()
    k, d = kd(ohlcv["high"], ohlcv["low"], ohlcv["close"])
    np.testing.assert_allclose(k.iloc[8:], expected_k.iloc[1:], atol=1e-10)
    np.testing.assert_allclose(d.iloc[8:], expected_d.iloc[1:], atol=1e-10)
