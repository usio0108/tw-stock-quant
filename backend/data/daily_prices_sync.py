"""證交所／櫃買中心官方日行情（未還原）→ data/market.db 的 daily_prices_raw。

python -m backend.data.daily_prices_sync                      同步最近 14 個日曆日（含今天）
python -m backend.data.daily_prices_sync --from D [--to D]    依日期回補
印一行 JSON 摘要，任何一項失敗 exit 1。假日回應為 empty，不算失敗。
週末也照抓（台股有週六補行交易日）。
"""
import argparse
import json
import sqlite3
import sys
import time
import urllib.request
from datetime import date, timedelta
from decimal import Decimal

from backend.data.market_db import connect, is_final, is_trading_day, log_fetch, now

REQUEST_INTERVAL = 2  # 秒；專案規則：TWSE 每 5 秒最多 3 次
MAX_CONSECUTIVE_ERRORS = 3  # 連續錯這麼多次就停止請求該市場（可能被擋了）
DEFAULT_DAYS = 14

# 欄位依序：代號、開、高、低、收、成交股數、成交金額、成交筆數（一律用欄名查位置）
_TWSE_FIELDS = ("證券代號", "開盤價", "最高價", "最低價", "收盤價", "成交股數", "成交金額", "成交筆數")
_TPEX_FIELDS = ("代號", "開盤", "最高", "最低", "收盤", "成交股數", "成交金額(元)", "成交筆數")


def _number(text: str) -> str:
    return text.replace(",", "").strip()


def _cents(text: str) -> int | None:
    """價格字串 → 0.01 元整數；全是橫線代表當日沒有價格。"""
    value = _number(text)
    if value and not value.strip("-"):
        return None
    cents = Decimal(value) * 100
    if cents != cents.to_integral_value():
        raise ValueError(f"價格不是 0.01 的整數倍：{text!r}")
    return int(cents)


def _quote_tables(payload: dict, names: tuple) -> list[dict]:
    tables = [t for t in payload.get("tables", []) if names[0] in (t.get("fields") or [])]
    if not tables:
        raise ValueError(f"回應沒有含「{names[0]}」的行情表")
    return tables


def _rows(payload: dict, tables: list[dict], names: tuple, day: date) -> list[tuple]:
    """(ticker, open, high, low, close, volume, turnover, trades)；沒有資料列回空 list。"""
    if not any(t["data"] for t in tables):
        return []
    if payload.get("date") != f"{day:%Y%m%d}":
        raise ValueError(f"回應日期 {payload.get('date')} 與請求的 {day:%Y%m%d} 不符")
    rows = []
    for table in tables:
        missing = [n for n in names if n not in table["fields"]]
        if missing:
            raise ValueError(f"行情表缺欄位：{'、'.join(missing)}")
        index = [table["fields"].index(n) for n in names]
        for raw in table["data"]:
            ticker, *prices, volume, turnover, trades = (raw[i] for i in index)
            rows.append((ticker.strip(), *map(_cents, prices),
                         int(_number(volume)), int(_number(turnover)), int(_number(trades))))
    if all(r[4] is None for r in rows):
        raise ValueError("整份回應沒有任何收盤價")
    return rows


def parse_twse(payload: dict, day: date) -> list[tuple]:
    stat = payload.get("stat", "")
    if "沒有符合條件" in stat:
        return []
    if stat != "OK":
        raise ValueError(f"TWSE stat 異常：{stat!r}")
    rows = _rows(payload, _quote_tables(payload, _TWSE_FIELDS), _TWSE_FIELDS, day)
    if not rows:
        raise ValueError("TWSE stat 為 OK 但行情表是空的")
    return rows


