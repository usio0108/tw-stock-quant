"""大盤盤後資料：市場廣度、三大法人、類股與個股排行、台指期、景氣燈號、匯率與美債、財經新聞。

每個來源各自標示資料日期；取不到就是 None，不拿別天的資料湊。
"""
import csv
import io
import json
import logging
import re
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from email.utils import parsedate_to_datetime

import yfinance as yf

from backend.data.universe import industries
from backend.data_service.cache import ttl_cache

logger = logging.getLogger("data_service.candles")  # handler 由 stock.py 接上

MI_INDEX = "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?type=ALLBUT0999&response=json"
TPEX_QUOTES = "https://www.tpex.org.tw/www/zh-tw/afterTrading/dailyQuotes?date={}&response=json"
INSTITUTIONAL = "https://www.twse.com.tw/rwd/zh/fund/BFI82U?response=json"
CYCLE_DATASET = "https://data.gov.tw/api/v2/rest/dataset/6099"
FUTURES = "https://openapi.taifex.com.tw/v1/DailyMarketReportFut"
FUTURES_INSTITUTIONAL = ("https://openapi.taifex.com.tw/v1/"
                         "MarketDataOfMajorInstitutionalTradersDetailsOfFuturesContractsBytheDate")
NEWS_RSS = "https://feeds.feedburner.com/rsscna/finance"
LIGHTS = {"紅": "red", "黃紅": "yellow-red", "綠": "green", "黃藍": "yellow-blue", "藍": "blue"}
TOP = 10


def _fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "tw-stock-quant data-service"})
    with urllib.request.urlopen(request, timeout=30) as resp:
        return resp.read()


def _json(url: str):
    return json.loads(_fetch(url).decode("utf-8-sig"))


def attempt(source, *args):
    """單一來源失敗只留空自己。"""
    try:
        return source(*args)
    except Exception as error:
        logger.warning("%s 取得失敗：%s", source.__name__, error)
        return None


def _number(text: str) -> float | None:
    """'1,234.5'、'+0.35 ' → 數值；'--'、'除息' 等 → None。"""
    try:
        return float(text.replace(",", "").strip())
    except ValueError:
        return None


def _iso(day: str) -> str:
    return f"{day[:4]}-{day[4:6]}-{day[6:]}"


def _stock(ticker: str, name: str, close: str, change: float | None, turnover: str) -> dict | None:
    price = _number(close)
    if price is None or change is None or price - change <= 0:
        return None
    return {"ticker": ticker.strip(), "name": name.strip(), "pct": change / (price - change) * 100,
            "turnover": _number(turnover) or 0}


@ttl_cache(seconds=1800)
def _twse_day() -> dict:
    """最近一個交易日的上市收盤彙總，一次回應就含指數、成交統計、漲跌家數與全部個股。"""
    payload = _json(MI_INDEX)
    if payload.get("stat") != "OK":
        raise ValueError(f"TWSE stat 異常：{payload.get('stat')!r}")
    tables = [t for t in payload["tables"] if t.get("fields")]

    def table(field: str) -> list[dict]:
        found = next(t for t in tables if field in t["fields"])
        return [dict(zip(found["fields"], row, strict=True)) for row in found["data"]]

    indices = {row["指數"]: row for row in table("指數")}
    totals = next(row for row in table("成交統計") if row["成交統計"].startswith("總計"))
    counts = {row["類型"]: row["股票"] for row in table("類型")}

    def count(label: str) -> tuple[int, int]:
        """'260(16)' → (260, 16)，括號內是其中漲停或跌停的家數。"""
        match = re.fullmatch(r"([\d,]+)(?:\(([\d,]+)\))?", counts[label])
        return int(match[1].replace(",", "")), int((match[2] or "0").replace(",", ""))

    (up, limit_up), (down, limit_down) = count("上漲(漲停)"), count("下跌(跌停)")
    stocks = []
    for row in table("證券代號"):
        sign = re.sub(r"<[^>]+>", "", row["漲跌(+/-)"]).strip()
        if sign == "X":  # 不比價：除權息等，當日沒有可比的基準
            continue
        change = _number(row["漲跌價差"])
        stocks.append(_stock(row["證券代號"], row["證券名稱"], row["收盤價"],
                             -change if sign == "-" and change else change, row["成交金額"]))
    return {
        "date": _iso(payload["date"]),
        "taiex": _number(indices["發行量加權股價指數"]["收盤指數"]),
        "breadth": {"up": up, "down": down, "flat": count("持平")[0], "limit_up": limit_up, "limit_down": limit_down},
        "turnover": {"value": round(_number(totals["成交金額(元)"]) / 1e8, 2),
                     "volume": round(_number(totals["成交股數(股)"]) / 1e8, 2)},
        "sectors": {name.removesuffix("類指數"): _number(row["漲跌百分比(%)"])
                    for name, row in indices.items() if name.endswith("類指數")},
        "stocks": [stock for stock in stocks if stock],
    }


@ttl_cache(seconds=1800)
def _tpex_day(day: str) -> list[dict]:
    payload = _json(TPEX_QUOTES.format(day.replace("-", "/")))
    if payload.get("stat") != "ok" or payload.get("date") != day.replace("-", ""):
        raise ValueError(f"TPEx 沒有 {day} 的行情")
    result = []
    for table in payload["tables"]:
        if "代號" not in (table.get("fields") or []):
            continue
        for values in table["data"]:
            row = dict(zip(table["fields"], values, strict=True))
            result.append(_stock(row["代號"], row["名稱"], row["收盤"], _number(row["漲跌"]), row["成交金額(元)"]))
    return [stock for stock in result if stock]


