"""大盤盤後資料、個股籌碼與新聞；不連外。"""
import io
import json
import zipfile

import pytest
from fastapi import HTTPException

from backend.data_service import main
from backend.data_service.sources import chip, market_daily

STOCK_FIELDS = ["證券代號", "證券名稱", "成交金額", "收盤價", "漲跌(+/-)", "漲跌價差"]
INDEX_FIELDS = ["指數", "收盤指數", "漲跌(+/-)", "漲跌點數", "漲跌百分比(%)"]


def twse(stocks):
    return {"stat": "OK", "date": "20261228", "tables": [
        {"fields": INDEX_FIELDS, "data": [["發行量加權股價指數", "37,870.34", "-", "169.68", "-0.45"],
                                          ["半導體類指數", "1,301.71", "-", "4.42", "-0.34"]]},
        {},
        {"fields": ["成交統計", "成交金額(元)", "成交股數(股)"], "data": [["1.一般股票", "1", "1"],
                                                              ["總計(1~15)", "546,716,000,000", "7,872,000,000"]]},
        {"fields": ["類型", "整體市場", "股票"], "data": [["上漲(漲停)", "3,157(28)", "1,260(16)"],
                                                  ["下跌(跌停)", "6,269(298)", "735(7)"], ["持平", "899", "77"]]},
        {"fields": STOCK_FIELDS, "data": stocks}]}


@pytest.fixture
def web(monkeypatch):
    pages = {
        market_daily.MI_INDEX: twse([
            ["2330", "台積電", "40,000,000,000", "2,120.00", "<p style= color:green>-</p>", "30.00"],
            ["2454", "聯發科", "20,000,000,000", "110.00", "<p style= color:red>+</p>", "10.00"],
            ["1101", "台泥", "1,000", "30.00", "<p>X</p>", "0.00"],  # 除權息，不比價
            ["2317", "鴻海", "0", "--", "<p> </p>", "0.00"], ["0050", "元大台灣50", "9", "10.00", "<p>+</p>", "1.00"]]),
        market_daily.TPEX_QUOTES.format("2026/12/28"): {"stat": "ok", "date": "20261228", "tables": [
            {"fields": ["代號", "名稱", "收盤", "漲跌", "成交金額(元)"],
             "data": [["6488", "環球晶", "526.00", "+0.00 ", "5"], ["5347", "世界", "90.00", "除息 ", "5"]]}]},
        market_daily.INSTITUTIONAL: {"stat": "OK", "date": "20261228", "data": [
            ["自營商(自行買賣)", "", "", "-300,000,000"], ["自營商(避險)", "", "", "-300,000,000"], ["投信", "", "", "2,300,000,000"],
            ["外資及陸資(不含外資自營商)", "", "", "1,700,000,000"], ["外資自營商", "", "", "0"], ["合計", "", "", "3,400,000,000"]]},
        market_daily.FUTURES: [
            {"Date": "20261228", "Contract": "TX", "ContractMonth(Week)": month, "Last": last, "Change": "-307", "TradingSession": session}
            for month, last, session in [("202702", "38155", "一般"), ("202701", "37988", "盤後"), ("202701", "37980", "一般"),
                                         ("202701/202702", "170", "一般"), ("202612W5", "37900", "一般")]],
        market_daily.FUTURES_INSTITUTIONAL: [
            {"Date": "20261228", "ContractCode": "臺股期貨", "Item": "外資及陸資", "OpenInterest(Net)": "-98632"}],
    }

    def fetch(url):
        page = pages.get(url)
        if page is None:
            raise OSError("offline")
        return page if isinstance(page, bytes) else json.dumps(page).encode()

    monkeypatch.setattr(market_daily, "_fetch", fetch)
    monkeypatch.setattr(market_daily, "industries", lambda: {
        "2330": "半導體業", "2454": "半導體業", "6488": "半導體業", "1101": "水泥工業", "5347": "半導體業"})
    monkeypatch.setattr(market_daily, "_daily_close", lambda symbol: {"date": "2026-12-28", "value": 1.0, "change": 0.0})
    cached = (market_daily._twse_day, market_daily._tpex_day, market_daily._institutional, market_daily._business_cycle,
              market_daily.fetch_futures, market_daily.fetch_news)
    for fn in cached:
        fn.cache_clear()
    yield pages
    for fn in cached:
        fn.cache_clear()


