"""重大訊息同步；不連外。"""
import json
from datetime import date, datetime, timedelta, timezone

import pytest

from backend.data import announcements_sync as sync
from backend.data import market_db
from backend.data_service import main

D = date(2026, 12, 28)


def page(*rows, day="115/12/28"):
    return "<table><tr><th>公司代號</th></tr>" + "".join(
        f"<tr><td>&nbsp;{code}</td><td>&nbsp;名稱</td><td>&nbsp;{day}</td><td>&nbsp;{clock}</td>"
        f"<td><pre><font>&nbsp;{title}</font></pre></td><td><input onclick=\"f.TYPEK.value='{market}';\"></td></tr>"
        for code, clock, title, market in rows) + "</table>"


def detail(title, code="2330", clock="70002", **extra):
    return {"發言日期": "1151228", "發言時間": clock, "公司代號": code, "主旨 ": title, "符合條款": "第26款",
            "事實發生日": "1151227", "說明": "1.內容\r\n2.其他", **extra}


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(market_db, "DB_PATH", tmp_path / "market.db")

    class Env:
        clock = datetime(2026, 12, 29, 2, tzinfo=timezone(timedelta(hours=8)))
        pages: dict = {}
        batches: list = [[], []]
        asked: list = []

    env = Env()
    env.pages, env.batches, env.asked = {D: page(("2330", "07:00:02", "更名為 「新」", "sii"))}, [[], []], []

    def fetch_day(day):
        env.asked.append(day)
        result = env.pages.get(day, "查無資料")
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(sync, "_fetch_day", fetch_day)
    monkeypatch.setattr(sync, "_fetch_details", lambda url: env.batches[sync.DETAIL_URLS.index(url)])
    monkeypatch.setattr(sync, "now", lambda: env.clock)
    monkeypatch.setattr(sync.time, "sleep", lambda seconds: None)
    return env


def run(*argv):
    return sync.main(list(argv))


def test_titles_and_details_merge_into_one_row(env):
    env.pages[D] = page(("2330", "07:00:02", "參加法⼈說明會 更名為 「新」", "sii"), ("6488", "17:00:00", "上櫃公告", "otc"),
                        ("7777", "08:00:00", "興櫃公告", "rotc"))
    env.batches[0] = [detail("參加法&#12040;說明會 更名為 \r\n「新」")]
    assert run() == 0
    records = main.get_announcements("2330")
    assert records["covered_from"] == "2026-12-28"
    assert records["records"] == [{"spoken_at": "2026-12-28T07:00:02+08:00", "title": "參加法⼈說明會 更名為 「新」",
                                   "detail": "1.內容\n2.其他", "clause": "第26款", "occurred_on": "2026-12-27"}]
    assert main.get_announcements("6488")["records"][0]["detail"] is None
    with market_db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM announcements").fetchone() == (2,)  # 不含興櫃


def test_refetching_titles_keeps_the_saved_detail(env):
    env.batches[0] = [detail("更名為 「新」")]
    env.clock = env.clock.replace(day=28, hour=20)  # 當天先抓一次
    assert run() == 0
    env.batches[0] = []
    env.clock += timedelta(days=1)
    assert run("--from", "2026-12-28", "--to", "2026-12-28") == 0
    assert main.get_announcements("2330")["records"][0]["detail"] == "1.內容\n2.其他"
    asked = len(env.asked)
    assert run("--from", "2026-12-28", "--to", "2026-12-28") == 0
    assert len(env.asked) == asked  # 隔天抓過就定案


def test_blocked_or_wrong_page_is_an_error_but_other_days_continue(env, capsys):
    env.pages[date(2026, 12, 26)] = "<html>查詢過於頻繁</html>"
    env.pages[date(2026, 12, 27)] = page(("2330", "07:00:02", "別天", "sii"), day="115/12/20")
    assert run("--from", "2026-12-25", "--to", "2026-12-28") == 1
    summary = json.loads(capsys.readouterr().out)
    assert len(summary["errors"]) == 2 and summary["titles"] == 1
    with market_db.connect() as conn:
        assert conn.execute("SELECT status FROM fetch_log ORDER BY id").fetchall() == [
            ("empty",), ("error",), ("error",), ("ok",)]


def test_stops_after_three_consecutive_errors(env):
    env.pages = dict.fromkeys([D - timedelta(days=n) for n in range(6)], OSError("blocked"))
    assert run("--from", "2026-12-23", "--to", "2026-12-28") == 1
    assert len(env.asked) == 3


def test_unsynced_database_is_not_reported_as_no_announcements(env):
    assert main.get_announcements("2330") == {"records": [], "covered_from": None}
