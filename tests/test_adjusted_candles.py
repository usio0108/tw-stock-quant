"""日/週/月 K（Fugle 還原日 K＋market.db）的行為；假 Fugle 掛在 adjusted._get，不連外。"""
import io
import json
import sqlite3
import urllib.error
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import HTTPException

from backend.data import market_db
from backend.data_service import main
from backend.data_service.sources import adjusted, stock

REAL_GET = adjusted._get
TODAY = "2026-12-28"  # 週一


def bar(close, volume=1000):
    return {"open": close, "high": close + 1, "low": close - 1, "close": close, "volume": volume}


def weekdays(first, last, close=100):
    day, end = date.fromisoformat(first), date.fromisoformat(last)
    bars = {}
    while day <= end:
        if day.weekday() < 5:
            bars[day.isoformat()] = bar(close)
        day += timedelta(days=1)
    return bars


def traded(price, reference, lots=17):
    return {"symbol": "2330", "date": TODAY, "referencePrice": reference, "openPrice": price,
            "highPrice": price, "lowPrice": price, "closePrice": price, "total": {"tradeVolume": lots}}


class Fugle:
    def __init__(self):
        self.now = datetime(2026, 12, 28, 10, tzinfo=timezone(timedelta(hours=8)))
        self.bars = weekdays("2024-01-01", "2026-12-25")
        self.quote = {"symbol": "2330", "date": TODAY, "referencePrice": 100}
        self.ticker = {"symbol": "2330", "date": TODAY, "limitUpPrice": 110, "limitDownPrice": 90}
        self.fails = lambda start, end: False
        self.asked = []  # 歷史查詢的 (from, to)

    def get(self, path):
        url = urlsplit(path)
        if url.path.startswith("intraday/ticker/"):
            return self.ticker
        if url.path.startswith("intraday/"):
            return self.quote
        query = parse_qs(url.query)
        start, end = query["from"][0], query["to"][0]
        assert (date.fromisoformat(end) - date.fromisoformat(start)).days <= 364  # 真實 API 超過回 400
        assert query["adjusted"] == ["true"]
        self.asked.append((start, end))
        if self.fails(start, end):
            raise adjusted.SourceError("Fugle 回應 HTTP 429")
        data = [{"date": day, **row} for day, row in sorted(self.bars.items()) if start <= day <= end]
        return {"symbol": "2330", "adjusted": True, "data": data} if data else None

    def restart(self):
        stock.fetch_candles.cache_clear()
        adjusted.quote.cache_clear()
        adjusted.ticker_info.cache_clear()

    def later(self):
        self.now += timedelta(minutes=11)
        self.restart()


@pytest.fixture
def fugle(tmp_path, monkeypatch):
    fake = Fugle()
    monkeypatch.setattr(market_db, "DB_PATH", tmp_path / "market.db")
    monkeypatch.setattr(market_db, "now", lambda: fake.now)
    monkeypatch.setattr(adjusted, "_get", fake.get)
    fake.restart()
    yield fake
    fake.restart()


def get(period="6mo", interval="1d"):
    return main.get_candles("2330", period, interval)


def stored():
    with closing(sqlite3.connect(market_db.DB_PATH)) as conn:
        return conn.execute("SELECT * FROM daily_prices_adjusted ORDER BY trade_date").fetchall()


def closes(data):
    return {c["close"] for c in data["candles"]}


def test_first_load_survives_restart_without_refetch(fugle):
    first = get()
    assert first["candles"][0]["time"] == "2026-06-29" and first["candles"][-1]["time"] == "2026-12-25"
    assert first["limit_up"] == 110 and first["source_status"] == "fresh" and first["stale_adjust"] is False
    fugle.restart()
    assert get() == first
    assert len(fugle.asked) == 1


def test_ex_dividend_shift_reloads_everything_on_one_basis(fugle):
    assert closes(get("2y")) == {100}
    assert closes(get("1mo")) == {100}  # 留在 TTL 快取裡
    fugle.bars = weekdays("2024-01-01", "2026-12-25", close=90)
    fugle.quote["referencePrice"] = 90
    fugle.now += timedelta(minutes=11)
    fresh = get("6mo")
    assert closes(fresh) == {90} and fresh["stale_adjust"] is False
    assert closes(get("1mo")) == {90}  # 其他週期的快取一併作廢
    assert {row[5] for row in stored()} == {9000}


