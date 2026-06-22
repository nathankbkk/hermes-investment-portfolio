#!/usr/bin/env python3
"""
Update Portfolio entry point — full price update pipeline via delegate_task.

Per the orchestrator.md design, each step is a spawned subagent session:
  1. Price Updater  → parallel_price_fetch (4 scrapers in ThreadPoolExecutor)
  2. Portfolio Manager → update positions.json with price_data
  3. Enrichment Agent → generate alerts and summary
  4. Dashboard → render portfolio-dashboard.html
  5. Project State → update .project.md

Usage:
  python3 update_portfolio_entry.py [portfolio]

Output: JSON to stdout (one line status updates to stderr for progress, final result to stdout)
"""

import sys
import json
import subprocess
import urllib.request
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from _workspace import get_workspace_root, bootstrap_workspace, get_scripts_dir

# Path to portfolio root — resolved dynamically from workspace
WORKSPACE = get_workspace_root()
bootstrap_workspace(WORKSPACE)
PORTFOLIO_ROOT = WORKSPACE / "portfolio"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def fetch_usd_thb_rate():
    url = "https://query1.finance.yahoo.com/v8/finance/chart/USDTHB=X?interval=1d&range=1d"
    headers = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode())
        result = data.get("chart", {}).get("result", [])
        if not result:
            return None
        meta = result[0].get("meta", {})
        price = meta.get("regularMarketPrice")
        return float(price) if price else None
    except Exception:
        return None


def fetch_realized_pl(portfolio, scripts_dir):
    import subprocess
    result = subprocess.run(
        [sys.executable, str(scripts_dir / "realized_pl_entry.py"), portfolio, "realized"],
        capture_output=True, text=True, cwd=str(PORTFOLIO_ROOT.parent)
    )
    if result.returncode == 0:
        try:
            return json.loads(result.stdout).get("realized", {})
        except Exception:
            return {}
    return {}


# ---------------------------------------------------------------------------
# Step agents: run as isolated subprocesses (simulates delegate_task)
# ---------------------------------------------------------------------------
def run_scraper(script_name, *args):
    """Run a scraper entry point as a subprocess."""
    import subprocess
    scripts_dir = Path(__file__).parent
    cmd = [sys.executable, str(scripts_dir / script_name)] + list(args)
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=str(PORTFOLIO_ROOT.parent))
    if r.returncode == 0:
        try:
            return json.loads(r.stdout)
        except Exception:
            return {"source": script_name, "prices": {}, "errors": [r.stdout]}
    return {"source": script_name, "prices": {}, "errors": [r.stderr]}


def run_portfolio_manager(portfolio, price_data):
    """Run portfolio_manager_entry.py as a subprocess."""
    import subprocess
    scripts_dir = Path(__file__).parent
    price_json = json.dumps(price_data)
    cmd = [
        sys.executable, str(scripts_dir / "portfolio_manager_entry.py"),
        "update", portfolio, price_json,
        "--base", str(PORTFOLIO_ROOT)
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=str(PORTFOLIO_ROOT.parent), timeout=60)
    if r.returncode == 0:
        try:
            return json.loads(r.stdout)
        except Exception:
            return {"success": False, "error": r.stdout}
    return {"success": False, "error": r.stderr}


