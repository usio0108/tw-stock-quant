"""模擬交易規則：股數換算、費用、限價、成交與風險檢查。純函式，不碰資料庫與網路。

金額一律是 0.01 元整數（cents），費率是百萬分之幾（ppm）。規則說明見 docs/reference/paper-trading.md。
"""
from dataclasses import dataclass, field
from datetime import datetime, time
from typing import Literal

Side = Literal["buy", "sell"]
Board = Literal["lot", "odd"]  # 整股／零股，各有自己的報價

LOT = 1000
OPEN, LAST_MATCH = time(9, 0), time(13, 25)  # 13:25 起是收盤集合競價，不模擬
TAX_PPM = {"stock": 3000, "etf": 1000}
BENCHMARK = "0050"  # benchmark 帳戶唯一能買的標的
MAX_ODD_TICKERS = 1  # 整張不限檔數，零股最多一檔
_TICKS = {"stock": ((1000, 1), (5000, 5), (10000, 10), (50000, 50), (100000, 100), (None, 500)),
          "etf": ((5000, 1), (None, 5))}


class Rejected(Exception):
    """委託不符合規則；訊息會直接給 agent 看。"""


@dataclass(frozen=True)
class Fees:
    ppm: int = 1425
    minimum: int = 100

    def commission(self, amount: int) -> int:
        """捨去到元，不足最低額收最低額。"""
        return max(self.minimum, _whole_dollars(amount * self.ppm)) if amount else 0


@dataclass(frozen=True)
class Strategy:
    """每個帳戶自己的交易策略；開戶後不改，要改就開新帳戶。"""
    version: str  # 模型、提示詞或規則的版本
    buy_logic: str
    sell_logic: str
    max_weight: float | None = None  # 單股占總資產上限；None＝不設上限
    stop_loss: float | None = None  # 跌破平均成本多少由引擎賣出；None＝由策略自己決定何時賣

    def __post_init__(self) -> None:
        if not (self.version.strip() and self.buy_logic.strip() and self.sell_logic.strip()):
            raise ValueError("策略要寫版本、買進邏輯與賣出邏輯")
        for value in (self.max_weight, self.stop_loss):
            if value is not None and not 0 < value <= 1:
                raise ValueError("單股上限與停損要在 0 到 1 之間")


@dataclass(frozen=True)
class Security:
    """送單當下的市場資料；limit_up／limit_down 是 None 代表沒有漲跌幅限制。"""
    kind: Literal["stock", "etf"]
    price: int
    limit_up: int | None
    limit_down: int | None


@dataclass(frozen=True)
class Intent:
    """agent 想做的事。買進給資金比例，賣出給股數（None＝全部可賣的）；走整股或零股由 plan 決定。"""
    ticker: str
    side: Side
    limit: int
    reason: str
    weight: float | None = None
    shares: int | None = None


@dataclass(frozen=True)
class Order:
    ticker: str
    side: Side
    board: Board
    shares: int
    limit: int
    tax_ppm: int
    submitted_at: datetime
    filled: int = 0
    filled_amount: int = 0
    charged: int = 0  # 這張委託已經收過的手續費

    @property
    def remaining(self) -> int:
        return self.shares - self.filled


@dataclass(frozen=True)
class Quote:
    """最佳一檔；size 單位是股。沒有掛單或只有市價委託時 price 是 None。"""
    board: Board
    quoted_at: datetime
    bid: int | None
    bid_size: int
    ask: int | None
    ask_size: int
    trial: bool = False
    halted: bool = False
    volume: int = 0  # 今天到目前為止的真實成交股數


@dataclass(frozen=True)
class Fill:
    shares: int
    price: int
    fee: int
    tax: int

    @property
    def amount(self) -> int:
        return self.shares * self.price


@dataclass
class Position:
    shares: int = 0
    cost: int = 0  # 含買進手續費
    bought_today: int = 0


