"""個股籌碼與媒體新聞：FinMind 法人、融資券與新聞，集保結算所的大戶持股。"""
import csv
import io
import json
import os
import urllib.request
from datetime import datetime, timedelta
from urllib.parse import urlencode

from backend.data import market_db
from backend.data_service.cache import ttl_cache
from backend.data_service.sources.market_daily import attempt

HOLDERS = "https://opendata.tdcc.com.tw/getOD.ashx?id=1-5"
BIG_HOLDER_LEVEL = "15"  # 持股超過 1,000 張
NEWS_DAYS = 3
_FOREIGN, _TRUST, _DEALERS = "Foreign_Investor", "Investment_Trust", ("Dealer_self", "Dealer_Hedging")


def _fetch(url: str) -> bytes:
    headers = {"User-Agent": "tw-stock-quant data-service"}
    if "finmindtrade" in url and (token := os.environ.get("FINMIND_TOKEN", "").strip()):
        headers["Authorization"] = f"Bearer {token}"
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=40) as resp:
        return resp.read()


def _finmind(dataset: str, ticker: str, start: str) -> list[dict]:
    rows = json.loads(_fetch("https://api.finmindtrade.com/api/v4/data?" + urlencode(
        {"dataset": dataset, "data_id": ticker, "start_date": start})))["data"]
    if any(row["stock_id"] != ticker for row in rows):
        raise ValueError("FinMind 混入其他股票")
    return rows


def _since(days: int) -> str:
    return (market_db.now().date() - timedelta(days=days)).isoformat()


def _institutional(ticker: str) -> list[dict]:
    """最近 5 個交易日的買賣超（張）；外資不含外資自營商。"""
    days: dict[str, dict[str, int]] = {}
    for row in _finmind("TaiwanStockInstitutionalInvestorsBuySell", ticker, _since(20)):
        days.setdefault(row["date"], {})[row["name"]] = row["buy"] - row["sell"]
    return [{"date": day, "foreign": round(net.get(_FOREIGN, 0) / 1000), "trust": round(net.get(_TRUST, 0) / 1000),
             "dealer": round(sum(net.get(name, 0) for name in _DEALERS) / 1000)}
            for day, net in sorted(days.items())[-5:]]


def _margin(ticker: str) -> dict:
    """融資融券餘額（張）；不能信用交易的股票沒有資料，回空的 dict。"""
    rows = _finmind("TaiwanStockMarginPurchaseShortSale", ticker, _since(20))
    if not rows:
        return {}
    row = max(rows, key=lambda r: r["date"])
    return {"date": row["date"], "margin_balance": row["MarginPurchaseTodayBalance"],
            "margin_balance_change": row["MarginPurchaseTodayBalance"] - row["MarginPurchaseYesterdayBalance"],
            "short_balance": row["ShortSaleTodayBalance"],
            "short_balance_change": row["ShortSaleTodayBalance"] - row["ShortSaleYesterdayBalance"]}


@ttl_cache(seconds=43200)
def _holders() -> dict[str, dict]:
    """全市場千張大戶占集保庫存比例，每週更新一次。"""
    rows = csv.DictReader(io.StringIO(_fetch(HOLDERS).decode("utf-8-sig")))
    return {row["證券代號"].strip(): {"date": datetime.strptime(row["資料日期"], "%Y%m%d").date().isoformat(),
                                    "ratio": float(row["占集保庫存數比例%"])}
            for row in rows if row["持股分級"] == BIG_HOLDER_LEVEL}


@ttl_cache(seconds=1800)
def fetch_chip(ticker: str) -> dict:
    institutional, margin, holders = attempt(_institutional, ticker), attempt(_margin, ticker), attempt(_holders)
    return {"institutional": institutional or [], "margin": margin or None, "big_holder": (holders or {}).get(ticker),
            "partial": None in (institutional, margin, holders)}


@ttl_cache(seconds=1800)
def fetch_news(ticker: str) -> dict:
    """最近幾天的媒體新聞，新到舊。免費方案一次只給一天，所以逐日查。"""
    items: dict[str, dict] = {}
    for days in range(NEWS_DAYS):
        for row in _finmind("TaiwanStockNews", ticker, _since(days)):
            items.setdefault(row["link"], {
                # 來源沒寫時區，實測和原文差 8 小時，是 UTC
                "time": datetime.fromisoformat(row["date"] + "+00:00").astimezone(market_db.now().tzinfo).isoformat(),
                "title": row["title"].rsplit(" - ", 1)[0].strip(), "source": row["source"], "url": row["link"]})
    return {"items": sorted(items.values(), key=lambda item: item["time"], reverse=True)}
