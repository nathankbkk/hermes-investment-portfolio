---
name: investment-portfolio
description: >
  Portable Thai investment portfolio management skill. Covers Kasikorn Asset,
  SCBAM, UOBAM, gold (Gold Traders Association), and Yahoo Finance scrapers.
  Scripts live in the skill directory; portfolio data lives in the user's
  workspace (resolved dynamically via HERMES_WORKSPACE, cwd, or auto-discovery).
  Supports price fetching, portfolio updates, alerts, dashboard rendering,
  transaction recording, and watchlists.
category: finance
tags: [nav, portfolio, thailand, mutual-funds, scraper, scraper-manager, thai-investment]
version: 1.2.2
output_language: thai
dependencies:
  python_packages: [jinja2, pytz]
trigger_conditions:
  - Any message referencing Thai fund prices, K-* funds, SCB funds, UOBAM, GOLD, or portfolio updates
  - Any request to check Thai mutual fund NAV, update portfolio, view portfolio, or check holdings
  - Keywords: พอร์ต, กองทุน, NAV, ราคา, ซื้อ, ขาย, ลงทุน, gold, K-, SCB, UOBAM
---

# `investment-portfolio` Skill

Skill สำหรับจัดการพอร์ตลงทุนไทยแบบ portable — แยกโค้ด (skill) ออกจากข้อมูล (workspace)

## Design Principle

```
~/.hermes/skills/investment-portfolio/     ← SKILL_DIR (read-only code)
├── SKILL.md
└── scripts/                               ← all scripts live here

<user workspace>/                          ← WORKSPACE_ROOT (user data)
├── portfolio/
│   └── <name>/
│       ├── positions.json
│       ├── transactions.jsonl
│       ├── config.json
│       └── watchlist.json
├── .active_portfolio                      ← active portfolio name
└── .project.md                            ← auto-generated state summary
```

## Workspace Resolution (Dynamic)

Workspace root ถูก resolve อัตโนมัติโดย `_workspace.py` ตามลำดับนี้:

1. `HERMES_WORKSPACE` env var (override ที่ชัดเจน)
2. `cwd` ถ้ามี `portfolio/` หรือ `.active_portfolio`
3. เดินขึ้น parent directories จาก `cwd` เพื่อหา workspace
4. Scan `/workspace/` หา directories ที่ดูเหมือน portfolio workspace
5. Real home directory fallback (`~/investment-portfolio/`)

> เนื่องจากระบบ auto-discovery สามารถหา workspace ได้จากทุกที่ (แม้รันจาก `/tmp` หรือ skill directory) จึง **ไม่จำเป็นต้องติด `HERMES_WORKSPACE=...` นำหน้าคำสั่งอีกต่อไป** เมื่อรันจากภายใน workspace หรือเมื่อมี workspace เดียวใน `/workspace/`

> ถ้ามีหลาย workspaces ใน `/workspace/` ระบบจะเลือก workspace ที่ active ล่าสุด (ดูจาก mtime ของ `.project.md` หรือ `.active_portfolio`)

## Bootstrap: New Workspace

**ห้าม copy scripts ไปใน workspace** — scripts อยู่ใน skill directory

> ⚠️ **PITFALL — `.active_portfolio` ไม่จำเป็นต้องมีก่อน auto-discovery ถึงจะมองเห็น**
> 
> ระบบ auto-discovery มองเห็น workspace ได้จาก **3 signals ใดก็ได้**: `.active_portfolio`, `.project.md`, หรือ `portfolio/<name>/` ที่มี valid sub-files (positions.json ฯลฯ) ถ้ามี `portfolio/` subdirectory กับข้อมูลพอร์ตอยู่ข้างใน → workspace ถูก discover ได้ทันที **โดยไม่ต้องมี `.active_portfolio`**
> 
> กรณีมีหลาย portfolios ใน workspace เดียว (เช่น `portfolio/chirar-portfolio/` และ `portfolio/example/`) และไม่มี `.active_portfolio` → scripts จะใช้ portfolio แรกที่เจอ (ลำดับ depends on filesystem)
> 
> **วิธีที่ถูกต้อง — สร้าง portfolio ใหม่ใน workspace ที่ต้องการ:**
> ```bash
mkdir -p /workspace/investment/portfolio/example
# ไม่จำเป็นต้องสร้าง .active_portfolio ก่อน — มี portfolio/ subdir ก็พอ
# แต่ถ้ามีหลาย portfolio ให้ระบุ explicitly:
echo "example" > /workspace/investment/.active_portfolio
touch /workspace/investment/portfolio/example/{positions.json,transactions.jsonl,config.json,watchlist.json}
> ```
> ใช้ `--active` flag กับ `create_portfolio_entry.py` เพื่อสร้าง `.active_portfolio` ให้อัตโนมัติ
> 
> ⚠️ **PITFALL — ถ้าสร้าง directory เปล่าขึ้นมาเอง (ไม่มี `portfolio/` subdir) แล้วรัน script โดยไม่มี `.active_portfolio` ระบบจะ fallback ไปสร้างที่ `~/investment-portfolio/`**

