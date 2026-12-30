"""全市場籌碼 → data/market.db：每日法人買賣超與融資融券（chip_daily）、每週千張大戶（big_holders）。

python -m backend.data.chip_sync                      補最近 14 天
python -m backend.data.chip_sync --from D [--to D]    依日期回補法人與融資融券
千張大戶官方只提供最新一週，漏掉就補不回來。印一行 JSON 摘要，任何一頁失敗 exit 1。
"""
import argparse
import csv
import io
import json
import sqlite3
import sys
import time
import urllib.request
from contextlib import closing
from datetime import date, datetime, timedelta

from backend.data.announcements_sync import run_logged
from backend.data.market_db import connect, is_final, is_trading_day, now

REQUEST_INTERVAL = 2  # 秒；證交所每 5 秒最多 3 次
DEFAULT_DAYS = 14
MAX_CONSECUTIVE_ERRORS = 4
HOLDERS = "https://opendata.tdcc.com.tw/getOD.ashx?id=1-5"
BIG_HOLDER_LEVEL = "15"  # 持股超過 1,000 張
INSTITUTIONAL = ("foreign_net", "trust_net", "dealer_net")
MARGIN = ("margin_balance", "short_balance")
SHARES = {"https://openapi.twse.com.tw/v1/opendata/t187ap03_L": ("公司代號", "已發行普通股數或TDR原股發行股數"),
          "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O": ("SecuritiesCompanyCode", "IssueShares")}
_T86 = ("證券代號", "外陸資買賣超股數(不含外資自營商)", "投信買賣超股數", "自營商買賣超股數")


def _fetch(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "tw-stock-quant chip-sync"})
    with urllib.request.urlopen(request, timeout=60) as resp:
        return resp.read().decode("utf-8-sig")


def _int(text: str) -> int:
    return int(text.replace(",", ""))


def _check_date(payload: dict, day: date) -> None:
    if payload.get("date") != f"{day:%Y%m%d}":
        raise ValueError(f"回應日期 {payload.get('date')} 與請求的 {day:%Y%m%d} 不符")


def _twse(payload: dict, day: date) -> bool:
    """有資料回 True，休市回 False，其餘都是異常。"""
    if "沒有符合條件" in payload.get("stat", ""):
        return False
    if payload.get("stat") != "OK":
        raise ValueError(f"TWSE stat 異常：{payload.get('stat')!r}")
    _check_date(payload, day)
    return True


def _tpex(payload: dict, day: date) -> list[list[str]]:
    if payload.get("stat") != "ok":
        raise ValueError(f"TPEx stat 異常：{payload.get('stat')!r}")
    _check_date(payload, day)
    table = payload["tables"][0] if payload.get("tables") else {"data": []}
    if len(table["data"]) != (table.get("totalCount") or 0):
        raise ValueError("TPEx 資料被截斷")
    return table["data"]


def parse_twse_institutional(payload: dict, day: date) -> list[tuple]:
    if not _twse(payload, day):
        return []
    index = [payload["fields"].index(name) for name in _T86]
    return [(row[index[0]].strip(), *(_int(row[i]) for i in index[1:])) for row in payload["data"]]


def parse_tpex_institutional(payload: dict, day: date) -> list[tuple]:
    rows = []
    for row in _tpex(payload, day):
        # 欄名都叫「買賣超股數」，只能靠位置；用合計欄確認位置沒有改變
        foreign, foreign_all, trust, dealer, total = (_int(row[i]) for i in (4, 10, 13, 22, 23))
        if foreign_all + trust + dealer != total:
            raise ValueError(f"{row[0]} 三大法人合計對不上，欄位可能改變")
        rows.append((row[0].strip(), foreign, trust, dealer))
    return rows


def parse_twse_margin(payload: dict, day: date) -> list[tuple]:
    if not _twse(payload, day):
        return []
    table = next(t for t in payload["tables"] if "代號" in (t.get("fields") or []))
    names = table["fields"]
    if [names[i] for i in (6, 12)] != ["今日餘額", "今日餘額"]:
        raise ValueError("TWSE 融資融券欄位改變")
    return [(row[0].strip(), _int(row[6]), _int(row[12])) for row in table["data"]]


def parse_tpex_margin(payload: dict, day: date) -> list[tuple]:
    rows = _tpex(payload, day)
    if not rows:
        return []
    index = [payload["tables"][0]["fields"].index(name) for name in ("代號", "資餘額", "券餘額")]
    return [(row[index[0]].strip(), *(_int(row[i]) for i in index[1:])) for row in rows]


