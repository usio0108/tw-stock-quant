"""全市場籌碼同步；不連外。"""
import json
from datetime import date, datetime, timedelta, timezone

import pytest

from backend.data import announcements_sync, chip_sync, market_db

DAY = date(2026, 12, 28)
T86 = {"stat": "OK", "date": "20261228", "fields": ["證券代號", "證券名稱", "外陸資買賣超股數(不含外資自營商)", "投信買賣超股數", "自營商買賣超股數"],
       "data": [["2330", "台積電   ", "-805,739", "919,093", "75,220"]]}


def tpex_row(total="749,677"):
    row = ["0"] * 24
    row[0], row[4], row[10], row[13], row[22], row[23] = "6488", "-1,706,767", "-1,706,767", "2,497,800", "-41,356", total
    return row


def tpex(rows, fields=None):
    return {"stat": "ok", "date": "20261228", "tables": [{"fields": fields or [], "data": rows, "totalCount": len(rows)}]}


MARGN = {"stat": "OK", "date": "20261228", "tables": [{"fields": ["項目"], "data": [["融資"]]}, {
    "fields": ["代號", "名稱", "買進", "賣出", "現金償還", "前日餘額", "今日餘額", "次一營業日限額", "買進", "賣出", "現券償還", "前日餘額", "今日餘額"],
    "data": [["2330", "台積電", "153", "628", "10", "27,570", "27,085", "6,483,091", "3", "12", "0", "19", "28"]]}]}
BALANCE = tpex([["6488", "7,925", "8,006", "0"]], ["代號", "前資餘額(張)", "資餘額", "券餘額"])


def test_each_market_gives_the_same_columns():
    assert chip_sync.parse_twse_institutional(T86, DAY) == [("2330", -805_739, 919_093, 75_220)]
    assert chip_sync.parse_tpex_institutional(tpex([tpex_row()]), DAY) == [("6488", -1_706_767, 2_497_800, -41_356)]
    assert chip_sync.parse_twse_margin(MARGN, DAY) == [("2330", 27_085, 28)]
    assert chip_sync.parse_tpex_margin(BALANCE, DAY) == [("6488", 8_006, 0)]


def test_changed_or_wrong_pages_are_errors_and_holidays_are_not():
    with pytest.raises(ValueError, match="合計對不上"):
        chip_sync.parse_tpex_institutional(tpex([tpex_row("1")]), DAY)
    with pytest.raises(ValueError, match="日期"):
        chip_sync.parse_twse_institutional({**T86, "date": "20261225"}, DAY)
    with pytest.raises(ValueError, match="stat"):
        chip_sync.parse_twse_margin({"stat": "查詢過於頻繁"}, DAY)
    assert chip_sync.parse_twse_institutional({"stat": "很抱歉，沒有符合條件的資料!"}, DAY) == []
    assert chip_sync.parse_tpex_institutional(tpex([]), DAY) == []


@pytest.fixture
def pages(tmp_path, monkeypatch):
    monkeypatch.setattr(market_db, "DB_PATH", tmp_path / "market.db")
    clock = [datetime(2026, 12, 28, 17, tzinfo=timezone(timedelta(hours=8)))]
    for module in (chip_sync, announcements_sync):
        monkeypatch.setattr(module, "now", lambda: clock[0])
    monkeypatch.setattr(chip_sync.time, "sleep", lambda seconds: None)
    asked = []

    def fetch(url):
        asked.append(url)
        if "tdcc" in url:
            return "資料日期,證券代號,持股分級,占集保庫存數比例%\n20261224,2330  ,15,84.09\n20261224,2330  ,14,1.0\n"
        if "t187ap03_L" in url:
            return json.dumps([{"公司代號": "2330", "已發行普通股數或TDR原股發行股數": "25932365000"}])
        if "t187ap03_O" in url:
            return json.dumps([{"SecuritiesCompanyCode": "6488", "IssueShares": "478113000"}])
        return json.dumps(T86 if "T86" in url else MARGN if "MI_MARGN" in url else BALANCE if "margin" in url else tpex([tpex_row()]))
    monkeypatch.setattr(chip_sync, "_fetch", fetch)
    return asked, clock


def test_same_day_pages_are_fetched_again_until_final(pages):
    asked, clock = pages
    with market_db.connect() as conn:
        assert chip_sync.sync(conn, DAY, DAY) == {"status": "ok", "pages": 4, "holidays": 0, "skipped": 0, "rows": 4, "errors": []}
        clock[0] += timedelta(days=1)
        assert chip_sync.sync(conn, DAY, DAY)["pages"] == 4  # 當天抓的可能還沒公布完
        assert chip_sync.sync(conn, DAY, DAY)["skipped"] == 4
        assert conn.execute("SELECT ticker, foreign_net, trust_net, margin_balance, short_balance FROM chip_daily").fetchall() == [
            ("2330", -805_739, 919_093, 27_085, 28), ("6488", -1_706_767, 2_497_800, 8_006, 0)]
        assert conn.execute("SELECT ticker, as_of, ratio FROM big_holders").fetchall() == [("2330", "2026-12-24", 84.09)]
        assert conn.execute("SELECT * FROM issued_shares ORDER BY 1").fetchall()[1][:2] == ("6488", 478_113_000)


def test_an_empty_page_on_a_trading_day_is_an_error_not_a_holiday(pages, monkeypatch):
    _, clock = pages
    clock[0] += timedelta(days=1)
    monkeypatch.setattr(chip_sync, "_fetch", lambda url: json.dumps({"stat": "很抱歉，沒有符合條件的資料!"} if "twse" in url else tpex([])))
    with market_db.connect() as conn:
        assert chip_sync.sync_days(conn, [DAY])["holidays"] == 4
        conn.execute("INSERT INTO daily_prices_raw(ticker, trade_date, close_cents, volume_shares, turnover_twd, trades, source, fetched_at)"
                     " VALUES ('2330', ?, 1, 1, 1, 1, 'x', 'x')", (DAY.isoformat(),))
        conn.commit()
        assert len(chip_sync.sync_days(conn, [DAY])["errors"]) >= 4  # 先前記成休市的也會重抓
