#!/usr/bin/env python3
"""
Render portfolio dashboard HTML from positions.json using Jinja2 template.

Usage:
    python3 scripts/render_dashboard_entry.py [portfolio_name]

If portfolio_name is omitted, reads .active_portfolio file.
"""

import json
import sys
from pathlib import Path
from datetime import datetime
from collections import defaultdict

from jinja2 import Environment, FileSystemLoader, select_autoescape

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from _workspace import get_workspace_root, bootstrap_workspace, get_scripts_dir

WORKSPACE = get_workspace_root()
bootstrap_workspace(WORKSPACE)


def get_project_root() -> Path:
    """Return workspace root (where portfolio data lives)."""
    return WORKSPACE


def load_portfolio(portfolio_name: str) -> dict:
    """Load positions.json, config.json, transactions.jsonl, and watchlist.json for a portfolio."""
    root = get_project_root()
    portfolio_dir = root / "portfolio" / portfolio_name

    positions_path = portfolio_dir / "positions.json"
    config_path = portfolio_dir / "config.json"
    transactions_path = portfolio_dir / "transactions.jsonl"
    watchlist_path = portfolio_dir / "watchlist.json"

    if not positions_path.exists():
        raise FileNotFoundError(f"positions.json not found: {positions_path}")

    with open(positions_path, "r", encoding="utf-8") as f:
        positions = json.load(f)

    config = {}
    if config_path.exists():
        with open(config_path, "r", encoding="utf-8") as f:
            config = json.load(f)

    # Load transactions from JSONL
    transactions = []
    if transactions_path.exists():
        with open(transactions_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        transactions.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue

    # Load watchlist
    watchlist = []
    if watchlist_path.exists():
        with open(watchlist_path, "r", encoding="utf-8") as f:
            watchlist_data = json.load(f)
            # Handle both list format and dict format
            if isinstance(watchlist_data, list):
                watchlist = watchlist_data
            else:
                watchlist = watchlist_data.get("watchlist", [])

    return {
        "name": portfolio_name,
        "dir": portfolio_dir,
        "positions": positions,
        "config": config,
        "transactions": transactions,
        "watchlist": watchlist,
    }


def compute_summary(positions: list, transactions: list = None) -> dict:
    """Compute portfolio summary metrics from positions and transactions."""
    total_value_thb = sum(p.get("marketValueTHB", 0) or 0 for p in positions)
    total_cost_thb = sum(p.get("totalInvested", 0) or 0 for p in positions)
    unrealized_pl_thb = sum(p.get("unrealizedPLTHB", 0) or 0 for p in positions)

    # Find USD/THB rate from any USD position
    usd_thb_rate = 1.0
    for p in positions:
        if p.get("currency") == "USD" and p.get("usdThbRate"):
            usd_thb_rate = p["usdThbRate"]
            break

    # Calculate realized P&L from transactions (SELL type with realizedPL)
    realized_pl_thb = 0.0
    if transactions:
        for tx in transactions:
            if tx.get("type") == "SELL" and tx.get("realizedPL") is not None:
                # Convert USD realized P&L to THB if needed
                currency = tx.get("currency", "THB")
                fx_rate = tx.get("usdThbRate", 1.0) or 1.0
                if currency == "USD":
                    realized_pl_thb += tx["realizedPL"] * fx_rate
                else:
                    realized_pl_thb += tx["realizedPL"]

    combined_pl_thb = unrealized_pl_thb + realized_pl_thb
    combined_pl_pct = (combined_pl_thb / total_cost_thb * 100) if total_cost_thb else 0
    unrealized_pl_pct = (unrealized_pl_thb / total_cost_thb * 100) if total_cost_thb else 0
    realized_pl_pct = (realized_pl_thb / total_cost_thb * 100) if total_cost_thb else 0

    # Compute cash value (sum of all CASH class positions)
    cash_value_thb = sum(
        p.get("marketValueTHB", 0) or 0 for p in positions if (p.get("class") or "").upper() == "CASH"
    )

    return {
        "total_value_thb": total_value_thb,
        "total_cost_thb": total_cost_thb,
        "cash_value_thb": cash_value_thb,
        "unrealized_pl_thb": unrealized_pl_thb,
        "unrealized_pl_pct": unrealized_pl_pct,
        "realized_pl_thb": realized_pl_thb,
        "realized_pl_pct": realized_pl_pct,
        "combined_pl_thb": combined_pl_thb,
        "combined_pl_pct": combined_pl_pct,
        "usd_thb_rate": usd_thb_rate,
    }


def build_chart_data(positions: list) -> dict:
    """Build data for P&L bar chart (top 10 by absolute P&L)."""
    sorted_positions = sorted(
        positions,
        key=lambda p: abs(p.get("unrealizedPLTHB", 0) or 0),
        reverse=True,
    )[:10]

    labels = [p["symbol"] for p in sorted_positions]
    data = [p.get("unrealizedPLTHB", 0) or 0 for p in sorted_positions]
    colors = [
        "#2D5A4A" if (p.get("unrealizedPLTHB", 0) or 0) >= 0 else "#B85C5C"
        for p in sorted_positions
    ]

    return {
        "labels": labels,
        "data": data,
        "colors": colors,
    }


def build_allocation(positions: list) -> dict:
    """Group positions by asset class and compute weights."""
    by_class = defaultdict(float)
    for p in positions:
        cls = p.get("class", "OTHER")
        by_class[cls] += p.get("weight", 0) or 0
    return dict(by_class)


def format_thb(value: float) -> str:
    """Format number as Thai Baht."""
    return f"฿{value:,.2f}"


def format_num(value: float, decimals: int = 2) -> str:
    """Format number with specified decimals."""
    return f"{value:,.{decimals}f}"


def format_pct(value: float) -> str:
    """Format percentage with sign. Value is decimal (e.g. 0.4028 = 40.28%)."""
    sign = "+" if value >= 0 else ""
    return f"{sign}{value * 100:.2f}%"


def render_dashboard(portfolio_name: str, output_path: Path | None = None) -> Path:
    """Render dashboard HTML for a portfolio."""
    portfolio = load_portfolio(portfolio_name)
    positions = portfolio["positions"]
    transactions = portfolio.get("transactions", [])
    watchlist = portfolio.get("watchlist", [])
    summary = compute_summary(positions, transactions)
    chart_data = build_chart_data(positions)
    allocation = build_allocation(positions)

    # Get ALL transactions sorted by date desc, pass all for pagination
    all_transactions = sorted(
        [tx for tx in transactions if tx.get("type") in ("BUY", "SELL")],
        key=lambda tx: tx.get("date", "") + tx.get("timestamp", ""),
        reverse=True,
    )

    # Split positions into holdings (FUND / STOCK / GOLD) and cash (CASH).
    # Sort by unrealized P&L (THB) descending so the default view matches the
    # primary sort column (Unrealized P&L) that the user can interact with.
    def _is_cash(p: dict) -> bool:
        return (p.get("class") or "").upper() == "CASH"

    holdings = [p for p in positions if not _is_cash(p)]
    cash = [p for p in positions if _is_cash(p)]

    holdings_sorted = sorted(
        holdings, key=lambda p: p.get("unrealizedPLTHB", 0) or 0, reverse=True
    )
    cash_sorted = sorted(
        cash, key=lambda p: p.get("unrealizedPLTHB", 0) or 0, reverse=True
    )

    # Determine market status based on current time (Bangkok)
    now = datetime.now()
    hour = now.hour
    market_status = "Market Open" if 9 <= hour < 16 else "Market Closed"

    # Jinja2 setup
    templates_dir = SCRIPT_DIR / "templates"
    env = Environment(
        loader=FileSystemLoader(str(templates_dir)),
        autoescape=select_autoescape(["html", "xml"]),
    )

    # Register custom filters
    env.filters["fmt_thb"] = format_thb
    env.filters["fmt_num"] = format_num
    env.filters["fmt_pct"] = format_pct

    template = env.get_template("portfolio-dashboard.html.j2")

    # Design tokens
    class_colors = {
        "FUND": "#2D5A4A",
        "STOCK": "#A87E5E",
        "GOLD": "#C4956A",
        "CASH": "#8C8C81",
    }
    class_labels = {
        "FUND": "Thai Funds",
        "STOCK": "US Stocks",
        "GOLD": "Gold",
        "CASH": "Cash",
    }
    icon_colors = [
        "#2D5A4A", "#4A7C6F", "#A87E5E", "#C4956A", "#5E5E55",
        "#8C8C81", "#1B4332", "#3D665B", "#8D6E4E", "#6E543C",
    ]

    context = {
        "portfolio_name": portfolio_name.replace("-", " ").title(),
        "timestamp": now.strftime("%d %b %Y, %H:%M"),
        "market_status": market_status,
        "total_value_thb": summary["total_value_thb"],
        "cash_value_thb": summary["cash_value_thb"],
        "unrealized_pl_thb": summary["unrealized_pl_thb"],
        "unrealized_pl_pct": summary["unrealized_pl_pct"],
        "realized_pl_thb": summary["realized_pl_thb"],
        "realized_pl_pct": summary["realized_pl_pct"],
        "combined_pl_thb": summary["combined_pl_thb"],
        "combined_pl_pct": summary["combined_pl_pct"],
        "usd_thb_rate": summary["usd_thb_rate"],
        "positions": holdings_sorted,
        "cash_positions": cash_sorted,
        "holdings_count": len(holdings_sorted),
        "cash_count": len(cash_sorted),
        "allocation_by_class": allocation,
        "class_colors": class_colors,
        "class_labels": class_labels,
        "icon_colors": icon_colors,
        "pl_chart_labels": chart_data["labels"],
        "pl_chart_data": chart_data["data"],
        "pl_chart_colors": chart_data["colors"],
        "recent_transactions": all_transactions,
        "watchlist": watchlist,
    }

    html = template.render(**context)

    if output_path is None:
        output_path = portfolio["dir"] / "portfolio-dashboard.html"

    output_path.write_text(html, encoding="utf-8")
    print(json.dumps({
        "status": "rendered",
        "portfolio": portfolio_name,
        "output": str(output_path),
        "positions": len(positions),
        "total_value_thb": summary["total_value_thb"],
    }))
    return output_path


def main():
    root = get_project_root()
    active_file = root / ".active_portfolio"

    if len(sys.argv) > 1:
        portfolio_name = sys.argv[1]
    elif active_file.exists():
        portfolio_name = active_file.read_text().strip()
    else:
        print("Usage: python3 render_dashboard_entry.py [portfolio_name]", file=sys.stderr)
        sys.exit(1)

    render_dashboard(portfolio_name)


if __name__ == "__main__":
    main()
