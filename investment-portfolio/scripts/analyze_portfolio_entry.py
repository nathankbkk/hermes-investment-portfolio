#!/usr/bin/env python3
"""
Analyze Portfolio entry point — reads cached data + structures enriched package for AI layer.

Does NOT fetch prices or search web. Assumes `update_portfolio_entry.py` or cron has run recently.

The AI layer (orchestrator) will:
  1. Receive this enriched data package
  2. Generate its own search topics based on current market conditions
  3. Search web for relevant news
  4. Produce narrative analysis

Usage:
  python3 analyze_portfolio_entry.py [portfolio]

Output: JSON to stdout
{
  "portfolio": str,
  "timestamp": str,
  "data": {
    "totals": {...},
    "positions": [...],
    "positions_enriched": [...],
    "risk_metrics": {...},
    "asset_allocation": {...},
    "realized_pl": {...},
    "alerts": {...},
    "trade_recommendations": [...],
    "rebalancing_analysis": {...}
  },
  "ai_prompt": str,
  "report_markdown": str
}
"""

import sys
import json
import subprocess
import math
from pathlib import Path
from datetime import datetime
from collections import defaultdict

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from _workspace import get_workspace_root, bootstrap_workspace

WORKSPACE = get_workspace_root()
bootstrap_workspace(WORKSPACE)
PORTFOLIO_ROOT = WORKSPACE / "portfolio"


# ---------------------------------------------------------------------------
# Sector / asset class mapping
# ---------------------------------------------------------------------------
SECTOR_MAP = {
    "K-GA-A(D)": "TH_EQUITY",
    "K-GINFRA-A(D)": "TH_INFRA",
    "K-WPLIGHT": "TH_EQUITY",
    "K-GDBOND-A(A)": "TH_BOND",
    "UIFT-N": "TH_EQUITY",
    "K-CHINA-A(D)": "CHINA_EQUITY",
    "K-ATECH": "TH_TECH",
    "K-US500X-A(A)": "US_EQUITY",
    "K-USXNDQ-A(A)": "US_TECH",
    "GOLD": "GOLD",
    "O": "US_REIT",
    "SCHD": "US_DIVIDEND",
    "ABR": "US_REIT",
}

# Target allocation for rebalancing analysis (user-defined)
TARGET_ALLOCATION = {
    "TH_EQUITY": 35.0,
    "TH_INFRA": 15.0,
    "TH_BOND": 10.0,
    "CHINA_EQUITY": 5.0,
    "TH_TECH": 10.0,
    "US_EQUITY": 10.0,
    "US_TECH": 5.0,
    "GOLD": 5.0,
    "US_REIT": 2.0,
    "US_DIVIDEND": 3.0,
}


def _today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def read_positions(portfolio: str, base: Path):
    """Read cached positions.json."""
    pos_file = base / portfolio / "positions.json"
    if not pos_file.exists():
        return []
    data = json.loads(pos_file.read_text(encoding="utf-8"))
    if isinstance(data, dict) and "positions" in data:
        return data["positions"]
    return data


def read_config(portfolio: str, base: Path):
    """Read cached config.json."""
    cfg_file = base / portfolio / "config.json"
    if not cfg_file.exists():
        return {}
    return json.loads(cfg_file.read_text(encoding="utf-8"))


def read_transactions(portfolio: str, base: Path):
    """Read transactions.jsonl."""
    tx_file = base / portfolio / "transactions.jsonl"
    if not tx_file.exists():
        return []
    txs = []
    with open(tx_file) as f:
        for line in f:
            line = line.strip()
            if line:
                txs.append(json.loads(line))
    return txs


def fetch_realized_pl(portfolio: str) -> dict:
    """Call realized_pl_entry.py to get realized P&L data."""
    scripts_dir = Path(__file__).parent
    result = subprocess.run(
        [sys.executable, str(scripts_dir / "realized_pl_entry.py"), portfolio, "realized"],
        capture_output=True, text=True, cwd=str(PORTFOLIO_ROOT.parent)
    )
    if result.returncode == 0:
        try:
            data = json.loads(result.stdout)
            return data.get("realized", {})
        except Exception:
            return {}
    return {}


