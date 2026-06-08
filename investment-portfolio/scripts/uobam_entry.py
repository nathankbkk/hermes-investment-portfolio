#!/usr/bin/env python3
"""
UOBAM scraper entry point — for parallel subagent execution.

Usage (module):
  from uobam_entry import fetch_uobam
  result = fetch_uobam()  # uses positions.json
  result = fetch_uobam([("00788/UIFT-N", "UIFT-N")])  # explicit fund_paths

Output: JSON to stdout (when run as script)
{ "source": "uobam_scraper", "prices": { symbol: { price, date, sell_price, redemption_price } } }
"""

import sys
import json
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent  # always absolute
sys.path.insert(0, str(SCRIPTS_DIR))

from _workspace import get_workspace_root, bootstrap_workspace
from uobam_scraper.scraper import get_nav

WORKSPACE = get_workspace_root()
bootstrap_workspace(WORKSPACE)
effective_base = WORKSPACE


def _resolve_from_positions():
    """Read UOBAM tickers from positions.json."""
    active = WORKSPACE / ".active_portfolio"
    if not active.exists():
        return []
    portfolio = active.read_text().strip()
    pos_file = WORKSPACE / "portfolio" / portfolio / "positions.json"
    if not pos_file.exists():
        return []
    positions = json.loads(pos_file.read_text())
    return [(p["fundPath"], p["symbol"]) for p in positions
            if p.get("dataSource") == "uobam_scraper" and p.get("fundPath")]


def fetch_uobam(fund_paths=None) -> dict:
    """Fetch UOBAM NAVs. fund_paths is list of (fund_path, symbol) tuples."""
    if fund_paths is None:
        fund_paths = _resolve_from_positions()

    prices = {}
    errors = []

    for fund_path, symbol in fund_paths:
        try:
            data = get_nav(fund_path)
            if "error" not in data:
                prices[symbol] = {
                    "price": data["nav"],
                    "sell_price": data.get("sell_price"),
                    "redemption_price": data.get("buyback_price"),
                    "date": data.get("as_of_date_th"),
                    "source": "uobam_scraper",
                }
            else:
                errors.append({"symbol": symbol, "error": data["error"]})
        except Exception as e:
            errors.append({"symbol": symbol, "error": str(e)})

    return {
        "source": "uobam_scraper",
        "prices": prices,
        "errors": errors,
    }


def main():
    # CLI: python3 uobam_entry.py [fund_path symbol fund_path symbol ...]
    args = sys.argv[1:]
    if args:
        pairs = [(args[i], args[i + 1]) for i in range(0, len(args), 2)]
        result = fetch_uobam(pairs)
    else:
        result = fetch_uobam()
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
