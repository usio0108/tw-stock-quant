"""個股基本資料：官方估值與股本、Fugle 統計、Yahoo 三個來源的組合；不連外。"""
import json
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from backend.data_service import main
from backend.data_service.sources import adjusted, stock, valuation

TWSE = {"stat": "OK", "date": "20261228",
        "fields": ["證券代號", "證券名稱", "收盤價", "殖利率(%)", "股利年度", "本益比", "股價淨值比", "財報年/季"],
        "data": [["2330", "台積電", "2,120.00", "1.04", 114, "21.58", "7.86", "115/3"],
                 ["2409", "友達", "21.20", "0.00", 114, "-", "1.05", "115/3"]]}
TPEX = {"stat": "ok", "date": "20261224", "tables": [{
    "fields": ["股票代號", "公司名稱", "本益比", "每股股利", "股利年度", "殖利率(%)", "股價淨值比", "財報年/季"],
    "data": [["6488", "環球晶   ", "29.50", "7.7", 114, "1.47", "1.90", "115Q3"]]}]}
LISTED = [{"公司代號": "2330", "已發行普通股數或TDR原股發行股數": "25932364970", "實收資本額": "259323649700"},
          {"公司代號": "910322", "已發行普通股數或TDR原股發行股數": "5620600000", "實收資本額": "916513457"}]
OTC = [{"SecuritiesCompanyCode": "6488", "IssueShares": "528113725", "Paidin.Capital.NTDollars": "5281137250"}]


@pytest.fixture
def sources(monkeypatch):
    fake = SimpleNamespace(down=set(), asked=[], income={}, info={"targetMeanPrice": 3422.7144, "numberOfAnalystOpinions": 35})
    fake.income = {"2025-12-31": 1e9, "2026-03-31": 2e9, "2026-06-30": 3e9, "2026-09-30": 4e9}
    pages = dict(zip([*valuation.VALUATION_URLS.values(), *valuation.COMPANY_URLS.values()],
                     [TWSE, TPEX, LISTED, OTC], strict=True))

    def fetch(url):
        fake.asked.append(url)
        if "official" in fake.down:
            raise OSError("offline")
        return pages[url]

    def fugle(path):
        if "fugle" in fake.down:
            raise adjusted.SourceError("offline")
        ticker = path.rsplit("/", 1)[1]
        return {"symbol": ticker, "date": "2026-12-28", "closePrice": 2120, "week52High": 2590, "week52Low": 1510}

    def yahoo(symbol):
        if "yahoo" in fake.down:
            raise OSError("offline")
        return SimpleNamespace(info=fake.info)

    def finmind(ticker, dataset, start, end):
        if "finmind" in fake.down:
            raise HTTPException(503, "offline")
        if not fake.income:
            raise HTTPException(404, "no data")
        return {"records": [{"date": d, "type": "EquityAttributableToOwnersOfParent", "value": v}
                            for d, v in fake.income.items()] + [{"date": "2026-09-30", "type": "EPS", "value": 9}]}

    def clear():
        for cached in (valuation._valuations, valuation._companies, adjusted.stats, stock._yahoo_info,
                       valuation._parent_income):
            cached.cache_clear()

    monkeypatch.setattr(valuation, "_fetch", fetch)
    monkeypatch.setattr(adjusted, "_get", fugle)
    monkeypatch.setattr(stock.yf, "Ticker", yahoo)
    monkeypatch.setattr(valuation.fundamental, "fetch_fundamentals", finmind)
    fake.clear = clear
    clear()
    yield fake
    clear()


def test_profile_combines_sources_with_their_dates(sources):
    data = main.get_profile("2330")
    assert (data["pe_ratio"], data["pb_ratio"], data["dividend_yield"]) == (21.58, 7.86, 1.04)
    assert (data["valuation_period"], data["valuation_date"], data["dividend_year"]) == ("2026Q3", "2026-12-28", 2025)
    assert (data["shares_outstanding"], data["paid_in_capital"]) == (259.32, 2593.2)
    assert data["market_cap"] == round(25932364970 * 2120 / 1e8, 1)
    assert (data["week52_high"], data["week52_low"], data["price_date"]) == (2590, 1510, "2026-12-28")
    assert (data["eps"], data["eps_period"], data["analyst_count"], data["partial"]) == (98.24, "2026Q3", 35, False)
    otc = main.get_profile("6488")
    assert (otc["pe_ratio"], otc["valuation_period"], otc["valuation_date"]) == (29.5, "2026Q3", "2026-12-24")
    assert otc["shares_outstanding"] == 5.28
    assert (otc["eps"], otc["eps_period"]) == (round(10e9 / 528113725, 2), "2026Q3")


def test_missing_values_stay_null_without_being_a_failure(sources):
    loss = main.get_profile("2409")
    assert loss["pe_ratio"] is None and loss["pb_ratio"] == 1.05 and loss["dividend_yield"] == 0
    etf = main.get_profile("0050")
    assert etf["pe_ratio"] is None and etf["market_cap"] is None and etf["week52_high"] == 2590
    assert loss["partial"] is False and etf["partial"] is False


def test_depositary_receipt_does_not_get_a_market_cap(sources):
    data = main.get_profile("910322")
    assert data["market_cap"] is None and data["shares_outstanding"] is None and data["paid_in_capital"] is None


@pytest.mark.parametrize(("down", "lost", "kept"), [
    ("official", "eps", "week52_high"), ("fugle", "market_cap", "pe_ratio"), ("yahoo", "analyst_target", "eps")])
def test_one_failed_source_only_blanks_its_own_fields_and_is_retried(sources, down, lost, kept):
    sources.down = {down}
    data = main.get_profile("2330")
    assert data["partial"] is True and data[lost] is None and data[kept] is not None
    sources.down = set()
    data = main.get_profile("2330")
    assert data["partial"] is False and data[lost] is not None


def test_market_tables_are_shared_between_stocks(sources):
    main.get_profile("2330")
    main.get_profile("2409")
    assert len(sources.asked) == 2


@pytest.mark.parametrize(("income", "expected"), [
    ({"2025-12-31": -1e9, "2026-03-31": 0, "2026-06-30": 0, "2026-09-30": 0}, -1.89),
    ({"2025-09-30": 1e9, "2026-03-31": 1e9, "2026-06-30": 1e9, "2026-09-30": 1e9}, None),  # 缺 2025Q4
    ({"2026-06-30": 1e9, "2026-09-30": 1e9}, None),
    ({}, None)])
def test_eps_needs_four_consecutive_quarters_and_may_be_negative(sources, income, expected):
    sources.income = income
    data = main.get_profile("6488")
    assert data["eps"] == expected and data["partial"] is False
    sources.down = {"finmind"}
    sources.clear()
    data = main.get_profile("6488")
    assert data["eps"] is None and data["partial"] is True


def test_invalid_analyst_numbers_become_null(sources):
    sources.info = {"numberOfAnalystOpinions": float("inf"), "targetMeanPrice": 0}
    data = main.get_profile("2330")
    assert data["analyst_count"] is None and data["analyst_target"] is None
    json.dumps(data, allow_nan=False)
