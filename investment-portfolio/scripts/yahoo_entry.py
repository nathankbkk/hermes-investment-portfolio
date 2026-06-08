#!/usr/bin/env python3
"""
Yahoo Finance scraper entry point — for parallel subagent execution.

Usage (module):
  from yahoo_entry import fetch_yahoo
  result = fetch_yahoo()  # uses positions.json
  result = fetch_yahoo(["ABR", "O", "SCHD"])  # explicit symbols

Output: JSON to stdout (when run as script)
{ "source": "yahoo_finance", "prices": { symbol: { price, date, source } } }
"""

import sys
import json
import urllib.request
from pathlib import Path
from datetime import datetime

SCRIPTS_DIR = Path(__file__).resolve().parent  # always absolute
sys.path.insert(0, str(SCRIPTS_DIR))

from _workspace import get_workspace_root, bootstrap_workspace

WORKSPACE = get_workspace_root()
bootstrap_workspace(WORKSPACE)
effective_base = WORKSPACE


def _fetch_yahoo_price(symbol: str):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?interval=1d&range=1d"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept": "application/json",
    }
    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        result = data.get("chart", {}).get("result", [])
        if not result:
            return None
        meta = result[0].get("meta", {})
        price = meta.get("regularMarketPrice")
        if price is None:
            return None
        ts = meta.get("regularMarketTime")
        date = datetime.fromtimestamp(ts).strftime("%Y-%m-%d") if ts else datetime.now().strftime("%Y-%m-%d")
        return {"price": float(price), "date": date, "source": "yahoo_finance"}
    except Exception:
        return None


def _resolve_from_positions():
    active = WORKSPACE / ".active_portfolio"
    if not active.exists():
        return []
    portfolio = active.read_text().strip()
    pos_file = WORKSPACE / "portfolio" / portfolio / "positions.json"
    if not pos_file.exists():
        return []
    positions = json.loads(pos_file.read_text())
    return [p["symbol"] for p in positions if p.get("dataSource", "").lower() == "yahoo_finance"]


def fetch_yahoo(symbols=None) -> dict:
    """Fetch Yahoo Finance prices for given symbols or all from positions.json."""
    if symbols is None:
        symbols = _resolve_from_positions()

    prices = {}
    errors = []

    for sym in symbols:
        data = _fetch_yahoo_price(sym)
        if data:
            prices[sym] = data
        else:
            errors.append({"symbol": sym, "error": "no price returned"})

    return {
        "source": "yahoo_finance",
        "prices": prices,
        "errors": errors,
    }


def main():
    symbols = sys.argv[1:] if len(sys.argv) > 1 else None
    result = fetch_yahoo(symbols)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
