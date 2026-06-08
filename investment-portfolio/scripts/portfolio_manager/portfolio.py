"""
Portfolio management core logic with file-based JSON storage.
Uses separate positions.json + transactions.jsonl per user.
"""

import json
import os
import uuid
from datetime import datetime
from pathlib import Path

from .schema import validate_order, validate_position, sanitize_position
from .calculations import (
    calculate_avg_cost,
    calculate_realized_pl,
    calculate_unrealized_pl,
    calculate_market_value,
    calculate_portfolio_weights,
    convert_to_thb,
    recalculate_position,
)

# ScraperManager for auto NAV fetching on buy
import sys as _sys
from pathlib import Path as _Path
_SCRIPTS_DIR = _Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in _sys.path:
    _sys.path.insert(0, str(_SCRIPTS_DIR))
from scraper_manager.scraper_manager import ScraperManager

_sm = ScraperManager()
_sm.discover_builtin()


def _today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _tx_timestamp() -> str:
    """Return ISO timestamp in Asia/Bangkok timezone for transaction records."""
    try:
        import pytz
        return datetime.now(pytz.timezone("Asia/Bangkok")).isoformat()
    except ImportError:
        # Fallback: UTC + 7 hours for Bangkok
        from datetime import timedelta
        return (datetime.utcnow() + timedelta(hours=7)).isoformat()


def _generate_tx_id() -> str:
    return str(uuid.uuid4())


