"""回測引擎：手算對帳、漲跌停與停牌順延、出場原因、不偷看未來、結果格式與警告、CLI。"""
import json
from datetime import date

import pandas as pd
import pytest

from backend.backtest import __main__ as cli
from backend.backtest import data, engine, fake_data, report, tools
from backend.strategies.presets import TECHNICAL_V1_MA20_EXIT
from backend.strategies.spec import validate_strategy

ABOVE = {"block": "close_above_ma", "window": 2}
BELOW = {"block": "close_below_ma", "window": 2}


def market(rows, start="2024-01-02", fake=True):
    """rows：(日期, 開, 收) 或 (日期, 開, 高, 低, 收)；第一列之前的日期是暖身資料。"""
    frame = pd.DataFrame(
        [(r[1], max(r[1:]), min(r[1:]), r[-1], 1000.0) for r in rows],
        index=pd.DatetimeIndex([r[0] for r in rows]), columns=data.COLUMNS, dtype="float64")
    return data.MarketData(bars={"2330": frame}, db_path=":test:", start=date.fromisoformat(start),
                           end=frame.index[-1].date(), fake=fake, names={"2330": "測試"})


def strategy(entry=ABOVE, exit_=(BELOW,), capital=100_000, start="2024-01-02", end="2024-12-31"):
    return validate_strategy({"name": "t", "universe": ["2330"], "period": {"start": start, "end": end},
                              "entry": entry, "exit": list(exit_), "sizing": {"type": "all_in", "capital": capital}})


# 手算情境（收盤站上 2 日均線買、跌破賣，資金 10 萬）：
# 01-03 收 11 站上 → 01-04 開盤 12 買 8 張（96,000＋手續費 136）
# 01-05 收 11 跌破 → 01-08 開盤 10 賣（80,000－手續費 114－證交稅 240）
# 01-09 收 11 站上 → 01-10 開盤一字漲停 12.1 買不到 → 01-11 開盤 12 買 6 張（72,000＋102）
# 01-12 收 13，期末仍持股
SCENARIO = [
    ("2024-01-01", 10, 10),  # 暖身
    ("2024-01-02", 10, 10),
    ("2024-01-03", 10, 11),
    ("2024-01-04", 12, 12),
    ("2024-01-05", 12, 11),
    ("2024-01-08", 10, 10),
    ("2024-01-09", 10, 11),
    ("2024-01-10", 12.1, 12.1),
    ("2024-01-11", 12, 12.5),
    ("2024-01-12", 12.5, 13),
]


def test_hand_calculated_trades_costs_and_cash():
    raw = engine.run(strategy(), market(SCENARIO))
    (trade,) = raw["trades"]
    assert trade | {"exit_reasons": None} == {
        "ticker": "2330", "entry_signal_date": "2024-01-03", "entry_date": "2024-01-04", "entry_price": 12.0,
        "shares": 8000, "exit_signal_date": "2024-01-05", "exit_date": "2024-01-08", "exit_price": 10.0,
        "costs": 136 + 114 + 240, "pnl": -16490.0, "return": -16490 / 96136, "gross_return": 10 / 12 - 1,
        "bars_held": 2, "exit_reasons": None}
    assert trade["exit_reasons"] == [{"block": "close_below_ma", "label": "收盤跌破 2 日均線"}]
    assert raw["open_positions"] == [{"ticker": "2330", "entry_date": "2024-01-11", "entry_price": 12.0,
                                      "shares": 6000, "last_close": 13.0, "bars_held": 2,
                                      "unrealized": 6000 * 1.0 - 102}]
    assert raw["deferred"] == {"limit": 1, "suspended": 0}
    cash_after = 100_000 - 96_136 + 80_000 - 354 - 72_102
    assert raw["equity"][-1] == {"date": "2024-01-12", "cash": cash_after, "equity": cash_after + 6000 * 13}
    assert [row["equity"] for row in raw["equity"][:3]] == [100_000, 100_000, 100_000 - 96_136 + 96_000]


def test_final_equity_is_capital_plus_realized_and_unrealized_pnl():
    raw = engine.run(strategy(), market(SCENARIO))
    realized = sum(t["pnl"] for t in raw["trades"])
    unrealized = sum(p["unrealized"] for p in raw["open_positions"])
    assert raw["equity"][-1]["equity"] == pytest.approx(100_000 + realized + unrealized)


