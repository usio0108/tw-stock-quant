"""不需要 agent 的帳戶怎麼下單：benchmark 只買賣 0050，rule 照我們設計的投資策略。"""
import sqlite3
from collections.abc import Callable
from datetime import datetime, time, timedelta

from backend.data_service.sources.adjusted import EXPIRED
from backend.paper import db, rules
from backend.paper.rules import Account, Intent, Rejected, Security, Strategy

BENCHMARK = Strategy(
    "0050-60ma-v1",
    "前一天收盤高於季線（60 日均線）2% 以上，隔天開盤前掛單，把現金全部買進 0050；限價是參考價加 2%，開盤漲超過就不追。",
    "前一天收盤低於季線 2% 以上，隔天開盤就全部賣出，等下次站上再買。")
BENCHMARK_DAYS, BENCHMARK_BAND = 60, 0.02  # 緩衝避免在季線附近來回買賣
RULE = Strategy(
    "both-lists-v1",
    "每天開盤前從技術面與基本面都合格的名單挑股票，技術分數高的先買，同分時成交值大的先買。每檔最多用總資產的 20%；限價是參考價加 2%，開盤漲超過就不追。名單是空的就不買，已經持有的不加碼。",
    "前一天收盤跌破 20 日均線，隔天開盤就賣出。",
    max_weight=0.20, stop_loss=0.07)
DECIDE_FROM = time(8, 45)  # 開盤前掛好單；來源還沒換成當天的資料時每分鐘重試，過了開盤也會補做
MIN_WEIGHT = 0.10  # 剩下的現金不到總資產一成就不買，太小的部位沒有意義
MAX_CANDIDATES = 10  # 每天最多查幾檔的參考價，留額度給撮合
MAX_DATA_AGE = timedelta(days=12)  # 連假最長約 12 天；更舊的名單或收盤價代表同步壞了
SLACK = 1.02  # 買進限價比參考價高多少；成交價仍是當時的賣價

Opening = Callable[[str], Security | None]  # 今天的參考價與漲跌停；休市或來源還沒更新時是 None


def _limit(security: Security) -> int:
    raised = min(int(security.price * SLACK), security.limit_up or security.price * 2)
    return raised - raised % rules.tick(raised, security.kind)


def _floor(security: Security) -> int:
    """賣出掛跌停價，等於開盤時照當時的買價賣；鎖跌停時掛著等。"""
    return security.limit_down or 1


def _closes(market: sqlite3.Connection, ticker: str, today: str, days: int) -> list[int]:
    """今天以前最近幾天的還原收盤，新到舊；天數不足、太舊或還原價待更新時回空清單。"""
    if market.execute("SELECT 1 FROM adjusted_history WHERE ticker=? AND fetched_at=?", (ticker, EXPIRED)).fetchone():
        return []
    rows = market.execute("SELECT trade_date, close_cents FROM daily_prices_adjusted WHERE ticker=? AND trade_date<?"
                          " ORDER BY trade_date DESC LIMIT ?", (ticker, today, days)).fetchall()
    if len(rows) < days or datetime.fromisoformat(today) - datetime.fromisoformat(rows[0][0]) > MAX_DATA_AGE:
        return []
    return [row[1] for row in rows]


def benchmark(conn: sqlite3.Connection, market: sqlite3.Connection, account_id: int, account: Account, opening: Opening,
              now: datetime) -> dict | None:
    """0050 季線擇時，每天決策一次；沒有動作也留一筆紀錄。"""
    ticker, today = rules.BENCHMARK, now.date().isoformat()
    key = f"benchmark:{today}"
    if (now.time() < DECIDE_FROM or account.pending or ticker in account.frozen
            or conn.execute("SELECT 1 FROM decisions WHERE account_id=? AND request_key=?", (account_id, key)).fetchone()):
        return None
    security = opening(ticker)
    if security is None:
        return None
    closes, held = _closes(market, ticker, today, BENCHMARK_DAYS), account.positions.get(ticker)
    intents: list[Intent] = []
    if not closes:
        summary = "0050 的歷史收盤還沒更新，今天維持原樣"
    else:
        average = sum(closes) / len(closes)
        gap = closes[0] / average - 1
        where = f"0050 收盤比季線{'高' if gap >= 0 else '低'} {abs(gap):.1%}"
        limit = _limit(security)
        if held and gap < -BENCHMARK_BAND:
            summary = f"{where}，全部賣出"
            intents = [Intent(ticker, "sell", _floor(security), where)]
        elif (held or gap > BENCHMARK_BAND) and rules.buy_shares(account.cash, limit, account.fees, fill_up=True):
            summary = f"{where}，用現金買進"
            weight = account.cash / (account.cash + (held.shares * security.price if held else 0))
            intents = [Intent(ticker, "buy", limit, where, weight=weight)]
        else:
            summary = f"{where}，{'繼續持有' if held else '還沒站上季線 2%，先不買'}"
    return db.submit_decision(conn, account_id, key, summary, intents, {ticker: security}, now)


