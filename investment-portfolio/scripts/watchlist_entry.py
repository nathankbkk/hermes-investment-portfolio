#!/usr/bin/env python3
"""
Watchlist entry point — CLI for watchlist CRUD and price updates.

Usage:
  python3 watchlist_entry.py <portfolio> show
  python3 watchlist_entry.py <portfolio> add '{"symbol":"NVDA",...}'
  python3 watchlist_entry.py <portfolio> remove <symbol> [broker]
  python3 watchlist_entry.py <portfolio> update
  python3 watchlist_entry.py <portfolio> alerts
"""

import sys
import json
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from _workspace import get_workspace_root, bootstrap_workspace
from portfolio_manager.watchlist import WatchlistManager
from scraper_manager import ScraperManager

WORKSPACE = get_workspace_root()
bootstrap_workspace(WORKSPACE)


def _load_portfolio_arg():
    if len(sys.argv) < 3:
        print(json.dumps({"error": "Usage: watchlist_entry.py <portfolio> <command> [args...]"}))
        sys.exit(1)
    return sys.argv[1], sys.argv[2], sys.argv[3:]


def cmd_show(portfolio, args):
    wm = WatchlistManager(base_path=str(WORKSPACE / "portfolio"))
    result = wm.get_watchlist(portfolio)
    print(json.dumps(result, indent=2, ensure_ascii=False))


def cmd_add(portfolio, args):
    if not args:
        print(json.dumps({"error": "Missing JSON item. Usage: add '{\"symbol\":\"X\",...}'"}))
        sys.exit(1)
    try:
        item = json.loads(args[0])
    except json.JSONDecodeError as e:
        print(json.dumps({"error": f"Invalid JSON: {e}"}))
        sys.exit(1)

    wm = WatchlistManager(base_path=str(WORKSPACE / "portfolio"))
    result = wm.add(portfolio, item)
    print(json.dumps(result, indent=2, ensure_ascii=False))


def cmd_remove(portfolio, args):
    if not args:
        print(json.dumps({"error": "Missing symbol. Usage: remove <symbol> [broker]"}))
        sys.exit(1)
    symbol = args[0]
    broker = args[1] if len(args) > 1 else "default"

    wm = WatchlistManager(base_path=str(WORKSPACE / "portfolio"))
    result = wm.remove(portfolio, symbol, broker)
    print(json.dumps(result, indent=2, ensure_ascii=False))


def cmd_update(portfolio, args):
    """Fetch fresh prices for all watchlist items."""
    wm = WatchlistManager(base_path=str(WORKSPACE / "portfolio"))
    wl = wm.get_watchlist(portfolio)
    if not wl.get("success"):
        print(json.dumps(wl, indent=2))
        sys.exit(1)

    items = wl["items"]
    if not items:
        print(json.dumps({"success": True, "portfolio": portfolio, "updated": 0, "message": "Watchlist is empty"}))
        return

    # Build fetch items for ScraperManager
    fetch_items = []
    for item in items:
        fetch_items.append({
            "symbol": item["symbol"],
            "data_source": item.get("dataSource"),
            "broker": item.get("broker"),
            "fund_path": item.get("fundPath"),
        })

    sm = ScraperManager()
    sm.discover_builtin()
    price_result = sm.fetch_all(fetch_items, max_workers=4)

    # Update watchlist with fetched prices
    update_result = wm.update_prices(portfolio, price_result["prices"])

    # Merge errors into response
    result = {
        "success": True,
        "portfolio": portfolio,
        "prices_fetched": len(price_result["prices"]),
        "prices_failed": len(price_result["errors"]),
        "failed_sources": price_result["errors"],
        "updated": update_result["updated"],
        "count": update_result["count"],
    }
    print(json.dumps(result, indent=2, ensure_ascii=False))


def cmd_alerts(portfolio, args):
    wm = WatchlistManager(base_path=str(WORKSPACE / "portfolio"))
    result = wm.check_alerts(portfolio)
    print(json.dumps(result, indent=2, ensure_ascii=False))


COMMANDS = {
    "show": cmd_show,
    "add": cmd_add,
    "remove": cmd_remove,
    "update": cmd_update,
    "alerts": cmd_alerts,
}


def main():
    portfolio, command, args = _load_portfolio_arg()
    handler = COMMANDS.get(command)
    if not handler:
        print(json.dumps({"error": f"Unknown command: {command}. Valid: {list(COMMANDS.keys())}"}))
        sys.exit(1)
    handler(portfolio, args)


if __name__ == "__main__":
    main()
