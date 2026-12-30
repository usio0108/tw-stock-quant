"""上市櫃公司每季財報彙總 → data/market.db 的 financial_summaries。

python -m backend.data.financials_sync
來源是證交所與櫃買中心 OpenAPI，只有最新一季的損益表與資產負債表，每天重抓以收進遲交與更正。
沒有現金流量表，年度現金流由基本面掃描向 FinMind 補。
損益是年初起累計，單季要相減；金額單位元，NULL＝表上沒有這一欄或沒有數字。
印一行 JSON 摘要，任何一份失敗 exit 1。
"""
import json
import sqlite3
import sys
import time
from contextlib import closing

from backend.data.announcements_sync import run_logged
from backend.data.market_db import connect
from backend.data_service.sources.official_statements import statement_table, statement_urls

REQUEST_INTERVAL = 1  # 秒
MAX_CONSECUTIVE_ERRORS = 3
FIELDS = {
    "income_statement": {"revenue_ytd": "Revenue", "gross_profit_ytd": "GrossProfit", "net_income_ytd": "IncomeAfterTaxes",
                         "parent_net_income_ytd": "EquityAttributableToOwnersOfParent"},
    "balance_sheet": {"assets": "TotalAssets", "current_assets": "CurrentAssets",
                      "current_liabilities": "CurrentLiabilities", "equity": "Equity"},
}


def sync(conn: sqlite3.Connection) -> dict:
    counts = dict.fromkeys(("pages", "rows"), 0)
    errors: list[str] = []
    streak = 0

    def store(dataset: str, url: str):
        def work(started: str) -> int:
            table = statement_table(dataset, url)
            if not table and url.endswith("_ci"):  # 冷門業別可能真的沒有公司，一般業不會
                raise ValueError("一般業財報沒有任何公司")
            fields = FIELDS[dataset]
            conn.executemany(
                f"INSERT INTO financial_summaries(ticker, period, fetched_at, {', '.join(fields)})"
                f" VALUES (?,?,?{',?' * len(fields)}) ON CONFLICT(ticker, period) DO UPDATE SET"
                f" fetched_at=excluded.fetched_at, {', '.join(f'{f}=excluded.{f}' for f in fields)}",
                [(ticker, row["period"], started, *(row["amounts"][name] for name in fields.values()))
                 for ticker, row in table.items()])
            return len(table)
        return work

    for dataset in FIELDS:
        for url in statement_urls(dataset):
            time.sleep(REQUEST_INTERVAL)
            try:
                counts["rows"] += run_logged(conn, "financials", url, store(dataset, url))
                counts["pages"] += 1
                streak = 0
            except Exception as error:
                errors.append(f"{url}: {type(error).__name__}: {error}")
                streak += 1
                if streak == MAX_CONSECUTIVE_ERRORS:
                    errors.append(f"連續 {MAX_CONSECUTIVE_ERRORS} 次錯誤，停止抓取")
                    return {"status": "error", **counts, "errors": errors}
    return {"status": "error" if errors else "ok", **counts, "errors": errors}


def main() -> int:
    with closing(connect()) as conn:
        summary = sync(conn)
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if summary["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
