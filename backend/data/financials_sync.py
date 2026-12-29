"""上市櫃公司每季財報彙總（觀測站，一頁含整個市場一季）→ data/market.db 的 financial_summaries。

python -m backend.data.financials_sync
第一次補齊最近 6 季與 3 個年度（約 3 分鐘），之後只重抓申報期內的季度。
損益與現金流是年初起累計，單季要相減；金額單位元，NULL＝表上沒有這一欄或沒有數字。
印一行 JSON 摘要，任何一頁失敗 exit 1。
"""
import json
import re
import sqlite3
import sys
import time
import urllib.parse
import urllib.request
from contextlib import closing
from datetime import date, timedelta

from backend.data.announcements_sync import clean, run_logged
from backend.data.market_db import connect, now
from backend.indicators.fundamental import previous_quarter

URL = "https://mopsov.twse.com.tw/mops/web/ajax_"
REQUEST_INTERVAL = 3  # 秒；觀測站查太快會被擋
MAX_CONSECUTIVE_ERRORS = 3
QUARTERS, ANNUALS = 6, 3
FILING_WINDOW = timedelta(days=120)  # 年報最晚期末後 3 個月申報，留緩衝給遲交與更正
MIN_COMPANIES = 500  # 單一市場過了申報期限仍少於這個數就是頁面壞掉

# 報表 → 欄位 → 可能的欄名（各產業格式不同，依序取第一個有的）
REPORTS = {
    "t163sb04": {"revenue_ytd": ("營業收入", "收入"), "gross_profit_ytd": ("營業毛利（毛損）淨額",),
                 "net_income_ytd": ("本期淨利（淨損）", "本期稅後淨利（淨損）"),
                 "parent_net_income_ytd": ("淨利（淨損）歸屬於母公司業主", "淨利（損）歸屬於母公司業主")},
    "t163sb05": {"assets": ("資產總計", "資產總額"), "current_assets": ("流動資產",),
                 "current_liabilities": ("流動負債",), "equity": ("權益總計", "權益總額")},
    "t163sb20": {"operating_cash_flow_ytd": ("營業活動之淨現金流入（流出）",)},
}

_TABLE = re.compile(r"<table.*?</table>", re.S | re.I)
_ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S | re.I)
_HEAD = re.compile(r"<th[^>]*>(.*?)</th>", re.S | re.I)
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S | re.I)


def _fetch(report: str, market: str, period: str) -> str:
    form = {"encodeURIComponent": 1, "step": 1, "firstin": 1, "off": 1, "isQuery": "Y", "TYPEK": market,
            "year": int(period[:4]) - 1911, "season": f"{int(period[5:7]) // 3:02d}"}
    request = urllib.request.Request(URL + report, data=urllib.parse.urlencode(form).encode(),
                                     headers={"User-Agent": "tw-stock-quant financials-sync"})
    with urllib.request.urlopen(request, timeout=60) as resp:
        return resp.read().decode("utf-8")


def _amount(text: str) -> int | None:
    text = text.replace(",", "")
    return int(text) * 1000 if re.fullmatch(r"-?\d+", text) else None  # 「--」是沒有數字


def parse(page: str, report: str) -> dict[str, dict]:
    """ticker → 各欄金額（元）。"""
    rows: dict[str, dict] = {}
    for table in _TABLE.findall(page):
        lines = _ROW.findall(table)
        head = [clean(cell) for cell in _HEAD.findall(lines[0])] if lines else []
        if head[:1] != ["公司代號"]:
            continue
        columns = {field: next((head.index(name) for name in names if name in head), None)
                   for field, names in REPORTS[report].items()}
        for line in lines[1:]:
            cells = [clean(cell) for cell in _CELL.findall(line)]
            if len(cells) >= len(head) and re.fullmatch(r"\d{4}", cells[0]):
                rows[cells[0]] = {field: None if index is None else _amount(cells[index])
                                  for field, index in columns.items()}
    if not rows and "查詢無資料" not in page:
        raise ValueError("彙總表沒有任何公司（可能改版或被擋）")
    return rows


def periods(today: date) -> list[str]:
    """最近 6 個已結束的季度，加上算年度 F-score 要的 3 個年底；新到舊。"""
    quarter = (today.month - 1) // 3
    end = date(today.year, quarter * 3 + 1, 1) - timedelta(days=1)  # 本季第一天的前一天
    recent = [end.isoformat()]
    while len(recent) < QUARTERS:
        recent.append(previous_quarter(recent[-1]))
    annual = today.year - (1 if today.month > 3 else 2)
    return sorted({*recent, *(f"{annual - i}-12-31" for i in range(ANNUALS))}, reverse=True)


def sync(conn: sqlite3.Connection, wanted: list[str]) -> dict:
    counts = dict.fromkeys(("pages", "skipped", "rows"), 0)
    errors: list[str] = []
    streak = 0

    def store(report: str, market: str, period: str, closed: bool):
        def work(started: str) -> int:
            rows = parse(_fetch(report, market, period), report)
            if closed and len(rows) < MIN_COMPANIES:
                raise ValueError(f"申報期已過卻只有 {len(rows)} 家")
            fields = list(REPORTS[report])
            conn.executemany(
                f"INSERT INTO financial_summaries(ticker, period, fetched_at, {', '.join(fields)})"
                f" VALUES (?,?,?{',?' * len(fields)}) ON CONFLICT(ticker, period) DO UPDATE SET"
                f" fetched_at=excluded.fetched_at, {', '.join(f'{f}=excluded.{f}' for f in fields)}",
                [(ticker, period, started, *(row[f] for f in fields)) for ticker, row in rows.items()])
            return len(rows)
        return work

    for period in wanted:
        closes = date.fromisoformat(period) + FILING_WINDOW
        for report in REPORTS:
            for market in ("sii", "otc"):
                endpoint = f"{report}/{market}/{period}"
                if conn.execute("SELECT 1 FROM fetch_log WHERE endpoint=? AND status='ok' AND substr(started_at, 1, 10) >= ?",
                                (endpoint, closes.isoformat())).fetchone():
                    counts["skipped"] += 1
                    continue
                time.sleep(REQUEST_INTERVAL)
                try:
                    counts["rows"] += run_logged(conn, "mops_t163", endpoint,
                                                 store(report, market, period, now().date() >= closes))
                    counts["pages"] += 1
                    streak = 0
                except Exception as error:
                    errors.append(f"{endpoint}: {type(error).__name__}: {error}")
                    streak += 1
                    if streak == MAX_CONSECUTIVE_ERRORS:
                        errors.append(f"連續 {MAX_CONSECUTIVE_ERRORS} 次錯誤，停止抓取")
                        return {"status": "error", **counts, "errors": errors}
    return {"status": "error" if errors else "ok", **counts, "errors": errors}


def main() -> int:
    with closing(connect()) as conn:
        summary = sync(conn, periods(now().date()))
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if summary["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