# ---------------------------------------------------------------------------
# Enrichment calculations
# ---------------------------------------------------------------------------
def calculate_drawdown(position: dict) -> dict:
    """Calculate drawdown metrics from peak."""
    peak = position.get("peakPrice", position.get("currentPrice", 0))
    cur = position.get("currentPrice", 0)
    avg = position.get("avgCost", 0)

    if peak and cur and peak > 0:
        drawdown_from_peak = (cur - peak) / peak
    else:
        drawdown_from_peak = 0.0

    if avg and cur and avg > 0:
        drawdown_from_cost = (cur - avg) / avg
    else:
        drawdown_from_cost = 0.0

    peak_date = position.get("peakPriceDate", "")
    days_since_peak = None
    if peak_date:
        try:
            peak_dt = datetime.strptime(peak_date, "%Y-%m-%d")
            days_since_peak = (datetime.now() - peak_dt).days
        except ValueError:
            pass

    return {
        "drawdownFromPeakPct": round(drawdown_from_peak * 100, 2),
        "drawdownFromCostPct": round(drawdown_from_cost * 100, 2),
        "peakPrice": peak,
        "peakPriceDate": peak_date,
        "daysSincePeak": days_since_peak,
    }


def calculate_asset_allocation(positions: list) -> dict:
    """Group positions by asset class and sector."""
    by_class = defaultdict(float)
    by_sector = defaultdict(float)
    by_currency = defaultdict(float)

    for p in positions:
        if p.get("class") == "CASH":
            continue  # Skip cash from sector allocation
        val = p.get("marketValueTHB", p.get("marketValue", 0)) or 0
        cls = p.get("class", "UNKNOWN")
        sector = SECTOR_MAP.get(p["symbol"], "UNKNOWN")
        currency = p.get("currency", "THB")

        by_class[cls] += val
        by_sector[sector] += val
        by_currency[currency] += val

    total = sum(by_class.values())

    return {
        "byClass": {k: {"valueThb": round(v, 2), "pct": round(v / total * 100, 2)} for k, v in sorted(by_class.items(), key=lambda x: -x[1])},
        "bySector": {k: {"valueThb": round(v, 2), "pct": round(v / total * 100, 2)} for k, v in sorted(by_sector.items(), key=lambda x: -x[1])},
        "byCurrency": {k: {"valueThb": round(v, 2), "pct": round(v / total * 100, 2)} for k, v in sorted(by_currency.items(), key=lambda x: -x[1])},
        "totalValueThb": round(total, 2),
    }


def calculate_risk_metrics(positions: list, realized_pl: dict) -> dict:
    """Calculate risk and concentration metrics."""
    invest_positions = [p for p in positions if p.get("class") != "CASH"]
    if not invest_positions:
        return {}

    total_value = sum(p.get("marketValueTHB", p.get("marketValue", 0)) or 0 for p in invest_positions)
    total_invested = sum(p.get("totalInvested", 0) or 0 for p in invest_positions)

    # Concentration
    sorted_by_value = sorted(invest_positions, key=lambda x: x.get("marketValueTHB", 0) or 0, reverse=True)
    top3_value = sum(p.get("marketValueTHB", 0) or 0 for p in sorted_by_value[:3])
    top5_value = sum(p.get("marketValueTHB", 0) or 0 for p in sorted_by_value[:5])

    # Largest drawdown
    max_drawdown = None
    max_drawdown_symbol = None
    for p in invest_positions:
        peak = p.get("peakPrice", p.get("currentPrice", 0))
        cur = p.get("currentPrice", 0)
        if peak and cur and peak > 0:
            dd = (cur - peak) / peak
            if max_drawdown is None or dd < max_drawdown:
                max_drawdown = dd
                max_drawdown_symbol = p["symbol"]

    # Best / worst performer
    sorted_by_pl = sorted(invest_positions, key=lambda x: x.get("unrealizedPLPct", 0) or 0, reverse=True)
    best = sorted_by_pl[0] if sorted_by_pl else {}
    worst = sorted_by_pl[-1] if sorted_by_pl else {}

    # Volatility proxy: std dev of unrealizedPLPct
    pl_pcts = [p.get("unrealizedPLPct", 0) or 0 for p in invest_positions]
    mean_pl = sum(pl_pcts) / len(pl_pcts) if pl_pcts else 0
    variance = sum((x - mean_pl) ** 2 for x in pl_pcts) / len(pl_pcts) if pl_pcts else 0
    volatility = math.sqrt(variance)

    # Sharpe-like ratio (simplified, no risk-free rate)
    sharpe_like = mean_pl / volatility if volatility > 0 else 0

    # Realized P&L summary
    realized_total = realized_pl.get("total_realized_pl_thb", 0)

    return {
        "concentration": {
            "top3WeightPct": round(top3_value / total_value * 100, 2) if total_value > 0 else 0,
            "top5WeightPct": round(top5_value / total_value * 100, 2) if total_value > 0 else 0,
            "largestPositionSymbol": sorted_by_value[0]["symbol"] if sorted_by_value else None,
            "largestPositionWeightPct": round((sorted_by_value[0].get("marketValueTHB", 0) or 0) / total_value * 100, 2) if sorted_by_value and total_value > 0 else 0,
        },
        "drawdown": {
            "maxDrawdownFromPeakPct": round(max_drawdown * 100, 2) if max_drawdown is not None else 0,
            "maxDrawdownSymbol": max_drawdown_symbol,
        },
        "performance": {
            "bestPerformerSymbol": best.get("symbol"),
            "bestPerformerPLPct": round((best.get("unrealizedPLPct", 0) or 0) * 100, 2),
            "worstPerformerSymbol": worst.get("symbol"),
            "worstPerformerPLPct": round((worst.get("unrealizedPLPct", 0) or 0) * 100, 2),
        },
        "volatility": {
            "portfolioVolatilityPct": round(volatility * 100, 2),
            "sharpeLikeRatio": round(sharpe_like, 4),
        },
        "realizedPL": {
            "totalRealizedPLThb": round(realized_total, 2),
            "closedPositionCount": realized_pl.get("closed_position_count", 0),
        },
    }


