"""分鐘 K（Fugle 歷史＋日內）的行為；假 Fugle 掛在 adjusted._get，不連外。"""
import calendar
from datetime import UTC, datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import HTTPException

from backend.data import market_db
from backend.data_service import main
from backend.data_service.sources import adjusted, minute, stock

HISTORY = ["2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24"]
TODAY = "2026-12-28"


def candle(day, clock="09:00", close=100):
    return {"date": f"{day}T{clock}:00.000+08:00", "open": 99, "high": 101.5, "low": 98, "close": close, "volume": 3}


@pytest.fixture
def fugle(monkeypatch):
    class Fake:
        live = [candle(TODAY), candle(TODAY, "13:30", 102)]
        paths: list = []
        down = ""

    fake = Fake()
    fake.paths = []

    def get(path):
        fake.paths.append(path)
        if fake.down and path.startswith(fake.down):
            raise adjusted.SourceError("offline")
        url = urlsplit(path)
        if "ticker" in url.path:
            return {"symbol": "2330", "date": TODAY, "limitUpPrice": 110, "limitDownPrice": 90}
        if url.path.startswith("intraday/"):
            return {"symbol": "2330", "data": fake.live}
        query = parse_qs(url.query)
        return {"symbol": "2330", "data": [candle(d) for d in HISTORY if query["from"][0] <= d <= query["to"][0]]}

    monkeypatch.setattr(adjusted, "_get", get)
    monkeypatch.setattr(market_db, "now", lambda: datetime(2026, 12, 28, 14, tzinfo=timezone(timedelta(hours=8))))
    for cached in (stock.fetch_candles, adjusted.ticker_info, minute._history):
        cached.cache_clear()
    yield fake
    for cached in (stock.fetch_candles, adjusted.ticker_info, minute._history):
        cached.cache_clear()


def days(data):
    return sorted({datetime.fromtimestamp(c["time"], UTC).strftime("%m-%d") for c in data["candles"]})


def test_history_and_today_are_joined_in_taipei_wall_clock_and_shares(fugle):
    data = main.get_candles("2330", "3mo", "60m")
    assert days(data) == ["12-21", "12-22", "12-23", "12-24", "12-28"]
    assert data["candles"][-1] == {"time": calendar.timegm((2026, 12, 28, 13, 30, 0)),
                                   "open": 99, "high": 101.5, "low": 98, "close": 102}
    assert data["volume"][-1]["value"] == 3000
    assert (data["limit_up"], data["limit_down"], data["source_status"]) == (110, 90, "fresh")


def test_day_periods_count_trading_days(fugle):
    assert days(main.get_candles("2330", "1d", "5m")) == ["12-28"]
    assert days(main.get_candles("2330", "3d", "5m")) == ["12-23", "12-24", "12-28"]
    # 假日或開盤前：日內 API 回上一個交易日，不可重複接上
    fugle.live = [candle("2026-12-24")]
    stock.fetch_candles.cache_clear()
    holiday = main.get_candles("2330", "1d", "5m")
    assert days(holiday) == ["12-24"] and len(holiday["candles"]) == 1


def test_refresh_only_asks_for_today(fugle):
    main.get_candles("2330", "5d", "5m")
    stock.fetch_candles.cache_clear()
    main.get_candles("2330", "5d", "5m")
    assert sum(p.startswith("historical/") for p in fugle.paths) == 1
    assert sum(p.startswith("intraday/candles") for p in fugle.paths) == 2


def test_today_failure_is_flagged_and_history_failure_is_503(fugle):
    fugle.down = "intraday/"
    data = main.get_candles("2330", "5d", "5m")
    assert days(data)[-1] == "12-24" and data["source_status"] == "cache_only"
    assert data["limit_up"] is None
    fugle.down = "historical/"
    minute._history.cache_clear()
    stock.fetch_candles.cache_clear()
    with pytest.raises(HTTPException) as error:
        main.get_candles("2330", "5d", "5m")
    assert error.value.status_code == 503


def test_unsupported_interval_is_404_without_network(fugle):
    with pytest.raises(HTTPException) as error:
        main.get_candles("2330", "5d", "2m")
    assert error.value.status_code == 404 and fugle.paths == []


def test_warmup_keeps_earlier_bars_for_indicators(fugle):
    warm = main.get_candles("2330", "1d", "5m", True)
    assert days(warm) == ["12-21", "12-22", "12-23", "12-24", "12-28"]
    assert warm["display_from"] == calendar.timegm((2026, 12, 28, 9, 0, 0))
