"""模擬交易引擎：交易時間每分鐘撮合委託、檢查停損；開盤前執行不需要 agent 的策略，收盤後結算。

python -m backend.paper.engine
還沒有帳戶時不發任何請求。重啟後從 paper.db 接著做；停機期間不事後補成交。
"""
import logging
import sqlite3
import time
from collections.abc import Callable
from contextlib import closing
from datetime import datetime
from typing import Literal

from backend.data import market_db
from backend.data_service.sources import adjusted
from backend.paper import db, rules, strategy, wake
from backend.paper.close import _dividends, after_close
from backend.paper.rules import Board, Quote, Security

INTERVAL = 60  # 秒
MAX_QUOTES = 20  # 每分鐘；Fugle 免費版 60 次，和看盤頁共用
EXPLAINED_GAP = 0.005  # 參考價與「前收減股利」的差距在這以內算一致（捨入）

logger = logging.getLogger("paper.engine")
Fetch = Callable[[str, bool], dict | None]
AUTOMATIC = {"benchmark": (strategy.benchmark, strategy.BENCHMARK), "rule": (strategy.rule, strategy.RULE)}


class _Quotes:
    """這一分鐘的報價；同一檔只抓一次，抓不到就當作沒有報價，不用舊的。"""

    def __init__(self, fetch: Fetch, today: str):
        self.fetch, self.today = fetch, today
        self.raw: dict[tuple[str, Board], dict | None] = {}
        self.errors: list[str] = []

    def day(self, ticker: str, board: Board) -> dict | None:
        """今天的報價原文；休市日來源會回上一個交易日，不能用。"""
        key = (ticker, board)
        if key not in self.raw:
            # shortcut: 超過上限的這一分鐘就不抓；帳戶或持股變多、常常超過時再改成輪流
            if len(self.raw) >= MAX_QUOTES:
                self.errors.append(f"一分鐘超過 {MAX_QUOTES} 個報價，部分委託延後")
                return None
            self.raw[key] = None
            try:
                payload = self.fetch(ticker, board == "odd")
                if payload and payload["date"] == self.today and payload["quoted_at"]:
                    self.raw[key] = payload
            except adjusted.SourceError as error:
                self.errors.append(f"{ticker} {error}")
        return self.raw[key]

    def live(self, ticker: str, board: Board) -> Quote | None:
        """可以拿來交易的報價：盤中、不是試撮、沒有暫停。"""
        raw = self.day(ticker, board)
        if raw is None or raw["trial"] or raw["halted"] or raw["closed"]:
            return None
        quoted_at = datetime.fromisoformat(raw["quoted_at"])
        if not rules.OPEN <= quoted_at.time() < rules.LAST_MATCH:
            return None
        return Quote(board, quoted_at, raw["bid"], raw["bid_size"], raw["ask"], raw["ask_size"], volume=raw["volume"])