def generate_alerts(positions: list, config: dict) -> list:
    """Generate alerts with context."""
    alerts = []
    alert_prefs = config.get("alert_preferences", {})
    threshold_nav = alert_prefs.get("nav_change_threshold_percent", 5.0)
    trailing_stop_pct = alert_prefs.get("trailing_stop_pct", 15.0)

    for p in positions:
        if p.get("class") == "CASH":
            continue
        pl_pct_raw = p.get("unrealizedPLPct", 0) or 0
        pl_pct = pl_pct_raw * 100

        # NAV change alerts
        if abs(pl_pct) >= threshold_nav:
            severity = "critical" if pl_pct <= -10 else ("warning" if pl_pct <= -5 else ("warning" if pl_pct >= 10 else "info"))
            direction = "up" if pl_pct >= 0 else "down"
            alerts.append({
                "symbol": p["symbol"],
                "type": "nav_change",
                "severity": severity,
                "message": f"{p['symbol']} {direction} {pl_pct:+.2f}% from avg cost",
                "changePct": round(pl_pct, 2),
                "currentPrice": p.get("currentPrice"),
                "avgCost": p.get("avgCost"),
            })

        # Trailing stop alerts
        peak = p.get("peakPrice", p.get("currentPrice", 0))
        cur = p.get("currentPrice", 0)
        if peak and cur and peak > 0:
            drawdown = (cur - peak) / peak * 100
            if drawdown <= -trailing_stop_pct:
                alerts.append({
                    "symbol": p["symbol"],
                    "type": "trailing_stop",
                    "severity": "critical",
                    "message": f"{p['symbol']} dropped {abs(drawdown):.1f}% from peak ({peak:.4f} -> {cur:.4f})",
                    "drawdownPct": round(drawdown, 2),
                    "peakPrice": peak,
                    "currentPrice": cur,
                })

        # Weight drift alerts
        wt = p.get("weight", 0) or 0
        if wt > 0.30:
            alerts.append({
                "symbol": p["symbol"],
                "type": "weight_drift",
                "severity": "info",
                "message": f"{p['symbol']} now {wt*100:.1f}% of portfolio",
                "weightPct": round(wt * 100, 2),
            })

    return alerts


