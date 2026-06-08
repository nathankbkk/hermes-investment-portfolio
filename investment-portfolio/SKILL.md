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
version: 1.2.1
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

> ⚠️ **PITFALL — Workspace ต้องมี `.active_portfolio` ก่อน auto-discovery ถึงจะมองเห็น**
> 
> ถ้าสร้าง directory เปล่าแล้วรัน `create_portfolio_entry.py` โดยไม่มี `.active_portfolio` ระบบจะมองว่างเปล่า → fallback ไปสร้างที่ `~/investment-portfolio/` แทน workspace ที่ตั้งใจ
> 
> **วิธีที่ถูกต้อง — สร้างเองใน workspace ที่ต้องการ:**
> ```bash
> mkdir -p /workspace/investment/portfolio/nathan
> echo "nathan" > /workspace/investment/.active_portfolio
> touch /workspace/investment/portfolio/nathan/{positions.json,transactions.jsonl,config.json,watchlist.json}
> ```
> หรือใช้ `--active` flag ซึ่งจะสร้าง `.active_portfolio` ให้อัตโนมัติ แต่ **เฉพาะเมื่อ auto-discovery มองเห็น workspace ก่อนแล้ว** (มี `.active_portfolio`, `.project.md`, หรือ `portfolio/` ที่มี subdirs)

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
> ดูวิธีการแพคเก็บ/แจกจ่าย skill ใน `references/distribution.md`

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
2. `portfolio_manager_entry.py update`
3. `enrichment_entry.py`
4. `render_dashboard_entry.py`
5. `update_project_md_entry.py`

### 3. Show cached portfolio summary
```bash
python3 <scripts_dir>/show_portfolio_entry.py [portfolio]
```

### 4. Deep portfolio analysis
```bash
python3 <scripts_dir>/analyze_portfolio_entry.py [portfolio]
```

### 5. Generate alerts
```bash
python3 <scripts_dir>/enrichment_entry.py <portfolio> <trigger>
# trigger = price_update | manual
```

### 6. Render HTML dashboard
```bash
python3 <scripts_dir>/render_dashboard_entry.py <portfolio>
```

### 7. Buy / Sell

**BUY — Auto NAV Fetch (v1.2+)**

ถ้าไม่ระบุ `price` หรือ `price = 0` ระบบจะ **fetch NAV ปัจจุบันจาก scraper โดยอัตโนมัติ** ก่อนบันทึก order:

```bash
# ไม่ต้องใส่ price — scraper ดึงให้เอง
python3 <scripts_dir>/portfolio_manager_entry.py buy nathan '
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

### 8. Watchlist management
```bash
python3 <scripts_dir>/watchlist_entry.py <portfolio> show
python3 <scripts_dir>/watchlist_entry.py <portfolio> update
python3 <scripts_dir>/watchlist_entry.py <portfolio> alerts
```

### 9. Create new portfolio
```bash
python3 <scripts_dir>/create_portfolio_entry.py <name> [--active]
```

### 10. Register / inspect scrapers
```bash
python3 <scripts_dir>/scraper_manager/scraper_manager.py list
python3 <scripts_dir>/scraper_manager/scraper_manager.py fetch K-ATECH
```

### 11. Single-symbol ad-hoc fetch
```bash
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
