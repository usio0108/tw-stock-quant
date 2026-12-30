"""全市場套用四項基本面門檻 → data/market.db 的 fundamental_scan。

python -m backend.screening.fundamental_scan
門檻和單股研究相同（四季獲利、ROE > 12%、近三月營收年增 > 0、F-score >= 6），數字取自官方彙總表。
其他三項都過、只差 F-score 判斷不了時，才逐家補資料：現金流向 FinMind 查，長債與普通股發行看年報。
"""
import json
import sqlite3
import sys
import time
from collections import Counter
from contextlib import closing
from datetime import date

from backend.data import market_db, revenue_history
from backend.data.universe import industries, stock_universe
from backend.data_service.sources import official
from backend.data_service.sources.fundamental import fetch_records
from backend.indicators.fundamental import (
    piotroski_score,
    previous_month,
    previous_quarter,
    revenue_yoy,
    roe_ttm,
)

ROE_MIN, F_SCORE_MIN = 12, 6
FILING_INTERVAL = 3  # 秒；觀測站查太快會被擋
MAX_CONSECUTIVE_ERRORS = 5
FINANCIAL = ("金融", "保險", "證券", "金控")
_FIELDS = ("revenue_ytd", "gross_profit_ytd", "net_income_ytd", "parent_net_income_ytd",
           "assets", "current_assets", "current_liabilities", "equity", "operating_cash_flow_ytd")


def due_quarter(today: date) -> str:
    """申報期限已過的最新一季（一般公司：5/15、8/14、11/14、隔年 3/31）。"""
    for month_day, period in (((11, 14), f"{today.year}-09-30"), ((8, 14), f"{today.year}-06-30"),
                              ((5, 15), f"{today.year}-03-31"), ((3, 31), f"{today.year - 1}-12-31")):
        if (today.month, today.day) > month_day:
            return period
    return f"{today.year - 1}-09-30"


def due_month(today: date) -> str:
    """申報期限（次月 10 日）已過的最新營收月份。"""
    month = previous_month(today.replace(day=1).isoformat())
    return month if today.day > 10 else previous_month(month)


def due_year(today: date) -> int:
    """最近一份應已公布的年報。"""
    return today.year - (1 if today.month > 3 else 2)


def _single_quarter(reports: dict, period: str, field: str) -> int:
    current = reports.get(period, {}).get(field)
    before = 0 if period[5:7] == "03" else reports.get(previous_quarter(period), {}).get(field)
    if current is None or before is None:
        raise ValueError(f"{period} 缺少可計算單季的數字")
    return current - before


def _profits(reports: dict, period: str) -> tuple[bool, dict]:
    quarters = [period]
    while len(quarters) < 4:
        quarters.append(previous_quarter(quarters[-1]))
    # 每股盈餘的正負和歸母淨利相同；只編個別報表的公司沒有歸母這一欄
    field = "parent_net_income_ytd" if reports[period]["parent_net_income_ytd"] is not None else "net_income_ytd"
    profits = [_single_quarter(reports, quarter, field) for quarter in reversed(quarters)]
    return all(value > 0 for value in profits), {"quarters": quarters[::-1], "net_income": profits}


def _roe(reports: dict, period: str) -> tuple[bool, dict]:
    quarters = [period]
    while len(quarters) < 5:
        quarters.append(previous_quarter(quarters[-1]))
    incomes = [_single_quarter(reports, quarter, "net_income_ytd") for quarter in quarters[:4]]
    value = roe_ttm(incomes, reports.get(quarters[4], {}).get("equity"), reports[period]["equity"])
    return value > ROE_MIN, {"percent": value}


def _growth(revenues: dict, month: str) -> tuple[bool, dict]:
    months = [previous_month(previous_month(month)), previous_month(month), month]
    values = []
    for day in months:
        revenue, prior = revenues.get(day[:7], (None, None))
        values.append(revenue_yoy(revenue, prior))
    return all(value > 0 for value in values), {"months": [day[:7] for day in months], "yoy": values}


def _year(reports: dict, year: int, facts: dict) -> dict:
    report = reports.get(f"{year}-12-31", {})
    return {"net_income": report.get("net_income_ytd"), "operating_cash_flow": report.get("operating_cash_flow_ytd"),
            "assets": report.get("assets"), "opening_assets": reports.get(f"{year - 1}-12-31", {}).get("assets"),
            "current_assets": report.get("current_assets"), "current_liabilities": report.get("current_liabilities"),
            "revenue": report.get("revenue_ytd"), "gross_profit": report.get("gross_profit_ytd"),
            **facts.get(str(year), {})}


