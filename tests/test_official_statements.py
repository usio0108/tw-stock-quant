"""官方損益表與資產負債表整批核對；不連外。"""
import io
import json
from datetime import date

import pytest

from backend.data_service.sources import fundamental, official_statements
from backend.screening.fundamental import evaluate_fundamental
from backend.screening.fundamental_quality import assess_fundamentals

QUARTERS = ["2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30"]
OFFICIAL = {"period": "2026-09-30", "as_of": "2026-12-28", "basis": "year_to_date", "source_url": "https://x",
            "amounts": {"Revenue": 600_000, "IncomeAfterTaxes": 60_000, "EquityAttributableToOwnersOfParent": None}}


def income(ticker):
    return official_statements.latest(ticker, "income_statement")


def raw(official=OFFICIAL, quarters=QUARTERS, net="IncomeAfterTaxes", revenue=200_000, end="2026-12-29"):
    return {"ticker": "6223", "source": "FinMind", "dataset": "TaiwanStockFinancialStatements",
            "fetched_at": "2026-12-29T01:00:00+00:00", "start_date": "2025-01-01", "end_date": end,
            "official_latest": official,
            "records": [{"stock_id": "6223", "date": day, "type": kind, "value": value} for day in quarters
                        for kind, value in (("Revenue", revenue), (net, 20_000), ("EPS", 1))]}


@pytest.fixture
def tables(monkeypatch):
    pages: dict = {}
    asked = []

    def fetch(url):
        asked.append(url)
        page = pages.get(url.rsplit("/", 1)[1], [])
        if isinstance(page, Exception):
            raise page
        return page

    monkeypatch.setattr(official_statements, "_fetch", fetch)
    official_statements._table.cache_clear()
    official_statements._revenue_table.cache_clear()
    yield pages, asked
    official_statements._revenue_table.cache_clear()
    official_statements._table.cache_clear()


def test_reads_both_markets_with_mixed_column_names(tables):
    pages, asked = tables
    pages["t187ap06_L_ci"] = [{"出表日期": "1151229", "年度": "115", "季別": "3", "公司代號": "2330", "營業收入": "1,000",
                               "本期淨利（淨損）": "-20.00", "本期綜合損益總額": "9", "淨利（淨損）歸屬於母公司業主": ""}]
    pages["t187ap06_L_fh"] = [{"出表日期": "1151229", "年度": "115", "季別": "3", "公司代號": "2881",
                               "本期稅後淨利（淨損）": "5", "淨利（淨損）歸屬於母公司業主": "4", "綜合損益總額歸屬於母公司業主": "9"}]
    pages["mopsfin_t187ap06_O_ci"] = [{"Date": "1151228", "Year": "", "Season": "", "SecuritiesCompanyCode": ""}]
    pages["mopsfin_t187ap06_O_bd"] = [{"Date": "1151228", "年度": "115", "季別": "3", "公司代號": "6015", "本期淨利（淨損）": "7"}]
    tsmc = income("2330")
    assert (tsmc["period"], tsmc["as_of"]) == ("2026-09-30", "2026-12-29")
    assert tsmc["amounts"] == {"Revenue": 1_000_000, "GrossProfit": None, "IncomeAfterTaxes": -20_000, "EquityAttributableToOwnersOfParent": None}
    assert len(asked) == 1  # 一般業第一份就找到
    fubon = income("2881")
    assert fubon["amounts"] == {"Revenue": None, "GrossProfit": None, "IncomeAfterTaxes": 5000, "EquityAttributableToOwnersOfParent": 4000}
    assert income("6015")["amounts"]["IncomeAfterTaxes"] == 7000
    assert income("0050") is None


