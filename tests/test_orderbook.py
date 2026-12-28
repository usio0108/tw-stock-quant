"""五檔報價（Fugle 日內報價）；不連外。"""
import pytest
from fastapi import HTTPException

from backend.data_service import main
from backend.data_service.sources import adjusted

QUOTE = {"symbol": "2330", "date": "2026-12-28", "referencePrice": 2120, "lastUpdated": 1798435800000000,
         "bids": [{"price": 2115, "size": 180}, {"price": 2110.5, "size": 251}],
         "asks": [{"price": 2120, "size": 356}]}


@pytest.fixture
def quote(monkeypatch):
    payload = dict(QUOTE)
    monkeypatch.setattr(adjusted, "_get", lambda path: payload)
    adjusted.quote.cache_clear()
    yield payload
    adjusted.quote.cache_clear()


def test_book_keeps_order_volume_and_source_time(quote):
    assert main.get_orderbook("2330") == {
        "bids": [{"price": 2115, "volume": 180}, {"price": 2110.5, "volume": 251}],
        "asks": [{"price": 2120, "volume": 356}],
        "quoted_at": "2026-12-28T13:30:00+08:00", "is_trial": False, "is_close": False}


def test_trial_market_order_and_one_sided_book(quote):
    quote |= {"isTrial": True, "isClose": True, "bids": [{"price": 0, "size": 9}]}
    del quote["asks"], quote["lastUpdated"]
    data = main.get_orderbook("2330")
    assert data["bids"] == [{"price": None, "volume": 9}] and data["asks"] == []
    assert data["quoted_at"] is None and data["is_trial"] and data["is_close"]


@pytest.mark.parametrize(("failure", "status"), [(None, 404), (adjusted.SourceError("offline"), 503)])
def test_no_quote_and_source_failure_are_different(quote, monkeypatch, failure, status):
    def get(path):
        if failure:
            raise failure

    monkeypatch.setattr(adjusted, "_get", get)
    with pytest.raises(HTTPException) as error:
        main.get_orderbook("2330")
    assert error.value.status_code == status