def generate_trade_recommendations(positions: list, risk_metrics: dict) -> list:
    """Generate actionable trade recommendations based on rules."""
    recommendations = []

    for p in positions:
        if p.get("class") == "CASH":
            continue
        sym = p["symbol"]
        pl_pct = (p.get("unrealizedPLPct", 0) or 0) * 100
        dd_peak = p.get("peakPrice", p.get("currentPrice", 0))
        cur = p.get("currentPrice", 0)
        dd_pct = ((cur - dd_peak) / dd_peak * 100) if dd_peak and dd_peak > 0 else 0
        wt = (p.get("weight", 0) or 0) * 100
        qty = p.get("totalQuantity", 0)
        val = p.get("marketValueTHB", 0) or 0

        # Rule 1: Severe loss -> consider cut loss
        if pl_pct <= -20:
            recommendations.append({
                "symbol": sym,
                "action": "REVIEW_CUT_LOSS",
                "confidence": "high",
                "reason": f"Deep unrealized loss {pl_pct:.1f}% — evaluate whether thesis still valid",
                "suggestedPct": 100,
                "estimatedUnits": round(qty, 4),
                "estimatedValueThb": round(val, 2),
            })

        # Rule 2: Large gain + high concentration -> take partial profit
        elif pl_pct >= 15 and wt >= 15:
            sell_pct = 30
            recommendations.append({
                "symbol": sym,
                "action": "TAKE_PARTIAL_PROFIT",
                "confidence": "medium",
                "reason": f"Strong gain {pl_pct:.1f}% but large position {wt:.1f}% — reduce concentration",
                "suggestedPct": sell_pct,
                "estimatedUnits": round(qty * sell_pct / 100, 4),
                "estimatedValueThb": round(val * sell_pct / 100, 2),
            })

        # Rule 3: Trailing stop breached
        elif dd_pct <= -15:
            recommendations.append({
                "symbol": sym,
                "action": "TRAILING_STOP",
                "confidence": "high",
                "reason": f"Dropped {abs(dd_pct):.1f}% from peak — trailing stop triggered",
                "suggestedPct": 50,
                "estimatedUnits": round(qty * 0.5, 4),
                "estimatedValueThb": round(val * 0.5, 2),
            })

        # Rule 4: Moderate loss in non-core position
        elif pl_pct <= -7 and wt < 5:
            recommendations.append({
                "symbol": sym,
                "action": "REVIEW_NON_CORE",
                "confidence": "low",
                "reason": f"Small position {wt:.1f}% losing {pl_pct:.1f}% — consider consolidating",
                "suggestedPct": 100,
                "estimatedUnits": round(qty, 4),
                "estimatedValueThb": round(val, 2),
            })

    return recommendations


def calculate_rebalancing_analysis(positions: list, allocation: dict, total_value: float) -> dict:
    """Compare current allocation vs target and suggest rebalancing."""
    current_by_sector = allocation.get("bySector", {})
    drift_analysis = []
    total_rebalance_value = 0

    for sector, target_pct in TARGET_ALLOCATION.items():
        current = current_by_sector.get(sector, {"valueThb": 0, "pct": 0})
        current_pct = current["pct"]
        drift_pct = current_pct - target_pct
        drift_value = total_value * drift_pct / 100

        if abs(drift_pct) >= 3:  # Only flag significant drift
            drift_analysis.append({
                "sector": sector,
                "targetPct": target_pct,
                "currentPct": round(current_pct, 2),
                "driftPct": round(drift_pct, 2),
                "driftValueThb": round(drift_value, 2),
                "action": "REDUCE" if drift_pct > 0 else "INCREASE",
            })
            total_rebalance_value += abs(drift_value)

    # Sort by absolute drift
    drift_analysis.sort(key=lambda x: abs(x["driftPct"]), reverse=True)

    return {
        "targetAllocation": TARGET_ALLOCATION,
        "driftAnalysis": drift_analysis,
        "totalRebalanceValueThb": round(total_rebalance_value, 2),
        "rebalanceNeeded": len(drift_analysis) > 0,
    }


