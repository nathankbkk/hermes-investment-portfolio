#!/usr/bin/env python3
"""
Portfolio Manager entry point — for subagent execution.

Usage:
  python3 portfolio_manager_entry.py update <portfolio> <price_data_json> [--base /path/to/portfolio/root]
  python3 portfolio_manager_entry.py buy <portfolio> <order_json>
  python3 portfolio_manager_entry.py sell <portfolio> <order_json>
  python3 portfolio_manager_entry.py show <portfolio>

Output: JSON to stdout
"""

import sys
import json
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from _workspace import get_workspace_root, bootstrap_workspace
from portfolio_manager.portfolio import PortfolioManager

WORKSPACE = get_workspace_root()
bootstrap_workspace(WORKSPACE)


def main():
    if len(sys.argv) < 3:
        print(json.dumps({"error": "Usage: portfolio_manager_entry.py <cmd> <portfolio> [args...] [--base /path/to/portfolio/root]"}))
        sys.exit(1)

    # Parse optional --base flag
    base_override = None
    argv = sys.argv[1:]
    if "--base" in argv:
        idx = argv.index("--base")
        base_override = argv[idx + 1]
        argv = argv[:idx] + argv[idx + 2:]

    cmd = argv[0]
    portfolio = argv[1]

    if base_override:
        base = Path(base_override)
    else:
        base = WORKSPACE / "portfolio"

    pm = PortfolioManager(base_path=str(base))

    if cmd == "update":
        if len(argv) < 3:
            print(json.dumps({"error": "update requires price_data JSON as arg 3"}))
            sys.exit(1)
        price_data = json.loads(argv[2])
        result = pm.update_prices(portfolio, price_data)
        print(json.dumps(result, indent=2))

    elif cmd == "buy":
        if len(argv) < 3:
            print(json.dumps({"error": "buy requires order JSON as arg 3"}))
            sys.exit(1)
        order = json.loads(argv[2])
        result = pm.buy(portfolio, order)
        print(json.dumps(result, indent=2))

    elif cmd == "sell":
        if len(argv) < 3:
            print(json.dumps({"error": "sell requires order JSON as arg 3"}))
            sys.exit(1)
        order = json.loads(argv[2])
        result = pm.sell(portfolio, order)
        print(json.dumps(result, indent=2))

    elif cmd == "show":
        result = pm.get_portfolio(portfolio)
        print(json.dumps(result, indent=2))

    else:
        print(json.dumps({"error": f"Unknown command: {cmd}"}))
        sys.exit(1)


if __name__ == "__main__":
    main()