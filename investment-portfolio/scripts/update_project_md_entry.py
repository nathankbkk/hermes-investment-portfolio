#!/usr/bin/env python3
"""
Update .project.md — generates a project state summary from live data.

Reads:
  - .active_portfolio          → active portfolio name
  - portfolio/                 → list of all portfolios
  - portfolio/<name>/positions.json  → symbol coverage per portfolio
  - scraper_manager            → registered scrapers + routing

Writes:
  - .project.md                → human-readable state summary

This script is called automatically at the end of:
  - create_portfolio_entry.py  (after creating a new portfolio)
  - update_portfolio_entry.py  (after price update pipeline)

Or run manually:
  python3 scripts/update_project_md_entry.py
"""

import sys
import json
from pathlib import Path
from datetime import datetime, timezone

SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))

from _workspace import get_workspace_root, bootstrap_workspace

WORKSPACE = get_workspace_root()
bootstrap_workspace(WORKSPACE)

PROJECT_ROOT = WORKSPACE
PORTFOLIO_ROOT = WORKSPACE / "portfolio"
OUTPUT_FILE = WORKSPACE / ".project.md"


# ---------------------------------------------------------------------------
# Section builders
# ---------------------------------------------------------------------------

def get_active_portfolio() -> str | None:
    f = PROJECT_ROOT / ".active_portfolio"
    if f.exists():
        return f.read_text().strip()
    return None


def list_portfolios() -> list[dict]:
    """Return list of portfolio info dicts."""
    if not PORTFOLIO_ROOT.exists():
        return []
    portfolios = []
    for d in sorted(PORTFOLIO_ROOT.iterdir()):
        if not d.is_dir():
            continue
        pos_file = d / "positions.json"
        active_marker = ""
        if get_active_portfolio() == d.name:
            active_marker = " ✅"
        created = ""
        try:
            created = datetime.fromtimestamp(d.stat().st_ctime, tz=timezone.utc).strftime("%Y-%m-%d")
        except Exception:
            pass
        portfolios.append({
            "name": d.name,
            "created": created,
            "active": active_marker,
            "has_positions": pos_file.exists(),
        })
    return portfolios


def summarize_positions(portfolio_name: str) -> list[dict]:
    """Return a list of symbol summaries from positions.json."""
    pos_file = PORTFOLIO_ROOT / portfolio_name / "positions.json"
    if not pos_file.exists():
        return []
    try:
        positions = json.loads(pos_file.read_text())
    except Exception:
        return []
    return [
        {
            "symbol": p.get("symbol", ""),
            "class": p.get("class", ""),
            "quantity": p.get("totalQuantity"),
            "avg_cost": p.get("avgCost"),
            "currency": p.get("currency", ""),
            "data_source": p.get("dataSource", ""),
            "broker": p.get("broker", ""),
            "current_price": p.get("currentPrice"),
            "market_value_thb": p.get("marketValueTHB"),
            "unrealized_pl_thb": p.get("unrealizedPLTHB"),
        }
        for p in positions
    ]


def get_registered_scrapers() -> list[dict]:
    """Return list of registered scraper info."""
    sys.path.insert(0, str(SCRIPTS_DIR))
    try:
        from scraper_manager import ScraperManager
    except Exception:
        return []
    sm = ScraperManager()
    sm.discover_builtin()
    scrapers = []
    for name in sm.list_scrapers():
        info = sm.scraper_info(name)
        scrapers.append({
            "name": name,
            "module": info.get("module", ""),
            "ticker_pat": info.get("ticker_pat"),
            "broker_pat": info.get("broker_pat"),
            "currency": info.get("currency"),
        })
    return scrapers


def get_symbol_coverage(positions: list[dict]) -> dict:
    """Group positions by dataSource, count and list symbols."""
    coverage = {}
    for p in positions:
        ds = p.get("data_source") or "manual"
        if ds not in coverage:
            coverage[ds] = []
        sym = p.get("symbol", "")
        if sym:
            coverage[ds].append(sym)
    return coverage


# ---------------------------------------------------------------------------
# Markdown builders
# ---------------------------------------------------------------------------

