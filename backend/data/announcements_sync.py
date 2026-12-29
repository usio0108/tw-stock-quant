"""上市櫃公司重大訊息 → data/market.db 的 announcements。

python -m backend.data.announcements_sync                      同步最近 14 個日曆日（含今天）
python -m backend.data.announcements_sync --from D [--to D]    依日期回補（只有標題）
標題來自公開資訊觀測站，可查任一天的全市場；內文來自交易所每日批次，只有最近一天，錯過就沒有。
印一行 JSON 摘要，任何一項失敗 exit 1。
"""
import argparse
import html
import json
import re
import sqlite3
import sys
import time
import urllib.parse
import urllib.request
from contextlib import closing
from datetime import date, timedelta

from backend.data import market_db
from backend.data.market_db import connect, log_fetch, now

REQUEST_INTERVAL = 3  # 秒；觀測站查太快會被擋
MAX_CONSECUTIVE_ERRORS = 3
DEFAULT_DAYS = 14
MOPS_URL = "https://mopsov.twse.com.tw/mops/web/ajax_t05st01"
DETAIL_URLS = ("https://openapi.twse.com.tw/v1/opendata/t187ap04_L",
               "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap04_O")

_ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S | re.I)
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S | re.I)
_MARKET = re.compile(r"TYPEK\.value='(\w+)'")


def clean(text: str) -> str:
    """兩個來源的換行與罕用字寫法不同（⼈ 或 &#12040;），統一後標題才對得上。"""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", text))).strip()


def _roc(text: str) -> str:
    """'1151228' 或 '115/12/28' → '2026-12-28'。"""
    digits = text.replace("/", "")
    return date(int(digits[:-4]) + 1911, int(digits[-4:-2]), int(digits[-2:])).isoformat()


def _spoken_at(day: str, clock: str) -> str:
    digits = clock.replace(":", "").zfill(6)  # 交易所批次會去掉開頭的 0：70002 是 07:00:02
    return f"{day}T{digits[:2]}:{digits[2:4]}:{digits[4:]}+08:00"


def _fetch_day(day: date) -> str:
    form = {"encodeURIComponent": 1, "step": 1, "firstin": 1, "off": 1, "TYPEK": "all", "isnew": "false", "co_id": "",
            "year": day.year - 1911, "month": day.month, "b_date": day.day, "e_date": day.day}
    request = urllib.request.Request(MOPS_URL, data=urllib.parse.urlencode(form).encode(),
                                     headers={"User-Agent": "tw-stock-quant announcements-sync"})
    with urllib.request.urlopen(request, timeout=60) as resp:
        return resp.read().decode("utf-8")


