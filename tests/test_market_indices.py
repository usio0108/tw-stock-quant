"""大盤與國際指數；不連外。"""
from types import SimpleNamespace

import pytest

from backend.data_service import main
from backend.data_service.sources import adjusted, market

TAIEX = {"previousClose": 38040.02, "closePrice": 37870.34, "lastUpdated": 1798435800000000}
META = {"regularMarketPrice": 60574.96, "previousClose": 59947.27, "regularMarketTime": 1798504825,
        "exchangeTimezoneName": "Asia/Tokyo",
        "currentTradingPeriod": {"regular": {"start": 1798502400, "end": 1798525800}}}
OTC = {"previousClose": 290.22, "closePrice": 288.87, "lastUpdated": 1798435800000000}


@pytest.fixture
def replies(monkeypatch):
    metas: dict = {}
    table = {"IX0001": TAIEX, "IX0043": OTC, "yahoo": metas}
    monkeypatch.setattr(market.time, "time", lambda: 1798505729)  # 台北 2026-12-29 08:55

    def get(path):
        reply = table[path.rsplit("/", 1)[1]]
        if isinstance(reply, Exception):
            raise reply
        return reply

    def yahoo(symbol):
        if symbol == "^DJI":
            raise OSError("offline")
        return SimpleNamespace(history=lambda period: None, history_metadata=metas.get(symbol, META))

    monkeypatch.setattr(adjusted, "_get", get)
    monkeypatch.setattr(market.yf, "Ticker", yahoo)
    market.fetch_market_indices.cache_clear()
    yield table
    market.fetch_market_indices.cache_clear()


def test_both_taiwan_indices_have_change_and_quote_time(replies):
    data = main.get_market_indices()
    assert data["taiex"] == {"value": 37870.34, "change": -169.68, "change_pct": -0.45,
                             "quoted_at": "2026-12-28T13:30:00+08:00"}
    assert (data["otc"]["value"], data["otc"]["change"]) == (288.87, -1.35)


@pytest.mark.parametrize("reply", [None, {"previousClose": 38040.02}, adjusted.SourceError("offline")])
def test_one_missing_index_does_not_blank_the_others(replies, reply):
    replies["IX0001"] = reply
    data = main.get_market_indices()
    assert data["taiex"] is None and data["otc"]["value"] == 288.87
    assert [i["value"] for i in data["global"]] == [None, 60574.96, 60574.96, 60574.96]  # 道瓊來源故障只空自己


def test_global_index_uses_quote_fields_with_local_session(replies):
    # 收盤後：報價時間晚於當日收盤；開盤前：報價時間早於當日開盤
    replies["yahoo"]["^IXIC"] = META | {"regularMarketTime": 1798496159, "exchangeTimezoneName": "America/New_York",
                                       "currentTradingPeriod": {"regular": {"start": 1798468200, "end": 1798491600}}}
    replies["yahoo"]["000001.SS"] = META | {
        "regularMarketTime": 1798441219, "exchangeTimezoneName": "Asia/Shanghai",
        "currentTradingPeriod": {"regular": {"start": 1798507800, "end": 1798527600}}}
    nasdaq, nikkei, shanghai = main.get_market_indices()["global"][1:]
    assert nikkei == {"name": "日經225", "value": 60574.96, "change_pct": 1.05,
                      "quoted_at": "2026-12-29T09:40:25+09:00", "is_open": True}
    assert nasdaq["quoted_at"].startswith("2026-12-28T") and nasdaq["is_open"] is False
    assert shanghai["quoted_at"].startswith("2026-12-28T") and shanghai["is_open"] is False


@pytest.mark.parametrize("field", ["regularMarketPrice", "previousClose", "regularMarketTime"])
def test_global_index_without_a_basis_is_blank(replies, field):
    replies["yahoo"]["^N225"] = {k: v for k, v in META.items() if k != field}
    assert main.get_market_indices()["global"][2] == {
        "name": "日經225", "value": None, "change_pct": None, "quoted_at": None, "is_open": False}
