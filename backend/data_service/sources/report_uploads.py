"""財報電子檔的上傳時間（證交所電子資料查詢）→ data/market.db 的 report_uploads。

同檔名重傳後頁面只留新時間，所以每次看到的版本都另存一列；上傳時間不等於首次公開時間。
"""
import logging
import re
import urllib.request
from contextlib import closing
from datetime import datetime

from backend.data import market_db
from backend.data.announcements_sync import clean
from backend.data_service.cache import ttl_cache

logger = logging.getLogger("data_service.candles")  # handler 由 stock.py 接上

# check2858=Y：金控會先列出子公司選單，帶這個參數才直接回本身的清單
URL = "https://doc.twse.com.tw/server-java/t57sb01?step=1&colorchg=1&check2858=Y&co_id={}&year={}&seamon=&mtype=A"
_ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S | re.I)
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S | re.I)
_FILENAME = re.compile(r"(\d{4})0([1-4])_(\w+?)_\w+\.pdf")
_QUARTER_END = {"1": "03-31", "2": "06-30", "3": "09-30", "4": "12-31"}


class QuotaExceeded(ValueError):
    """證交所限制短時間內的查詢次數，等一下就會恢復。"""


def _fetch(ticker: str, year: int) -> str:
    request = urllib.request.Request(URL.format(ticker, year - 1911), headers={"User-Agent": "tw-stock-quant data-service"})
    with urllib.request.urlopen(request, timeout=10) as resp:
        return resp.read().decode("cp950", "replace")


def parse(page: str, ticker: str) -> list[tuple[str, str, str, str | None, str]]:
    """(period, kind, filename, note, uploaded_at)"""
    rows = []
    for match in _ROW.finditer(page):
        cells = [clean(cell) for cell in _CELL.findall(match[1])]
        name = _FILENAME.fullmatch(cells[7]) if len(cells) >= 10 else None
        if name is None:
            continue
        if name[3] != ticker:
            raise ValueError(f"回傳了 {name[3]} 的文件")
        day, clock = cells[9].split()
        year, month, date = day.split("/")
        uploaded_at = datetime.fromisoformat(f"{int(year) + 1911}-{month}-{date}T{clock}+08:00").isoformat()
        rows.append((f"{name[1]}-{_QUARTER_END[name[2]]}", cells[5], cells[7], cells[6] or None, uploaded_at))
    if "查詢過量" in page:
        raise QuotaExceeded("證交所回應查詢過量")
    if not rows and "查無" not in page:
        raise ValueError("文件清單沒有任何財報（可能改版）")
    return rows


@ttl_cache(seconds=21600)
def refresh(ticker: str, year: int) -> None:
    rows = parse(_fetch(ticker, year), ticker)
    if rows:
        fetched_at = market_db.now().isoformat()
        with closing(market_db.connect()) as conn, conn:
            conn.executemany("INSERT OR IGNORE INTO report_uploads(ticker, period, kind, filename, note, uploaded_at, fetched_at)"
                             " VALUES (?,?,?,?,?,?,?)", [(ticker, *row, fetched_at) for row in rows])


def upload_dates(ticker: str, periods: list[str]) -> dict[str, dict]:
    """期別 → 中文財報最早的上傳時間，與重編版的最後上傳時間；有合併財報就用合併，沒有才用個別。"""
    for year in sorted({int(period[:4]) for period in periods}):
        try:
            refresh(ticker, year)
        except Exception as error:  # 上傳時間是附註，取不到不影響財報本身
            logger.warning("%s: %s 年財報上傳時間取得失敗：%s", ticker, year, error)
    if not market_db.DB_PATH.exists():
        return {}
    with closing(market_db.connect()) as conn:
        rows = conn.execute("SELECT period, kind, uploaded_at FROM report_uploads WHERE ticker=? AND kind NOT LIKE '%英文%'"
                            " ORDER BY uploaded_at", (ticker,)).fetchall()
    result = {}
    for period in periods:
        filings = [(kind, at) for p, kind, at in rows if p == period]
        chosen = ([f for f in filings if "合併" in f[0]] or [f for f in filings if "個別" in f[0]])
        original = [at for kind, at in chosen if "重編" not in kind]
        restated = [at for kind, at in chosen if "重編" in kind]
        if chosen:
            result[period] = {"uploaded_at": original[0] if original else None,
                              "restated_at": restated[-1] if restated else None}
    return result
