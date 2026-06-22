#!/usr/bin/env python3
"""
PriceHistory CLI — capture, store, and display price time-series.

Usage:
    python3 price_history_entry.py snapshot [portfolio] [--date YYYY-MM-DD]
    python3 price_history_entry.py show    [portfolio] [symbol] [--period daily|weekly|monthly] [--limit N]
    python3 price_history_entry.py aggregate [portfolio] [--levels weekly|monthly|yearly|all]
    python3 price_history_entry.py gaps    [portfolio] [symbol] [--max-gap N]

Examples:
    python3 price_history_entry.py snapshot chirar-portfolio
    python3 price_history_entry.py show chirar-portfolio SCHD --period daily --limit 30
    python3 price_history_entry.py show chirar-portfolio K-ATECH --period monthly --limit 12
    python3 price_history_entry.py aggregate chirar-portfolio --levels all
    python3 price_history_entry.py gaps chirar-portfolio SCHD
"""

import argparse
import json
import sys
from datetime import date, timedelta
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from _workspace import get_workspace_root, bootstrap_workspace
import price_history_store as phs


# ------------------------------------------------------------------
# Shared portfolio / store path resolution
# ------------------------------------------------------------------


def resolve(workspace: Path, portfolio_name: str | None) -> tuple[Path, str]:
    root = workspace
    if portfolio_name:
        return root, portfolio_name
    active = root / ".active_portfolio"
    if active.exists():
        return root, active.read_text().strip()
    raise ValueError("No portfolio specified and no .active_portfolio found.")


def store_path(workspace: Path, portfolio_name: str) -> Path:
    return workspace / "portfolio" / portfolio_name / "price_history.json"


# ------------------------------------------------------------------
# Commands
# ------------------------------------------------------------------


def cmd_snapshot(workspace: Path, portfolio_name: str, args) -> None:
    """Capture current position prices as a daily history record."""
    pos_file = workspace / "portfolio" / portfolio_name / "positions.json"
    if not pos_file.exists():
        print(f"[price_history] positions.json not found: {pos_file}", file=sys.stderr)
        sys.exit(1)

    positions = json.loads(pos_file.read_text(encoding="utf-8"))
    if isinstance(positions, dict):
        positions = positions.get("positions", [])

    # Get USDTHB rate from positions
    usd_thb_rate = 1.0
    for p in positions:
        if p.get("currency") == "USD" and p.get("usdThbRate"):
            usd_thb_rate = p["usdThbRate"]
            break

    pstore = phs.load(store_path(workspace, portfolio_name))
    record_date = args.date or phs.today_str()
    results = {}

    for pos in positions:
        sym = pos.get("symbol", "")
        if not sym or sym.startswith("CASH"):
            continue

        price = pos.get("currentPrice")
        currency = pos.get("currency", "THB")

        if currency == "USD" and price:
            price_thb = price * usd_thb_rate
        else:
            price_thb = price

        status = phs.append_daily(
            pstore,
            symbol=sym,
            price=price,
            currency=currency,
            price_thb=price_thb,
            usd_thb_rate=usd_thb_rate,
            source=pos.get("dataSource", "position_snapshot"),
            record_date=record_date,
            extra={
                "class": pos.get("class"),
                "broker": pos.get("broker"),
                "avgCost": pos.get("avgCost"),
            },
        )
        results[sym] = status

    phs.save(store_path(workspace, portfolio_name), pstore)

    added = [s for s, st in results.items() if st == "added"]
    dups = [s for s, st in results.items() if st == "duplicate"]
    skipped = [s for s, st in results.items() if st == "skipped"]

    print(f"[price_history] snapshot {record_date}")
    print(f"  Added:      {len(added)} → {added}")
    print(f"  Duplicate:  {len(dups)}")
    print(f"  Skipped:    {len(skipped)} → {skipped}")