def test_overview_labels_each_item_and_one_failure_does_not_hide_the_rest(web):
    data = main.get_market_overview()
    assert data["business_cycle"] is None  # 沒有提供景氣檔
    assert data["breadth"] == {"date": "2026-12-28", "up": 1260, "down": 735, "flat": 77, "limit_up": 16, "limit_down": 7}
    assert data["turnover"] == {"date": "2026-12-28", "value": 5467.16, "volume": 78.72}
    assert data["institutional"] == {"date": "2026-12-28", "foreign": 17, "trust": 23, "dealer": -6}


def test_institutional_total_mismatch_is_not_shown(web):
    web[market_daily.INSTITUTIONAL]["data"][-1][3] = "1"
    assert main.get_market_overview()["institutional"] is None


@pytest.mark.parametrize(("latest", "expected"), [
    ("202611,24,綠", {"month": "2026-11", "score": 24, "light": "green", "label": "綠燈"}),
    ("202611,20,黃藍 ", {"month": "2026-11", "score": 20, "light": "yellow-blue", "label": "黃藍燈"}),
    ("202611,20,新燈號", None)])  # 認不得時不沿用上個月
def test_business_cycle_uses_the_latest_month_with_a_light(web, latest, expected):
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as file:
        file.writestr("景氣指標與燈號.csv", "\ufeffDate,景氣對策信號綜合分數,景氣對策信號\n202610,40,紅\n" + latest + "\n202612,-,-\n")
    web["https://x/zip"] = archive.getvalue()
    web[market_daily.CYCLE_DATASET] = {"result": {"distribution": [{"resourceDownloadUrl": "https://x/zip"}]}}
    assert main.get_market_overview()["business_cycle"] == expected


def test_rankings_use_common_stocks_with_a_comparable_price(web):
    data = main.get_market_rankings()
    assert data["markets"] == ["上市", "上櫃"]
    assert [(r["ticker"], r["value"]) for r in data["gainers"]] == [("2454", 10.0), ("6488", 0.0), ("2330", -1.4)]
    assert data["volume_leaders"][0] == {"ticker": "2330", "name": "台積電", "value": 400.0, "unit": "億元"}
    assert data["sector_performance"] == [{"name": "半導體業", "average": 2.87, "count": 3, "official": -0.34}]


def test_rankings_without_same_day_otc_data_say_so(web):
    web[market_daily.TPEX_QUOTES.format("2026/12/28")]["date"] = "20261224"
    data = main.get_market_rankings()
    assert data["markets"] == ["上市"] and all(row["ticker"] != "6488" for row in data["gainers"])


def test_futures_basis_needs_the_same_day_spot_close(web):
    data = main.get_market_futures()
    assert (data["contract_month"], data["tx_price"], data["basis"], data["foreign_oi"]) == ("202701", 37980, 109.66, -98632)
    web[market_daily.MI_INDEX]["date"] = "20261224"
    market_daily._twse_day.cache_clear()
    market_daily.fetch_futures.cache_clear()
    assert main.get_market_futures()["basis"] is None


def test_source_failure_is_503(web):
    del web[market_daily.MI_INDEX]
    for endpoint in (main.get_market_rankings, main.get_market_news):
        with pytest.raises(HTTPException) as error:
            endpoint()
        assert error.value.status_code == 503


def test_market_news_keeps_time_zone_and_link(web):
    web[market_daily.NEWS_RSS] = ("<rss><channel><item><title>台股早盤漲\u3000站上38000點</title><link>https://x/1</link>"
                                  "<pubDate>Tue, 29 Dec 2026 09:16:29 +0800</pubDate></item></channel></rss>").encode()
    assert main.get_market_news()["items"] == [{"time": "2026-12-29T09:16:29+08:00", "title": "台股早盤漲 站上38000點",
                                                "source": "中央通訊社", "url": "https://x/1"}]


