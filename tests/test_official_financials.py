"""Official amounts retain source identity, unknowns and evidence across batch runs."""

import io
import json
from contextlib import closing
from datetime import date
from urllib.error import HTTPError

import pytest
from fastapi import HTTPException

from backend.api import audit_financials as batch
from backend.data_service import main, store
from backend.data_service.sources import official


def filing(ticker="2409", extra="", unit="iso4217:TWD", amount="76,256,091"):
    return f'''<html>合併財務報告
    <ix:nonNumeric name="tifrs-notes:CompanyID">{ticker}</ix:nonNumeric>
    <ix:nonNumeric name="tifrs-notes:Year">2025</ix:nonNumeric>
    <ix:nonNumeric name="tifrs-notes:ReportCategory">Consolidated report</ix:nonNumeric>
    <xbrli:context id="now"><xbrli:entity><xbrli:identifier>{ticker}</xbrli:identifier></xbrli:entity>
    <xbrli:period><xbrli:instant>2025-12-31</xbrli:instant></xbrli:period></xbrli:context>
    <xbrli:unit id="money"><xbrli:measure>{unit}</xbrli:measure></xbrli:unit>
    <ix:nonFraction name="ifrs-full:LongtermBorrowings" contextRef="now" unitRef="money"
        format="ixt:numdotdecimal" scale="3">{amount}</ix:nonFraction>{extra}</html>'''


def test_parser_preserves_units_scope_unknowns_and_encoding():
    report = official.parse_filing(filing().encode("cp950"), "2409", 2025)
    assert report["encoding"] == "cp950"
    extended = (filing() + b"\xfd\x40".decode("big5hkscs")).encode("big5hkscs")
    extended_report = official.parse_filing(extended, "2409", 2025)
    assert extended_report["encoding"] == "big5hkscs" and extended_report["records"][0]["value"] == 76_256_091_000
    assert official.parse_filing(b"\x80", "2409", 2025)["status"] == "invalid_data"
    assert report["records"][0]["value"] == 76_256_091_000
    assert all(row["value"] is None for row in report["records"][1:])
    assert report["equity_issued"] is None and report["can_screen"] is False
    assert official.parse_filing(filing("3481").encode(), "2409", 2025)["status"] == "invalid_data"
    assert official.parse_filing(filing().replace("Consolidated report", "Individual report").encode(), "2409", 2025)["status"] == "invalid_data"
    assert official.parse_filing(filing(unit="iso4217:USD").encode(), "2409", 2025)["records"][0]["value"] is None
    assert official.parse_filing(filing(amount="76,25,091").encode(), "2409", 2025)["records"][0]["value"] is None
    duplicate = '<ix:nonFraction name="ifrs-full:LongtermBorrowings" contextRef="now">1</ix:nonFraction>'
    assert official.parse_filing(filing(extra=duplicate).encode(), "2409", 2025)["records"][0]["status"] == "ambiguous_data"
    dimensioned = filing().replace('<xbrli:entity>', '<xbrli:entity><xbrldi:explicitMember>segment</xbrldi:explicitMember>')
    assert official.parse_filing(dimensioned.encode(), "2409", 2025)["records"][0]["status"] == "missing_data"


def test_persistent_cache_retains_versions_and_rejects_bad_documents(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "cache.db")
    requests = []

    def fetch(*args, **kwargs):
        requests.append(args[0])
        return io.BytesIO(filing(amount=str(len(requests))).encode())

    monkeypatch.setattr(official, "urlopen", fetch)
    first = official.fetch_official_financials("2409", 2025)
    second = official.fetch_official_financials("2409", 2025)
    assert not first["cache_hit"] and second["cache_hit"] and len(requests) == 1
    refreshed = official.fetch_official_financials("2409", 2025, refresh=True)
    assert refreshed["sha256"] != first["sha256"]
    with closing(store._conn()) as conn:
        assert conn.execute("SELECT COUNT(*) FROM official_filings").fetchone()[0] == 2
    monkeypatch.setattr(official, "urlopen", lambda *args, **kwargs: io.BytesIO(b"blocked"))
    bad = official.fetch_official_financials("3481", 2025)
    assert bad["status"] == "invalid_data"
    assert official.fetch_official_financials("3481", 2025)["cache_hit"] is False
    with closing(store._conn()) as conn:
        assert conn.execute("SELECT valid FROM official_filings WHERE ticker='3481'").fetchone()[0] == 0


