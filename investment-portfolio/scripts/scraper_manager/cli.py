#!/usr/bin/env python3
"""
CLI for ScraperManager testing and discovery.

Usage:
  python3 -m scraper_manager.cli list
  python3 -m scraper_manager.cli info [scraper_name...]
  python3 -m scraper_manager.cli fetch <symbol> [symbol...]
  python3 -m scraper_manager.cli route <symbol> [symbol...]
"""

import sys
import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from scraper_manager import ScraperManager


def main():
    sm = ScraperManager()
    sm.discover_builtin()

    args = sys.argv[1:]
    if not args:
        print(__doc__)
        return

    action = args[0]

    if action == "list":
        for s in sm.list_scrapers():
            print(s)

    elif action == "info":
        for name in args[1:] or sm.list_scrapers():
            info = sm.scraper_info(name)
            print(f"\n[{name}]")
            for k, v in info.items():
                print(f"  {k}: {v}")

    elif action == "fetch":
        if len(args) < 2:
            print("Usage: fetch <symbol> [symbol...]")
            return
        results = sm.fetch_all([{"symbol": s} for s in args[1:]])
        print(json.dumps(results, indent=2, default=str))

    elif action == "route":
        if len(args) < 2:
            print("Usage: route <symbol> [symbol...]")
            return
        for sym in args[1:]:
            cfg = sm.get_scraper_for(symbol=sym)
            if cfg:
                print(f"{sym} → {cfg['module_name']}")
            else:
                print(f"{sym} → NONE")

    else:
        print(f"Unknown action: {action}")
        print(__doc__)


if __name__ == "__main__":
    main()
