"""管理頁的任務狀態與紀錄；不連外。"""
from datetime import datetime, timedelta, timezone

import pytest

from backend.data import market_db
from backend.data_service import admin, main

NOW = datetime(2026, 12, 30, 9, tzinfo=timezone(timedelta(hours=8)))


@pytest.fixture
def log(tmp_path, monkeypatch):
    monkeypatch.setattr(market_db, "DB_PATH", tmp_path / "market.db")
    monkeypatch.setattr(market_db, "now", lambda: NOW)

    def add(source, endpoint, status, hours_ago=7, error=None):
        at = (NOW - timedelta(hours=hours_ago)).isoformat()
        with market_db.connect() as conn:
            market_db.log_fetch(conn, source, endpoint, at, at, status, 5, error)
    return add


def state(name):
    return next(task for task in main.get_admin_status()["tasks"] if task["id"] == name)


def test_state_follows_the_latest_try_of_each_page(log):
    market_db.connect().close()
    assert state("chip")["state"] == "never"
    log("twse_t86", "a", "error", 7, "HTTP 502")
    log("twse_margin", "b", "ok", 7)
    assert (state("chip")["state"], state("chip")["failing"]) == ("partial", 1)
    log("twse_t86", "a", "ok", 6)
    assert state("chip")["state"] == "ok"
    log("financials", "x", "error", 6)
    assert state("financials")["state"] == "error"


def test_old_success_is_stale_and_old_errors_are_not_current(log):
    log("financials", "a", "ok", 50)
    log("financials", "b", "error", 50)
    assert state("financials")["state"] == "stale"
    with market_db.connect() as conn:
        conn.execute("INSERT INTO technical_scan VALUES ('1102','2026-12-29','evaluated',1,95,1,1,'[]',NULL,?)", (NOW.isoformat(),))
    assert (state("technical_scan")["state"], state("technical_scan")["data_date"]) == ("ok", "2026-12-29")


def test_logs_are_newest_first_limited_and_filterable(log):
    for number in range(admin.LOG_LIMIT + 5):
        log("twse_t86", str(number), "ok")
    log("financials", "x", "error", error="壞了")
    logs = main.get_admin_status()["logs"]
    assert len(logs) == admin.LOG_LIMIT and (logs[0]["label"], logs[0]["error"]) == ("每季財報", "壞了")
    assert {row["source"] for row in main.get_admin_status(task="chip")["logs"]} == {"twse_t86"}
    assert [row["endpoint"] for row in main.get_admin_status(errors_only=True)["logs"]] == ["x"]


def test_missing_database_is_empty(log):
    assert main.get_admin_status()["tasks"] == []


def test_history_counts_pages_per_day_and_forgives_a_successful_retry(log):
    log("twse_t86", "a", "error", 26)
    log("twse_t86", "a", "ok", 25)
    log("twse_margin", "b", "error", 3)
    days = state("chip")["days"]
    assert len(days) == admin.HISTORY_DAYS and days[-1] == {"date": "2026-12-30", "pages": 1, "failed": 1}
    assert days[-2] == {"date": "2026-12-29", "pages": 1, "failed": 0} and days[0]["pages"] == 0


def test_backfill_has_its_own_progress_and_does_not_flood_the_logs(log):
    log("financials", "x", "ok", 8)
    for number in range(10):
        log("finmind", str(number), "ok", number * 0.05)
    log("finmind_statements", "statements/1101", "ok", 0.1)
    result = main.get_admin_status()
    assert [row["source"] for row in result["logs"]] == ["financials"]
    assert result["backfill"][0]["per_hour"] == pytest.approx(22, abs=1)
    assert [row["label"] for row in result["backfill"]] == ["月營收歷史回補", "財報歷史回補", "完整財報歷史", "本益比與淨值比歷史"]
    assert len(main.get_admin_status(task="backfill")["logs"]) == 11