def calculate_portfolio_health_score(risk_metrics: dict, allocation: dict) -> dict:
    """Calculate an overall portfolio health score (0-100)."""
    score = 100
    reasons = []

    # Deduct for concentration
    top3 = risk_metrics.get("concentration", {}).get("top3WeightPct", 0)
    if top3 > 50:
        score -= 15
        reasons.append("High concentration: top 3 > 50%")
    elif top3 > 40:
        score -= 8
        reasons.append("Moderate concentration: top 3 > 40%")

    # Deduct for large drawdown
    max_dd = abs(risk_metrics.get("drawdown", {}).get("maxDrawdownFromPeakPct", 0))
    if max_dd > 25:
        score -= 15
        reasons.append(f"Severe drawdown: {max_dd:.1f}%")
    elif max_dd > 15:
        score -= 8
        reasons.append(f"Significant drawdown: {max_dd:.1f}%")

    # Deduct for volatility
    vol = risk_metrics.get("volatility", {}).get("portfolioVolatilityPct", 0)
    if vol > 20:
        score -= 10
        reasons.append(f"High volatility: {vol:.1f}%")
    elif vol > 15:
        score -= 5
        reasons.append(f"Elevated volatility: {vol:.1f}%")

    # Deduct for under-diversification (single sector > 50%)
    by_sector = allocation.get("bySector", {})
    for sector, data in by_sector.items():
        if data["pct"] > 50:
            score -= 10
            reasons.append(f"Sector concentration: {sector} = {data['pct']:.1f}%")
            break

    # Bonus for positive combined P&L
    realized = risk_metrics.get("realizedPL", {}).get("totalRealizedPLThb", 0)
    if realized > 0:
        score += 5
        reasons.append("Positive realized P&L track record")

    score = max(0, min(100, score))

    return {
        "score": score,
        "rating": "Excellent" if score >= 90 else ("Good" if score >= 75 else ("Fair" if score >= 60 else "Poor")),
        "reasons": reasons,
    }


# ---------------------------------------------------------------------------
# Totals and builders
# ---------------------------------------------------------------------------
def calculate_totals(positions: list, realized_pl: dict) -> dict:
    """Calculate portfolio totals from cached data."""
    # Separate cash positions from investment positions
    cash_positions = [p for p in positions if p.get("class") == "CASH"]
    invest_positions = [p for p in positions if p.get("class") != "CASH"]

    total_value = sum(p.get("marketValueTHB", p.get("marketValue", 0)) or 0 for p in invest_positions)
    total_invested = sum(p.get("totalInvested", 0) or 0 for p in invest_positions)
    total_pl = sum(p.get("unrealizedPLTHB", 0) or 0 for p in invest_positions)
    total_pl_pct = (total_pl / total_invested * 100) if total_invested > 0 else 0

    realized_total = realized_pl.get("total_realized_pl_thb", 0)
    combined_pl = realized_total + total_pl
    combined_pl_pct = (combined_pl / total_invested * 100) if total_invested > 0 else 0

    # Cash summary
    cash_thb = sum(p.get("marketValueTHB", p.get("marketValue", 0)) or 0 for p in cash_positions if p.get("currency") == "THB")
    cash_usd = sum(p.get("marketValueTHB", p.get("marketValue", 0)) or 0 for p in cash_positions if p.get("currency") == "USD")
    total_cash = cash_thb + cash_usd

    return {
        "total_value_thb": round(total_value, 2),
        "total_invested_thb": round(total_invested, 2),
        "total_unrealized_pl_thb": round(total_pl, 2),
        "total_unrealized_pl_pct": round(total_pl_pct, 4),
        "total_realized_pl_thb": round(realized_total, 2),
        "combined_pl_thb": round(combined_pl, 2),
        "combined_pl_pct": round(combined_pl_pct, 4),
        "position_count": len(invest_positions),
        "cash_positions": len(cash_positions),
        "cash_thb": round(cash_thb, 2),
        "cash_usd": round(cash_usd, 2),
        "total_cash_thb": round(total_cash, 2),
        "total_portfolio_value_thb": round(total_value + total_cash, 2),
    }


def enrich_positions(positions: list) -> list:
    """Add drawdown, sector, and other enriched fields to each position."""
    enriched = []
    for p in positions:
        e = dict(p)
        e["sector"] = SECTOR_MAP.get(p["symbol"], "UNKNOWN")
        e["drawdown"] = calculate_drawdown(p)
        enriched.append(e)
    return enriched


