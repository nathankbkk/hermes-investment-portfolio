"""
CLI entry point for UOBAM NAV scraper.
"""
import sys
import json

from .scraper import get_nav


def main():
    """CLI main function."""
    # Get fund path from args or default to UIFT-N
    fund_path = sys.argv[1] if len(sys.argv) > 1 else "00788/UIFT-N"
    output_format = sys.argv[2] if len(sys.argv) > 2 else "human"

    print(f"Fetching NAV for {fund_path}...", file=sys.stderr)
    data = get_nav(fund_path)

    if "error" in data:
        print(f"ERROR: {data['error']}", file=sys.stderr)
        if "debug" in data:
            print(f"Debug: {data['debug']}", file=sys.stderr)
        sys.exit(1)

    if output_format == "json":
        print(json.dumps(data, indent=2, ensure_ascii=False))
    else:
        # Human readable
        print(f"Fund: {data.get('fund_name', data['fund_path'])}")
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
