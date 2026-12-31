"""固定時間叫醒外部 AI；不連外。"""
import urllib.error
from contextlib import closing

import pytest

from backend.data_service.sources import adjusted
from backend.paper import db, wake
from tests.test_paper_db import account
from tests.test_paper_rules import at


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "paper.db")
    monkeypatch.setenv("AI_TASK_URL", "https://api.anthropic.com/v1/x/fire")
    monkeypatch.setenv("AI_TASK_TOKEN", "t")
    monkeypatch.setattr(adjusted, "limits", lambda ticker: {"limit_date": "2026-12-30"})
    fired = []
    monkeypatch.setattr(wake, "_fire", lambda url, token, text: fired.append(text))
    with closing(db.connect()) as conn:
        account(conn)
        yield conn, fired


def test_each_slot_fires_once_even_after_a_restart(world):
    conn, fired = world
    for clock in ("08:39", "08:40", "08:41", "09:20", "09:22", "09:31"):
        assert wake.run(conn, at(clock)) == []
    with closing(db.connect()) as again:
        wake.run(again, at("09:23"))
    assert fired == ["時段：2026-12-30-0840", "時段：2026-12-30-0921"]


def test_waits_until_todays_price_limits_are_out(world, monkeypatch):
    conn, fired = world
    monkeypatch.setattr(adjusted, "limits", lambda ticker: {"limit_date": "2026-12-29"})
    wake.run(conn, at("08:40"))
    assert fired == []
    monkeypatch.setattr(adjusted, "limits", lambda ticker: {"limit_date": "2026-12-30"})
    wake.run(conn, at("08:50"))
    assert fired == ["時段：2026-12-30-0840"]


def test_a_refusal_is_retried_but_a_lost_reply_is_not(world, monkeypatch):
    conn, _ = world
    calls = []

    def fail(error):
        def fire(*args):
            calls.append(args)
            raise error
        return fire
    monkeypatch.setattr(wake, "_fire", fail(urllib.error.HTTPError("u", 503, "", {}, None)))
    assert "503" in wake.run(conn, at("10:31"))[0]
    monkeypatch.setattr(wake, "_fire", fail(TimeoutError()))
    assert "不再重試" in wake.run(conn, at("10:32"))[0]
    assert wake.run(conn, at("10:33")) == [] and len(calls) == 2


def test_does_nothing_without_settings_an_account_or_the_right_host(world, monkeypatch):
    conn, fired = world
    monkeypatch.setenv("AI_TASK_URL", "https://example.com/fire")
    assert "api.anthropic.com" in wake.run(conn, at("10:31"))[0]
    monkeypatch.setenv("AI_TASK_URL", "")
    assert wake.run(conn, at("10:31")) == []
    monkeypatch.setenv("AI_TASK_URL", "https://api.anthropic.com/v1/x/fire")
    with conn:
        conn.execute("UPDATE accounts SET active=0")
    assert wake.run(conn, at("10:31")) == [] and fired == []
