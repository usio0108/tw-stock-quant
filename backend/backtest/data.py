"""回測資料載入：從 market.db 結構的資料庫讀還原日 K，只讀不寫、不連外。

資料庫路徑可指定，假資料庫（backend.backtest.fake_data）和真的 market.db 用同一套程式讀。
"""
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import pandas as pd

from backend.data import market_db

WARMUP_BARS = 250  # 期間開始前多讀的 K 棒數；SMA60 要 60 根，MACD、RSI、KD 是遞迴算法，多讀讓數值收斂
COLUMNS = ["open", "high", "low", "close", "volume"]


@dataclass
class MarketData:
    """每檔一個日 K DataFrame（DatetimeIndex 升冪；價格單位元，量單位股），含期間前的暖身資料。"""
    bars: dict[str, pd.DataFrame]
    db_path: str
    start: date
    end: date
    fake: bool
    names: dict[str, str] = field(default_factory=dict)


def default_db() -> Path:
    return Path(market_db.DB_PATH)


class DataUnavailable(ValueError):
    """資料庫缺少回測需要的資料。"""


REQUIRED_TABLES = ("securities", "daily_prices_adjusted")


def _connect(path: Path) -> sqlite3.Connection:
    if not path.exists():
        raise FileNotFoundError(f"找不到資料庫 {path}；假資料可用 python -m backend.backtest.fake_data 產生")
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if missing := [t for t in REQUIRED_TABLES if t not in tables]:
        conn.close()
        raise DataUnavailable(f"資料庫 {path} 缺少 {'、'.join(missing)} 表；還原日 K 要先用"
                              " python -m backend.data.backfill 回補（需要 FUGLE_API_KEY），見 docs/MAINTAINERS.md")
    return conn


def known_tickers(db_path: Path | str | None = None) -> dict[str, str]:
    """資料庫裡的股票 {代號: 名稱}。"""
    with closing(_connect(Path(db_path or default_db()))) as conn:
        return dict(conn.execute("SELECT ticker, name FROM securities").fetchall())


def is_fake(conn: sqlite3.Connection) -> bool:
    return conn.execute("SELECT 1 FROM securities WHERE source='fake' LIMIT 1").fetchone() is not None


def load(tickers: list[str], start: date, end: date, db_path: Path | str | None = None,
         warmup: int = WARMUP_BARS) -> MarketData:
    """讀 start～end 的日 K，另加 start 前最多 warmup 根。期間內沒有任何 K 棒的股票會報錯。"""
    path = Path(db_path or default_db())
    bars: dict[str, pd.DataFrame] = {}
    with closing(_connect(path)) as conn:
        names = dict(conn.execute("SELECT ticker, name FROM securities").fetchall())
        for ticker in tickers:
            query = ("SELECT trade_date, open_cents, high_cents, low_cents, close_cents, volume_shares"
                     " FROM daily_prices_adjusted WHERE ticker=? AND trade_date {} ORDER BY trade_date {} {}")
            before = conn.execute(query.format("< ?", "DESC", "LIMIT ?"), (ticker, start.isoformat(), warmup)).fetchall()
            during = conn.execute(query.format("BETWEEN ? AND ?", "", ""),
                                  (ticker, start.isoformat(), end.isoformat())).fetchall()
            if not during:
                raise ValueError(f"{ticker} 在 {start}～{end} 沒有日 K")
            frame = pd.DataFrame(before[::-1] + during, columns=["trade_date", *COLUMNS])
            frame.index = pd.DatetimeIndex(pd.to_datetime(frame.pop("trade_date")), name="trade_date")
            frame[COLUMNS[:4]] = frame[COLUMNS[:4]] / 100
            bars[ticker] = frame.astype("float64")
        fake = is_fake(conn)
    return MarketData(bars=bars, db_path=str(path), start=start, end=end, fake=fake,
                      names={t: names.get(t, "") for t in tickers})