def _candidates(market: sqlite3.Connection, today: str) -> tuple[str | None, list[sqlite3.Row]]:
    """(名單日期, 兩面都合格的股票)；名單太舊時日期是 None。"""
    as_of = market.execute("SELECT MAX(as_of) FROM technical_scan").fetchone()[0]
    if as_of is None or datetime.fromisoformat(today) - datetime.fromisoformat(as_of) > MAX_DATA_AGE:
        return None, []
    return as_of, market.execute(
        "SELECT t.ticker, t.score FROM technical_scan t JOIN fundamental_scan f ON f.ticker = t.ticker"
        " WHERE t.passed = 1 AND f.status = 'passed' ORDER BY t.score DESC, t.close_cents * t.volume_shares DESC, t.ticker").fetchall()


def _below_sma20(market: sqlite3.Connection, ticker: str, today: str) -> tuple[float, float] | None:
    """最近一次收盤跌破 20 日均線時回 (收盤, 均線)；資料不足時不判斷，仍有停損保護。"""
    closes = _closes(market, ticker, today, 20)
    average = sum(closes) / 20
    return (closes[0] / 100, average / 100) if closes and closes[0] < average else None


def rule(conn: sqlite3.Connection, market: sqlite3.Connection, account_id: int, account: Account, opening: Opening, now: datetime) -> dict | None:
    """每天決策一次：先賣跌破均線的，再用現有現金買名單上的股票。沒有動作也留一筆紀錄。"""
    today = now.date().isoformat()
    key = f"rule:{today}"
    if (now.time() < DECIDE_FROM
            or conn.execute("SELECT 1 FROM decisions WHERE account_id=? AND request_key=?", (account_id, key)).fetchone()
            or opening(rules.BENCHMARK) is None):  # 休市或來源還沒更新，下一分鐘再試
        return None
    prices: dict[str, Security] = {}
    for ticker in account.positions:
        if ticker in account.frozen:
            prices[ticker] = Security("stock", account.frozen[ticker], None, None)
        elif security := opening(ticker):
            prices[ticker] = security
        else:
            return None

    intents: list[Intent] = []
    skipped: list[str] = []

    def add(intent: Intent) -> None:
        """先試算；不符合規則就跳過這一筆並記下原因，不讓整個決策被拒。"""
        try:
            account.pending.extend(rules.plan(intent, account, prices, now))
        except Rejected as error:
            skipped.append(f"{intent.ticker} {error}")
        else:
            intents.append(intent)

    held = set(account.positions)
    for ticker in sorted(held - account.frozen.keys()):
        if broken := _below_sma20(market, ticker, today):
            add(Intent(ticker, "sell", _floor(prices[ticker]), f"收盤 {broken[0]:g} 元跌破 20 日均線 {broken[1]:.2f} 元"))
    as_of, listed = _candidates(market, today)
    equity = account.cash + sum(p.shares * prices[ticker].price for ticker, p in account.positions.items())
    for row in [row for row in listed if row["ticker"] not in held][:MAX_CANDIDATES]:
        weight = min(RULE.max_weight or 1, (account.cash - account.reserved()) / equity)
        if weight < MIN_WEIGHT:
            skipped.append(f"{row['ticker']} 起現金不足一成，不再買")
            break
        ticker = row["ticker"]
        security = opening(ticker)
        if security:
            prices[ticker] = security
            add(Intent(ticker, "buy", _limit(security), f"技術面與基本面都合格，技術分數 {row['score']}", weight=weight))
        elif now.time() < rules.OPEN:
            return None  # 離開盤還有時間，下一分鐘整批重來
        else:
            skipped.append(f"{ticker} 抓不到今天的參考價")
    sells = sum(intent.side == "sell" for intent in intents)
    state = "選股名單太舊或還沒產生，今天不買新股票" if as_of is None else f"{as_of} 的名單有 {len(listed)} 檔兩面都合格"
    return db.submit_decision(conn, account_id, key, f"{state}；賣出 {sells} 檔，買進 {len(intents) - sells} 檔"
                              + (f"。跳過：{'；'.join(skipped)}" if skipped else ""), intents, prices, now)
