#!/usr/bin/env python3
"""
Parallel Price Fetch — uses ScraperManager for unified parallel price fetching.

Usage:
  python3 parallel_price_fetch.py [portfolio]

Output: JSON to stdout
{
  "portfolio": str,
  "price_data": { symbol: { price, date, sell_price, redemption_price, source } },
  "usd_thb_rate": float,
  "errors": [...],
  "skipped": [...],
  "timestamp": ISO-8601
}
"""

import sys
import json
import urllib.request
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))

from _workspace import get_workspace_root, bootstrap_workspace
from scraper_manager import ScraperManager

WORKSPACE = get_workspace_root()
bootstrap_workspace(WORKSPACE)
effective_base = WORKSPACE


def fetch_usd_thb_rate():
    url = "https://query1.finance.yahoo.com/v8/finance/chart/USDTHB=X?interval=1d&range=1d"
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
        return float(price) if price else None
    except Exception:
        return None


def fetch_for_portfolio(portfolio: str, sm: ScraperManager) -> tuple[dict, list]:
    """Load positions.json and fetch all prices via ScraperManager."""
    pos_file = effective_base / "portfolio" / portfolio / "positions.json"
    if not pos_file.exists():
        return {}, [{"error": f"Portfolio not found: {portfolio}"}]

    raw = json.loads(pos_file.read_text())
    positions = raw.get("positions") if isinstance(raw, dict) else raw
    if not isinstance(positions, list):
        return {}, [{"error": f"Invalid positions format in {portfolio}"}]
    items = [
        {
            "symbol": p["symbol"],
            "data_source": p.get("dataSource"),
            "broker": p.get("broker"),
            "fund_path": p.get("fundPath"),
        }
        for p in positions
    ]

    result = sm.fetch_all(items, max_workers=4)
    return result.get("prices", {}), result.get("errors", [])


def main():
    if len(sys.argv) > 1:
        portfolio = sys.argv[1]
    else:
        active = effective_base / ".active_portfolio"
        if not active.exists():
            print(json.dumps({"error": "No active portfolio. Set .active_portfolio first."}))
            sys.exit(1)
        portfolio = active.read_text().strip()

    sm = ScraperManager()
    sm.discover_builtin()

    print(f"[Parallel Fetch] Starting for {portfolio}...", file=sys.stderr)

    with ThreadPoolExecutor(max_workers=5) as pool:
        future_prices = pool.submit(fetch_for_portfolio, portfolio, sm)
        future_fx = pool.submit(fetch_usd_thb_rate)

        price_data, price_errors = future_prices.result()
        usd_thb_rate = future_fx.result()

    # Attach FX rate to USD-priced items
    for sym, pd in price_data.items():
        if pd.get("currency") == "USD" and usd_thb_rate:
            pd["usd_thb_rate"] = usd_thb_rate
            pd["price_thb"] = round(pd["price"] * usd_thb_rate, 2)

    print(f"[Parallel Fetch] {len(price_data)} prices | {len(price_errors)} errors", file=sys.stderr)

    result = {
        "portfolio": portfolio,
        "price_data": price_data,
        "usd_thb_rate": usd_thb_rate,
        "errors": price_errors,
        "skipped": [],
        "timestamp": datetime.now().isoformat(),
    }
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
