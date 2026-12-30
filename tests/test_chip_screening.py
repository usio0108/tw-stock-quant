"""籌碼訊號；不連外。"""
import pytest

from backend.data import market_db
from backend.data_service import main
from backend.screening import chip


def ids(*args):
    return [signal["id"] for signal in chip.evaluate(*args)]


def test_streaks_count_back_from_the_latest_day():
    assert chip.evaluate([-1, 1, 1, 1, 1, 1], [0] * 6, [None] * 6, None)[0]["label"] == "外資連買 5 日"
    assert ids([-1, 1, 1, 1, 1, 1], [0] * 6, [None] * 6, None) == ["foreign_streak"]
    assert ids([1, 1, 1, 1, 1, -1], [0] * 6, [None] * 6, None) == []
    assert ids([1, 1, 0, 1, 1, 1], [0, 0, 0, 1, 1, 1], [None] * 6, None) == ["trust_streak", "both_buying"]


def test_streak_share_adds_up_only_the_days_in_the_streak():
    signal = chip.evaluate([500, -1, 10, 10, 10, 10, 10], [0] * 7, [None] * 7, 1000)[0]
    assert (signal["days"], signal["share"]) == (5, 0.05)
    assert chip.evaluate([10] * 5, [0] * 5, [None] * 5, None)[0]["share"] is None


@pytest.mark.parametrize(("margin", "shares", "expected"), [
    ([100, 0, 0, 0, 0, 111], None, ["margin_surge"]), ([100, 0, 0, 0, 0, 110], None, []),
    ([0, 0, 0, 0, 0, 50], None, []),  # 原本沒有融資，增幅沒有意義
    ([None] * 5 + [51], 1_000_000, ["margin_heavy"]), ([None] * 5 + [50], 1_000_000, []),
    ([None] * 6, 1_000_000, [])])
def test_margin_warnings(margin, shares, expected):
    assert ids([0] * 6, [0] * 6, margin, shares) == expected


def test_latest_uses_the_last_day_both_markets_and_both_tables_have(tmp_path, monkeypatch):
    monkeypatch.setattr(market_db, "DB_PATH", tmp_path / "market.db")
    assert chip.latest()["as_of"] is None
    with market_db.connect() as conn:
        for ticker, market in (("2330", "TWSE"), ("6488", "TPEx"), ("1101", "TWSE")):
            conn.execute("INSERT INTO securities VALUES (?,?,NULL,?,'股票','x',NULL,1,'x','x','x','x')", (ticker, ticker, market))
        for day in range(1, 7):
            for ticker in ("2330", "6488"):
                conn.execute("INSERT INTO chip_daily VALUES (?,?,1,0,0,10,0,'x')", (ticker, f"2026-12-0{day}"))
            # 1101 只有 6 日有法人買進，其他天法人表沒列到，等於零
            conn.execute("INSERT INTO chip_daily VALUES ('1101',?,?,?,0,10,0,'x')", (f"2026-12-0{day}", *((1, 1) if day == 6 else (None, None))))
        conn.execute("INSERT INTO chip_daily VALUES ('2330','2026-12-07',-1,0,0,NULL,NULL,'x')")  # 融資還沒公布
    result = main.get_chip_signals()
    assert result["as_of"] == "2026-12-06"
    assert [s["label"] for s in result["stocks"]["2330"]] == ["外資連買 6 日以上"]
    assert [s["id"] for s in result["stocks"]["1101"]] == ["both_buying"]
    assert result["names"] == {"1101": "1101", "2330": "2330", "6488": "6488"}


def test_a_missing_day_breaks_the_streak_instead_of_joining_both_sides():
    signal = chip.evaluate([1, 1, 1, None, 1, 1, 1, 1, 1], [0] * 9, [None] * 9, None)[0]
    assert signal["label"] == "外資連買 5 日以上"
    assert ids([1, 1, 1, None, 1, 1, 1], [0] * 7, [None] * 7, None) == []
