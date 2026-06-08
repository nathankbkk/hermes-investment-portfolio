# Testing Notes — investment-portfolio

Session-tested: 2026-06-08
Portfolio: `example` @ `/workspace/investment/`

## Test Scenario

Simulated real-world Thai investor portfolio with multi-asset, multi-currency positions:

| Symbol | Class | Qty | Currency | Broker | Scraper |
|---|---|---|---|---|---|
| CASH_THB | CASH | 500,000 | THB | internal | — |
| CASH_USD | CASH | 5,000 | USD | internal | — |
| K-ATECH | FUND | 10,000 | THB | kasikorn | kasikorn_scraper |
| K-GDBOND-A(A) | FUND | 5,000 | THB | kasikorn | kasikorn_scraper |
| SCHD | STOCK | 50 | USD | interactive_brokers | yahoo_scraper |
| GOLD | GOLD | 4 | THB | gold_traders | gold_scraper |

## Verified Working

- **Auto-NAV fetch on buy** — K-ATECH (12.1232), K-GDBOND-A(A) (9.2199), SCHD ($32.30), GOLD (67,100 THB) all fetched correctly without explicit `price`
- **Cash auto-deduct on buy** — CASH_THB reduced from 500,000 → 64,268.50 after purchases
- **USD→THB conversion for STOCK/FUND** — SCHD correctly converted: 50 × $32.30 × 32.82 = 53,004.30 THB
- **Full pipeline** (`update_portfolio_entry.py`) — 5 steps completed: fetch → update → enrich → dashboard → project.md
- **Parallel scraper routing** — 4 scrapers (kasikorn, yahoo, gold, internal) routed correctly; CASH symbols skipped with expected errors
- **Partial sell + realized P&L** — sold 2,000 K-ATECH @ 13.00 (cost 12.1232) → realized PL +1,753.60 THB, recorded in transaction JSONL
- **Cash auto-credit on sell** — sell proceeds credited back to CASH_THB automatically
- **Watchlist CRUD + price update** — added K-CHINA-A(D) and NVDA, fetched prices successfully
- **Analysis output** — allocation, risk metrics (concentration, drawdown, volatility), rebalancing analysis, health score all generated

## Known Bugs (as of v1.2.0)

### 1. CASH_FX not converted to THB during update pipeline
**Symptom:** `CASH_USD` has `marketValueTHB: 3385.0` (same as USD amount) instead of ~111,096 THB.
**Impact:** `total_value_thb`, portfolio weights, and any metric that sums `marketValueTHB` is skewed.
**Workaround:** Manually convert CASH_FX when interpreting totals, or avoid multi-currency cash tracking until fixed.
**Root cause:** `update_portfolio_entry.py` / `portfolio_manager.update_prices` only converts non-CASH positions with `currency == "USD"`; CASH class is skipped.

### 2. Empty config.json does not robustly fallback
**Symptom:** If `config.json` is `{}` (empty object), some enrichment paths may silently miss `alert_preferences`.
**Impact:** Default alert thresholds may not apply consistently across all entry points.
**Workaround:** Always ensure `config.json` contains at least:
```json
{
  "alert_preferences": {
    "nav_change_threshold_percent": 5.0,
    "trailing_stop_pct": 15.0,
    "daily_summary": true,
    "summary_time": "08:00"
  }
}
```

## USDTHB Rate Snapshot

- Date: 2026-06-08
- Rate fetched: **32.82**
- Source: Yahoo Finance (`USDTHB=X`)

## Quick Verification Commands

```bash
# Re-run the full pipeline on example portfolio
cd /workspace/investment
python3 ~/.hermes/skills/investment-portfolio/scripts/update_portfolio_entry.py example

# Check positions after update
python3 ~/.hermes/skills/investment-portfolio/scripts/show_portfolio_entry.py example

# Deep analysis
python3 ~/.hermes/skills/investment-portfolio/scripts/analyze_portfolio_entry.py example
```
