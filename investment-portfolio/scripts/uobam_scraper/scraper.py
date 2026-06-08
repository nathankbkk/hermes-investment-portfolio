"""
UOBAM Fund NAV Scraper (stdlib only - no external deps)
Fetches current NAV for UOB Asset Management funds from uobam.co.th.
"""
from datetime import datetime, timezone
import urllib.request
import re
import sys
sys.path.insert(0, str(__file__).rsplit("/", 2)[0])
from scraper_manager.thai_date import thai_date_to_iso


BASE_URL = "https://www.uobam.co.th/th/mutual-fund/{fund_path}"

DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


def fetch_fund_page(fund_path: str) -> tuple[str | None, str | None]:
    """
    Fetch raw HTML for a UOBAM fund page.

    Args:
        fund_path: Path after /th/mutual-fund/, e.g. "00788/UIFT-N"

    Returns:
        Tuple of (html_content, error_message)
        On success: (html, None)
        On failure: (None, error_message)
    """
    url = BASE_URL.format(fund_path=fund_path)
    req = urllib.request.Request(url, headers=DEFAULT_HEADERS)

    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            # Check if we got redirected to 404
            final_url = resp.geturl()
            if "404" in final_url or "error" in final_url:
                return None, f"Fund page not found (redirected to {final_url})"
            return resp.read().decode("utf-8"), None
    except Exception as e:
        return None, f"Failed to fetch page: {e}"


def parse_fund_name(html: str) -> str | None:
    """Extract fund name from page."""
    # Look for fund name near the title or header
    title_match = re.search(r"<title[^>]*>(.*?)</title>", html, re.DOTALL)
    if title_match:
        title = re.sub(r"<[^>]+>", "", title_match.group(1))
        title = re.sub(r"\s+", " ", title).strip()
        # UOBAM titles are like "N - UOB Asset Management" — not useful
        # Try to find the fund name in the page body
        pass

    # Look for h1 or prominent header with the fund code
    h1_match = re.search(
        r'<h1[^>]*>(.*?)</h1>',
        html, re.DOTALL | re.IGNORECASE
    )
    if h1_match:
        name = re.sub(r"<[^>]+>", "", h1_match.group(1))
        name = re.sub(r"\s+", " ", name).strip()
        if name and name != "N":
            return name

    # Search for the fund code pattern in text
    fund_match = re.search(r'(U[\w-]+)\s*-\s*([^<]{3,50})', html)
    if fund_match:
        return f"{fund_match.group(1)} - {fund_match.group(2).strip()}"

    return None


def parse_nav(html: str) -> float | None:
    """Extract NAV (มูลค่าหน่วยลงทุน) from HTML."""
    # Primary: look for declared-nav-show class
    nav_pattern = re.compile(
        r'declared-nav-show[^>]*>\s*([0-9]+\.[0-9]+)\s*<span[^>]*>THB</span>',
        re.IGNORECASE | re.DOTALL
    )
    match = nav_pattern.search(html)
    if match:
        return float(match.group(1))

    # Fallback: search near "มูลค่าหน่วยลงทุน" text
    fallback = re.search(
        r'มูลค่าหน่วยลงทุน.*?([0-9]+\.[0-9]{3,4})',
        html, re.DOTALL | re.IGNORECASE
    )
    if fallback:
        return float(fallback.group(1))

    return None


def parse_sell_price(html: str) -> float | None:
    """Extract sell price (ราคาขาย) from HTML."""
    match = re.search(
        r'ราคาขาย\s*</div>\s*<div[^>]*>([0-9]+\.[0-9]+)</div>',
        html, re.DOTALL | re.IGNORECASE
    )
    if match:
        return float(match.group(1))

    # Broader fallback
    broad = re.findall(
        r'ราคาขาย.*?([0-9]+\.[0-9]{3,4})',
        html, re.DOTALL | re.IGNORECASE
    )
    if broad:
        return float(broad[0])

    return None


def parse_buyback_price(html: str) -> float | None:
    """Extract buyback price (ราคารับซื้อคืน) from HTML."""
    match = re.search(
        r'ราคารับซื้อคืน\s*</div>\s*<div[^>]*>([0-9]+\.[0-9]+)</div>',
        html, re.DOTALL | re.IGNORECASE
    )
    if match:
        return float(match.group(1))

    # Broader fallback
    broad = re.findall(
        r'ราคารับซื้อคืน.*?([0-9]+\.[0-9]{3,4})',
        html, re.DOTALL | re.IGNORECASE
    )
    if broad:
        return float(broad[0])

    return None


def parse_thai_date(html: str) -> str | None:
    """Extract Thai date (e.g. '24 เม.ย. 2569') from HTML."""
    # Look for date near NAV or in page
    match = re.search(
        r'(\d{1,2}\s+(?:ม\.ค\.|ก\.พ\.|มี\.ค\.|เม\.ย\.|พ\.ค\.|มิ\.ย\.|ก\.ค\.|ส\.ค\.|ก\.ย\.|ต\.ค\.|พ\.ย\.|ธ\.ค\.)\s+\d{4})',
        html
    )
    if match:
        return match.group(1)

    return None


def parse_nav_data(html: str, fund_path: str) -> dict:
    """
    Parse all NAV data from HTML.

    Returns dict with nav data or error info.
    """
    result = {
        "fund_path": fund_path,
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "source_url": BASE_URL.format(fund_path=fund_path),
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
            "fund_path": fund_path,
            "debug": "NAV pattern not matched for มูลค่าหน่วยลงทุน",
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


def get_nav(fund_path: str = "00788/UIFT-N") -> dict:
    """
    Fetch current NAV for a UOB Asset Management mutual fund.
    Uses only stdlib - no requests/bs4 needed.

    Args:
        fund_path: Fund path after /th/mutual-fund/, e.g. "00788/UIFT-N"

    Returns:
        dict with nav data or error info
    """
    html, error = fetch_fund_page(fund_path)
    if error:
        return {"error": error, "fund_path": fund_path}

    return parse_nav_data(html, fund_path)