def fmt_table(headers: list[str], rows: list[list[str]]) -> str:
    """Build a GitHub-flavored markdown table."""
    col_widths = [len(h) for h in headers]
    for row in rows:
        for i, cell in enumerate(row):
            col_widths[i] = max(col_widths[i], len(str(cell)))
    lines = []
    header_line = "| " + " | ".join(h.ljust(col_widths[i]) for i, h in enumerate(headers)) + " |"
    sep_line = "|" + "|".join("-" * (w + 2) for w in col_widths) + "|"
    lines.append(header_line)
    lines.append(sep_line)
    for row in rows:
        cell_line = "| " + " | ".join(str(c).ljust(col_widths[i]) for i, c in enumerate(row)) + " |"
        lines.append(cell_line)
    return "\n".join(lines)


def build_markdown(
    active_portfolio: str | None,
    portfolios: list[dict],
    scrapers: list[dict],
) -> str:
    """Build the .project.md content."""
    lines = []
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    lines.append(f"# Project State — {ts}")
    lines.append("")
    lines.append("> **Auto-generated** — ไม่ต้องแก้มือ ใช้ `python3 scripts/update_project_md_entry.py` เพื่ออัปเดต")
    lines.append("")

    # Active portfolio
    lines.append("## Active Portfolio")
    if active_portfolio:
        lines.append(f"`{active_portfolio}`")
    else:
        lines.append("*ไม่มี active portfolio — ใช้ `python3 scripts/create_portfolio_entry.py <name> --active` เพื่อสร้าง*")
    lines.append("")

    # Portfolios
    lines.append("## Portfolios")
    if portfolios:
        headers = ["Name", "Created", "Status"]
        rows = [[p["name"], p["created"], "active" if p["active"] else "—"] for p in portfolios]
        lines.append(fmt_table(headers, rows))
    else:
        lines.append("*ยังไม่มี portfolio — สร้างด้วย `create_portfolio_entry.py`*")
    lines.append("")

    # Registered scrapers
    lines.append("## Registered Scrapers")
    if scrapers:
        headers = ["Name", "Module", "Ticker Pattern", "Broker Pattern", "Currency"]
        rows = [
            [
                s["name"],
                s["module"] or "—",
                s["ticker_pat"] or "—",
                s["broker_pat"] or "—",
                s["currency"] or "—",
            ]
            for s in scrapers
        ]
        lines.append(fmt_table(headers, rows))
    else:
        lines.append("*ไม่พบ scraper — ตรวจสอบ `scraper_manager.py`*")
    lines.append("")

    # Per-portfolio symbol coverage
    if active_portfolio:
        positions = summarize_positions(active_portfolio)
        if positions:
            lines.append(f"## Symbol Coverage — {active_portfolio}")
            lines.append("")
            headers = ["Symbol", "Class", "Qty", "Avg Cost", "Currency", "Source", "Current NAV"]
            rows = []
            for p in positions:
                qty = f"{p['quantity']:.4g}" if p["quantity"] else "—"
                cost = f"{p['avg_cost']:.4f}" if p["avg_cost"] else "—"
                price = f"{p['current_price']:.4f}" if p["current_price"] else "—"
                rows.append([
                    p["symbol"] or "—",
                    p["class"] or "—",
                    qty,
                    cost,
                    p["currency"] or "—",
                    (p["data_source"] or "manual").replace("_scraper.scraper", "").replace("_scraper", ""),
                    price,
                ])
            lines.append(fmt_table(headers, rows))
            lines.append("")

            # Data source coverage summary
            coverage = get_symbol_coverage(positions)
            lines.append("### Coverage by Source")
            cov_headers = ["Data Source", "Symbols"]
            cov_rows = [[k.replace("_scraper.scraper", "").replace("_scraper", ""), ", ".join(v)] for k, v in sorted(coverage.items())]
            lines.append(fmt_table(cov_headers, cov_rows))
            lines.append("")
    else:
        lines.append("## Symbol Coverage")
        lines.append("*ไม่มี active portfolio จึงไม่แสดง symbol coverage*")
        lines.append("")

    lines.append("---")
    lines.append(f"*Updated: {ts}*")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    active = get_active_portfolio()
    portfolios = list_portfolios()
    scrapers = get_registered_scrapers()

    content = build_markdown(active, portfolios, scrapers)
    OUTPUT_FILE.write_text(content, encoding="utf-8")
    print(f"[.project.md] Updated — {OUTPUT_FILE}", file=sys.stderr)
    print(f"  Active portfolio: {active or '(none)'}")
    print(f"  Portfolios: {len(portfolios)}")
    print(f"  Scrapers: {len(scrapers)}")


if __name__ == "__main__":
    main()
