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
