"""策略規格：驗證 JSON、補預設值、翻成白話。

規格格式見 docs/reference/backtest-design.md。驗證錯誤一律回中文、指出哪一欄，讓使用者或 AI 能照著改。
"""
from datetime import date

from backend.strategies.blocks import BLOCKS, describe

DEFAULT_CAPITAL = 1_000_000
CAPITAL_RANGE = (10_000, 10_000_000_000)
MAX_TICKERS = 1  # 第一版一次只回測 1 檔；引擎本身不限檔數
TOP_LEVEL = {"name", "universe", "period", "entry", "exit", "sizing", "execution"}
REQUIRED = ("name", "universe", "period", "entry", "exit")
COSTS_TEXT = "手續費買賣各 0.1425%，賣出證交稅 0.3%"


class SpecError(ValueError):
    """規格不合法；errors 是 [{"path": 欄位位置, "message": 中文說明}]。"""

    def __init__(self, errors: list[dict]):
        self.errors = errors
        super().__init__("；".join(f"{e['path']}：{e['message']}" for e in errors))


def _param(path: str, name: str, value, spec_param, errors: list[dict]):
    if isinstance(value, bool) or not isinstance(value, int | float):
        errors.append({"path": path, "message": f"{name} 必須是數字，收到 {value!r}"})
        return None
    if spec_param.type is int:
        if not float(value).is_integer():
            errors.append({"path": path, "message": f"{name} 必須是整數，收到 {value}"})
            return None
        value = int(value)
    else:
        value = float(value)
    if not spec_param.min <= value <= spec_param.max:
        errors.append({"path": path, "message": f"{name} 必須介於 {spec_param.min} 到 {spec_param.max}，收到 {value}"})
        return None
    return value


def _leaf(node: dict, path: str, errors: list[dict], allow_position: bool) -> dict | None:
    name = node["block"]
    block = BLOCKS.get(name) if isinstance(name, str) else None
    if block is None:
        errors.append({"path": f"{path}.block", "message": f"沒有「{name}」這塊積木，可用的積木見 list_blocks"})
        return None
    if block.kind == "position" and not allow_position:
        message = (f"{name} 要知道買進資訊，必須單獨放在 exit 清單裡，不能包在 all、any、not 裡"
                   if path.startswith("exit") else f"{name} 要知道買進資訊，只能用在出場")
        errors.append({"path": f"{path}.block", "message": message})
        return None
    params, ok = {}, True
    for key, value in node.items():
        if key == "block":
            continue
        if key not in block.params:
            allowed = "、".join(block.params) or "（這塊積木沒有參數）"
            errors.append({"path": f"{path}.{key}", "message": f"{name} 沒有參數 {key}，可用：{allowed}"})
            ok = False
            continue
        checked = _param(f"{path}.{key}", key, value, block.params[key], errors)
        ok = ok and checked is not None
        params[key] = checked
    if not ok:
        return None
    params = {key: params.get(key, p.default) for key, p in block.params.items()}
    if block.check and (message := block.check(params)):
        errors.append({"path": path, "message": message})
        return None
    return {"block": name, **params}


def _node(node, path: str, errors: list[dict], allow_position: bool = False) -> dict | None:
    if not isinstance(node, dict):
        errors.append({"path": path, "message": "條件必須是物件，例如 {\"block\": \"close_above_ma\", \"window\": 20}"})
        return None
    keys = set(node) & {"all", "any", "not", "block"}
    if len(keys) != 1 or ("block" not in keys and len(node) != 1):
        errors.append({"path": path, "message": "條件必須剛好是 all、any、not、block 其中一種"})
        return None
    (key,) = keys
    if key == "block":
        return _leaf(node, path, errors, allow_position)
    if key == "not":
        child = _node(node["not"], f"{path}.not", errors)
        return None if child is None else {"not": child}
    children = node[key]
    if not isinstance(children, list) or not children:
        errors.append({"path": f"{path}.{key}", "message": f"{key} 必須是至少一個條件的清單"})
        return None
    checked = [_node(child, f"{path}.{key}[{i}]", errors) for i, child in enumerate(children)]
    return None if any(c is None for c in checked) else {key: checked}


def _date(value, path: str, errors: list[dict]) -> date | None:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        errors.append({"path": path, "message": f"日期格式必須是 YYYY-MM-DD，收到 {value!r}"})
        return None