def test_balance_sheet_uses_period_end_amounts_and_total_equity(tables):
    pages, _ = tables
    pages["t187ap07_L_ci"] = [{"出表日期": "1151229", "年度": "115", "季別": "3", "公司代號": "1101", "流動資產": "9",
                               "非流動資產": "1", "資產總計": "10", "流動負債": "3", "歸屬於母公司業主之權益合計": "4",
                               "權益總計": "400", "負債及權益總計": "10"}]
    official = official_statements.latest("1101", "balance_sheet")
    assert official["amounts"] == {"TotalAssets": 10_000, "Equity": 400_000, "CurrentAssets": 9000, "CurrentLiabilities": 3000}
    # 兩季各 400,000：期末餘額直接比，不可相加成 800,000
    report = assess_fundamentals({**balance_sheet(), "official_latest": official})
    assert report["official_check"]["status"] == "matched"
    assert [(c["field"], c["status"]) for c in report["checks"]] == [("Equity", "matched")]


def test_matching_totals_confirm_the_period():
    report = assess_fundamentals(raw())
    assert report["official_check"]["status"] == "matched" and report["freshness"] == "at_least_official_period"
    assert [c["field"] for c in report["checks"]] == ["Revenue", "IncomeAfterTaxes"]
    assert report["can_screen"] is None  # 一期相符不代表整份財報已驗證


def balance_sheet():
    return {**raw(None), "dataset": "TaiwanStockBalanceSheet", "records": [
        {"stock_id": "6223", "date": day, "type": "Equity", "value": 400_000} for day in ("2025-09-30", "2026-09-30")]}


def test_amount_mismatch_blocks_rules_that_use_the_field():
    data = {"income_statement": raw({**OFFICIAL, "amounts": {"IncomeAfterTaxes": 99_000}}), "balance_sheet": balance_sheet()}
    result = evaluate_fundamental(data, industry="半導體業")
    assert result["quality"]["income_statement"]["official_check"]["status"] == "needs_review"
    rules = {r["id"]: r for r in result["rules"]}
    assert rules["roe_ttm"]["status"] == "needs_review" and rules["roe_ttm"]["condition_met"] is None
    assert rules["eps_positive_four_quarters"]["condition_met"] is True  # 沒用到淨利，不受影響


def test_newer_official_period_means_pending_update():
    result = evaluate_fundamental({"income_statement": raw(quarters=["2025-09-30", *QUARTERS[:3]])}, industry="半導體業")
    report = result["quality"]["income_statement"]
    assert report["status"] == "pending_update" and "2026-09-30 財報官方已公布" in report["issues"][0]
    assert result["rules"][0]["condition_met"] is None


@pytest.mark.parametrize(("change", "status"), [
    ({"official": None}, "not_available"),
    ({"official": {"status": "source_error"}}, "source_error"),
    ({"end": "2026-12-01"}, "not_compared"),  # 查詢當時還沒有這份官方資料
    ({"quarters": ["2025-12-31", "2026-06-30", "2026-09-30"]}, "not_compared")])  # 半年報公司缺單季
def test_missing_basis_is_neither_a_match_nor_a_conflict(change, status):
    report = assess_fundamentals(raw(**change))
    assert report["official_check"]["status"] == status
    assert report["status"] == "unverified" and report["checks"] == []


def test_bank_net_income_name_is_recognised():
    assert assess_fundamentals(raw(net="IncomeAfterTax"))["official_check"]["status"] == "matched"
    result = evaluate_fundamental({"income_statement": raw(net="IncomeAfterTax"), "balance_sheet": balance_sheet()},
                                  industry="金融保險業")
    assert next(r for r in result["rules"] if r["id"] == "roe_ttm")["value"]["percent"] == 20


def test_official_failure_does_not_lose_the_financials(tables, monkeypatch):
    tables[0]["t187ap06_L_ci"] = OSError("offline")
    rows = [{"stock_id": "2330", "date": "2026-09-30", "type": "EPS", "value": 1}]
    monkeypatch.setattr(fundamental, "urlopen", lambda *a, **kw: io.BytesIO(json.dumps({"status": 200, "data": rows}).encode()))
    monkeypatch.setattr(fundamental, "fetch_announcements", lambda *a: {"status": "unsupported", "records": []})
    data = fundamental.fetch_fundamentals.__wrapped__("2330", "income_statement", date(2026, 1, 1), date(2026, 12, 29))
    assert data["records"] == rows and data["official_latest"] == {"status": "source_error"}


