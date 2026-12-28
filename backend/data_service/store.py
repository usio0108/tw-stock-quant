"""data/cache.db 的路徑與連線（目前只有 sources/official.py 的官方申報在用）。

K 線已改存 data/market.db（sources/adjusted.py）；舊版留在 cache.db 的 K 線表不主動刪除。
"""
import sqlite3
from pathlib import Path

# repo 根目錄下的 data/cache.db（gitignored；WAL 會另產生 -wal/-shm）
DB_PATH = Path(__file__).resolve().parents[2] / "data" / "cache.db"


def _conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")  # 多執行緒寫入時避免 database is locked
    return conn
