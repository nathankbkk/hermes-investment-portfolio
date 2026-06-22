"""
Yahoo Finance Stock Price Scraper (stdlib only - no external deps)
Fetches current market prices AND historical OHLC bars for US stocks and ETFs.
"""

from datetime import datetime, timezone
import urllib.request
import json
import time

BASE_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?interval={interval}&range={range}"

DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "application/json",
}


def fetch_chart(
    symbol: str,
    interval: str = "1d",
    range_: str = "1d",
) -> tuple[dict | None, str | None]:
    """
    Fetch Yahoo Finance chart data for a symbol.

    Args:
        symbol: Ticker (e.g. SCHD, AAPL, USDTHB=X)
        interval: Chart interval — "1d", "1wk", "1mo" (default "1d")
        range_: How far back — "1d", "5d", "1mo", "3mo", "6mo", "1y", "2y", "5y" (default "1d")

    Returns:
        Tuple of (chart_data, error_message)
        On success: (dict, None)
        On failure: (None, error_message)
    """
    url = BASE_URL.format(symbol=symbol, interval=interval, range=range_)
    req = urllib.request.Request(url, headers=DEFAULT_HEADERS)

    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8")), None
    except Exception as e:
        return None, f"Failed to fetch chart data: {e}"


def parse_price(chart_data: dict, symbol: str) -> dict | None:
    """
    Extract current (most-recent) price from Yahoo Finance chart response.
    Used for snapshot / live price fetch.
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


def parse_ohlc_bars(chart_data: dict) -> list[dict] | None:
    """
    Extract OHLC bars (timestamp, open, high, low, close, volume) from Yahoo chart data.

    Yahoo returns bars as parallel arrays under result[0]["indicators"]["quote"][0].
    Timestamps are Unix epoch seconds. We convert to ISO date strings.

    Returns:
        List of bar dicts sorted oldest→newest, or None if no data.
        Each bar: { date: "YYYY-MM-DD", open, high, low, close, volume }
    """
    result_list = chart_data.get("chart", {}).get("result", [])
    if not result_list:
        return None

    result = result_list[0]
    timestamps = result.get("timestamp", [])
    quote = result.get("indicators", {}).get("quote", [{}])[0]

    if not timestamps or not quote:
        return None

    opens = quote.get("open", [])
    highs = quote.get("high", [])
    lows = quote.get("low", [])
    closes = quote.get("close", [])
    volumes = quote.get("volume", [])

    bars = []
    for i, ts in enumerate(timestamps):
        date_str = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")
        bar = {
            "date": date_str,
            "open": round(float(opens[i]), 6) if opens and opens[i] is not None else None,
            "high": round(float(highs[i]), 6) if highs and highs[i] is not None else None,
            "low": round(float(lows[i]), 6) if lows and lows[i] is not None else None,
            "close": round(float(closes[i]), 6) if closes and closes[i] is not None else None,
            "volume": int(volumes[i]) if volumes and volumes[i] is not None else 0,
        }
        bars.append(bar)

    return bars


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
        "source_url": BASE_URL.format(symbol=symbol, interval="1d", range_="1d"),
    }


def get_historical_bars(
    symbol: str,
    interval: str = "1d",
    range_: str = "3mo",
) -> tuple[list[dict] | None, str | None]:
    """
    Fetch historical OHLC bars for a US stock/ETF from Yahoo Finance.

    Args:
        symbol: Ticker (e.g., SCHD, USDTHB=X)
        interval: "1d" (daily) or "1wk" (weekly) — default "1d"
        range_: How far back — "1mo", "3mo", "6mo", "1y", "2y", "5y" — default "3mo"

    Returns:
        Tuple of (list of bars, error_message).
        Bars are oldest-first. Each bar: { date, open, high, low, close, volume }
        On failure: (None, error_message)
    """
    # Rate limit: Yahoo sometimes 429s on rapid back-to-back calls
    time.sleep(0.3)

    data, error = fetch_chart(symbol, interval=interval, range_=range_)
    if error:
        return None, error

    bars = parse_ohlc_bars(data)
    if bars is None:
        return None, f"No OHLC bars returned for {symbol}"

    return bars, None
