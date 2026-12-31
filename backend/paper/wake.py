"""到固定時間叫醒外部 AI（Claude 定時任務的 API 觸發）替 AI 帳戶做決策；沒設定網址就不做事。

對方沒有防重複機制，所以先記錄再呼叫：寧可漏叫一次，也不要同一時段決策兩次。
"""
import json
import os
import sqlite3
import urllib.error
import urllib.request
from datetime import datetime, time, timedelta

from backend.data_service.sources import adjusted
from backend.paper import rules

# 時段 → 最晚幾分鐘內還可以補叫；開盤前要等來源換成當天的漲跌停價
SLOTS = {time(8, 40): 15, time(9, 21): 10, time(10, 31): 10, time(12, 3): 10, time(13, 3): 8}
API = "https://api.anthropic.com/"


def _due(now: datetime) -> str | None:
    if now.weekday() > 4:
        return None
    for slot, minutes in SLOTS.items():
        start = now.replace(hour=slot.hour, minute=slot.minute, second=0, microsecond=0)
        if start <= now < start + timedelta(minutes=minutes):
            return f"{now:%Y-%m-%d}-{slot:%H%M}"
    return None


def _fire(url: str, token: str, text: str) -> None:
    request = urllib.request.Request(url, json.dumps({"text": text}).encode(), {
        "Authorization": f"Bearer {token}", "Content-Type": "application/json", "anthropic-version": "2023-06-01"})
    with urllib.request.urlopen(request, timeout=20) as response:
        response.read()


def run(conn: sqlite3.Connection, now: datetime) -> list[str]:
    """回傳錯誤訊息；引擎每分鐘呼叫一次。"""
    url, token = os.environ.get("AI_TASK_URL", "").strip(), os.environ.get("AI_TASK_TOKEN", "").strip()
    slot = _due(now)
    if not url or not token or slot is None:
        return []
    if not url.startswith(API):
        return [f"AI_TASK_URL 要以 {API} 開頭"]
    if conn.execute("SELECT 1 FROM wakeups WHERE slot=?", (slot,)).fetchone():
        return []
    if not conn.execute("SELECT 1 FROM accounts WHERE kind='agent' AND active=1").fetchone():
        return []
    try:
        if adjusted.limits(rules.BENCHMARK)["limit_date"] != now.date().isoformat():
            return []  # 休市，或還沒換成當天的資料，下一分鐘再看
    except adjusted.SourceError as error:
        return [f"還不能叫醒 AI：{error}"]
    with conn:
        conn.execute("INSERT INTO wakeups(slot, fired_at) VALUES (?,?)", (slot, now.isoformat()))
    try:
        _fire(url, token, f"時段：{slot}")
    except urllib.error.HTTPError as error:
        with conn:  # 對方明確拒絕，沒有開始執行，下一分鐘可以再試
            conn.execute("DELETE FROM wakeups WHERE slot=?", (slot,))
        return [f"叫醒 AI 失敗：HTTP {error.code}"]
    except OSError as error:
        return [f"叫醒 AI 沒有收到回應：{type(error).__name__}，不知道有沒有執行，這個時段不再重試"]
    return []
