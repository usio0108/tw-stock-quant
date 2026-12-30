import json
from datetime import date, datetime, timedelta, timezone

import pytest

from backend.data import daily_prices_sync as dps
from backend.data import market_db

D = date(2026, 10, 1)
TWSE_FIELDS = ["證券代號", "證券名稱", "成交股數", "成交筆數", "成交金額", "開盤價", "最高價", "最低價", "收盤價"]
TPEX_FIELDS = ["代號", "名稱", "收盤", "漲跌", "開盤", "最高", "最低", "成交股數", "成交金額(元)", "成交筆數"]


def _twse(day=D, close="2,510.00"):
    return {"stat": "OK", "date": f"{day:%Y%m%d}", "tables": [{}, {"fields": TWSE_FIELDS, "data": [
        ["2330", "台積電", "20,666,092", "57,634", "51,702,445,610", "2,490.00", "2,510.00", "2,485.00", close],
        ["6655", "科定", "465", "19", "57,657", "--", "--", "--", "--"]]}]}


def _tpex(day=D):
    data = [["6488", "環球晶", "1085.00", "+50.00", "1055.00", "1135.00", "1045.00", "24,330,441", "1,000", "39,220"],
            ["700001", "權證", "0.50", "0", "0.50", "0.50", "0.50", "1,000", "500", "1"]]
    return {"stat": "ok", "date": f"{day:%Y%m%d}", "tables": [
        {"fields": TPEX_FIELDS, "totalCount": 2, "data": data},
        {"fields": TPEX_FIELDS, "totalCount": 0, "data": []}]}


def _holiday(market, day):
    if market == "TWSE":
        return {"stat": "很抱歉，沒有符合條件的資料!"}
    return {"stat": "ok", "date": f"{day:%Y%m%d}", "tables": [{"fields": TPEX_FIELDS, "totalCount": 0, "data": []}]}


@pytest.fixture
def env(tmp_path, monkeypatch):
    """假時鐘＋假 _fetch；respond(market, day) 決定回應。"""
    monkeypatch.setattr(market_db, "DB_PATH", tmp_path / "market.db")

    class Env:
        clock = datetime(2026, 10, 10, 2, tzinfo=timezone(timedelta(hours=8)))
        requests: list = []

        def respond(self, market, day):
            return _twse(day) if market == "TWSE" else _tpex(day)

        def run(self, start=D, end=D):
            return dps.main(["--from", start.isoformat(), "--to", end.isoformat()])

        def query(self, sql):
            conn = market_db.connect()
            try:
                return conn.execute(sql).fetchall()
            finally:
                conn.close()

    env = Env()
    env.requests = []

    def fetch(url):
        market = "TWSE" if "twse.com.tw" in url else "TPEx"
        text = url.split("date=")[1].split("&")[0].replace("/", "")
        day = date(int(text[:4]), int(text[4:6]), int(text[6:]))
        env.requests.append((market, day))
        return env.respond(market, day)

    monkeypatch.setattr(dps, "_fetch", fetch)
    monkeypatch.setattr(dps, "now", lambda: env.clock)
    monkeypatch.setattr(dps.time, "sleep", lambda seconds: None)
    return env


def test_parses_both_markets_keeps_priceless_rows_and_skips_warrants(env):
    assert dps.parse_twse(_twse(), D) == [
        ("2330", 249000, 251000, 248500, 251000, 20666092, 51702445610, 57634),
        ("6655", None, None, None, None, 465, 57657, 19)]
    assert dps.parse_tpex(_tpex(), D) == [("6488", 105500, 113500, 104500, 108500, 24330441, 1000, 39220)]
    with pytest.raises(ValueError):
        dps.parse_twse(_twse(close="1.005"), D)
    with pytest.raises(ValueError):  # 有資料列卻沒有任何收盤價
        dps.parse_twse({**_twse(), "tables": [{"fields": TWSE_FIELDS, "data": _twse()["tables"][1]["data"][1:]}]}, D)