def _fetch_details(url: str) -> list[dict]:
    request = urllib.request.Request(url, headers={"User-Agent": "tw-stock-quant announcements-sync"})
    with urllib.request.urlopen(request, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8-sig"))


def parse_day(page: str, day: date) -> list[tuple[str, str, str]]:
    """(ticker, spoken_at, title)；只留上市（sii）與上櫃（otc）。"""
    rows, seen = [], 0
    for match in _ROW.finditer(page):
        market = _MARKET.search(match[1])
        if market is None:
            continue
        seen += 1
        ticker, _, spoken_on, clock, title = (clean(cell) for cell in _CELL.findall(match[1])[:5])
        if _roc(spoken_on) != day.isoformat():
            raise ValueError(f"回應日期 {spoken_on} 與請求的 {day} 不符")
        if market[1] in ("sii", "otc"):
            rows.append((ticker, _spoken_at(day.isoformat(), clock), title))
    if not seen and "查無" not in page:
        raise ValueError("觀測站沒有回傳公告表（可能查詢太頻繁或改版）")
    return rows


def _details(rows: list[dict]) -> list[tuple]:
    result = []
    for raw in rows:
        row = {name.strip(): value for name, value in raw.items()}  # 上市的「主旨 」欄名多一個空白
        occurred = row["事實發生日"]
        result.append((row.get("公司代號") or row["SecuritiesCompanyCode"], _spoken_at(_roc(row["發言日期"]), row["發言時間"]),
                       clean(row["主旨"]), row["說明"].replace("\r\n", "\n").strip(), row["符合條款"] or None,
                       _roc(occurred) if occurred else None))
    return result


def _is_final(conn: sqlite3.Connection, day: date) -> bool:
    return conn.execute("SELECT 1 FROM announcements WHERE spoken_at >= ? AND spoken_at < ? AND source='mops_t05st01'"
                        " AND substr(fetched_at, 1, 10) > ? LIMIT 1",
                        (day.isoformat(), (day + timedelta(days=1)).isoformat(), day.isoformat())).fetchone() is not None


def run_logged(conn: sqlite3.Connection, source: str, endpoint: str, work) -> int:
    """work(started) 寫入資料並回傳列數；資料與 fetch_log 同一個 transaction。"""
    started = now().isoformat()
    try:
        with conn:
            count = work(started)
            log_fetch(conn, source, endpoint, started, now().isoformat(), "ok" if count else "empty", count, None)
        return count
    except Exception as error:
        with conn:
            log_fetch(conn, source, endpoint, started, now().isoformat(), "error", None, f"{type(error).__name__}: {error}")
        raise


def sync(conn: sqlite3.Connection, start: date, end: date, *, details: bool) -> dict:
    counts = dict.fromkeys(("days", "skipped", "titles", "details"), 0)
    errors: list[str] = []
    streak = 0

    def store_titles(day: date):
        def work(started: str) -> int:
            rows = parse_day(_fetch_day(day), day)
            conn.executemany("INSERT INTO announcements(ticker, spoken_at, title, source, fetched_at)"
                             " VALUES (?,?,?,'mops_t05st01',?)"
                             " ON CONFLICT DO UPDATE SET source=excluded.source, fetched_at=excluded.fetched_at",
                             [(*row, started) for row in rows])
            return len(rows)
        return work

    def store_details(url: str):
        def work(started: str) -> int:
            rows = _details(_fetch_details(url))
            conn.executemany("INSERT INTO announcements(ticker, spoken_at, title, detail, clause, occurred_on, source, fetched_at)"
                             " VALUES (?,?,?,?,?,?,'exchange_daily',?) ON CONFLICT DO UPDATE SET detail=excluded.detail,"
                             " clause=excluded.clause, occurred_on=excluded.occurred_on", [(*row, started) for row in rows])
            return len(rows)
        return work

    for offset in range((end - start).days + 1):
        day = start + timedelta(days=offset)
        if _is_final(conn, day):
            counts["skipped"] += 1
            continue
        time.sleep(REQUEST_INTERVAL)
        try:
            counts["titles"] += run_logged(conn, "mops_t05st01", f"{MOPS_URL}?date={day}", store_titles(day))
            counts["days"] += 1
            streak = 0
        except Exception as error:
            errors.append(f"{day}: {type(error).__name__}: {error}")
            streak += 1
            if streak == MAX_CONSECUTIVE_ERRORS:
                errors.append(f"連續 {MAX_CONSECUTIVE_ERRORS} 次錯誤，停止抓取標題")
                break
    for url in DETAIL_URLS if details else ():
        try:
            counts["details"] += run_logged(conn, "exchange_daily", url, store_details(url))
        except Exception as error:
            errors.append(f"{url}: {type(error).__name__}: {error}")
    return {"status": "error" if errors else "ok", **counts, "errors": errors}


def recent(ticker: str, limit: int = 50) -> dict:
    """新到舊；covered_from 是全市場最早一則的日期，None 代表還沒同步過。"""
    if not market_db.DB_PATH.exists():
        return {"records": [], "covered_from": None}
    with closing(connect()) as conn:
        rows = conn.execute("SELECT spoken_at, title, detail, clause, occurred_on FROM announcements"
                            " WHERE ticker=? ORDER BY spoken_at DESC LIMIT ?", (ticker, limit)).fetchall()
        earliest = conn.execute("SELECT MIN(spoken_at) FROM announcements").fetchone()[0]
    return {"records": [dict(zip(("spoken_at", "title", "detail", "clause", "occurred_on"), row, strict=True)) for row in rows],
            "covered_from": earliest[:10] if earliest else None}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m backend.data.announcements_sync")
    parser.add_argument("--from", dest="start", type=date.fromisoformat, help="回補起日 YYYY-MM-DD")
    parser.add_argument("--to", dest="end", type=date.fromisoformat, help="回補迄日，預設今天")
    args = parser.parse_args(argv)
    today = now().date()
    if args.end and not args.start:
        parser.error("--to 需要搭配 --from")
    end = args.end or today
    start = args.start or today - timedelta(days=DEFAULT_DAYS - 1)
    if start > end:
        parser.error("--from 不可晚於 --to")
    if end > today:
        parser.error("--to 不可晚於今天")
    with closing(connect()) as conn:
        summary = sync(conn, start, end, details=args.start is None)
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if summary["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