def _f_score(reports: dict, year: int, facts: dict) -> tuple[bool | None, dict]:
    """缺項時用可能的最高與最低分判斷：最低已達標就是通過，最高仍不足就是不通過。"""
    result = piotroski_score(_year(reports, year, facts), _year(reports, year - 1, facts))
    low = sum(signal["passed"] is True for signal in result["signals"])
    high = low + sum(signal["passed"] is None for signal in result["signals"])
    met = True if low >= F_SCORE_MIN else False if high < F_SCORE_MIN else None
    return met, {"year": year, "low": low, "high": high,
                 "unknown": [signal["id"] for signal in result["signals"] if signal["passed"] is None]}


def evaluate(reports: dict, revenues: dict, *, quarter: str, month: str, year: int, financial: bool, facts: dict) -> dict:
    """單一公司的四項門檻；True／False／None（無法判定）。"""
    # 已經申報較新一季的公司用新的；到期卻還沒有資料的不拿舊季度頂替
    period = max((p for p, r in reports.items() if r["net_income_ytd"] is not None and r["equity"] is not None), default="")
    newest = max((f"{m}-01" for m in revenues), default="")
    rules = {}

    def rule(name, ready, calculate, missing):
        try:
            if not ready:
                raise ValueError(missing)
            met, values = calculate()
            rules[name] = {"met": met, "reason": "缺少的項目會影響是否過關" if met is None else None, **values}
        except (ValueError, ArithmeticError) as error:
            rules[name] = {"met": None, "reason": str(error)}

    late = f"還沒有 {quarter} 財報"
    rule("profits", period >= quarter, lambda: _profits(reports, period), late)
    rule("roe", period >= quarter, lambda: _roe(reports, period), late)
    rule("growth", newest >= month, lambda: _growth(revenues, newest), f"還沒有 {month[:7]} 營收")
    rule("f_score", not financial, lambda: _f_score(reports, year, facts), "F-score 不適用金融業")
    met = [value["met"] for value in rules.values()]
    return {"status": "failed" if False in met else "unknown" if None in met else "passed", "period": period or None, "rules": rules}


def _filing_facts(ticker: str, year: int) -> dict:
    """年報裡兩個年度的長債與是否發行普通股；判斷不了的項目不放進來。"""
    report = official.fetch_official_financials(ticker, year)
    facts: dict[str, dict] = {str(year): {}, str(year - 1): {}}
    for y in facts:
        debts = [r["value"] for r in report["records"] if r["period"] == f"{y}-12-31" and r["field"] in official.FIELDS]
        if debts and None not in debts:
            facts[y]["long_term_debt"] = sum(debts)
    for evidence in report["equity_evidence"]:
        if evidence["equity_issued"] is not None:
            facts[str(evidence["year"])]["equity_issued"] = evidence["equity_issued"]
    return facts


def _cash_flows(ticker: str, year: int) -> dict[str, int]:
    """年底 → 全年營業現金流；彙總表沒有現金流量表。"""
    rows = fetch_records(ticker, "cash_flow", date(year - 1, 12, 1), date(year, 12, 31))
    return {row["date"]: int(row["value"]) for row in rows
            if row["type"] == "CashFlowsFromOperatingActivities" and row["date"].endswith("12-31") and row["value"] is not None}


def load(conn: sqlite3.Connection) -> tuple[dict, dict]:
    reports: dict[str, dict] = {}
    for ticker, period, *values in conn.execute(f"SELECT ticker, period, {', '.join(_FIELDS)} FROM financial_summaries"):
        reports.setdefault(ticker, {})[period] = dict(zip(_FIELDS, values, strict=True))
    revenues: dict[str, dict] = {}
    for ticker, month, revenue, prior in conn.execute(
            "SELECT ticker, month, revenue, prior_year_revenue FROM monthly_revenue ORDER BY first_seen_at"):
        revenues.setdefault(ticker, {})[month] = (revenue, prior)  # 同月份留下最新一列
    # 官方只有開始同步之後的月份；更早的用 FinMind 歷史補，不覆蓋官方數字
    history = {(ticker, month): revenue for ticker, month, revenue in conn.execute(
        "SELECT ticker, month, revenue FROM revenue_history WHERE month >= ?", (f"{market_db.now().year - 2}-01",))}
    for (ticker, month), revenue in history.items():
        official, prior = revenues.setdefault(ticker, {}).get(month, (revenue, None))
        if prior is None:
            prior = history.get((ticker, f"{int(month[:4]) - 1}{month[4:]}"))
        revenues[ticker][month] = (official, prior)
    return reports, revenues


