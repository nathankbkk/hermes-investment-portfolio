#!/usr/bin/env python3
"""
Enrichment Agent entry point — for subagent execution.

Usage:
  python3 enrichment_entry.py <portfolio> <trigger>

<portfolio>: portfolio name
<trigger>: "price_update" | "scheduled" | "manual"
<positions_json>: optional JSON of positions (reads from file if not provided)

Output: JSON to stdout
{
  "alerts": [...],
  "summary": {...},
  "report_markdown": "..."
}
"""

import sys
import json
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from _workspace import get_workspace_root, bootstrap_workspace

WORKSPACE = get_workspace_root()
bootstrap_workspace(WORKSPACE)


def analyze_portfolio(positions, alert_preferences=None, trigger="manual"):
    """Generate alerts and summary from positions."""
    if alert_preferences is None:
        alert_preferences = {}

    threshold_nav = alert_preferences.get("nav_change_threshold_percent", 5.0)
    alerts = []
    summary = {}

    # Calculate totals
    total_value = sum(p.get("marketValueTHB", p.get("marketValue", 0)) or 0 for p in positions)
    total_invested = sum(p.get("totalInvested", 0) or 0 for p in positions)
    # Use unrealizedPLTHB per-position sum (currency-correct), NOT total_value - total_invested
    # which is corrupted by stale totalInvested after partial sells
    total_pl = sum(p.get("unrealizedPLTHB", 0) or 0 for p in positions)
    total_pl_pct = (total_pl / total_invested * 100) if total_invested > 0 else 0

    # Build summary
    sorted_by_pl = sorted(positions, key=lambda p: p.get("unrealizedPLPct", 0) or 0, reverse=True)
    top_gainer = sorted_by_pl[0] if sorted_by_pl else {}
    top_loser = sorted_by_pl[-1] if sorted_by_pl else {}

    summary = {
        "total_market_value_thb": round(total_value, 2),
        "total_unrealized_pl_thb": round(total_pl, 2),
        "total_unrealized_pl_pct": round(total_pl_pct, 4),
        "position_count": len(positions),
        "top_gainer": {
            "symbol": top_gainer.get("symbol", "N/A"),
            "unrealized_pl_pct": round(top_gainer.get("unrealizedPLPct", 0) * 100, 2),
        },
        "top_loser": {
            "symbol": top_loser.get("symbol", "N/A"),
            "unrealized_pl_pct": round(top_loser.get("unrealizedPLPct", 0) * 100, 2),
        },
    }

    # Generate alerts
    for p in positions:
        pl_pct_raw = p.get("unrealizedPLPct", 0) or 0
        pl_pct = pl_pct_raw * 100  # convert ratio to percentage for display

        if pl_pct >= 10:
            severity = "warning"
            message = f"{p['symbol']} up +{pl_pct:.2f}% — significant move"
        elif pl_pct >= 5:
            severity = "info"
            message = f"{p['symbol']} NAV up +{pl_pct:.2f}%"
        elif pl_pct <= -10:
            severity = "critical"
            message = f"{p['symbol']} down {pl_pct:.2f}% — review position"
        elif pl_pct <= -5:
            severity = "warning"
            message = f"{p['symbol']} NAV down {pl_pct:.2f}%"
        else:
            continue

        alerts.append({
            "symbol": p["symbol"],
            "type": "nav_change",
            "severity": severity,
            "message": message,
            "old_price": p.get("avgCost"),
            "new_price": p.get("currentPrice"),
            "change_pct": round(pl_pct, 4),
        })

    # Trailing stop alerts
    trailing_stop_pct = alert_preferences.get("trailing_stop_pct", 15.0)
    for p in positions:
        peak = p.get("peakPrice", p.get("currentPrice", 0))
        cur = p.get("currentPrice", 0)
        if peak and cur and peak > 0:
            drawdown = (cur - peak) / peak * 100
            if drawdown <= -trailing_stop_pct:
                alerts.append({
                    "symbol": p["symbol"],
                    "type": "trailing_stop",
                    "severity": "critical",
                    "message": f"{p['symbol']} dropped {abs(drawdown):.1f}% from peak ({peak:.4f} → {cur:.4f}) — trailing stop breached",
                    "peak_price": peak,
                    "current_price": cur,
                    "drawdown_pct": round(drawdown, 2),
                })

    # Weight alerts
    for p in positions:
        wt = p.get("weight", 0) or 0
        if wt > 0.30:
            alerts.append({
                "symbol": p["symbol"],
                "type": "weight_drift",
                "severity": "info",
                "message": f"{p['symbol']} now {wt*100:.1f}% of portfolio",
                "weight": round(wt, 4),
            })

    report_lines = [
        f"# Portfolio Summary — {trigger}",
        "",
        f"Total Value: **{total_value:,.2f} THB**",
        f"Total Invested: {total_invested:,.2f} THB",
        f"Unrealized P&L: {'🟢' if total_pl >= 0 else '🔴'} {total_pl:+,.2f} THB ({total_pl_pct:+.2f}%)",
        "",
        "## Positions",
        "",
    ]

    for p in sorted(positions, key=lambda x: x.get("marketValueTHB", 0) or 0, reverse=True):
        sym = p["symbol"]
        val = p.get("marketValueTHB", 0) or 0
        pl = p.get("unrealizedPLTHB", 0) or p.get("unrealizedPL", 0) or 0
        pl_pct_raw = p.get("unrealizedPLPct", 0) or 0
        pl_pct = pl_pct_raw * 100  # convert ratio to percentage for display
        emoji = "🟢" if pl >= 0 else "🔴"
        report_lines.append(f"- **{sym}**: {val:,.2f} THB {emoji} {pl:+,.2f} THB ({pl_pct:+.2f}%)")

    return {
        "alerts": alerts,
        "summary": summary,
        "report_markdown": "\n".join(report_lines),
        "trigger": trigger,
    }


def main():
    if len(sys.argv) < 3:
        print(json.dumps({"error": "Usage: enrichment_entry.py <portfolio> <trigger>"}))
        sys.exit(1)

    portfolio = sys.argv[1]
    trigger = sys.argv[2]

    # Load positions from portfolio
    base = WORKSPACE / "portfolio"
    pos_file = base / portfolio / "positions.json"
    if not pos_file.exists():
        print(json.dumps({"error": f"Portfolio not found: {portfolio}"}))
        sys.exit(1)

    positions = json.loads(pos_file.read_text())

    # Load alert preferences
    cfg_file = base / portfolio / "config.json"
    alert_prefs = {}
    if cfg_file.exists():
        config = json.loads(cfg_file.read_text())
        alert_prefs = config.get("alert_preferences", {})

    result = analyze_portfolio(positions, alert_prefs, trigger)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
