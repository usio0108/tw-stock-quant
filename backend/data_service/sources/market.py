"""大盤（Fugle）＋國際指數（yfinance）。"""
import logging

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
    """
    h = yf.Ticker(symbol).history(period="5d").dropna(subset=["Close"])
    if len(h) < 2:
        return None
    last = float(h["Close"].iloc[-1])
    prev = float(h["Close"].iloc[-2])
    return {
        "value": round(last, 2),
        "change": round(last - prev, 2),
        "change_pct": round((last - prev) / prev * 100, 2),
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
            {"name": name, **{k: v for k, v in q.items() if k != "change"}}
            for name, symbol in GLOBAL_INDICES
            if (q := _attempt(_quote, symbol)) is not None
        ],
    }
