"""單檔規則檢查：讀掃描結果，缺資料不能說成沒通過。"""
import json

import pytest
from fastapi import HTTPException

from backend.data import market_db
from backend.data_service import main


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(market_db, "DB_PATH", tmp_path / "market.db")
    monkeypatch.setattr(main, "get_chip_signals", lambda: {"as_of": "2026-12-29", "stocks": {"1101": [{"id": "both_buying"}]}, "names": {}})
    rules = [{"id": name, "passed": name != "volume", "points": 1, "max_points": 1, "reason": "量 0.6 倍", "values": {"ratio": 0.6}}
             for name in ("trend", "macd", "momentum", "volume", "pattern")]
    with market_db.connect() as conn:
        for ticker in ("1101", "1102"):
            conn.execute("INSERT INTO securities VALUES (?,?,NULL,'TWSE','股票','水泥工業',NULL,1,'x','x','x','x')", (ticker, "名" + ticker))
        conn.execute("INSERT INTO technical_scan VALUES ('1101','2026-12-29','evaluated',0,95,1,1,?,NULL,'x')", (json.dumps(rules),))
        conn.execute("INSERT INTO technical_scan VALUES ('1102','2026-12-29','not_current',NULL,NULL,NULL,NULL,'[]','沒有成交','x')")
        conn.execute("INSERT INTO fundamental_scan VALUES ('1101','unknown','2026-09-30',?,'2026-12-30')",
                     (json.dumps({"roe": {"met": True, "reason": None, "percent": 15}, "f_score": {"met": None, "reason": "缺少項目"}}),))


def test_shows_each_rule_with_its_numbers(db):
    result = main.get_stock_check("1101")
    assert result["technical"]["passed"] is False
    assert [rule["id"] for rule in result["technical"]["rules"] if not rule["passed"]] == ["volume"]
    assert "points" not in result["technical"]["rules"][0]  # 分數不是勝率，不給 agent 誤用
    assert result["fundamental"]["passed"] is None and result["fundamental"]["rules"][0] == {
        "id": "roe", "passed": True, "reason": None, "percent": 15}
    assert result["chip"]["signals"] == [{"id": "both_buying"}] and result["name"] == "名1101"


def test_missing_data_is_not_a_failure(db):
    result = main.get_stock_check("1102")
    assert result["technical"] == {"as_of": "2026-12-29", "passed": None, "reason": "沒有成交", "rules": []}
    assert result["fundamental"] is None
    with pytest.raises(HTTPException) as error:
        main.get_stock_check("0000")
    assert error.value.status_code == 404
