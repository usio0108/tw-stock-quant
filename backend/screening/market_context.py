"""市場環境：多頭／盤整／空頭 → data/market.db 的 market_context。

python -m backend.screening.market_context
主要條件是加權指數在季線之上或之下，再數四個風險訊號；新狀態連續 3 天才切換。
這是風險提醒，不是漲跌預測；規則、試算與限制見 docs/reference/market-context.md。
"""
import json
import sys
import urllib.request
from contextlib import closing
from datetime import date, timedelta

import pandas as pd
import yfinance as yf

from backend.data import market_db
from backend.data.universe import stock_universe
from backend.data_service.sources import adjusted

SPAN = timedelta(days=363)  # Fugle 單次查詢須未滿一年
MA_DAYS, WINDOW, CONFIRM_DAYS = 60, 20, 3
FX_RISK, YIELD_RISK, BREADTH_RISK = 1.5, 0.3, 0.3  # 台幣貶值 %、殖利率上升百分點、站上季線比例
MIN_BREADTH_STOCKS = 0.5  # 當天可計算的股票不到一半就不算市場廣度
FOREIGN = "https://api.finmindtrade.com/api/v4/data?dataset=TaiwanStockTotalInstitutionalInvestors&start_date={}"
BULL, RANGE, BEAR = "多頭", "盤整", "空頭"


def _index(start: date, end: date) -> pd.Series:
    payload = adjusted._get(f"historical/candles/IX0001?from={start}&to={end}&timeframe=D&sort=asc&fields=close")
    if not payload or payload.get("symbol") != "IX0001":
        raise adjusted.SourceError("Fugle 沒有回傳加權指數")
    return pd.Series({row["date"]: float(row["close"]) for row in payload["data"]})


def _foreign(start: date) -> pd.Series:
    """外資每日買賣超（元），不含外資自營商。"""
    request = urllib.request.Request(FOREIGN.format(start), headers={"User-Agent": "tw-stock-quant market-context"})
    with urllib.request.urlopen(request, timeout=40) as resp:
        rows = json.loads(resp.read().decode("utf-8"))["data"]
    return pd.Series({row["date"]: row["buy"] - row["sell"] for row in rows if row["name"] == "Foreign_Investor"}, dtype=float)


def _yahoo(symbol: str) -> pd.Series:
    closes = yf.Ticker(symbol).history(period="1y")["Close"].dropna()
    if closes.empty:
        raise ValueError(f"Yahoo 沒有 {symbol} 的資料")
    return pd.Series(closes.values, index=[day.date().isoformat() for day in closes.index])


def _breadth(start: date) -> pd.Series:
    """每天站上自己季線的普通股比例；可計算的股票太少的日子留空。"""
    tickers = {stock["ticker"] for stock in stock_universe()}
    with closing(market_db.connect()) as conn:
        rows = pd.read_sql_query("SELECT ticker, trade_date, close_cents FROM daily_prices_adjusted WHERE trade_date >= ?",
                                 conn, params=(start.isoformat(),))
    closes = rows[rows["ticker"].isin(tickers)].pivot(index="trade_date", columns="ticker", values="close_cents")
    average = closes.rolling(MA_DAYS).mean()
    counted = (closes.notna() & average.notna()).sum(axis=1)
    return ((closes > average).sum(axis=1) / counted).where(counted >= len(tickers) * MIN_BREADTH_STOCKS)


def _align(series: pd.Series, days: pd.Index) -> pd.Series:
    """對齊台股交易日；對方休市時沿用前值，最多 5 天。"""
    return series.reindex(series.index.union(days)).ffill(limit=5).reindex(days)


def confirm(raw: list[str | None]) -> list[str | None]:
    """新狀態連續 CONFIRM_DAYS 天才切換；缺資料的日子不判定，也中斷連續。"""
    current, previous, run, states = next((state for state in raw if state), None), None, 0, []
    for state in raw:
        run = run + 1 if state == previous else 1
        previous = state
        if state and run >= CONFIRM_DAYS:
            current = state
        states.append(current if state else None)
    return states


