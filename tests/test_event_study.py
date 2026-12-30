"""事件研究的時間對齊、可交易條件與判定；用合成資料，不讀資料庫。"""
import numpy as np
import pandas as pd
import pytest

from backend.events import study
from backend.screening.technical import evaluate_technical


def frame(rows, columns="ABCD"):
    return pd.DataFrame(rows, index=[f"2026-01-{i + 1:02d}" for i in range(len(rows))], columns=list(columns), dtype=float)


def test_event_is_only_the_day_a_streak_is_first_reached():
    foreign = frame([[-1], [1], [1], [1], [1], [1], [1], [0], [1]], "A")
    data = {"foreign_net": foreign, "trust_net": foreign * 0, "margin_balance": foreign * np.nan}
    events = study.signals(data)
    assert list(events["foreign_streak"].index[events["foreign_streak"]["A"]]) == ["2026-01-06"]
    data["trust_net"] = foreign
    events = study.signals(data)
    assert list(events["trust_streak"].index[events["trust_streak"]["A"]]) == ["2026-01-04"]
    assert list(events["both_buying"].index[events["both_buying"]["A"]]) == ["2026-01-02", "2026-01-09"]


def test_missing_days_never_count_as_buying():
    foreign = frame([[-1], [1], [1], [np.nan], [1], [1], [1], [1]], "A")
    events = study.signals({"foreign_net": foreign, "trust_net": foreign, "margin_balance": foreign * np.nan})
    assert not events["trust_streak"]["A"].any()  # 缺的那天可能也在買，不知道是哪天剛滿
    assert list(events["both_buying"].index[events["both_buying"]["A"]]) == ["2026-01-02"]  # 缺一天之後不是「開始」同買


def test_margin_surge_ignores_tiny_balances():
    margin = frame([[1000, 10, 0]] * 6 + [[1101, 400, 600]], "ABC")
    event = study.signals({"foreign_net": margin, "trust_net": margin, "margin_balance": margin})["margin_surge"]
    assert event.sum().to_dict() == {"A": 1, "B": 0, "C": 0}  # 從零開始沒有增幅可言


def test_buys_at_the_next_open_and_skips_what_cannot_be_bought(monkeypatch):
    monkeypatch.setattr(study, "MIN_TURNOVER", 1)
    days = 22
    close = frame([[100.0] * 4 for _ in range(days)])
    opened = close.copy()
    turnover = close * 0 + 10
    turnover["D"] = 0  # 沒有成交量
    opened.iloc[20] = [110, 102, 100, 100]  # A 開盤就漲停
    close.iloc[21] = [120, 107.1, 100, 200]
    result = study.excess_returns({"open": opened, "close": close, "turnover": turnover}, 2).iloc[19]
    assert np.isnan(result["A"]) and np.isnan(result["D"])
    assert result["B"] == pytest.approx(0.025) and result["C"] == pytest.approx(-0.025)  # B 漲 5%，平均 2.5%


def simulate(effect, seed):
    """五年、200 檔的隨機股價；訊號隨機出現，之後 10 天每天多漲 effect。"""
    rng = np.random.default_rng(seed)
    days = pd.bdate_range("2021-12-30", periods=1220).strftime("%Y-%m-%d")
    event = rng.random((1220, 200)) < 0.01
    drift = np.zeros((1220, 200))
    for lag in range(1, 11):
        drift[lag:] += event[:-lag] * effect
    market = rng.normal(0, 0.01, (1220, 1))
    close = pd.DataFrame(100 * np.exp(np.cumsum(rng.normal(0, 0.02, (1220, 200)) + market + drift, axis=0)), index=days)
    data = {"open": close.shift(1).fillna(100), "close": close, "turnover": close * 0 + 1e9}
    return pd.DataFrame(event, index=days), study.excess_returns(data, 10)


def test_a_planted_effect_is_found_and_costs_decide_the_verdict():
    event, excess = simulate(0.002, 1)
    result = study.summarize(event, excess, 1)
    assert result["mean"] == pytest.approx(0.02, abs=0.004) and result["verdict"] == "有效"
    event, excess = simulate(0.0004, 1)
    assert study.summarize(event, excess, 1)["verdict"] in ("有效但不夠付成本", "看不出效果")
    event, excess = simulate(-0.002, 1)
    assert study.summarize(event, excess, -1)["verdict"] == "有效（避開用）"
    assert study.summarize(event, excess, 1)["verdict"] == "和預期相反"


def test_random_signals_are_not_called_effective():
    verdicts = [study.summarize(*simulate(0, seed), 1)["verdict"] for seed in range(10, 22)]
    assert verdicts == ["看不出效果"] * 12


