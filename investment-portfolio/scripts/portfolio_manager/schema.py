"""Portfolio management schema validation module."""

import re
import uuid


VALID_CLASSES = {"STOCK", "FUND", "GOLD", "CRYPTO", "BOND", "CASH"}
VALID_TX_TYPES = {"BUY", "SELL", "MIGRATION", "DIVIDEND", "SPLIT", "DEPOSIT", "WITHDRAWAL"}
UUID4_REGEX = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$",
    re.IGNORECASE,
)
DATE_REGEX = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _is_non_empty_string(value) -> bool:
    return isinstance(value, str) and len(value.strip()) > 0


def _is_positive_number(value) -> bool:
    return isinstance(value, (int, float)) and value > 0


def _is_non_negative_number(value) -> bool:
    return isinstance(value, (int, float)) and value >= 0


def _is_number(value) -> bool:
    return isinstance(value, (int, float))


def _is_3letter_currency(value) -> bool:
    return isinstance(value, str) and len(value) == 3 and value.isalpha()


def _is_list_of_strings(value) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def validate_position(pos: dict) -> tuple[bool, str]:
    """
    Validate a position dictionary.
    Returns (True, "") if valid, else (False, "error message").
    """
    if not isinstance(pos, dict):
        return False, "Position must be a dict"

    required = {
        "symbol": ("symbol", _is_non_empty_string, "non-empty string"),
        "class": ("class", lambda v: v in VALID_CLASSES, f"one of {sorted(VALID_CLASSES)}"),
        "totalQuantity": ("totalQuantity", _is_non_negative_number, "number >= 0"),
        "avgCost": ("avgCost", _is_positive_number, "number > 0"),
        "currency": ("currency", _is_3letter_currency, "3-letter string"),
        "broker": ("broker", _is_non_empty_string, "non-empty string"),
    }

    for field, (label, check, expected) in required.items():
        if field not in pos:
            return False, f"Missing required field: {label}"
        if not check(pos[field]):
            return False, f"Invalid {label}: expected {expected}, got {pos[field]!r}"

    # Optional field validations
    if "currentPrice" in pos and pos["currentPrice"] is not None:
        if not _is_positive_number(pos["currentPrice"]):
            return False, f"Invalid currentPrice: expected number > 0, got {pos['currentPrice']!r}"

    if "fundPath" in pos and pos["fundPath"] is not None:
        if not _is_non_empty_string(pos["fundPath"]):
            return False, f"Invalid fundPath: expected non-empty string, got {pos['fundPath']!r}"

    if "tags" in pos and pos["tags"] is not None:
        if not _is_list_of_strings(pos["tags"]):
            return False, f"Invalid tags: expected list of strings, got {pos['tags']!r}"

    return True, ""


def validate_transaction(tx: dict) -> tuple[bool, str]:
    """
    Validate a transaction dictionary.
    Returns (True, "") if valid, else (False, "error message").
    """
    if not isinstance(tx, dict):
        return False, "Transaction must be a dict"

    required_fields = [
        ("date", "date", lambda v: isinstance(v, str) and DATE_REGEX.match(v), "YYYY-MM-DD"),
        ("type", "type", lambda v: v in VALID_TX_TYPES, f"one of {sorted(VALID_TX_TYPES)}"),
        ("symbol", "symbol", _is_non_empty_string, "non-empty string"),
        ("quantity", "quantity", _is_number, "number"),
        ("price", "price", _is_positive_number, "number > 0"),
        ("fees", "fees", _is_non_negative_number, "number >= 0"),
        ("currency", "currency", _is_3letter_currency, "3-letter string"),
        ("broker", "broker", _is_non_empty_string, "non-empty string"),
    ]

    for field, label, check, expected in required_fields:
        if field not in tx:
            return False, f"Missing required field: {label}"
        if not check(tx[field]):
            return False, f"Invalid {label}: expected {expected}, got {tx[field]!r}"

    # Validate txId if present (optional for backfill)
    if "txId" in tx:
        if not isinstance(tx["txId"], str) or not UUID4_REGEX.match(tx["txId"]):
            return False, f"Invalid txId: expected UUID v4, got {tx['txId']!r}"

    # Optional field validations
    if "tags" in tx and tx["tags"] is not None:
        if not _is_list_of_strings(tx["tags"]):
            return False, f"Invalid tags: expected list of strings, got {tx['tags']!r}"

    # timestamp is optional but must be string if present
    if "timestamp" in tx and tx["timestamp"] is not None:
        if not isinstance(tx["timestamp"], str):
            return False, f"Invalid timestamp: expected string, got {tx['timestamp']!r}"

    return True, ""


def validate_order(order: dict) -> tuple[bool, str]:
    """
    Validate an order dictionary (buy/sell before recording as transaction).
    Returns (True, "") if valid, else (False, "error message").
    """
    if not isinstance(order, dict):
        return False, "Order must be a dict"

    required_fields = [
        ("symbol", "symbol", _is_non_empty_string, "non-empty string"),
        ("class", "class", lambda v: v in VALID_CLASSES, f"one of {sorted(VALID_CLASSES)}"),
        ("quantity", "quantity", _is_positive_number, "number > 0"),
        ("price", "price", _is_positive_number, "number > 0"),
        ("currency", "currency", _is_3letter_currency, "3-letter string"),
        ("broker", "broker", _is_non_empty_string, "non-empty string"),
    ]

    for field, label, check, expected in required_fields:
        if field not in order:
            return False, f"Missing required field: {label}"
        if not check(order[field]):
            return False, f"Invalid {label}: expected {expected}, got {order[field]!r}"

    # Optional field validations
    if "fees" in order and order["fees"] is not None:
        if not _is_non_negative_number(order["fees"]):
            return False, f"Invalid fees: expected number >= 0, got {order['fees']!r}"

    if "tags" in order and order["tags"] is not None:
        if not _is_list_of_strings(order["tags"]):
            return False, f"Invalid tags: expected list of strings, got {order['tags']!r}"

    return True, ""


def sanitize_position(pos: dict) -> dict:
    """
    Ensure all required fields exist with sensible defaults.
    Fill missing optional fields with None or default values.
    Returns cleaned dict.
    """
    cleaned = dict(pos) if isinstance(pos, dict) else {}

    # Required fields with defaults
    cleaned.setdefault("symbol", "")
    cleaned.setdefault("class", "STOCK")
    cleaned.setdefault("totalQuantity", 0)
    cleaned.setdefault("avgCost", 0.0)
    cleaned.setdefault("currency", "THB")
    cleaned.setdefault("broker", "default")

    # Optional fields
    optional_defaults = {
        "currentPrice": None,
        "sellingPrice": None,
        "redemptionPrice": None,
        "marketValue": None,
        "marketValueTHB": None,
        "unrealizedPL": None,
        "unrealizedPLPct": None,
        "weight": None,
        "dataSource": None,
        "fundPath": None,
        "daysHeld": None,
        "account": None,
        "note": None,
        "tags": [],
    }

    for field, default in optional_defaults.items():
        cleaned.setdefault(field, default)

    return cleaned