def build_ai_prompt(portfolio: str, totals: dict, positions_enriched: list, risk_metrics: dict,
                    allocation: dict, recommendations: list, rebalancing: dict, health: dict) -> str:
    """Build structured prompt for AI narrative layer."""
    lines = [
        f"Portfolio: {portfolio}",
        f"Total Value: {totals['total_value_thb']:,.2f} THB",
        f"Total Invested: {totals['total_invested_thb']:,.2f} THB",
        f"Unrealized P&L: {totals['total_unrealized_pl_thb']:+,.2f} THB ({totals['total_unrealized_pl_pct']:+.2f}%)",
        f"Realized P&L: {totals['total_realized_pl_thb']:+,.2f} THB",
        f"Combined P&L: {totals['combined_pl_thb']:+,.2f} THB ({totals['combined_pl_pct']:+.2f}%)",
        f"Cash THB: {totals.get('cash_thb', 0):,.2f} THB",
        f"Cash USD: {totals.get('cash_usd', 0):,.2f} THB",
        f"Total Cash: {totals.get('total_cash_thb', 0):,.2f} THB",
        f"Total Portfolio Value (Investments + Cash): {totals.get('total_portfolio_value_thb', 0):,.2f} THB",
        f"Positions: {totals['position_count']}",
        f"Portfolio Health Score: {health['score']}/100 ({health['rating']})",
        "",
        "Asset Allocation:",
    ]

    for sector, data in allocation.get("bySector", {}).items():
        target = TARGET_ALLOCATION.get(sector, 0)
        drift = data['pct'] - target
        lines.append(f"- {sector}: {data['valueThb']:,.2f} THB ({data['pct']:.1f}%) | Target: {target:.1f}% | Drift: {drift:+.1f}%")

    lines.extend([
        "",
        "Risk Metrics:",
        f"- Top 3 Concentration: {risk_metrics['concentration']['top3WeightPct']:.1f}%",
        f"- Top 5 Concentration: {risk_metrics['concentration']['top5WeightPct']:.1f}%",
        f"- Largest Drawdown: {risk_metrics['drawdown']['maxDrawdownFromPeakPct']:.1f}% ({risk_metrics['drawdown']['maxDrawdownSymbol']})",
        f"- Portfolio Volatility: {risk_metrics['volatility']['portfolioVolatilityPct']:.2f}%",
        f"- Sharpe-like Ratio: {risk_metrics['volatility']['sharpeLikeRatio']:.4f}",
        f"- Best Performer: {risk_metrics['performance']['bestPerformerSymbol']} ({risk_metrics['performance']['bestPerformerPLPct']:+.2f}%)",
        f"- Worst Performer: {risk_metrics['performance']['worstPerformerSymbol']} ({risk_metrics['performance']['worstPerformerPLPct']:+.2f}%)",
        "",
    ])

    if recommendations:
        lines.append("Trade Recommendations:")
        for rec in recommendations:
            lines.append(
                f"- {rec['symbol']}: {rec['action']} ({rec['confidence']}) — "
                f"{rec['reason']} | Suggest {rec['suggestedPct']}% = {rec['estimatedUnits']:.2f} units (~{rec['estimatedValueThb']:,.0f} THB)"
            )
        lines.append("")

    if rebalancing.get("rebalanceNeeded"):
        lines.append("Rebalancing Needed:")
        for d in rebalancing.get("driftAnalysis", [])[:5]:
            lines.append(
                f"- {d['sector']}: {d['action']} by {abs(d['driftPct']):.1f}% "
                f"(~{abs(d['driftValueThb']):,.0f} THB)"
            )
        lines.append("")

    lines.append("Holdings Breakdown:")
    for p in sorted(positions_enriched, key=lambda x: x.get("marketValueTHB", 0) or 0, reverse=True):
        sym = p["symbol"]
        val = p.get("marketValueTHB", 0) or 0
        pl = p.get("unrealizedPLTHB", 0) or p.get("unrealizedPL", 0) or 0
        pl_pct = (p.get("unrealizedPLPct", 0) or 0) * 100
        sector = p.get("sector", "UNKNOWN")
        dd_peak = p.get("drawdown", {}).get("drawdownFromPeakPct", 0)
        dd_cost = p.get("drawdown", {}).get("drawdownFromCostPct", 0)
        wt = p.get("weight", 0) or 0
        lines.append(
            f"- {sym} ({sector}): {val:,.2f} THB ({wt*100:.1f}%), "
            f"P&L: {pl:+,.2f} ({pl_pct:+.2f}%), "
            f"Drawdown from peak: {dd_peak:.1f}%, From cost: {dd_cost:+.1f}%"
        )

    return "\n".join(lines)