def test_annual_cash_flow_mismatch_blocks_only_that_year():
    official = {"period": "2025-12-31", "as_of": "2026-03-31", "basis": "annual_filing", "source_url": "https://x",
                "period_amounts": {"2025-12-31": {"CashFlowsFromOperatingActivities": 100_000},
                                   "2024-12-31": {"CashFlowsFromOperatingActivities": 999_000}}}
    data = {**raw(official), "dataset": "TaiwanStockCashFlowsStatement", "start_date": "2024-01-01", "records": [
        {"stock_id": "6223", "date": day, "type": "CashFlowsFromOperatingActivities", "value": 100_000}
        for day in ("2024-12-31", "2025-12-31", "2026-09-30")]}
    report = assess_fundamentals(data)
    assert report["official_check"]["status"] == report["status"] == "needs_review"
    assert {c["period"]: c["status"] for c in report["checks"]} == {"2025-12-31": "matched", "2024-12-31": "needs_review"}
    assert report["freshness"] == "unknown"  # 年報相符不代表最新季報沒有過期


def revenue(official, **overrides):
    values = {"2025-11": 80_000, "2026-09": 90_000, "2026-10": 95_000, "2026-11": 100_000, **overrides}
    return {**raw(official), "dataset": "TaiwanStockMonthRevenue", "records": [
        {"stock_id": "6223", "date": "2026-12-01", "revenue_year": int(m[:4]), "revenue_month": int(m[5:]), "revenue": v}
        for m, v in values.items() if v is not None]}


def test_monthly_revenue_checks_current_previous_and_last_year(tables):
    tables[0]["mopsfin_t187ap05_O"] = [{"出表日期": "1151217", "資料年月": "11511", "公司代號": "6223",
                                        "營業收入-當月營收": "100", "營業收入-上月營收": "95", "營業收入-去年當月營收": "80"}]
    official = official_statements.latest_revenue("6223")
    assert official["period_amounts"] == {"2026-11-01": {"revenue": 100_000}, "2026-10-01": {"revenue": 95_000},
                                          "2025-11-01": {"revenue": 80_000}}
    report = assess_fundamentals(revenue(official))
    assert report["official_check"]["status"] == "matched" and len(report["checks"]) == 3
    assert report["freshness"] == "at_least_official_period"
    # FinMind 還沒有最新月份
    late = assess_fundamentals(revenue(official, **{"2026-11": None}))
    assert late["status"] == "pending_update" and "2026-11 月營收官方已公布" in late["issues"][0]


def test_january_previous_month_is_last_december(tables):
    tables[0]["t187ap05_L"] = [{"出表日期": "1160117", "資料年月": "11601", "公司代號": "2330",
                               "營業收入-當月營收": "3", "營業收入-上月營收": "2", "營業收入-去年當月營收": "1"}]
    assert list(official_statements.latest_revenue("2330")["period_amounts"]) == ["2027-01-01", "2026-12-01", "2026-01-01"]


def test_restated_last_year_blocks_growth_rule():
    official = {"period": "2026-11-01", "as_of": "2026-12-17", "basis": "monthly", "source_url": "https://x",
                "period_amounts": {"2026-11-01": {"revenue": 100_000}, "2025-11-01": {"revenue": 70_000}}}
    full = {"2025-09": 80_000, "2025-10": 80_000}
    rules = evaluate_fundamental({"monthly_revenue": revenue(official, **full)}, industry="金融保險業")["rules"]
    growth = next(r for r in rules if r["id"] == "revenue_yoy_three_months")
    assert growth["status"] == "needs_review" and growth["condition_met"] is None


