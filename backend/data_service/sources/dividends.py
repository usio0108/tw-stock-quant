"""股利紀錄：FinMind 的實際配發＋交易所已決議但還沒有除權息日的股利。"""
import csv
import io
import json
import logging
import re
import urllib.request
from datetime import date, timedelta

from fastapi import HTTPException

from backend.data import market_db
from backend.data.universe import security
from backend.data_service.cache import ttl_cache
from backend.data_service.sources.fundamental import fetch_fundamentals

logger = logging.getLogger("data_service.candles")  # handler 由 stock.py 接上

URLS = {"上市": "https://openapi.twse.com.tw/v1/opendata/t187ap45_L",
        "上櫃": "https://mopsfin.twse.com.tw/opendata/t187ap45_O.csv"}
_FINMIND_PARTS = {None: "年度", "前半年度": "上半年", "後半年度": "下半年"}


def _fetch(market: str) -> list[dict]:
    request = urllib.request.Request(URLS[market], headers={"User-Agent": "tw-stock-quant data-service"})
    with urllib.request.urlopen(request, timeout=20) as resp:
        text = resp.read().decode("utf-8-sig")
    return json.loads(text) if market == "上市" else list(csv.DictReader(io.StringIO(text)))


def _per_share(row: dict, word: str) -> float:
    """盈餘、法定公積、資本公積三個來源相加（元／股）。"""
    return round(sum(float(value or 0) for name, value in row.items()
                     if name.startswith("股東配發") and word in name and name.endswith("(元/股)")), 8)


@ttl_cache(seconds=21600)
def _decisions(market: str) -> dict[str, list[dict]]:
    table: dict[str, list[dict]] = {}
    for row in _fetch(market):
        cash, stock = _per_share(row, "現金"), _per_share(row, "配股")
        if not cash and not stock:  # 決議不分派
            continue
        table.setdefault(row["公司代號"].strip(), []).append({
            "period": f"{int(row['股利年度']) + 1911} {row['股利所屬年(季)度']}", "cash": cash, "stock": stock,
            "ex_cash_date": None, "ex_stock_date": None, "cash_payment_date": None,
            "status": row["決議（擬議）進度"].replace("<br>", "")})
    return table


def _period(label: str) -> str:
    """FinMind 的 '114年第2季'、'113年前半年度'、'112年' → 與官方相同的寫法；ETF 只有年份 '115'。"""
    if label.isdigit():
        return str(int(label) + 1911)
    match = re.fullmatch(r"(\d+)年(前半年度|後半年度|第[1-4]季)?", label)
    return f"{int(match[1]) + 1911} {_FINMIND_PARTS.get(match[2], match[2])}" if match else label


def _paid(ticker: str) -> list[dict]:
    today = market_db.now().date()
    try:
        # 迄日放到未來：已公告、還沒除息的紀錄也要拿到
        rows = fetch_fundamentals(ticker, "dividends", date(today.year - 5, 1, 1), today + timedelta(days=365))["records"]
    except HTTPException as error:
        if error.status_code == 404:  # 近五年沒有配發
            return []
        raise
    records = [{"period": _period(row["year"]),
                "cash": round(row["CashEarningsDistribution"] + row["CashStatutorySurplus"], 8),
                "stock": round(row["StockEarningsDistribution"] + row["StockStatutorySurplus"], 8),
                "ex_cash_date": row["CashExDividendTradingDate"] or None,
                "ex_stock_date": row["StockExDividendTradingDate"] or None,
                "cash_payment_date": row["CashDividendPaymentDate"] or None, "status": None} for row in rows]
    return [r for r in records if r["cash"] or r["stock"]]


def fetch_dividends(ticker: str) -> dict:
    """新到舊。兩邊金額不互相核對：官方是決議金額，FinMind 是除權息時依實際股數調整後的金額。"""
    failed = 0

    def attempt(source, *args):
        nonlocal failed
        try:
            return source(*args)
        except Exception as error:
            failed += 1
            logger.warning("%s: 股利來源 %s 失敗：%s", ticker, source.__name__, error)
            return None

    paid = attempt(_paid, ticker)
    decided = (attempt(_decisions, security(ticker)["market"]) or {}).get(ticker, [])
    if failed == 2:
        raise HTTPException(503, "股利來源暫時無法使用")
    known = {r["period"] for r in paid or []}
    # FinMind 失敗時不能說官方這幾筆「還沒有除權息日」，只是這次不知道，由 partial 告知
    pending = [r for r in decided if r["period"] not in known]
    records = sorted(paid or [], key=lambda r: max(r["ex_cash_date"] or "", r["ex_stock_date"] or ""), reverse=True)
    return {"records": sorted(pending, key=lambda r: r["period"], reverse=True) + records, "partial": failed > 0}
