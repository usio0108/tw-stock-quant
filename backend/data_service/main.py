"""資料中台：唯一負責向外部來源（yfinance/twstock/FinMind/Fugle）抓取＋快取資料的服務。

前端（顯示）和後端（計算，隊友另開 branch 開發）都跟這個服務要資料，不各自
重新打外部 API——避免 API 延遲，也避免抓取邏輯重複造輪子。詳見
ARCHITECTURE.md「一、三層架構：中台 / 前端 / 後端」。

本機啟動：uv run uvicorn backend.data_service.main:app --reload --port 8001
"""
import logging
from datetime import date, datetime
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException

from backend.data import announcements_sync, monthly_revenue_sync
from backend.data.universe import yahoo_symbol
from backend.data_service import admin, version
from backend.data_service.cache import ttl_cache
from backend.data_service.sources import (
    adjusted,
    chip,
    dividends,
    fundamental,
    intraday,
    market,
    market_daily,
    official,
    report_uploads,
    stock,
)
from backend.indicators.fundamental import next_quarter
from backend.paper import report as paper_report
from backend.screening import chip as chip_screening
from backend.screening import fundamental_scan, market_context, scan, stock_check

app = FastAPI(title="tw-stock-quant data service")


def _or_503(source, *args):
    """盤後來源取不到或改版時回 503，不讓例外變成 500。"""
    try:
        return source(*args)
    except Exception as error:
        logging.getLogger("data_service.candles").warning("%s 取得失敗：%s", source.__name__, error)
        raise HTTPException(503, "資料來源暫時無法使用") from error


def _stock_symbol(ticker: str) -> str:
    try:
        return yahoo_symbol(ticker)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/stocks/search")
def search_stocks(q: str = ""):
    return stock.search_stocks(q)


@app.get("/stocks/{ticker}/candles")
def get_candles(ticker: str, period: str = "6mo", interval: str = "1d", warmup: bool = False):
    _stock_symbol(ticker)
    try:
        data = stock.fetch_candles(ticker, period, interval, warmup)
    except adjusted.SourceError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    if "error" in data:
        raise HTTPException(status_code=404, detail=data["error"])
    return data


@app.get("/stocks/{ticker}/profile")
def get_profile(ticker: str):
    _stock_symbol(ticker)
    return stock.fetch_profile(ticker)


@app.get("/stocks/{ticker}/fundamentals")
def get_fundamentals(
    ticker: str,
    dataset: fundamental.Dataset,
    start_date: date | None = None,
    end_date: date | None = None,
):
    _stock_symbol(ticker)
    today = datetime.now(ZoneInfo("Asia/Taipei")).date()
    start_date = start_date or date(today.year - 4, 1, 1)
    end_date = end_date or today
    if not start_date <= end_date <= today:
        raise HTTPException(422, "日期須符合 start_date ≤ end_date ≤ 台北今日")
    result = fundamental.fetch_fundamentals(ticker, dataset, start_date, end_date)
    if dataset == "monthly_revenue":
        result = {**result, "release_dates": monthly_revenue_sync.release_dates(ticker),
                  "official_months": monthly_revenue_sync.official_amounts(ticker, end_date)}
    elif dataset in ("income_statement", "balance_sheet"):
        periods = sorted({row["date"] for row in result["records"]})[-4:]
        periods.append(next_quarter(periods[-1]))  # 已上傳就代表 FinMind 落後
        result = {**result, "upload_dates": report_uploads.upload_dates(ticker, periods)}
    return result


@app.get("/stocks/{ticker}/dividends")
def get_dividends(ticker: str):
    _stock_symbol(ticker)
    return dividends.fetch_dividends(ticker)


@app.get("/stocks/{ticker}/chip")
def get_chip(ticker: str):
    _stock_symbol(ticker)
    return chip.fetch_chip(ticker)


@app.get("/stocks/{ticker}/news")
def get_stock_news(ticker: str):
    _stock_symbol(ticker)
    return _or_503(chip.fetch_news, ticker)


@app.get("/stocks/{ticker}/announcements")
def get_announcements(ticker: str):
    _stock_symbol(ticker)
    return announcements_sync.recent(ticker)


@app.get("/stocks/{ticker}/official-financials")
def get_official_financials(ticker: str, year: int, refresh: bool = False):
    _stock_symbol(ticker)
    if not 2019 <= year < datetime.now(ZoneInfo("Asia/Taipei")).year:
        raise HTTPException(422, "年度必須為 2019 起已結束的西元年度")
    return official.fetch_official_financials(ticker, year, refresh)


@app.get("/stocks/{ticker}/orderbook")
def get_orderbook(ticker: str):
    _stock_symbol(ticker)
    try:
        data = stock.fetch_orderbook(ticker)
    except adjusted.SourceError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    if "error" in data:
        raise HTTPException(status_code=404, detail=data["error"])
    return data


def _intraday(symbol: str) -> dict:
    try:
        data = intraday.fetch_intraday(symbol)
    except adjusted.SourceError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    if "error" in data:
        raise HTTPException(status_code=404, detail=data["error"])
    return data


@app.get("/stocks/{ticker}/intraday")
def get_stock_intraday(ticker: str):
    _stock_symbol(ticker)
    return _intraday(ticker)


@app.get("/market/overview")
def get_market_overview():
    return market_daily.fetch_overview()


@app.get("/market/futures")
def get_market_futures():
    return _or_503(market_daily.fetch_futures)


@app.get("/market/rankings")
def get_market_rankings():
    return _or_503(market_daily.fetch_rankings)


@app.get("/screening/technical")
def get_technical_scan():
    return scan.latest()  # 只讀排程存下的結果，不在請求時計算


@app.get("/screening/fundamental")
def get_fundamental_scan():
    return fundamental_scan.latest()


@app.get("/screening/chip")
@ttl_cache(seconds=600)  # 每次要讀 60 天全市場資料；一天只更新一次
def get_chip_signals():
    return chip_screening.latest()


@app.get("/screening/stocks/{ticker}")
def get_stock_check(ticker: str):
    _stock_symbol(ticker)
    return stock_check.check(ticker, get_chip_signals())


@app.get("/version")
def get_version():
    return version.status()


@app.get("/admin/status")
def get_admin_status(task: str | None = None, errors_only: bool = False):
    """只在內部網路；前端登入後才會來要。"""
    return admin.status(task, errors_only)


@app.get("/admin/paper")
def get_admin_paper():
    """模擬交易各帳戶的狀況；只在內部網路，前端登入後才會來要。"""
    return paper_report.build()


@app.get("/market/context")
def get_market_context():
    return market_context.latest()


@app.get("/market/news")
def get_market_news():
    return _or_503(market_daily.fetch_news)


@app.get("/market/indices")
def get_market_indices():
    return market.fetch_market_indices()


@app.get("/market/intraday")
def get_market_intraday():
    return _intraday("IX0001")  # 發行量加權股價指數
