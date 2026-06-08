"""
UOB Asset Management Fund NAV Scraper
Fetches current NAV for UOBAM funds from uobam.co.th.
"""

from .scraper import get_nav, fetch_fund_page, parse_nav_data

__all__ = ["get_nav", "fetch_fund_page", "parse_nav_data"]
__version__ = "1.0.0"