def evaluate(index: pd.Series, foreign: pd.Series, usdtwd: pd.Series, us10y: pd.Series, breadth: pd.Series) -> pd.DataFrame:
    """各序列索引是 YYYY-MM-DD；回傳每個交易日的讀值、當天判定與確認後的狀態。"""
    days = index.index
    table = pd.DataFrame({
        "taiex": index, "ma60": index.rolling(MA_DAYS).mean(),
        "foreign_20d": foreign.reindex(days).rolling(WINDOW).sum(),
        "usdtwd_20d": _align(usdtwd, days).pct_change(WINDOW, fill_method=None) * 100,
        # 美股收盤晚於台股，當天只知道前一天的殖利率
        "us10y_20d": _align(us10y, days).diff(WINDOW).shift(1),
        "above_ma60": breadth.reindex(days)})
    risks = pd.DataFrame({"foreign": table["foreign_20d"] < 0, "usdtwd": table["usdtwd_20d"] > FX_RISK,
                          "us10y": table["us10y_20d"] > YIELD_RISK, "breadth": table["above_ma60"] < BREADTH_RISK}).sum(axis=1)
    table = table[table["ma60"].notna()]
    raw = []
    for day, row in table.iterrows():
        if row.isna().any():
            raw.append(None)
        elif row["taiex"] > row["ma60"]:
            raw.append(BULL if risks[day] <= 1 else RANGE)
        else:
            raw.append(BEAR if risks[day] >= 2 else RANGE)
    return table.assign(raw=raw, state=confirm(raw))


def update() -> dict:
    now = market_db.now()
    today = now.date()
    start = today - SPAN
    index = _index(start, today)
    index = index[index.index < today.isoformat()]  # 當日尚未收完
    table = evaluate(index, _foreign(start), _yahoo("TWD=X"), _yahoo("^TNX"), _breadth(start))
    if table.empty:
        raise ValueError("加權指數歷史不足，無法計算季線")
    if table["state"].isna().all():
        raise ValueError("有來源沒有給資料，整段都無法判定")
    columns = ["taiex", "ma60", "foreign_20d", "usdtwd_20d", "us10y_20d", "above_ma60"]
    rows = [(day, *(None if pd.isna(row[c]) else float(row[c]) for c in columns), row["raw"], row["state"], now.isoformat())
            for day, row in table.iterrows()]
    with closing(market_db.connect()) as conn, conn:
        conn.execute("DELETE FROM market_context")
        conn.executemany("INSERT INTO market_context VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
    return {"status": "ok", "as_of": rows[-1][0], "state": rows[-1][8], "days": len(rows)}


def latest() -> dict:
    """最近一個交易日的市場環境；沒算過時 as_of 是 None，資料不齊時 state 是 None。"""
    empty = {"as_of": None, "state": None, "since": None, "pending": None, "taiex": None, "ma60": None, "risks": []}
    if not market_db.DB_PATH.exists():
        return empty
    with closing(market_db.connect()) as conn:
        rows = conn.execute("SELECT trade_date, taiex, ma60, foreign_20d, usdtwd_20d, us10y_20d, above_ma60, raw_state, state"
                            " FROM market_context ORDER BY trade_date DESC").fetchall()
    if not rows:
        return empty
    day, taiex, ma60, foreign, usdtwd, us10y, above, raw, state = rows[0]
    since = day
    for row in rows:
        if row[8] != state:
            break
        since = row[0]
    return {"as_of": day, "state": state, "since": since if state else None, "pending": raw if state and raw != state else None,
            "taiex": taiex, "ma60": ma60, "risks": [
                {"id": "foreign", "value": foreign, "active": None if foreign is None else foreign < 0},
                {"id": "usdtwd", "value": usdtwd, "active": None if usdtwd is None else usdtwd > FX_RISK},
                {"id": "us10y", "value": us10y, "active": None if us10y is None else us10y > YIELD_RISK},
                {"id": "breadth", "value": above, "active": None if above is None else above < BREADTH_RISK}]}


def main() -> int:
    try:
        summary = update()
    except Exception as error:  # 任何來源失敗都保留上次結果
        summary = {"status": "error", "error": f"{type(error).__name__}: {error}"}
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if summary["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
