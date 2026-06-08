#!/usr/bin/env python3
"""
Show Portfolio entry point — for subagent execution.

Usage:
  python3 show_portfolio_entry.py <portfolio>

Output: JSON to stdout
{
  "portfolio": str,
  "position_count": int,
  "total_value_thb": float,
  "total_cost_thb": float,
  "realized_pl_thb": float,
  "unrealized_pl_thb": float,
  "combined_pl_thb": float,
  "combined_pl_pct": float,
  "positions": [...],
  "source": "cached"
}
"""

import sys
import json
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from _workspace import get_workspace_root, bootstrap_workspace
from portfolio_manager.portfolio import PortfolioManager

WORKSPACE = get_workspace_root()
bootstrap_workspace(WORKSPACE)


def fetch_realized_pl(portfolio, scripts_dir):
    """Call realized_pl_entry.py to get closed-position P&L."""
    import subprocess
    result = subprocess.run(
        [sys.executable, str(scripts_dir / "realized_pl_entry.py"), portfolio, "realized"],
        capture_output=True, text=True
    )
    if result.returncode == 0:
        data = json.loads(result.stdout)
        return data.get("realized", {})
    return {}


def main():
    if len(sys.argv) < 2:
        print(json.dumps({"error": "Usage: show_portfolio_entry.py <portfolio>"}))
        sys.exit(1)

    portfolio = sys.argv[1]
    base = WORKSPACE / "portfolio"
    scripts_dir = SCRIPT_DIR

    pm = PortfolioManager(base_path=str(base))
    result = pm.get_portfolio(portfolio)

    if not result.get("success"):
        print(json.dumps(result))
        sys.exit(1)

    positions = result["positions"]

    total_value = sum(p.get("marketValueTHB", p.get("marketValue", 0)) or 0 for p in positions)
    total_cost = sum(p.get("totalInvested", 0) or 0 for p in positions)
    # Sum unrealized P&L using unrealizedPLTHB (per-position, currency-correct)
    # NOT total_value - total_cost, because totalInvested may be stale after partial sells
    unrealized_pl = sum(p.get("unrealizedPLTHB", 0) or 0 for p in positions)
    unrealized_pl_pct = (unrealized_pl / total_cost * 100) if total_cost > 0 else 0

    # Fetch realized P&L from closed positions
    realized_data = fetch_realized_pl(portfolio, scripts_dir)
    realized_pl_thb = realized_data.get("total_realized_pl_thb", 0)
    combined_pl = realized_pl_thb + unrealized_pl
    combined_pl_pct = (combined_pl / total_cost * 100) if total_cost > 0 else 0

    output = {
        "portfolio": portfolio,
        "position_count": len(positions),
        "total_value_thb": round(total_value, 2),
        "total_cost_thb": round(total_cost, 2),
        "realized_pl_thb": round(realized_pl_thb, 2),
        "unrealized_pl_thb": round(unrealized_pl, 2),
        "combined_pl_thb": round(combined_pl, 2),
        "combined_pl_pct": round(combined_pl_pct, 4),
        "closed_position_count": realized_data.get("closed_position_count", 0),
        "positions": positions,
        "source": "cached",
    }
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()