PAGES = {
    "twse_t86": ("https://www.twse.com.tw/rwd/zh/fund/T86?date={:%Y%m%d}&selectType=ALLBUT0999&response=json",
                 parse_twse_institutional, INSTITUTIONAL),
    "tpex_insti": ("https://www.tpex.org.tw/www/zh-tw/insti/dailyTrade?type=Daily&sect=EW&date={:%Y/%m/%d}&response=json",
                   parse_tpex_institutional, INSTITUTIONAL),
    "twse_margin": ("https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN?date={:%Y%m%d}&selectType=ALL&response=json",
                    parse_twse_margin, MARGIN),
    "tpex_margin": ("https://www.tpex.org.tw/www/zh-tw/margin/balance?date={:%Y/%m/%d}&response=json",
                    parse_tpex_margin, MARGIN),
}


def _store_holders(conn: sqlite3.Connection):
    def work(started: str) -> int:
        rows = [(row["證券代號"].strip(), datetime.strptime(row["資料日期"], "%Y%m%d").date().isoformat(),
                 float(row["占集保庫存數比例%"]), started)
                for row in csv.DictReader(io.StringIO(_fetch(HOLDERS))) if row["持股分級"] == BIG_HOLDER_LEVEL]
        if not rows:
            raise ValueError("集保資料沒有任何千張大戶列")
        conn.executemany("INSERT OR IGNORE INTO big_holders VALUES (?,?,?,?)", rows)
        return len(rows)
    return work


def _store_shares(conn: sqlite3.Connection, url: str):
    def work(started: str) -> int:
        code, field = SHARES[url]
        rows = [(row[code].strip(), int(row[field]), started) for row in json.loads(_fetch(url)) if int(row[field]) > 0]
        conn.executemany("INSERT OR REPLACE INTO issued_shares VALUES (?,?,?)", rows)
        return len(rows)
    return work


def sync(conn: sqlite3.Connection, start: date, end: date) -> dict:
    """大戶與發行股數的最新快照，加上每日法人與融資融券。"""
    errors: list[str] = []
    for source, url, work in (("tdcc_holders", HOLDERS, _store_holders(conn)),
                              *(("issued_shares", url, _store_shares(conn, url)) for url in SHARES)):
        time.sleep(REQUEST_INTERVAL)
        try:
            run_logged(conn, source, url, work)
        except Exception as error:
            errors.append(f"{source}: {type(error).__name__}: {error}")
    result = sync_days(conn, [start + timedelta(days=i) for i in range((end - start).days + 1)])
    errors += result["errors"]
    return {**result, "status": "error" if errors else "ok", "errors": errors}


def sync_days(conn: sqlite3.Connection, days: list[date]) -> dict:
    counts = dict.fromkeys(("pages", "holidays", "skipped", "rows"), 0)
    errors: list[str] = []
    streak = 0

    def store(url: str, parse, fields: tuple, day: date):
        def work(started: str) -> int:
            rows = parse(json.loads(_fetch(url)), day)
            if not rows and day < now().date() and is_trading_day(conn, day):
                raise ValueError("交易日卻沒有資料")
            conn.executemany(
                f"INSERT INTO chip_daily(ticker, trade_date, fetched_at, {', '.join(fields)}) VALUES (?,?,?{',?' * len(fields)})"
                f" ON CONFLICT(ticker, trade_date) DO UPDATE SET fetched_at=excluded.fetched_at,"
                f" {', '.join(f'{f}=excluded.{f}' for f in fields)}",
                [(ticker, day.isoformat(), started, *values) for ticker, *values in rows])
            return len(rows)
        return work

    for day in days:
        for source, (template, parse, fields) in PAGES.items():
            url = template.format(day)
            if is_final(conn, url, day):  # 融資融券要到晚上才公布
                counts["skipped"] += 1
                continue
            time.sleep(REQUEST_INTERVAL)
            try:
                rows = run_logged(conn, source, url, store(url, parse, fields, day))
                counts["pages" if rows else "holidays"] += 1
                counts["rows"] += rows
                streak = 0
            except Exception as error:
                errors.append(f"{source} {day}: {type(error).__name__}: {error}")
                streak += 1
                if streak == MAX_CONSECUTIVE_ERRORS:
                    errors.append(f"連續 {MAX_CONSECUTIVE_ERRORS} 次錯誤，停止抓取")
                    return {"status": "error", **counts, "errors": errors}
    return {"status": "error" if errors else "ok", **counts, "errors": errors}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m backend.data.chip_sync")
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
    with closing(connect()) as conn:
        summary = sync(conn, start, end)
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if summary["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
