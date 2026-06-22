#!/usr/bin/env python3
"""
Performance Analytics CLI — MA, MACD, Bollinger Bands, performance metrics.

Usage:
    python3 analytics_entry.py ma        [portfolio] [symbol] [--periods 7,20,30]
    python3 analytics_entry.py perf      [portfolio] [symbol] [--period 3mo]
    python3 analytics_entry.py port-perf [portfolio]          [--period 1mo]
    python3 analytics_entry.py stale    [portfolio]          [--max-gap 5]
    python3 analytics_entry.py full     [portfolio]          [--period 3mo]

Examples:
    python3 analytics_entry.py ma        chirar-portfolio SCHD --periods 7,20,30
    python3 analytics_entry.py perf      chirar-portfolio SCHD --period 3mo
    python3 analytics_entry.py port-perf chirar-portfolio --period 1mo
    python3 analytics_entry.py stale     chirar-portfolio --max-gap 5
    python3 analytics_entry.py full       chirar-portfolio --period 3mo
"""

import argparse
import json
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from _workspace import get_workspace_root, bootstrap_workspace
import price_history_store as phs
import performance_analytics as pa


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def resolve_portfolio(workspace: Path, name: str | None) -> tuple[Path, str, list, dict]:
    """Return (workspace, portfolio_name, positions, pstore)."""
    if name:
        portfolio_name = name
    else:
        active = workspace / ".active_portfolio"
        portfolio_name = active.read_text().strip() if active.exists() else ""

    pos_file = workspace / "portfolio" / portfolio_name / "positions.json"
    positions = json.loads(pos_file.read_text(encoding="utf-8")) if pos_file.exists() else []
    if isinstance(positions, dict):
        positions = positions.get("positions", [])

    pstore_path = workspace / "portfolio" / portfolio_name / "price_history.json"
    pstore = phs.load(pstore_path)

    return workspace, portfolio_name, positions, pstore


# ------------------------------------------------------------------
# Commands
# ------------------------------------------------------------------

def cmd_ma(workspace: Path, portfolio_name: str, positions: list, pstore: dict, args) -> None:
    sym = args.symbol
    periods = [int(x) for x in (args.periods or "7,20,30").split(",")]
    field = args.field or "close"

    result = pa.get_ma(pstore, sym, periods=periods, price_field=field)
    if "error" in result:
        print(f"[analytics] {sym}: {result['error']}", file=sys.stderr)
        sys.exit(1)

    print(f"\n=== {sym} — Moving Averages ({field}) ===")
    print(f"{'Date':<12} {'Price':>10} {'MA_7':>10} {'MA_20':>10} {'MA_30':>10} {'BB_U':>10} {'BB_L':>10}")
    print("-" * 78)
    dates = result["dates"]
    prices = result["prices"]
    ma = result["ma"]

    for i in range(len(dates)):
        d = dates[i]
        p = prices[i] if i < len(prices) else ""
        vals = {
            "MA_7": ma.get("ma_7", [None] * len(dates)),
            "MA_20": ma.get("ma_20", [None] * len(dates)),
            "MA_30": ma.get("ma_30", [None] * len(dates)),
            "BB_U": ma.get("bb_upper", [None] * len(dates)),
            "BB_L": ma.get("bb_lower", [None] * len(dates)),
        }
        p_str = f"{p:.4f}" if p else "—"
        ma7 = f"{vals['MA_7'][i]:.4f}" if i < len(vals['MA_7']) and vals['MA_7'][i] is not None else "—"
        ma20 = f"{vals['MA_20'][i]:.4f}" if i < len(vals['MA_20']) and vals['MA_20'][i] is not None else "—"
        ma30 = f"{vals['MA_30'][i]:.4f}" if i < len(vals['MA_30']) and vals['MA_30'][i] is not None else "—"
        bbu = f"{vals['BB_U'][i]:.4f}" if i < len(vals['BB_U']) and vals['BB_U'][i] is not None else "—"
        bbl = f"{vals['BB_L'][i]:.4f}" if i < len(vals['BB_L']) and vals['BB_L'][i] is not None else "—"
        print(f"{d:<12} {p_str:>10} {ma7:>10} {ma20:>10} {ma30:>10} {bbu:>10} {bbl:>10}")