class Engine:
    def __init__(self, conn: sqlite3.Connection, fetch: Fetch = adjusted.board_quote,
                 dividends: Callable[[str], list[dict]] = _dividends, reference: Callable[[str], dict | None] = adjusted.reference):
        self.conn, self.fetch, self.dividends, self.reference = conn, fetch, dividends, reference
        self.checked: dict[tuple[str, int, str], int] = {}  # (日期, 帳戶, 股票) → 今天除息的每股金額

    def tick(self, now: datetime) -> list[str]:
        """跑一分鐘；回傳錯誤訊息。"""
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        db.expire_orders(self.conn, now if now.time() >= rules.LAST_MATCH else day_start)
        if now.weekday() > 4 or not strategy.DECIDE_FROM <= now.time() < rules.LAST_MATCH:
            return []
        quotes = _Quotes(self.fetch, now.date().isoformat())
        errors: list[str] = []
        for row in self.conn.execute("SELECT id, name, kind, stop_loss, strategy_version FROM accounts WHERE active=1 ORDER BY id").fetchall():
            try:  # 一個帳戶出錯不影響其他帳戶
                self._account(row, quotes, now)
            except Exception as error:
                logger.exception("帳戶 %s", row["name"])
                errors.append(f"{row['name']} {type(error).__name__}: {error}")
        return errors + list(dict.fromkeys(quotes.errors))

    def _account(self, row: sqlite3.Row, quotes: _Quotes, now: datetime) -> None:
        account_id = row["id"]
        account = db.load_account(self.conn, account_id, now)
        if now.time() < rules.OPEN:
            self._decide(row, quotes, now)
            return
        ready = {ticker for ticker in account.positions
                 if ticker not in account.frozen and self._check_reference(account_id, ticker, quotes)}
        if row["stop_loss"] is not None:
            for ticker in sorted(ready):
                self._stop(account_id, account, ticker, row["stop_loss"], quotes, now)
        if ready == set(account.positions) - set(account.frozen):
            self._decide(row, quotes, now)
        for order in self.conn.execute("SELECT id, ticker, board FROM orders WHERE account_id=? AND status='pending' ORDER BY id",
                                       (account_id,)).fetchall():
            if order["ticker"] in account.positions and order["ticker"] not in ready:
                continue
            quote = quotes.live(order["ticker"], order["board"])
            if quote:
                db.fill_order(self.conn, order["id"], quote)
        if self._outdated(row):
            raise RuntimeError("策略已經換版，這個帳戶不再下新單；請停用後重新開戶")

    @staticmethod
    def _outdated(row: sqlite3.Row) -> bool:
        return row["kind"] in AUTOMATIC and AUTOMATIC[row["kind"]][1].version != row["strategy_version"]

    def _decide(self, row: sqlite3.Row, quotes: _Quotes, now: datetime) -> None:
        """自動執行的帳戶每天決策一次；開盤前就能做，不需要盤中報價。"""
        if row["kind"] not in AUTOMATIC or self._outdated(row):
            return
        kind: Literal["stock", "etf"] = "etf" if row["kind"] == "benchmark" else "stock"

        def opening(ticker: str) -> Security | None:
            try:
                data = self.reference(ticker)
            except adjusted.SourceError as error:
                quotes.errors.append(f"{ticker} {error}")
                return None
            return Security(kind, data["reference"], data["limit_up"], data["limit_down"]) if data and data["date"] == quotes.today else None

        with closing(market_db.connect()) as market:
            market.row_factory = sqlite3.Row
            AUTOMATIC[row["kind"]][0](self.conn, market, row["id"], db.load_account(self.conn, row["id"], now), opening, now)

    def _check_reference(self, account_id: int, ticker: str, quotes: _Quotes) -> bool:
        """每天第一次交易前，確認昨天到今天的價格基準沒有變，或能用現金股利解釋；否則凍結。"""
        key = (quotes.today, account_id, ticker)
        if key in self.checked:
            return True
        raw = quotes.day(ticker, "lot")
        if raw is None:
            return False
        before, reference = raw["previous_close"], raw["reference"]
        cash = 0
        if before != reference:
            records = self.dividends(ticker)
            cash = round(sum(r["cash"] for r in records if r["ex_cash_date"] == quotes.today) * 100)
            stock = any(r["stock"] and r["ex_stock_date"] == quotes.today for r in records)
            if stock or abs(before - cash - reference) > before * EXPLAINED_GAP:
                reason = "配股" if stock else f"參考價從 {before / 100:g} 變成 {reference / 100:g} 元，無法用現金股利解釋"
                db.freeze(self.conn, account_id, ticker, quotes.today, before - cash, reason)
                # 今天已經人工確認過的不會再凍結
                if ticker in db.load_account(self.conn, account_id, datetime.fromisoformat(f"{quotes.today}T09:00:00+08:00")).frozen:
                    return False
        self.checked = {k: v for k, v in self.checked.items() if k[0] == quotes.today} | {key: cash}
        return True

    def _stop(self, account_id: int, account: rules.Account, ticker: str, stop_loss: float, quotes: _Quotes, now: datetime) -> None:
        held = account.positions[ticker]
        if held.shares <= held.bought_today:
            return
        quote = quotes.live(ticker, "lot" if held.shares >= rules.LOT else "odd")
        if quote is None or quote.bid is None:
            return
        average = held.cost / held.shares
        # 今天的股利凌晨才入帳，先加回來，除息的下跌不算虧損
        value = quote.bid + self.checked[(quotes.today, account_id, ticker)]
        if value <= average * (1 - stop_loss):
            reason = f"停損：買價 {quote.bid / 100:g} 元，比平均成本 {average / 100:.2f} 元低 {1 - value / average:.1%}"
            if db.place_stop(self.conn, account_id, ticker, max(quote.bid * 9 // 10, 1), reason, now):
                logger.info("%s %s", ticker, reason)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    engine: Engine | None = None
    while True:
        begin = time.monotonic()
        try:
            if engine is None and db.DB_PATH.exists():
                engine = Engine(db.connect())
            if engine:
                errors = engine.tick(market_db.now()) + wake.run(engine.conn, market_db.now()) + after_close(engine.conn, market_db.now())
                db.beat(engine.conn, market_db.now(), "；".join(errors) or None)
                if errors:
                    logger.warning("；".join(errors))
        except Exception:
            logger.exception("引擎這一分鐘失敗，下一分鐘再試")
            if engine:
                with closing(engine.conn):
                    engine = None
        time.sleep(max(0.0, INTERVAL - (time.monotonic() - begin)))


if __name__ == "__main__":
    main()
