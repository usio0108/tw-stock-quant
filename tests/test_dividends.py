"""股利紀錄合併；不連外。"""
import pytest
from fastapi import HTTPException

from backend.data_service import main
from backend.data_service.sources import dividends


def decision(period, cash="0", surplus="0", stock="0", year="115", status="董事會決議", code="2330"):
    return {"公司代號": code, "股利年度": year, "股利所屬年(季)度": period, "決議（擬議）進度": status,
            "股東配發-盈餘分配之現金股利(元/股)": cash, "股東配發-資本公積發放之現金(元/股)": surplus,
            "股東配發-股東配發之現金(股利)總金額(元)": "999999", "股東配發-盈餘轉增資配股(元/股)": stock,
            "股東配發-股東配股總股數(股)": "888"}


def paid(year, cash=0.0, stock=0.0, ex_cash="", ex_stock="", pay=""):
    return {"year": year, "CashEarningsDistribution": cash, "CashStatutorySurplus": 0.0, "StockEarningsDistribution": stock,
            "StockStatutorySurplus": 0.0, "CashExDividendTradingDate": ex_cash, "StockExDividendTradingDate": ex_stock,
            "CashDividendPaymentDate": pay}


@pytest.fixture
def sources(monkeypatch):
    data = {"official": [], "finmind": []}

    def official(market):
        if isinstance(data["official"], Exception):
            raise data["official"]
        return data["official"]

    def finmind(ticker, dataset, start, end):
        if isinstance(data["finmind"], Exception):
            raise data["finmind"]
        return {"records": data["finmind"]}

    monkeypatch.setattr(dividends, "_fetch", official)
    monkeypatch.setattr(dividends, "fetch_fundamentals", finmind)
    dividends._decisions.cache_clear()
    yield data
    dividends._decisions.cache_clear()


def test_pending_decisions_come_first_and_paid_amounts_win(sources):
    sources["official"] = [decision("第3季", cash="9.0"), decision("第2季", cash="7.5"),
                           decision("第1季"), decision("年度", cash="1", code="1101")]
    sources["finmind"] = [paid("115年第1季", 7.0, ex_cash="2026-09-16", pay="2026-10-08"),
                          paid("115年第2季", 7.00000137, ex_cash="2026-12-10", pay="2027-01-07"), paid("不適用")]
    data = main.get_dividends("2330")
    assert data["partial"] is False
    assert [(r["period"], r["cash"], r["ex_cash_date"], r["status"]) for r in data["records"]] == [
        ("2026 第3季", 9.0, None, "董事會決議"), ("2026 第2季", 7.00000137, "2026-12-10", None),
        ("2026 第1季", 7.0, "2026-09-16", None)]


def test_surplus_and_stock_dividends_are_per_share_only(sources):
    sources["official"] = [decision("年度", cash="0.3", surplus="0.2", stock="0.7", year="114",
                                    status="現金股利經董事會決議、<br>增資配股經股東會確認")]
    record = main.get_dividends("2330")["records"][0]
    assert (record["cash"], record["stock"]) == (0.5, 0.7)  # 總金額與總股數不可混進來
    assert record["status"] == "現金股利經董事會決議、增資配股經股東會確認"


@pytest.mark.parametrize(("label", "period"), [("112年", "2023 年度"), ("113年前半年度", "2024 上半年"),
                                               ("112年後半年度", "2023 下半年"), ("114年第4季", "2025 第4季"), ("115", "2026")])
def test_finmind_periods_use_official_wording(label, period):
    assert dividends._period(label) == period


def test_source_failures(sources):
    sources["official"], sources["finmind"] = OSError("offline"), [paid("114年", 1.0, ex_cash="2026-07-01")]
    data = main.get_dividends("2330")
    assert data["partial"] is True and len(data["records"]) == 1
    sources["finmind"] = HTTPException(503, "offline")
    with pytest.raises(HTTPException) as error:
        main.get_dividends("2330")
    assert error.value.status_code == 503
    sources["official"], sources["finmind"] = [], HTTPException(404, "no data")
    assert main.get_dividends("2330") == {"records": [], "partial": False}
