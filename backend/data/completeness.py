"""月營收與財報上傳時間的完整性：應有幾家、已有幾家、缺哪些。只讀 data/market.db。

python -m backend.data.completeness    每個已存的月份／季度、每個市場印一行 JSON
應有＝目前仍上市櫃、且期末前已掛牌的公司。已下市櫃的公司不在清單裡，缺了也看不出來。
"""
import json
import sqlite3
import sys
from calendar import monthrange
from contextlib import closing

from backend.data.market_db import connect
from backend.data.universe import COMMON_STOCK


def check(conn: sqlite3.Connection) -> list[dict]:
    listed = conn.execute(f"SELECT ticker, market, COALESCE(isin_listed_on, '') FROM securities"
                          f" WHERE active=1 AND sec_type IN {COMMON_STOCK}").fetchall()
    known = {row[0] for row in conn.execute("SELECT ticker FROM securities")}
    # 每檔的版本數：營收更正、財報重傳或重編都會大於 1
    groups = [("monthly_revenue", month, f"{month}-{monthrange(int(month[:4]), int(month[5:]))[1]}",
               "SELECT ticker, COUNT(*) FROM monthly_revenue WHERE month=? GROUP BY ticker")
              for (month,) in conn.execute("SELECT DISTINCT month FROM monthly_revenue ORDER BY 1")]
    groups += [("report_uploads", period, period,
                "SELECT ticker, COUNT(*) FROM report_uploads WHERE period=? AND kind NOT LIKE '%英文%'"
                " AND (kind LIKE '%合併%' OR kind LIKE '%個別%') GROUP BY ticker")
               for (period,) in conn.execute("SELECT DISTINCT period FROM report_uploads ORDER BY 1")]
    result = []
    for table, period, end, sql in groups:
        versions = dict(conn.execute(sql, (period,)))
        for market in ("TWSE", "TPEx"):
            expected = {ticker for ticker, where, since in listed if where == market and since <= end}
            missing = sorted(expected - versions.keys())
            result.append({"table": table, "period": period, "market": market, "expected": len(expected),
                           "have": len(expected) - len(missing), "missing": missing,
                           "revised": sorted(t for t in expected if versions.get(t, 0) > 1)})
        result.append({"table": table, "period": period, "market": None,  # 多半是後來下市櫃，也可能是清單漏抓
                       "not_in_securities": sorted(versions.keys() - known)})
    return result


def main() -> int:
    with closing(connect()) as conn:
        for row in check(conn):
            print(json.dumps(row, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
