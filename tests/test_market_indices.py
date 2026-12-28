"""大盤與國際指數；不連外。"""
from types import SimpleNamespace

import pandas as pd
import pytest

from backend.data_service import main
from backend.data_service.sources import adjusted, market

TAIEX = {"previousClose": 38040.02, "closePrice": 37870.34, "lastUpdated": 1798435800000000}
OTC = {"previousClose": 290.22, "closePrice": 288.87, "lastUpdated": 1798435800000000}


@pytest.fixture
def replies(monkeypatch):
    table = {"IX0001": TAIEX, "IX0043": OTC}

    def get(path):
        reply = table[path.rsplit("/", 1)[1]]
        if isinstance(reply, Exception):
            raise reply
        return reply

    def yahoo(symbol):
        if symbol == "^DJI":
            raise OSError("offline")
        return SimpleNamespace(history=lambda period: pd.DataFrame({"Close": [100.0, 110.0]}))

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
    # 道瓊來源故障只少自己
    assert [i["name"] for i in data["global"]] == ["那斯達克", "日經225", "上證指數"]
    assert data["global"][0] == {"name": "那斯達克", "value": 110, "change_pct": 10}