def cmd_show(workspace: Path, portfolio_name: str, args) -> None:
    """Display price history for a symbol or summary of all symbols."""
    pstore = phs.load(store_path(workspace, portfolio_name))

    if not args.symbol:
        # Summary view
        s = phs.summary(pstore)
        print(f"\n=== Price History Summary ===")
        print(f"  Symbols:      {s['symbol_count']}")
        print(f"  Daily:        {s['total_daily']} records")
        print(f"  Weekly:      {s['total_weekly']} records")
        print(f"  Monthly:     {s['total_monthly']} records")
        print(f"  Yearly:      {s['total_yearly']} records")
        print(f"  Last updated: {s['lastUpdated']}")
        agg = s["lastAggregate"]
        print(f"  Last aggregate: weekly={agg.get('weekly')} monthly={agg.get('monthly')} yearly={agg.get('yearly')}")
        print(f"\n  Symbols: {s['symbols']}")
        return

    sym = phs.get_symbol(pstore, args.symbol)
    if not sym:
        print(f"[price_history] Symbol '{args.symbol}' not found in history store.", file=sys.stderr)
        sys.exit(1)

    period = args.period or "daily"
    limit = args.limit or 30

    if period == "daily":
        records = phs.get_daily(pstore, args.symbol, days=limit)
        print(f"\n=== {args.symbol} — Daily (last {len(records)} records) ===")
        print(f"{'Date':<12} {'Price':>12} {'THB':>12} {'USD/THB':>8} {'Source'}")
        print("-" * 62)
        for r in records:
            rate = r.get("usdThbRate", "")
            src = r.get("source", "")
            print(f"{r['date']:<12} {r['price']:>12.4f} {r.get('priceTHB',''):>12.4f} {str(rate):>8} {src}")

    elif period == "weekly":
        records = phs.get_weekly(pstore, args.symbol, weeks=limit)
        print(f"\n=== {args.symbol} — Weekly (last {len(records)} records) ===")
        print(f"{'Week End':<12} {'Open':>10} {'High':>10} {'Low':>10} {'Close':>10} {'THB':>10}")
        print("-" * 66)
        for r in records:
            o = f"{r['open']:.4f}" if r.get('open') else "—"
            h = f"{r['high']:.4f}" if r.get('high') else "—"
            l = f"{r['low']:.4f}" if r.get('low') else "—"
            c = f"{r['close']:.4f}" if r.get('close') else "—"
            t = f"{r.get('closeTHB',''):.4f}" if r.get('closeTHB') else "—"
            print(f"{r['weekEnding']:<12} {o:>10} {h:>10} {l:>10} {c:>10} {t:>10}")

    elif period == "monthly":
        records = phs.get_monthly(pstore, args.symbol, months=limit)
        print(f"\n=== {args.symbol} — Monthly (last {len(records)} records) ===")
        print(f"{'Month':<8} {'Open':>10} {'High':>10} {'Low':>10} {'Close':>10} {'Avg':>10} {'THB':>10}")
        print("-" * 72)
        for r in records:
            o = f"{r['open']:.4f}" if r.get('open') else "—"
            h = f"{r['high']:.4f}" if r.get('high') else "—"
            l = f"{r['low']:.4f}" if r.get('low') else "—"
            c = f"{r['close']:.4f}" if r.get('close') else "—"
            a = f"{r.get('avgPrice',''):.4f}" if r.get('avgPrice') else "—"
            t = f"{r.get('closeTHB',''):.4f}" if r.get('closeTHB') else "—"
            print(f"{r['month']:<8} {o:>10} {h:>10} {l:>10} {c:>10} {a:>10} {t:>10}")

    # Compute simple performance metrics
    daily = phs.get_daily(pstore, args.symbol, days=0)
    if daily:
        first = daily[0]
        last = daily[-1]
        pct = ((last.get("priceTHB", last["price"]) / first["priceTHB"]) - 1) * 100 if first.get("priceTHB") else None
        print(f"\n  Period return: {pct:+.2f}% ({first['date']} → {last['date']})")


def cmd_aggregate(workspace: Path, portfolio_name: str, args) -> None:
    """Run daily→weekly, weekly→monthly, monthly→yearly aggregation."""
    pstore = phs.load(store_path(workspace, portfolio_name))
    levels = args.levels or "all"
    updated = {}

    if levels in ("weekly", "all"):
        w = phs.aggregate_weekly(pstore)
        if w:
            updated["weekly"] = w
            print(f"[weekly] Added: {w}")

    if levels in ("monthly", "all"):
        m = phs.aggregate_monthly(pstore)
        if m:
            updated["monthly"] = m
            print(f"[monthly] Added: {m}")

    if levels in ("yearly", "all"):
        y = phs.aggregate_yearly(pstore)
        if y:
            updated["yearly"] = y
            print(f"[yearly] Added: {y}")

    if not updated:
        print("[aggregate] No new records to add. All periods up to date.")

    # Update lastAggregate metadata
    today = phs.today_str()
    for lvl in ("weekly", "monthly", "yearly"):
        if lvl in updated:
            pstore.setdefault("metadata", {}).setdefault("lastAggregate", {})[lvl] = today

    phs.save(store_path(workspace, portfolio_name), pstore)


def cmd_gaps(workspace: Path, portfolio_name: str, args) -> None:
    """Detect gaps larger than max_gap_days in daily records."""
    pstore = phs.load(store_path(workspace, portfolio_name))
    max_gap = args.max_gap or 5

    symbols = [args.symbol] if args.symbol else list(pstore.get("symbols", {}).keys())

    found = False
    for sym in symbols:
        gaps = phs.detect_gaps(pstore, sym, max_gap_days=max_gap)
        if gaps:
            found = True
            for g in gaps:
                print(f"[GAP] {g['symbol']}: {g['gapStart']} → {g['gapEnd']} ({g['gapDays']} days)")
    if not found:
        print(f"[gaps] No gaps larger than {max_gap} days found.")


# ------------------------------------------------------------------
# Main CLI
# ------------------------------------------------------------------


def main() -> None:
    WORKSPACE = get_workspace_root()
    bootstrap_workspace(WORKSPACE)

    parser = argparse.ArgumentParser(description="Price History CLI")
    parser.add_argument("command", choices=["snapshot", "show", "aggregate", "gaps"],
                        help="Command to run")
    parser.add_argument("portfolio", nargs="?", help="Portfolio name")
    parser.add_argument("symbol", nargs="?", help="Symbol (for show/gaps)")
    parser.add_argument("--date", help="Record date for snapshot (YYYY-MM-DD)")
    parser.add_argument("--period", choices=["daily", "weekly", "monthly", "yearly"],
                        default="daily", help="Time period for show (default: daily)")
    parser.add_argument("--limit", type=int, default=30, help="Number of records to show")
    parser.add_argument("--levels", choices=["weekly", "monthly", "yearly", "all"],
                        default="all", help="Aggregation levels to run")
    parser.add_argument("--max-gap", type=int, default=5, help="Max gap days threshold for alerts")

    args = parser.parse_args()

    try:
        ws, portfolio_name = resolve(WORKSPACE, args.portfolio)
    except ValueError as e:
        print(f"[price_history] {e}", file=sys.stderr)
        sys.exit(1)

    if args.command == "snapshot":
        cmd_snapshot(ws, portfolio_name, args)
    elif args.command == "show":
        cmd_show(ws, portfolio_name, args)
    elif args.command == "aggregate":
        cmd_aggregate(ws, portfolio_name, args)
    elif args.command == "gaps":
        cmd_gaps(ws, portfolio_name, args)


if __name__ == "__main__":
    main()
