"""個股 raw 資料：K 線/成交量/基本面/五檔。只做「抓取」，不算 SMA/RSI/MACD 等指標
（那些是後端該做的計算，見 ARCHITECTURE.md「一、三層架構：中台 / 前端 / 後端」）。
搬自舊 backend/api/{get_stock_data,get_stock_profile,get_orderbook}.py。
"""
import logging
import math
from datetime import date, timedelta

import pandas as pd
import yfinance as yf

from backend.data import market_db
from backend.data.universe import security, stock_universe, yahoo_symbol
from backend.data_service.cache import ttl_cache
from backend.data_service.sources import adjusted, minute, valuation

logger = logging.getLogger("data_service.candles")
if not logger.handlers:  # uvicorn 不會幫 app logger 接 handler，自己接一個
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("%(levelname)s [%(name)s] %(message)s"))
    logger.addHandler(_h)
    logger.setLevel(logging.INFO)
    logger.propagate = False

# 日/週/月 K 走 Fugle 還原日 K（sources/adjusted.py）；分鐘 K 走 sources/minute.py，不落地
DAILY_INTERVALS = {"1d", "1wk", "1mo"}

# 顯示起點之前多給的日曆天數。EMA26、RSI、ATR 要約 220 根以上，算出來的值才不受起點影響；月 K 給全部歷史
_WARMUP_DAYS = {"1d": 330, "1wk": 1750, "5m": 0, "15m": 15, "30m": 45, "60m": 75}
_PERIOD_MONTHS = {"1mo": 1, "3mo": 3, "6mo": 6, "1y": 12, "2y": 24, "5y": 60, "10y": 120}
# 台股慣例：紅漲綠跌（跟美股的 green-up / red-down 相反）
STOCK_UP = "#EF5350"  # 漲：紅
STOCK_DOWN = "#26A69A"  # 跌：綠


def _quote(ticker: str) -> dict | None:
    try:
        return adjusted.quote(ticker)
    except adjusted.SourceError as error:
        logger.warning("%s: 取不到即時報價：%s", ticker, error)
        return None


def _limits(ticker: str) -> dict:
    """取不到就全部留空：寧可不顯示，也不要給一個看起來合理的錯價位。"""
    try:
        return adjusted.limits(ticker)
    except adjusted.SourceError as error:
        logger.warning("%s: 取不到漲跌停價：%s", ticker, error)
        return {"limit_up": None, "limit_down": None, "no_price_limit": False, "limit_date": None}