def test_buy_and_hold_benchmark():
    curve = engine.buy_and_hold(market(SCENARIO), "2330", 100_000)
    # 01-02 開盤 10 買 9 張（90,000＋128）
    assert curve[0] == {"date": "2024-01-02", "equity": 100_000 - 90_128 + 90_000}
    assert curve[-1] == {"date": "2024-01-12", "equity": 100_000 - 90_128 + 117_000}


def test_limit_down_open_and_suspension_defer_the_sell():
    rows = [
        ("2024-01-01", 10, 10),
        ("2024-01-02", 10, 11),  # 站上 → 隔天買
        ("2024-01-03", 11, 11),
        ("2024-01-04", 11, 10),  # 跌破 → 隔天賣
        ("2024-01-05", 9, 9),    # 開盤跌停賣不掉
        # 01-08 停牌，沒有 K 棒
        ("2024-01-09", 8.5, 8.8),
    ]
    raw = engine.run(strategy(start="2024-01-02"), market(rows))
    (trade,) = raw["trades"]
    assert (trade["exit_signal_date"], trade["exit_date"], trade["exit_price"]) == ("2024-01-04", "2024-01-09", 8.5)
    assert raw["deferred"] == {"limit": 1, "suspended": 0}  # 停牌那天整個市場都沒有 K 棒，不算順延


def test_suspension_of_one_ticker_counts_as_deferred():
    rows = [("2024-01-01", 10, 10), ("2024-01-02", 10, 11), ("2024-01-04", 11, 11)]
    m = market(rows)
    # 2317 價格不動、不會有訊號，只是讓 01-03 成為交易日；2330 那天停牌
    m.bars["2317"] = market([(d, 10, 10) for d in ["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04"]]).bars["2330"]
    spec = strategy()
    spec["universe"] = ["2330", "2317"]  # 引擎本身不限檔數
    raw = engine.run(spec, m)
    assert raw["deferred"]["suspended"] == 1
    assert [(p["ticker"], p["entry_date"]) for p in raw["open_positions"]] == [("2330", "2024-01-04")]


def test_max_hold_days_and_multiple_exit_reasons():
    rows = [("2024-01-01", 10, 10), ("2024-01-02", 10, 11)] + [
        (f"2024-01-{d:02d}", 11 + i, 11.5 + i) for i, d in enumerate([3, 4, 5, 8])] + [("2024-01-09", 14, 12)]
    spec = strategy(exit_=(BELOW, {"block": "max_hold_days", "days": 3}))
    raw = engine.run(spec, market(rows))
    trade = raw["trades"][0]
    # 01-03 買進當天算第 1 天，01-05 收盤滿 3 天 → 01-08 賣
    assert (trade["entry_date"], trade["exit_signal_date"], trade["exit_date"]) == ("2024-01-03", "2024-01-05", "2024-01-08")
    assert [r["block"] for r in trade["exit_reasons"]] == ["max_hold_days"]
    spec = strategy(exit_=(BELOW, {"block": "max_hold_days", "days": 1}))
    rows[4] = ("2024-01-05", 13, 9)  # 01-05 同時跌破均線
    raw = engine.run(spec, market(rows))
    assert [r["block"] for r in raw["trades"][1]["exit_reasons"]] == ["close_below_ma", "max_hold_days"]


def test_not_enough_cash_for_one_lot_means_no_trade():
    rows = [("2024-01-01", 10, 10), ("2024-01-02", 10, 11), ("2024-01-03", 12, 12)]  # 一張 12,000 元
    raw = engine.run(strategy(capital=11_000), market(rows))
    assert raw["trades"] == [] and raw["open_positions"] == []
    assert raw["unaffordable"] == ["2024-01-02"]
    result = report.backtest(strategy(capital=11_000), market(rows))
    assert result["unaffordable_signals"] == ["2024-01-02"]
    assert "unaffordable" in {w["code"] for w in result["warnings"]}


@pytest.fixture(scope="module")
def fake_db(tmp_path_factory):
    path = tmp_path_factory.mktemp("engine") / "fake.db"
    fake_data.generate(path, seed=11, stocks=3, start=date(2019, 1, 1), end=date(2023, 12, 31))
    return path


