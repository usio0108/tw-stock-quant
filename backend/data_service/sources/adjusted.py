"""Fugle 還原日 K → data/market.db，日/週/月 K 的唯一來源。

一檔股票的庫存永遠只有單一還原基準：尾端對不上就整檔換掉，不新舊混寫。
"""
import json
import logging
import os
import threading
import urllib.error
import urllib.request
from collections.abc import Callable
from contextlib import closing
from datetime import date, datetime, timedelta
from decimal import Decimal
from http.client import HTTPException

from backend.data import market_db
from backend.data_service.cache import ttl_cache

logger = logging.getLogger("data_service.candles")  # handler 由 stock.py 接上

BASE_URL = "https://api.fugle.tw/marketdata/v1.0/stock/"
HISTORY_START = date(2008, 1, 1)  # Fugle 資料始於 2004-02，但 2008 年前的除權息都沒還原，不可用
MAX_SPAN = timedelta(days=364)  # 單次查詢須未滿一年
FIRST_SPAN = timedelta(days=363)
TAIL_ROWS = 5
CONFLICT_ATTEMPTS = 3
TAIL_TTL = timedelta(minutes=10)
EXPIRED = "1970-01-01T00:00:00+08:00"
PRICES = ("open", "high", "low", "close")

_locks: dict[str, threading.Lock] = {}  # 同一檔的讀寫串行，避免兩個請求交錯寫出混合基準


class _Conflict(Exception):
    """讀取之後，另一個程序（每日同步、回補、看盤頁）改了同一檔。"""


class SourceError(Exception):
    """Fugle 取不到可用資料；訊息可直接回給呼叫端（不含金鑰）。"""


def on_basis_change() -> None:
    """還原基準改變時呼叫；stock.py 換成清除 fetch_candles 快取（避免循環 import）。"""


def tick_size(price: float) -> float:
    """TWSE 股票最小跳動單位（簡化版，只用來判斷參考價是否對得上）。"""
    if price < 10:
        return 0.01
    if price < 50:
        return 0.05
    if price < 100:
        return 0.1
    if price < 500:
        return 0.5
    if price < 1000:
        return 1.0
    return 5.0


