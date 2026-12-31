"""管理頁資料：每個同步任務的狀態、資料日期與最近的抓取紀錄。只讀 market.db。"""
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta

from backend.data import market_db
from backend.data.universe import stock_universe
from backend.screening import fundamental_history

LOG_LIMIT = 100
HISTORY_DAYS = 30
# 歷史回補，一次兩千筆；有自己的進度卡，預設不列入紀錄
BACKFILLS = {"finmind": "月營收歷史回補", fundamental_history.SOURCE: "財報歷史回補", fundamental_history.FULL_SOURCE: "完整財報歷史"}
_NOT_BACKFILL = f"source NOT IN ({','.join('?' * len(BACKFILLS))})"
STALE_AFTER = timedelta(hours=30)  # 每天同步一次，留幾小時緩衝

# 任務: (名稱, fetch_log 的來源, 資料日期的 SQL)
FETCHES = {
    "securities": ("股票清單", ("twse_isin",), "SELECT MAX(last_seen_on) FROM securities"),
    "prices": ("官方日行情", ("twse_mi_index", "tpex_daily_quotes"), "SELECT MAX(trade_date) FROM daily_prices_raw"),
    "announcements": ("重大訊息", ("exchange_daily",), "SELECT substr(MAX(spoken_at), 1, 10) FROM announcements"),
    "revenue": ("月營收", ("monthly_revenue",), "SELECT MAX(month) FROM monthly_revenue"),
    "chip": ("法人與融資融券", ("twse_t86", "tpex_insti", "twse_margin", "tpex_margin"), "SELECT MAX(trade_date) FROM chip_daily"),
    "valuation": ("本益比與淨值比", ("twse_valuation", "tpex_valuation"), "SELECT MAX(trade_date) FROM daily_valuation"),
    "holders": ("千張大戶與股數", ("tdcc_holders", "issued_shares"), "SELECT MAX(as_of) FROM big_holders"),
    "financials": ("每季財報", ("financials",), "SELECT MAX(period) FROM financial_summaries"),
}
# 任務: (名稱, 完成時間的 SQL, 資料日期的 SQL)；這些不寫 fetch_log，用結果的時間判斷
COMPUTED = {
    "fundamental_scan": ("基本面掃描", "SELECT MAX(scanned_at) FROM fundamental_scan", "SELECT MAX(period) FROM fundamental_scan"),
    "adjusted": ("還原日 K", "SELECT MAX(fetched_at) FROM adjusted_history", "SELECT MAX(trade_date) FROM daily_prices_adjusted WHERE ticker='2330'"),
    "technical_scan": ("技術面掃描", "SELECT MAX(scanned_at) FROM technical_scan", "SELECT MAX(as_of) FROM technical_scan"),
    "recommendations": ("每日推薦", "SELECT MAX(computed_at) FROM recommendations", "SELECT MAX(as_of) FROM recommendations"),
    "market_context": ("市場環境", "SELECT MAX(computed_at) FROM market_context", "SELECT MAX(trade_date) FROM market_context"),
}


def _state(finished: str | None, failing: int, pages: int) -> str:
    if failing:
        return "error" if failing == pages else "partial"
    if finished is None:
        return "never"
    return "stale" if market_db.now() - datetime.fromisoformat(finished) > STALE_AFTER else "ok"


def _fetch_task(conn: sqlite3.Connection, sources: tuple[str, ...]) -> tuple[str | None, int, int]:
    """（最近一次成功, 最近仍在失敗的頁數, 最近抓的頁數）；同一頁後來抓成功就不算失敗。"""
    marks = ",".join("?" * len(sources))
    finished = conn.execute(f"SELECT MAX(finished_at) FROM fetch_log WHERE source IN ({marks}) AND status IN ('ok','empty')",
                            sources).fetchone()[0]
    recent = (market_db.now() - STALE_AFTER).isoformat()
    failing, pages = conn.execute(f"SELECT COALESCE(SUM(status='error'), 0), COUNT(*) FROM (SELECT status, MAX(id) FROM fetch_log WHERE source IN ({marks})"
                           " AND started_at >= ? GROUP BY endpoint)", (*sources, recent)).fetchone()
    return finished, failing, pages