def cmd_perf(workspace: Path, portfolio_name: str, positions: list, pstore: dict, args) -> None:
    sym = args.symbol
    period = args.period or "3mo"
    field = "priceTHB" if args.thb else "close"

    result = pa.get_performance(pstore, sym, period=period, price_field=field)
    if "error" in result:
        print(f"[analytics] {sym}: {result['error']}", file=sys.stderr)
        sys.exit(1)

    print(f"\n=== {sym} — Performance ({period}, {field}) ===")
    print(f"  Period:          {result['start_date']} → {result['end_date']} ({result['n_days']} days)")
    print(f"  Price:           {result['start_price']:.4f} → {result['end_price']:.4f}")
    print(f"  Total Return:    {result['total_return_pct']:+.4f}%")
    print(f"  Annualized:      {result.get('annualized_return_pct', 'N/A'):+.4f}%" if result.get('annualized_return_pct') is not None else "  Annualized:      N/A")
    print(f"  Volatility:      {result.get('annualized_volatility_pct', 'N/A'):.4f}%" if result.get('annualized_volatility_pct') is not None else "  Volatility:      N/A")
    print(f"  Max Drawdown:    {result.get('max_drawdown_pct', 'N/A'):.4f}%" if result.get('max_drawdown_pct') is not None else "  Max Drawdown:    N/A")
    print(f"  Win Rate:        {result.get('win_rate_pct', 'N/A'):.2f}%" if result.get('win_rate_pct') is not None else "  Win Rate:        N/A")
    print(f"  Sharpe (approx):{result.get('sharpe_ratio_approx', 'N/A'):.4f}" if result.get('sharpe_ratio_approx') is not None else "  Sharpe (approx): N/A")

    # Show MACD latest
    ma_result = pa.get_ma(pstore, sym, periods=[12, 26], price_field=field)
    if "error" not in ma_result:
        macd_line = ma_result["ma"].get("macd_line", [])
        macd_sig = ma_result["ma"].get("macd_signal", [])
        if macd_line and macd_sig:
            latest = -1
            for j in range(len(macd_line) - 1, -1, -1):
                if macd_line[j] is not None and macd_sig[j] is not None:
                    latest = j
                    break
            if latest >= 0:
                ml = macd_line[latest]
                ms = macd_sig[latest]
                hist = ml - ms if (ml and ms) else None
                print(f"  MACD ({ma_result['dates'][latest]}): {ml:+.4f} / signal {ms:+.4f} / hist {hist:+.4f}")


def cmd_port_perf(workspace: Path, portfolio_name: str, positions: list, pstore: dict, args) -> None:
    period = args.period or "1mo"
    result = pa.get_portfolio_performance(pstore, positions, period=period)

    print(f"\n=== Portfolio Performance ({period}) ===")
    print(f"  Portfolio Return: {result['portfolio_return_pct']:+.4f}%")
    print(f"  Total Value:       ฿{result['total_value_thb']:,.2f}")
    print(f"\n  Per-symbol breakdown:")
    print(f"  {'Symbol':<15} {'Return':>10} {'Weight':>10} {'Contrib':>10}")
    print("  " + "-" * 47)
    for sym, pf in sorted(result["per_symbol"].items(), key=lambda x: x[1].get("total_return_pct", 0) or 0, reverse=True):
        ret = pf.get("total_return_pct", 0) or 0
        w = result["weights"].get(sym, 0) * 100
        contrib = ret * w / 100
        arrow = "▲" if ret >= 0 else "▼"
        print(f"  {sym:<15} {arrow}{abs(ret):.2f}%{'':>4} {w:>8.2f}% {contrib:>+8.4f}%")


def cmd_stale(workspace: Path, portfolio_name: str, positions: list, pstore: dict, args) -> None:
    max_gap = args.max_gap or 5
    stale = pa.get_stale_symbols(pstore, max_gap_days=max_gap)
    if stale:
        print(f"\n[STALE] Found {len(stale)} gap(s) larger than {max_gap} days:")
        for g in stale:
            print(f"  {g['symbol']}: {g['gapStart']} → {g['gapEnd']} ({g['gapDays']} days)")
    else:
        print(f"\n[OK] No gaps larger than {max_gap} days found.")


