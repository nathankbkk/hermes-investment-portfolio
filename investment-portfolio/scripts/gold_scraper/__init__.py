"""
Gold Traders Association (GTA) Gold Price Scraper
Fetches current gold prices from the Gold Traders Association of Thailand.
"""

from .scraper import get_gold_prices, fetch_api, parse_all

__all__ = ["get_gold_prices", "fetch_api", "parse_all"]
__version__ = "1.0.0"
