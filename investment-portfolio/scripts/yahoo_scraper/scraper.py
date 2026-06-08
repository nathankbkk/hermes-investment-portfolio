"""
Yahoo Finance Stock Price Scraper (stdlib only - no external deps)
Fetches current market prices for US stocks and ETFs.
"""
from datetime import datetime, timezone
import urllib.request
import json


BASE_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?interval=1d&range=1d"

DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "application/json",
}


def fetch_chart(symbol: str) -> tuple[dict | None, str | None]:
    """
    Fetch Yahoo Finance chart data for a symbol.

    Returns:
        Tuple of (chart_data, error_message)
        On success: (dict, None)
        On failure: (None, error_message)
    """
    url = BASE_URL.format(symbol=symbol)
    req = urllib.request.Request(url, headers=DEFAULT_HEADERS)

    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8")), None
    except Exception as e:
        return None, f"Failed to fetch chart data: {e}"


def parse_price(chart_data: dict, symbol: str) -> dict | None:
    """
    Extract price from Yahoo Finance chart response.

    Returns dict with price data or None if not found.
    """
    result_list = chart_data.get("chart", {}).get("result", [])
    if not result_list:
        return None

    meta = result_list[0].get("meta", {})
    price = meta.get("regularMarketPrice")
    if price is None:
        return None

    # Convert epoch timestamp to date
    ts = meta.get("regularMarketTime")
    if ts:
        date_str = datetime.fromtimestamp(ts).strftime("%Y-%m-%d")
    else:
        date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    return {
        "price": float(price),
        "date": date_str,
        "currency": "USD",
    }


def get_price(symbol: str) -> dict:
    """
    Fetch current market price for a US stock/ETF from Yahoo Finance.
    Uses only stdlib - no requests needed.

    Args:
        symbol: Ticker symbol (e.g., ABR, O, SCHD, AAPL)

    Returns:
        dict with price data or error info
    """
    data, error = fetch_chart(symbol)
    if error:
        return {"error": error, "symbol": symbol}

    price_data = parse_price(data, symbol)
    if price_data is None:
        return {
            "error": "Could not extract price from chart data",
            "symbol": symbol,
            "debug": "regularMarketPrice not found in response",
        }

    return {
        "symbol": symbol,
        "price": price_data["price"],
        "currency": price_data["currency"],
        "date": price_data["date"],
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "source_url": BASE_URL.format(symbol=symbol),
    }