def _get(path: str) -> dict | None:
    """404（該區間或代碼沒有資料）回 None。"""
    key = os.environ.get("FUGLE_API_KEY", "").strip()
    if not key:
        raise SourceError("未設定 FUGLE_API_KEY，無法取得個股 K 線（見 .env.example）")
    request = urllib.request.Request(BASE_URL + path,
                                     headers={"X-API-KEY": key, "User-Agent": "tw-stock-quant data-service"})
    try:
        with urllib.request.urlopen(request, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise SourceError(f"Fugle 回應 HTTP {error.code}") from None
    except (OSError, ValueError, HTTPException) as error:
        # 只帶例外類型：http.client 的標頭錯誤訊息會含金鑰
        raise SourceError(f"Fugle 連線或回應異常：{type(error).__name__}") from None


def _price(value) -> float:
    cents = Decimal(str(value)) * 100
    if cents != cents.to_integral_value():
        raise ValueError(f"價格不是 0.01 的整數倍：{value!r}")
    return int(cents) / 100


def _fetch_range(ticker: str, start: date, end: date) -> list[dict]:
    rows: list[dict] = []
    while start <= end:
        chunk_end = min(end, start + MAX_SPAN)
        payload = _get(f"historical/candles/{ticker}?from={start}&to={chunk_end}"
                       "&timeframe=D&sort=asc&adjusted=true&fields=open,high,low,close,volume")
        if payload is not None:
            try:
                if payload["symbol"] != ticker or payload["adjusted"] is not True:
                    raise ValueError("代碼或還原旗標不符")
                previous = start - timedelta(days=1)
                for item in payload["data"]:
                    day = date.fromisoformat(item["date"])
                    if not previous < day <= chunk_end:
                        raise ValueError("日期超出區間或未遞增")
                    previous = day
                    if item["open"] is None:
                        # shortcut: 冷門股少數日子來源只缺開盤價，用收盤價代替（高低相同時就是正確值）；要精確再改用官方開盤價換算
                        logger.warning("%s %s 沒有開盤價，以收盤價代替", ticker, day)
                        item = {**item, "open": item["close"]}
                    rows.append({"time": day.isoformat(), **{k: _price(item[k]) for k in PRICES},
                                 "volume": int(item["volume"])})
            except (KeyError, TypeError, ValueError, ArithmeticError) as error:
                raise SourceError(f"Fugle 歷史回應格式異常：{ticker} {start}~{chunk_end}") from error
        start = chunk_end + timedelta(days=1)
    return rows


def _rows(ticker: str) -> list[dict]:
    with closing(market_db.connect()) as conn:
        found = conn.execute(
            "SELECT trade_date, open_cents, high_cents, low_cents, close_cents, volume_shares"
            " FROM daily_prices_adjusted WHERE ticker=? ORDER BY trade_date", (ticker,)).fetchall()
    return [{"time": day, "open": o / 100, "high": h / 100, "low": low / 100, "close": c / 100, "volume": v}
            for day, o, h, low, c, v in found]


State = tuple[str, str] | None  # adjusted_history 的 (covered_from, fetched_at)


def _state(ticker: str) -> State:
    with closing(market_db.connect()) as conn:
        return conn.execute("SELECT covered_from, fetched_at FROM adjusted_history WHERE ticker=?", (ticker,)).fetchone()


def _save(ticker: str, rows: list[dict], covered_from: date, fetched_at: str, seen: State, *, replace: bool = False) -> State:
    """K 棒與涵蓋狀態同一個 transaction，回傳新狀態。狀態和 seen 不同就不寫，否則舊結果會蓋掉別人剛補的歷史。"""
    with closing(market_db.connect()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT covered_from, fetched_at FROM adjusted_history WHERE ticker=?", (ticker,)).fetchone() != seen:
            raise _Conflict(ticker)
        if replace:
            conn.execute("DELETE FROM daily_prices_adjusted WHERE ticker=?", (ticker,))
        conn.executemany("INSERT OR REPLACE INTO daily_prices_adjusted VALUES (?,?,?,?,?,?,?)",
                         [(ticker, r["time"], *(round(r[k] * 100) for k in PRICES), r["volume"]) for r in rows])
        conn.execute("INSERT OR REPLACE INTO adjusted_history VALUES (?,?,?)",
                     (ticker, covered_from.isoformat(), fetched_at))
    return covered_from.isoformat(), fetched_at


def _check_tail(ticker: str, covered_from: date, now: datetime, seen: State) -> tuple[bool, str, State]:
    """補上尾端新資料；基準改變就整段重抓。回 (stale_adjust, source_status, 新狀態)。"""
    stored = _rows(ticker)
    overlap = stored[-TAIL_ROWS:]
    try:
        tail = _fetch_range(ticker, date.fromisoformat(overlap[0]["time"]), now.date())
    except SourceError as error:
        logger.warning("%s: 尾端更新失敗：%s", ticker, error)
        tail = []
    if not tail:
        return False, "cache_only", seen
    fetched = {r["time"]: r for r in tail}
    # 最新一根當初可能是暫定值，不拿來比
    if all(r["time"] in fetched and all(r[k] == fetched[r["time"]][k] for k in PRICES) for r in overlap[:-1]):
        return False, "fresh", _save(ticker, tail, covered_from, now.isoformat(), seen)
    logger.info("%s: 還原基準改變，整段重抓", ticker)
    on_basis_change()
    try:
        full = _fetch_range(ticker, covered_from, now.date())
        if not {r["time"] for r in stored} <= {r["time"] for r in full}:
            raise SourceError("重抓結果缺少已存日期")
    except SourceError as error:
        logger.warning("%s: 整段重抓失敗，保留舊基準庫存：%s", ticker, error)
        return True, "fresh", _save(ticker, [], covered_from, EXPIRED, seen)  # K 棒不動；下次請求一定再核對
    return False, "fresh", _save(ticker, full, covered_from, now.isoformat(), seen, replace=True)


def load(ticker: str, start: date | None) -> tuple[list[dict], bool, str]:
    """回 (全部庫存日 K, stale_adjust, source_status)，保證涵蓋 start 起（None＝全部歷史）。"""
    return _retry(ticker, lambda: _load(ticker, max(start or HISTORY_START, HISTORY_START)))


def _retry[T](ticker: str, work: Callable[[], T]) -> T:
    """同程序用鎖串行；別的程序同時改了同一檔就從頭重做。"""
    with _locks.setdefault(ticker, threading.Lock()):
        for _ in range(CONFLICT_ATTEMPTS):
            try:
                return work()
            except _Conflict:
                logger.info("%s: 另一個程序剛更新過，重做一次", ticker)
        raise SourceError(f"{ticker} 正在被其他程序更新，請稍後再試")


def _load(ticker: str, start: date) -> tuple[list[dict], bool, str]:
    now = market_db.now()
    stale, status = False, "fresh"
    state = _state(ticker)
    if state is None:
        covered_from = now.date() - FIRST_SPAN
        rows = _fetch_range(ticker, covered_from, now.date())
        if not rows:
            return [], stale, status
        state = _save(ticker, rows, covered_from, now.isoformat(), state)
    else:
        covered_from = date.fromisoformat(state[0])
        # 往回補之前一定先核對尾端，否則舊基準的庫存會接上新基準的區塊
        if start < covered_from or now - datetime.fromisoformat(state[1]) > TAIL_TTL:
            stale, status, state = _check_tail(ticker, covered_from, now, state)

    if start < covered_from and (stale or status != "fresh"):
        raise SourceError(f"{ticker} 歷史資料更新失敗，無法提供 {start} 起的完整區間")
    while start < covered_from:
        end = covered_from - timedelta(days=1)
        covered_from = max(HISTORY_START, end - MAX_SPAN)
        rows = _fetch_range(ticker, covered_from, end)
        if not rows:
            # shortcut: 整年停牌的股票會漏掉更早歷史，遇到實例再改成連續多個空區塊才停
            covered_from = HISTORY_START
        state = _save(ticker, rows, covered_from, now.isoformat(), state)
    return _rows(ticker), stale, status


def refetch(ticker: str) -> int:
    """已涵蓋的區間整段重抓並替換；回傳用掉的請求數。重抓結果少了任何已存日期就不動。"""
    return _retry(ticker, lambda: _refetch(ticker))


def _refetch(ticker: str) -> int:
    state = _state(ticker)
    if state is None:
        raise SourceError("沒有已存的歷史")
    now = market_db.now()
    covered_from = date.fromisoformat(state[0])
    full = _fetch_range(ticker, covered_from, now.date())
    if not {r["time"] for r in _rows(ticker)} <= {r["time"] for r in full}:
        raise SourceError("重抓結果缺少已存日期")
    _save(ticker, full, covered_from, now.isoformat(), state, replace=True)
    on_basis_change()
    return (now.date() - covered_from).days // (MAX_SPAN.days + 1) + 1


def quoted_at(payload: dict) -> str | None:
    """來源報價時間（微秒）→ 台北時間 ISO 字串。"""
    updated = payload.get("lastUpdated")
    return datetime.fromtimestamp(updated / 1e6, market_db.now().tzinfo).isoformat(timespec="seconds") if updated else None


def _book(payload: dict) -> dict:
    """五檔；空的一側代表沒有掛單（例如漲停鎖住時沒有委賣）。數量單位是張。"""
    return {
        # 價格 0 是市價委託，不是零元
        **{side: [{"price": _price(level["price"]) or None, "volume": int(level["size"])}
                  for level in payload.get(side) or []] for side in ("asks", "bids")},
        "quoted_at": quoted_at(payload),
        "is_trial": payload.get("isTrial") is True,
        "is_close": payload.get("isClose") is True,
    }


@ttl_cache(seconds=30)
def quote(ticker: str) -> dict | None:
    """即時報價 → {date, reference, bar, book}；bar 在今日無成交時為 None，查無代碼回 None。"""
    payload = _get(f"intraday/quote/{ticker}")
    if payload is None:
        return None
    try:
        if payload["symbol"] != ticker:
            raise ValueError("代碼不符")
        bar = None
        if "openPrice" in payload:
            bar = {key: _price(payload[f"{key}Price"]) for key in PRICES}
            # 假設一張 1000 股、只含盤中整股；歷史資料有當日列後就換成全日股數
            bar["volume"] = int(payload["total"]["tradeVolume"]) * 1000
        return {"date": date.fromisoformat(payload["date"]).isoformat(),
                "reference": _price(payload["referencePrice"]), "bar": bar, "book": _book(payload)}
    except (KeyError, TypeError, ValueError, ArithmeticError) as error:
        raise SourceError(f"Fugle 報價回應格式異常：{ticker}") from error


@ttl_cache(seconds=300)
def ticker_info(symbol: str) -> dict | None:
    """當日個股／指數基本資料原文（參考價、漲跌停價），供漲跌停與分時平盤線共用。"""
    return _get(f"intraday/ticker/{symbol}")


def limits(ticker: str) -> dict:
    """交易所當日漲跌停價；limit_date 是該限制適用的交易日，假日會是上一個交易日。"""
    payload = ticker_info(ticker)
    try:
        if payload is None or payload["symbol"] != ticker:
            raise ValueError("查無資料或代碼不符")
        up, down = _price(payload["limitUpPrice"]), _price(payload["limitDownPrice"])
        # 來源用 99999.95（或 9999.95）／0.01 表示無漲跌幅限制，例如含海外成分的 ETF
        unlimited = up >= 9999 and down <= 0.01
        if not unlimited and not 0.01 < down <= up < 99999:
            raise ValueError("漲跌停價不合理")
        return {"limit_up": None if unlimited else up, "limit_down": None if unlimited else down,
                "no_price_limit": unlimited, "limit_date": date.fromisoformat(payload["date"]).isoformat()}
    except (KeyError, TypeError, ValueError, ArithmeticError) as error:
        raise SourceError(f"Fugle 漲跌停回應格式異常：{ticker}") from error


@ttl_cache(seconds=1800)
def stats(ticker: str) -> dict | None:
    """最近交易日收盤與 52 週高低（都是未還原價，盤中高低）；查無代碼回 None。"""
    payload = _get(f"historical/stats/{ticker}")
    if payload is None:
        return None
    try:
        if payload["symbol"] != ticker:
            raise ValueError("代碼不符")
        return {"date": date.fromisoformat(payload["date"]).isoformat(), "close": _price(payload["closePrice"]),
                "week52_high": _price(payload["week52High"]), "week52_low": _price(payload["week52Low"])}
    except (KeyError, TypeError, ValueError, ArithmeticError) as error:
        raise SourceError(f"Fugle 統計回應格式異常：{ticker}") from error


def with_today(rows: list[dict], quote: dict | None) -> tuple[list[dict], str]:
    """歷史還沒有今天時用報價補今日 K 棒。回 (rows, source_status)。"""
    if quote is None:
        return rows, "cache_only"
    if not rows or quote["date"] <= rows[-1]["time"] or quote["bar"] is None:
        return rows, "fresh"
    # 參考價對不上最後收盤＝歷史尚未還原（或缺一天），接上去會混基準
    if round(abs(quote["reference"] - rows[-1]["close"]), 2) > tick_size(quote["reference"]):
        return rows, "cache_only"
    return [*rows, {"time": quote["date"], **quote["bar"]}], "fresh"


def aggregate(rows: list[dict], interval: str) -> list[dict]:
    """日 K → 週 K（標週一）／月 K（標 1 號）；其他週期原樣回傳。"""
    if interval not in ("1wk", "1mo"):
        return rows
    bars: dict[date, dict] = {}
    for row in rows:
        day = date.fromisoformat(row["time"])
        label = day - timedelta(days=day.weekday()) if interval == "1wk" else day.replace(day=1)
        bar = bars.get(label)
        if bar is None:
            bars[label] = {**row, "time": label.isoformat()}
        else:
            bar["high"] = max(bar["high"], row["high"])
            bar["low"] = min(bar["low"], row["low"])
            bar["close"] = row["close"]
            bar["volume"] += row["volume"]
    return list(bars.values())


def reference(ticker: str) -> dict | None:
    """開盤前就有的當日參考價與漲跌停（0.01 元整數）；date 是適用的交易日。查無代碼回 None。"""
    payload = ticker_info(ticker)
    if payload is None:
        return None
    cap = limits(ticker)
    try:
        return {"date": cap["limit_date"], "reference": round(_price(payload["referencePrice"]) * 100),
                **{key: None if cap[key] is None else round(cap[key] * 100) for key in ("limit_up", "limit_down")}}
    except (KeyError, TypeError, ValueError, ArithmeticError) as error:
        raise SourceError(f"Fugle 參考價回應格式異常：{ticker}") from error


def snapshot(symbol: str) -> dict | None:
    """盤中觀察用的報價，個股與指數都能用；不快取。今天還沒成交時價格是 None，volume 單位是股。"""
    payload = _get(f"intraday/quote/{symbol}")
    if payload is None:
        return None
    try:
        if payload["symbol"] != symbol:
            raise ValueError("代碼不符")
        reference = payload.get("referencePrice") or payload["previousClose"]
        last, total = payload.get("closePrice"), payload.get("total") or {}
        best = {side: levels[0]["price"] or None if (levels := payload.get(side)) else None for side in ("bids", "asks")}
        return {"name": payload["name"], "date": date.fromisoformat(payload["date"]).isoformat(), "quoted_at": quoted_at(payload),
                "reference": reference, "last": last, "change_pct": round((last / reference - 1) * 100, 2) if last else None,
                "open": payload.get("openPrice"), "high": payload.get("highPrice"), "low": payload.get("lowPrice"),
                "average": payload.get("avgPrice"), "volume": int(total.get("tradeVolume") or 0) * 1000,
                "volume_at_bid": int(total.get("tradeVolumeAtBid") or 0) * 1000, "volume_at_ask": int(total.get("tradeVolumeAtAsk") or 0) * 1000,
                "bid": best["bids"], "ask": best["asks"], "trial": payload.get("isTrial") is True,
                "halted": bool((payload.get("tradingHalt") or {}).get("isHalted"))}
    except (KeyError, TypeError, ValueError, ArithmeticError) as error:
        raise SourceError(f"Fugle 報價回應格式異常：{symbol}") from error


def board_quote(ticker: str, odd: bool) -> dict | None:
    """模擬交易用的最佳一檔，整股與零股分開；不快取，撮合要用送單之後的報價。金額是 0.01 元整數，數量單位是股。"""
    payload = _get(f"intraday/quote/{ticker}{'?type=oddlot' if odd else ''}")
    if payload is None:
        return None

    def best(side: str) -> tuple[int | None, int]:
        level = next(iter(payload.get(side) or []), None)
        # 價格 0 是市價委託，沒有可用的價格
        return (round(_price(level["price"]) * 100) or None, int(level["size"]) * (1 if odd else 1000)) if level else (None, 0)

    try:
        if payload["symbol"] != ticker or (payload["type"] == "ODDLOT") != odd:
            raise ValueError("代碼或盤別不符")
        (bid, bid_size), (ask, ask_size) = best("bids"), best("asks")
        return {"date": date.fromisoformat(payload["date"]).isoformat(), "quoted_at": quoted_at(payload),
                "bid": bid, "bid_size": bid_size, "ask": ask, "ask_size": ask_size,
                "reference": round(_price(payload["referencePrice"]) * 100),
                "previous_close": round(_price(payload["previousClose"]) * 100),
                "volume": int((payload.get("total") or {}).get("tradeVolume") or 0) * (1 if odd else 1000),
                "trial": payload.get("isTrial") is True, "closed": payload.get("isClose") is True,
                "halted": bool((payload.get("tradingHalt") or {}).get("isHalted"))}
    except (KeyError, TypeError, ValueError, ArithmeticError) as error:
        raise SourceError(f"Fugle 報價回應格式異常：{ticker}") from error
