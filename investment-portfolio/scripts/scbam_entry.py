#!/usr/bin/env python3
"""
SCBAM scraper entry point — for parallel subagent execution.

Usage (module):
  from scbam_entry import fetch_scbam
  result = fetch_scbam()  # uses positions.json
  result = fetch_scbam(["SCBFIXEDA", "SCBGHC"])  # explicit symbols

Output: JSON to stdout (when run as script)
{ "source": "scbam_scraper", "prices": { symbol: { price, date } } }
"""

import sys
import json
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent  # always absolute
sys.path.insert(0, str(SCRIPTS_DIR))

from _workspace import get_workspace_root, bootstrap_workspace
from scbam_scraper.scraper import get_nav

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
    return [p["symbol"] for p in positions if p.get("dataSource") == "scbam_scraper"]


def fetch_scbam(symbols=None) -> dict:
    """Fetch SCBAM NAVs for given symbols or all SCB-* from positions.json.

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
                    "source": "scbam_scraper",
                }
            else:
                errors.append({"symbol": sym, "error": data["error"]})
        except Exception as e:
            errors.append({"symbol": sym, "error": str(e)})

    return {
        "source": "scbam_scraper",
        "prices": prices,
        "errors": errors,
    }


def main():
    symbols = sys.argv[1:] if len(sys.argv) > 1 else None
    tickers = _resolve_symbols_from_positions(symbols)
    result = fetch_scbam(tickers)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
