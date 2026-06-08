"""Watchlist management core logic with file-based JSON storage."""

import json
import os
import uuid
from datetime import datetime
from pathlib import Path

from portfolio_manager.schema import VALID_CLASSES, _is_non_empty_string, _is_positive_number, _is_non_negative_number, _is_3letter_currency, _is_list_of_strings


def _today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _atomic_write_json(path: Path, data: dict) -> None:
    """Write JSON atomically via temp file + rename."""
    temp_path = path.with_suffix(".tmp")
    with open(temp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(str(temp_path), str(path))


class WatchlistManager:
    """Manages per-portfolio watchlists stored as watchlist.json."""

    def __init__(self, base_path: str = None):
        if base_path is None:
            import sys
            sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
            from _workspace import get_workspace_root, bootstrap_workspace
            ws = get_workspace_root()
            bootstrap_workspace(ws)
            self.base_path = ws / "portfolio"
        else:
            self.base_path = Path(base_path)
        self.base_path.mkdir(parents=True, exist_ok=True)

    def _watchlist_path(self, portfolio: str) -> Path:
        safe = portfolio.replace("/", "_").replace("\\", "_")
        return self.base_path / safe / "watchlist.json"

    def _read_watchlist(self, portfolio: str) -> list[dict]:
        path = self._watchlist_path(portfolio)
        if not path.exists():
            return []
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data.get("watchlist", []) if isinstance(data, dict) else []

    def _write_watchlist(self, portfolio: str, items: list[dict]) -> None:
        path = self._watchlist_path(portfolio)
        path.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write_json(path, {"watchlist": items})

    # -- public API --

    def get_watchlist(self, portfolio: str) -> dict:
        """Load watchlist for a portfolio."""
        items = self._read_watchlist(portfolio)
        return {"success": True, "portfolio": portfolio, "count": len(items), "items": items}

    def add(self, portfolio: str, item: dict) -> dict:
        """Add a new watchlist item."""
        valid, err = validate_watchlist_item(item)
        if not valid:
            return {"success": False, "error": f"Invalid item: {err}"}

        items = self._read_watchlist(portfolio)
        symbol = item["symbol"]
        broker = item.get("broker", "default")

        # Prevent duplicates on (symbol, broker)
        for existing in items:
            if existing.get("symbol") == symbol and existing.get("broker", "default") == broker:
                return {"success": False, "error": f"{symbol} (broker: {broker}) already in watchlist"}

        # Enrich with defaults
        item.setdefault("addedDate", _today())
        item.setdefault("broker", "default")
        item.setdefault("tags", [])
        item.setdefault("note", "")
        item.setdefault("targetBuyPrice", None)
        item.setdefault("alertOnDropPct", None)
        item.setdefault("lastPrice", None)
        item.setdefault("lastPriceDate", None)
        item.setdefault("currency", "THB")

        items.append(item)
        self._write_watchlist(portfolio, items)

        return {"success": True, "portfolio": portfolio, "added": item, "count": len(items)}

    def remove(self, portfolio: str, symbol: str, broker: str = "default") -> dict:
        """Remove a watchlist item by (symbol, broker)."""
        items = self._read_watchlist(portfolio)
        original_count = len(items)
        items = [i for i in items if not (i.get("symbol") == symbol and i.get("broker", "default") == broker)]

        if len(items) == original_count:
            return {"success": False, "error": f"{symbol} (broker: {broker}) not found in watchlist"}

        self._write_watchlist(portfolio, items)
        return {"success": True, "portfolio": portfolio, "removed": symbol, "count": len(items)}

    def update_prices(self, portfolio: str, price_data: dict) -> dict:
        """Update lastPrice/lastPriceDate from fetched price_data."""
        items = self._read_watchlist(portfolio)
        updated = 0
        failed = []

        for item in items:
            sym = item["symbol"]
            if sym in price_data:
                pd = price_data[sym]
                if "error" in pd:
                    failed.append({"symbol": sym, "error": pd["error"]})
                    continue
                item["lastPrice"] = pd.get("price")
                item["lastPriceDate"] = pd.get("as_of_date") or pd.get("date") or _today()
                if pd.get("currency"):
                    item["currency"] = pd["currency"]
                updated += 1

        self._write_watchlist(portfolio, items)
        return {
            "success": True,
            "portfolio": portfolio,
            "updated": updated,
            "failed": failed,
            "count": len(items),
        }

    def check_alerts(self, portfolio: str) -> dict:
        """Check watchlist items against targetBuyPrice and alertOnDropPct."""
        items = self._read_watchlist(portfolio)
        alerts = []

        for item in items:
            sym = item["symbol"]
            last_price = item.get("lastPrice")
            target = item.get("targetBuyPrice")
            drop_pct = item.get("alertOnDropPct")

            if last_price is None:
                continue

            # Target price hit (price dropped to or below target)
            if target is not None and last_price <= target:
                alerts.append({
                    "symbol": sym,
                    "type": "target_hit",
                    "message": f"{sym} at {last_price} — target buy price {target} reached",
                    "lastPrice": last_price,
                    "targetBuyPrice": target,
                })

            # Drop percentage since added (if we had a reference price)
            # Note: This requires tracking referencePrice at add time; skip if not present
            ref_price = item.get("referencePrice")
            if ref_price and drop_pct is not None and ref_price > 0:
                actual_drop = (ref_price - last_price) / ref_price * 100
                if actual_drop >= drop_pct:
                    alerts.append({
                        "symbol": sym,
                        "type": "drop_alert",
                        "message": f"{sym} dropped {actual_drop:.1f}% (threshold: {drop_pct}%)",
                        "lastPrice": last_price,
                        "referencePrice": ref_price,
                        "dropPct": actual_drop,
                    })

        return {"success": True, "portfolio": portfolio, "alerts": alerts, "alert_count": len(alerts)}


# -- validation --

def validate_watchlist_item(item: dict) -> tuple[bool, str]:
    if not isinstance(item, dict):
        return False, "Item must be a dict"

    required = [
        ("symbol", "symbol", _is_non_empty_string, "non-empty string"),
        ("class", "class", lambda v: v in VALID_CLASSES, f"one of {sorted(VALID_CLASSES)}"),
        ("dataSource", "dataSource", _is_non_empty_string, "non-empty string"),
        ("currency", "currency", _is_3letter_currency, "3-letter string"),
    ]

    for field, label, check, expected in required:
        if field not in item:
            return False, f"Missing required field: {label}"
        if not check(item[field]):
            return False, f"Invalid {label}: expected {expected}, got {item[field]!r}"

    # Optional validations
    if "targetBuyPrice" in item and item["targetBuyPrice"] is not None:
        if not _is_positive_number(item["targetBuyPrice"]):
            return False, f"Invalid targetBuyPrice: expected number > 0, got {item['targetBuyPrice']!r}"

    if "alertOnDropPct" in item and item["alertOnDropPct"] is not None:
        if not _is_positive_number(item["alertOnDropPct"]):
            return False, f"Invalid alertOnDropPct: expected number > 0, got {item['alertOnDropPct']!r}"

    if "tags" in item and item["tags"] is not None:
        if not _is_list_of_strings(item["tags"]):
            return False, f"Invalid tags: expected list of strings, got {item['tags']!r}"

    return True, ""
