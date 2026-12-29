"""策略使用說明書和程式同步：每塊積木都有寫、範例規格都能通過驗證。"""
import json
import re
from pathlib import Path

from backend.strategies.blocks import BLOCKS
from backend.strategies.spec import validate_strategy

GUIDE = (Path(__file__).parents[1] / "docs/reference/strategy-guide.md").read_text(encoding="utf-8")


def test_every_block_is_documented():
    documented = set(re.findall(r"^#### `(\w+)`", GUIDE, flags=re.M))
    assert documented == set(BLOCKS)
    assert f"共 {len(BLOCKS)} 塊" in GUIDE


def test_every_example_spec_in_the_guide_is_valid():
    specs = [json.loads(block) for block in re.findall(r"```json\n(.*?)```", GUIDE, flags=re.S)]
    full = [spec for spec in specs if "universe" in spec]
    assert len(full) >= 3
    for spec in full:
        validate_strategy(spec)
