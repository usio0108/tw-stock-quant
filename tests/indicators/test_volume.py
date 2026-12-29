import pandas as pd

from backend.indicators.volume import volume_ratio


def test_volume_ratio_excludes_latest_bar():
    # 前 5 根平均 100，最新 150 → 1.5
    assert volume_ratio(pd.Series([100.0] * 5 + [150.0])) == 1.5


def test_volume_ratio_without_a_baseline_is_missing():
    assert volume_ratio(pd.Series([100.0] * 5)) is None  # 前面不足 5 根
    assert volume_ratio(pd.Series([0.0] * 5 + [100.0])) is None  # 前 5 根都沒成交
    assert volume_ratio(pd.Series([100.0] * 5 + [0.0])) == 0  # 當根零量是有效的 0