def cmd_full(workspace: Path, portfolio_name: str, positions: list, pstore: dict, args) -> None:
    period = args.period or "3mo"
    print(f"\n{'='*60}")
    print(f"  Portfolio Analytics — {portfolio_name} ({period})")
    print(f"{'='*60}")

    # Stale check
    stale = pa.get_stale_symbols(pstore)
    if stale:
        print(f"\n[STALE] {len(stale)} stale data gaps:")
        for g in stale[:5]:
            print(f"  {g['symbol']}: {g['gapStart']} → {g['gapEnd']} ({g['gapDays']} days)")
        if len(stale) > 5:
            print(f"  ... and {len(stale) - 5} more")
    else:
        print("\n[OK] No stale data gaps detected.")

    # Portfolio performance
    result = pa.get_portfolio_performance(pstore, positions, period=period)
    print(f"\n  Portfolio Return: {result['portfolio_return_pct']:+.4f}%")
    print(f"  Total Value:     ฿{result['total_value_thb']:,.2f}")

    # Per-symbol
    print(f"\n  {'Symbol':<12} {'Return':>10} {'Vol':>8} {'MaxDD':>8} {'Sharpe':>8}")
    print("  " + "-" * 50)
    for sym, pf in sorted(
        result["per_symbol"].items(),
        key=lambda x: x[1].get("total_return_pct", 0) or 0,
        reverse=True,
    ):
        ret = pf.get("total_return_pct") or 0
        vol = pf.get("annualized_volatility_pct") or 0
        dd = pf.get("max_drawdown_pct") or 0
        sh = pf.get("sharpe_ratio_approx") or 0
        arrow = "▲" if ret >= 0 else "▼"
        vol_str = f"{vol:.2f}%" if vol else "N/A"
        dd_str = f"{dd:.2f}%" if dd else "N/A"
        sh_str = f"{sh:.3f}" if sh else "N/A"
        print(f"  {sym:<12} {arrow}{abs(ret):.2f}%{'':>4} {vol_str:>8} {dd_str:>8} {sh_str:>8}")


# ------------------------------------------------------------------
# Main
# ------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description="Performance Analytics CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_ma = sub.add_parser("ma", help="Moving averages + Bollinger Bands")
    p_ma.add_argument("portfolio", nargs="?", help="Portfolio name")
    p_ma.add_argument("symbol", help="Symbol")
    p_ma.add_argument("--periods", default="7,20,30", help="SMA periods (comma-separated)")
    p_ma.add_argument("--field", choices=["close", "open", "high", "low", "priceTHB"], default="close")

    p_perf = sub.add_parser("perf", help="Per-symbol performance metrics")
    p_perf.add_argument("portfolio", nargs="?", help="Portfolio name")
    p_perf.add_argument("symbol", help="Symbol")
    p_perf.add_argument("--period", default="3mo", choices=["1wk", "1mo", "3mo", "6mo", "1y", "all"])
    p_perf.add_argument("--thb", action="store_true", help="Use priceTHB for USD stocks")

    p_port = sub.add_parser("port-perf", help="Portfolio-level performance")
    p_port.add_argument("portfolio", nargs="?", help="Portfolio name")
    p_port.add_argument("--period", default="1mo", choices=["1wk", "1mo", "3mo", "6mo", "1y", "all"])

    p_stale = sub.add_parser("stale", help="Check for stale data gaps")
    p_stale.add_argument("portfolio", nargs="?", help="Portfolio name")
    p_stale.add_argument("--max-gap", type=int, default=5)

    p_full = sub.add_parser("full", help="Full analytics report")
    p_full.add_argument("portfolio", nargs="?", help="Portfolio name")
    p_full.add_argument("--period", default="3mo", choices=["1wk", "1mo", "3mo", "6mo", "1y", "all"])

    args = parser.parse_args()

    WORKSPACE = get_workspace_root()
    bootstrap_workspace(WORKSPACE)

    ws, portfolio_name, positions, pstore = resolve_portfolio(WORKSPACE, args.portfolio)

    cmd_map = {
        "ma": cmd_ma,
        "perf": cmd_perf,
        "port-perf": cmd_port_perf,
        "stale": cmd_stale,
        "full": cmd_full,
    }

    cmd_map[args.command](ws, portfolio_name, positions, pstore, args)


if __name__ == "__main__":
    main()
