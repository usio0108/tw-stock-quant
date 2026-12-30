"""上市櫃公司月營收與出現時間 → data/market.db 的 monthly_revenue。

python -m backend.data.monthly_revenue_sync
來源是證交所與櫃買中心 OpenAPI，只有最新一個月；歷史月份見 revenue_history。
官方不提供逐公司的公布時間，所以每天抓一次，記下「上次還沒有、這次出現」的區間。
數值有更正就另存一列，不覆寫。印一行 JSON 摘要，任何一項失敗 exit 1。
"""
import json
import re
import sqlite3
import sys
from contextlib import closing
from datetime import date

from backend.data import market_db
from backend.data.announcements_sync import run_logged
from backend.data.market_db import connect
from backend.data_service.sources.official_statements import REVENUE_URLS, revenue_rows

SOURCE_URL = "https://openapi.twse.com.tw/"

_REVENUE_TITLE = re.compile(r"營收|營業額|營業收入")
# 更正、預估、代子公司公告、回應報導都不是該公司當月營收的首次公布
_NOT_FIRST_RELEASE = re.compile(r"更正|補充|預估|財測|子公司|報導|媒體|澄清")


def sync(conn: sqlite3.Connection) -> dict:
    counts = dict.fromkeys(("rows", "new", "revised"), 0)
    errors: list[str] = []

    def store(url: str):
        def work(started: str) -> int:
            rows = revenue_rows(url)
            if not rows:
                raise ValueError("營收表沒有任何公司")
            checked = conn.execute("SELECT MAX(started_at) FROM fetch_log WHERE endpoint=? AND status='ok'", (url,)).fetchone()[0]
            for ticker, month, revenue, prior in rows:
                old, old_prior, seen = conn.execute(
                    "SELECT revenue, prior_year_revenue, first_seen_at FROM monthly_revenue WHERE ticker=? AND month=?"
                    " ORDER BY first_seen_at DESC LIMIT 1", (ticker, month)).fetchone() or (None, None, None)
                if old == revenue and prior in (None, old_prior):
                    continue
                if old == revenue and old_prior is None:  # 補上原本沒存的欄位，不算更正
                    conn.execute("UPDATE monthly_revenue SET prior_year_revenue=? WHERE ticker=? AND month=? AND first_seen_at=?",
                                 (prior, ticker, month, seen))
                    continue
                counts["new" if seen is None else "revised"] += 1
                conn.execute("INSERT INTO monthly_revenue(ticker, month, revenue, absent_at, first_seen_at, prior_year_revenue)"
                             " VALUES (?,?,?,?,?,?)", (ticker, month, revenue, checked, started, prior))
            return len(rows)
        return work

    for url in REVENUE_URLS.values():
        try:
            counts["rows"] += run_logged(conn, "monthly_revenue", url, store(url))
        except Exception as error:
            errors.append(f"{url}: {type(error).__name__}: {error}")
    return {"status": "error" if errors else "ok", **counts, "errors": errors}


def _announced_at(titles: list[tuple[str, str]], month: str, first_seen_at: str) -> str | None:
    year, number = int(month[:4]), int(month[5:])
    period = re.compile(rf"(?<!\d)({year}|{year - 1911})\s*年度?\s*0?{number}\s*月")
    released = _next_month(date(year, number, 1)).isoformat()
    return next((spoken_at for spoken_at, title in titles
                 if released <= spoken_at <= first_seen_at and period.search(title)
                 and _REVENUE_TITLE.search(title) and not _NOT_FIRST_RELEASE.search(title)), None)


def release_dates(ticker: str) -> dict[str, dict]:
    """月份 → 首次公布的時間證據；announced_at 是公司公告時間，否則公布於 absent_at 與 first_seen_at 之間。"""
    if not market_db.DB_PATH.exists():
        return {}
    with closing(connect()) as conn:
        rows = conn.execute("SELECT month, absent_at, first_seen_at FROM monthly_revenue WHERE ticker=?"
                            " ORDER BY first_seen_at DESC", (ticker,)).fetchall()
        titles = conn.execute("SELECT spoken_at, title FROM announcements WHERE ticker=? ORDER BY spoken_at",
                              (ticker,)).fetchall()
    return {month: {"announced_at": _announced_at(titles, month, seen), "absent_at": absent, "first_seen_at": seen}
            for month, absent, seen in rows}  # 新到舊，同月份留下最早一列


def official_amounts(ticker: str, end: date) -> dict | None:
    """end 當天已抓到的最近三個營收月份與各自的去年同月（元）；沒有同步資料時回 None。"""
    if not market_db.DB_PATH.exists():
        return None
    with closing(connect()) as conn:
        rows = conn.execute("SELECT month, revenue, prior_year_revenue FROM monthly_revenue"
                            " WHERE ticker=? AND substr(first_seen_at, 1, 10) <= ? ORDER BY month, first_seen_at",
                            (ticker, end.isoformat())).fetchall()
    latest = {month: (revenue, prior) for month, revenue, prior in rows}  # 同月份留下最新一列
    amounts = {}
    for month, (revenue, prior) in list(latest.items())[-3:]:
        amounts[f"{month}-01"] = {"revenue": revenue}
        amounts[f"{int(month[:4]) - 1}{month[4:]}-01"] = {"revenue": prior}
    return {"basis": "monthly", "source_url": SOURCE_URL, "period_amounts": amounts} if amounts else None


def _next_month(day: date) -> date:
    return date(day.year + day.month // 12, day.month % 12 + 1, 1)


def main() -> int:
    with closing(connect()) as conn:
        summary = sync(conn)
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if summary["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
