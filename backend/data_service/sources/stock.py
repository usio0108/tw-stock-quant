"""個股 raw 資料：K 線/成交量/基本面/五檔。只做「抓取」，不算 SMA/RSI/MACD 等指標
（那些是後端該做的計算，見 ARCHITECTURE.md「一、三層架構：中台 / 前端 / 後端」）。
搬自舊 backend/api/{get_stock_data,get_stock_profile,get_orderbook}.py。
"""
import calendar
import logging
import math
from datetime import date
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal

import pandas as pd
import twstock
import yfinance as yf

from backend.data import market_db
from backend.data.universe import security, stock_universe, yahoo_symbol
from backend.data_service.cache import ttl_cache
from backend.data_service.sources import adjusted

logger = logging.getLogger("data_service.candles")
if not logger.handlers:  # uvicorn 不會幫 app logger 接 handler，自己接一個
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("%(levelname)s [%(name)s] %(message)s"))
    logger.addHandler(_h)
    logger.setLevel(logging.INFO)
    logger.propagate = False

INTRADAY_INTERVALS = {"1m", "2m", "5m", "15m", "30m", "60m", "90m", "1h"}

# 日/週/月 K 走 Fugle 還原日 K（sources/adjusted.py）；分鐘 K 屬即時，維持 yfinance＋純記憶體
DAILY_INTERVALS = {"1d", "1wk", "1mo"}

_PERIOD_MONTHS = {"1mo": 1, "3mo": 3, "6mo": 6, "1y": 12, "2y": 24, "5y": 60, "10y": 120}
# 台股慣例：紅漲綠跌（跟美股的 green-up / red-down 相反）
STOCK_UP = "#EF5350"  # 漲：紅
STOCK_DOWN = "#26A69A"  # 跌：綠


def _fmt_time(ts, is_intraday: bool):
    """Intraday → unix timestamp（假 UTC，見 get_stock_data.py 說明）; 日/週/月 → "YYYY-MM-DD"。"""
    if is_intraday:
        return calendar.timegm(ts.timetuple())
    return ts.strftime("%Y-%m-%d")


def _limit_prices(prev_close: float) -> tuple[float, float]:
    """漲跌停價估算：前收盤 ±10%，再依跳動單位取整。"""
    raw_up = Decimal(str(prev_close)) * Decimal("1.1")
    raw_down = Decimal(str(prev_close)) * Decimal("0.9")
    tick_up = Decimal(str(adjusted.tick_size(float(raw_up))))
    tick_down = Decimal(str(adjusted.tick_size(float(raw_down))))
    limit_up = (raw_up / tick_up).to_integral_value(rounding=ROUND_FLOOR) * tick_up
    limit_down = (raw_down / tick_down).to_integral_value(rounding=ROUND_CEILING) * tick_down
    return float(limit_up), float(limit_down)


def _yf_rows(ticker: str, interval: str, is_intraday: bool, **history_kwargs) -> list[dict]:
    """打 yfinance，回傳統一的 row dicts（原始精度）。空資料回 []。"""
    df = yf.Ticker(yahoo_symbol(ticker)).history(interval=interval, **history_kwargs)
    # 交易日當天還沒收盤時，yfinance 會多回傳一筆 OHLC 全是 NaN 的列，留著會讓
    # json.dumps 印出裸 NaN token，前端 JSON.parse 直接炸掉。
    df = df.dropna(subset=["Open", "High", "Low", "Close"])
    return [
        {
            "time": _fmt_time(idx, is_intraday),
            "open": float(r["Open"]),
            "high": float(r["High"]),
            "low": float(r["Low"]),
            "close": float(r["Close"]),
            # 罕見的 Volume NaN 一律當 0：進 JSON 的裸 NaN 會炸掉前端 JSON.parse
            "volume": int(r["Volume"]) if r["Volume"] == r["Volume"] else 0,
        }
        for idx, r in df.iterrows()
    ]


def _quote(ticker: str) -> dict | None:
    try:
        return adjusted.quote(ticker)
    except adjusted.SourceError as error:
        logger.warning("%s: 取不到即時報價：%s", ticker, error)
        return None