def test_a_suspended_stock_is_sold_when_trading_resumes(monkeypatch):
    monkeypatch.setattr(study, "MIN_TURNOVER", 1)
    close = frame([[100.0, 100.0] for _ in range(24)], "AB")
    opened, turnover = close.copy(), close * 0 + 10
    close.iloc[21:23, 0] = np.nan
    close.iloc[23, 0] = 80
    result = study.excess_returns({"open": opened, "close": close, "turnover": turnover}, 2).iloc[19]
    assert result["A"] == pytest.approx(-0.1)  # 跌 20%，兩檔平均跌 10%


def test_overlapping_months_lower_the_t_value():
    trending = pd.Series([0.01, 0.012, 0.03, 0.032, 0.012, 0.01, 0.03, 0.031])
    independent = trending.mean() / (trending.std(ddof=1) / np.sqrt(len(trending)))
    alternating = pd.Series([0.01, 0.03] * 4)
    assert study._t_value(pd.Series(sorted(trending))) < independent
    assert study._t_value(alternating) == pytest.approx(alternating.mean() / (alternating.std(ddof=1) / np.sqrt(8)))


def random_bars(seed, size=200):
    rng = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(rng.normal(0.001, 0.02, size)))
    opened = close * np.exp(rng.normal(0, 0.01, size))
    return pd.DataFrame({"open": opened, "high": np.maximum(opened, close) * 1.01, "low": np.minimum(opened, close) * 0.99,
                         "close": close, "volume": rng.integers(1000, 5000, size).astype(float)},
                        index=pd.bdate_range("2025-01-01", periods=size))


def test_technical_rules_match_the_screening_page_every_day():
    seen = set()
    for seed in range(4):
        bars = random_bars(seed)
        rules = study.technical_rules(bars)
        for end in range(70, len(bars), 3):
            official = evaluate_technical(bars.iloc[:end + 1])
            assert official["status"] == "evaluated"
            today = rules.iloc[end]
            assert today["known"]
            assert [bool(today[name]) for name in study.RULES] == [rule["passed"] for rule in official["rules"][:4]]
            seen.add(official["passed"])
    assert seen == {True, False}


def test_technical_signals_need_enough_history_and_skip_days_without_trades():
    bars = random_bars(0)
    index = bars.index.strftime("%Y-%m-%d")
    data = {name: pd.DataFrame({"A": column.values, "B": column.values}, index=index) for name, column in bars.items()}
    for name in bars.columns:
        data[name].iloc[150:153, 1] = np.nan
        data[name] = data[name].assign(C=np.nan)
    states = study.technical_states(data)
    assert not states["known"]["A"].iloc[:59].any() and states["known"]["A"].iloc[60:].all()
    assert not states["known"]["B"].iloc[150:153].any() and not states["known"]["C"].any()
    buying = data["close"] * 0 + 1
    events = study.signals({**data, "foreign_net": buying, "trust_net": buying, "margin_balance": buying,
                            "revenue": pd.DataFrame(index=[], columns=["A"], dtype=float)})
    assert not events["revenue_high"].any().any()
    assert set(events) == set(study.SIGNALS)
    assert events["technical"]["A"].any() and (events["technical_chip"] <= events["technical"]).all().all()


def test_revenue_counts_from_the_first_trading_day_after_the_deadline():
    months = pd.period_range("2024-01", "2026-04", freq="M").astype(str)
    revenue = pd.DataFrame(100.0, index=months, columns=["A", "B", "C"])
    revenue.loc["2026-01":"2026-03", "A"] = [105, 120, 125]  # 3 月營收讓連續年增滿 3 個月
    revenue.loc["2026-03", "B"] = 111
    revenue.loc["2025-03", "C"] = np.nan  # 沒有去年同月，不能判斷
    revenue.loc["2026-03", "C"] = 500
    days = pd.bdate_range("2026-01-05", "2026-05-20").strftime("%Y-%m-%d")
    days = days.drop(["2026-04-10"])  # 期限遇休市，順延到 04-13
    chip = pd.DataFrame(0.0, index=days, columns=["A", "B", "C"])
    events = study.signals({"foreign_net": chip, "trust_net": chip, "margin_balance": chip, "revenue": revenue})

    def found(name, ticker):
        return list(days[events[name][ticker]])

    assert found("revenue_3m", "A") == ["2026-04-13"] and found("revenue_3m", "B") == []
    assert found("revenue_strong", "A") == ["2026-03-10"] and found("revenue_strong", "B") == ["2026-04-13"]
    assert found("revenue_strong", "C") == []
    assert found("revenue_high", "A") == ["2026-02-10"]  # 之後連續創高，不重複計
    assert found("revenue_high", "B") == ["2026-04-13"]
