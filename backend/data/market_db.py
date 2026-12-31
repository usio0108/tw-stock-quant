"""永久資料庫 data/market.db（與可重建的快取 data/cache.db 分開，不可隨意清掉）。

約定：NULL＝未知；日期 'YYYY-MM-DD'；時間戳為帶 +08:00 的 ISO 字串。
isin_listed_on 是 ISIN 清單上印的日期，不一定是首次掛牌日（稽核結論）。
沒有下市日欄位：ISIN 清單只列現存證券，active=0 加 last_seen_on 的意思是
「從該日之後不在清單上」。
"""
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

# repo 根目錄下的 data/market.db（測試以 monkeypatch 換掉，見根目錄 conftest.py）
DB_PATH = Path(__file__).resolve().parents[2] / "data" / "market.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS securities (
    ticker          TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    isin            TEXT,
    market          TEXT NOT NULL CHECK(market IN ('TWSE','TPEx')),
    sec_type        TEXT NOT NULL,
    industry        TEXT,
    isin_listed_on  TEXT,
    active          INTEGER NOT NULL CHECK(active IN (0,1)),
    first_seen_on   TEXT NOT NULL,
    last_seen_on    TEXT NOT NULL,
    source          TEXT NOT NULL,
    fetched_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS securities_changes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker      TEXT NOT NULL,
    field       TEXT NOT NULL,
    old_value   TEXT,
    new_value   TEXT,
    detected_on TEXT NOT NULL,
    source      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS fetch_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    source      TEXT NOT NULL,
    endpoint    TEXT NOT NULL,
    started_at  TEXT NOT NULL,
    finished_at TEXT,
    status      TEXT CHECK(status IN ('ok','empty','error')),
    row_count   INTEGER,
    error       TEXT
);
CREATE INDEX IF NOT EXISTS fetch_log_endpoint ON fetch_log(endpoint);

-- 官方原始（未還原權息）日行情；價格單位 0.01 元整數，NULL＝當日無成交價
CREATE TABLE IF NOT EXISTS daily_prices_raw (
    ticker        TEXT NOT NULL,
    trade_date    TEXT NOT NULL,
    open_cents    INTEGER,
    high_cents    INTEGER,
    low_cents     INTEGER,
    close_cents   INTEGER,
    volume_shares INTEGER NOT NULL,
    turnover_twd  INTEGER NOT NULL,
    trades        INTEGER NOT NULL,
    source        TEXT NOT NULL,
    fetched_at    TEXT NOT NULL,
    PRIMARY KEY(ticker, trade_date)
);
CREATE INDEX IF NOT EXISTS daily_prices_raw_date ON daily_prices_raw(trade_date);

