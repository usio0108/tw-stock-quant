"""一檔股票對每條選股規則的結果：讀最近一次全市場掃描存下的內容，不重算。"""
import json
from contextlib import closing

from backend.data import market_db
from backend.data.universe import security

REQUIRED = ("trend", "macd", "momentum", "volume")  # 型態只加分，不影響是否過關


def check(ticker: str, chip: dict) -> dict:
    """chip 是 screening.chip.latest() 的結果。沒掃到的那一面是 None，不能說成沒通過。"""
    with closing(market_db.connect()) as conn:
        technical = conn.execute("SELECT as_of, status, passed, rules, reason FROM technical_scan WHERE ticker=?", (ticker,)).fetchone()
        fundamental = conn.execute("SELECT scanned_at, status, period, rules FROM fundamental_scan WHERE ticker=?", (ticker,)).fetchone()
    info = security(ticker) or {}
    result = {"ticker": ticker, "name": info.get("name"), "industry": info.get("industry"), "technical": None, "fundamental": None,
              "chip": {"as_of": chip["as_of"], "signals": chip["stocks"].get(ticker, [])} if chip["as_of"] else None}
    if technical:
        as_of, status, passed, rules, reason = technical
        result["technical"] = {
            "as_of": as_of, "passed": None if passed is None else bool(passed), "reason": None if status == "evaluated" else reason,
            "rules": [{"id": rule["id"], "passed": rule["passed"], "reason": rule["reason"], "values": rule["values"]}
                      for rule in json.loads(rules) if rule["id"] in REQUIRED]}
    if fundamental:
        scanned_at, status, period, rules = fundamental
        result["fundamental"] = {
            "scanned_at": scanned_at, "passed": {"passed": True, "failed": False}.get(status), "period": period,
            "rules": [{"id": name, "passed": rule.pop("met"), **rule} for name, rule in json.loads(rules).items()]}
    return result
