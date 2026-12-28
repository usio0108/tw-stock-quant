"""當日分時走勢（每分鐘價格＋累計均價＋成交量），個股與大盤共用。來源是 Fugle 日內行情。"""
import calendar
from datetime import datetime

from backend.data_service.cache import ttl_cache
from backend.data_service.sources import adjusted


@ttl_cache(seconds=30)
def fetch_intraday(symbol: str) -> dict:
    """symbol：個股裸代碼，或指數代碼如 "IX0001"（加權指數）。"""
    payload = adjusted._get(f"intraday/candles/{symbol}?timeframe=1&sort=asc")
    if payload is None or not payload.get("data"):
        return {"error": f"No intraday data for {symbol}"}
    info = adjusted.ticker_info(symbol)
    try:
        is_index = payload["type"] == "INDEX"
        points = [
            {
                # 假 UTC：把台北壁鐘時間當 UTC 算 epoch，lightweight-charts 以 UTC 顯示就是台北時間。
                # 前端格式化這個值必須用 timeZone "UTC"（formatWallClockEpoch），不能用本地時區。
                "time": calendar.timegm(datetime.fromisoformat(item["date"]).timetuple()),
                "price": float(item["close"]),
                "avg_price": None if is_index else float(item["average"]),
                # 個股來源單位是張，換成股；指數是成交金額（元），原樣回傳
                "volume": int(item["volume"]) * (1 if is_index else 1000),
            }
            for item in payload["data"]
        ]
        # 平盤用當日參考價：除權息日它不等於前一日收盤。指數沒有參考價，用前收。
        # 日期對不上就留空，不拿別天的基準冒充。
        reference = None
        if info is not None and info["date"] == payload["date"]:
            reference = float(info["previousClose"] if is_index else info["referencePrice"])
    except (KeyError, TypeError, ValueError) as error:
        raise adjusted.SourceError(f"Fugle 分時回應格式異常：{symbol}") from error
    return {"prev_close": reference, "points": points}