```bash
cd <workspace_root>
python3 ~/.hermes/skills/investment-portfolio/scripts/create_portfolio_entry.py <name> --active
```

หลัง bootstrap, รัน `update_project_md_entry.py` เพื่อสร้าง `.project.md`:
```bash
python3 ~/.hermes/skills/investment-portfolio/scripts/update_project_md_entry.py
```

## Helper Module

ทุก entry script import `_workspace` เพื่อ resolve path:

```python
import sys
from pathlib import Path
SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from _workspace import get_workspace_root, bootstrap_workspace, get_scripts_dir

WORKSPACE = get_workspace_root()
bootstrap_workspace(WORKSPACE)
PORTFOLIO_DIR = WORKSPACE / "portfolio"
SCRIPTS_DIR = get_scripts_dir()
```

> ดูรายละเอียด pattern นี้ใน `references/portable-workspace-pattern.md`
> ดูบันทึกการทดสอบ และ bugs ที่พบใน `references/testing-notes.md`
> ดูข้อจำกัด Thai fund NAV scraper + test date anti-pattern ใน `references/thai-fund-nav-limitations.md`
> ดูวิธีการแพคเก็ต/แจกจ่าย skill ใน `references/distribution.md`
> ดูวิธีติดตั้ง skill กรณี GitHub rate limit ใน `references/installation-workaround.md`
> ดูการวิเคราะห์ K-CHINA-A(D) + ตลาดจีนใน `references/k-china-analysis.md`
> ดูการวิเคราะห์กลุ่ม WP Funds ใน `references/wp-fund-analysis.md`

## Capabilities

### 1. Fetch all NAVs (parallel)
```bash
python3 <scripts_dir>/parallel_price_fetch.py [portfolio]
```

### 2. Full price-update pipeline
```bash
python3 <scripts_dir>/update_portfolio_entry.py [portfolio]
```
Steps:
1. `parallel_price_fetch`
1.5. `price_history_store` — snapshot current prices as daily records into `price_history.json`
2. `portfolio_manager_entry.py update`
3. `enrichment_entry.py`
4. `render_dashboard_entry.py`
5. `update_project_md_entry.py`

### 3. Price history — snapshot, show, aggregate
```bash
# Capture today's prices as a daily record (auto-run in pipeline, can also run manually)
python3 <scripts_dir>/price_history_entry.py snapshot [portfolio]

# Show summary or per-symbol history
python3 <scripts_dir>/price_history_entry.py show [portfolio] [symbol] --period daily --limit 30
python3 <scripts_dir>/price_history_entry.py show [portfolio] K-ATECH --period monthly --limit 12

# Run weekly/monthly/yearly aggregation
python3 <scripts_dir>/price_history_entry.py aggregate [portfolio] --levels all

# Detect gaps in daily data (stale data alerts)
python3 <scripts_dir>/price_history_entry.py gaps [portfolio] SCHD --max-gap 5
```

Schema: `portfolio/<name>/price_history.json`
```json
{
  "symbols": {
    "K-ATECH": {
      "daily": [{"date": "2026-06-10", "price": 11.2086, "priceTHB": 11.2086, "usdThbRate": 32.83, "source": "kasikorn_scraper.scraper", ...}],
      "weekly": [{"weekEnding": "2026-06-13", "open": 11.20, "high": 11.56, "low": 11.20, "close": 11.56, "closeTHB": 11.56, "volume": 5, ...}],
      "monthly": [...],
      "yearly": [...]
    }
  },
  "metadata": {"version": "1.0", "lastUpdated": "...", "lastAggregate": {"daily": null, "weekly": "2026-06-15", "monthly": "2026-06-15", "yearly": "2026-06-15"}}
}
```

