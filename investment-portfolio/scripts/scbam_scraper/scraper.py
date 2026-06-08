"""
SCB Asset Management (SCBAM) Fund NAV Scraper
Fetches current NAV for SCB-* funds from scbam.com

URL structure:
  https://www.scbam.com/th/fund/<category>/fund-information/<slug>

Categories: interesting-fund, term-fund, foreign-investment-fund, morningstar, etc.
Slug: fund code lowercased, '&' → '-and-'

Example funds:
  SCBFIXEDA  → interesting-fund/scbfixeda
  SCBKEQTGE  → interesting-fund/scbkegtge
  SCBGHC     → foreign-investment-fund/scbghc
  SCBS&P500  → morningstar/scbs-p500
"""
from datetime import datetime, timezone
import urllib.request
import re
import sys

sys.path.insert(0, str(__file__).rsplit("/", 2)[0])

BASE_URL = "https://www.scbam.com/th/fund/{category}/fund-information/{slug}"

DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

# Known category map: fund_code prefix/pattern → category
# More specific patterns first
CATEGORY_MAP = [
    # Morningstar foreign equity funds
    (re.compile(r"^SCBS&P500", re.IGNORECASE), "morningstar", "scbs-p500"),
    (re.compile(r"^SCBRMS&P500", re.IGNORECASE), "morningstar", "scbrms-p500"),
    (re.compile(r"^SCBAUTO", re.IGNORECASE), "morningstar", None),
    (re.compile(r"^SCBAXJ", re.IGNORECASE), "foreign-investment-fund", None),
    (re.compile(r"^SCBBLNE", re.IGNORECASE), "foreign-investment-fund", None),
    (re.compile(r"^SCBCE", re.IGNORECASE), "foreign-investment-fund", None),
    (re.compile(r"^SCBGG", re.IGNORECASE), "foreign-investment-fund", None),
    (re.compile(r"^SCBGL", re.IGNORECASE), "foreign-investment-fund", None),
    (re.compile(r"^SCBGR", re.IGNORECASE), "foreign-investment-fund", None),
    (re.compile(r"^SCBINDIA", re.IGNORECASE), "foreign-investment-fund", None),
    (re.compile(r"^SCBKEQTGE", re.IGNORECASE), "interesting-fund", "scbkegtge"),
    (re.compile(r"^SCBGHC", re.IGNORECASE), "foreign-investment-fund", "scbghc"),
    (re.compile(r"^SCBPMO", re.IGNORECASE), "foreign-investment-fund", None),
    (re.compile(r"^SCBSNA", re.IGNORECASE), "foreign-investment-fund", None),
    (re.compile(r"^SCBRM", re.IGNORECASE), "foreign-investment-fund", None),
    (re.compile(r"^SCBRF", re.IGNORECASE), "term-fund", None),
    (re.compile(r"^PVDF", re.IGNORECASE), "term-fund", None),
    # Default: interesting-fund (covers SCBFIXEDA and most fixed-income)
    (re.compile(r"^SCB.*"), "interesting-fund", None),
]


def fund_code_to_slug(fund_code: str) -> str:
    """Convert fund code to URL slug: lowercase, & → -and-"""
    return fund_code.lower().replace("&", "-and-")


def find_category_and_slug(fund_code: str) -> tuple[str, str]:
    """
    Determine SCBAM category and URL slug for a fund code.
    Returns (category, slug) or raises ValueError.
    """
    for pattern, category, known_slug in CATEGORY_MAP:
        if pattern.match(fund_code):
            slug = known_slug if known_slug else fund_code_to_slug(fund_code)
            return category, slug
    raise ValueError(f"Unknown SCBAM fund code: {fund_code}")


