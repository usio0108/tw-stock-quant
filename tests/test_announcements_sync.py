"""重大訊息同步；不連外。"""
import json

import pytest

from backend.data import announcements_sync as sync
from backend.data import market_db
from backend.data_service import main


def detail(title, code="2330", clock="70002", **extra):
    return {"發言日期": "1151228", "發言時間": clock, "公司代號": code, "主旨 ": title, "符合條款": "第26款",
            "事實發生日": "1151227", "說明": "1.內容\r\n2.其他", **extra}


@pytest.fixture
def batches(tmp_path, monkeypatch):
    monkeypatch.setattr(market_db, "DB_PATH", tmp_path / "market.db")
    batches: list = [[], []]

    def fetch(url):
        result = batches[sync.URLS.index(url)]
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(sync, "_fetch", fetch)
    return batches


def test_both_markets_are_stored_and_the_same_notice_is_kept_once(batches):
    batches[0] = [detail("參加法&#12040;說明會 更名為 \r\n「新」")]
    batches[1] = [{**detail("上櫃公告", clock="170000"), "SecuritiesCompanyCode": "6488", "公司代號": None}]
    assert sync.main() == 0
    batches[0] = [detail("參加法⼈說明會 更名為 「新」", 說明="更新後")]
    assert sync.main() == 0
    records = main.get_announcements("2330")
    assert records["covered_from"] == "2026-12-28"
    assert records["records"] == [{"spoken_at": "2026-12-28T07:00:02+08:00", "title": "參加法⼈說明會 更名為 「新」",
                                   "detail": "更新後", "clause": "第26款", "occurred_on": "2026-12-27"}]
    assert len(main.get_announcements("6488")["records"]) == 1


def test_title_saved_from_the_old_source_gains_its_detail(batches):
    with market_db.connect() as conn:
        conn.execute("INSERT INTO announcements(ticker, spoken_at, title, source, fetched_at)"
                     " VALUES ('2330','2026-12-28T07:00:02+08:00','公告','mops_t05st01','x')")
    batches[0] = [detail("公告")]
    assert sync.main() == 0
    assert [row["detail"] for row in main.get_announcements("2330")["records"]] == ["1.內容\n2.其他"]


def test_one_market_failing_does_not_stop_the_other(batches, capsys):
    batches[:] = [OSError("blocked"), [detail("上櫃公告", code="6488")]]
    assert sync.main() == 1
    summary = json.loads(capsys.readouterr().out)
    assert summary["rows"] == 1 and len(summary["errors"]) == 1


def test_unsynced_database_is_not_reported_as_no_announcements(batches):
    assert main.get_announcements("2330") == {"records": [], "covered_from": None}
