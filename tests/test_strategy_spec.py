"""策略規格：每種錯誤都擋得下並指出欄位、範例規格通過、白話描述逐字相同。"""
import copy

import pytest

from backend.strategies.presets import TECHNICAL_V1_MA20_EXIT
from backend.strategies.spec import SpecError, describe_strategy, validate_strategy


def spec(**changes):
    out = copy.deepcopy(TECHNICAL_V1_MA20_EXIT)
    out.update(changes)
    return out


def errors_of(bad, tickers=None):
    with pytest.raises(SpecError) as caught:
        validate_strategy(bad, tickers)
    return {e["path"]: e["message"] for e in caught.value.errors}


def test_example_strategy_is_valid_and_unchanged():
    assert validate_strategy(spec(), {"2330"}) == TECHNICAL_V1_MA20_EXIT


def test_defaults_are_filled_in():
    minimal = {"name": "x", "universe": ["2330"], "period": {"start": "2020-01-01", "end": "2021-01-01"},
               "entry": {"block": "close_above_ma"}, "exit": [{"block": "max_hold_days"}]}
    out = validate_strategy(minimal)
    assert out["entry"] == {"block": "close_above_ma", "window": 20}
    assert out["exit"] == [{"block": "max_hold_days", "days": 20}]
    assert out["sizing"] == {"type": "all_in", "capital": 1_000_000}
    assert out["execution"] == {"fill": "next_open"}


def test_integral_floats_become_ints():
    out = validate_strategy(spec(exit=[{"block": "close_below_ma", "window": 10.0}]))
    assert out["exit"][0]["window"] == 10 and isinstance(out["exit"][0]["window"], int)


@pytest.mark.parametrize("bad, path, words", [
    (spec(entry={"block": "golden_cross"}), "entry.block", "沒有「golden_cross」"),
    (spec(entry={"block": "close_above_ma", "window": "20"}), "entry.window", "必須是數字"),
    (spec(entry={"block": "close_above_ma", "window": True}), "entry.window", "必須是數字"),
    (spec(entry={"block": "close_above_ma", "window": 20.5}), "entry.window", "必須是整數"),
    (spec(entry={"block": "close_above_ma", "window": 1}), "entry.window", "介於 2 到 250"),
    (spec(entry={"all": [{"block": "rsi_between", "low": 120}]}), "entry.all[0].low", "介於 0 到 100"),
    (spec(entry={"block": "ma_above_ma", "fast": 60, "slow": 20}), "entry", "fast 必須小於 slow"),
    (spec(entry={"block": "rsi_between", "low": 70, "high": 40}), "entry", "low 不可大於 high"),
    (spec(entry={"block": "close_above_ma", "days": 5}), "entry.days", "沒有參數 days"),
    (spec(entry={"block": "max_hold_days", "days": 5}), "entry.block", "只能用在出場"),
    (spec(entry={"any": [{"not": {"block": "max_hold_days"}}]}), "entry.any[0].not.block", "只能用在出場"),
    (spec(exit=[{"any": [{"block": "max_hold_days"}]}]), "exit[0].any[0].block", "單獨放在 exit 清單"),
    (spec(entry={"all": []}), "entry.all", "至少一個條件"),
    (spec(entry={"all": [], "any": []}), "entry", "剛好是"),
    (spec(entry="close_above_ma"), "entry", "必須是物件"),
    (spec(exit=[]), "exit", "至少一個出場條件"),
    (spec(period={"start": "2025-01-01", "end": "2020-01-01"}), "period", "必須早於"),
    (spec(period={"start": "2025/01/01", "end": "2026-01-01"}), "period.start", "YYYY-MM-DD"),
    (spec(period={"start": "2025-01-01"}), "period", "start"),
    (spec(universe=["2330", "2317"]), "universe", "只能回測 1 檔"),
    (spec(universe="2330"), "universe", "股票代號清單"),
    (spec(sizing={"type": "equal_weight"}), "sizing", "all_in"),
    (spec(sizing={"type": "all_in", "capital": 100}), "sizing.capital", "介於"),
    (spec(execution={"fill": "close"}), "execution", "next_open"),
    (spec(stop_loss=0.1), "stop_loss", "不認得的欄位"),
])
def test_each_mistake_is_reported_at_its_field(bad, path, words):
    found = errors_of(bad)
    assert path in found, found
    assert words in found[path]


def test_missing_fields_and_unknown_tickers():
    bad = spec()
    del bad["entry"], bad["name"]
    found = errors_of(bad)
    assert found["entry"] == found["name"] == "缺少必要欄位"
    assert "9999" in errors_of(spec(universe=["9999"]), {"2330"})["universe"]


def test_all_errors_are_reported_at_once():
    found = errors_of(spec(entry={"block": "nope"}, exit=[{"block": "close_below_ma", "window": 0}]))
    assert set(found) == {"entry.block", "exit[0].window"}


def test_describe_example_strategy():
    assert describe_strategy(validate_strategy(spec())) == "\n".join([
        "策略：technical-v1 跌破月線出場",
        "股票：2330",
        "期間：2020-01-01 至 2025-12-31",
        "進場（全部成立才買）：",
        "  1. 收盤站上 20 日均線",
        "  2. 20 日均線在 60 日均線之上",
        "  3. MACD 線大於 0，或MACD 線剛向上穿過訊號線",
        "  4. RSI14 介於 40 到 70，或（K 剛向上穿過 D，且K 值小於 80）",
        "  5. 成交量大於前 5 日均量的 1.5 倍",
        "出場（任一成立就賣）：",
        "  1. 收盤跌破 20 日均線",
        "資金：100 萬元，空手時用全部資金買進整張，持股中不加碼",
        "成交：收盤後判斷，隔天開盤成交；開盤漲停買不到、跌停賣不掉，順延到下一個交易日",
        "成本：手續費買賣各 0.1425%，賣出證交稅 0.3%",
    ])


def test_describe_single_and_negated_conditions():
    text = describe_strategy(validate_strategy(spec(
        entry={"not": {"block": "close_below_ma", "window": 60}},
        exit=[{"block": "max_hold_days", "days": 10}, {"any": [{"block": "kd_cross_up"}]}])))
    assert "進場：不是「收盤跌破 60 日均線」" in text
    assert "  1. 持有滿 10 個交易日\n  2. K 剛向上穿過 D" in text