def search_fund_category(fund_code: str) -> tuple[str, str] | None:
    """
    Fallback: use SCBAM's search to discover the correct category and slug.
    Returns (category, slug) or None if not found.
    """
    import urllib.parse
    search_url = f"https://www.scbam.com/th/search/{urllib.parse.quote(fund_code)}"
    req = urllib.request.Request(search_url, headers=DEFAULT_HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            html = resp.read().decode("utf-8")
    except Exception:
        return None

    # Look for fund-information link with this fund code
    slug = fund_code_to_slug(fund_code)
    pattern = re.compile(
        r'href="https://www\.scbam\.com/th/fund/([^/]+)/fund-information/([^"]+)"'
    )
    for match in pattern.finditer(html):
        category, found_slug = match.group(1), match.group(2)
        if found_slug == slug or slug in found_slug or found_slug in slug:
            return category, found_slug
    return None


def fetch_fund_page(fund_code: str) -> tuple[str | None, str | None]:
    """
    Fetch raw HTML for a fund page.

    Returns:
        Tuple of (html_content, error_message)
        On success: (html, None)
        On failure: (None, error_message)
    """
    try:
        category, slug = find_category_and_slug(fund_code)
    except ValueError:
        # Try search fallback
        result = search_fund_category(fund_code)
        if result is None:
            return None, f"Could not find category for fund code: {fund_code}"
        category, slug = result

    url = BASE_URL.format(category=category, slug=slug)
    req = urllib.request.Request(url, headers=DEFAULT_HEADERS)

    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            html = resp.read().decode("utf-8")
            # Detect "not found" page
            if "<title> | " in html or "ไม่พบหน้า" in html or "Page Not Found" in html:
                # Try search fallback
                result = search_fund_category(fund_code)
                if result:
                    category, slug = result
                    url = BASE_URL.format(category=category, slug=slug)
                    req = urllib.request.Request(url, headers=DEFAULT_HEADERS)
                    with urllib.request.urlopen(req, timeout=30) as resp2:
                        html = resp2.read().decode("utf-8")
                else:
                    return None, f"Fund page not found: {fund_code}"
            return html, None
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
    """
    Extract NAV from SCBAM HTML page.
    NAV value appears in multiple places:
      - มูลค่าหน่วยลงทุน  → 11.2688
      - ราคาซื้อคืน        → 11.2688
    Returns the NAV (primary) or buyback price as fallback.
    """
    # Primary: NAV value near "มูลค่าหน่วยลงทุน"
    # Pattern: label followed by <h2>value</h2> or similar
    nav_pattern = re.compile(
        r"มูลค่าหน่วยลงทุน\s*(?:<[^>]+>\s*)*"
        r"(?:<h[234][^>]*>\s*)?([0-9]+\.[0-9]+)\s*(?:</h[234]>)?",
        re.IGNORECASE | re.DOTALL,
    )
    match = nav_pattern.search(html)
    if match:
        return float(match.group(1))

    # Fallback: ราคาซื้อคืน (buyback/redemption price)
    buyback_pattern = re.compile(
        r"ราคาซื้อคืน\s*(?:<[^>]+>\s*)*"
        r"(?:<h[234][^>]*>\s*)?([0-9]+\.[0-9]+)\s*(?:</h[234]>)?",
        re.IGNORECASE | re.DOTALL,
    )
    match = buyback_pattern.search(html)
    if match:
        return float(match.group(1))

    # Last resort: any 2-4 decimal number in a reasonable NAV range
    broad_pattern = re.compile(r">\s*([0-9]+\.[0-9]{4})\s*<")
    for m in broad_pattern.finditer(html):
        val = float(m.group(1))
        if 1.0 <= val <= 500.0:
            return val

    return None


def parse_nav_data(html: str, fund_code: str) -> dict:
    """
    Parse all NAV data from SCBAM HTML page.

    Returns dict with nav data or error info.
    """
    result = {
        "fund_code": fund_code,
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "source": "scbam_scraper",
    }

    # Fund name
    fund_name = parse_fund_name(html)
    if fund_name:
        result["fund_name"] = fund_name

    # NAV
    nav = parse_nav(html)
    if nav is None:
        return {
            "error": "Could not extract NAV from SCBAM page",
            "fund_code": fund_code,
            "debug": "NAV pattern not matched",
        }

    result["nav"] = nav
    result["currency"] = "THB"

    return result


def get_nav(fund_code: str = "SCBFIXEDA") -> dict:
    """
    Fetch current NAV for an SCBAM mutual fund.

    Args:
        fund_code: Fund code (e.g., SCBFIXEDA, SCBKEQTGE, SCBGHC, SCBS&P500)

    Returns:
        dict with nav data or error info
    """
    html, error = fetch_fund_page(fund_code)
    if error:
        return {"error": error, "fund_code": fund_code}

    return parse_nav_data(html, fund_code)