def _render(rows: list[dict], limits: dict, quote: dict | None, display_from: str | int, stale_adjust: bool = False,
            source_status: str = "fresh") -> dict:
    """row dicts → API 回傳 JSON。四捨五入到 2 位在這裡做（與舊行為一致）。

    stale_adjust=True 代表偵測到除權息但重抓失敗，這批價格仍是平移前的舊還原價，
    呼叫端（尤其是回測）應該知道這件事，不要當成正確資料用。

    source_status="cache_only" 代表這次沒拿到最新資料，回應只有 SQLite 庫存：價格可能
    停在上次成功抓取的那天，呼叫端不能把「取得回應的時間」當成資料更新時間。

    display_from 是所選區間的第一根；更早的只供計算指標。quote 是當日成交價與參考價，和 K 線週期無關。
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
    return {
        "candles": candles,
        "volume": volume,
        **limits,
        "quote": quote and {"date": quote["date"], "price": quote["bar"] and quote["bar"]["close"],
                            "reference": quote["reference"]},
        "display_from": display_from,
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


def _fetch_candles_daily(ticker: str, period: str, interval: str, warmup: bool) -> dict:
    """日/週/月 K：還原日 K（庫存＋增量）＋今日報價，再聚合成顯示週期。"""
    symbol = yahoo_symbol(ticker)  # 查無代碼在此擋下，不拿去打 Fugle
    cutoff = _period_cutoff(period)
    start = _serve_start(cutoff, interval) if cutoff is not None else None
    first = date.fromisoformat(start) if start else None
    early = first and (first - timedelta(days=_WARMUP_DAYS[interval]) if interval in _WARMUP_DAYS else adjusted.HISTORY_START)
    try:
        rows, stale_adjust, source_status = adjusted.load(ticker, early if warmup else first)
    except adjusted.SourceError as error:
        if not warmup:
            raise
        logger.warning("%s: 取不到更早的歷史，指標只用現有資料計算：%s", ticker, error)
        rows, stale_adjust, source_status = adjusted.load(ticker, first)
    quote = _quote(ticker) if rows else None
    if rows and not stale_adjust:  # 舊基準庫存不可接上今日的新基準價
        rows, today_status = adjusted.with_today(rows, quote)
        if today_status == "cache_only":
            source_status = today_status
    if start is not None and not warmup:
        rows = [r for r in rows if r["time"] >= start]
    bars = adjusted.aggregate(rows, interval)
    display_from = next((r["time"] for r in bars if r["time"] >= (start or "")), None)
    if display_from is None:
        return {"error": f"No data found for {symbol}"}
    return _render(bars, _limits(ticker), quote, display_from, stale_adjust, source_status)


@ttl_cache(seconds=60)
def fetch_candles(ticker: str, period: str, interval: str, warmup: bool = False) -> dict:
    """raw OHLCV + 成交量 + 漲跌停價，不含任何技術指標。warmup=True 時多回顯示起點之前的 K 棒，供計算指標。
    日/週/月 K 走 Fugle＋market.db；分鐘 K 走 Fugle 且未還原，不落地。"""
    if interval in DAILY_INTERVALS:
        return _fetch_candles_daily(ticker, period, interval, warmup)
    if interval not in minute.TIMEFRAMES:
        return {"error": f"不支援的週期：{interval}"}

    symbol = yahoo_symbol(ticker)  # 查無代碼在此擋下，不拿去打 Fugle
    days = int(period[:-1]) if period.endswith("d") and period[:-1].isdigit() else None
    cutoff = _period_cutoff(period)
    rows, source_status, display_from = minute.load(ticker, interval, cutoff.date() if cutoff is not None else None, days,
                                                    _WARMUP_DAYS[interval] if warmup else None)
    if not rows:
        return {"error": f"No data found for {symbol}"}
    return _render(rows, _limits(ticker), _quote(ticker), display_from, source_status=source_status)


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
def _yahoo_info(symbol: str) -> dict:
    return yf.Ticker(symbol).info


def fetch_profile(ticker: str) -> dict:
    """估值與股本來自交易所，52 週高低來自 Fugle，只有分析師目標價來自 yfinance。
    各來源分開快取；任一失敗只留空自己的欄位並標 partial，下次請求會重試。
    """
    symbol = yahoo_symbol(ticker)
    code_info = security(ticker)
    market = code_info["market"]
    partial = False

    def attempt(source, *args):
        nonlocal partial
        try:
            return source(*args)
        except Exception as error:
            partial = True
            logger.warning("%s: 基本資料來源 %s 失敗：%s", ticker, source.__name__, error)
            return None

    values = attempt(valuation.valuation, ticker, market) or {}
    stats = attempt(adjusted.stats, ticker) or {}
    info = attempt(_yahoo_info, symbol) or {}
    # 存託憑證列的是海外原股股數與外幣資本額，乘台灣股價會得到錯的市值
    is_receipt = "存託憑證" in code_info["sec_type"]
    shares, paid_in = (None if is_receipt else attempt(valuation.capital, ticker, market)) or (None, None)

    eps, eps_period = values.get("eps"), values.get("valuation_period")
    if eps is None:
        eps, eps_period = (attempt(valuation.trailing_eps, ticker, shares) if shares else None) or (None, None)

    def numeric(key: str):
        value = info.get(key)
        if type(value) not in (int, float) or not math.isfinite(value):
            return None
        if value == 0 and key == "targetMeanPrice":
            return None
        return round(value, 2)

    return {
        "industry": code_info["industry"],
        "listed_market": market,
        # 缺值一律 None：回 0 會被畫面顯示成「市值 0 億」，看起來像真的查到了
        "market_cap": round(shares * stats["close"] / 1e8, 1) if shares and stats else None,
        "shares_outstanding": round(shares / 1e8, 2) if shares else None,
        "paid_in_capital": round(paid_in / 1e8, 1) if paid_in else None,
        **{key: values.get(key) for key in ("pe_ratio", "pb_ratio", "dividend_yield", "dividend_year",
                                            "valuation_period", "valuation_date")},
        "eps": eps,
        "eps_period": eps_period,
        "week52_high": stats.get("week52_high"),
        "week52_low": stats.get("week52_low"),
        "price_date": stats.get("date"),
        "analyst_target": numeric("targetMeanPrice"),
        "analyst_count": numeric("numberOfAnalystOpinions"),
        "partial": partial,
    }


def fetch_orderbook(ticker: str) -> dict:
    """五檔報價，與今日 K 棒共用同一份 30 秒報價快取。"""
    quote = adjusted.quote(ticker)
    return quote["book"] if quote else {"error": f"No realtime quote for {ticker}"}