@pytest.mark.parametrize("fault", ["reload_error", "reload_missing_date"])
def test_failed_reload_keeps_old_basis_and_recovers(fugle, fault):
    get()
    before = stored()
    # 小額配息：價差在一個跳動單位內，參考價檢查擋不住
    shifted = weekdays("2024-01-01", "2026-12-25", close=99.9)
    fugle.bars = dict(shifted)
    fugle.quote = traded(99.9, reference=99.9)
    if fault == "reload_error":
        fugle.fails = lambda start, end: start < "2026-12-01"  # 尾端成功、整段重抓失敗
    else:
        del fugle.bars["2026-08-12"]
    fugle.later()
    data = get()
    assert data["stale_adjust"] is True
    assert closes(data) == {100} and data["candles"][-1]["time"] == "2026-12-25"  # 不接新基準的今日棒
    assert stored() == before
    fugle.bars, fugle.fails = shifted, lambda start, end: False
    fugle.restart()
    data = get()
    assert data["stale_adjust"] is False and closes(data) == {99.9}


def test_failed_reload_found_within_ten_minutes_is_still_reported(fugle):
    get()
    before = stored()
    fugle.bars = weekdays("2024-01-01", "2026-12-25", close=90)
    fugle.fails = lambda start, end: start < "2026-12-01"
    with pytest.raises(HTTPException) as error:  # 往回補會先核對尾端
        get("2y")
    assert error.value.status_code == 503 and stored() == before
    assert get()["stale_adjust"] is True


def test_tail_failure_serves_stored_rows_as_cache_only(fugle):
    first = get()
    fugle.fails = lambda start, end: True
    fugle.later()
    data = get()
    assert data["source_status"] == "cache_only" and data["candles"] == first["candles"]
    with pytest.raises(HTTPException) as error:  # 庫存不夠的區間不能拿部分資料充數
        get("2y")
    assert error.value.status_code == 503


def test_todays_bar_appended_then_replaced_by_history(fugle):
    fugle.quote = traded(105, reference=100)
    data = get()
    assert data["candles"][-1] == {"time": TODAY, "open": 105, "high": 105, "low": 105, "close": 105}
    assert data["volume"][-1]["value"] == 17000
    assert all(row[1] != TODAY for row in stored())
    fugle.bars[TODAY] = bar(106, volume=20_000)
    fugle.later()
    data = get()
    assert [c["time"] for c in data["candles"]].count(TODAY) == 1
    assert data["candles"][-1]["close"] == 106 and data["volume"][-1]["value"] == 20_000


def test_ex_day_reference_mismatch_does_not_append_today(fugle):
    fugle.quote = traded(91, reference=90)  # 歷史尚未還原
    data = get()
    assert data["candles"][-1]["time"] == "2026-12-25"
    assert data["source_status"] == "cache_only"


@pytest.mark.parametrize(("up", "down", "expected"), [
    (98.15, 80.35, (98.15, 80.35, False, TODAY)),
    (99999.95, 0.01, (None, None, True, TODAY)),  # 無漲跌幅限制，不是缺資料
    (9999.95, 0.01, (None, None, True, TODAY)),
    (99999.95, 80.35, (None, None, False, None)),  # 只有一邊是極端值：不可信，當成未知
    (None, 80.35, (None, None, False, None)),
])
def test_exchange_price_limits(fugle, up, down, expected):
    fugle.ticker |= {"limitUpPrice": up, "limitDownPrice": down}
    data = get()
    assert tuple(data[k] for k in ("limit_up", "limit_down", "no_price_limit", "limit_date")) == expected


def test_interrupted_backward_extension_raises_then_resumes(fugle):
    get()
    fugle.fails = lambda start, end: start < "2025-01-01"
    with pytest.raises(HTTPException) as error:
        get("max")
    assert error.value.status_code == 503 and "429" in error.value.detail
    reached = stored()[0][1]
    assert "2025-01-01" <= reached < "2026-01-01"
    fugle.fails, fugle.asked = lambda start, end: False, []
    fugle.restart()
    assert get("max")["candles"][0]["time"] == "2024-01-01"
    # 第一筆是尾端核對，其後只往更早要，不重抓已存區塊
    assert fugle.asked[0][1] == TODAY and all(end < reached for _, end in fugle.asked[1:])


def test_new_listing_is_not_refetched(fugle):
    fugle.bars = weekdays("2026-03-02", "2026-12-25")
    assert get("max")["candles"][0]["time"] == "2026-03-02"
    assert len(fugle.asked) == 2  # 首次一段，往前第一段 404 就停
    fugle.restart()
    assert get("max")["candles"][0]["time"] == "2026-03-02"
    assert len(fugle.asked) == 2


@pytest.mark.parametrize(("interval", "labels"), [
    ("1wk", ["2026-11-30", "2026-12-07"]), ("1mo", ["2026-11-01", "2026-12-01"]),
])
def test_weekly_and_monthly_aggregation(fugle, interval, labels):
    def row(o, h, low, c, v):
        return {"open": o, "high": h, "low": low, "close": c, "volume": v}

    second = "2026-12-07" if interval == "1wk" else "2026-12-04"
    first = "2026-11-30" if interval == "1wk" else "2026-11-27"
    fugle.bars = {first: row(10, 12, 9, 11, 100), "2026-12-01" if interval == "1wk" else "2026-11-30":
                  row(11, 15, 10, 14, 200), second: row(20, 21, 19, 20.5, 300),
                  "2026-12-08": row(21, 25, 18, 24, 400)}
    fugle.quote["referencePrice"] = 24
    data = get("max", interval)
    assert data["candles"] == [
        {"time": labels[0], "open": 10, "high": 15, "low": 9, "close": 14},
        {"time": labels[1], "open": 20, "high": 25, "low": 18, "close": 24},
    ]
    assert [v["value"] for v in data["volume"]] == [300, 700]