@dataclass
class Account:
    kind: str
    fees: Fees
    cash: int
    positions: dict[str, Position] = field(default_factory=dict)
    pending: list[Order] = field(default_factory=list)
    frozen: dict[str, int] = field(default_factory=dict)  # 股本變動待確認的持股 → 凍結時的估價
    max_weight: float | None = None

    def reserved(self, ticker: str | None = None) -> int:
        return sum(reserve(order, self.fees) for order in self.pending
                   if order.side == "buy" and ticker in (None, order.ticker))

    def odd_tickers(self) -> set[str]:
        """持有零股或正在買零股的股票。"""
        return ({ticker for ticker, held in self.positions.items() if held.shares % LOT}
                | {order.ticker for order in self.pending if order.side == "buy" and order.board == "odd"})

    def sellable(self, ticker: str) -> int:
        """當天買進的不能當天賣；已經掛賣的不能重複賣。"""
        held = self.positions.get(ticker, Position())
        selling = sum(o.remaining for o in self.pending if o.side == "sell" and o.ticker == ticker)
        return held.shares - held.bought_today - selling


def _whole_dollars(cents_ppm: int) -> int:
    return cents_ppm // 100_000_000 * 100


def phase(now: datetime) -> Literal["preopen", "intraday"]:
    if now.time() < OPEN:
        return "preopen"
    if now.time() < LAST_MATCH:
        return "intraday"
    raise Rejected("今天的交易時間已結束")


def buy_shares(budget: int, limit: int, fees: Fees, fill_up: bool = False) -> int:
    """買得起一張就只買整張，否則買零股；含手續費不超過預算。fill_up 連剩下的錢也買零股（基準帳戶要買滿）。"""
    shares = budget // limit
    while shares and shares * limit + fees.commission(shares * limit) > budget:
        shares -= 1
    return shares if fill_up or shares < LOT else shares // LOT * LOT