-- 交易所每日公布的估值；NULL＝不計算（例如虧損沒有本益比）
CREATE TABLE IF NOT EXISTS daily_valuation (
    ticker         TEXT NOT NULL,
    trade_date     TEXT NOT NULL,
    pe             REAL,
    pb             REAL,
    dividend_yield REAL,             -- %
    PRIMARY KEY(ticker, trade_date)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS daily_valuation_date ON daily_valuation(trade_date);

-- 上市櫃重大訊息；detail 只有交易所每日批次有，回補的只有標題，NULL＝沒有抓到內文
CREATE TABLE IF NOT EXISTS announcements (
    ticker      TEXT NOT NULL,
    spoken_at   TEXT NOT NULL,
    title       TEXT NOT NULL,
    detail      TEXT,
    clause      TEXT,
    occurred_on TEXT,
    source      TEXT NOT NULL,
    fetched_at  TEXT NOT NULL,
    PRIMARY KEY(ticker, spoken_at, title)
);
CREATE INDEX IF NOT EXISTS announcements_spoken_at ON announcements(spoken_at);

-- 月營收；更正另存一列。absent_at＝前一次檢查時還沒有這個數字，NULL＝第一次抓就有，公布日未知
-- prior_year_revenue＝同一張官方表列的去年當月營收（現行口徑，可能已重編）
CREATE TABLE IF NOT EXISTS monthly_revenue (
    ticker        TEXT NOT NULL,
    month         TEXT NOT NULL,
    revenue       INTEGER NOT NULL,
    absent_at     TEXT,
    first_seen_at TEXT NOT NULL,
    prior_year_revenue INTEGER,
    PRIMARY KEY(ticker, month, first_seen_at)
);

-- FinMind 的月營收歷史，供訊號驗證；沒有公布時間，官方數字在 monthly_revenue
CREATE TABLE IF NOT EXISTS revenue_history (
    ticker     TEXT NOT NULL,
    month      TEXT NOT NULL,
    revenue    INTEGER NOT NULL,
    fetched_at TEXT NOT NULL,
    PRIMARY KEY(ticker, month)
) WITHOUT ROWID;

-- 財報電子檔上傳時間；同檔名重傳會多一列（官方頁面只留最新時間）
CREATE TABLE IF NOT EXISTS report_uploads (
    ticker      TEXT NOT NULL,
    period      TEXT NOT NULL,
    kind        TEXT NOT NULL,
    filename    TEXT NOT NULL,
    note        TEXT,
    uploaded_at TEXT NOT NULL,
    fetched_at  TEXT NOT NULL,
    PRIMARY KEY(ticker, filename, uploaded_at)
);

-- 最近一次全市場技術掃描（只留一次，每次整表替換）；rules 是各規則得分與讀值的 JSON
CREATE TABLE IF NOT EXISTS technical_scan (
    ticker        TEXT PRIMARY KEY,
    as_of         TEXT NOT NULL,
    status        TEXT NOT NULL,
    passed        INTEGER,
    score         INTEGER,
    close_cents   INTEGER,
    volume_shares INTEGER,
    rules         TEXT NOT NULL,
    reason        TEXT,
    scanned_at    TEXT NOT NULL
);

-- 每日推薦，一天一列並保留歷史；buys、sells 是 JSON 陣列，空陣列＝那天沒有推薦
CREATE TABLE IF NOT EXISTS recommendations (
    as_of       TEXT PRIMARY KEY,
    buys        TEXT NOT NULL,
    sells       TEXT NOT NULL,
    computed_at TEXT NOT NULL
);

-- 每季財報彙總（觀測站）；_ytd 是年初起累計，其餘是期末餘額。單位元，NULL＝表上沒有
CREATE TABLE IF NOT EXISTS financial_summaries (
    ticker                  TEXT NOT NULL,
    period                  TEXT NOT NULL,
    revenue_ytd             INTEGER,
    gross_profit_ytd        INTEGER,
    net_income_ytd          INTEGER,
    parent_net_income_ytd   INTEGER,
    assets                  INTEGER,
    current_assets          INTEGER,
    current_liabilities     INTEGER,
    equity                  INTEGER,
    operating_cash_flow_ytd INTEGER,
    fetched_at              TEXT NOT NULL,
    PRIMARY KEY(ticker, period)
);

-- 年報解析出的長債與是否發行普通股（JSON，兩個年度）；判斷不了的項目不在裡面
CREATE TABLE IF NOT EXISTS filing_facts (
    ticker     TEXT NOT NULL,
    year       INTEGER NOT NULL,
    facts      TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    PRIMARY KEY(ticker, year)
);

-- 最近一次全市場基本面掃描（只留一次，每次整表替換）
CREATE TABLE IF NOT EXISTS fundamental_scan (
    ticker     TEXT PRIMARY KEY,
    status     TEXT NOT NULL,
    period     TEXT,
    rules      TEXT NOT NULL,
    scanned_at TEXT NOT NULL
);

-- 每日籌碼；_net 是買賣超股數，外資不含外資自營商；餘額單位是張。
-- 法人欄 NULL＝當天沒有法人買賣或還沒抓；融資欄 NULL＝不能信用交易或還沒抓
CREATE TABLE IF NOT EXISTS chip_daily (
    ticker         TEXT NOT NULL,
    trade_date     TEXT NOT NULL,
    foreign_net    INTEGER,
    trust_net      INTEGER,
    dealer_net     INTEGER,
    margin_balance INTEGER,
    short_balance  INTEGER,
    fetched_at     TEXT NOT NULL,
    PRIMARY KEY(ticker, trade_date)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS chip_daily_date ON chip_daily(trade_date);

-- 最近一次抓到的已發行普通股數（股），只留最新
CREATE TABLE IF NOT EXISTS issued_shares (
    ticker     TEXT PRIMARY KEY,
    shares     INTEGER NOT NULL,
    fetched_at TEXT NOT NULL
);

-- 每週千張大戶占集保庫存比例（%）；官方只給最新一週，歷史補不回來
CREATE TABLE IF NOT EXISTS big_holders (
    ticker     TEXT NOT NULL,
    as_of      TEXT NOT NULL,
    ratio      REAL NOT NULL,
    fetched_at TEXT NOT NULL,
    PRIMARY KEY(ticker, as_of)
) WITHOUT ROWID;

-- 每日市場環境，每次整表重算；_20d 是 20 個交易日的合計或變化，above_ma60 是站上季線的股票比例
CREATE TABLE IF NOT EXISTS market_context (
    trade_date  TEXT PRIMARY KEY,
    taiex       REAL NOT NULL,
    ma60        REAL NOT NULL,
    foreign_20d REAL,
    usdtwd_20d  REAL,
    us10y_20d   REAL,
    above_ma60  REAL,
    raw_state   TEXT,
    state       TEXT,
    computed_at TEXT NOT NULL
);

-- Fugle 還原日行情；同一 ticker 永遠只有單一還原基準（除權息時整檔替換）
CREATE TABLE IF NOT EXISTS daily_prices_adjusted (
    ticker        TEXT NOT NULL,
    trade_date    TEXT NOT NULL,
    open_cents    INTEGER NOT NULL,
    high_cents    INTEGER NOT NULL,
    low_cents     INTEGER NOT NULL,
    close_cents   INTEGER NOT NULL,
    volume_shares INTEGER NOT NULL,
    PRIMARY KEY(ticker, trade_date)
) WITHOUT ROWID;

-- covered_from＝已向來源要過的最早日期；fetched_at＝上次成功核對尾端的時間
CREATE TABLE IF NOT EXISTS adjusted_history (
    ticker       TEXT PRIMARY KEY,
    covered_from TEXT NOT NULL,
    fetched_at   TEXT NOT NULL
);
"""


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.executescript(_SCHEMA)
    if not _has_prior_year(conn):  # 2026-12-29 之前建立的資料庫
        conn.execute("BEGIN IMMEDIATE")  # 多個容器同時啟動時只有一個會加欄
        if not _has_prior_year(conn):
            conn.execute("ALTER TABLE monthly_revenue ADD COLUMN prior_year_revenue INTEGER")
        conn.commit()
    return conn


def _has_prior_year(conn: sqlite3.Connection) -> bool:
    return any(row[1] == "prior_year_revenue" for row in conn.execute("PRAGMA table_info(monthly_revenue)"))


def is_final(conn: sqlite3.Connection, url: str, day: date) -> bool:
    """這一天的頁面在隔天以後成功抓過才算定案；當天抓的可能還沒公布完。空頁只有休市日才算。"""
    statuses = {row[0] for row in conn.execute(
        "SELECT DISTINCT status FROM fetch_log WHERE endpoint=? AND substr(started_at, 1, 10) > ?", (url, day.isoformat()))}
    return "ok" in statuses or ("empty" in statuses and not is_trading_day(conn, day))


def is_trading_day(conn: sqlite3.Connection, day: date) -> bool:
    """任一市場有官方行情就是交易日。"""
    return conn.execute("SELECT 1 FROM daily_prices_raw WHERE trade_date=? LIMIT 1", (day.isoformat(),)).fetchone() is not None


def now() -> datetime:
    """台北時間（+08:00），秒為單位。"""
    return datetime.now(timezone(timedelta(hours=8))).replace(microsecond=0)


def log_fetch(conn: sqlite3.Connection, source: str, endpoint: str, started: str, finished: str,
              status: str, rows: int | None, error: str | None) -> None:
    """寫一筆 fetch_log；commit 由呼叫端決定。"""
    conn.execute("INSERT INTO fetch_log(source, endpoint, started_at, finished_at, status, row_count, error)"
                 " VALUES (?,?,?,?,?,?,?)", (source, endpoint, started, finished, status, rows, error))
