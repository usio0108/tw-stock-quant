"""觀測站財報彙總同步；不連外。"""
from datetime import date, datetime, timedelta, timezone

import pytest

from backend.data import announcements_sync, market_db
from backend.data import financials_sync as sync

INCOME = ["公司代號", "公司名稱", "營業收入", "營業毛利（毛損）", "營業毛利（毛損）淨額", "本期淨利（淨損）", "淨利（淨損）歸屬於母公司業主"]
BANK = ["公司代號", "公司名稱", "利息淨收益", "本期稅後淨利（淨損）", "淨利（損）歸屬於母公司業主"]


def table(head, *rows):
    return ("<table><tr>" + "".join(f"<th>{h}</th>" for h in head) + "</tr>"
            + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows) + "</table>")


def test_each_industry_table_maps_to_the_same_fields():
    page = table(INCOME, ["2330", "台積電", "1,000", "600", "590", "400", "399"]) + table(BANK, ["2801", "彰銀", "9", "-7", "--"])
    rows = sync.parse(page, "t163sb04")
    assert rows["2330"] == {"revenue_ytd": 1_000_000, "gross_profit_ytd": 590_000, "net_income_ytd": 400_000,
                            "parent_net_income_ytd": 399_000}
    assert rows["2801"] == {"revenue_ytd": None, "gross_profit_ytd": None, "net_income_ytd": -7000, "parent_net_income_ytd": None}


def test_blocked_page_is_not_an_empty_quarter():
    assert sync.parse("查詢無資料!", "t163sb04") == {}
    with pytest.raises(ValueError):
        sync.parse("查詢過於頻繁", "t163sb04")


def test_periods_cover_ttm_and_three_year_ends():
    assert sync.periods(date(2026, 12, 29)) == ["2026-09-30", "2026-06-30", "2026-03-31", "2025-12-31", "2025-09-30",
                                                "2025-06-30", "2024-12-31", "2023-12-31"]
    assert sync.periods(date(2027, 1, 2))[0] == "2026-12-31"


def test_only_quarters_inside_the_filing_window_are_fetched_again(tmp_path, monkeypatch):
    clock = datetime(2026, 12, 29, 2, tzinfo=timezone(timedelta(hours=8)))
    asked = []

    def fetch(report, market, period):
        asked.append(period)
        fields = {"t163sb04": INCOME, "t163sb05": ["公司代號", "公司名稱", "資產總計"], "t163sb20": ["公司代號", "公司名稱", "營業活動之淨現金流入（流出）"]}
        head = fields[report]
        return table(head, ["2330", "台積電", *["5"] * (len(head) - 2)])
    monkeypatch.setattr(market_db, "DB_PATH", tmp_path / "market.db")
    for module in (sync, announcements_sync):
        monkeypatch.setattr(module, "now", lambda: clock)
    monkeypatch.setattr(sync, "_fetch", fetch)
    monkeypatch.setattr(sync, "MIN_COMPANIES", 1)
    monkeypatch.setattr(sync.time, "sleep", lambda seconds: None)
    with market_db.connect() as conn:
        assert sync.sync(conn, ["2026-09-30", "2026-06-30"])["pages"] == 12
        asked.clear()
        summary = sync.sync(conn, ["2026-09-30", "2026-06-30"])
        assert set(asked) == {"2026-09-30"} and summary["skipped"] == 6
        assert conn.execute("SELECT revenue_ytd, assets, operating_cash_flow_ytd FROM financial_summaries"
                            " WHERE period='2026-09-30'").fetchall() == [(5000, 5000, 5000)]


def test_closed_quarter_with_too_few_companies_is_an_error(tmp_path, monkeypatch):
    monkeypatch.setattr(market_db, "DB_PATH", tmp_path / "market.db")
    monkeypatch.setattr(sync, "_fetch", lambda *args: table(INCOME, ["2330", "台積電", *["5"] * 5]))
    monkeypatch.setattr(sync.time, "sleep", lambda seconds: None)
    with market_db.connect() as conn:
        assert sync.sync(conn, ["2020-12-31"])["status"] == "error"
        assert conn.execute("SELECT COUNT(*) FROM financial_summaries").fetchone() == (0,)