def _atomic_write_json(path: Path, data: dict) -> None:
    """Write JSON atomically via temp file + rename."""
    temp_path = path.with_suffix(".tmp")
    with open(temp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(str(temp_path), str(path))


def _atomic_append_jsonl(path: Path, record: dict) -> None:
    """Append one JSON line atomically."""
    line = json.dumps(record, ensure_ascii=False) + "\n"
    with open(path, "a", encoding="utf-8") as f:
        f.write(line)


def _read_jsonl(path: Path) -> list[dict]:
    """Read all records from a JSONL file."""
    records = []
    if not path.exists():
        return records
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return records


from .atomic_store import AtomicPortfolioStore
from .guardian import PositionGuardian


class PortfolioManager:
    """Manages per-user portfolios stored as separate positions.json + transactions.jsonl."""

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
        
        # Initialize atomic store and guardian
        self._store = AtomicPortfolioStore(str(self.base_path))
        self._guardian = PositionGuardian(str(self.base_path))

    def _user_dir(self, user_id: str) -> Path:
        safe = user_id.replace("/", "_").replace("\\", "_")
        return self.base_path / safe

    def _positions_path(self, user_id: str) -> Path:
        return self._user_dir(user_id) / "positions.json"

    def _transactions_path(self, user_id: str) -> Path:
        return self._user_dir(user_id) / "transactions.jsonl"

    def _config_path(self, user_id: str) -> Path:
        return self._user_dir(user_id) / "config.json"

    # -- auto NAV fetch on buy --

    def _fetch_nav_for_order(self, order: dict) -> dict:
        """
        Fetch current NAV price for an order if price is missing/0.
        Returns a dict with keys: fetched (bool), price (float), currency (str), date (str), error (str or None).
        """
        symbol = order.get("symbol", "")
        if not symbol or symbol.startswith("CASH"):
            return {"fetched": False, "error": "CASH positions do not need NAV fetch"}

        # Only auto-fetch when price is absent or 0
        provided_price = order.get("price")
        if provided_price is not None and float(provided_price) > 0:
            return {"fetched": False, "error": None}

        result = _sm.fetch(
            symbol=symbol,
            fund_path=order.get("fundPath"),
            broker=order.get("broker"),
            data_source=order.get("dataSource"),
        )
        if result.get("error"):
            return {"fetched": False, "error": f"NAV fetch failed: {result['error']}"}

        return {
            "fetched": True,
            "price": result["price"],
            "currency": result.get("currency", "THB"),
            "date": result.get("date", _today()),
            "nav_date": result.get("date"),
            "error": None,
        }

    # -- read helpers --

    def _read_positions(self, user_id: str) -> list[dict]:
        """Read positions through atomic store (file locking protection)."""
        return self._store.read_positions(user_id)

    def _read_transactions(self, user_id: str) -> list[dict]:
        return _read_jsonl(self._transactions_path(user_id))

    def _read_config(self, user_id: str) -> dict:
        path = self._config_path(user_id)
        if not path.exists():
            return self._default_config(user_id)
        with open(path, "r", encoding="utf-8") as f:
            config = json.load(f)
        # Ensure alert_preferences exists with defaults
        if "alert_preferences" not in config:
            config["alert_preferences"] = {
                "nav_change_threshold_percent": 5.0,
                "trailing_stop_pct": 15.0,
                "daily_summary": True,
                "summary_time": "08:00",
            }
        return config

    def _default_config(self, user_id: str) -> dict:
        return {
            "user_id": user_id,
            "alert_preferences": {
                "nav_change_threshold_percent": 5.0,
                "trailing_stop_pct": 15.0,
                "daily_summary": True,
                "summary_time": "08:00",
            }
        }

    # -- write helpers --

    def _write_positions(self, user_id: str, positions: list[dict]) -> None:
        """Write positions through atomic store (file locking + atomic write)."""
        self._store.write_positions(user_id, positions)

    def _append_transaction(self, user_id: str, tx: dict) -> None:
        _atomic_append_jsonl(self._transactions_path(user_id), tx)

    def _write_config(self, user_id: str, config: dict) -> None:
        _atomic_write_json(self._config_path(user_id), config)

    # -- public API --

    def list_portfolios(self) -> list[str]:
        """Discover all portfolio directories under base_path."""
        if not self.base_path.exists():
            return []
        return [
            d.name for d in self.base_path.iterdir()
            if d.is_dir() and not d.name.startswith(".") and d.name != "template"
        ]

    def delete_portfolio(self, user_id: str) -> dict:
        """Delete a portfolio directory and all its data."""
        import shutil
        user_dir = self._user_dir(user_id)
        if not user_dir.exists():
            return {"success": False, "error": f"Portfolio not found for user {user_id}"}
        shutil.rmtree(str(user_dir))
        return {"success": True, "user_id": user_id, "deleted": True}

    def create_portfolio(self, user_id: str, config: dict = None) -> dict:
        """Create a new portfolio directory with empty files."""
        user_dir = self._user_dir(user_id)
        user_dir.mkdir(parents=True, exist_ok=True)

        positions_path = self._positions_path(user_id)
        if not positions_path.exists():
            _atomic_write_json(positions_path, [])

        tx_path = self._transactions_path(user_id)
        if not tx_path.exists():
            tx_path.touch()

        cfg = config or {}
        cfg.setdefault("user_id", user_id)
        cfg.setdefault("alert_preferences", {
            "nav_change_threshold_percent": 5.0,
            "trailing_stop_pct": 15.0,
            "daily_summary": True,
            "summary_time": "08:00",
        })
        self._write_config(user_id, cfg)

        return {"success": True, "user_id": user_id, "path": str(user_dir)}

    def get_portfolio(self, user_id: str) -> dict:
        """Load portfolio data for a user."""
        user_dir = self._user_dir(user_id)
        if not user_dir.exists():
            return {"success": False, "error": f"Portfolio not found for user {user_id}"}

        positions = self._read_positions(user_id)
        transactions = self._read_transactions(user_id)
        config = self._read_config(user_id)

        return {
            "success": True,
            "user_id": user_id,
            "positions": positions,
            "transactions": transactions,
            "config": config,
        }

    def buy(self, user_id: str, order: dict) -> dict:
        """Execute a buy order. Auto-fetches NAV if price is missing or 0."""
        # Auto-fetch NAV when price is absent or 0
        nav_result = self._fetch_nav_for_order(order)
        if nav_result.get("error") and nav_result.get("error") != "CASH positions do not need NAV fetch":
            # NAV fetch failed and it's not a CASH symbol — warn but continue
            if nav_result.get("error", "").startswith("NAV fetch failed"):
                # Only fail if we expected to fetch but couldn't
                symbol = order.get("symbol", "")
                provided = order.get("price")
                if provided is None or float(provided) <= 0:
                    return {"success": False, "error": nav_result["error"]}

        if nav_result.get("fetched"):
            # Inject fetched NAV and currency into order so validate_order sees complete data
            order = {**order,
                     "price": nav_result["price"],
                     "currency": nav_result.get("currency", order.get("currency", "THB"))}

        valid, err = validate_order(order)
        if not valid:
            return {"success": False, "error": f"Invalid order: {err}"}

        # Ensure portfolio exists
        user_dir = self._user_dir(user_id)
        if not user_dir.exists():
            return {"success": False, "error": f"Portfolio not found for user {user_id}"}

        symbol = order["symbol"]
        qty = float(order["quantity"])
        price = float(order["price"])
        fees = float(order.get("fees", 0))
        date = order.get("date", _today())
        account = order.get("account", "default")
        note = order.get("note", "")
        tags = order.get("tags", [])
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",") if t.strip()]

        positions = self._read_positions(user_id)

        # Deduct cash if cash position exists
        cash_position = None
        for p in positions:
            if p.get("class") == "CASH" and p.get("currency") == order["currency"]:
                cash_position = p
                break

        total_cost = qty * price + fees
        if cash_position:
            current_cash = float(cash_position.get("totalQuantity", 0))
            if current_cash < total_cost:
                return {"success": False, "error": f"Insufficient cash: {current_cash:.2f} {order['currency']} needed {total_cost:.2f}"}
            cash_position["totalQuantity"] = round(current_cash - total_cost, 2)
            cash_position["marketValue"] = cash_position["totalQuantity"]
            cash_position["marketValueTHB"] = cash_position["totalQuantity"]
            cash_position["currentPriceDate"] = date
        else:
            # No cash tracking — warn but allow (backward compat)
            pass

        # Find existing position — match on (symbol, broker) to allow same symbol, different brokers
        existing_idx = None
        broker = order.get("broker", "default")
        for i, pos in enumerate(positions):
            if pos.get("symbol") == symbol and pos.get("broker") == broker:
                existing_idx = i
                break

        # Extract optional fields from order
        fund_path = order.get("fundPath")
        data_source = order.get("dataSource", "manual")

        if existing_idx is not None:
            old_pos = positions[existing_idx]
            old_qty = float(old_pos.get("totalQuantity", old_pos.get("quantity", 0)))
            old_avg = float(old_pos.get("avgCost", 0))
            new_avg = calculate_avg_cost(old_qty, old_avg, qty, price)
            new_qty = old_qty + qty
            old_pos["totalQuantity"] = new_qty
            old_pos["avgCost"] = round(new_avg, 6)
            old_pos["totalInvested"] = round(old_pos.get("totalInvested", 0) + qty * price, 2)
            # Update optional fields
            old_pos["currentPrice"] = price
            old_pos["currentPriceDate"] = date
            old_pos["note"] = note
            if fund_path and not old_pos.get("fundPath"):
                old_pos["fundPath"] = fund_path
            if tags:
                old_pos.setdefault("tags", []).extend(tags)
            position = old_pos
        else:
            position = {
                "symbol": symbol,
                "class": order["class"],
                "totalQuantity": qty,
                "avgCost": round(price, 6),
                "totalInvested": round(qty * price, 2),
                "currency": order["currency"],
                "broker": order["broker"],
                "account": account,
                "currentPrice": price,
                "currentPriceDate": date,
                "dataSource": data_source,
                "note": note,
                "tags": tags,
            }
            if fund_path:
                position["fundPath"] = fund_path
            position = sanitize_position(position)
            positions.append(position)

        # Recalculate market value and P&L
        position["marketValue"] = round(calculate_market_value(position["totalQuantity"], price), 2)
        pl = calculate_unrealized_pl(position["totalQuantity"], position["avgCost"], price)
        position["unrealizedPL"] = round(pl["unrealizedPL"], 2)
        position["unrealizedPLPct"] = round(pl["unrealizedPLPct"], 6)

        # Recalculate weights
        positions = calculate_portfolio_weights(positions)
        self._write_positions(user_id, positions)

        # Record transaction (legacy format)
        tx = {
            "txId": _generate_tx_id(),
            "date": date,
            "timestamp": _tx_timestamp(),
            "type": "BUY",
            "symbol": symbol,
            "class": order["class"],
            "quantity": qty,
            "price": round(price, 6),
            "fees": fees,
            "currency": order["currency"],
            "broker": order["broker"],
            "account": account,
            "note": note,
            "tags": tags,
        }
        self._append_transaction(user_id, tx)

        # Summary
        total_value = sum(p.get("marketValue", 0) for p in positions)
        total_pl = sum(p.get("unrealizedPLTHB", 0) or 0 for p in positions)

        return {
            "success": True,
            "symbol": symbol,
            "quantity": qty,
            "price": price,
            "totalInvested": round(qty * price, 2),
            "txId": tx["txId"],
            "transaction": tx,
            "updated_position": position,
            "portfolio_summary": {
                "total_market_value": round(total_value, 2),
                "total_cost": round(sum(p.get("totalInvested", 0) for p in positions), 2),
                "total_unrealized_pl": round(total_pl, 2),
            },
        }

    def sell(self, user_id: str, order: dict) -> dict:
        """Execute a sell order."""
        valid, err = validate_order(order)
        if not valid:
            return {"success": False, "error": f"Invalid order: {err}"}

        user_dir = self._user_dir(user_id)
        if not user_dir.exists():
            return {"success": False, "error": f"Portfolio not found for user {user_id}"}

        symbol = order["symbol"]
        qty = float(order["quantity"])
        price = float(order["price"])
        fees = float(order.get("fees", 0))
        date = order.get("date", _today())
        account = order.get("account", "default")
        note = order.get("note", "")
        tags = order.get("tags", [])
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",") if t.strip()]

        positions = self._read_positions(user_id)

        # Add cash from sell proceeds
        cash_position = None
        for p in positions:
            if p.get("class") == "CASH" and p.get("currency") == order["currency"]:
                cash_position = p
                break

        sell_proceeds = qty * price - fees
        if cash_position:
            current_cash = float(cash_position.get("totalQuantity", 0))
            cash_position["totalQuantity"] = round(current_cash + sell_proceeds, 2)
            cash_position["marketValue"] = cash_position["totalQuantity"]
            cash_position["marketValueTHB"] = cash_position["totalQuantity"]
            cash_position["currentPriceDate"] = date
        else:
            # Create cash position if not exists
            cash_position = {
                "symbol": f"CASH_{order['currency']}",
                "class": "CASH",
                "totalQuantity": round(sell_proceeds, 2),
                "avgCost": 1.0,
                "totalInvested": round(sell_proceeds, 2),
                "currency": order["currency"],
                "broker": "internal",
                "account": account,
                "currentPrice": 1.0,
                "currentPriceDate": date,
                "dataSource": "internal",
                "note": "Cash from sell proceeds",
                "tags": ["cash"],
                "marketValue": round(sell_proceeds, 2),
                "marketValueTHB": round(sell_proceeds, 2),
                "unrealizedPL": 0.0,
                "unrealizedPLPct": 0.0,
                "unrealizedPLTHB": 0.0,
            }
            positions.append(cash_position)

        # Find position — match on (symbol, broker)
        existing_idx = None
        broker = order.get("broker", "default")
        for i, pos in enumerate(positions):
            if pos.get("symbol") == symbol and pos.get("broker") == broker:
                existing_idx = i
                break

        if existing_idx is None:
            return {"success": False, "error": f"No position found for symbol {symbol} with broker {broker}"}

        pos = positions[existing_idx]
        current_qty = float(pos.get("totalQuantity", pos.get("quantity", 0)))
        if qty > current_qty:
            return {
                "success": False,
                "error": f"Cannot sell {qty} of {symbol}; only {current_qty} available",
            }

        avg_cost = float(pos.get("avgCost", 0))
        pl = calculate_realized_pl(qty, price, avg_cost)

        new_qty = current_qty - qty
        cost_basis_sold = qty * avg_cost
        if new_qty > 0:
            pos["totalQuantity"] = new_qty
            # Reduce totalInvested proportionally — fixes inflated cost basis after partial sell
            old_total_invested = float(pos.get("totalInvested", 0))
            pos["totalInvested"] = round(max(0, old_total_invested - cost_basis_sold), 2)
            # Recalculate with sell price
            pos["currentPrice"] = price
            pos["currentPriceDate"] = date
            pos["marketValue"] = round(calculate_market_value(new_qty, price), 2)
            pl_unrealized = calculate_unrealized_pl(new_qty, avg_cost, price)
            pos["unrealizedPL"] = round(pl_unrealized["unrealizedPL"], 2)
            pos["unrealizedPLPct"] = round(pl_unrealized["unrealizedPLPct"], 6)
        else:
            # Fully sold — remove position
            positions.pop(existing_idx)

        # Recalculate weights
        if positions:
            positions = calculate_portfolio_weights(positions)
        self._write_positions(user_id, positions)

        # Record transaction (legacy format: quantity negative for sell)
        tx = {
            "txId": _generate_tx_id(),
            "date": date,
            "timestamp": _tx_timestamp(),
            "type": "SELL",
            "symbol": symbol,
            "class": order["class"],
            "quantity": -qty,
            "price": round(price, 6),
            "fees": fees,
            "currency": order["currency"],
            "broker": order["broker"],
            "account": account,
            "note": note,
            "tags": tags,
            "realizedPL": round(pl["realizedPL"], 2),
            "realizedPLPct": round(pl["realizedPLPct"], 6),
        }
        self._append_transaction(user_id, tx)

        # Summary — use unrealizedPLTHB sum (currency-correct), not total_value - total_cost
        total_value = sum(p.get("marketValue", 0) for p in positions)
        total_pl = sum(p.get("unrealizedPLTHB", 0) or 0 for p in positions)

        return {
            "success": True,
            "txId": tx["txId"],
            "user_id": user_id,
            "transaction": tx,
            "realized_pl": round(pl["realizedPL"], 2),
            "realized_pl_pct": round(pl["realizedPLPct"], 6),
            "portfolio_summary": {
                "total_market_value": round(total_value, 2),
                "total_cost": round(sum(p.get("totalInvested", 0) for p in positions), 2),
                "total_unrealized_pl": round(total_pl, 2),
            },
        }

    def update_prices(self, user_id: str, price_data: dict) -> dict:
        """Update current prices from Price Updater and recalculate.

        price_data format (from price_updater.fetch_prices_for_portfolio):
            {
                "SYMBOL": {
                    "price": float,
                    "sell_price": float (optional),
                    "redemption_price": float (optional),
                    "date": str,
                    "source": str,
                },
                ...
            }
        """
        user_dir = self._user_dir(user_id)
        if not user_dir.exists():
            return {"success": False, "error": f"Portfolio not found for user {user_id}"}

        positions = self._read_positions(user_id)
        updated = []
        skipped = []

        # Extract FX rate from any USD position in price_data
        fx_rate = None
        for sym, data in price_data.items():
            if isinstance(data, dict) and data.get("currency") == "USD" and data.get("usd_thb_rate"):
                fx_rate = data["usd_thb_rate"]
                break

        for pos in positions:
            symbol = pos.get("symbol")
            if symbol not in price_data:
                # CASH_USD still needs FX conversion even though it has no scraper
                if pos.get("class") == "CASH" and pos.get("currency") == "USD" and fx_rate:
                    pos["usdThbRate"] = fx_rate
                    pos["marketValueTHB"] = round(pos["marketValue"] * fx_rate, 2)
                    pos["unrealizedPLTHB"] = 0.0
                    updated.append(symbol)
                else:
                    skipped.append(symbol)
                continue

            data = price_data[symbol]
            current_price = float(data["price"])
            price_date = data.get("as_of_date") or data.get("date", _today())
            sell_price = data.get("sell_price")
            redemption_price = data.get("redemption_price")

            pos["currentPrice"] = current_price
            pos["currentPriceDate"] = price_date
            pos["dataSource"] = data.get("source", pos.get("dataSource", "manual"))

            if sell_price is not None:
                pos["sellingPrice"] = sell_price
            if redemption_price is not None:
                pos["redemptionPrice"] = redemption_price

            # Recalculate market value and P&L
            qty = float(pos.get("totalQuantity", 0))
            pos["marketValue"] = round(calculate_market_value(qty, current_price), 2)

            pl = calculate_unrealized_pl(qty, float(pos.get("avgCost", 0)), current_price)
            pos["unrealizedPL"] = round(pl["unrealizedPL"], 2)
            pos["unrealizedPLPct"] = round(pl["unrealizedPLPct"], 6)

            # FX rate handling for USD assets
            currency = pos.get("currency", "THB")
            fx_rate = data.get("usd_thb_rate") or pos.get("usdThbRate", 1)
            if currency == "USD" and fx_rate:
                pos["usdThbRate"] = fx_rate
                pos["marketValueTHB"] = round(pos["marketValue"] * fx_rate, 2)
                pos["unrealizedPLTHB"] = round(pl["unrealizedPL"] * fx_rate, 2)
            else:
                pos["marketValueTHB"] = pos["marketValue"]
                pos["unrealizedPLTHB"] = pos["unrealizedPL"]

            updated.append(symbol)

        # Track trailing stop peak prices
        for pos in positions:
            cur = float(pos.get("currentPrice", 0))
            peak = pos.get("peakPrice", cur)
            if cur > peak:
                pos["peakPrice"] = cur
                pos["peakPriceDate"] = pos.get("currentPriceDate", _today())
            elif "peakPrice" not in pos:
                pos["peakPrice"] = cur
                pos["peakPriceDate"] = pos.get("currentPriceDate", _today())

        # Recalculate weights
        if positions:
            positions = calculate_portfolio_weights(positions)
        self._write_positions(user_id, positions)

        total_value = sum(p.get("marketValue", 0) for p in positions)
        total_pl = sum(p.get("unrealizedPLTHB", 0) or 0 for p in positions)

        return {
            "success": True,
            "user_id": user_id,
            "updated_symbols": updated,
            "skipped_symbols": skipped,
            "portfolio_summary": {
                "total_market_value": round(total_value, 2),
                "total_cost": round(sum(p.get("totalInvested", 0) for p in positions), 2),
                "total_unrealized_pl": round(total_pl, 2),
            },
        }

    def deposit(self, user_id: str, order: dict) -> dict:
        """Deposit cash into portfolio."""
        user_dir = self._user_dir(user_id)
        if not user_dir.exists():
            return {"success": False, "error": f"Portfolio not found for user {user_id}"}

        currency = order.get("currency", "THB")
        amount = float(order.get("amount", 0))
        date = order.get("date", _today())
        note = order.get("note", "")

        positions = self._read_positions(user_id)

        cash_position = None
        for p in positions:
            if p.get("class") == "CASH" and p.get("currency") == currency:
                cash_position = p
                break

        if cash_position:
            current_cash = float(cash_position.get("totalQuantity", 0))
            cash_position["totalQuantity"] = round(current_cash + amount, 2)
            cash_position["marketValue"] = cash_position["totalQuantity"]
            cash_position["marketValueTHB"] = cash_position["totalQuantity"]
            cash_position["currentPriceDate"] = date
        else:
            cash_position = {
                "symbol": f"CASH_{currency}",
                "class": "CASH",
                "totalQuantity": round(amount, 2),
                "avgCost": 1.0,
                "totalInvested": round(amount, 2),
                "currency": currency,
                "broker": "internal",
                "account": "default",
                "currentPrice": 1.0,
                "currentPriceDate": date,
                "dataSource": "internal",
                "note": note or "Cash deposit",
                "tags": ["cash"],
                "marketValue": round(amount, 2),
                "marketValueTHB": round(amount, 2),
                "unrealizedPL": 0.0,
                "unrealizedPLPct": 0.0,
                "unrealizedPLTHB": 0.0,
            }
            positions.append(cash_position)

        positions = calculate_portfolio_weights(positions)
        self._write_positions(user_id, positions)

        tx = {
            "txId": _generate_tx_id(),
            "date": date,
            "timestamp": _tx_timestamp(),
            "type": "DEPOSIT",
            "symbol": f"CASH_{currency}",
            "class": "CASH",
            "quantity": amount,
            "price": 1.0,
            "fees": 0.0,
            "currency": currency,
            "broker": "internal",
            "account": "default",
            "note": note or "Cash deposit",
            "tags": ["cash", "deposit"],
        }
        self._append_transaction(user_id, tx)

        return {
            "success": True,
            "txId": tx["txId"],
            "currency": currency,
            "amount": amount,
            "cash_balance": cash_position["totalQuantity"],
        }

    def withdraw(self, user_id: str, order: dict) -> dict:
        """Withdraw cash from portfolio."""
        user_dir = self._user_dir(user_id)
        if not user_dir.exists():
            return {"success": False, "error": f"Portfolio not found for user {user_id}"}

        currency = order.get("currency", "THB")
        amount = float(order.get("amount", 0))
        date = order.get("date", _today())
        note = order.get("note", "")

        positions = self._read_positions(user_id)

        cash_position = None
        for p in positions:
            if p.get("class") == "CASH" and p.get("currency") == currency:
                cash_position = p
                break

        if not cash_position:
            return {"success": False, "error": f"No cash position found for {currency}"}

        current_cash = float(cash_position.get("totalQuantity", 0))
        if current_cash < amount:
            return {"success": False, "error": f"Insufficient cash: {current_cash:.2f} {currency} requested {amount:.2f}"}

        cash_position["totalQuantity"] = round(current_cash - amount, 2)
        cash_position["marketValue"] = cash_position["totalQuantity"]
        cash_position["marketValueTHB"] = cash_position["totalQuantity"]
        cash_position["currentPriceDate"] = date

        if cash_position["totalQuantity"] <= 0:
            positions = [p for p in positions if not (p.get("class") == "CASH" and p.get("currency") == currency)]

        positions = calculate_portfolio_weights(positions)
        self._write_positions(user_id, positions)

        tx = {
            "txId": _generate_tx_id(),
            "date": date,
            "timestamp": _tx_timestamp(),
            "type": "WITHDRAWAL",
            "symbol": f"CASH_{currency}",
            "class": "CASH",
            "quantity": -amount,
            "price": 1.0,
            "fees": 0.0,
            "currency": currency,
            "broker": "internal",
            "account": "default",
            "note": note or "Cash withdrawal",
            "tags": ["cash", "withdrawal"],
        }
        self._append_transaction(user_id, tx)

        return {
            "success": True,
            "txId": tx["txId"],
            "currency": currency,
            "amount": amount,
            "cash_balance": cash_position["totalQuantity"] if cash_position["totalQuantity"] > 0 else 0,
        }

    def record_transaction(self, user_id: str, tx: dict) -> dict:
        """Record a historical transaction WITHOUT modifying positions.

        Use this to backfill transactions that already happened in an external
        system, without changing the current portfolio state.

        Validates the transaction schema and appends to transactions.jsonl only.
        Does NOT read or write positions.json.

        Args:
            tx: Transaction dict with at minimum:
                - txId (optional, auto-generated if missing)
                - date
                - type: BUY, SELL, MIGRATION, DIVIDEND, SPLIT, DEPOSIT, WITHDRAWAL
                - symbol
                - quantity (positive for BUY, negative for SELL)
                - price
                - fees
                - currency
                - broker

        Returns:
            {"success": True, "txId": "...", "appended": True}
            or {"success": False, "error": "..."}
        """
        from .schema import validate_transaction

        # Auto-generate txId if missing
        if "txId" not in tx:
            tx["txId"] = _generate_tx_id()

        # Validate
        valid, err = validate_transaction(tx)
        if not valid:
            return {"success": False, "error": f"Invalid transaction: {err}"}

        # Append only — no positions modification
        self._append_transaction(user_id, tx)

        return {
            "success": True,
            "txId": tx["txId"],
            "appended": True,
            "note": "Transaction recorded without position changes. Use for backfilling only."
        }

    def migrate(self, user_id: str, legacy_positions: list) -> dict:
        """Migrate legacy positions into a user's portfolio."""
        # Ensure portfolio exists
        user_dir = self._user_dir(user_id)
        if not user_dir.exists():
            self.create_portfolio(user_id)

        existing = self._read_positions(user_id)
        existing_symbols = {p.get("symbol") for p in existing}

        migrated = 0
        for pos in legacy_positions:
            valid, err = validate_position(pos)
            if not valid:
                return {"success": False, "error": f"Invalid legacy position: {err}"}

            symbol = pos["symbol"]
            if symbol in existing_symbols:
                # Merge: add quantities, recalc avg cost
                for i, ep in enumerate(existing):
                    if ep.get("symbol") == symbol:
                        old_qty = float(ep.get("totalQuantity", ep.get("quantity", 0)))
                        old_avg = float(ep.get("avgCost", 0))
                        new_qty = float(pos.get("totalQuantity", pos.get("quantity", 0)))
                        new_avg = float(pos.get("avgCost", 0))
                        total_cost = old_qty * old_avg + new_qty * new_avg
                        total_qty = old_qty + new_qty
                        ep["totalQuantity"] = total_qty
                        ep["avgCost"] = round(total_cost / total_qty, 6) if total_qty else 0
                        ep["totalInvested"] = round(total_cost, 2)
                        # Preserve fundPath if present in legacy position
                        if pos.get("fundPath") and not ep.get("fundPath"):
                            ep["fundPath"] = pos["fundPath"]
                        break
            else:
                pos = sanitize_position(pos)
                existing.append(pos)
                existing_symbols.add(symbol)

            # Create MIGRATION transaction (legacy format)
            tx = {
                "txId": _generate_tx_id(),
                "date": _today(),
                "timestamp": _tx_timestamp(),
                "type": "MIGRATION",
                "symbol": symbol,
                "class": pos.get("class", "STOCK"),
                "quantity": float(pos.get("totalQuantity", pos.get("quantity", 0))),
                "price": float(pos.get("avgCost", 0)),
                "fees": 0.0,
                "currency": pos.get("currency", "THB"),
                "broker": pos.get("broker", ""),
                "account": pos.get("account", "default"),
                "note": "Legacy position migration",
                "tags": ["legacy_migration"],
            }
            self._append_transaction(user_id, tx)
            migrated += 1

        # Recalculate weights
        if existing:
            existing = calculate_portfolio_weights(existing)
        self._write_positions(user_id, existing)

        return {
            "success": True,
            "user_id": user_id,
            "migrated_positions": migrated,
        }
