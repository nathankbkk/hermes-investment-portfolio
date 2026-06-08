"""
Workspace resolution helper for the investment-portfolio skill.

This module lives in the skill's scripts/ directory. It resolves the user's
workspace root (where portfolio data lives) independently of the skill root
(where scripts live).

Usage in every entry script:
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from _workspace import get_workspace_root, get_scripts_dir, bootstrap_workspace

    WORKSPACE = get_workspace_root()
    bootstrap_workspace(WORKSPACE)
    PORTFOLIO_DIR = WORKSPACE / "portfolio"
"""

from __future__ import annotations

import json
import os
import pwd
from pathlib import Path


# ---------------------------------------------------------------------------
# Heuristic workspace detection
# ---------------------------------------------------------------------------

def _looks_like_workspace(path: Path) -> bool:
    """Return True if path appears to be a portfolio workspace."""
    if not path.is_dir():
        return False
    # Direct markers
    if (path / ".active_portfolio").exists():
        return True
    if (path / ".project.md").exists():
        return True
    # portfolio/ directory with at least one subdir
    portfolio_dir = path / "portfolio"
    if portfolio_dir.is_dir():
        try:
            if any(d.is_dir() for d in portfolio_dir.iterdir()):
                return True
        except PermissionError:
            pass
    return False


def _walk_up_for_workspace(start: Path) -> Path | None:
    """Walk up from start looking for a workspace directory."""
    current = start.resolve()
    for _ in range(10):  # reasonable depth limit
        if _looks_like_workspace(current):
            return current
        parent = current.parent
        if parent == current:
            break
        current = parent
    return None


def _scan_for_workspaces() -> list[Path]:
    """Scan well-known locations for portfolio workspaces.

    Searches in order:
      1. /workspace/  (common Hermes/WebUI workspace parent)
      2. Real Unix home directory (bypasses manipulated HOME env var)
    Returns a list of discovered workspace paths.
    """
    found: list[Path] = []

    # 1. Scan /workspace/ — any subdir that looks like a workspace
    workspace_parent = Path("/workspace")
    if workspace_parent.is_dir():
        try:
            for entry in workspace_parent.iterdir():
                if entry.is_dir() and _looks_like_workspace(entry):
                    found.append(entry)
        except PermissionError:
            pass

    # 2. Scan real home directory (not the Hermes HOME subdirectory)
    real_home = _get_real_home()
    if real_home.is_dir() and _looks_like_workspace(real_home):
        found.append(real_home)

    # Also check ~/investment-portfolio/ under real home
    fallback = real_home / "investment-portfolio"
    if fallback.is_dir() and _looks_like_workspace(fallback):
        found.append(fallback)

    return found


def _get_real_home() -> Path:
    """Return the real Unix home directory, bypassing HOME env manipulation.

    In some Hermes deployments HOME points to ~/.hermes/home rather than
    the actual user home. We use pwd to get the canonical home from
    /etc/passwd, then fall back to the environment HOME.
    """
    try:
        return Path(pwd.getpwuid(os.getuid()).pw_dir)
    except (KeyError, ImportError, OSError):
        # Fallback: use HOME env, but strip known Hermes suffixes
        home_env = os.environ.get("HOME", "/home/hermeswebui")
        home_path = Path(home_env)
        # If HOME points to something like /home/user/.hermes/home, go up
        parts = home_path.parts
        if ".hermes" in parts and "home" in parts:
            idx = parts.index("home")
            if idx > 0 and parts[idx - 1] == ".hermes":
                return Path(*parts[: idx - 1])
        return home_path


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def get_workspace_root() -> Path:
    """
    Resolve the workspace root for portfolio data.

    Priority:
      1. HERMES_WORKSPACE env var (explicit override)
      2. Current working directory (cwd) if it looks like a portfolio workspace
      3. Walk up parent directories from cwd looking for a workspace
      4. Scan /workspace/ for portfolio workspaces
      5. Real home directory fallback (auto-created if needed)
    """
    # 1. Explicit env override
    hermes_ws = os.environ.get("HERMES_WORKSPACE")
    if hermes_ws:
        return Path(hermes_ws).resolve()

    # 2. cwd itself
    cwd = Path.cwd()
    if _looks_like_workspace(cwd):
        return cwd

    # 3. Walk up from cwd
    from_walk = _walk_up_for_workspace(cwd)
    if from_walk:
        return from_walk

    # 4. Scan well-known locations (/workspace/, real home, etc.)
    scanned = _scan_for_workspaces()
    if scanned:
        # Prefer the one with the most recent activity (newest .project.md or mtime)
        def _activity_score(p: Path) -> float:
            markers = [p / ".project.md", p / ".active_portfolio"]
            best = 0.0
            for m in markers:
                if m.exists():
                    try:
                        best = max(best, m.stat().st_mtime)
                    except OSError:
                        pass
            return best

        scanned.sort(key=_activity_score, reverse=True)
        return scanned[0]

    # 5. Fallback: create under real home
    real_home = _get_real_home()
    fallback = real_home / "investment-portfolio"
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback


