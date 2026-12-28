"""當日分時（Fugle 日內 1 分 K）；不連外。"""
import calendar

import pytest
from fastapi import HTTPException

from backend.data_service import main
from backend.data_service.sources import adjusted, intraday

DAY = "2026-11-12"


@pytest.fixture
def fugle(monkeypatch):
    replies = {
        "intraday/candles/3680?timeframe=1&sort=asc": {"date": DAY, "type": "EQUITY", "data": [
            {"date": f"{DAY}T09:00:00.000+08:00", "close": 431.5, "volume": 2, "average": 430.25},
            {"date": f"{DAY}T13:30:00.000+08:00", "close": 395.5, "volume": 3, "average": 412.84}]},
        "intraday/ticker/3680": {"date": DAY, "referencePrice": 425.5, "previousClose": 425.5},
        "intraday/candles/IX0001?timeframe=1&sort=asc": {"date": DAY, "type": "INDEX", "data": [
            {"date": f"{DAY}T09:00:00.000+08:00", "close": 37879.97, "volume": 14063776020}]},
        "intraday/ticker/IX0001": {"date": DAY, "previousClose": 38040.02},
    }

    def get(path):
        reply = replies[path]
        if isinstance(reply, Exception):
            raise reply
        return reply

    def clear():
        intraday.fetch_intraday.cache_clear()
        adjusted.ticker_info.cache_clear()

    monkeypatch.setattr(adjusted, "_get", get)
    clear()
    yield replies
    clear()


def test_stock_uses_reference_price_source_average_and_shares(fugle):
    data = main.get_stock_intraday("3680")
    assert data["prev_close"] == 425.5
    assert data["points"][-1] == {"time": calendar.timegm((2026, 11, 12, 13, 30, 0)), "price": 395.5,
                                  "avg_price": 412.84, "volume": 3000}


def test_index_has_previous_close_and_turnover_but_no_average(fugle):
    data = main.get_market_intraday()
    assert data["prev_close"] == 38040.02
    assert data["points"][0]["avg_price"] is None and data["points"][0]["volume"] == 14063776020


def test_reference_of_another_day_is_not_used(fugle):
    fugle["intraday/ticker/3680"]["date"] = "2026-11-13"
    assert main.get_stock_intraday("3680")["prev_close"] is None


@pytest.mark.parametrize(("reply", "status"), [
    (None, 404), ({"date": DAY, "type": "EQUITY", "data": []}, 404), (adjusted.SourceError("offline"), 503)])
def test_no_trades_and_source_failure_are_different(fugle, reply, status):
    fugle["intraday/candles/3680?timeframe=1&sort=asc"] = reply
    with pytest.raises(HTTPException) as error:
        main.get_stock_intraday("3680")
    assert error.value.status_code == status