def test_earlier_months_are_checked_against_the_synced_table():
    official = {"period": "2026-11-01", "as_of": "2026-12-17", "basis": "monthly", "source_url": "https://x",
                "period_amounts": {"2026-11-01": {"revenue": 100_000}}}
    full = {"2025-09": 80_000, "2025-10": 80_000}

    def growth(restated):
        months = {"basis": "monthly", "source_url": "https://y", "period_amounts": {
            "2026-11-01": {"revenue": 1}, "2025-09-01": {"revenue": restated}, "2025-10-01": {"revenue": None}}}
        data = {**revenue(official, **full), "official_months": months}
        report = assess_fundamentals(data)
        # 整批已核對的 11 月不重複比，沒有官方值的月份略過
        assert [c["period"] for c in report["checks"]] == ["2026-11-01", "2025-09-01"]
        rules = evaluate_fundamental({"monthly_revenue": data}, industry="金融保險業")["rules"]
        return report["months_check"]["status"], next(r for r in rules if r["id"] == "revenue_yoy_three_months")

    status, rule = growth(80_000)
    assert status == "matched" and rule["condition_met"] is True
    status, rule = growth(70_000)
    assert status == rule["status"] == "needs_review" and rule["condition_met"] is None


ANNUAL = {"period": "2025-12-31", "as_of": "2026-03-31", "basis": "annual_filing", "source_url": "https://x"}
YEARS = [f"{year}-{day}" for year in (2024, 2025) for day in ("03-31", "06-30", "09-30", "12-31")]


def annual_raw(period_amounts, **extra):
    return {**raw(None, quarters=YEARS), "start_date": "2024-01-01", "official_annual": {**ANNUAL, "period_amounts": period_amounts},
            **extra}


def test_four_quarters_are_checked_against_the_annual_filing():
    report = assess_fundamentals(annual_raw({"2025-12-31": {"Revenue": 800_000, "EPS": 4.03},
                                             "2024-12-31": {"Revenue": 900_000}}))
    assert report["annual_check"] == {"status": "needs_review", "period": "2025-12-31"}
    assert report["official_check"]["status"] == "not_available"  # 兩種核對分開記
    assert [(c["period"], c["field"], c["status"]) for c in report["checks"]] == [
        ("2025-12-31", "Revenue", "matched"), ("2025-12-31", "EPS", "matched"), ("2024-12-31", "Revenue", "needs_review")]


def test_annual_balance_is_compared_at_year_end_only():
    data = {**balance_sheet(), "official_latest": None,
            "records": [{"stock_id": "6223", "date": day, "type": "Equity", "value": 400_000} for day in ("2025-09-30", "2025-12-31")],
            "official_annual": {**ANNUAL, "period_amounts": {"2025-12-31": {"Equity": 400_000}, "2024-12-31": {"Equity": 1}}}}
    report = assess_fundamentals(data)
    assert report["annual_check"]["status"] == "matched" and len(report["checks"]) == 1  # 2024 沒有資料就不比


@pytest.mark.parametrize(("uploaded_at", "status"), [
    ("2026-12-28T14:00:00+08:00", "pending_update"), ("2026-12-30T14:00:00+08:00", "unverified"), (None, "unverified")])
def test_report_uploaded_after_the_latest_data_means_pending_update(uploaded_at, status):
    uploads = {"2025-12-31": {"uploaded_at": "2026-03-01T00:00:00+08:00", "restated_at": None},
               "2026-03-31": {"uploaded_at": uploaded_at, "restated_at": None}}
    report = assess_fundamentals(annual_raw({}, upload_dates=uploads))
    assert report["status"] == status
    assert (status == "pending_update") is any("2026-03-31 財報已上傳交易所" in issue for issue in report["issues"])


def test_annual_failure_does_not_lose_the_financials(monkeypatch):
    def offline(*args):
        raise OSError("offline")

    rows = [{"stock_id": "2330", "date": "2026-09-30", "type": "EPS", "value": 1}]
    monkeypatch.setattr(fundamental, "urlopen", lambda *a, **kw: io.BytesIO(json.dumps({"status": 200, "data": rows}).encode()))
    monkeypatch.setattr(fundamental, "fetch_announcements", lambda *a: {"status": "unsupported", "records": []})
    monkeypatch.setattr(fundamental, "annual_statement", offline)
    data = fundamental.fetch_fundamentals.__wrapped__("2330", "income_statement", date(2026, 1, 1), date(2026, 12, 29))
    assert data["records"] == rows and data["official_annual"] == {"status": "source_error"}
    assert assess_fundamentals(data)["annual_check"] == {"status": "source_error"}
