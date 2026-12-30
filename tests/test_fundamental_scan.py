"""全市場基本面掃描；不連外。"""
from datetime import date, datetime, timedelta, timezone

import pytest

from backend.data import market_db
from backend.data_service import main
from backend.screening import fundamental_scan as scan

ARGS = {"quarter": "2026-09-30", "month": "2026-11-01", "year": 2025, "financial": False, "facts": {}}
FACTS = {"2025": {"long_term_debt": 10, "equity_issued": False}, "2024": {"long_term_debt": 50}}


def report(net, assets=1000, **changes):
    return {"revenue_ytd": net * 5, "gross_profit_ytd": net * 2, "net_income_ytd": net, "parent_net_income_ytd": net,
            "assets": assets, "current_assets": 400, "current_liabilities": 200, "equity": 500,
            "operating_cash_flow_ytd": net + 1, **changes}


def reports():
    """單季淨利都是 40；2025 年各項都比 2024 年好。"""
    return {"2026-09-30": report(120), "2026-06-30": report(80), "2026-03-31": report(40), "2025-12-31": report(160),
            "2025-09-30": report(120), "2025-06-30": report(80),
            "2024-12-31": report(100, gross_profit_ytd=150, current_assets=300), "2023-12-31": report(90)}


def revenues(**changes):
    return {"2026-09": (110, 100), "2026-10": (120, 100), "2026-11": (130, 100), **changes}


def test_all_four_rules_pass():
    result = scan.evaluate(reports(), revenues(), **{**ARGS, "facts": FACTS})
    assert result["status"] == "passed" and result["period"] == "2026-09-30"
    assert result["rules"]["roe"]["percent"] == pytest.approx(160 / 500 * 100)
    assert result["rules"]["growth"]["yoy"] == pytest.approx([10, 20, 30])
    assert result["rules"]["f_score"]["low"] == result["rules"]["f_score"]["high"] == 9


def test_single_quarter_loss_hidden_by_the_cumulative_profit_fails():
    data = reports()
    data["2026-09-30"].update(net_income_ytd=70, parent_net_income_ytd=70)  # 前兩季 80，第三季虧 10
    result = scan.evaluate(data, revenues(), **ARGS)
    assert result["rules"]["profits"]["net_income"] == [40, 40, 40, -10] and result["status"] == "failed"


def test_missing_data_is_unknown_not_failed():
    data = reports()
    del data["2026-09-30"]
    late = scan.evaluate(data, revenues(), **ARGS)
    assert late["status"] == "unknown" and "還沒有 2026-09-30 財報" in late["rules"]["roe"]["reason"]
    assert scan.evaluate(reports(), revenues(**{"2026-10": (120, None)}), **ARGS)["rules"]["growth"]["met"] is None
    assert scan.evaluate({}, {}, **ARGS)["status"] == "unknown"
    bank = scan.evaluate(reports(), revenues(), **{**ARGS, "financial": True})
    assert bank["status"] == "unknown" and "不適用金融業" in bank["rules"]["f_score"]["reason"]


def test_f_score_is_decided_without_the_filing_when_the_gaps_cannot_change_it():
    assert scan.evaluate(reports(), revenues(), **ARGS)["rules"]["f_score"]["met"] is True  # 7～9 分
    weak = reports()
    weak["2025-12-31"].update(gross_profit_ytd=10, current_assets=100, operating_cash_flow_ytd=-5)
    low = scan.evaluate(weak, revenues(), **ARGS)["rules"]["f_score"]
    assert (low["low"], low["high"], low["met"]) == (3, 5, False)


@pytest.mark.parametrize(("today", "quarter", "month"), [
    (date(2026, 12, 29), "2026-09-30", "2026-11-01"), (date(2026, 11, 14), "2026-06-30", "2026-10-01"),
    (date(2027, 1, 5), "2026-09-30", "2026-11-01"), (date(2027, 4, 1), "2026-12-31", "2027-02-01")])
