# Hermes Investment Portfolio Skill

A portable Thai investment portfolio management skill for [Hermes Agent](https://github.com/NousResearch/hermes-agent).

## Features

- **Multi-source NAV fetching** — Kasikorn Asset, SCBAM, UOBAM, Gold Traders Association, Yahoo Finance
- **Portfolio management** — Buy / Sell / Deposit / Withdraw with auto cash tracking
- **Auto NAV fetch on buy** — No need to look up prices manually
- **USD→THB FX conversion** — Automatic conversion for US stocks/funds
- **Portfolio analysis** — Risk metrics, asset allocation, rebalancing suggestions, health score
- **HTML dashboard** — Rendered portfolio dashboard with P&L charts
- **Watchlist** — Track symbols outside your portfolio with price alerts
- **Transaction logging** — Full JSONL transaction history with realized P&L

## Supported Assets

| Type | Examples |
|------|----------|
| Thai Mutual Funds | `K-ATECH`, `K-GDBOND-A(A)`, `K-US500X-A(A)`, etc. |
| SCBAM Funds | `SCBFIXEDA`, `SCBGHC`, etc. |
| UOBAM Funds | `UIFT-N`, etc. (requires `fundPath`) |
| US Stocks/ETFs | `SCHD`, `NVDA`, `O`, `ABR`, etc. |
| Gold | `GOLD` (Gold Traders Association) |

## Install

```bash
# Add this repo as a skill source
hermes skills tap add https://github.com/YOUR_USERNAME/hermes-investment-portfolio

# Install the skill
hermes skills install investment-portfolio
```

Or manually:

```bash
# Clone into Hermes skills directory
git clone https://github.com/YOUR_USERNAME/hermes-investment-portfolio \
  ~/.hermes/skills/hermes-investment-portfolio

# Create symlink so Hermes discovers it
ln -s ~/.hermes/skills/hermes-investment-portfolio/investment-portfolio \
  ~/.hermes/skills/investment-portfolio
```

## Dependencies

```bash
pip install jinja2 pytz
```

## Quick Start

```bash
# Create a portfolio
cd ~/your-workspace
python3 ~/.hermes/skills/investment-portfolio/scripts/create_portfolio_entry.py my-portfolio --active

# Add cash
echo '{"symbol":"CASH_THB","class":"CASH","quantity":100000,"price":1,"currency":"THB","broker":"internal"}' | \
  xargs -I {} python3 ~/.hermes/skills/investment-portfolio/scripts/portfolio_manager_entry.py buy my-portfolio {}

# Buy a Thai fund (auto NAV fetch)
python3 ~/.hermes/skills/investment-portfolio/scripts/portfolio_manager_entry.py buy my-portfolio \
  '{"symbol":"K-ATECH","class":"FUND","quantity":1000,"currency":"THB","broker":"kasikorn"}'

# Full update (fetch prices → update positions → analyze → render dashboard)
python3 ~/.hermes/skills/investment-portfolio/scripts/update_portfolio_entry.py my-portfolio

# Show portfolio summary
python3 ~/.hermes/skills/investment-portfolio/scripts/show_portfolio_entry.py my-portfolio
```

## Design

This skill follows the **portable workspace pattern**:

- **Code** lives in `~/.hermes/skills/investment-portfolio/` (read-only)
- **Data** lives in your workspace (`portfolio/<name>/positions.json`, `transactions.jsonl`, etc.)

This lets you version-control your portfolio data separately from the skill code.

## License

MIT
