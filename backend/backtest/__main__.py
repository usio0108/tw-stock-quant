"""回測 CLI（只讀資料庫、不連外）。

python -m backend.backtest blocks                                  列出積木
python -m backend.backtest check 規格.json [--db 路徑]             驗證並印出白話描述
python -m backend.backtest run 規格.json [--db 路徑] [--out 結果.json]   回測，印摘要；--out 存完整結果

--db 預設 data/market.db；假資料用 --db data/market_fake.db。
"""
import argparse
import json
import sys
from pathlib import Path

from backend.backtest import tools

EXAMPLE = "backend/strategies/examples/technical_v1_ma20_exit.json"


def _pct(value) -> str:
    return "—" if value is None else f"{value:.2%}"


def _print_summary(result: dict) -> None:
    s, b = result["summary"], result["summary"]["buy_and_hold"]
    print(result["description"])
    print()
    print(f"資料：{result['data']['first_day']} 至 {result['data']['last_day']}（{result['data']['db_path']}）")
    print(f"期末淨值 {s['final_equity']:,.0f}（期初 {s['capital']:,.0f}）")
    print(f"總報酬 {_pct(s['total_return'])}、年化 {_pct(s['cagr'])}、最大回撤 {_pct(s['max_drawdown'])}")
    print(f"一直持有：總報酬 {_pct(b['total_return'])}、年化 {_pct(b['cagr'])}、最大回撤 {_pct(b['max_drawdown'])}")
    payoff = "—" if s["payoff_ratio"] is None else f"{s['payoff_ratio']:.2f}"
    print(f"交易 {s['trades']} 筆、勝率 {_pct(s['win_rate'])}、盈虧比 {payoff}、持股時間 {_pct(s['exposure'])}、"
          f"成本合計 {s['total_costs']:,} 元")
    for warning in result["warnings"]:
        print(f"⚠ {warning['message']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m backend.backtest", description="策略回測")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("blocks", help="列出積木")
    for name in ("check", "run"):
        sub = commands.add_parser(name)
        sub.add_argument("spec", type=Path, help="策略規格 JSON 檔")
        sub.add_argument("--db", type=Path, help="資料庫路徑，預設 data/market.db")
        if name == "run":
            sub.add_argument("--out", type=Path, help="完整結果存成 JSON")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):  # Windows 主控台預設不是 UTF-8，⚠ 等符號會印不出來
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")

    if args.command == "blocks":
        print(json.dumps(tools.list_blocks(), ensure_ascii=False, indent=2))
        return 0
    if not args.spec.is_file():
        print(f"✗ 找不到規格檔 {args.spec}；範例：{EXAMPLE}", file=sys.stderr)
        return 2
    try:
        spec = json.loads(args.spec.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as error:
        print(f"✗ {args.spec} 不是有效的 JSON：第 {error.lineno} 行第 {error.colno} 字，{error.msg}", file=sys.stderr)
        return 2
    result = (tools.validate_strategy if args.command == "check" else tools.run_backtest)(spec, args.db)
    if not result["ok"]:
        for error in result["errors"]:
            print(f"✗ {error['path']}：{error['message']}", file=sys.stderr)
        return 2
    if args.command == "check":
        print(result["description"])
        return 0
    _print_summary(result)
    if args.out:
        args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"完整結果：{args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