def equity_filing(*, issue="420", change="420", closing="1420", extra="", member="tifrs-es:OrdinaryShareMember"):
    context = f'''<xbrli:context id="movement"><xbrli:entity>
    <xbrli:identifier>2409</xbrli:identifier></xbrli:entity><xbrli:period>
    <xbrli:startDate>2025-01-01</xbrli:startDate><xbrli:endDate>2025-12-31</xbrli:endDate>
    </xbrli:period><xbrli:scenario><xbrldi:explicitMember dimension="ifrs-full:ComponentsOfEquityAxis">
    {member}</xbrldi:explicitMember>{extra}</xbrli:scenario></xbrli:context>'''

    def fact(name, context, value):
        return f'''<ix:nonFraction name="{name}" contextRef="{context}" unitRef="money"
        format="ixt:numdotdecimal" scale="3">{value}</ix:nonFraction>'''

    content = context
    for key, instant, value in [("opening", "2025-01-01", "1000"), ("closing", "2025-12-31", closing)]:
        content += context.replace('id="movement"', f'id="{key}"').replace(
            '<xbrli:startDate>2025-01-01</xbrli:startDate><xbrli:endDate>2025-12-31</xbrli:endDate>',
            f'<xbrli:instant>{instant}</xbrli:instant>')
        content += fact("ifrs-full:Equity", key, value)
    content += fact("ifrs-full:ChangesInEquity", "movement", change)
    if issue is not None:
        content += fact("tifrs-es:IssueOfShares", "movement", issue)
    return filing(extra=content)


def test_ordinary_issuance_is_judged_from_itemised_movements():
    report = official.parse_filing(equity_filing().encode(), "2409", 2025)
    current, previous = report["equity_evidence"]
    assert report["equity_issued"] is True and report["can_screen"] is False
    assert current["reconciled"] is True and current["opening"] == 1_000_000
    assert current["status"] == "extracted_unverified" and previous["status"] == "missing_data"
    assert any(r["tag"] == "tifrs-es:IssueOfShares" and r["value"] == 420_000 for r in current["records"])
    for issue in (None, "0"):
        report = official.parse_filing(equity_filing(issue=issue, change="0", closing="1000").encode(), "2409", 2025)
        assert report["equity_issued"] is False  # 期初等於期末，也沒有任何變動列
        assert report["equity_evidence"][0]["reconciled"] is True
    # A retirement can offset issuance; unchanged closing capital cannot erase the event.
    report = official.parse_filing(equity_filing(change="0", closing="1000").encode(), "2409", 2025)
    assert report["equity_issued"] is True
    source = equity_filing().replace("2025-01-01", "2024-01-01").replace("2025-12-31", "2024-12-31")
    report = official.parse_filing(source.encode(), "2409", 2025)
    assert report["equity_issued"] is None and report["equity_evidence"][1]["equity_issued"] is True


@pytest.mark.parametrize(("tag", "issued"), [
    ("tifrs-es:StockDividendsOfOrdinaryShare", False), ("tifrs-es:ConversionOfConvertibleBonds", True),
    ("tifrs-es:Others-IncreaseDecreaseInEquity", None), ("tifrs-es:SomethingNew", None)])
def test_the_reason_for_new_shares_decides_whether_they_were_issued(tag, issued):
    page = equity_filing().replace("tifrs-es:IssueOfShares", tag).encode()
    assert official.parse_filing(page, "2409", 2025)["equity_issued"] is issued


