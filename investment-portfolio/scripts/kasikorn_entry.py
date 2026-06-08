#!/usr/bin/env python3
"""
Kasikorn scraper entry point — for parallel subagent execution.

Usage (CLI):
  python3 kasikorn_entry.py [symbol...]

Usage (module):
  from kasikorn_entry import fetch_kasikorn
  result = fetch_kasikorn()  # uses positions.json
  result = fetch_kasikorn(["K-ATECH", "K-GA-A(D)"])  # explicit symbols

Output: JSON to stdout (when run as script)
{ "source": "kasikorn_scraper", "prices": { symbol: { price, date, sell_price, redemption_price } } }
"""

import sys
import json
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent  # always absolute
sys.path.insert(0, str(SCRIPTS_DIR))

from _workspace import get_workspace_root, bootstrap_workspace
from kasikorn_scraper.scraper import get_nav

WORKSPACE = get_workspace_root()
bootstrap_workspace(WORKSPACE)
effective_base = WORKSPACE


def _resolve_symbols_from_positions(symbols=None):
    """Return list of symbols to fetch. If symbols arg is explicitly a list, use it.
    If None, read from positions.json. If empty list, return []."""
    if symbols is not None:
        return list(symbols)
    active = WORKSPACE / ".active_portfolio"
    if not active.exists():
        return []
    portfolio = active.read_text().strip()
    pos_file = WORKSPACE / "portfolio" / portfolio / "positions.json"
    if not pos_file.exists():
        return []
    positions = json.loads(pos_file.read_text())
    return [p["symbol"] for p in positions if p.get("dataSource") == "kasikorn_scraper"]


def fetch_kasikorn(symbols=None) -> dict:
    """Fetch Kasikorn NAVs for given symbols or all K-* from positions.json.
    
    Returns dict: { source, prices, errors }
    """
    tickers = _resolve_symbols_from_positions(symbols)
    prices = {}
    errors = []

    for sym in tickers:
        try:
            data = get_nav(sym)
            if "error" not in data:
                prices[sym] = {
                    "price": data["nav"],
                    "sell_price": data.get("sell_price"),
                    "redemption_price": data.get("buyback_price"),
                    "date": data.get("as_of_date_th"),
                    "source": "kasikorn_scraper",
                }
            else:
                errors.append({"symbol": sym, "error": data["error"]})
        except Exception as e:
            errors.append({"symbol": sym, "error": str(e)})

    return {
        "source": "kasikorn_scraper",
        "prices": prices,
        "errors": errors,
    }


def main():
    symbols = sys.argv[1:] if len(sys.argv) > 1 else None
    tickers = _resolve_symbols_from_positions(symbols)
    result = fetch_kasikorn(tickers)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