def build_markdown(portfolio: str, totals: dict, positions_enriched: list, risk_metrics: dict,
                   allocation: dict, alerts: list, recommendations: list, rebalancing: dict, health: dict) -> str:
    """Build enriched markdown report."""
    lines = [
        f"# Portfolio Analysis — {portfolio}",
        f"Generated: {_today()}",
        "",
        "## Summary",
        f"- Total Value: **{totals['total_value_thb']:,.2f} THB**",
        f"- Total Invested: {totals['total_invested_thb']:,.2f} THB",
        f"- Unrealized P&L: {'🟢' if totals['total_unrealized_pl_thb'] >= 0 else '🔴'} {totals['total_unrealized_pl_thb']:+,.2f} THB ({totals['total_unrealized_pl_pct']:+.2f}%)",
        f"- Realized P&L: {'🟢' if totals['total_realized_pl_thb'] >= 0 else '🔴'} {totals['total_realized_pl_thb']:+,.2f} THB",
        f"- Combined P&L: {'🟢' if totals['combined_pl_thb'] >= 0 else '🔴'} {totals['combined_pl_thb']:+,.2f} THB ({totals['combined_pl_pct']:+.2f}%)",
        f"- Cash THB: 💵 {totals.get('cash_thb', 0):,.2f} THB",
        f"- Cash USD: 💵 {totals.get('cash_usd', 0):,.2f} THB",
        f"- Total Cash: 💵 {totals.get('total_cash_thb', 0):,.2f} THB",
        f"- Total Portfolio (Investments + Cash): **{totals.get('total_portfolio_value_thb', 0):,.2f} THB**",
        f"- Positions: {totals['position_count']}",
        "",
        "## Portfolio Health",
        f"**Score: {health['score']}/100** — {health['rating']}",
    ]

    if health['reasons']:
        lines.append("")
        for r in health['reasons']:
            emoji = "✅" if "positive" in r.lower() or "track" in r.lower() else "⚠️"
            lines.append(f"- {emoji} {r}")

    lines.extend([
        "",
        "## Asset Allocation",
        "",
        "| Sector | Value (THB) | Current % | Target % | Drift |",
        "|--------|-------------|-----------|----------|-------|",
    ])

    for sector, data in allocation.get("bySector", {}).items():
        target = TARGET_ALLOCATION.get(sector, 0)
        drift = data['pct'] - target
        drift_emoji = "🟢" if abs(drift) < 3 else ("🟡" if abs(drift) < 7 else "🔴")
        lines.append(f"| {sector} | {data['valueThb']:,.2f} | {data['pct']:.1f}% | {target:.1f}% | {drift_emoji} {drift:+.1f}% |")

    lines.extend([
        "",
        "## Risk Metrics",
        f"- Top 3 Concentration: **{risk_metrics['concentration']['top3WeightPct']:.1f}%**",
        f"- Top 5 Concentration: **{risk_metrics['concentration']['top5WeightPct']:.1f}%**",
        f"- Largest Drawdown: **{risk_metrics['drawdown']['maxDrawdownFromPeakPct']:.1f}%** ({risk_metrics['drawdown']['maxDrawdownSymbol']})",
        f"- Portfolio Volatility: **{risk_metrics['volatility']['portfolioVolatilityPct']:.2f}%**",
        f"- Sharpe-like Ratio: **{risk_metrics['volatility']['sharpeLikeRatio']:.4f}**",
        f"- Best Performer: {risk_metrics['performance']['bestPerformerSymbol']} ({risk_metrics['performance']['bestPerformerPLPct']:+.2f}%)",
        f"- Worst Performer: {risk_metrics['performance']['worstPerformerSymbol']} ({risk_metrics['performance']['worstPerformerPLPct']:+.2f}%)",
        "",
    ])

    if recommendations:
        lines.extend(["## Trade Recommendations", ""])
        for rec in recommendations:
            action_emoji = {"REVIEW_CUT_LOSS": "🔴", "TRAILING_STOP": "🟡", "TAKE_PARTIAL_PROFIT": "🟢", "REVIEW_NON_CORE": "🔵"}.get(rec['action'], "⚪")
            lines.append(
                f"- {action_emoji} **{rec['symbol']}** — {rec['action']} ({rec['confidence']})\n"
                f"  - {rec['reason']}\n"
                f"  - Suggested: **{rec['suggestedPct']}%** = {rec['estimatedUnits']:.2f} units (~{rec['estimatedValueThb']:,.0f} THB)"
            )
        lines.append("")

    if rebalancing.get("rebalanceNeeded"):
        lines.extend(["## Rebalancing Analysis", ""])
        for d in rebalancing.get("driftAnalysis", [])[:5]:
            action_emoji = "🔴" if d['action'] == "REDUCE" else "🟢"
            lines.append(
                f"- {action_emoji} **{d['sector']}**: {d['action']} by {abs(d['driftPct']):.1f}% "
                f"(~{abs(d['driftValueThb']):,.0f} THB) | Current: {d['currentPct']:.1f}% → Target: {d['targetPct']:.1f}%"
            )
        lines.append(f"\n**Total rebalancing value: {rebalancing['totalRebalanceValueThb']:,.0f} THB**")
        lines.append("")

    lines.extend(["## Positions", ""])
    for p in sorted(positions_enriched, key=lambda x: x.get("marketValueTHB", 0) or 0, reverse=True):
        sym = p["symbol"]
        val = p.get("marketValueTHB", 0) or 0
        pl = p.get("unrealizedPLTHB", 0) or p.get("unrealizedPL", 0) or 0
        pl_pct_raw = p.get("unrealizedPLPct", 0) or 0
        pl_pct = pl_pct_raw * 100
        emoji = "🟢" if pl >= 0 else "🔴"
        sector = p.get("sector", "UNKNOWN")
        dd_peak = p.get("drawdown", {}).get("drawdownFromPeakPct", 0)
        lines.append(f"- **{sym}** ({sector}): {val:,.2f} THB {emoji} {pl:+,.2f} ({pl_pct:+.2f}%) | DD: {dd_peak:.1f}%")

    if alerts:
        lines.extend(["", "## Alerts", ""])
        for a in alerts:
            severity_emoji = {"critical": "🔴", "warning": "🟡", "info": "🔵"}.get(a["severity"], "⚪")
            lines.append(f"- {severity_emoji} [{a['type']}] {a['message']}")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    if len(sys.argv) > 1:
        portfolio = sys.argv[1]
    else:
        active = Path(__file__).parent / ".active_portfolio"
        if not active.exists():
            print(json.dumps({"error": "No active portfolio. Set .active_portfolio file first."}))
            sys.exit(1)
        portfolio = active.read_text().strip()

    base = PORTFOLIO_ROOT

    positions = read_positions(portfolio, base)
    config = read_config(portfolio, base)
    transactions = read_transactions(portfolio, base)

    if not positions:
        print(json.dumps({"error": f"No positions found for portfolio: {portfolio}"}))
        sys.exit(1)

    # Check if only cash positions exist
    invest_positions = [p for p in positions if p.get("class") != "CASH"]
    if not invest_positions:
        print(json.dumps({"error": f"No investment positions found for portfolio: {portfolio} (only cash)"}))
        sys.exit(1)

    realized_pl = fetch_realized_pl(portfolio)
    totals = calculate_totals(positions, realized_pl)
    positions_enriched = enrich_positions(positions)
    allocation = calculate_asset_allocation(positions)
    risk_metrics = calculate_risk_metrics(positions, realized_pl)
    alerts = generate_alerts(positions, config)
    recommendations = generate_trade_recommendations(positions, risk_metrics)
    rebalancing = calculate_rebalancing_analysis(positions, allocation, totals["total_value_thb"])
    health = calculate_portfolio_health_score(risk_metrics, allocation)

    ai_prompt = build_ai_prompt(portfolio, totals, positions_enriched, risk_metrics, allocation, recommendations, rebalancing, health)
    report_md = build_markdown(portfolio, totals, positions_enriched, risk_metrics, allocation, alerts, recommendations, rebalancing, health)

    result = {
        "portfolio": portfolio,
        "timestamp": datetime.now().isoformat(),
        "data": {
            "totals": totals,
            "positions": positions,
            "positions_enriched": positions_enriched,
            "risk_metrics": risk_metrics,
            "asset_allocation": allocation,
            "realized_pl": realized_pl,
            "alerts": alerts,
            "trade_recommendations": recommendations,
            "rebalancing_analysis": rebalancing,
            "portfolio_health": health,
            "transactions_count": len(transactions),
        },
        "ai_prompt": ai_prompt,
        "report_markdown": report_md,
    }

    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