@pytest.fixture
def finmind(monkeypatch):
    tables = {"TaiwanStockInstitutionalInvestorsBuySell": [], "TaiwanStockMarginPurchaseShortSale": [], "TaiwanStockNews": []}

    def fetch(url):
        if url == chip.HOLDERS:
            return "\ufeff資料日期,證券代號,持股分級,人數,股數,占集保庫存數比例%\n20261224,2330  ,15,1,1,84.09\n20261224,2330  ,17,1,1,100.00\n".encode()
        found = next(rows for name, rows in tables.items() if f"dataset={name}&" in url)
        if isinstance(found, Exception):
            raise found
        return json.dumps({"data": [row for row in found if row["date"][:10] >= url.split("start_date=")[1]]}).encode()

    monkeypatch.setattr(chip, "_fetch", fetch)
    cached = (chip.fetch_chip, chip.fetch_news, chip._holders)
    for fn in cached:
        fn.cache_clear()
    yield tables
    for fn in cached:
        fn.cache_clear()


def today(monkeypatch, day):
    from datetime import datetime, timedelta, timezone
    monkeypatch.setattr(chip.market_db, "now", lambda: datetime.fromisoformat(day).replace(tzinfo=timezone(timedelta(hours=8))))


def test_chip_nets_shares_into_lots_and_keeps_five_days(finmind, monkeypatch):
    today(monkeypatch, "2026-12-29T10:00:00")
    finmind["TaiwanStockInstitutionalInvestorsBuySell"] = [
        {"date": f"2026-12-{day}", "stock_id": "2330", "name": name, "buy": buy, "sell": 1000}
        for day in (18, 21, 22, 23, 24, 28)
        for name, buy in (("Foreign_Investor", 5000), ("Foreign_Dealer_Self", 9000), ("Investment_Trust", 0),
                          ("Dealer_self", 2000), ("Dealer_Hedging", 3000))]
    finmind["TaiwanStockMarginPurchaseShortSale"] = [{
        "date": "2026-12-28", "stock_id": "2330", "MarginPurchaseTodayBalance": 27085, "MarginPurchaseYesterdayBalance": 27570,
        "ShortSaleTodayBalance": 28, "ShortSaleYesterdayBalance": 19}]
    data = main.get_chip("2330")
    assert len(data["institutional"]) == 5
    assert data["institutional"][-1] == {"date": "2026-12-28", "foreign": 4, "trust": -1, "dealer": 3}
    assert data["margin"]["margin_balance_change"] == -485 and data["margin"]["short_balance_change"] == 9
    assert data["big_holder"] == {"date": "2026-12-24", "ratio": 84.09} and data["partial"] is False


def test_not_marginable_and_temporary_failure_are_told_apart(finmind, monkeypatch):
    today(monkeypatch, "2026-12-29T10:00:00")
    assert (main.get_chip("2330")["margin"], main.get_chip("2330")["partial"]) == (None, False)
    finmind["TaiwanStockMarginPurchaseShortSale"] = OSError("limit")
    chip.fetch_chip.cache_clear()
    assert (main.get_chip("2330")["margin"], main.get_chip("2330")["partial"]) == (None, True)


def test_stock_news_time_is_converted_from_utc_and_deduplicated(finmind, monkeypatch):
    today(monkeypatch, "2026-12-29T10:00:00")
    finmind["TaiwanStockNews"] = [{"date": "2026-12-28 00:06:00", "stock_id": "2330", "link": "https://x/1",
                                   "source": "MoneyDJ理財網", "title": "營收大增 - 頭條新聞 - MoneyDJ理財網"}]
    assert main.get_stock_news("2330")["items"] == [{"time": "2026-12-28T08:06:00+08:00", "title": "營收大增 - 頭條新聞",
                                                     "source": "MoneyDJ理財網", "url": "https://x/1"}]
