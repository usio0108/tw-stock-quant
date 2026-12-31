"""比對 GitHub main 的版本號，提醒使用者更新。只有 pyproject.toml 的版本變大才算新版。"""
import logging
import tomllib
import urllib.request
from pathlib import Path

from backend.data_service.cache import ttl_cache

LOCAL = Path(__file__).resolve().parents[2] / "pyproject.toml"
REMOTE = "https://raw.githubusercontent.com/usio0108/tw-stock-quant/main/pyproject.toml"

logger = logging.getLogger("data_service.version")


def _version(text: str) -> str:
    return tomllib.loads(text)["project"]["version"]


def _fetch() -> str:
    request = urllib.request.Request(REMOTE, headers={"User-Agent": "tw-stock-quant update-check"})
    with urllib.request.urlopen(request, timeout=10) as resp:
        return resp.read().decode("utf-8")


@ttl_cache(seconds=21600)
def status() -> dict:
    """{current, latest, update_available}；查不到時 latest 是 None，不當成已是最新。失敗也快取，避免一直重試。"""
    current = _version(LOCAL.read_text(encoding="utf-8"))
    try:
        latest = _version(_fetch())
        newer = [int(part) for part in latest.split(".")] > [int(part) for part in current.split(".")]
    except Exception as error:
        logger.warning("檢查新版失敗：%s: %s", type(error).__name__, error)
        return {"current": current, "latest": None, "update_available": False}
    return {"current": current, "latest": latest, "update_available": newer}