def test_unexplained_share_change_stays_unknown():
    assert official.parse_filing(equity_filing(issue=None).encode(), "2409", 2025)["equity_issued"] is None


def test_ordinary_issuance_rejects_ambiguous_invalid_and_other_scope():
    duplicate = '''<ix:nonFraction name="tifrs-es:IssueOfShares" contextRef="movement"
    unitRef="money" format="ixt:numdotdecimal" scale="3">420</ix:nonFraction>'''
    cases = [
        (equity_filing(closing="1000"), "needs_review"),
        (equity_filing(issue="4,20"), "invalid_data"),
        (equity_filing().replace("iso4217:TWD", "iso4217:USD"), "invalid_data"),
        (equity_filing() + duplicate, "ambiguous_data"),
        (equity_filing(member="ifrs-full:IssuedCapitalMember"), "missing_data"),
        (equity_filing(extra='<xbrldi:typedMember dimension="segment">x</xbrldi:typedMember>'), "missing_data"),
        (equity_filing(extra='<xbrldi:explicitMember dimension="segment">x</xbrldi:explicitMember>'), "missing_data"),
        (equity_filing().replace("2025-01-01", "2025-04-01"), "unverified"),
    ]
    for source, status in cases:
        report = official.parse_filing(source.encode(), "2409", 2025)
        assert report["equity_issued"] is None
        assert report["equity_evidence"][0]["status"] == status
    signed = equity_filing(issue="0", change="420", closing="580").replace(
        'name="ifrs-full:ChangesInEquity"', 'sign="-" name="ifrs-full:ChangesInEquity"')
    report = official.parse_filing(signed.encode(), "2409", 2025)
    assert report["equity_evidence"][0]["change"] == -420_000
    assert report["equity_evidence"][0]["reconciled"] is True


def test_route_validates_before_fetch_and_upstream_rate_limit_is_safe(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "cache.db")
    def blocked(*args, **kwargs):
        raise HTTPError("https://secret", 429, "secret", {}, None)

    monkeypatch.setattr(official, "urlopen", blocked)
    with pytest.raises(HTTPException) as invalid:
        main.get_official_financials("2409", 9999)
    assert invalid.value.status_code == 422
    with pytest.raises(HTTPException) as invalid:
        main.get_official_financials("../../bad", 2025)
    assert invalid.value.status_code == 404
    with pytest.raises(HTTPException) as error:
        # Avoid a persisted cache from a previous real run.
        official.fetch_official_financials("2409", 2025, refresh=True)
    assert error.value.status_code == 503 and "secret" not in error.value.detail


def test_batch_groups_issues_reports_differences_and_stops_on_limit(monkeypatch, tmp_path):
    requested = []

    def fetch(url, **kwargs):
        requested.append(url)
        if "/3481/" in url:
            raise HTTPError(url, 503, "limit", {}, None)
        if "official-financials" in url:
            result = official.parse_filing(equity_filing().encode(), "2409", 2025)
            result["cache_hit"] = True
        else:
            result = {"ticker": "2409", "dataset": "TaiwanStockBalanceSheet", "records": [
                {"date": "2025-12-31", "type": "LongtermBorrowings", "value": 1}]}
        return io.BytesIO(json.dumps(result).encode())

    monkeypatch.setattr(batch, "urlopen", fetch)
    output = tmp_path / "results.jsonl"
    summary = batch.audit_batch(["2409", "3481", "1303"], 2025, output, delay=0)
    rows = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    assert summary["companies"] == 2 and summary["remaining"] == ["1303"]
    assert summary["cache_hits"] == 1 and len(requested) == 3
    assert rows[0]["comparisons"][0]["status"] == "needs_review"
    assert rows[0]["equity_issued"] is True
    assert rows[0]["equity_evidence"][0]["reconciled"] is True
    assert all(row["can_screen"] is False for row in rows)
    assert any(group["field"] == "equity_issued" for group in summary["exceptions"])
    assert json.loads(output.with_suffix(".exceptions.json").read_text(encoding="utf-8")) == summary


