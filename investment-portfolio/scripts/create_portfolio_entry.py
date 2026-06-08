#!/usr/bin/env python3
"""
Scaffold a new portfolio with all required files.

Usage:
    python3 scripts/create_portfolio_entry.py <portfolio_name> [--active]

Creates:
    portfolio/<name>/
        positions.json
        config.json
        transactions.jsonl
        watchlist.json
        portfolio-dashboard.html

Options:
    --active    Set as active portfolio (writes .active_portfolio)
"""

import argparse
import json
import sys
from pathlib import Path
from datetime import datetime


def get_project_root() -> Path:
    from _workspace import get_workspace_root, bootstrap_workspace
    ws = get_workspace_root()
    bootstrap_workspace(ws)
    return ws


def create_portfolio(portfolio_name: str, set_active: bool = False) -> dict:
    root = get_project_root()
    portfolio_dir = root / "portfolio" / portfolio_name

    if portfolio_dir.exists():
        raise FileExistsError(f"Portfolio already exists: {portfolio_dir}")

    portfolio_dir.mkdir(parents=True, exist_ok=False)

    # positions.json — empty array
    positions_path = portfolio_dir / "positions.json"
    positions_path.write_text("[]\n", encoding="utf-8")

    # config.json — default alert preferences
    config = {
        "user_id": portfolio_name,
        "alert_preferences": {
            "nav_change_threshold_percent": 5.0,
            "trailing_stop_pct": 15.0,
            "daily_summary": True,
            "summary_time": "08:00"
        }
    }
    config_path = portfolio_dir / "config.json"
    config_path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")

    # transactions.jsonl — empty
    transactions_path = portfolio_dir / "transactions.jsonl"
    transactions_path.write_text("", encoding="utf-8")

    # watchlist.json — empty array
    watchlist_path = portfolio_dir / "watchlist.json"
    watchlist_path.write_text("[]\n", encoding="utf-8")

    # Set as active if requested
    if set_active:
        active_file = root / ".active_portfolio"
        active_file.write_text(portfolio_name + "\n", encoding="utf-8")

    # Render initial dashboard (empty state)
    try:
        from render_dashboard_entry import render_dashboard
        dashboard_path = render_dashboard(portfolio_name)
    except Exception as e:
        dashboard_path = portfolio_dir / "portfolio-dashboard.html"
        # Create a minimal placeholder if render fails on empty positions
        dashboard_path.write_text(
            f"""<!DOCTYPE html>
<html lang="th">
<head><meta charset="UTF-8"><title>{portfolio_name} — Portfolio</title></head>
<body style="font-family:Inter,sans-serif;background:#F0EEE9;padding:2rem;text-align:center;">
  <h1>{portfolio_name.replace("-", " ").title()}</h1>
  <p style="color:#7A7A7A;">Portfolio created. Add positions to see dashboard.</p>
  <p style="font-size:0.75rem;color:#B0ADA8;margin-top:2rem;">Created: {datetime.now().strftime("%d %b %Y, %H:%M")}</p>
</body>
</html>""",
            encoding="utf-8"
        )

    return {
        "status": "created",
        "portfolio": portfolio_name,
        "dir": str(portfolio_dir),
        "files": [
            str(positions_path.relative_to(root)),
            str(config_path.relative_to(root)),
            str(transactions_path.relative_to(root)),
            str(watchlist_path.relative_to(root)),
            str(dashboard_path.relative_to(root)),
        ],
        "active": set_active,
    }


def main():
    parser = argparse.ArgumentParser(description="Create a new portfolio")
    parser.add_argument("portfolio_name", help="Name of the new portfolio (e.g. my-portfolio)")
    parser.add_argument("--active", action="store_true", help="Set as active portfolio")
    args = parser.parse_args()

    try:
        result = create_portfolio(args.portfolio_name, set_active=args.active)
        print(json.dumps(result, indent=2))
    except FileExistsError as e:
        print(json.dumps({"status": "error", "message": str(e)}), file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(json.dumps({"status": "error", "message": str(e)}), file=sys.stderr)
        sys.exit(1)

    # Update .project.md to reflect new portfolio
    try:
        import subprocess
        updater = Path(__file__).parent / "update_project_md_entry.py"
        subprocess.run([sys.executable, str(updater)], capture_output=True, text=True)
    except Exception:
        pass  # Non-fatal


if __name__ == "__main__":
    main()
