# Portable Skill Pattern: Code/Data Separation

This reference documents the workspace-resolution pattern used by the
`investment-portfolio` skill. It can be adapted when converting any
project-based codebase into a portable Hermes skill.

## The Problem

Original codebases assume:
```python
PROJECT_ROOT = Path(__file__).resolve().parent.parent
PORTFOLIO_ROOT = PROJECT_ROOT / "portfolio"
```

This breaks when scripts move into `~/.hermes/skills/<name>/scripts/`
because `parent.parent` is no longer the workspace root.

## The Solution

### 1. Add `_workspace.py` in `scripts/`

```python
import os
import pwd
from pathlib import Path

def _looks_like_workspace(path: Path) -> bool:
    if not path.is_dir():
        return False
    if (path / ".active_portfolio").exists():
        return True
    if (path / ".project.md").exists():
        return True
    portfolio_dir = path / "portfolio"
    if portfolio_dir.is_dir():
        if any(d.is_dir() for d in portfolio_dir.iterdir()):
            return True
    return False

def _get_real_home() -> Path:
    """Bypass manipulated HOME env var using pwd."""
    try:
        return Path(pwd.getpwuid(os.getuid()).pw_dir)
    except (KeyError, ImportError, OSError):
        home_env = os.environ.get("HOME", "/home/hermeswebui")
        home_path = Path(home_env)
        # Strip known Hermes suffixes like /home/user/.hermes/home
        parts = home_path.parts
        if ".hermes" in parts and "home" in parts:
            idx = parts.index("home")
            if idx > 0 and parts[idx - 1] == ".hermes":
                return Path(*parts[: idx - 1])
        return home_path

def get_workspace_root() -> Path:
    """Resolve workspace root with multiple detection strategies."""
    # 1. Explicit env override
    hermes_ws = os.environ.get("HERMES_WORKSPACE")
    if hermes_ws:
        return Path(hermes_ws).resolve()

    # 2. cwd itself
    cwd = Path.cwd()
    if _looks_like_workspace(cwd):
        return cwd

    # 3. Walk up from cwd
    current = cwd.resolve()
    for _ in range(10):
        if _looks_like_workspace(current):
            return current
        parent = current.parent
        if parent == current:
            break
        current = parent

    # 4. Scan /workspace/ and real home
    workspace_parent = Path("/workspace")
    if workspace_parent.is_dir():
        for entry in workspace_parent.iterdir():
            if entry.is_dir() and _looks_like_workspace(entry):
                return entry

    real_home = _get_real_home()
    fallback = real_home / "investment-portfolio"
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback

def get_skill_root() -> Path:
    return Path(__file__).resolve().parent.parent

def get_scripts_dir() -> Path:
    return Path(__file__).resolve().parent

def bootstrap_workspace(workspace: Path | None = None) -> dict:
    ...  # create portfolio/ + default portfolio if missing

def resolve_portfolio(name: str | None = None) -> Path:
    ...  # read .active_portfolio or return first subdir
```

### 2. Patch Every Entry Script

Replace hardcoded path logic with `_workspace` imports:

**Before:**
```python
SCRIPTS_DIR = Path(__file__).resolve().parent
effective_base = SCRIPTS_DIR.parent  # old project root
```

**After:**
```python
SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))

from _workspace import get_workspace_root, bootstrap_workspace

WORKSPACE = get_workspace_root()
bootstrap_workspace(WORKSPACE)
```

### 3. Patch Manager Classes with Default Base Paths

Classes like `PortfolioManager` and `WatchlistManager` that default to
`Path(__file__).parents[2] / "portfolio"` must be updated:

```python
def __init__(self, base_path: str = None):
    if base_path is None:
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        from _workspace import get_workspace_root, bootstrap_workspace
        ws = get_workspace_root()
        bootstrap_workspace(ws)
        self.base_path = ws / "portfolio"
    else:
        self.base_path = Path(base_path)
```

### 4. Patch Subprocess Calls

When one entry script calls another via `subprocess.run`, set `cwd` to
the workspace root, not the skill directory:

```python
cmd = [sys.executable, str(scripts_dir / script_name)] + list(args)
r = subprocess.run(cmd, capture_output=True, text=True, cwd=workspace)
```

## Migration Checklist

- [ ] Create `_workspace.py` in `scripts/`
- [ ] Add `_workspace` import + `WORKSPACE` resolution to every entry script
- [ ] Replace `Path(__file__).parent.parent` project-root assumptions
- [ ] Replace `Path(__file__).parent / "portfolio"` assumptions
- [ ] Update manager classes' default `base_path`
- [ ] Update `subprocess.run(cwd=...)` calls
- [ ] Update template/Jinja2 loader paths to use `SCRIPT_DIR / "templates"`
- [ ] Update `sys.path.insert` calls that rely on old project structure
- [ ] Verify no literal paths like `/workspace/project-name` remain

## Pitfall: HOME Env Expansion

In some Hermes deployment environments, the `HOME` environment variable
points to a subdirectory (e.g. `/home/user/.hermes/home`) rather than
the real home. Using `~` in shell commands or `Path.home()` from Python
can therefore resolve to an unexpected location.

**Mitigation:**
- Use `pwd.getpwuid(os.getuid()).pw_dir` to get the canonical home
- In `_workspace.py`, implement `_get_real_home()` that strips known Hermes suffixes
- Never rely solely on `Path.home()` or `os.environ["HOME"]` for fallbacks
