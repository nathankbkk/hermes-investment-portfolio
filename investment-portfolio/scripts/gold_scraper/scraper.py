"""
Gold Traders Association (GTA) Gold Price Scraper (stdlib only)
Fetches current gold prices from the Gold Traders Association of Thailand.
"""
from datetime import datetime, timezone
import urllib.request
import json
import sys
sys.path.insert(0, str(__file__).rsplit("/", 2)[0])
from scraper_manager.thai_date import thai_date_to_iso


API_URL = "https://www.goldtraders.or.th/api/GoldPrices/Latest?readjson=false"

DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "application/json",
    "Accept-Language": "en-US,en;q=0.9",
}


def fetch_api() -> tuple[dict | None, str | None]:
    """
    Fetch gold price data from the GTA JSON API.

    Returns:
        Tuple of (data_dict, error_message)
        On success: (data, None)
        On failure: (None, error_message)
    """
    req = urllib.request.Request(API_URL, headers=DEFAULT_HEADERS)

    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8")), None
    except Exception as e:
        return None, f"Failed to fetch API: {e}"


def parse_all(data: dict) -> dict:
    """
    Parse gold price data from API JSON response.

    Returns dict with gold data or error info.
    """
    result = {
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "source_url": API_URL,
        "currency": "THB",
        "unit": "BAHT",  # Thai gold weight standard: 1 BAHT = 15.244g
        "weight_grams": 15.244,  # grams per baht for reference
    }

    # Date from asTime field (ISO format)
    as_time = data.get("asTime")
    if as_time:
        result["as_of_date"] = as_time[:10]
        result["date"] = as_time[:10]
        result["as_of_time"] = as_time[11:16] if len(as_time) > 10 else None

    # Gold bar (ทองคำแท่ง 96.5%) — bL = Bar Local 96.5%
    bl_sell = data.get("bL_SellPrice")
    bl_buy = data.get("bL_BuyPrice")
    if bl_sell is None or bl_buy is None:
        return {
            "error": "Could not extract gold bar prices from API",
            "debug": "bL_SellPrice or bL_BuyPrice missing from response",
        }

    result["gold_bar_965"] = {
        "sell_price": float(bl_sell),
        "buy_price": float(bl_buy),
    }

    # Gold ornament (ทองรูปพรรณ 96.5%) — oM965 = Ornament 96.5%
    om_sell = data.get("oM965_SellPrice")
    om_buy = data.get("oM965_BuyPrice")
    if om_sell is not None and om_buy is not None:
        result["gold_ornament_965"] = {
            "sell_price": float(om_sell),
            "buy_price": float(om_buy),
        }

    # Additional metadata
    result["gold_spot"] = data.get("goldSpot")
    result["usd_thb_rate"] = data.get("bahtPerUSD")
    result["price_change"] = data.get("priceChangeFromPrevDayLast")
    result["seq"] = data.get("seq")

    return result


def get_gold_prices() -> dict:
    """
    Fetch current gold prices from the Gold Traders Association API.
    Uses only stdlib - no requests/bs4 needed.

    Returns:
        dict with gold price data or error info
    """
    data, error = fetch_api()
    if error:
        return {"error": error}

    return parse_all(data)