def split(shares: int) -> list[tuple[Board, int]]:
    parts: list[tuple[Board, int]] = [("lot", shares // LOT * LOT), ("odd", shares % LOT)]
    return [part for part in parts if part[1]]


def reserve(order: Order, fees: Fees) -> int:
    """買單還沒成交的部分最多要用多少現金。"""
    rest = order.remaining * order.limit
    return rest + fees.commission(order.filled_amount + rest) - order.charged


def tick(price: int, kind: str) -> int:
    return next(size for top, size in _TICKS[kind] if top is None or price < top)


def check_limit(limit: int, security: Security) -> None:
    if limit <= 0:
        raise Rejected("限價必須大於 0")
    step = tick(limit, security.kind)
    if limit % step:
        raise Rejected(f"限價 {limit / 100:g} 不符合跳動單位 {step / 100:g}")
    if security.limit_up is not None and limit > security.limit_up:
        raise Rejected(f"限價高於漲停價 {security.limit_up / 100:g}")
    if security.limit_down is not None and limit < security.limit_down:
        raise Rejected(f"限價低於跌停價 {security.limit_down / 100:g}")


def plan(intent: Intent, account: Account, market: dict[str, Security], now: datetime) -> list[Order]:
    """把意圖換成委託；不符合規則就丟 Rejected。"""
    security = market.get(intent.ticker)
    if security is None:
        raise Rejected(f"沒有 {intent.ticker} 的市場資料")
    if intent.ticker in account.frozen:
        raise Rejected(f"{intent.ticker} 股本變動待人工確認，暫停買賣")
    if not intent.reason.strip():
        raise Rejected("每筆委託都要寫理由")
    check_limit(intent.limit, security)
    if intent.side == "buy":
        parts = split(_plan_buy(intent, account, market))
    else:
        parts = split(_plan_sell(intent, account))
    return [Order(intent.ticker, intent.side, board, shares, intent.limit, TAX_PPM[security.kind], now)
            for board, shares in parts]


def _plan_buy(intent: Intent, account: Account, market: dict[str, Security]) -> int:
    ticker, benchmark = intent.ticker, account.kind == "benchmark"
    if intent.weight is None or not 0 < intent.weight <= 1:
        raise Rejected("買進要給 0 到 1 之間的資金比例")
    if benchmark and ticker != BENCHMARK:
        raise Rejected(f"這個帳戶只能買 {BENCHMARK}")
    if market[ticker].kind != "stock" and not benchmark:
        raise Rejected("只能買普通股")
    missing = [held for held in account.positions if held not in market]
    if missing:
        raise Rejected(f"缺少持股現價，算不出總資產：{'、'.join(missing)}")
    equity = account.cash + sum(p.shares * market[held].price for held, p in account.positions.items())
    budget = int(equity * intent.weight)
    if account.max_weight is not None:
        used = account.positions.get(ticker, Position()).shares * market[ticker].price + account.reserved(ticker)
        room = int(equity * account.max_weight) - used
        if budget > room:
            raise Rejected(f"{ticker} 超過單股上限 {account.max_weight:.0%}，最多還能買 {max(room, 0) / 100:g} 元")
    available = account.cash - account.reserved()
    if budget > available:
        raise Rejected(f"現金不足，可用 {available / 100:g} 元")
    shares = buy_shares(budget, intent.limit, account.fees, fill_up=benchmark)
    if not shares:
        raise Rejected(f"預算 {budget / 100:g} 元連 1 股都買不起")
    if shares < LOT and not benchmark:
        others = account.odd_tickers() - {ticker}
        if len(others) >= MAX_ODD_TICKERS:
            raise Rejected(f"零股最多 {MAX_ODD_TICKERS} 檔，目前已有 {'、'.join(sorted(others))}；要買 {ticker} 請提高比例買整張")
    return shares


def _plan_sell(intent: Intent, account: Account) -> int:
    sellable = account.sellable(intent.ticker)
    shares = sellable if intent.shares is None else intent.shares
    if shares <= 0 or shares > sellable:
        raise Rejected(f"{intent.ticker} 目前可賣 {sellable} 股；當天買進的不能當天賣")
    return shares


def still_taken(fills: list[tuple[int, int]], volume: int) -> int:
    """掛單上還有多少是我們先前「買走」、但真實市場還沒消化的股數。

    模擬成交不會讓真的掛單變少，下一分鐘看到的可能是同一批。之後的真實成交量才代表掛單換過了。
    fills 是同一價位先前的（股數, 當時累計成交量），舊到新。
    """
    taken = last = 0
    for shares, at in [*fills, (0, volume)]:
        taken = max(0, taken - (at - last)) + shares
        last = at
    return taken


def match(order: Order, quote: Quote, fees: Fees, taken: int = 0) -> Fill | None:
    """這次報價能成交多少；不能成交回 None。taken 是掛單裡先前已經算過的股數。"""
    # shortcut: 只用最佳一檔，且不同帳戶不互相扣掛單量；單筆金額變大、會吃掉好幾檔時再改
    if (quote.board != order.board or quote.trial or quote.halted or quote.quoted_at <= order.submitted_at
            or quote.quoted_at.date() != order.submitted_at.date()
            or not OPEN <= quote.quoted_at.time() < LAST_MATCH):
        return None
    price, size = (quote.ask, quote.ask_size) if order.side == "buy" else (quote.bid, quote.bid_size)
    if price is None or (price > order.limit if order.side == "buy" else price < order.limit):
        return None
    shares = min(order.remaining, size - taken)
    if shares <= 0:
        return None
    # 分批成交仍是同一張委託：費用按累計金額算，最低手續費只收一次
    total = order.filled_amount + shares * price
    tax = 0
    if order.side == "sell":
        tax = _whole_dollars(total * order.tax_ppm) - _whole_dollars(order.filled_amount * order.tax_ppm)
    return Fill(shares, price, fees.commission(total) - order.charged, tax)
