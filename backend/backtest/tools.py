"""工具介面：之後給聊天機器人 tool use 呼叫，現在由 CLI 使用。輸入輸出都是 JSON 可序列化的 dict。

流程：list_blocks 看有哪些積木 → validate_strategy 檢查規格並取得白話描述給使用者確認 → run_backtest。
"""
from datetime import date
from pathlib import Path

from backend.backtest import data, report
from backend.strategies import blocks
from backend.strategies.spec import SpecError, describe_strategy
from backend.strategies.spec import validate_strategy as _validate


def list_blocks() -> list[dict]:
    return blocks.list_blocks()


def validate_strategy(spec, db_path: Path | str | None = None) -> dict:
    """{"ok": True, "spec": 補齊預設值的規格, "description": 白話} 或 {"ok": False, "errors": [...]}。"""
    try:
        checked = _validate(spec, set(data.known_tickers(db_path)))
    except SpecError as error:
        return {"ok": False, "errors": error.errors}
    except (FileNotFoundError, data.DataUnavailable) as error:
        return {"ok": False, "errors": [{"path": "db", "message": str(error)}]}
    return {"ok": True, "spec": checked, "description": describe_strategy(checked)}


def run_backtest(spec, db_path: Path | str | None = None) -> dict:
    """驗證後回測；規格不合法時回 {"ok": False, "errors": [...]}，不丟例外。"""
    checked = validate_strategy(spec, db_path)
    if not checked["ok"]:
        return checked
    spec = checked["spec"]
    period = spec["period"]
    market = data.load(spec["universe"], date.fromisoformat(period["start"]), date.fromisoformat(period["end"]),
                       db_path)
    return {"ok": True, **report.backtest(spec, market)}
