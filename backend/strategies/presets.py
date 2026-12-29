"""常用的條件組合。"""

# 網站技術掃描 technical-v1 的四個必要條件（見 docs/reference/technical-screening.md），K 線型態是加分項不在內
TECHNICAL_V1 = {"all": [
    {"block": "close_above_ma", "window": 20},
    {"block": "ma_above_ma", "fast": 20, "slow": 60},
    {"any": [{"block": "macd_above_zero"}, {"block": "macd_cross_up"}]},
    {"any": [
        {"block": "rsi_between", "window": 14, "low": 40, "high": 70},
        {"all": [{"block": "kd_cross_up"}, {"block": "k_below", "value": 80}]},
    ]},
    {"block": "volume_ratio_above", "window": 5, "ratio": 1.5},
]}

# Phase 3 驗收用的範例策略：technical-v1 進場、跌破月線出場（2026-12-29 定案）
TECHNICAL_V1_MA20_EXIT = {
    "name": "technical-v1 跌破月線出場",
    "universe": ["2330"],
    "period": {"start": "2020-01-01", "end": "2025-12-31"},
    "entry": TECHNICAL_V1,
    "exit": [{"block": "close_below_ma", "window": 20}],
    "sizing": {"type": "all_in", "capital": 1_000_000},
    "execution": {"fill": "next_open"},
}