> ⚠️ **PITFALL — `price_history_entry.py show` ส่งคืนแค่ metadata summary ไม่ใช่ records จริง** — มันแสดงจำนวน records, symbols list, และ last aggregate date แต่ **ไม่แสดงราคาจริง** ถ้าต้องการดู weekly/daily price changes ต้อง parse `price_history.json` โดยตรง วิธีใช้งานผ่าน `execute_code`:
> ```python
> import json, datetime
> from pathlib import Path
> from collections import defaultdict
>
> ph = json.loads(Path("portfolio/chirar-portfolio/price_history.json").read_text())
> today = datetime.date(2026, 6, 17)
> week_start = (today - datetime.timedelta(days=7)).isoformat()
>
> results = []
> for sym, sym_data in ph["symbols"].items():
>     daily = [r for r in sym_data.get("daily", []) if r.get("date", "") >= week_start]
>     if len(daily) < 2:
>         continue
>     daily.sort(key=lambda x: x["date"])
>     first, last = daily[0], daily[-1]
>     chg_pct = (last["price"] - first["price"]) / first["price"] * 100
>     results.append({"symbol": sym, "first_date": first["date"], "first_price": first["price"],
>                     "last_date": last["date"], "last_price": last["price"], "change_pct": round(chg_pct, 2)})
> results.sort(key=lambda x: x["change_pct"], reverse=True)
> for r in results:
>     print(f"{r['symbol']:<20} {r['first_date']} → {r['last_date']}  {r['change_pct']:>+8.2f}%")
> ```

**Phase 2 — Historical OHLC backfill (manual):**
```bash
# Backfill 3mo of US stock history from Yahoo Finance
python3 <scripts_dir>/historical_fetcher_entry.py [portfolio] --range 3mo

# Include USDTHB historical rates
python3 <scripts_dir>/historical_fetcher_entry.py [portfolio] --range 1y --include-usdthb

# Dry run
python3 <scripts_dir>/historical_fetcher_entry.py [portfolio] --dry-run
```
After backfill, run aggregation:
```bash
python3 <scripts_dir>/price_history_entry.py aggregate [portfolio] --levels all
```

### 4. Show cached portfolio summary
```bash
python3 <scripts_dir>/show_portfolio_entry.py [portfolio]
```

### 5. Deep portfolio analysis
```bash
python3 <scripts_dir>/analyze_portfolio_entry.py [portfolio]
```

### 6. Generate alerts
```bash
python3 <scripts_dir>/enrichment_entry.py <portfolio> <trigger>
# trigger = price_update | manual
```

### 7. Render HTML dashboard
```bash
python3 <scripts_dir>/render_dashboard_entry.py <portfolio>
```

### 8. Buy / Sell

**BUY — Auto NAV Fetch (v1.2+)**

ถ้าไม่ระบุ `price` หรือ `price = 0` ระบบจะ **fetch NAV ปัจจุบันจาก scraper โดยอัตโนมัติ** ก่อนบันทึก order:

```bash
# ไม่ต้องใส่ price — scraper ดึงให้เอง
python3 <scripts_dir>/portfolio_manager_entry.py buy example '
  {"symbol":"K-ATECH","class":"FUND","quantity":100,"currency":"THB",
   "broker":"kasikorn","dataSource":"kasikorn_scraper.scraper"}'
```

- `CASH_*` symbols ข้าม fetch (ไม่มี scraper)
- ถ้าใส่ `price` เอง → ใช้ price นั้น (backward compatible)
- ถ้า fetch ล้มเหลว + ไม่มี price → return error

**SELL — ต้องระบุ fields ครบทุกตัว** — ระบบไม่ได้ดึง default จาก existing position

> ⚠️ **PITFALL — SELL ยังต้องใส่ทุก field ถ้าระบุ price** — `price`, `currency`, `broker` ต้องระบุคู่กับ `quantity` เสมอ ถ้าไม่ระบุ price ระบบจะ error

```bash
python3 <scripts_dir>/portfolio_manager_entry.py buy <portfolio> '<json_order>'
python3 <scripts_dir>/portfolio_manager_entry.py sell <portfolio> '<json_order>'
```

