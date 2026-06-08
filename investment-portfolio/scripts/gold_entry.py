#!/usr/bin/env python3
"""
Gold scraper entry point — for parallel subagent execution.

Usage (module):
  from gold_entry import fetch_gold
  result = fetch_gold()

Output: JSON to stdout (when run as script)
{ "source": "gold_scraper", "prices": { "GOLD": { price, buy_price, date, unit, currency } } }
"""

import sys
import json
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent  # always absolute
sys.path.insert(0, str(SCRIPTS_DIR))
from gold_scraper.scraper import get_gold_prices


def fetch_gold() -> dict:
    """Fetch GTA gold price (THB per baht, Thai gold weight standard)."""
    data = get_gold_prices()
    if "error" in data:
        return {
            "source": "gold_scraper",
            "prices": {},
            "errors": [{"symbol": "GOLD", "error": data["error"]}],
        }

    bar = data.get("gold_bar_965", {})
    price = bar.get("sell_price")
    return {
        "source": "gold_scraper",
        "prices": {
            "GOLD": {
                "price": price,
                "buy_price": bar.get("buy_price"),
                "date": data.get("as_of_date_th"),
                "source": "gold_scraper",
                "unit": "BAHT",  # Thai gold weight: 1 BAHT = 15.244g
                "currency": "THB",
            }
        },
        "errors": [],
    }


def main():
    result = fetch_gold()
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