def test_batch_stops_when_service_lacks_route(monkeypatch, tmp_path):
    def outdated(url, **kwargs):
        raise HTTPError(url, 404, "Not Found", {}, io.BytesIO(b'{"detail":"Not Found"}'))

    monkeypatch.setattr(batch, "urlopen", outdated)
    summary = batch.audit_batch(["2409", "3481"], 2025, tmp_path / "old.jsonl", delay=0)
    assert summary["companies"] == 1 and summary["remaining"] == ["3481"]
    assert summary["exceptions"][0]["status"] == "service_outdated"


def test_annual_cash_flow_reads_both_full_years_and_keeps_the_sign(monkeypatch):
    def flow(year, start, value, sign=""):
        return f'''<xbrli:context id="d{year}{start}"><xbrli:entity><xbrli:identifier>2409</xbrli:identifier></xbrli:entity>
        <xbrli:period><xbrli:startDate>{year}-{start}</xbrli:startDate><xbrli:endDate>{year}-12-31</xbrli:endDate></xbrli:period></xbrli:context>
        <ix:nonFraction name="ifrs-full:CashFlowsFromUsedInOperatingActivities" contextRef="d{year}{start}" unitRef="money"
            format="ixt:numdotdecimal" scale="3" {sign}>{value}</ix:nonFraction>'''

    # 第四季單季（10/01 起）不是全年值，不可誤用
    page = filing(extra=flow(2025, "01-01", "1,234", 'sign="-"') + flow(2025, "10-01", "9") + flow(2024, "01-01", "500")).encode()
    asked = []

    def fetch(ticker, year):
        asked.append(year)
        return {**official.parse_filing(page, ticker, 2025), "source_url": "https://x"}

    monkeypatch.setattr(official, "fetch_official_financials", fetch)
    result = official.annual_cash_flow("2409", date(2026, 4, 1))
    assert result["period_amounts"] == {"2025-12-31": {"CashFlowsFromOperatingActivities": -1_234_000},
                                        "2024-12-31": {"CashFlowsFromOperatingActivities": 500_000}}
    official.annual_cash_flow("2409", date(2026, 3, 31))
    assert asked == [2025, 2024]  # 申報期限前先用前一年的年報


def liabilities(rows, year=2025):
    """仿年報的非流動負債明細列：代號、標籤、金額（千元）。"""
    context = f'''<xbrli:context id="b{year}"><xbrli:entity><xbrli:identifier>2409</xbrli:identifier></xbrli:entity>
    <xbrli:period><xbrli:instant>{year}-12-31</xbrli:instant></xbrli:period></xbrli:context>'''
    return context + "".join(f'''<tr><td>{code}</td><td>科目</td><td><ix:nonFraction name="{tag}" contextRef="b{year}"
        unitRef="money" format="ixt:numdotdecimal" scale="3">{amount}</ix:nonFraction></td></tr>''' for code, tag, amount in rows)


BORROWINGS = ("2540", "ifrs-full:LongtermBorrowings", 70)
LEASES = ("2580", "ifrs-full:NoncurrentFinanceLeaseLiabilities", 20)
OTHER = [("2600", "x:Other", 10), ("2670", "x:OtherDetail", 10)]  # 2670 是 2600 的明細


def debt_status(rows):
    page = filing().split("<ix:nonFraction")[0] + liabilities(rows) + "</html>"
    records = official.parse_filing(page.encode(), "2409", 2025)["records"]
    return {r["field"]: (r["value"], r["status"]) for r in records if r["period"] == "2025-12-31"}