def parse_tpex(payload: dict, day: date) -> list[tuple]:
    stat = payload.get("stat")
    if stat != "ok":
        raise ValueError(f"TPEx stat 異常：{stat!r}")
    tables = _quote_tables(payload, _TPEX_FIELDS)
    for table in tables:
        if len(table["data"]) != table.get("totalCount"):
            raise ValueError(f"{table.get('title')} 只有 {len(table['data'])} 列，"
                             f"totalCount 為 {table.get('totalCount')}（資料被截斷）")
    rows = _rows(payload, tables, _TPEX_FIELDS, day)
    return [r for r in rows if not (len(r[0]) == 6 and r[0].startswith("7"))]  # 7 開頭六碼是權證


MARKETS = {
    "TWSE": ("twse_mi_index", "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX"
             "?date={:%Y%m%d}&type=ALLBUT0999&response=json", parse_twse),
    "TPEx": ("tpex_daily_quotes", "https://www.tpex.org.tw/www/zh-tw/afterTrading/dailyQuotes"
             "?date={:%Y/%m/%d}&response=json", parse_tpex),
}


def _fetch(url: str) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": "tw-stock-quant daily-prices-sync"})
    with urllib.request.urlopen(request, timeout=120) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _store(conn: sqlite3.Connection, source: str, day: date, rows: list[tuple], fetched_at: str) -> None:
    conn.executemany(
        "INSERT INTO daily_prices_raw(ticker, open_cents, high_cents, low_cents, close_cents, volume_shares,"
        " turnover_twd, trades, trade_date, source, fetched_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)"
        " ON CONFLICT(ticker, trade_date) DO UPDATE SET open_cents=excluded.open_cents,"
        " high_cents=excluded.high_cents, low_cents=excluded.low_cents, close_cents=excluded.close_cents,"
        " volume_shares=excluded.volume_shares, turnover_twd=excluded.turnover_twd, trades=excluded.trades,"
        " source=excluded.source, fetched_at=excluded.fetched_at",
        [(*r, day.isoformat(), source, fetched_at) for r in rows])


def sync(conn: sqlite3.Connection, start: date, end: date) -> dict:
    return sync_days(conn, [start + timedelta(days=i) for i in range((end - start).days + 1)])


def sync_days(conn: sqlite3.Connection, days: list[date]) -> dict:
    """每個 (市場, 日期) 一個 transaction，重跑收斂到同一結果。"""
    counts = {m: dict.fromkeys(("ok", "empty", "skipped", "error", "rows"), 0) for m in MARKETS}
    errors: list[str] = []
    empty: list[tuple[str, date]] = []
    streak = dict.fromkeys(MARKETS, 0)
    for day in days:
        for market, (source, template, parse) in MARKETS.items():
            if streak[market] >= MAX_CONSECUTIVE_ERRORS:
                continue
            url = template.format(day)
            if is_final(conn, url, day):
                counts[market]["skipped"] += 1
                continue
            time.sleep(REQUEST_INTERVAL)
            started = now().isoformat()
            try:
                rows = parse(_fetch(url), day)
                status = "ok" if rows else "empty"
                with conn:
                    _store(conn, source, day, rows, started)
                    log_fetch(conn, source, url, started, now().isoformat(), status, len(rows), None)
            except Exception as error:
                message = f"{type(error).__name__}: {error}"
                with conn:
                    log_fetch(conn, source, url, started, now().isoformat(), "error", None, message)
                counts[market]["error"] += 1
                errors.append(f"{market} {day}: {message}")
                streak[market] += 1
                if streak[market] == MAX_CONSECUTIVE_ERRORS:
                    errors.append(f"{market} 連續 {MAX_CONSECUTIVE_ERRORS} 次錯誤，本次不再請求")
                continue
            streak[market] = 0
            counts[market][status] += 1
            counts[market]["rows"] += len(rows)
            if status == "empty":
                empty.append((market, day))
    # 兩個市場同時休市；過去的日子只有一邊是空的，代表那一頁當時沒給資料
    errors += [f"{market} {day}: 另一個市場有交易，這一頁卻是空的" for market, day in empty
               if day < now().date() and is_trading_day(conn, day)]
    return {"status": "error" if errors else "ok", "markets": counts, "errors": errors}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m backend.data.daily_prices_sync")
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
    summary = sync(connect(), start, end)
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if summary["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
