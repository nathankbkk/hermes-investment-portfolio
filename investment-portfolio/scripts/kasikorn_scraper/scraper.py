"""
Kasikorn Asset Fund NAV Scraper (stdlib only - no external deps)
Fetches current NAV for K-* funds from Kasikorn Asset Management.
"""
from datetime import datetime, timezone
import urllib.request
import re
import sys
sys.path.insert(0, str(__file__).rsplit("/", 2)[0])
from scraper_manager.thai_date import thai_date_to_iso


BASE_URL = "https://www.kasikornasset.com/kasset/TH/mutual-fund/fund-template/Pages/{fund_code}.aspx"

DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


def fetch_fund_page(fund_code: str) -> tuple[str | None, str | None]:
    """
    Fetch raw HTML for a fund page.

    Returns:
        Tuple of (html_content, error_message)
        On success: (html, None)
        On failure: (None, error_message)
    """
    url = BASE_URL.format(fund_code=fund_code)
    req = urllib.request.Request(url, headers=DEFAULT_HEADERS)

    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.read().decode("utf-8"), None
    except Exception as e:
        return None, f"Failed to fetch page: {e}"


def parse_fund_name(html: str) -> str | None:
    """Extract fund name from page title."""
    title_match = re.search(r"<title[^>]*>(.*?)</title>", html, re.DOTALL)
    if title_match:
        title = re.sub(r"<[^>]+>", "", title_match.group(1))
        return re.sub(r"\s+", " ", title).strip()
    return None


def parse_nav(html: str) -> float | None:
    """Extract NAV from HTML. Returns None if not found."""
    # Primary pattern: "มูลค่าหน่วยลงทุน" followed by number
    nav_pattern = re.compile(
        r"มูลค่า\s*(?:<[^>]+>\s*)*หน่วยลงทุน\s*(?:<[^>]+>\s*)*"
        r"(?:<strong[^>]*>\s*)?([0-9]+\.[0-9]+)\s*(?:<[^>]+>\s*)*THB",
        re.IGNORECASE | re.DOTALL
    )

    match = nav_pattern.search(html)
    if match:
        return float(match.group(1))

    # Fallback: search for THB near decimal numbers
    broad_pattern = re.compile(
        r"([0-9]+\.[0-9]{2,4})\s*(?:<[^>]+>\s*)*THB",
        re.IGNORECASE
    )

    for m in broad_pattern.finditer(html):
        val = float(m.group(1))
        if 1.0 < val < 1000.0:
            return val

    return None


def parse_sell_price(html: str) -> float | None:
    """Extract sell price (ราคาขาย) from HTML."""
    match = re.search(
        r"ราคาขาย\s*(?:<[^>]+>\s*)*(?:<strong[^>]*>\s*)?([0-9]+\.[0-9]+)\s*(?:<[^>]+>\s*)*THB",
        html, re.IGNORECASE | re.DOTALL
    )
    return float(match.group(1)) if match else None


def parse_buyback_price(html: str) -> float | None:
    """Extract buyback price (ราคาซื้อคืน) from HTML."""
    match = re.search(
        r"ราคาซื้อคืน\s*(?:<[^>]+>\s*)*(?:<strong[^>]*>\s*)?([0-9]+\.[0-9]+)\s*(?:<[^>]+>\s*)*THB",
        html, re.IGNORECASE | re.DOTALL
    )
    return float(match.group(1)) if match else None


def parse_thai_date(html: str) -> str | None:
    """Extract Thai date (e.g. '24 เมษายน 2569') from HTML."""
    match = re.search(r"ข้อมูล ณ วันที่\s+(\d+\s+\S+\s+\d+)", html)
    return match.group(1) if match else None


def parse_nav_data(html: str, fund_code: str) -> dict:
    """
    Parse all NAV data from HTML.

    Returns dict with nav data or error info.
    """
    result = {
        "fund_code": fund_code,
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "source_url": BASE_URL.format(fund_code=fund_code),
    }

    # Fund name
    fund_name = parse_fund_name(html)
    if fund_name:
        result["fund_name"] = fund_name

    # NAV
    nav = parse_nav(html)
    if nav is None:
        return {
            "error": "Could not extract NAV from page",
            "fund_code": fund_code,
            "debug": "NAV pattern not matched",
        }

    result["nav"] = nav
    result["currency"] = "THB"

    # Sell and buyback prices
    sell_price = parse_sell_price(html)
    if sell_price:
        result["sell_price"] = sell_price

    buyback_price = parse_buyback_price(html)
    if buyback_price:
        result["buyback_price"] = buyback_price

    # Thai date → also set canonical "date" field (ISO) for ScraperManager.make_result
    thai_date = parse_thai_date(html)
    if thai_date:
        result["as_of_date_th"] = thai_date
        iso = thai_date_to_iso(thai_date)
        if iso:
            result["as_of_date"] = iso
            result["date"] = iso

    return result


def get_nav(fund_code: str = "K-ATECH") -> dict:
    """
    Fetch current NAV for a Kasikorn Asset mutual fund.
    Uses only stdlib - no requests/bs4 needed.

    Args:
        fund_code: Fund code (e.g., K-ATECH, K-GTECH, etc.)

    Returns:
        dict with nav data or error info
    """
    html, error = fetch_fund_page(fund_code)
    if error:
        return {"error": error, "fund_code": fund_code}

    return parse_nav_data(html, fund_code)
