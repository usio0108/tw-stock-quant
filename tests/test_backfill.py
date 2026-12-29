"""多年回補的流程；不連外、不真的等待。"""
from datetime import date, datetime, timedelta, timezone

import pytest

from backend.data import backfill
from backend.data_service.sources import adjusted

TAIPEI = timezone(timedelta(hours=8))
DAYS = [date(2026, 12, 25) - timedelta(days=i) for i in range(15)]


@pytest.fixture
def clock(monkeypatch):
    state = {"now": datetime(2026, 12, 29, 12, 0, tzinfo=TAIPEI), "slept": []}

    def sleep(seconds):
        state["slept"].append(seconds)
        state["now"] += timedelta(seconds=seconds)

    monkeypatch.setattr(backfill, "now", lambda: state["now"])
    monkeypatch.setattr(backfill.time, "sleep", sleep)
    return state


def test_days_go_backwards_and_skip_only_sundays():
    days = backfill._candidate_days(date(2026, 12, 18), date(2026, 12, 28))
    assert (days[0], days[-1]) == (date(2026, 12, 28), date(2026, 12, 18))
    assert date(2026, 12, 27) not in days and date(2026, 12, 26) in days  # 週六可能補行交易


@pytest.mark.parametrize(("hour", "minute", "expected"), [(1, 29, []), (1, 30, [12600]), (4, 59, [60]), (5, 0, [])])
def test_pauses_while_the_nightly_sync_runs(clock, hour, minute, expected):
    clock["now"] = clock["now"].replace(hour=hour, minute=minute)
    backfill._yield_to_nightly()
    assert clock["slept"] == expected


def test_a_temporary_failure_is_retried_and_leaves_nothing_missing(clock):
    results = iter([["blocked"], [], []])
    missing = []
    backfill._by_day("x", DAYS, lambda batch: next(results), missing)
    assert missing == []
    assert clock["slept"] == [backfill.RETRY_WAIT]


def test_one_bad_page_is_reported_but_a_blocked_source_stops(clock):
    calls = []

    def one_bad_page(batch):
        calls.append(batch)
        return ["bad page"] if batch[0] == DAYS[0] else []

    missing = []
    backfill._by_day("x", DAYS, one_bad_page, missing)
    assert missing == ["bad page"]
    assert [len(batch) for batch in calls] == [10, 10, 10, 5]
    missing.clear()
    with pytest.raises(backfill.Unreachable):  # 一個市場被擋、另一個正常，也算
        backfill._by_day("x", DAYS * 5, lambda batch: ["TWSE down"] * 4, missing)
    assert len(missing) == 8  # 停下來時仍留著補不到的清單


def test_adjusted_skips_covered_stocks_and_stops_after_repeated_failures(clock, tmp_path, monkeypatch):
    monkeypatch.setitem(backfill.connect.__globals__, "DB_PATH", tmp_path / "market.db")
    with backfill.connect() as conn:
        conn.executemany("INSERT INTO adjusted_history VALUES (?,?,'x')", [("1", "2008-01-01"), ("2", "2026-01-01")])
    loaded = []
    monkeypatch.setattr(adjusted, "load", lambda ticker, start: (loaded.append(ticker), ([] if ticker == "3" else ["bar"], False, "fresh"))[1])
    start = date(2022, 1, 1)
    missing = []
    backfill._adjusted(["1", "2", "3"], start, missing)
    assert loaded == ["2", "3"]
    assert missing == ["3: Fugle 沒有還原日 K"]
    assert clock["slept"][0] == backfill.FUGLE_INTERVAL * 6  # 補四年多要五次請求，加一次核對

    def fail(ticker, start):
        raise adjusted.SourceError("HTTP 429")

    monkeypatch.setattr(adjusted, "load", fail)
    with pytest.raises(backfill.Unreachable):
        backfill._adjusted([str(n) for n in range(10, 20)], start, missing)
    assert len(missing) == 1 + backfill.MAX_CONSECUTIVE_ERRORS
