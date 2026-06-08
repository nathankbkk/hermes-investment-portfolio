"""Pure math functions for portfolio calculations. No file I/O, no validation."""


def calculate_avg_cost(old_qty: float, old_avg: float, new_qty: float, new_price: float) -> float:
    """Calculate weighted average cost after buying more units.

    Formula: (old_qty * old_avg + new_qty * new_price) / (old_qty + new_qty)
    """
    total_cost = old_qty * old_avg + new_qty * new_price
    total_qty = old_qty + new_qty
    return total_cost / total_qty


def calculate_unrealized_pl(quantity: float, avg_cost: float, current_price: float) -> dict:
    """Calculate unrealized profit/loss.

    Returns {"unrealizedPL": float, "unrealizedPLPct": float}
    """
    unrealized_pl = quantity * (current_price - avg_cost)
    unrealized_pl_pct = (current_price - avg_cost) / avg_cost if avg_cost else 0.0
    return {"unrealizedPL": unrealized_pl, "unrealizedPLPct": unrealized_pl_pct}


def calculate_market_value(quantity: float, price: float) -> float:
    """Calculate market value of a position."""
    return quantity * price


def calculate_realized_pl(sell_qty: float, sell_price: float, avg_cost: float) -> dict:
    """Calculate realized profit/loss from a sale.

    Returns {"realizedPL": float, "realizedPLPct": float}
    """
    realized_pl = sell_qty * (sell_price - avg_cost)
    realized_pl_pct = (sell_price - avg_cost) / avg_cost
    return {"realizedPL": realized_pl, "realizedPLPct": realized_pl_pct}


def calculate_portfolio_weights(positions: list[dict]) -> list[dict]:
    """Calculate portfolio weights for each position.

    Each position dict must have "marketValueTHB" or "marketValue".
    Prefers marketValueTHB (base currency) so USD and THB positions are
    compared on equal footing. Adds a "weight" field to each position.
    """
    total_value = 0.0
    for position in positions:
        # Prefer marketValueTHB (base currency) over marketValue
        value = position.get("marketValueTHB")
        if value is None:
            value = position.get("marketValue", 0)
        total_value += value

    result = []
    for position in positions:
        pos_copy = dict(position)
        value = pos_copy.get("marketValueTHB")
        if value is None:
            value = pos_copy.get("marketValue", 0)
        pos_copy["weight"] = value / total_value if total_value else 0.0
        result.append(pos_copy)

    return result


def convert_to_thb(amount: float, currency: str, exchange_rates: dict = None) -> float:
    """Convert an amount to THB.

    If currency is "THB", returns amount as-is.
    If exchange_rates provided, looks up rate and multiplies.
    If no rate found, raises ValueError.

    Default exchange_rates handles USD at minimum.
    """
    if currency == "THB":
        return amount

    rates = exchange_rates if exchange_rates is not None else {"USD": 35.0}
    rate = rates.get(currency)
    if rate is None:
        raise ValueError(f"No exchange rate found for currency: {currency}")
    return amount * rate


def recalculate_position(
    position: dict,
    current_price: float,
    current_price_date: str,
    sell_price: float = None,
    redemption_price: float = None,
) -> dict:
    """Update position with new price data and recalculate derived values.

    Recalculates marketValue, marketValueTHB (assumes THB for now),
    unrealizedPL, unrealizedPLPct.
    Updates currentPrice, currentPriceDate, sellingPrice, redemptionPrice if provided.
    """
    pos = dict(position)
    quantity = pos.get("totalQuantity", pos.get("quantity", 0))
    avg_cost = pos.get("avgCost", pos.get("averageCost", 0))
    currency = pos.get("currency", "THB")

    pos["currentPrice"] = current_price
    pos["currentPriceDate"] = current_price_date

    if sell_price is not None:
        pos["sellingPrice"] = sell_price
    if redemption_price is not None:
        pos["redemptionPrice"] = redemption_price

    market_value = calculate_market_value(quantity, current_price)
    pos["marketValue"] = market_value

    # Convert to THB (assume THB for now if currency is THB)
    pos["marketValueTHB"] = convert_to_thb(market_value, currency)

    pl = calculate_unrealized_pl(quantity, avg_cost, current_price)
    pos["unrealizedPL"] = pl["unrealizedPL"]
    pos["unrealizedPLPct"] = pl["unrealizedPLPct"]

    return pos
