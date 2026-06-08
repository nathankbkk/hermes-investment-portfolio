# Exporting & Distributing `investment-portfolio`

## Python Dependencies

The skill requires these packages (not in stdlib):

```bash
pip install jinja2 pytz
```

- `jinja2` — HTML dashboard rendering (`render_dashboard_entry.py`)
- `pytz` — Asia/Bangkok timezone for transaction timestamps

## What to Export (and What to Leave Behind)

**Include in the package:**
- `SKILL.md`
- `scripts/` — all entry points and internal modules
- `references/` — documentation
- `templates/` — dashboard templates

**Do NOT include:**
- `investment-portfolios/` (plural) — this is the **data workspace** with live portfolio files (`.active_portfolio`, `positions.json`, `transactions.jsonl`). It is separate from the skill code.

> The skill uses the portable workspace pattern: code lives in `~/.hermes/skills/investment-portfolio/`; data lives in a user workspace resolved dynamically via `_workspace.py`.

## Distribution Options

### Option 1: Tarball (Simplest — No Registry Needed)

**Create:**
```bash
cd ~/.hermes/skills/
tar czf investment-portfolio-skill.tar.gz investment-portfolio/
```

**Install:**
```bash
mkdir -p ~/.hermes/skills
tar xzf investment-portfolio-skill.tar.gz -C ~/.hermes/skills/
pip install jinja2 pytz
```

### Option 2: `hermes skills publish` (Hermes Registry)

Requires the `hermes skills` CLI subcommand to be available.

```bash
# Publisher
hermes skills publish ~/.hermes/skills/investment-portfolio

# Consumer
hermes skills install investment-portfolio
```

### Option 3: GitHub Repo + Skill Tap

Repository structure:
```
your-repo/
└── investment-portfolio/
    ├── SKILL.md
    ├── scripts/
    ├── references/
    └── templates/
```

```bash
hermes skills tap add https://github.com/yourusername/your-repo
hermes skills install investment-portfolio
```

### Option 4: Direct SKILL.md URL

```bash
hermes skills install \
  https://raw.githubusercontent.com/yourusername/your-repo/main/investment-portfolio/SKILL.md \
  --name investment-portfolio
```

## Versioning

When patching the skill after bug fixes, bump the version in `SKILL.md` frontmatter:

```yaml
version: 1.2.1
```

This helps recipients know they have the latest hotfixes (e.g., CASH_USD FX conversion, weight calculation using `marketValueTHB`, empty config fallback).