def test_holiday_is_logged_empty_and_succeeds(env, capsys):
    env.respond = _holiday
    assert env.run() == 0
    assert env.query("SELECT status, row_count FROM fetch_log") == [("empty", 0), ("empty", 0)]
    assert json.loads(capsys.readouterr().out)["markets"]["TPEx"]["empty"] == 1
    assert env.run() == 0 and len(env.requests) == 2  # 休市也算定案，重跑不再問


def test_same_day_data_is_refetched_and_overwritten_then_final_data_is_skipped(env, capsys):
    close = "SELECT close_cents FROM daily_prices_raw WHERE ticker='2330'"
    env.clock = env.clock.replace(day=1, hour=15)  # 交易日當天
    assert env.run() == 0 and env.run() == 0
    assert len(env.requests) == 4
    assert env.query("SELECT COUNT(*) FROM daily_prices_raw") == [(3,)]

    env.clock = env.clock.replace(day=2)
    env.respond = lambda m, d: _twse(d, close="2,500.00") if m == "TWSE" else _tpex(d)
    assert env.run() == 0
    assert env.query(close) == [(250000,)]
    assert env.query("SELECT COUNT(*) FROM daily_prices_raw") == [(3,)]

    capsys.readouterr()
    assert env.run() == 0
    assert len(env.requests) == 6  # 定案後不再請求
    assert json.loads(capsys.readouterr().out)["markets"]["TWSE"]["skipped"] == 1


@pytest.mark.parametrize("broken", ["wrong_date", "truncated"])
def test_bad_response_writes_nothing_for_that_market_only(env, broken):
    payload = _tpex(D - timedelta(days=1)) if broken == "wrong_date" else _tpex()
    if broken == "truncated":
        payload["tables"][0]["totalCount"] = 3
    env.respond = lambda m, d: _twse(d) if m == "TWSE" else payload
    assert env.run() == 1
    assert env.query("SELECT DISTINCT source FROM daily_prices_raw") == [("twse_mi_index",)]
    assert env.query("SELECT source, status FROM fetch_log ORDER BY id") == [
        ("twse_mi_index", "ok"), ("tpex_daily_quotes", "error")]


def test_stops_a_market_after_three_consecutive_errors(env, capsys):
    def respond(market, day):
        if market == "TPEx":
            raise OSError("blocked")
        return _twse(day)

    env.respond = respond
    assert env.run(D, D + timedelta(days=4)) == 1
    assert [m for m, _ in env.requests].count("TPEx") == 3
    summary = json.loads(capsys.readouterr().out)
    assert summary["markets"]["TWSE"]["ok"] == 5 and summary["markets"]["TPEx"]["error"] == 3


@pytest.mark.parametrize("argv", [["--from", "2026-10-02", "--to", "2026-10-01"],
                                  ["--from", "2026-10-01", "--to", "2026-10-11"],
                                  ["--to", "2026-10-01"]])
def test_rejects_bad_ranges(env, argv):
    with pytest.raises(SystemExit) as exit_info:
        dps.main(argv)
    assert exit_info.value.code == 2 and env.requests == []


def test_default_range_is_last_14_days_through_today(env):
    env.respond = _holiday
    assert dps.main([]) == 0
    days = sorted({d for _, d in env.requests})
    assert (days[0], days[-1], len(days)) == (date(2026, 9, 27), date(2026, 10, 10), 14)


def test_one_empty_market_on_a_trading_day_is_an_error_and_asked_again(env, capsys):
    env.respond = lambda m, d: _twse(d) if m == "TWSE" else _holiday(m, d)
    assert env.run() == 1
    assert "另一個市場有交易" in json.loads(capsys.readouterr().out)["errors"][0]
    env.respond = lambda m, d: _twse(d) if m == "TWSE" else _tpex(d)
    env.requests.clear()
    assert env.run() == 0
    assert [market for market, _ in env.requests] == ["TPEx"]
