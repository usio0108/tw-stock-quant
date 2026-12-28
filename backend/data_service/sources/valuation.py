"""官方估值與股本：證交所／櫃買中心整批資料，每個市場一份共用快取，單檔查詢不另外發請求。"""
import json
import math
import urllib.request
from datetime import date, timedelta

from fastapi import HTTPException

from backend.data import market_db
from backend.data_service.cache import ttl_cache
from backend.data_service.sources import fundamental

VALUATION_URLS = {"上市": "https://www.twse.com.tw/rwd/zh/afterTrading/BWIBBU_d?selectType=ALL&response=json",
                  "上櫃": "https://www.tpex.org.tw/www/zh-tw/afterTrading/peQryDate?response=json"}
COMPANY_URLS = {"上市": "https://openapi.twse.com.tw/v1/opendata/t187ap03_L",
                "上櫃": "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O"}
# 代號、已發行普通股數、實收資本額
COMPANY_FIELDS = {"上市": ("公司代號", "已發行普通股數或TDR原股發行股數", "實收資本額"),
                  "上櫃": ("SecuritiesCompanyCode", "IssueShares", "Paidin.Capital.NTDollars")}


def _fetch(url: str) -> dict | list:
    request = urllib.request.Request(url, headers={"User-Agent": "tw-stock-quant data-service"})
    with urllib.request.urlopen(request, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8-sig"))


def _number(text) -> float | None:
    """'-'、'N/A'、空字串代表來源不計算（例如虧損沒有本益比）。"""
    try:
        value = float(str(text).replace(",", ""))
    except ValueError:
        return None
    return value if math.isfinite(value) else None


@ttl_cache(seconds=1800)
def _valuations(market: str) -> dict[str, dict]:
    payload = _fetch(VALUATION_URLS[market])
    if payload.get("stat", "").lower() != "ok":
        raise ValueError(f"{market}估值回應異常：{payload.get('stat')!r}")
    table = payload if market == "上市" else payload["tables"][0]
    if not table["data"]:
        raise ValueError(f"{market}估值沒有資料")
    code = "證券代號" if market == "上市" else "股票代號"
    raw_date = payload["date"]
    result = {}
    for row in table["data"]:
        item = dict(zip(table["fields"], row, strict=True))
        year, quarter = item["財報年/季"].replace("Q", "/").split("/")[:2]  # 上市 115/3、上櫃 115Q3
        pe, close = _number(item["本益比"]) or None, _number(item.get("收盤價"))
        result[item[code].strip()] = {
            "pe_ratio": pe,
            # 還原交易所算本益比用的 EPS；上櫃表沒有收盤價，虧損沒有本益比，改走 trailing_eps()
            "eps": round(close / pe, 2) if pe and close else None,
            "pb_ratio": _number(item["股價淨值比"]) or None,
            "dividend_yield": _number(item["殖利率(%)"]),
            "dividend_year": int(item["股利年度"]) + 1911 if item["股利年度"] else None,
            "valuation_period": f"{int(year) + 1911}Q{quarter}",
            "valuation_date": f"{raw_date[:4]}-{raw_date[4:6]}-{raw_date[6:]}",
        }
    return result


@ttl_cache(seconds=21600)
def _companies(market: str) -> dict[str, tuple[int, int]]:
    code, shares, capital = COMPANY_FIELDS[market]
    result = {row[code].strip(): (int(row[shares]), int(row[capital])) for row in _fetch(COMPANY_URLS[market])}
    if not result:
        raise ValueError(f"{market}公司基本資料沒有資料")
    return result


def valuation(ticker: str, market: str) -> dict:
    """查無（例如 ETF）回空 dict。"""
    return _valuations(market).get(ticker, {})


def capital(ticker: str, market: str) -> tuple[int, int] | None:
    """(已發行普通股數, 實收資本額元)；查無（例如 ETF）回 None。"""
    return _companies(market).get(ticker)


@ttl_cache(seconds=21600)
def _parent_income(ticker: str) -> tuple[float, str] | None:
    """最近連續四季歸屬母公司淨利合計（元）與最後一季；不足或不連續回 None。"""
    today = market_db.now().date()
    try:
        records = fundamental.fetch_fundamentals(ticker, "income_statement", today - timedelta(days=550), today)["records"]
    except HTTPException as error:
        if error.status_code == 404:  # ETF 等沒有損益表
            return None
        raise
    quarters = {date.fromisoformat(r["date"]): r["value"] for r in records
                if r["type"] == "EquityAttributableToOwnersOfParent" and r["value"] is not None}
    latest = sorted(quarters)[-4:]
    index = [d.year * 4 + d.month // 3 for d in latest]
    if len(latest) < 4 or index != list(range(index[0], index[0] + 4)):
        return None
    return sum(quarters[d] for d in latest), f"{latest[-1].year}Q{latest[-1].month // 3}"


def trailing_eps(ticker: str, shares: int) -> tuple[float, str] | None:
    """(近四季 EPS, 最後一季)，交易所定義：最近四季稅後純益／發行股數。

    不加總四季 EPS：各季股數不同，配股後會高估（5314 加總 3.57 元，正確約 0.88 元）。
    """
    income = _parent_income(ticker)
    return (round(income[0] / shares, 2), income[1]) if income else None
