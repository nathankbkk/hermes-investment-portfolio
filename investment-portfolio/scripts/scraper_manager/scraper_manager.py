#!/usr/bin/env python3
"""
ScraperManager — Dynamic scraper registry and router.

Supports:
- Static scrapers: registered via add_scraper()
- Dynamic scrapers: created on-the-fly from a URL via analyze_and_create_scraper()
- Per-symbol routing via ticker_pattern or broker+fund_path
- Parallel fetch across multiple scrapers

Usage:
    sm = ScraperManager()
    sm.discover_builtin()  # register all *_scraper packages
    price = sm.fetch("K-ATECH")
    prices = sm.fetch_all(["K-ATECH", "ABR", "GOLD"])
"""

import sys
import re
import json
import asyncio
import importlib
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Optional

SCRIPTS_DIR = Path(__file__).resolve().parent


# ------------------------------------------------------------------
# Standardized output format all scrapers must return
# ------------------------------------------------------------------
def make_result(symbol: str, price: float, *,
                 sell_price: float = None,
                 redemption_price: float = None,
                 date: str = None,
                 source: str,
                 currency: str = "THB",
                 unit: str = None,
                 error: str = None) -> dict:
    if error:
        return {"symbol": symbol, "source": source, "error": error}
    return {
        "symbol": symbol,
        "price": price,
        "sell_price": sell_price,
        "redemption_price": redemption_price,
        "date": date,
        "source": source,
        "currency": currency,
        "unit": unit,
    }


# ------------------------------------------------------------------
# SCRAPER_REGISTRY — the canonical registry
# ------------------------------------------------------------------
# Each entry:
#   module_name  : str  — python module path under SCRIPTS_DIR (e.g. "kasikorn_scraper.scraper")
#   entry_point  : str  — function to call (e.g. "get_nav")
#   ticker_pat   : str  — regex pattern for tickers this scraper handles
#   broker_pat   : str  — regex pattern for broker field (optional)
#   fund_path_fn : str  — field name in position holding that holds the fund path (optional)
#   requires_path: bool — True if ticker alone isn't enough, need fund_path
#   currency     : str  — default currency for this scraper
#
# Routing priority:
#   1. exact symbol match in tickers dict
#   2. ticker_pattern regex match
#   3. broker_pattern + fund_path match
# ------------------------------------------------------------------

DEFAULT_REGISTRY = {
    "kasikorn": {
        "module_name": "kasikorn_scraper.scraper",
        "entry_point": "get_nav",
        "ticker_pat": r"^K-",
        "broker_pat": None,
        "fund_path_fn": None,
        "requires_path": False,
        "currency": "THB",
    },
    "uobam": {
        "module_name": "uobam_scraper.scraper",
        "entry_point": "get_nav",
        "ticker_pat": None,
        "broker_pat": r"UOBAM",
        "fund_path_fn": "fundPath",
        "requires_path": True,
        "currency": "THB",
    },
    "gold": {
        "module_name": "gold_scraper.scraper",
        "entry_point": "get_gold_prices",
        "ticker_pat": r"^GOLD$",
        "broker_pat": None,
        "fund_path_fn": None,
        "requires_path": False,
        "currency": "THB",
        "unit": "BAHT",
    },
    "yahoo": {
        "module_name": "yahoo_scraper.scraper",
        "entry_point": "get_price",
        "ticker_pat": r"^[A-Z]{1,5}$",   # AAPL, SCHD, O, ABR, etc.
        "broker_pat": None,
        "fund_path_fn": None,
        "requires_path": False,
        "currency": "USD",
    },
    "scbam": {
        "module_name": "scbam_scraper.scraper",
        "entry_point": "get_nav",
        "ticker_pat": r"^SCB",   # SCBFIXEDA, SCBGHC, SCBS&P500, SCBKEQTGE, etc.
        "broker_pat": None,
        "fund_path_fn": None,
        "requires_path": False,
        "currency": "THB",
    },
}


