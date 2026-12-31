"""每日估值同步；不連外。"""
from contextlib import closing
from datetime import date, datetime, timedelta, timezone

import pytest

from backend.data import market_db, valuation_sync

DAY = date(2022, 1, 3)
TWSE = {"stat": "OK", "date": "20220103", "fields": ["證券代號", "證券名稱", "收盤價", "殖利率(%)", "股利年度", "本益比", "股價淨值比", "財報年/季"],
        "data": [["1101", "台泥", "47.45", "7.10", 109, "13.91", "1.49", "110/3"], ["1102", "虧損", "10", "0.00", 109, "-", "0.80", "110/3"]]}
TPEX = {"stat": "ok", "date": "20220103", "tables": [{"totalCount": 1, "fields": ["股票代號", "公司名稱", "本益比", "每股股利", "股利年度", "殖利率(%)", "股價淨值比"],
        "data": [["1240", "茂生農經  ", "13.08", "2.5", 110, "4.91", "1.56"]]}]}


@pytest.fixture
def source(tmp_path, monkeypatch):
    monkeypatch.setattr(market_db, "DB_PATH", tmp_path / "market.db")
    monkeypatch.setattr(valuation_sync, "now", lambda: datetime(2026, 12, 31, 3, tzinfo=timezone(timedelta(hours=8))))
    monkeypatch.setattr(valuation_sync.time, "sleep", lambda seconds: None)
    pages, asked = {"twse": TWSE, "tpex": TPEX}, []

    def fetch(url):
        asked.append(url)
        return pages["twse" if "twse" in url else "tpex"]
    monkeypatch.setattr(valuation_sync, "_fetch", fetch)
    return pages, asked


def test_stores_both_markets_once_and_keeps_missing_ratios_empty(source):
    _, asked = source
    with closing(market_db.connect()) as conn:
        assert valuation_sync.sync_days(conn, [DAY])["rows"] == 3
        assert conn.execute("SELECT * FROM daily_valuation ORDER BY ticker").fetchall() == [
            ("1101", "2022-01-03", 13.91, 1.49, 7.1), ("1102", "2022-01-03", None, 0.8, 0.0), ("1240", "2022-01-03", 13.08, 1.56, 4.91)]
        assert valuation_sync.sync_days(conn, [DAY])["skipped"] == 2 and len(asked) == 2


@pytest.mark.parametrize("change, message", [({"date": "20220104"}, "不符"), ({"stat": "查詢過於頻繁"}, "異常"),
                                             ({"stat": "很抱歉，沒有符合條件的資料!"}, "卻是空的")])
def test_a_wrong_or_empty_page_on_a_trading_day_is_an_error(source, change, message):
    pages, _ = source
    pages["twse"] = TWSE | change
    with closing(market_db.connect()) as conn:
        with conn:
            conn.execute("INSERT INTO daily_prices_raw VALUES ('1101','2022-01-03',1,1,1,1,1,1,1,'twse','x')")
        result = valuation_sync.sync_days(conn, [DAY])
        assert message in result["errors"][0] and conn.execute("SELECT COUNT(*) FROM daily_valuation").fetchone()[0] == 1


def test_a_holiday_is_not_an_error(source):
    pages, _ = source
    pages.update(twse={"stat": "很抱歉，沒有符合條件的資料!"}, tpex=TPEX | {"tables": [TPEX["tables"][0] | {"data": [], "totalCount": 0}]})
    with closing(market_db.connect()) as conn:
        assert valuation_sync.sync_days(conn, [DAY]) == {"status": "ok", "pages": 2, "skipped": 0, "rows": 0, "errors": []}
