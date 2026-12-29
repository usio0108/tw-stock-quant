"""Fugle 分鐘 K：昨天以前用歷史行情 API，今天用日內行情 API。未還原，不落地。"""
import calendar
import logging
from datetime import date, datetime, timedelta

from backend.data import market_db
from backend.data_service.cache import ttl_cache
from backend.data_service.sources import adjusted

logger = logging.getLogger("data_service.candles")  # handler 由 stock.py 接上

TIMEFRAMES = {"1m": 1, "5m": 5, "15m": 15, "30m": 30, "60m": 60}


def _parse(payload: dict | None, ticker: str) -> list[dict]:
    if payload is None:
        return []
    try:
        if payload["symbol"] != ticker:
            raise ValueError("代碼不符")
        return [
            {
                # 假 UTC：台北壁鐘時間當 UTC 算 epoch，圖表以 UTC 顯示就是台北時間
                "time": calendar.timegm(datetime.fromisoformat(item["date"]).timetuple()),
                **{key: float(item[key]) for key in adjusted.PRICES},
                "volume": int(item["volume"]) * 1000,  # 來源單位是張；假設一張 1000 股
            }
            for item in payload.get("data", [])
        ]
    except (KeyError, TypeError, ValueError) as error:
        raise adjusted.SourceError(f"Fugle 分鐘 K 回應格式異常：{ticker}") from error


@ttl_cache(seconds=1800)
def _history(ticker: str, timeframe: int, start: date, end: date) -> list[dict]:
    return _parse(adjusted._get(f"historical/candles/{ticker}?from={start}&to={end}&timeframe={timeframe}"
                                "&sort=asc&fields=open,high,low,close,volume"), ticker)


def load(ticker: str, interval: str, start: date | None, days: int | None,
         warmup: int | None = None) -> tuple[list[dict], str, int | None]:
    """回 (rows, source_status, 顯示起點)。給 days 就取最近幾個交易日，否則從 start 起。

    warmup 不是 None 時，保留顯示起點之前的 K 棒，並往前多抓這麼多日曆天。
    """
    today = market_db.now().date()
    if days is not None:
        start = today - timedelta(days=days * 2 + 20)  # 連假最長約 12 天，多抓再裁
    # shortcut: 單次查詢須未滿一年，更長的區間只回最近一年；畫面最長用到 3 個月
    start = max(start or date.min, today - adjusted.MAX_SPAN)
    early = max(start - timedelta(days=warmup or 0), today - adjusted.MAX_SPAN)
    rows = _history(ticker, TIMEFRAMES[interval], early, today - timedelta(days=1))
    status = "fresh"
    try:
        live = _parse(adjusted._get(f"intraday/candles/{ticker}?timeframe={TIMEFRAMES[interval]}&sort=asc"), ticker)
        # 假日時日內 API 可能仍回上一個交易日，歷史已有的不重複接
        rows = rows + [r for r in live if not rows or r["time"] > rows[-1]["time"]]
    except adjusted.SourceError as error:
        logger.warning("%s: 取不到今日分鐘 K：%s", ticker, error)
        status = "cache_only"
    first_day = calendar.timegm(start.timetuple()) // 86400
    if days is not None and rows:
        first_day = sorted({r["time"] // 86400 for r in rows})[-days:][0]
    shown = [r for r in rows if r["time"] // 86400 >= first_day]
    if not shown:
        return [], status, None
    return (shown if warmup is None else rows), status, shown[0]["time"]