Buy order (price จะถูก fetch อัตโนมัติถ้าไม่ใส่):
```json
{
  "symbol": "K-ATECH",
  "class": "FUND",
  "quantity": 100,
  "currency": "THB",
  "broker": "kasikorn",
  "dataSource": "kasikorn_scraper.scraper"
}
```

Sell order (ทุก field ต้องระบุ):
```json
{
  "symbol": "K-ATECH",
  "class": "FUND",
  "quantity": 50,
  "price": 12.1232,
  "currency": "THB",
  "broker": "kasikorn",
  "dataSource": "kasikorn_scraper.scraper"
}
```

### 9. Watchlist management
```bash
python3 <scripts_dir>/watchlist_entry.py <portfolio> show
python3 <scripts_dir>/watchlist_entry.py <portfolio> update
python3 <scripts_dir>/watchlist_entry.py <portfolio> alerts
```

### 10. Create new portfolio
```bash
python3 <scripts_dir>/create_portfolio_entry.py <name> [--active]
```

### 11. Register / inspect scrapers
```bash
python3 <scripts_dir>/scraper_manager/scraper_manager.py list
python3 <scripts_dir>/scraper_manager/scraper_manager.py fetch K-ATECH
```

### 13. Analytics — performance metrics, MA, Bollinger Bands
```bash
# Full analytics report for portfolio
python3 <scripts_dir>/analytics_entry.py full [portfolio] --period 3mo

# Moving averages + BB for a symbol
python3 <scripts_dir>/analytics_entry.py ma [portfolio] SCHD --periods 7,20,30

# Per-symbol performance metrics
python3 <scripts_dir>/analytics_entry.py perf [portfolio] SCHD --period 3mo --thb

# Portfolio-level weighted performance
python3 <scripts_dir>/analytics_entry.py port-perf [portfolio] --period 1mo

# Stale data gap detection
python3 <scripts_dir>/analytics_entry.py stale [portfolio] --max-gap 5
```

**Metrics computed:** Total return, annualized return, volatility (annualized), max drawdown, win rate, Sharpe ratio (approx), MACD, Bollinger Bands, SMA/EMA (7/12/20/26/30-day)