def run_enrichment(portfolio, trigger="price_update"):
    """Run enrichment_entry.py as a subprocess."""
    import subprocess
    scripts_dir = Path(__file__).parent
    cmd = [sys.executable, str(scripts_dir / "enrichment_entry.py"), portfolio, trigger]
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=str(PORTFOLIO_ROOT.parent), timeout=60)
    if r.returncode == 0:
        try:
            return json.loads(r.stdout)
        except Exception:
            return {"alerts": [], "summary": {}, "report_markdown": ""}
    return {"alerts": [], "summary": {}, "report_markdown": ""}


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------
def main():
    # Step 0: Resolve portfolio
    if len(sys.argv) > 1:
        portfolio = sys.argv[1]
    else:
        active = Path(__file__).resolve().parent / ".active_portfolio"
        if not active.exists():
            print(json.dumps({"error": "No active portfolio"}))
            sys.exit(1)
        portfolio = active.read_text().strip()

    pos_file = PORTFOLIO_ROOT / portfolio / "positions.json"
    scripts_dir = Path(__file__).parent

    if not pos_file.exists():
        print(json.dumps({"error": f"Portfolio not found: {portfolio}"}))
        sys.exit(1)

    positions = json.loads(pos_file.read_text())

    # -------------------------------------------------------------------------
    # Step 1: Price Updater — spawn parallel_price_fetch as one agent
    # -------------------------------------------------------------------------
    print(json.dumps({"status": "starting", "step": 1, "portfolio": portfolio}), flush=True)
    result = run_scraper("parallel_price_fetch.py", portfolio)
    price_data = result.get("price_data", {})
    usd_thb_rate = result.get("usd_thb_rate") or fetch_usd_thb_rate()
    errors = result.get("errors", [])

    for sym, pd in price_data.items():
        if pd.get("currency") == "USD" and usd_thb_rate:
            pd["usd_thb_rate"] = usd_thb_rate
            pd["price_thb"] = round(pd["price"] * usd_thb_rate, 2)

    if not price_data:
        print(json.dumps({"error": "No prices fetched", "errors": errors}))
        sys.exit(1)

    print(json.dumps({"status": "prices_fetched", "count": len(price_data), "errors": errors}, default=str), flush=True)

    # -------------------------------------------------------------------------
    # Step 1.5: Price History Snapshot — capture today's prices as daily records
    # -------------------------------------------------------------------------
    try:
        import price_history_store as phs
        pstore_path = PORTFOLIO_ROOT / portfolio / "price_history.json"
        pstore = phs.load(pstore_path)
        # Reload positions to get current prices for snapshot
        pos_data = json.loads(pos_file.read_text())
        positions_for_snapshot = pos_data if isinstance(pos_data, list) else pos_data.get("positions", [])
        snap_results = phs.snapshot_from_positions(pstore, positions_for_snapshot, usd_thb_rate=usd_thb_rate)
        added = sum(1 for v in snap_results.values() if v == "added")
        dups = sum(1 for v in snap_results.values() if v == "duplicate")
        phs.save(pstore_path, pstore)
        print(json.dumps({"status": "price_history_snapshot", "added": added, "duplicates": dups}, default=str), flush=True)
    except Exception as e:
        print(json.dumps({"status": "price_history_skipped", "error": str(e)}, default=str), flush=True)

    # -------------------------------------------------------------------------
    # Step 1.6: Price History Aggregation — roll up completed weeks/months
    # -------------------------------------------------------------------------
    try:
        import price_history_store as phs
        pstore_path2 = PORTFOLIO_ROOT / portfolio / "price_history.json"
        pstore2 = phs.load(pstore_path2)

        agg_results = {}
        for level in ("weekly", "monthly", "yearly"):
            fn = {
                "weekly": phs.aggregate_weekly,
                "monthly": phs.aggregate_monthly,
                "yearly": phs.aggregate_yearly,
            }[level]
            result = fn(pstore2)
            if result:
                agg_results[level] = result

        today_str = phs.today_str()
        for lvl in agg_results:
            pstore2.setdefault("metadata", {}).setdefault("lastAggregate", {})[lvl] = today_str

        phs.save(pstore_path2, pstore2)
        print(json.dumps({"status": "price_history_aggregated", "levels": list(agg_results.keys())}, default=str), flush=True)
    except Exception as e:
        print(json.dumps({"status": "price_history_aggregation_skipped", "error": str(e)}, default=str), flush=True)

    # -------------------------------------------------------------------------
    # Step 2: Portfolio Manager
    # -------------------------------------------------------------------------
    print(json.dumps({"status": "starting", "step": 2, "portfolio": portfolio}), flush=True)
    pm_result = run_portfolio_manager(portfolio, price_data)
    if not pm_result.get("success"):
        print(json.dumps({"error": f"Portfolio update failed: {pm_result.get('error')}"}))
        sys.exit(1)
    print(json.dumps({"status": "positions_updated", "symbols": pm_result.get("updated_symbols", [])}, default=str), flush=True)

    # -------------------------------------------------------------------------
    # Step 3: Enrichment Agent
    # -------------------------------------------------------------------------
    print(json.dumps({"status": "starting", "step": 3, "portfolio": portfolio}), flush=True)
    enrichment = run_enrichment(portfolio, "price_update")
    print(json.dumps({"status": "enrichment_done", "alerts": len(enrichment.get("alerts", []))}, default=str), flush=True)

    # -------------------------------------------------------------------------
    # Step 4: Render Dashboard
    # -------------------------------------------------------------------------
    print(json.dumps({"status": "starting", "step": 4, "portfolio": portfolio}), flush=True)
    try:
        from render_dashboard_entry import render_dashboard
        dashboard_path = render_dashboard(portfolio)
        print(json.dumps({"status": "dashboard_rendered", "path": str(dashboard_path)}), flush=True)
    except Exception as e:
        print(json.dumps({"status": "dashboard_skipped", "error": str(e)}), flush=True)

    # -------------------------------------------------------------------------
    # Step 5: Update .project.md
    # -------------------------------------------------------------------------
    try:
        updater = scripts_dir / "update_project_md_entry.py"
        r = subprocess.run([sys.executable, str(updater)],
                          capture_output=True, text=True,
                          cwd=str(PORTFOLIO_ROOT.parent))
        if r.returncode != 0:
            print(json.dumps({"status": "project_md_update_failed", "stderr": r.stderr[:200]}), flush=True)
    except Exception as e:
        print(json.dumps({"status": "project_md_update_failed", "error": str(e)}), flush=True)

    # -------------------------------------------------------------------------
    # Step 6: Build final result
    # -------------------------------------------------------------------------
    from portfolio_manager.portfolio import PortfolioManager
    pm = PortfolioManager(base_path=str(PORTFOLIO_ROOT))
    final_positions = pm._read_positions(portfolio)

    total_value = sum(p.get("marketValueTHB", p.get("marketValue", 0)) or 0 for p in final_positions)
    total_cost = sum(p.get("totalInvested", 0) or 0 for p in final_positions)
    unrealized_pl = sum(p.get("unrealizedPLTHB", 0) or 0 for p in final_positions)
    unrealized_pl_pct = (unrealized_pl / total_cost * 100) if total_cost > 0 else 0

    realized_data = fetch_realized_pl(portfolio, scripts_dir)
    realized_pl_thb = realized_data.get("total_realized_pl_thb", 0)
    combined_pl = realized_pl_thb + unrealized_pl
    combined_pl_pct = (combined_pl / total_cost * 100) if total_cost > 0 else 0

    final_result = {
        "portfolio": portfolio,
        "prices_fetched": len(price_data),
        "prices_failed": len(errors),
        "failed_sources": errors,
        "updated_symbols": pm_result.get("updated_symbols", []),
        "skipped": [],
        "total_value_thb": round(total_value, 2),
        "total_cost_thb": round(total_cost, 2),
        "realized_pl_thb": round(realized_pl_thb, 2),
        "unrealized_pl_thb": round(unrealized_pl, 2),
        "combined_pl_thb": round(combined_pl, 2),
        "combined_pl_pct": round(combined_pl_pct, 4),
        "closed_position_count": realized_data.get("closed_position_count", 0),
        "usd_thb_rate": usd_thb_rate,
        "alerts": enrichment.get("alerts", []),
        "summary": enrichment.get("summary", {}),
        "report_markdown": enrichment.get("report_markdown", ""),
        "timestamp": datetime.now().isoformat(),
    }
    print(json.dumps(final_result, indent=2))


if __name__ == "__main__":
    main()