@ttl_cache(seconds=1800)
def _institutional() -> dict:
    """上市三大法人買賣超（億元）；外資不含外資自營商。"""
    payload = _json(INSTITUTIONAL)
    if payload.get("stat") != "OK":
        raise ValueError(f"TWSE 法人 stat 異常：{payload.get('stat')!r}")
    net = {row[0]: int(row[3].replace(",", "")) for row in payload["data"]}
    foreign, trust = net["外資及陸資(不含外資自營商)"], net["投信"]
    dealer = net["自營商(自行買賣)"] + net["自營商(避險)"]
    if foreign + trust + dealer + net["外資自營商"] != net["合計"]:
        raise ValueError("三大法人加總與官方合計不符")
    return {"date": _iso(payload["date"]), "foreign": round(foreign / 1e8, 2), "trust": round(trust / 1e8, 2),
            "dealer": round(dealer / 1e8, 2)}


@ttl_cache(seconds=86400)
def _business_cycle() -> dict:
    """國發會景氣對策信號最新一個月。"""
    url = _json(CYCLE_DATASET)["result"]["distribution"][0]["resourceDownloadUrl"]
    with zipfile.ZipFile(io.BytesIO(_fetch(url))) as archive:
        rows = list(csv.DictReader(io.StringIO(archive.read("景氣指標與燈號.csv").decode("utf-8-sig"))))
    row = [r for r in rows if r["景氣對策信號"].strip() != "-"][-1]  # 「-」是還沒公布
    light = row["景氣對策信號"].strip()  # 官方檔的「黃藍 」後面多一個空白
    return {"month": f"{row['Date'][:4]}-{row['Date'][4:]}", "score": int(row["景氣對策信號綜合分數"]),
            "light": LIGHTS[light], "label": f"{light}燈"}


@ttl_cache(seconds=1800)
def _daily_close(symbol: str) -> dict:
    """Yahoo 日收盤與前一筆的差；最後一筆可能尚未收盤。"""
    closes = yf.Ticker(symbol).history(period="1mo")["Close"].dropna()
    return {"date": closes.index[-1].date().isoformat(), "value": round(float(closes.iloc[-1]), 4),
            "change": round(float(closes.iloc[-1] - closes.iloc[-2]), 4)}


def fetch_overview() -> dict:
    day = attempt(_twse_day)
    return {
        "business_cycle": attempt(_business_cycle),
        "usdtwd": attempt(_daily_close, "USDTWD=X"),
        "us10y": attempt(_daily_close, "^TNX"),
        "institutional": attempt(_institutional),
        "breadth": day and {"date": day["date"], **day["breadth"]},
        "turnover": day and {"date": day["date"], **day["turnover"]},
    }


@ttl_cache(seconds=1800)
def fetch_futures() -> dict:
    """台指期近月（一般時段）與外資未平倉；價差只用同一天的現貨收盤算。"""
    quotes = [row for row in _json(FUTURES) if row["Contract"].strip() == "TX" and row["TradingSession"] == "一般"
              and re.fullmatch(r"\d{6}", row["ContractMonth(Week)"].strip()) and _number(row["Last"]) is not None]
    near = min(quotes, key=lambda row: row["ContractMonth(Week)"])
    price, day = _number(near["Last"]), _iso(near["Date"])
    spot = attempt(_twse_day)
    positions = attempt(_json, FUTURES_INSTITUTIONAL) or []
    foreign = next((row for row in positions if row["ContractCode"].strip() == "臺股期貨" and row["Item"] == "外資及陸資"), None)
    return {
        "date": day, "contract_month": near["ContractMonth(Week)"].strip(), "tx_price": price, "tx_change": _number(near["Change"]),
        "basis": round(price - spot["taiex"], 2) if spot and spot["date"] == day else None,
        "foreign_oi": int(foreign["OpenInterest(Net)"]) if foreign else None,
        "foreign_oi_date": _iso(foreign["Date"]) if foreign else None,
    }


def _industry_key(name: str) -> str:
    return re.sub(r"(工業|業)$", "", name)


def fetch_rankings() -> dict:
    """普通股排行；上櫃拿不到同一天的資料時只用上市，並如實標示。"""
    day = _twse_day()
    otc = attempt(_tpex_day, day["date"])
    industry = industries()
    stocks = [stock for stock in [*day["stocks"], *(otc or [])] if stock["ticker"] in industry]
    groups: dict[str, list[float]] = {}
    for stock in stocks:
        if industry[stock["ticker"]]:
            groups.setdefault(industry[stock["ticker"]], []).append(stock["pct"])

    def top(key: str, scale: float, unit: str, reverse: bool = True) -> list[dict]:
        return [{"ticker": s["ticker"], "name": s["name"], "value": round(s[key] / scale, 2), "unit": unit}
                for s in sorted(stocks, key=lambda s: s[key], reverse=reverse)[:TOP]]

    return {
        "date": day["date"], "markets": ["上市", "上櫃"] if otc else ["上市"],
        "sector_performance": sorted(
            ({"name": name, "average": round(sum(values) / len(values), 2), "count": len(values),
              "official": day["sectors"].get(_industry_key(name))} for name, values in groups.items()),
            key=lambda row: row["average"], reverse=True),
        "volume_leaders": top("turnover", 1e8, "億元"),
        "gainers": top("pct", 1, "%"),
        "losers": top("pct", 1, "%", reverse=False),
    }


@ttl_cache(seconds=600)
def fetch_news() -> dict:
    """中央社財經 RSS；依訂閱規範標明出處並連回原文。"""
    return {"items": [{"time": parsedate_to_datetime(item.findtext("pubDate").strip()).isoformat(),
                       "title": re.sub(r"\s+", " ", item.findtext("title")).strip(), "source": "中央通訊社",
                       "url": item.findtext("link").strip()}
                      for item in ET.fromstring(_fetch(NEWS_RSS)).iter("item")]}