def test_no_lookahead_truncating_the_future_changes_nothing_before(fake_db):
    spec = validate_strategy({**TECHNICAL_V1_MA20_EXIT, "period": {"start": "2020-01-01", "end": "2023-12-31"}})
    full = engine.run(spec, data.load(["2330"], date(2020, 1, 1), date(2023, 12, 31), fake_db))
    assert len(full["trades"]) >= 5
    for cut in (date(2021, 3, 15), date(2022, 7, 1), date(2023, 2, 1)):
        part = engine.run({**spec, "period": {"start": "2020-01-01", "end": cut.isoformat()}},
                          data.load(["2330"], date(2020, 1, 1), cut, fake_db))
        assert part["equity"] == full["equity"][: len(part["equity"])]
        assert part["trades"] == [t for t in full["trades"] if t["exit_date"] <= part["equity"][-1]["date"]]


def test_report_format_and_warnings(fake_db):
    result = tools.run_backtest({**TECHNICAL_V1_MA20_EXIT, "period": {"start": "2020-01-01", "end": "2023-12-31"}},
                                fake_db)
    assert result["ok"]
    assert {"spec", "description", "summary", "trades", "equity", "warnings", "data"} <= set(result)
    json.dumps(result, ensure_ascii=False, allow_nan=False)
    codes = {w["code"] for w in result["warnings"]}
    assert {"fake_data", "few_trades"} <= codes
    summary = result["summary"]
    assert summary["trades"] == len(result["trades"])
    assert summary["final_equity"] == result["equity"][-1]["equity"]
    assert -1 <= summary["max_drawdown"] <= 0 and 0 <= summary["exposure"] <= 1
    assert result["data"]["fake"] and result["data"]["first_day"] >= "2020-01-01"


def test_warnings_for_open_position_and_real_data():
    m = market(SCENARIO, fake=False)
    result = report.backtest(strategy(), m)
    codes = {w["code"] for w in result["warnings"]}
    assert {"survivorship", "open_position", "deferred_orders", "short_warmup", "few_trades"} <= codes
    assert "fake_data" not in codes


def test_tools_return_errors_instead_of_raising(fake_db):
    result = tools.run_backtest({**TECHNICAL_V1_MA20_EXIT, "universe": ["9999"]}, fake_db)
    assert result["ok"] is False and result["errors"][0]["path"] == "universe"
    assert tools.validate_strategy(TECHNICAL_V1_MA20_EXIT, fake_db)["description"].startswith("策略：")
    assert len(tools.list_blocks()) == 11


def test_example_spec_file_matches_the_preset():
    from pathlib import Path
    path = Path(__file__).parents[1] / "backend/strategies/examples/technical_v1_ma20_exit.json"
    assert json.loads(path.read_text(encoding="utf-8")) == TECHNICAL_V1_MA20_EXIT


def test_cli_run_and_check(fake_db, tmp_path, capsys):
    spec_file = tmp_path / "s.json"
    spec_file.write_text(json.dumps({**TECHNICAL_V1_MA20_EXIT, "period": {"start": "2020-01-01", "end": "2021-12-31"}}),
                         encoding="utf-8")
    out = tmp_path / "result.json"
    assert cli.main(["run", str(spec_file), "--db", str(fake_db), "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "總報酬" in printed and "一直持有" in printed and "假資料" in printed
    assert json.loads(out.read_text(encoding="utf-8"))["ok"]
    spec_file.write_text(json.dumps({**TECHNICAL_V1_MA20_EXIT, "entry": {"block": "nope"}}), encoding="utf-8")
    assert cli.main(["check", str(spec_file), "--db", str(fake_db)]) == 2
    assert "entry.block" in capsys.readouterr().err


def test_cli_explains_missing_or_broken_files_and_accepts_bom(fake_db, tmp_path, capsys):
    assert cli.main(["run", str(tmp_path / "規格.json"), "--db", str(fake_db)]) == 2
    assert cli.EXAMPLE in capsys.readouterr().err
    broken = tmp_path / "broken.json"
    broken.write_text('{"name": ', encoding="utf-8")
    assert cli.main(["check", str(broken), "--db", str(fake_db)]) == 2
    assert "不是有效的 JSON" in capsys.readouterr().err
    bom = tmp_path / "bom.json"  # PowerShell 的 Set-Content -Encoding utf8 會加 BOM
    bom.write_text(json.dumps(TECHNICAL_V1_MA20_EXIT, ensure_ascii=False), encoding="utf-8-sig")
    assert cli.main(["check", str(bom), "--db", str(fake_db)]) == 0
