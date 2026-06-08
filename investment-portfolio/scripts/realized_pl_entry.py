#!/usr/bin/env python3
"""
Realized P&L Tracker + Quarterly Report Generator

Usage (CLI):
  python3 realized_pl_entry.py <portfolio> [report_type]

report_type: realized   → closed positions only (realized PL)
             unrealized → current holdings (unrealized PL)
             both       → realized + unrealized combined
             quarterly  → realized PL broken by quarter
             yearly     → realized PL broken by year
             full       → all of the above (default)

Output: JSON to stdout with markdown report
"""

import sys
import json
from pathlib import Path
from collections import defaultdict
from datetime import datetime

SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))

from _workspace import get_workspace_root, bootstrap_workspace

WORKSPACE = get_workspace_root()
bootstrap_workspace(WORKSPACE)
effective_base = WORKSPACE


def load_transactions(portfolio):
    """Load transactions.jsonl, sorted by date ascending."""
    tx_file = effective_base / "portfolio" / portfolio / "transactions.jsonl"
    if not tx_file.exists():
        return []
    txs = []
    with open(tx_file) as f:
        for line in f:
            line = line.strip()
            if line:
                txs.append(json.loads(line))
    txs.sort(key=lambda t: t["date"])
    return txs


def load_positions(portfolio):
    """Load current positions.json."""
    pos_file = effective_base / "portfolio" / portfolio / "positions.json"
    if not pos_file.exists():
        return []
    with open(pos_file) as f:
        return json.load(f)


def realized_summary(transactions):
    """Realized P&L from all closed (SELL) positions.
    
    Calculates realized PL from transaction fields if available,
    otherwise derives from price, quantity, and avgCost.
    """
    closed = []
    for t in transactions:
        if t.get("type") != "SELL":
            continue
        # Use pre-calculated realizedPL if present (legacy format)
        if "realizedPL" in t:
            closed.append(t)
            continue
        # Derive from avgCost if present (inconsistent format fallback)
        qty = abs(float(t.get("quantity", 0)))
        price = float(t.get("price", 0))
        avg_cost = float(t.get("avgCost", 0))
        if qty > 0 and avg_cost > 0:
            realized_pl = qty * (price - avg_cost)
            realized_pl_pct = (price - avg_cost) / avg_cost
            t_copy = dict(t)
            t_copy["realizedPL"] = round(realized_pl, 2)
            t_copy["realizedPLPct"] = round(realized_pl_pct, 6)
            closed.append(t_copy)
    
    total = sum(t["realizedPL"] for t in closed)
    by_symbol = defaultdict(float)
    for t in closed:
        by_symbol[t["symbol"]] += t["realizedPL"]
    return {
        "total_realized_pl_thb": round(total, 2),
        "closed_position_count": len(closed),
        "by_symbol": {k: round(v, 2) for k, v in sorted(by_symbol.items(), key=lambda x: -x[1])},
        "transactions": closed,
    }


def unrealized_summary(positions):
    """Unrealized P&L from current holdings."""
    total = sum(p.get("unrealizedPLTHB", 0) or 0 for p in positions)
    by_symbol = {}
    for p in positions:
        sym = p["symbol"]
        by_symbol[sym] = round(p.get("unrealizedPLTHB", 0) or 0, 2)
    return {
        "total_unrealized_pl_thb": round(total, 2),
        "position_count": len(positions),
        "by_symbol": {k: v for k, v in sorted(by_symbol.items(), key=lambda x: -x[1])},
    }


def quarterly_breakdown(transactions):
    """Group realized PL by year-quarter."""
    quarters = defaultdict(lambda: defaultdict(float))
    for t in transactions:
        if t.get("type") != "SELL":
            continue
        realized_pl = t.get("realizedPL", 0)
        if realized_pl == 0:
            # Derive from avgCost fallback
            qty = abs(float(t.get("quantity", 0)))
            price = float(t.get("price", 0))
            avg_cost = float(t.get("avgCost", 0))
            if qty > 0 and avg_cost > 0:
                realized_pl = qty * (price - avg_cost)
        if realized_pl == 0:
            continue
        d = t.get("date", "")
        if not d or len(d) < 10:
            continue
        year, quarter = int(d[:4]), (int(d[5:7]) - 1) // 3 + 1
        key = f"Q{quarter} {year}"
        quarters[key]["realizedPL"] += realized_pl
        quarters[key]["count"] += 1
        if "symbols" not in quarters[key]:
            quarters[key]["symbols"] = []
        if t["symbol"] not in quarters[key]["symbols"]:
            quarters[key]["symbols"].append(t["symbol"])

    # sort_key receives (key_str, value_dict) from .items()
    def sort_key(item):
        key_str, v = item
        y = int(key_str.split()[1])
        q = int(key_str.split()[0][1])
        return (y, q)

    sorted_quarters = {}
    for key, v in sorted(quarters.items(), key=sort_key):
        sorted_quarters[key] = {
            "realized_pl_thb": round(v["realizedPL"], 2),
            "closed_count": v["count"],
            "symbols": v["symbols"],
        }

    return sorted_quarters