class ScraperManager:
    def __init__(self, registry: dict = None):
        self._registry = (registry or {}).copy()  # dynamic additions
        self._cache = {}  # symbol → cached result (optional use)

    # ------------------------------------------------------------------
    # Discovery
    # ------------------------------------------------------------------
    def discover_builtin(self):
        """Register all built-in scrapers from DEFAULT_REGISTRY."""
        for name, cfg in DEFAULT_REGISTRY.items():
            self.add_scraper(name, **cfg)

    def discover_package_scrapers(self):
        """Auto-discover scraper packages under SCRIPTS_DIR (excluding _entry files)."""
        for item in SCRIPTS_DIR.iterdir():
            if item.is_dir() and item.name.endswith("_scraper"):
                module_name = f"{item.name}.scraper"
                try:
                    mod = importlib.import_module(module_name)
                    if hasattr(mod, "get_nav") or hasattr(mod, "get_gold_prices") or hasattr(mod, "get_price"):
                        # extract a ticker pattern from the module name e.g. "kasikorn_scraper" -> r"^K-"
                        name = item.name.replace("_scraper", "")
                        if name not in self._registry:
                            cfg = DEFAULT_REGISTRY.get(name, {}).copy()
                            cfg.setdefault("module_name", module_name)
                            self.add_scraper(name, **cfg)
                except ImportError:
                    pass

    # ------------------------------------------------------------------
    # Registration
    # ------------------------------------------------------------------
    def add_scraper(self, name: str, *,
                    module_name: str,
                    entry_point: str,
                    ticker_pat: str = None,
                    broker_pat: str = None,
                    fund_path_fn: str = None,
                    requires_path: bool = False,
                    currency: str = "THB",
                    unit: str = None,
                    tickers: dict = None):
        """Register a scraper. tickers: {symbol: {price_field, ...}} for exact-match routing."""
        self._registry[name] = {
            "module_name": module_name,
            "entry_point": entry_point,
            "ticker_pat": re.compile(ticker_pat) if ticker_pat else None,
            "broker_pat": re.compile(broker_pat) if broker_pat else None,
            "fund_path_fn": fund_path_fn,
            "requires_path": requires_path,
            "currency": currency,
            "unit": unit,
            "tickers": tickers or {},
        }

    def unregister_scraper(self, name: str):
        self._registry.pop(name, None)

    # ------------------------------------------------------------------
    # Routing
    # ------------------------------------------------------------------
    def get_scraper_for(self, symbol: str = None, broker: str = None,
                        fund_path: str = None, data_source: str = None) -> Optional[dict]:
        """
        Return the first matching scraper config for a symbol/broker/dataSource.
        Priority: dataSource > tickers dict > ticker_pattern > broker_pattern+fund_path
        """
        # 1. dataSource override (most specific)
        if data_source and data_source in self._registry:
            return self._registry[data_source]

        # 2. exact ticker dict match
        for name, cfg in self._registry.items():
            if symbol and symbol.upper() in cfg.get("tickers", {}):
                return cfg

        # 3. ticker pattern match
        if symbol:
            for name, cfg in self._registry.items():
                pat = cfg.get("ticker_pat")
                if pat and pat.match(symbol):
                    return cfg

        # 4. broker + fund_path match
        if broker:
            for name, cfg in self._registry.items():
                bpat = cfg.get("broker_pat")
                if bpat and bpat.search(broker):
                    if cfg.get("requires_path") and not fund_path:
                        continue
                    return cfg

        return None

    # ------------------------------------------------------------------
    # Fetch
    # ------------------------------------------------------------------
    def fetch(self, symbol: str, fund_path: str = None,
              broker: str = None, data_source: str = None) -> dict:
        """
        Fetch price for a single symbol.
        Returns standardized result dict or {symbol, error}.
        """
        cfg = self.get_scraper_for(symbol=symbol, broker=broker,
                                   fund_path=fund_path, data_source=data_source)
        if not cfg:
            return make_result(symbol, 0, source="none", error=f"No scraper for {symbol}")

        module_name = cfg["module_name"]
        entry_point = cfg["entry_point"]

        # Ensure SCRIPTS_DIR is in sys.path so intra-project scraper
        # modules (e.g. kasikorn_scraper, scbam_scraper) can be found by importlib
        if str(SCRIPTS_DIR) not in sys.path:
            sys.path.insert(0, str(SCRIPTS_DIR))

        try:
            mod = importlib.import_module(module_name)
            fn = getattr(mod, entry_point)

            if cfg.get("requires_path"):
                result = fn(fund_path)
            else:
                # Try get_nav(symbol) first, fall back to get_nav() for K-*
                try:
                    result = fn(symbol)
                except TypeError:
                    result = fn()

            if result is None:
                return make_result(symbol, 0, source=module_name, error="No result")

            if "error" in result:
                return make_result(symbol, 0, source=module_name, error=result["error"])

            # Handle nested price structures (e.g. gold_scraper returns gold_bar_965.sell_price)
            price = (
                result.get("nav")
                or result.get("price")
                or (result.get("gold_bar_965", {}).get("sell_price") if isinstance(result.get("gold_bar_965"), dict) else None)
            )
            if price is None:
                return make_result(symbol, 0, source=module_name, error="No price in result")

            return make_result(
                symbol=symbol,
                price=float(price),
                sell_price=result.get("sell_price"),
                redemption_price=result.get("buyback_price"),
                # Prefer ISO: as_of_date (new Thai scraper) > date (Yahoo) > as_of_date_th (legacy Thai)
                date=result.get("as_of_date") or result.get("date") or result.get("as_of_date_th"),
                source=module_name,
                currency=cfg.get("currency", "THB"),
                unit=cfg.get("unit"),
            )

        except Exception as e:
            return make_result(symbol, 0, source=module_name, error=str(e))

    def fetch_all(self, items: list, max_workers: int = 4) -> dict:
        """
        Fetch multiple symbols in parallel.

        items: list of dicts with keys: symbol, fund_path (opt), broker (opt), data_source (opt)
        Returns: {prices: {symbol: result}, errors: [errors]}
        """
        prices = {}
        errors = []

        def do_one(item):
            sym = item.get("symbol")
            result = self.fetch(
                symbol=sym,
                fund_path=item.get("fund_path"),
                broker=item.get("broker"),
                data_source=item.get("data_source"),
            )
            return sym, result

        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = {pool.submit(do_one, item): item for item in items}
            for future in as_completed(futures):
                sym, result = future.result()
                if result.get("error"):
                    errors.append(result)
                else:
                    prices[sym] = result

        return {"prices": prices, "errors": errors}

    # ------------------------------------------------------------------
    # Dynamic scraper creation from URL (for future-proofing)
    # ------------------------------------------------------------------
    def create_scraper_from_analysis(self, name: str, analysis: dict) -> str:
        """
        Create a new scraper package from AI-analyzed template.

        analysis: {
            "module_name": "scbam_scraper",
            "ticker_pat": r"^SCB-",
            "requires_path": True,
            "fund_path_template": "https://www.scbam.co.th/fund/{symbol}",
            "currency": "THB",
            "nav_xpath": "//span[@class='nav-value']",
            "date_xpath": "//span[@class='nav-date']",
            "module_code": "...python code...",
        }
        Returns: path to created scraper file
        """
        module_name = analysis["module_name"]
        scraper_code = analysis.get("module_code", "")
        fund_path_template = analysis.get("fund_path_template", "")
        ticker_pat = analysis.get("ticker_pat", r"^{name}-")
        requires_path = analysis.get("requires_path", False)
        currency = analysis.get("currency", "THB")

        scraper_dir = SCRIPTS_DIR / module_name
        scraper_dir.mkdir(exist_ok=True)

        # Write scraper.py
        scraper_py = scraper_dir / "scraper.py"
        scraper_py.write_text(scraper_code)

        # Write __init__.py
        init_py = scraper_dir / "__init__.py"
        init_py.write_text(
            f'"""SCraper: {module_name}"""\n'
            f'from .{module_name.replace("-","_")}.scraper import get_nav\n'
        )

        # Register
        self.add_scraper(
            name=name,
            module_name=f"{module_name}.scraper",
            entry_point="get_nav",
            ticker_pat=ticker_pat,
            requires_path=requires_path,
            currency=currency,
        )

        return str(scraper_dir)

    # ------------------------------------------------------------------
    # Info
    # ------------------------------------------------------------------
    def list_scrapers(self) -> list:
        return list(self._registry.keys())

    def scraper_info(self, name: str) -> dict:
        cfg = self._registry.get(name, {})
        return {
            "name": name,
            "module": cfg.get("module_name"),
            "entry_point": cfg.get("entry_point"),
            "ticker_pat": str(cfg.get("ticker_pat", "").pattern) if cfg.get("ticker_pat") else None,
            "broker_pat": str(cfg.get("broker_pat", "").pattern) if cfg.get("broker_pat") else None,
            "requires_path": cfg.get("requires_path", False),
            "currency": cfg.get("currency"),
        }


def main():
    """CLI for testing and discovery."""
    import argparse
    parser = argparse.ArgumentParser(description="ScraperManager CLI")
    parser.add_argument("action", choices=["list", "info", "fetch", "route"])
    parser.add_argument("args", nargs="*")
    ns = parser.parse_args(sys.argv[1:])

    sm = ScraperManager()
    sm.discover_builtin()

    if ns.action == "list":
        for s in sm.list_scrapers():
            print(s)
    elif ns.action == "info":
        for name in ns.args or sm.list_scrapers():
            print(f"{name}: {sm.scraper_info(name)}")
    elif ns.action == "fetch":
        for sym in ns.args:
            result = sm.fetch(sym)
            print(json.dumps(result, indent=2))
    elif ns.action == "route":
        for sym in ns.args:
            cfg = sm.get_scraper_for(symbol=sym)
            print(f"{sym} → {cfg.get('module_name') if cfg else 'NONE'}")


if __name__ == "__main__":
    main()