def get_skill_root() -> Path:
    """Return the skill root directory (parent of scripts/)."""
    # _workspace.py lives in scripts/; skill root is one level up.
    return Path(__file__).resolve().parent.parent


def get_scripts_dir() -> Path:
    """Return the scripts directory inside the skill."""
    return Path(__file__).resolve().parent


def resolve_portfolio(name: str | None = None) -> Path:
    """
    Resolve a portfolio directory path. Auto-detects active if name not given.

    Algorithm:
      1. If name given -> use it
      2. If .active_portfolio exists -> read name from it
      3. If portfolio/ has subdirs -> use first one
      4. Raise ValueError
    """
    workspace = get_workspace_root()
    portfolio_dir = workspace / "portfolio"

    if name:
        return portfolio_dir / name

    marker = workspace / ".active_portfolio"
    if marker.exists():
        stored = marker.read_text().strip()
        if stored:
            return portfolio_dir / stored

    if portfolio_dir.exists():
        candidates = [d.name for d in portfolio_dir.iterdir() if d.is_dir()]
        if candidates:
            return portfolio_dir / candidates[0]

    raise ValueError(
        "No portfolio specified and none active. "
        "Create one with: python3 scripts/create_portfolio_entry.py <name> --active"
    )


def bootstrap_workspace(workspace: Path | None = None) -> dict:
    """
    Ensure workspace has the minimum required structure.
    Called automatically before any capability runs.
    """
    if workspace is None:
        workspace = get_workspace_root()

    actions = []

    portfolio_dir = workspace / "portfolio"
    if not portfolio_dir.exists():
        portfolio_dir.mkdir(parents=True, exist_ok=True)
        actions.append({"action": "create_portfolio_dir", "status": "done"})

    active_marker = workspace / ".active_portfolio"
    if not active_marker.exists():
        default_name = "default"
        user_dir = portfolio_dir / default_name
        user_dir.mkdir(parents=True, exist_ok=True)
        (user_dir / "positions.json").write_text("[]\n", encoding="utf-8")
        (user_dir / "transactions.jsonl").write_text("", encoding="utf-8")
        (user_dir / "config.json").write_text(
            json.dumps(
                {
                    "user_id": default_name,
                    "alert_preferences": {
                        "nav_change_threshold_percent": 5.0,
                        "trailing_stop_pct": 15.0,
                        "daily_summary": True,
                        "summary_time": "08:00",
                    },
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        (user_dir / "watchlist.json").write_text("[]\n", encoding="utf-8")
        active_marker.write_text(default_name + "\n", encoding="utf-8")
        actions.append(
            {"action": "create_default_portfolio", "name": default_name, "status": "done"}
        )

    return {"bootstrapped": True, "actions": actions}
