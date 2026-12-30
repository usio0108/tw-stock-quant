"""月營收與公布日；不連外。"""
import json
from datetime import date, datetime, timedelta, timezone

import pytest

from backend.data import announcements_sync, market_db
from backend.data import monthly_revenue_sync as sync
from backend.data_service.sources import official_statements

NOV = date(2026, 11, 1)


def page(rows, month="11511", prior="1"):
    return [{"出表日期": "1151210", "資料年月": month, "公司代號": ticker, "營業收入-當月營收": value, "營業收入-上月營收": "9",
             "營業收入-去年當月營收": prior} for ticker, value in rows.items()]


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(market_db, "DB_PATH", tmp_path / "market.db")

    class Env:
        clock = datetime(2026, 12, 10, 2, tzinfo=timezone(timedelta(hours=8)))
        pages: dict = {}

        def run(self):
            return sync.main()

    env = Env()
    env.pages = {"sii": page({"1101": "7"}), "otc": page({"6488": "7"})}

    def fetch(url):
        result = env.pages["otc" if "tpex" in url else "sii"]
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(official_statements, "_fetch", fetch)
    monkeypatch.setattr(announcements_sync, "now", lambda: env.clock)
    return env


def announce(title, spoken_at="2026-12-10T13:53:00+08:00"):
    with market_db.connect() as conn:
        conn.execute("INSERT INTO announcements(ticker, spoken_at, title, source, fetched_at) VALUES ('2330',?,?,'x','x')",
                     (spoken_at, title))


def test_release_is_between_the_last_check_without_it_and_the_first_with_it(env):
    assert env.run() == 0
    env.clock += timedelta(days=1)
    env.pages["sii"] = page({"2330": "561906541"})
    assert env.run() == 0
    env.clock += timedelta(days=1)
    assert env.run() == 0  # 沒變就不再寫
    assert sync.release_dates("2330") == {"2026-11": {
        "announced_at": None, "absent_at": "2026-12-10T02:00:00+08:00", "first_seen_at": "2026-12-11T02:00:00+08:00"}}
    with market_db.connect() as conn:
        assert conn.execute("SELECT revenue FROM monthly_revenue WHERE ticker='2330'").fetchall() == [(561_906_541_000,)]


def test_data_present_on_the_first_check_has_no_known_release(env):
    env.pages["sii"] = page({"2330": "5"})
    assert env.run() == 0
    assert sync.release_dates("2330")["2026-11"]["absent_at"] is None


def test_failed_check_does_not_count_as_absence(env):
    assert env.run() == 0
    env.clock += timedelta(days=1)
    env.pages["sii"] = OSError("blocked")
    assert env.run() == 1
    env.clock += timedelta(days=1)
    env.pages["sii"] = page({"2330": "5"})
    assert env.run() == 0
    assert sync.release_dates("2330")["2026-11"]["absent_at"] == "2026-12-10T02:00:00+08:00"


def test_revision_adds_a_row_and_keeps_the_first_release(env, capsys):
    assert env.run() == 0
    for value in ("5", "6", "5"):  # 改回原值也算一次更正
        env.clock += timedelta(days=1)
        env.pages["sii"] = page({"2330": value})
        assert env.run() == 0
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["revised"] == 1
    assert sync.release_dates("2330")["2026-11"]["first_seen_at"] == "2026-12-11T02:00:00+08:00"
    with market_db.connect() as conn:
        assert [r[0] for r in conn.execute("SELECT revenue FROM monthly_revenue WHERE ticker='2330' ORDER BY first_seen_at")] == [5000, 6000, 5000]


@pytest.mark.parametrize(("title", "matches"), [
    ("台積公司2026年11月營收報告", True), ("公告本公司115年11月份自結合併營業收入", True),
    ("更正本公司115年11月營收公告", False), ("公告本公司115年10月營收", False), ("公告本公司115年1月營收", False),
    ("公告本公司之子公司115年11月自結營收", False), ("本公司115年11月董事會決議", False)])
def test_company_announcement_gives_the_exact_time(env, title, matches):
    env.clock += timedelta(days=1)
    env.pages["sii"] = page({"2330": "5"})
    assert env.run() == 0
    announce(title)
    assert (sync.release_dates("2330")["2026-11"]["announced_at"] == "2026-12-10T13:53:00+08:00") is matches


def test_empty_table_is_an_error_and_writes_nothing(env):
    env.pages["sii"] = []
    assert env.run() == 1
    assert sync.release_dates("1101") == {} and sync.release_dates("6488") != {}


def test_next_month_is_added_beside_the_previous_one(env):
    assert env.run() == 0
    env.clock = env.clock.replace(year=2027, month=1, day=8)
    env.pages["sii"] = page({"1101": "8"}, month="11512")
    assert env.run() == 0
    dates = sync.release_dates("1101")
    assert list(dates) == ["2026-12", "2026-11"] and dates["2026-12"]["absent_at"] == "2026-12-10T02:00:00+08:00"


def test_no_database_means_no_dates(env):
    assert sync.release_dates("2330") == {}
    assert sync.official_amounts("2330", NOV) is None


def test_prior_year_is_filled_into_old_rows_without_counting_as_a_revision(env, capsys):
    with market_db.connect() as conn:  # 升級前的資料庫沒有這一欄
        conn.execute("ALTER TABLE monthly_revenue DROP COLUMN prior_year_revenue")
        conn.execute("INSERT INTO monthly_revenue(ticker, month, revenue, first_seen_at)"
                     " VALUES ('2330', '2026-11', 5000, '2026-12-09T02:00:00+08:00')")
    env.pages["sii"] = page({"2330": "5"})
    assert env.run() == 0
    assert json.loads(capsys.readouterr().out)["revised"] == 0
    assert sync.official_amounts("2330", env.clock.date())["period_amounts"] == {
        "2026-11-01": {"revenue": 5000}, "2025-11-01": {"revenue": 1000}}
    assert sync.official_amounts("2330", date(2026, 12, 8)) is None  # 當時還沒抓到


def test_restated_prior_year_is_kept_as_a_revision(env):
    env.pages["sii"] = page({"2330": "5"})
    assert env.run() == 0
    env.clock += timedelta(days=1)
    env.pages["sii"] = page({"2330": "5"}, prior="2")
    assert env.run() == 0
    first_day = (env.clock - timedelta(days=1)).date()
    assert sync.official_amounts("2330", env.clock.date())["period_amounts"]["2025-11-01"] == {"revenue": 2000}
    assert sync.official_amounts("2330", first_day)["period_amounts"]["2025-11-01"] == {"revenue": 1000}