def validate_strategy(spec, tickers: set[str] | None = None) -> dict:
    """驗證規格，回傳補齊預設值的規格；不合法時丟 SpecError（列出全部錯誤）。
    tickers 是資料庫裡有的股票代號，None 表示不檢查。"""
    errors: list[dict] = []
    if not isinstance(spec, dict):
        raise SpecError([{"path": "$", "message": "規格必須是 JSON 物件"}])
    for key in REQUIRED:
        if key not in spec:
            errors.append({"path": key, "message": "缺少必要欄位"})
    for key in sorted(set(spec) - TOP_LEVEL):
        errors.append({"path": key, "message": f"不認得的欄位，可用：{'、'.join(sorted(TOP_LEVEL))}"})
    out: dict = {}

    name = spec.get("name")
    if "name" in spec and not (isinstance(name, str) and name.strip()):
        errors.append({"path": "name", "message": "name 必須是非空字串"})
    out["name"] = name

    universe = spec.get("universe")
    if "universe" in spec:
        if not (isinstance(universe, list) and universe and all(isinstance(t, str) for t in universe)):
            errors.append({"path": "universe", "message": "universe 必須是股票代號清單，例如 [\"2330\"]"})
        elif len(universe) > MAX_TICKERS:
            errors.append({"path": "universe", "message": f"第一版一次只能回測 {MAX_TICKERS} 檔"})
        elif tickers is not None and (missing := [t for t in universe if t not in tickers]):
            errors.append({"path": "universe", "message": f"資料庫裡沒有這些股票：{'、'.join(missing)}"})
    out["universe"] = universe

    period = spec.get("period")
    if "period" in spec:
        if not isinstance(period, dict) or set(period) != {"start", "end"}:
            errors.append({"path": "period", "message": "period 必須是 {\"start\": 日期, \"end\": 日期}"})
        else:
            start = _date(period["start"], "period.start", errors)
            end = _date(period["end"], "period.end", errors)
            if start and end and start >= end:
                errors.append({"path": "period", "message": f"開始日 {start} 必須早於結束日 {end}"})
    out["period"] = period

    if "entry" in spec:
        out["entry"] = _node(spec["entry"], "entry", errors)
    exits = spec.get("exit")
    if "exit" in spec:
        if not isinstance(exits, list) or not exits:
            errors.append({"path": "exit", "message": "exit 必須是至少一個出場條件的清單，任一個成立就賣"})
        else:
            out["exit"] = [_node(e, f"exit[{i}]", errors, allow_position=True) for i, e in enumerate(exits)]

    sizing = spec.get("sizing", {"type": "all_in"})
    capital = sizing.get("capital", DEFAULT_CAPITAL) if isinstance(sizing, dict) else None
    if not isinstance(sizing, dict) or sizing.get("type") != "all_in" or set(sizing) - {"type", "capital"}:
        errors.append({"path": "sizing", "message": "sizing 目前只支援 {\"type\": \"all_in\", \"capital\": 金額}"})
    elif (isinstance(capital, bool) or not isinstance(capital, int | float)
          or not CAPITAL_RANGE[0] <= capital <= CAPITAL_RANGE[1]):
        errors.append({"path": "sizing.capital",
                       "message": f"capital 必須介於 {CAPITAL_RANGE[0]:,} 到 {CAPITAL_RANGE[1]:,} 元"})
    out["sizing"] = {"type": "all_in", "capital": capital}

    execution = spec.get("execution", {"fill": "next_open"})
    if execution != {"fill": "next_open"}:
        errors.append({"path": "execution", "message": "execution 目前只支援 {\"fill\": \"next_open\"}（隔天開盤成交）"})
    out["execution"] = {"fill": "next_open"}

    if errors:
        raise SpecError(errors)
    return out


def describe_condition(node: dict, top: bool = False) -> str:
    """條件樹的白話；top=True 時最外層不加括號。"""
    if "block" in node:
        return describe(node["block"], {k: v for k, v in node.items() if k != "block"})
    if "not" in node:
        return f"不是「{describe_condition(node['not'])}」"
    joiner = "，且" if "all" in node else "，或"
    children = node.get("all", node.get("any"))
    if len(children) == 1:
        return describe_condition(children[0], top)
    text = joiner.join(describe_condition(child) for child in children)
    return text if top else f"（{text}）"


def _numbered(title: str, items: list[str]) -> list[str]:
    return [title, *(f"  {i}. {item}" for i, item in enumerate(items, 1))]


def describe_strategy(spec: dict) -> str:
    """把已驗證的規格翻成白話，給使用者確認 AI 理解正確。最上層的條件一行一條。"""
    capital = spec["sizing"]["capital"]
    money = f"{capital / 10_000:g} 萬元" if capital >= 10_000 else f"{capital:g} 元"
    entry = spec["entry"]
    if "all" in entry and len(entry["all"]) > 1:
        entry_lines = _numbered("進場（全部成立才買）：", [describe_condition(c, top=True) for c in entry["all"]])
    elif "any" in entry and len(entry["any"]) > 1:
        entry_lines = _numbered("進場（任一成立就買）：", [describe_condition(c, top=True) for c in entry["any"]])
    else:
        entry_lines = [f"進場：{describe_condition(entry, top=True)}"]
    return "\n".join([
        f"策略：{spec['name']}",
        f"股票：{'、'.join(spec['universe'])}",
        f"期間：{spec['period']['start']} 至 {spec['period']['end']}",
        *entry_lines,
        *_numbered("出場（任一成立就賣）：", [describe_condition(e, top=True) for e in spec["exit"]]),
        f"資金：{money}，空手時用全部資金買進整張，持股中不加碼",
        "成交：收盤後判斷，隔天開盤成交；開盤漲停買不到、跌停賣不掉，順延到下一個交易日",
        f"成本：{COSTS_TEXT}",
    ])
