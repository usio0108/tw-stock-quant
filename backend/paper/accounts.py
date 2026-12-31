"""開立或停用模擬帳戶。換策略或規則時停用舊帳戶、開新的，不接續舊成績。

python -m backend.paper.accounts open benchmark   # All In 0050
python -m backend.paper.accounts open rule        # 台股選股分析
python -m backend.paper.accounts retire benchmark
"""
import argparse
import sys
from contextlib import closing

from backend.data import market_db
from backend.paper import db, strategy

# 只列出引擎真的會執行的帳戶；agent 做好後再加
STRATEGIES = {"benchmark": strategy.BENCHMARK, "rule": strategy.RULE}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["open", "retire"])
    parser.add_argument("kind", choices=list(STRATEGIES))
    args = parser.parse_args()
    now = market_db.now()
    with closing(db.connect()) as conn:
        active = conn.execute("SELECT name FROM accounts WHERE kind=? AND active=1", (args.kind,)).fetchone()
        if (active is None) == (args.action == "retire"):
            print(f"已經有使用中的帳戶：{active['name']}" if active else f"沒有使用中的 {args.kind} 帳戶")
            return 1
        if args.action == "open":
            name = f"{args.kind}-{now:%Y%m%d-%H%M%S}"
            db.open_account(conn, name, args.kind, STRATEGIES[args.kind], now)
            print(f"已開戶：{name}，{db.INITIAL_CENTS // 100:,} 元")
        else:
            with conn:
                conn.execute("UPDATE accounts SET active=0 WHERE kind=?", (args.kind,))
            print(f"已停用：{active['name']}，紀錄保留")
    return 0


if __name__ == "__main__":
    sys.exit(main())
