"""
CLI entry point for Yahoo Finance scraper.
"""
import sys
import json

from .scraper import get_price


def main():
    """CLI main function."""
    symbol = sys.argv[1] if len(sys.argv) > 1 else "ABR"
    output_format = sys.argv[2] if len(sys.argv) > 2 else "human"

    print(f"Fetching price for {symbol} from Yahoo Finance...", file=sys.stderr)
    data = get_price(symbol)

    if "error" in data:
        print(f"ERROR: {data['error']}", file=sys.stderr)
        if "debug" in data:
            print(f"Debug: {data['debug']}", file=sys.stderr)
        sys.exit(1)

    if output_format == "json":
        print(json.dumps(data, indent=2, ensure_ascii=False))
    else:
        print(f"Symbol: {data['symbol']}")
        print(f"Price: {data['price']} {data['currency']}")
        print(f"Date: {data['date']}")
        print(f"Fetched at: {data['timestamp']}")


if __name__ == "__main__":
    main()