def _prev_close(quote: dict | None) -> float | None:
    """漲跌停價的計算基準：前一交易日收盤價（不跟著顯示週期走）。

    報價是今天的 → 參考價（除權息日已調整）；否則最近交易日的收盤本身就是基準。
    取不到就回 None，寧可不顯示，也不要給一個看起來合理的錯價位。
    """
    if quote is None:
        return None
    if quote["date"] == market_db.now().date().isoformat() or quote["bar"] is None:
        return quote["reference"]
    return quote["bar"]["close"]


def _render(rows: list[dict], prev_close: float | None, stale_adjust: bool = False,
            source_status: str = "fresh") -> dict:
    """row dicts → API 回傳 JSON。四捨五入到 2 位在這裡做（與舊行為一致）。

    prev_close 由呼叫端傳入（前一交易日收盤價，見 _prev_close），不從 rows
    推——rows 是依 period 過濾後的顯示用清單，它的倒數第二根不一定是前一交易日。

    stale_adjust=True 代表偵測到除權息但重抓失敗，這批價格仍是平移前的舊還原價，
    呼叫端（尤其是回測）應該知道這件事，不要當成正確資料用。

    source_status="cache_only" 代表這次沒拿到最新資料，回應只有 SQLite 庫存：價格可能
    停在上次成功抓取的那天，呼叫端不能把「取得回應的時間」當成資料更新時間。
    """
    candles = [
        {
            "time": r["time"],
            "open": round(r["open"], 2),
            "high": round(r["high"], 2),
            "low": round(r["low"], 2),
            "close": round(r["close"], 2),
        }
        for r in rows
    ]
    volume = [
        {
            "time": r["time"],
            "value": float(r["volume"]),
            "color": STOCK_UP if r["close"] >= r["open"] else STOCK_DOWN,
        }
        for r in rows
    ]
    limit_up, limit_down = _limit_prices(prev_close) if prev_close is not None else (None, None)
    return {
        "candles": candles,
        "volume": volume,
        "limit_up": limit_up,
        "limit_down": limit_down,
        "stale_adjust": stale_adjust,
        "source_status": source_status,
    }


def _period_cutoff(period: str) -> pd.Timestamp | None:
    """period 字串 → 起算日（台北時區、當日 00:00）。'max' 或看不懂的 → None（永遠全抓）。"""
    today = pd.Timestamp(market_db.now()).normalize()
    months = _PERIOD_MONTHS.get(period)
    if months is not None:
        return today - pd.DateOffset(months=months)
    if period == "ytd":
        return today.replace(month=1, day=1)
    if period.endswith("d") and period[:-1].isdigit():
        return today - pd.Timedelta(days=int(period[:-1]))
    return None


def _serve_start(cutoff: pd.Timestamp, interval: str) -> str:
    """切點 → 該從哪天開始出資料。照 yfinance 語意（用 2330 基準實測驗證）：
    日線＝首根 ts >= 切點；週線＝含切點那一週的週一那根也要算；
    月線＝切點後的下一個月初才是首根（切點正好是 1 號則含當月）。"""
    if interval == "1wk":
        cutoff = cutoff - pd.Timedelta(days=cutoff.weekday())
    elif interval == "1mo" and cutoff.day != 1:
        cutoff = cutoff + pd.offsets.MonthBegin(1)
    return cutoff.strftime("%Y-%m-%d")


def _fetch_candles_daily(ticker: str, period: str, interval: str) -> dict:
    """日/週/月 K：還原日 K（庫存＋增量）＋今日報價，再聚合成顯示週期。"""
    symbol = yahoo_symbol(ticker)  # 查無代碼在此擋下，不拿去打 Fugle
    cutoff = _period_cutoff(period)
    start = _serve_start(cutoff, interval) if cutoff is not None else None
    rows, stale_adjust, source_status = adjusted.load(ticker, date.fromisoformat(start) if start else None)
    quote = _quote(ticker) if rows else None
    if rows and not stale_adjust:  # 舊基準庫存不可接上今日的新基準價
        rows, today_status = adjusted.with_today(rows, quote)
        if today_status == "cache_only":
            source_status = today_status
    if start is not None:
        rows = [r for r in rows if r["time"] >= start]
    if not rows:
        return {"error": f"No data found for {symbol}"}
    return _render(adjusted.aggregate(rows, interval), _prev_close(quote), stale_adjust, source_status)


