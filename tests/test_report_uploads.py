"""財報上傳時間；不連外。"""
import pytest

from backend.data import market_db
from backend.data_service.sources import report_uploads as uploads

Q3 = "2026-09-30"


def page(*rows, ticker="2330"):
    return "".join(f"<tr><td>{ticker}</td><td>115 年 第三季</td><td>財務報告書</td><td></td><td></td><td>{kind}</td><td></td>"
                   f"<td><a href='x'>202603_{ticker}_{code}.pdf</a></td><td>1</td><td>{at}</td><td>無</td></tr>"
                   for kind, code, at in rows) + "</table>"


@pytest.fixture
def serve(tmp_path, monkeypatch):
    monkeypatch.setattr(market_db, "DB_PATH", tmp_path / "market.db")

    def serve(result):
        def fetch(ticker, year):
            if isinstance(result, Exception):
                raise result
            return result
        monkeypatch.setattr(uploads, "_fetch", fetch)
        uploads.refresh.cache_clear()
        return uploads.upload_dates("2330", [Q3])
    return serve


def test_uses_the_chinese_consolidated_report_and_lists_restatement_separately(serve):
    assert serve(page(("IFRSs英文版-合併財報", "AIA", "115/11/01 08:00:00"), ("IFRSs個體財報", "AI3", "115/11/02 08:00:00"),
                      ("IFRSs合併財報", "AI1", "115/11/13 13:47:09"), ("IFRSs合併財報(重編)", "AI4", "115/12/14 17:28:46"))) == {
        Q3: {"uploaded_at": "2026-11-13T13:47:09+08:00", "restated_at": "2026-12-14T17:28:46+08:00"}}


def test_company_without_subsidiaries_uses_the_individual_report(serve):
    assert serve(page(("IFRSs個別財報", "AI2", "115/11/12 14:58:16")))[Q3]["uploaded_at"] == "2026-11-12T14:58:16+08:00"


def test_reupload_keeps_the_first_time_and_failure_uses_saved_data(serve):
    first = serve(page(("IFRSs合併財報", "AI1", "115/11/13 13:47:09")))
    assert serve(page(("IFRSs合併財報", "AI1", "115/11/23 10:22:10"))) == first
    assert serve(OSError("down")) == first
    with market_db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM report_uploads").fetchone() == (2,)


def test_nothing_filed_or_wrong_page_gives_no_date(serve):
    assert serve("查無所需資料") == {}
    assert serve("<html>查詢過量，請稍後再查詢!</html>") == {}
    assert serve("<html>改版</html>") == {}
    assert serve(page(("IFRSs合併財報", "AI1", "115/11/13 13:47:09"), ticker="2317")) == {}
