"""
CLI entry point for GTA Gold Price scraper.
"""
import sys
import json

from .scraper import get_gold_prices


def main():
    """CLI main function."""
    output_format = sys.argv[1] if len(sys.argv) > 1 else "human"

    print("Fetching gold prices from Gold Traders Association...", file=sys.stderr)
    data = get_gold_prices()

    if "error" in data:
        print(f"ERROR: {data['error']}", file=sys.stderr)
        if "debug" in data:
            print(f"Debug: {data['debug']}", file=sys.stderr)
        sys.exit(1)

    if output_format == "json":
        print(json.dumps(data, indent=2, ensure_ascii=False))
    else:
        # Human readable
        print("Gold Traders Association (GTA) Prices")
        if "as_of_date_th" in data:
            line = f"As of: {data['as_of_date_th']}"
            if "as_of_time" in data:
                line += f" @ {data['as_of_time']}"
            print(line)
        print()

        bar = data.get("gold_bar_965", {})
        print("Gold Bar 96.5% (ทองคำแท่ง):")
        print(f"  Sell (ขายออก): {bar.get('sell_price'):,.2f} THB")
        print(f"  Buy  (รับซื้อ): {bar.get('buy_price'):,.2f} THB")
        print()

        orn = data.get("gold_ornament_965")
        if orn:
            print("Gold Ornament 96.5% (ทองรูปพรรณ):")
            print(f"  Sell (ขายออก): {orn.get('sell_price'):,.2f} THB")
            print(f"  Tax Base:      {orn.get('tax_base'):,.2f} THB")
            print()

        print(f"Fetched at: {data['timestamp']}")


if __name__ == "__main__":
    main()