@ttl_cache(seconds=60)
def fetch_candles(ticker: str, period: str, interval: str) -> dict:
    """raw OHLCV + 成交量 + 漲跌停價，不含任何技術指標。
    日/週/月 K 走 Fugle＋market.db；分鐘 K 等即時資料維持「每次現抓＋記憶體 TTL」。"""
    is_intraday = interval in INTRADAY_INTERVALS
    if interval in DAILY_INTERVALS:
        return _fetch_candles_daily(ticker, period, interval)

    rows = _yf_rows(ticker, interval, is_intraday, period=period)
    if not rows:
        return {"error": f"No data found for {yahoo_symbol(ticker)}"}
    return _render(rows, _prev_close(_quote(ticker)))


adjusted.on_basis_change = fetch_candles.cache_clear  # 其他週期的快取不可繼續回舊基準


@ttl_cache(seconds=3600)
def _stock_index() -> list[tuple[str, str]]:
    """(代碼, 名稱) 清單，只留一般股票，排除權證/ETF/特別股等，避免搜尋回一堆雜訊。
    來源是 universe.stock_universe()（market.db，沒資料時退回 twstock 快照，後者可能過期），
    跟 get_stock_data.py 的 _company_name() 用同一份資料。
    """
    return [(s["ticker"], s["name"]) for s in stock_universe()]


def search_stocks(query: str, limit: int = 8) -> list[dict]:
    """依代碼前綴或名稱關鍵字搜尋股票。代碼完全符合 > 代碼前綴符合 > 名稱包含，同組內維持原順序。"""
    q = query.strip()
    if not q:
        return []

    def rank(item: tuple[str, str]) -> int:
        code, name = item
        if code == q:
            return 0
        if code.startswith(q):
            return 1
        if q in name:
            return 2
        return 3

    matches = [item for item in _stock_index() if rank(item) < 3]
    matches.sort(key=rank)
    return [{"ticker": code, "name": name} for code, name in matches[:limit]]


@ttl_cache(seconds=1800)
def fetch_profile(ticker: str) -> dict:
    """產業別/上市櫃別來自 universe.security()（本地查表），其餘來自 yfinance .info。
    月營收與研究結果由獨立 fundamentals 入口提供。
    """
    symbol = yahoo_symbol(ticker)
    code_info = security(ticker)
    industry = code_info["industry"]
    listed_market = code_info["market"]

    info = yf.Ticker(symbol).info

    def numeric(key: str):
        value = info.get(key)
        if type(value) not in (int, float) or not math.isfinite(value):
            return None
        if value == 0 and key not in ("trailingEps", "dividendYield", "numberOfAnalystOpinions"):
            return None
        return round(value, 2)

    market_cap = numeric("marketCap")
    shares = numeric("sharesOutstanding")

    return {
        "industry": industry,
        "listed_market": listed_market,
        # 缺值一律 None（跟本函式其餘欄位一致）。原本回 0 會被畫面顯示成「市值 0 億」，
        # 看起來像真的查到了一個極小的市值，而不是「查不到」。
        "market_cap": round(market_cap / 1e8, 1) if market_cap else None,
        "shares_outstanding": round(shares / 1e8, 2) if shares else None,
        "pe_ratio": numeric("trailingPE"),
        "pb_ratio": numeric("priceToBook"),
        "dividend_yield": numeric("dividendYield"),
        "eps": numeric("trailingEps"),
        "week52_high": numeric("fiftyTwoWeekHigh"),
        "week52_low": numeric("fiftyTwoWeekLow"),
        "analyst_target": numeric("targetMeanPrice"),
        "analyst_count": numeric("numberOfAnalystOpinions"),
    }


def _levels(prices: list, volumes: list) -> list:
    out = []
    for p, v in zip(prices, volumes, strict=False):
        if p == "-" or v == "-":
            continue
        out.append({"price": round(float(p), 2), "volume": int(v)})
    return out


@ttl_cache(seconds=30)
def fetch_orderbook(ticker: str) -> dict:
    """五檔報價：twstock.realtime 直接拿 TWSE/TPEx 的即時委買委賣，免金鑰。
    盤前/盤後可能沒有掛單，回傳的某幾檔會是 "-"，這裡濾掉。
    """
    quote = twstock.realtime.get(ticker)
    if not quote.get("success"):
        return {"error": f"No realtime quote for {ticker}"}

    rt = quote["realtime"]
    return {
        "asks": _levels(rt["best_ask_price"], rt["best_ask_volume"]),
        "bids": _levels(rt["best_bid_price"], rt["best_bid_volume"]),
    }