def _history(conn: sqlite3.Connection) -> dict[str, dict[str, dict]]:
    """來源 → 日期 → 頁數與失敗頁數；同一頁同一天重試成功就不算失敗。"""
    since = (market_db.now().date() - timedelta(days=HISTORY_DAYS - 1)).isoformat()
    days: dict[str, dict[str, dict]] = {}
    for source, day, result, _ in conn.execute(
            f"SELECT source, substr(started_at, 1, 10) AS day, status, MAX(id) FROM fetch_log WHERE started_at >= ? AND {_NOT_BACKFILL}"
            " GROUP BY source, day, endpoint", (since, *BACKFILLS)):
        count = days.setdefault(source, {}).setdefault(day, {"pages": 0, "failed": 0})
        count["pages"] += 1
        count["failed"] += result == "error"
    return days


def _days(history: dict, sources: tuple[str, ...]) -> list[dict]:
    today = market_db.now().date()
    result = []
    for back in range(HISTORY_DAYS - 1, -1, -1):
        day = (today - timedelta(days=back)).isoformat()
        counts = [history.get(source, {}).get(day, {"pages": 0, "failed": 0}) for source in sources]
        result.append({"date": day, "pages": sum(c["pages"] for c in counts), "failed": sum(c["failed"] for c in counts)})
    return result


def _backfill(conn: sqlite3.Connection) -> list[dict]:
    """歷史回補進度；per_hour 是最近一小時補了幾檔（天），沒在跑是 0。"""
    now = market_db.now()
    total = len(stock_universe())
    done = {"finmind": conn.execute("SELECT COUNT(DISTINCT ticker) FROM revenue_history").fetchone()[0],
            fundamental_history.SOURCE: total - len(fundamental_history.pending(conn)["statements"]),
            fundamental_history.FULL_SOURCE: len(fundamental_history.full_done(conn))}
    days, valued = (conn.execute(f"SELECT COUNT(DISTINCT trade_date) FROM {table}").fetchone()[0] for table in ("daily_prices_raw", "daily_valuation"))
    items = [(source, label, done[source], total, "檔") for source, label in BACKFILLS.items()]
    result = []
    for source, label, finished, whole, unit in [*items, ("twse_valuation", "本益比與淨值比歷史", valued, days, "天")]:
        first, count = conn.execute("SELECT MIN(started_at), COUNT(*) FROM fetch_log WHERE source=? AND status<>'error' AND started_at >= ?",
                                    (source, (now - timedelta(hours=1)).isoformat())).fetchone()
        seconds = (now - datetime.fromisoformat(first)).total_seconds() if first else 0
        result.append({"label": label, "done": finished, "total": whole, "unit": unit,
                       "per_hour": round(count / seconds * 3600) if count >= 5 and seconds > 0 else 0})
    return result


def status(task: str | None = None, errors_only: bool = False) -> dict:
    if not market_db.DB_PATH.exists():
        return {"tasks": [], "logs": [], "backfill": [], "database_bytes": 0}
    with closing(market_db.connect()) as conn:
        tasks = []
        history = _history(conn)
        for name, (label, sources, dated) in FETCHES.items():
            finished, failing, pages = _fetch_task(conn, sources)
            tasks.append({"id": name, "label": label, "state": _state(finished, failing, pages), "finished_at": finished,
                          "failing": failing, "data_date": conn.execute(dated).fetchone()[0], "days": _days(history, sources)})
        for name, (label, done, dated) in COMPUTED.items():
            finished = conn.execute(done).fetchone()[0]
            tasks.append({"id": name, "label": label, "state": _state(finished, 0, 0), "finished_at": finished,
                          "failing": 0, "data_date": conn.execute(dated).fetchone()[0], "days": []})
        where, values = [], []
        if task in FETCHES:
            sources = FETCHES[task][1]
            where.append(f"source IN ({','.join('?' * len(sources))})")
            values += sources
        elif task == "backfill":
            where.append(f"NOT {_NOT_BACKFILL}")
            values += BACKFILLS
        else:
            where.append(_NOT_BACKFILL)
            values += BACKFILLS
        if errors_only:
            where.append("status='error'")
        logs = conn.execute("SELECT id, source, endpoint, started_at, finished_at, status, row_count, error FROM fetch_log"
                            + f" WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT ?",
                            (*values, LOG_LIMIT)).fetchall()
        backfill = _backfill(conn)
    labels = {source: label for label, sources, _ in FETCHES.values() for source in sources} | BACKFILLS
    fields = ("id", "source", "endpoint", "started_at", "finished_at", "status", "row_count", "error")
    return {"tasks": tasks,
            "logs": [{**dict(zip(fields, row, strict=True)), "label": labels.get(row[1], row[1])} for row in logs],
            "backfill": backfill,
            "database_bytes": market_db.DB_PATH.stat().st_size}