def test_due_dates(today, quarter, month):
    assert (scan.due_quarter(today), scan.due_month(today)) == (quarter, month)


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(market_db, "DB_PATH", tmp_path / "market.db")
    monkeypatch.setattr(market_db, "now", lambda: datetime(2026, 12, 29, 4, tzinfo=timezone(timedelta(hours=8))))
    monkeypatch.setattr(scan.time, "sleep", lambda seconds: None)
    borderline = reports()
    borderline["2025-12-31"].update(gross_profit_ytd=10, current_assets=100)  # 5 分，加上年報兩項最多 7 分
    with market_db.connect() as conn:
        for ticker, data in {"1101": reports(), "1102": borderline}.items():
            conn.execute("INSERT INTO securities VALUES (?,?,NULL,'TWSE','股票','水泥工業',NULL,1,'x','x','x','x')", (ticker, "名" + ticker))
            for period, values in data.items():
                conn.execute(f"INSERT INTO financial_summaries(ticker, period, fetched_at, {', '.join(values)})"
                             f" VALUES (?,?,'x'{',?' * len(values)})", (ticker, period, *values.values()))
            conn.executemany("INSERT INTO monthly_revenue VALUES (?,?,?,NULL,'2026-12-11',?)",
                             [(ticker, month, *pair) for month, pair in revenues().items()])
    asked = []

    def facts(ticker, year):
        asked.append((ticker, year))
        return FACTS
    monkeypatch.setattr(scan, "_filing_facts", facts)
    return asked


def test_scan_downloads_only_the_filings_that_decide_and_keeps_them(db):
    summary = scan.scan()
    assert db == [("1102", 2025)] and summary["counts"] == {"passed": 2}
    scan.scan()
    assert len(db) == 1  # 第二次用存下的結果
    with market_db.connect() as conn:
        conn.execute("INSERT INTO technical_scan VALUES ('1102','2026-12-28','evaluated',1,95,1,1,'[]',NULL,'x')")
    result = main.get_fundamental_scan()
    assert result["statuses"] == {"1101": "passed", "1102": "passed"}
    assert {row["ticker"]: (row["technical"], row["f_score"]) for row in result["passed"]} == {
        "1101": (False, [7, 9]), "1102": (True, [7, 7])}


def test_missing_statements_keep_the_previous_scan(db):
    scan.scan()
    with market_db.connect() as conn:
        conn.execute("DELETE FROM financial_summaries")
    assert scan.scan()["status"] == "error"
    assert scan.latest()["counts"] == {"passed": 2}


def test_missing_annual_cash_flow_is_filled_once_from_finmind(db, monkeypatch):
    asked = []

    def records(ticker, dataset, start, end):
        asked.append((ticker, dataset, start.isoformat(), end.isoformat()))
        return [{"type": "CashFlowsFromOperatingActivities", "date": day, "value": value}
                for day, value in (("2024-12-31", 1), ("2025-12-31", 10**9))] + [{"type": "其他", "date": "2025-12-31", "value": 5}]

    monkeypatch.setattr(scan, "fetch_records", records)
    with market_db.connect() as conn:
        conn.execute("UPDATE financial_summaries SET operating_cash_flow_ytd=NULL WHERE ticker='1102'")
    assert scan.scan()["counts"] == {"passed": 2}
    assert asked == [("1102", "cash_flow", "2024-12-01", "2025-12-31")]
    scan.scan()
    assert len(asked) == 1  # 已存回資料庫
    with market_db.connect() as conn:
        assert conn.execute("SELECT operating_cash_flow_ytd FROM financial_summaries WHERE ticker='1102' AND period='2025-12-31'"
                            ).fetchone() == (10**9,)


def test_cash_flow_source_failure_keeps_the_stock_unknown(db, monkeypatch):
    def fail(*args):
        raise OSError("down")

    monkeypatch.setattr(scan, "fetch_records", fail)
    monkeypatch.setattr(scan, "_filing_facts", lambda ticker, year: {})
    with market_db.connect() as conn:
        conn.execute("UPDATE financial_summaries SET operating_cash_flow_ytd=NULL WHERE ticker='1102'")
    summary = scan.scan()
    assert summary["status"] == "error" and summary["counts"] == {"passed": 1, "unknown": 1}
