"""上市櫃公司重大訊息 → data/market.db 的 announcements。

python -m backend.data.announcements_sync
來源是證交所與櫃買中心 OpenAPI 的每日批次，只有最近一天；停機超過一天，中間的公告補不回來。
印一行 JSON 摘要，任何一項失敗 exit 1。
"""
import html
import json
import re
import sqlite3
import sys
import urllib.request
from contextlib import closing
from datetime import date

from backend.data import market_db
from backend.data.market_db import connect, log_fetch, now

URLS = ("https://openapi.twse.com.tw/v1/opendata/t187ap04_L",
        "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap04_O")


def clean(text: str) -> str:
    """還原罕用字編碼（&#12040; → ⼈）並合併換行，同一則公告重抓時標題才會相同。"""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", text))).strip()


def _roc(text: str) -> str:
    """'1151228' → '2026-12-28'。"""
    return date(int(text[:-4]) + 1911, int(text[-4:-2]), int(text[-2:])).isoformat()


def _spoken_at(day: str, clock: str) -> str:
    digits = clock.zfill(6)  # 交易所批次會去掉開頭的 0：70002 是 07:00:02
    return f"{day}T{digits[:2]}:{digits[2:4]}:{digits[4:]}+08:00"


def _fetch(url: str) -> list[dict]:
    request = urllib.request.Request(url, headers={"User-Agent": "tw-stock-quant announcements-sync"})
    with urllib.request.urlopen(request, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8-sig"))


def _details(rows: list[dict]) -> list[tuple]:
    result = []
    for raw in rows:
        row = {name.strip(): value for name, value in raw.items()}  # 上市的「主旨 」欄名多一個空白
        occurred = row["事實發生日"]
        result.append((row.get("公司代號") or row["SecuritiesCompanyCode"], _spoken_at(_roc(row["發言日期"]), row["發言時間"]),
                       clean(row["主旨"]), row["說明"].replace("\r\n", "\n").strip(), row["符合條款"] or None,
                       _roc(occurred) if occurred else None))
    return result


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


def sync(conn: sqlite3.Connection) -> dict:
    counts = {"rows": 0}
    errors: list[str] = []

    def store(url: str):
        def work(started: str) -> int:
            rows = _details(_fetch(url))
            conn.executemany("INSERT INTO announcements(ticker, spoken_at, title, detail, clause, occurred_on, source, fetched_at)"
                             " VALUES (?,?,?,?,?,?,'exchange_daily',?) ON CONFLICT DO UPDATE SET detail=excluded.detail,"
                             " clause=excluded.clause, occurred_on=excluded.occurred_on", [(*row, started) for row in rows])
            return len(rows)
        return work

    for url in URLS:
        try:
            counts["rows"] += run_logged(conn, "exchange_daily", url, store(url))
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


def main() -> int:
    with closing(connect()) as conn:
        summary = sync(conn)
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if summary["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
