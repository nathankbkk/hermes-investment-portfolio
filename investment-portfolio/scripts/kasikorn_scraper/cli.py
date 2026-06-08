"""
CLI entry point for Kasikorn NAV scraper.
"""
import sys
import json

from .scraper import get_nav


def main():
    """CLI main function."""
    # Get fund code from args or default to K-ATECH
    fund_code = sys.argv[1] if len(sys.argv) > 1 else "K-ATECH"
    output_format = sys.argv[2] if len(sys.argv) > 2 else "human"
    
    print(f"Fetching NAV for {fund_code}...", file=sys.stderr)
    data = get_nav(fund_code)
    
    if "error" in data:
        print(f"ERROR: {data['error']}", file=sys.stderr)
        if "debug" in data:
            print(f"Debug: {data['debug']}", file=sys.stderr)
        sys.exit(1)
    
    if output_format == "json":
        print(json.dumps(data, indent=2, ensure_ascii=False))
    else:
        # Human readable
        print(f"Fund: {data.get('fund_name', data['fund_code'])}")
        print(f"NAV: {data['nav']} {data['currency']}")
        if "sell_price" in data:
            print(f"Sell Price: {data['sell_price']} THB")
        if "buyback_price" in data:
            print(f"Buyback Price: {data['buyback_price']} THB")
        if "as_of_date_th" in data:
            print(f"As of: {data['as_of_date_th']}")
        print(f"Fetched at: {data['timestamp']}")


if __name__ == "__main__":
    main()
