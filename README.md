# Hermes Investment Portfolio Skill

A portable Thai investment portfolio management skill for [Hermes Agent](https://github.com/NousResearch/hermes-agent).

Track Thai mutual funds, US stocks/ETFs, gold, and cash in one place — with automatic NAV fetching, FX conversion, portfolio analysis, and an HTML dashboard.

## Features

- **Multi-source NAV fetching** — Kasikorn Asset, SCBAM, UOBAM, Gold Traders Association, Yahoo Finance
- **Portfolio management** — Buy / Sell / Deposit / Withdraw with automatic cash tracking
- **Auto NAV fetch on buy** — No need to look up prices manually for Thai funds
- **USD→THB FX conversion** — Automatic conversion for US stocks/funds at market rates
- **Portfolio analysis** — Risk metrics, asset allocation, rebalancing suggestions, health score
- **HTML dashboard** — Rendered portfolio dashboard with P&L visualization
- **Watchlist** — Track symbols outside your portfolio with price alerts
- **Transaction logging** — Full JSONL transaction history with realized P&L tracking
- **Portable workspace** — Skill code and portfolio data are completely separated

## Supported Assets

| Type | Source | Examples |
|------|--------|----------|
| Thai Mutual Funds | Kasikorn Asset | `K-ATECH`, `K-GDBOND-A(A)`, `K-US500X-A(A)`, etc. |
| Thai Mutual Funds | SCBAM | `SCBFIXEDA`, `SCBGHC`, etc. |
| Thai Mutual Funds | UOBAM | `UIFT-N`, etc. (requires `fundPath`) |
| US Stocks/ETFs | Yahoo Finance | `SCHD`, `NVDA`, `O`, `ABR`, etc. |
| Gold | Gold Traders Association | `GOLD` |
| Cash | Internal | `CASH_THB`, `CASH_USD` |

## Install

### Via Hermes CLI (Recommended)

```bash
# Add this repo as a skill source
hermes skills tap add https://github.com/nathankbkk/hermes-investment-portfolio

# Install the skill
hermes skills install investment-portfolio
```

### Manual

```bash
# Clone into Hermes skills directory
git clone https://github.com/nathankbkk/hermes-investment-portfolio \
  ~/.hermes/skills/hermes-investment-portfolio

# Create symlink so Hermes discovers it
ln -s ~/.hermes/skills/hermes-investment-portfolio/investment-portfolio \
  ~/.hermes/skills/investment-portfolio
```

### Dependencies

```bash
pip install jinja2 pytz
```

## Quick Start

### 1. Create a portfolio

```bash
cd ~/your-workspace

# Create portfolio and set as active
python3 ~/.hermes/skills/investment-portfolio/scripts/create_portfolio_entry.py my-portfolio --active
```

This creates:
```
~/your-workspace/
├── .active_portfolio          # Points to "my-portfolio"
└── portfolio/
    └── my-portfolio/
        ├── positions.json       # Current holdings
        ├── transactions.jsonl   # Transaction history
        ├── config.json          # Alert preferences
        ├── watchlist.json       # Tracked symbols
        └── portfolio-dashboard.html  # Generated dashboard
```

### 2. Add cash

```bash
# Deposit THB
python3 ~/.hermes/skills/investment-portfolio/scripts/portfolio_manager_entry.py buy my-portfolio \
  '{"symbol":"CASH_THB","class":"CASH","quantity":100000,"price":1,"currency":"THB","broker":"internal"}'

# Deposit USD
python3 ~/.hermes/skills/investment-portfolio/scripts/portfolio_manager_entry.py buy my-portfolio \
  '{"symbol":"CASH_USD","class":"CASH","quantity":5000,"price":1,"currency":"USD","broker":"internal"}'
```

### 3. Buy assets (auto NAV fetch)

```bash
# Thai fund — price fetched automatically from Kasikorn Asset
python3 ~/.hermes/skills/investment-portfolio/scripts/portfolio_manager_entry.py buy my-portfolio \
  '{"symbol":"K-ATECH","class":"FUND","quantity":1000,"currency":"THB","broker":"kasikorn"}'

# US ETF — price fetched from Yahoo Finance
python3 ~/.hermes/skills/investment-portfolio/scripts/portfolio_manager_entry.py buy my-portfolio \
  '{"symbol":"SCHD","class":"STOCK","quantity":50,"currency":"USD","broker":"interactive_brokers"}'

# Gold
python3 ~/.hermes/skills/investment-portfolio/scripts/portfolio_manager_entry.py buy my-portfolio \
  '{"symbol":"GOLD","class":"COMMODITY","quantity":4,"currency":"THB","broker":"gold_shop"}'
```

### 4. Full update pipeline

```bash
# Fetch prices → update positions → analyze → render dashboard
python3 ~/.hermes/skills/investment-portfolio/scripts/update_portfolio_entry.py my-portfolio
```

### 5. View results

```bash
# Portfolio summary
python3 ~/.hermes/skills/investment-portfolio/scripts/show_portfolio_entry.py my-portfolio

# Deep analysis
python3 ~/.hermes/skills/investment-portfolio/scripts/analyze_portfolio_entry.py my-portfolio

# View dashboard
open portfolio/my-portfolio/portfolio-dashboard.html
```

## Available Scripts

| Script | Purpose |
|--------|---------|
| `create_portfolio_entry.py` | Create a new portfolio |
| `portfolio_manager_entry.py` | Buy / sell / deposit / withdraw |
| `update_portfolio_entry.py` | Full pipeline: fetch prices → update → analyze → dashboard |
| `show_portfolio_entry.py` | Display portfolio summary |
| `analyze_portfolio_entry.py` | Risk metrics, allocation, health score |
| `watchlist_entry.py` | Manage watchlist and price alerts |
| `kasikorn_entry.py` | Fetch NAV from Kasikorn Asset |
| `scbam_entry.py` | Fetch NAV from SCBAM |
| `uobam_entry.py` | Fetch NAV from UOBAM |
| `gold_entry.py` | Fetch gold price |
| `yahoo_entry.py` | Fetch US stock/ETF prices |
| `render_dashboard_entry.py` | Generate HTML dashboard |
| `enrichment_entry.py` | Manual portfolio data enrichment |

## Design: Portable Workspace Pattern

This skill separates **code** from **data** completely:

- **Code** lives in `~/.hermes/skills/investment-portfolio/` (read-only, managed by Hermes)
- **Data** lives in your workspace (`portfolio/<name>/positions.json`, `transactions.jsonl`, etc.)

Benefits:
- Update the skill without touching your portfolio data
- Version-control your portfolio data separately
- Multiple workspaces can share the same skill installation
- Easy backup of just your data

## Architecture

```
investment-portfolio/
├── SKILL.md                          # Skill manifest
├── scripts/
│   ├── portfolio_manager/            # Core portfolio logic
│   │   ├── portfolio.py              # Position CRUD, price updates
│   │   ├── calculations.py           # Weights, P&L, metrics
│   │   ├── atomic_store.py           # Safe file I/O
│   │   ├── schema.py                 # Data validation
│   │   └── watchlist.py              # Watchlist management
│   ├── kasikorn_scraper/             # Kasikorn Asset NAV scraper
│   ├── scbam_scraper/                # SCBAM NAV scraper
│   ├── uobam_scraper/                # UOBAM NAV scraper
│   ├── yahoo_scraper/                # Yahoo Finance scraper
│   ├── gold_scraper/                 # Gold Traders Association scraper
│   ├── scraper_manager/              # Unified scraper interface
│   ├── update_portfolio_entry.py     # Main update pipeline
│   ├── show_portfolio_entry.py       # Portfolio display
│   ├── analyze_portfolio_entry.py    # Risk & allocation analysis
│   └── templates/                    # Jinja2 templates for dashboard
└── references/
    ├── portable-workspace-pattern.md
    └── testing-notes.md
```

## Updating

```bash
# Via Hermes CLI
hermes skills update investment-portfolio

# Or manually
cd ~/.hermes/skills/hermes-investment-portfolio
git pull
```

## License

MIT