def scan() -> dict:
    now = market_db.now()
    today = now.date()
    year = due_year(today)
    tickers = [stock["ticker"] for stock in stock_universe()]
    sectors = industries()
    errors: list[str] = []
    downloaded = streak = cash_streak = 0
    with closing(market_db.connect()) as conn:
        reports, revenues = load(conn)
        if sum(ticker in reports for ticker in tickers) < len(tickers) / 2:
            return {"status": "error", "errors": ["財報彙總不到一半公司，保留上次結果"]}
        filings = {ticker: json.loads(facts) for ticker, facts in
                   conn.execute("SELECT ticker, facts FROM filing_facts WHERE year=?", (year,))}
        rows = []
        for ticker in tickers:
            def judge(ticker=ticker):
                return evaluate(reports.get(ticker, {}), revenues.get(ticker, {}), quarter=due_quarter(today),
                                month=due_month(today), year=year, facts=filings.get(ticker, {}),
                                financial=any(word in (sectors.get(ticker) or "") for word in FINANCIAL))
            result = judge()
            others = [value["met"] for name, value in result["rules"].items() if name != "f_score"]
            undecided = all(others) and result["rules"]["f_score"]["met"] is None
            if (undecided and "positive_cfo" in result["rules"]["f_score"].get("unknown", [])
                    and f"{year}-12-31" in reports.get(ticker, {}) and cash_streak < MAX_CONSECUTIVE_ERRORS):
                time.sleep(revenue_history.interval())
                try:
                    flows = _cash_flows(ticker, year)
                    cash_streak = 0
                    with conn:
                        for period, value in flows.items():
                            if period in reports[ticker]:
                                reports[ticker][period]["operating_cash_flow_ytd"] = value
                                conn.execute("UPDATE financial_summaries SET operating_cash_flow_ytd=? WHERE ticker=? AND period=?",
                                             (value, ticker, period))
                    result = judge()
                except Exception as error:
                    cash_streak += 1
                    errors.append(f"{ticker} 現金流: {type(error).__name__}: {error}")
            needs = set(result["rules"]["f_score"].get("unknown", [])) & {"lower_leverage", "no_equity_issued"}
            if (all(others) and result["rules"]["f_score"]["met"] is None and needs
                    and ticker not in filings and streak < MAX_CONSECUTIVE_ERRORS):
                time.sleep(FILING_INTERVAL)
                try:
                    filings[ticker] = _filing_facts(ticker, year)
                    streak = 0
                    downloaded += 1
                    with conn:
                        conn.execute("INSERT OR REPLACE INTO filing_facts VALUES (?,?,?,?)",
                                     (ticker, year, json.dumps(filings[ticker]), market_db.now().isoformat()))
                    result = judge()
                except Exception as error:
                    streak += 1
                    errors.append(f"{ticker}: {type(error).__name__}: {error}")
            rows.append((ticker, result["status"], result["period"], json.dumps(result["rules"], ensure_ascii=False), now.isoformat()))
        with conn:
            conn.execute("DELETE FROM fundamental_scan")
            conn.executemany("INSERT INTO fundamental_scan VALUES (?,?,?,?,?)", rows)
    return {"status": "error" if errors else "ok", "counts": Counter(row[1] for row in rows),
            "filings_downloaded": downloaded, "errors": errors}


def latest() -> dict:
    """最近一次結果：各狀態檔數、四項全過的股票（ROE 高的在前），以及全部股票的狀態；沒掃過時 scanned_at 是 None。"""
    empty = {"scanned_at": None, "counts": {}, "passed": [], "statuses": {}}
    if not market_db.DB_PATH.exists():
        return empty
    with closing(market_db.connect()) as conn:
        rows = conn.execute("SELECT ticker, status, period, rules, scanned_at FROM fundamental_scan").fetchall()
        technical = {row[0] for row in conn.execute("SELECT ticker FROM technical_scan WHERE passed=1")}
    if not rows:
        return empty
    names = {stock["ticker"]: stock["name"] for stock in stock_universe()}
    sectors = industries()
    passed = []
    for ticker, status, period, rules, _ in rows:
        if status == "passed":
            values = json.loads(rules)
            passed.append({"ticker": ticker, "name": names.get(ticker, ticker), "industry": sectors.get(ticker), "period": period,
                           "roe": values["roe"]["percent"], "revenue_yoy": values["growth"]["yoy"],
                           "revenue_month": values["growth"]["months"][-1],
                           "f_score": [values["f_score"]["low"], values["f_score"]["high"]],
                           "technical": ticker in technical})
    passed.sort(key=lambda row: -row["roe"])
    return {"scanned_at": rows[0][4], "counts": Counter(row[1] for row in rows), "passed": passed,
            "statuses": {row[0]: row[1] for row in rows}}


def main() -> int:
    summary = scan()
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if summary["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