def test_missing_key_is_503(fugle, monkeypatch):
    monkeypatch.setattr(adjusted, "_get", REAL_GET)
    monkeypatch.delenv("FUGLE_API_KEY", raising=False)
    monkeypatch.setattr(adjusted.urllib.request, "urlopen", lambda *a, **k: pytest.fail("不應連外"))
    with pytest.raises(HTTPException) as error:
        get()
    assert error.value.status_code == 503 and "FUGLE_API_KEY" in error.value.detail


@pytest.mark.parametrize(("code", "status", "body"), [
    (401, 503, None), (404, 404, None), (None, 503, b"<html>"),
    (None, 503, json.dumps({"symbol": "2330", "adjusted": False, "data": []}).encode()),
])
def test_http_responses_are_checked_without_leaking_the_key(fugle, monkeypatch, code, status, body):
    def urlopen(request, timeout):
        assert request.get_header("X-api-key") == "secret-key"
        if code:
            raise urllib.error.HTTPError(request.full_url, code, "x", {}, None)
        return io.BytesIO(body)

    monkeypatch.setattr(adjusted, "_get", REAL_GET)
    monkeypatch.setenv("FUGLE_API_KEY", "secret-key")
    monkeypatch.setattr(adjusted.urllib.request, "urlopen", urlopen)
    with pytest.raises(HTTPException) as error:
        get()
    assert error.value.status_code == status and "secret-key" not in error.value.detail


@pytest.mark.parametrize(("period", "interval", "first"), [
    ("1mo", "1d", "2026-11-30"), ("1y", "1wk", "2025-12-22"), ("5y", "1mo", "2024-01-01")])
def test_warmup_returns_earlier_bars_and_marks_where_display_starts(fugle, period, interval, first):
    plain = main.get_candles("2330", period, interval)
    warm = main.get_candles("2330", period, interval, True)
    assert plain["candles"][0]["time"] == plain["display_from"] == warm["display_from"] == first
    assert warm["candles"][-len(plain["candles"]):] == plain["candles"]
    if interval != "1mo":  # 月 K 已經是全部歷史
        assert len(warm["candles"]) > len(plain["candles"])


def test_failed_warmup_still_serves_the_requested_range(fugle):
    get()
    fugle.later()
    fugle.fails = lambda start, end: start < "2025-12-01"
    warm = main.get_candles("2330", "6mo", "1d", True)
    assert warm["candles"][-1]["time"] == "2026-12-25" and warm["display_from"] == "2026-06-29"


def test_quote_gives_todays_price_and_reference_for_any_interval(fugle):
    fugle.quote = traded(103, 100)
    assert get(interval="1wk")["quote"] == {"date": TODAY, "price": 103, "reference": 100}
    fugle.quote = {"symbol": "2330", "date": TODAY, "referencePrice": 100}  # 今天還沒成交
    fugle.restart()
    assert get()["quote"] == {"date": TODAY, "price": None, "reference": 100}


def test_another_process_extending_history_is_not_overwritten(fugle):
    adjusted.load("2330", date(2026, 6, 1))
    fugle.later()
    real, interrupted = adjusted._fetch_range, []

    def backfill_finishes_first(ticker, start, end):
        rows = real(ticker, start, end)
        if not interrupted:
            interrupted.append(True)
            with closing(market_db.connect()) as conn, conn:  # 另一個容器剛補到 2024 年
                conn.execute("UPDATE adjusted_history SET covered_from='2024-01-01', fetched_at=?", (fugle.now.isoformat(),))
        return rows

    adjusted._fetch_range = backfill_finishes_first
    try:
        adjusted.load("2330", date(2026, 6, 1))
    finally:
        adjusted._fetch_range = real
    with closing(market_db.connect()) as conn:
        assert conn.execute("SELECT covered_from FROM adjusted_history").fetchone() == ("2024-01-01",)


def test_a_missing_open_uses_the_close_but_other_gaps_are_rejected(fugle):
    fugle.bars["2026-12-22"] = {**bar(100), "open": None}
    rows, _, _ = adjusted.load("2330", date(2026, 6, 1))
    assert next(row for row in rows if row["time"] == "2026-12-22")["open"] == 100
    fugle.bars["2026-12-23"] = {**bar(100), "close": None}
    with pytest.raises(adjusted.SourceError):
        adjusted._fetch_range("2330", date(2026, 12, 1), date(2026, 12, 25))
