"""上市櫃公司月營收與出現時間 → data/market.db 的 monthly_revenue。

python -m backend.data.monthly_revenue_sync                            同步最近 3 個已結束的月份
python -m backend.data.monthly_revenue_sync --from YYYY-MM [--to YYYY-MM]  依營收月份回補（只有數值，沒有公布日）
觀測站不提供逐公司的公布時間，所以每天抓一次，記下「上次還沒有、這次出現」的區間。
數值有更正就另存一列，不覆寫。印一行 JSON 摘要，任何一項失敗 exit 1。
"""
import argparse
import json
import re
import sqlite3
import sys
import time
import urllib.request
from contextlib import closing
from datetime import date

from backend.data import market_db
from backend.data.announcements_sync import clean, run_logged
from backend.data.market_db import connect, now

REQUEST_INTERVAL = 3  # 秒；觀測站查太快會被擋
MAX_CONSECUTIVE_ERRORS = 3
DEFAULT_MONTHS = 3
SOURCE_URL = "https://mopsov.twse.com.tw/mops/web/t21sc04_ifrs"  # 彙總表查詢頁
# 上市／上櫃 × 國內（0）／國外（1，KY 股）公司
URLS = [f"https://mopsov.twse.com.tw/nas/t21/{market}/t21sc03_{{}}_{{}}_{kind}.html"
        for market in ("sii", "otc") for kind in (0, 1)]

_ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S | re.I)
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S | re.I)
_REVENUE_TITLE = re.compile(r"營收|營業額|營業收入")
# 更正、預估、代子公司公告、回應報導都不是該公司當月營收的首次公布
_NOT_FIRST_RELEASE = re.compile(r"更正|補充|預估|財測|子公司|報導|媒體|澄清")


def _fetch(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "tw-stock-quant monthly-revenue-sync"})
    with urllib.request.urlopen(request, timeout=60) as resp:
        return resp.read().decode("cp950", "replace")  # 罕用字只出現在名稱與備註，不影響數字


def parse(page: str, month: date) -> dict[str, tuple[int, int | None]]:
    """ticker → （當月營收, 去年當月營收），單位元；去年欄空白為 None。"""
    if f"{month.year - 1911}年{month.month}月份" not in re.sub(r"\s", "", page) or "</html>" not in page.lower():
        raise ValueError(f"回應不是 {month:%Y-%m} 的完整營收表")
    rows = {}
    for match in _ROW.finditer(page):
        cells = [clean(cell) for cell in _CELL.findall(match[1])]
        if len(cells) >= 10 and re.fullmatch(r"\d{4}", cells[0]):
            prior = cells[4].replace(",", "")
            rows[cells[0]] = (int(cells[2].replace(",", "")) * 1000,
                              int(prior) * 1000 if re.fullmatch(r"-?\d+", prior) else None)
    if not rows and "查無資料" not in page:
        raise ValueError("營收表沒有任何公司（可能改版）")
    return rows


def sync(conn: sqlite3.Connection, months: list[date]) -> dict:
    counts = dict.fromkeys(("pages", "rows", "new", "revised"), 0)
    errors: list[str] = []
    streak = 0

    def store(url: str, month: date):
        def work(started: str) -> int:
            rows = parse(_fetch(url), month)
            key = f"{month:%Y-%m}"
            checked = conn.execute("SELECT MAX(started_at) FROM fetch_log WHERE endpoint=? AND status IN ('ok','empty')",
                                   (url,)).fetchone()[0]
            stored = {row[0]: row[1:] for row in conn.execute(
                "SELECT ticker, revenue, prior_year_revenue, first_seen_at FROM monthly_revenue"
                " WHERE month=? ORDER BY first_seen_at", (key,))}
            for ticker, (revenue, prior) in rows.items():
                old, old_prior, seen = stored.get(ticker, (None, None, None))
                if old == revenue and prior in (None, old_prior):
                    continue
                if old == revenue and old_prior is None:  # 補上原本沒存的欄位，不算更正
                    conn.execute("UPDATE monthly_revenue SET prior_year_revenue=? WHERE ticker=? AND month=? AND first_seen_at=?",
                                 (prior, ticker, key, seen))
                    continue
                counts["revised" if ticker in stored else "new"] += 1
                conn.execute("INSERT INTO monthly_revenue(ticker, month, revenue, absent_at, first_seen_at, prior_year_revenue)"
                             " VALUES (?,?,?,?,?,?)", (ticker, key, revenue, checked, started, prior))
            return len(rows)
        return work

    for month in months:
        for template in URLS:
            url = template.format(month.year - 1911, month.month)
            time.sleep(REQUEST_INTERVAL)
            try:
                counts["rows"] += run_logged(conn, "mops_t21sc03", url, store(url, month))
                counts["pages"] += 1
                streak = 0
            except Exception as error:
                errors.append(f"{url}: {type(error).__name__}: {error}")
                streak += 1
                if streak == MAX_CONSECUTIVE_ERRORS:
                    errors.append(f"連續 {MAX_CONSECUTIVE_ERRORS} 次錯誤，停止抓取")
                    return {"status": "error", **counts, "errors": errors}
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


def _month(text: str) -> date:
    return date.fromisoformat(f"{text}-01")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m backend.data.monthly_revenue_sync")
    parser.add_argument("--from", dest="start", type=_month, help="回補起始營收月份 YYYY-MM")
    parser.add_argument("--to", dest="end", type=_month, help="回補結束營收月份，預設上個月")
    args = parser.parse_args(argv)
    today = now().date()
    last = date(today.year - (today.month == 1), (today.month - 2) % 12 + 1, 1)
    if args.end and not args.start:
        parser.error("--to 需要搭配 --from")
    end = args.end or last
    if end > last:
        parser.error("--to 不可晚於上個月")
    if args.start and args.start > end:
        parser.error("--from 不可晚於 --to")
    months = [end]
    while months[0] > args.start if args.start else len(months) < DEFAULT_MONTHS:
        first = months[0]
        months.insert(0, date(first.year - (first.month == 1), (first.month - 2) % 12 + 1, 1))
    with closing(connect()) as conn:
        summary = sync(conn, months)
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if summary["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
