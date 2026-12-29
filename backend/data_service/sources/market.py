"""大盤（Fugle）＋國際指數（yfinance）。"""
import logging
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import yfinance as yf

from backend.data_service.cache import ttl_cache
from backend.data_service.sources import adjusted

logger = logging.getLogger("data_service.candles")  # handler 由 stock.py 接上

GLOBAL_INDICES = [
    ("道瓊工業", "^DJI"),
    ("那斯達克", "^IXIC"),
    ("日經225", "^N225"),
    ("上證指數", "000001.SS"),
]


def _quote(symbol: str) -> dict | None:
    """抓不到就回 None，不要回 0——這個系統的產出會影響投資決策，捏造一個看起來
    合法的 0 比空白危險得多（呼叫端要負責把 None 顯示成「—」之類的缺值樣式）。

    不用日 K 相減：Yahoo 日 K 會漏日或給空值，漲跌幅會跨兩天，或停在舊收盤而不自知。
    """
    ticker = yf.Ticker(symbol)
    ticker.history(period="5d")
    meta = ticker.history_metadata
    last, prev, quoted = (meta.get(k) for k in ("regularMarketPrice", "previousClose", "regularMarketTime"))
    if not last or not prev or not quoted:
        return None
    session = meta["currentTradingPeriod"]["regular"]
    return {
        "value": round(last, 2),
        "change_pct": round((last - prev) / prev * 100, 2),
        # 保留當地時區：日期部分就是該市場的交易日
        "quoted_at": datetime.fromtimestamp(quoted, ZoneInfo(meta["exchangeTimezoneName"])).isoformat(),
        "is_open": session["start"] <= quoted and time.time() < session["end"],
    }


def _taiwan_quote(symbol: str) -> dict | None:
    """Fugle 指數報價；開盤前還沒有點位時回 None。"""
    payload = adjusted._get(f"intraday/quote/{symbol}")
    if payload is None or "closePrice" not in payload:
        return None
    last, prev = float(payload["closePrice"]), float(payload["previousClose"])
    return {
        "value": round(last, 2),
        "change": round(last - prev, 2),
        "change_pct": round((last - prev) / prev * 100, 2),
        "quoted_at": adjusted.quoted_at(payload),
    }


def _attempt(source, symbol: str) -> dict | None:
    """單一指數失敗只留空自己，不拖垮其他指數。"""
    try:
        return source(symbol)
    except Exception as error:
        logger.warning("指數 %s 取得失敗：%s", symbol, error)
        return None


@ttl_cache(seconds=30)
def fetch_market_indices() -> dict:
    return {
        "taiex": _attempt(_taiwan_quote, "IX0001"),
        "otc": _attempt(_taiwan_quote, "IX0043"),
        "global": [
            {"name": name, **(_attempt(_quote, symbol)
                              or {"value": None, "change_pct": None, "quoted_at": None, "is_open": False})}
            for name, symbol in GLOBAL_INDICES
        ],
    }