def test_missing_bond_line_is_zero_only_when_the_section_adds_up():
    total = ("25XX", "ifrs-full:NoncurrentLiabilities", 100)
    complete = debt_status([BORROWINGS, LEASES, *OTHER, total])
    assert complete["noncurrent_bonds"] == (0, "derived_zero")
    assert complete["noncurrent_borrowings"] == (70_000, "extracted_unverified")
    # 差 1 代表有沒讀到的項目，不能當零
    assert debt_status([BORROWINGS, LEASES, *OTHER, ("25XX", "ifrs-full:NoncurrentLiabilities", 101)])[
        "noncurrent_bonds"] == (None, "missing_data")
    assert debt_status([BORROWINGS, LEASES, *OTHER])["noncurrent_bonds"] == (None, "missing_data")


def test_missing_lease_line_stays_unknown_even_when_the_section_adds_up():
    rows = [BORROWINGS, *OTHER, ("25XX", "ifrs-full:NoncurrentLiabilities", 80)]
    assert debt_status(rows)["noncurrent_leases"] == (None, "missing_data")


def test_derived_zero_agrees_with_an_absent_finmind_row():
    record = {"field": "noncurrent_bonds", "period": "2025-12-31", "value": 0, "status": "derived_zero"}
    report = {"ticker": "2409", "records": [record], "issues": []}
    raw = {"ticker": "2409", "dataset": "TaiwanStockBalanceSheet", "records": []}
    batch.compare_finmind(report, raw)
    assert report["comparisons"][0]["status"] == "matched" and report["issues"] == []
    batch.compare_finmind(report, {**raw, "records": [{"type": "BondsPayable", "date": "2025-12-31", "value": 5}]})
    assert report["comparisons"][0]["status"] == "needs_review"


def test_annual_statement_reads_both_years_and_prefers_adjusted_gross_profit(monkeypatch):
    def fact(name, year, value, *, sign="", kind="flow"):
        ref = f"{kind}{year}"
        unit, scale = ("pershare", 0) if "PerShare" in name else ("money", 3)
        return (f'<ix:nonFraction name="{name}" contextRef="{ref}" unitRef="{unit}" format="ixt:numdotdecimal"'
                f' scale="{scale}" {sign}>{value}</ix:nonFraction>')

    contexts = "".join(f'''<xbrli:context id="{kind}{year}"><xbrli:entity><xbrli:identifier>2409</xbrli:identifier></xbrli:entity>
        <xbrli:period>{period}</xbrli:period></xbrli:context>''' for year in (2025, 2024) for kind, period in (
        ("flow", f"<xbrli:startDate>{year}-01-01</xbrli:startDate><xbrli:endDate>{year}-12-31</xbrli:endDate>"),
        ("end", f"<xbrli:instant>{year}-12-31</xbrli:instant>")))
    page = filing(extra=contexts + fact("ifrs-full:GrossProfit", 2025, "90")
                  + fact("tifrs-bsci-ci:GrossProfitLossFromOperations", 2025, "88") + fact("ifrs-full:GrossProfit", 2024, "70")
                  + fact("ifrs-full:ProfitLoss", 2025, "5", sign='sign="-"') + fact("ifrs-full:Assets", 2024, "1,000", kind="end")
                  + fact("ifrs-full:BasicEarningsLossPerShare", 2025, "1.60", sign='sign="-"')
                  + fact("ifrs-full:BasicEarningsLossPerShare", 2024, "2.00")).encode()
    monkeypatch.setattr(official, "fetch_official_financials",
                        lambda ticker, year: {**official.parse_filing(page, ticker, 2025), "source_url": "https://x"})
    income = official.annual_statement("2409", date(2026, 12, 29), "income_statement")
    assert (income["period"], income["as_of"]) == ("2025-12-31", "2026-03-31")
    assert income["period_amounts"] == {"2025-12-31": {"GrossProfit": 88_000, "IncomeAfterTaxes": -5_000, "EPS": -1.6},
                                        "2024-12-31": {"GrossProfit": 70_000}}
    assert official.annual_statement("2409", date(2026, 12, 29), "balance_sheet")["period_amounts"]["2024-12-31"] == {
        "TotalAssets": 1_000_000}
