"""
CLI entry point for Portfolio Manager.
"""
import argparse
import json
import sys
from pathlib import Path

from .portfolio import PortfolioManager


def main():
    parser = argparse.ArgumentParser(description="Portfolio Manager CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    # Create
    create_p = sub.add_parser("create", help="Create a new portfolio")
    create_p.add_argument("--user", required=True, help="User ID")

    # Get
    get_p = sub.add_parser("get", help="Get portfolio data")
    get_p.add_argument("--user", required=True, help="User ID")

    # Buy
    buy_p = sub.add_parser("buy", help="Execute a buy order")
    buy_p.add_argument("--user", required=True, help="User ID")
    buy_p.add_argument("--symbol", required=True)
    buy_p.add_argument("--asset-class", default="FUND", choices=["STOCK", "FUND", "GOLD", "CRYPTO", "BOND"], dest="class_")
    buy_p.add_argument("--qty", type=float, required=True, help="Quantity")
    buy_p.add_argument("--price", type=float, required=True)
    buy_p.add_argument("--currency", default="THB")
    buy_p.add_argument("--broker", required=True)
    buy_p.add_argument("--account", default="default")
    buy_p.add_argument("--fund-path", default=None, help="Scraper lookup path (e.g. 00788/UIFT-N)")
    buy_p.add_argument("--fees", type=float, default=0)
    buy_p.add_argument("--date", default=None)
    buy_p.add_argument("--note", default="")
    buy_p.add_argument("--tags", default="", help="Comma-separated tags")

    # Sell
    sell_p = sub.add_parser("sell", help="Execute a sell order")
    sell_p.add_argument("--user", required=True, help="User ID")
    sell_p.add_argument("--symbol", required=True)
    sell_p.add_argument("--asset-class", default="FUND", choices=["STOCK", "FUND", "GOLD", "CRYPTO", "BOND"], dest="class_")
    sell_p.add_argument("--qty", type=float, required=True, help="Quantity")
    sell_p.add_argument("--price", type=float, required=True)
    sell_p.add_argument("--currency", default="THB")
    sell_p.add_argument("--broker", required=True)
    sell_p.add_argument("--account", default="default")
    sell_p.add_argument("--fund-path", default=None, help="Scraper lookup path (e.g. 00788/UIFT-N)")
    sell_p.add_argument("--fees", type=float, default=0)
    sell_p.add_argument("--date", default=None)
    sell_p.add_argument("--note", default="")
    sell_p.add_argument("--tags", default="")

    # Update prices
    update_p = sub.add_parser("update-prices", help="Update prices from price data JSON")
    update_p.add_argument("--user", required=True, help="User ID")
    update_p.add_argument("--prices", required=True, help='JSON object: {"SYMBOL": {"price": 9.26, "date": "2026-04-27", "sell_price": 9.40, "redemption_price": 9.26}}')

    # Migrate
    migrate_p = sub.add_parser("migrate", help="Migrate legacy positions from JSON file")
    migrate_p.add_argument("--user", required=True, help="User ID")
    migrate_p.add_argument("--file", required=True, help="Path to JSON file with legacy positions array")

    args = parser.parse_args()

    # Determine base path
    pm = PortfolioManager()

    if args.command == "create":
        result = pm.create_portfolio(args.user)
        print(json.dumps(result, indent=2, ensure_ascii=False))

    elif args.command == "get":
        result = pm.get_portfolio(args.user)
        print(json.dumps(result, indent=2, ensure_ascii=False))

    elif args.command == "buy":
        tags = [t.strip() for t in args.tags.split(",") if t.strip()] if args.tags else []
        order = {
            "symbol": args.symbol,
            "class": args.class_,
            "quantity": args.qty,
            "price": args.price,
            "currency": args.currency,
            "broker": args.broker,
            "account": args.account,
            "fees": args.fees,
            "date": args.date,
            "note": args.note,
            "tags": tags,
        }
        if args.fund_path:
            order["fundPath"] = args.fund_path
        result = pm.buy(args.user, order)
        print(json.dumps(result, indent=2, ensure_ascii=False))

    elif args.command == "sell":
        tags = [t.strip() for t in args.tags.split(",") if t.strip()] if args.tags else []
        order = {
            "symbol": args.symbol,
            "class": args.class_,
            "quantity": args.qty,
            "price": args.price,
            "currency": args.currency,
            "broker": args.broker,
            "account": args.account,
            "fees": args.fees,
            "date": args.date,
            "note": args.note,
            "tags": tags,
        }
        if args.fund_path:
            order["fundPath"] = args.fund_path
        result = pm.sell(args.user, order)
        print(json.dumps(result, indent=2, ensure_ascii=False))

    elif args.command == "update-prices":
        price_data = json.loads(args.prices)
        result = pm.update_prices(args.user, price_data)
        print(json.dumps(result, indent=2, ensure_ascii=False))

    elif args.command == "migrate":
        with open(args.file, "r", encoding="utf-8") as f:
            legacy = json.load(f)
        result = pm.migrate(args.user, legacy)
        print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