def yearly_breakdown(transactions):
    """Group realized PL by year."""
    years = defaultdict(lambda: {"realizedPL": 0, "count": 0, "symbols": set()})
    for t in transactions:
        if t.get("type") != "SELL":
            continue
        realized_pl = t.get("realizedPL", 0)
        if realized_pl == 0:
            # Derive from avgCost fallback
            qty = abs(float(t.get("quantity", 0)))
            price = float(t.get("price", 0))
            avg_cost = float(t.get("avgCost", 0))
            if qty > 0 and avg_cost > 0:
                realized_pl = qty * (price - avg_cost)
        if realized_pl == 0:
            continue
        d = t.get("date", "")
        if not d or len(d) < 10:
            continue
        year = int(d[:4])
        years[year]["realizedPL"] += realized_pl
        years[year]["count"] += 1
        years[year]["symbols"].add(t["symbol"])

    return {
        k: {
            "realized_pl_thb": round(v["realizedPL"], 2),
            "closed_count": v["count"],
            "symbols": sorted(v["symbols"]),
        }
        for k, v in sorted(years.items())
    }


def build_markdown(report_type, portfolio, realized, unrealized, quarterly, yearly):
    """Generate a readable markdown report."""
    lines = [f"# {'—'.join(report_type)} Report — {portfolio}"]
    lines.append(f"\n*Generated: {datetime.now().strftime('%Y-%m-%d %H:%M UTC')} | UTC*\n")

    if "realized" in report_type or "both" in report_type or "full" in report_type:
        lines.append("## 🟢 Realized P&L (Closed Positions)")
        total_r = realized["total_realized_pl_thb"]
        emoji = "🟢" if total_r >= 0 else "🔴"
        lines.append(f"\n**Total Realized: {emoji} {total_r:,.2f} THB**")
        lines.append(f"Closed positions: {realized['closed_position_count']}\n")
        if realized["by_symbol"]:
            lines.append("| Ticker | Realized PL (THB) |")
            lines.append("|--------|-------------------|")
            for sym, pl in realized["by_symbol"].items():
                sign = "+" if pl >= 0 else ""
                lines.append(f"| {sym} | {sign}{pl:,.2f} |")

    if "unrealized" in report_type or "both" in report_type or "full" in report_type:
        lines.append("\n## 🟡 Unrealized P&L (Current Holdings)")
        total_u = unrealized["total_unrealized_pl_thb"]
        emoji_u = "🟢" if total_u >= 0 else "🔴"
        lines.append(f"\n**Total Unrealized: {emoji_u} {total_u:,.2f} THB**")
        lines.append(f"Current positions: {unrealized['position_count']}\n")
        if unrealized["by_symbol"]:
            lines.append("| Ticker | Unrealized PL (THB) |")
            lines.append("|--------|---------------------|")
            for sym, pl in unrealized["by_symbol"].items():
                sign = "+" if pl >= 0 else ""
                lines.append(f"| {sym} | {sign}{pl:,.2f} |")

    if "quarterly" in report_type or "full" in report_type:
        lines.append("\n## 📅 Quarterly Breakdown (Realized)")
        if quarterly:
            total_all_q = sum(v["realized_pl_thb"] for v in quarterly.values())
            lines.append(f"\n**Total: {total_all_q:,.2f} THB**\n")
            lines.append("| Quarter | Realized PL (THB) | Positions | Symbols |")
            lines.append("|---------|-------------------|-----------|---------|")
            for q, v in quarterly.items():
                sign = "+" if v["realized_pl_thb"] >= 0 else ""
                syms = ", ".join(v["symbols"])
                lines.append(f"| {q} | {sign}{v['realized_pl_thb']:,.2f} | {v['closed_count']} | {syms} |")
        else:
            lines.append("\nNo closed positions yet.")

    if "yearly" in report_type or "full" in report_type:
        lines.append("\n## 📆 Yearly Breakdown (Realized)")
        if yearly:
            lines.append("| Year | Realized PL (THB) | Positions | Symbols |")
            lines.append("|------|-------------------|-----------|---------|")
            for yr, v in yearly.items():
                sign = "+" if v["realized_pl_thb"] >= 0 else ""
                syms = ", ".join(v["symbols"])
                lines.append(f"| {yr} | {sign}{v['realized_pl_thb']:,.2f} | {v['closed_count']} | {syms} |")
        else:
            lines.append("\nNo closed positions yet.")

    if "both" in report_type or "full" in report_type:
        total_combined = realized["total_realized_pl_thb"] + unrealized["total_unrealized_pl_thb"]
        lines.append(f"\n---\n**Combined Total (Realized + Unrealized): {total_combined:,.2f} THB**")

    return "\n".join(lines)


def main():
    if len(sys.argv) < 2:
        print(json.dumps({"error": "Usage: realized_pl_entry.py <portfolio> [report_type]"}))
        sys.exit(1)

    portfolio = sys.argv[1]
    report_type = sys.argv[2] if len(sys.argv) > 2 else "full"

    transactions = load_transactions(portfolio)
    positions = load_positions(portfolio)

    realized = realized_summary(transactions)
    unrealized = unrealized_summary(positions)
    quarterly = quarterly_breakdown(transactions) if "quarterly" in report_type or "full" in report_type else {}
    yearly = yearly_breakdown(transactions) if "yearly" in report_type or "full" in report_type else {}

    report_md = build_markdown(report_type, portfolio, realized, unrealized, quarterly, yearly)

    result = {
        "portfolio": portfolio,
        "report_type": report_type,
        "realized": realized,
        "unrealized": unrealized,
        "quarterly": quarterly,
        "yearly": yearly,
        "combined_pl_thb": round(realized["total_realized_pl_thb"] + unrealized["total_unrealized_pl_thb"], 2),
        "report_markdown": report_md,
        "timestamp": datetime.now().isoformat(),
    }
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
