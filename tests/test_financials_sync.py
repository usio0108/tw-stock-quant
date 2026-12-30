"""每季財報彙總同步；不連外。"""
import pytest

from backend.data import financials_sync as sync
from backend.data import market_db
from backend.data_service.sources import official_statements

TWSE_INCOME = "https://openapi.twse.com.tw/v1/opendata/t187ap06_L_ci"


def row(code, **fields):
    return {"年度": "115", "季別": "3", "出表日期": "1151230", "公司代號": code, **fields}


@pytest.fixture
def pages(tmp_path, monkeypatch):
    monkeypatch.setattr(market_db, "DB_PATH", tmp_path / "market.db")
    pages = {url: [] for dataset in sync.FIELDS for url in official_statements.statement_urls(dataset)}
    for url in pages:
        if url.endswith("_ci"):
            pages[url] = [row("6488" if "tpex" in url else "2330")]

    def fetch(url):
        if isinstance(pages[url], Exception):
            raise pages[url]
        return pages[url]

    monkeypatch.setattr(official_statements, "_fetch", fetch)
    monkeypatch.setattr(sync.time, "sleep", lambda seconds: None)
    return pages


def stored(fields, ticker="2330"):
    with market_db.connect() as conn:
        return conn.execute(f"SELECT {fields} FROM financial_summaries WHERE ticker=? ORDER BY period", (ticker,)).fetchall()


def test_each_industry_table_maps_to_the_same_fields_and_keeps_cash_flow(pages):
    pages[TWSE_INCOME] = [row("2330", **{"營業收入": "1000.00", "營業毛利（毛損）": "600", "營業毛利（毛損）淨額": "590.00",
                                         "本期淨利（淨損）": "400.00", "淨利（淨損）歸屬於母公司業主": "399.00"})]
    pages[TWSE_INCOME.replace("_ci", "_basi")] = [row("2801", **{"利息淨收益": "9", "本期稅後淨利（淨損）": "-7", "淨利（損）歸屬於母公司業主": ""})]
    pages[TWSE_INCOME.replace("ap06", "ap07")] = [row("2330", **{"資產總額": "5000", "流動資產": "3000", "流動負債": "1000", "權益總額": "2500"})]
    with market_db.connect() as conn:
        conn.execute("INSERT INTO financial_summaries(ticker, period, fetched_at, operating_cash_flow_ytd) VALUES ('2330','2026-09-30','x',7)")
        assert sync.sync(conn)["status"] == "ok"
    assert stored("period, revenue_ytd, gross_profit_ytd, net_income_ytd, parent_net_income_ytd, assets, current_assets,"
                  " current_liabilities, equity, operating_cash_flow_ytd") == [
        ("2026-09-30", 1_000_000, 590_000, 400_000, 399_000, 5_000_000, 3_000_000, 1_000_000, 2_500_000, 7)]
    assert stored("revenue_ytd, net_income_ytd, parent_net_income_ytd", "2801") == [(None, -7000, None)]


def test_correction_replaces_the_quarter_and_older_quarters_stay(pages):
    with market_db.connect() as conn:
        conn.execute("INSERT INTO financial_summaries(ticker, period, fetched_at, revenue_ytd) VALUES ('2330','2026-06-30','x',1)")
        for revenue in ("5", "6"):
            pages[TWSE_INCOME] = [row("2330", 營業收入=revenue)]
            assert sync.sync(conn)["status"] == "ok"
    assert stored("period, revenue_ytd") == [("2026-06-30", 1), ("2026-09-30", 6000)]


def test_empty_main_table_is_an_error_and_failures_stop_early(pages):
    pages[TWSE_INCOME] = []
    with market_db.connect() as conn:
        summary = sync.sync(conn)
        assert summary["status"] == "error" and len(summary["errors"]) == 1 and stored("ticker", "6488")
        pages.update(dict.fromkeys(pages, OSError("down")))
        assert sync.sync(conn)["pages"] == 0
        assert conn.execute("SELECT COUNT(*) FROM fetch_log WHERE status='error'").fetchone() == (1 + sync.MAX_CONSECUTIVE_ERRORS,)