### 14. Single-symbol ad-hoc fetch
python3 <scripts_dir>/kasikorn_entry.py [symbol]
python3 <scripts_dir>/uobam_entry.py [fund_path symbol ...]
python3 <scripts_dir>/scbam_entry.py [fund_code]
python3 <scripts_dir>/gold_entry.py
python3 <scripts_dir>/yahoo_entry.py [ticker]
```

## Scraper Registry

| Scraper | Module | Ticker Pattern | Entry Point | Currency |
|---|---|---|---|---|
| `kasikorn` | `kasikorn_scraper.scraper` | `^K-` | `get_nav(symbol)` | THB |
| `uobam` | `uobam_scraper.scraper` | broker=UOBAM + `fundPath` | `get_nav(fund_path)` | THB |
| `gold` | `gold_scraper.scraper` | `^GOLD$` | `get_gold_prices()` | THB |
| `yahoo` | `yahoo_scraper.scraper` | `^[A-Z]{1,5}$` | `get_price(symbol)` | USD |
| `scbam` | `scbam_scraper.scraper` | `^SCB` | `get_nav(fund_code)` | THB |

Routing priority:
1. `data_source` override
2. Exact ticker dict match
3. `ticker_pattern` regex
4. `broker_pattern` + `fund_path`

**Gotchas:**
- UOBAM ต้องมี `fundPath` ใน position
- Yahoo Finance เป็น fallback สำหรับ ticker 1–5 ตัวพิมพ์ใหญ่
- ราคา USD จะถูกแปลงเป็น THB ด้วย `USDTHB=X` จาก Yahoo

## Output Convention

- ภาษาที่ใช้กับผู้ใช้: ภาษาไทย
- ตัวเลขทศนิยม: `.` (เช่น `12.34`)
- สกุลเงิน: THB (บาท), USD (ดอลลาร์)
- วันที่: `YYYY-MM-DD`

## Error Handling

| Situation | Handling |
|---|---|
| No active portfolio | `ValueError` + ชี้ให้สร้าง portfolio |
| Workspace ว่าง | `bootstrap_workspace()` auto-create `default` |
| `scripts/` หาย | แจ้ง reinstall skill |
| Scraper error | บันทึกใน `errors` list, pipeline ทำงานต่อ |
| USDTHB fetch ล้มเหลว | rate = `None`, แสดงราคา USD อย่างเดียว |
| UOBAM ไม่มี `fundPath` | error ชัดเจน |
| หลาย workspaces ใน `/workspace/` | เลือก workspace ที่ active ล่าสุด |
| `HOME` ชี้ไม่ใช่ home dir จริง | `_workspace.py` ใช้ `pwd.getpwuid()` หา home จริง |
| `config.json` ว่างเปล่า `{}` | enrichment / analyze ต้องการ `alert_preferences` — ถ้าขาดจะใช้ค่า hardcoded default แต่บาง flow อาจ silent fail |
| CASH สกุลต่างชาติ (เช่น `CASH_USD`) | **update pipeline ไม่แปลงเป็น THB** — `marketValueTHB` ยังคงเป็นค่า USD ทำให้ `total_value_thb` และ `weight` ผิดเพี้ยน |
| jinja2/pytz not installed | `render_dashboard_entry.py` fails with `ModuleNotFoundError: No module named 'jinja2'`. Run `pip install jinja2 pytz` and retry. |
| Thai Fund NAV Limitation | Kasikorn/UOBAM/SCBAM scrapers **ดึงได้แค่ NAV ปัจจุบัน** — ไม่มี historical endpoint. `snapshot` จะได้ค่าเดิมซ้ำ → ระบบ deduplicate อัตโนมัติ. เหมาะกับ monthly snapshot แทน daily. ดู Phase 2 สำหรับ US stocks ที่มี historical OHLC จริง |
| Cross-Profile Write Guard | Skill อยู่ profile `investment` แต่ session อาจรัน profile อื่น — ทุก `write_file`/`patch` ต้องใส่ `cross_profile=True` มิฉะนั้นถูก soft-guard บล็อกเงียบ |
| unittest Test Classes | ทุก test class ต้อง `inherit จาก unittest.TestCase` — ถ้าไม่มี base class นี้ `unittest.TestLoader` จะ skip โดยไม่บอก error ทำให้ `Ran 0 tests` |
| Dashboard P&L % wrong (`+144%`) | `compute_summary()` คูณ `* 100` แต่ `fmt_pct` filter ก็คูณ `* 100` ซ้ำ → ค่าผิด 10,000 เท่า ดู Bug #1 ใน `references/testing-notes.md` |
| Dashboard shows stale/wrong values after code fix | Dashboard HTML ถูก render ไว้ก่อนที่ code fix จะถูก apply → ค่าที่แสดงยังเป็นของเก่า **แม้ script code จะถูกต้องแล้ว** → วิธีแก้: re-run `render_dashboard_entry.py` เสมอเมื่อ diagnose dashboard bug |
| Weight drift ผิด | เกิดจาก CASH_FX ไม่ถูก convert — ทำให้ GOLD หรือ position อื่น ๆ ดูเกินจริง |

## Agent Helper: Run Entry Script

```python
import subprocess, json, sys, os
from pathlib import Path

def run_entry(script_name: str, *args) -> dict:
    # Scripts are in the skill directory (relative to this file)
    scripts_dir = Path(__file__).resolve().parent / "scripts"
    if not scripts_dir.exists():
        # Fallback: known absolute path for this deployment
        scripts_dir = Path("/home/hermeswebui/.hermes/skills/investment-portfolio/scripts")

    # Resolve workspace dynamically via _workspace.py
    cmd = [sys.executable, str(scripts_dir / "_workspace_probe.py")]
    r = subprocess.run(cmd, capture_output=True, text=True)
    workspace = r.stdout.strip() if r.returncode == 0 else str(Path.cwd())

    cmd = [sys.executable, str(scripts_dir / script_name)] + list(args)
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=workspace)
    if r.returncode != 0:
        raise RuntimeError(f"{script_name} failed (exit {r.returncode}): {r.stderr[:300]}")
    try:
        return json.loads(r.stdout)
    except json.JSONDecodeError:
        raise RuntimeError(f"{script_name} returned non-JSON: {r.stdout[:200]}")
```

## Dependencies

ติดตั้งก่อนใช้ (ถ้ายังไม่มี):
```bash
pip install jinja2 pytz
```
