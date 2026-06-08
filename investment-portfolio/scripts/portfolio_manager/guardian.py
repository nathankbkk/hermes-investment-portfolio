"""
File system guardian to prevent direct editing of positions.json.
Uses inotify/fswatch to detect unauthorized modifications.
"""
import json
import hashlib
import time
from pathlib import Path
from datetime import datetime

class PositionGuardian:
    """Monitors positions.json for unauthorized changes outside PortfolioManager."""
    
    def __init__(self, base_path: str):
        self.base_path = Path(base_path)
        self._checksums = {}
        self._last_modified = {}
    
    def _user_dir(self, user_id: str) -> Path:
        safe = user_id.replace("/", "_").replace("\\", "_")
        return self.base_path / safe
    
    def _positions_path(self, user_id: str) -> Path:
        return self._user_dir(user_id) / "positions.json"
    
    def _checksum(self, filepath: Path) -> str:
        """Calculate SHA-256 checksum of file."""
        if not filepath.exists():
            return ""
        with open(filepath, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    
    def snapshot(self, user_id: str) -> dict:
        """Take a snapshot of current positions.json state."""
        path = self._positions_path(user_id)
        if not path.exists():
            return {"exists": False}
        
        checksum = self._checksum(path)
        mtime = path.stat().st_mtime
        
        self._checksums[user_id] = checksum
        self._last_modified[user_id] = mtime
        
        return {
            "exists": True,
            "checksum": checksum,
            "mtime": mtime,
            "timestamp": datetime.now().isoformat(),
        }
    
    def check_unauthorized_change(self, user_id: str) -> dict:
        """Check if positions.json was modified outside PortfolioManager."""
        path = self._positions_path(user_id)
        
        if not path.exists():
            return {"error": "positions.json not found"}
        
        if user_id not in self._checksums:
            return {"warning": "No snapshot taken yet", "action": "take_snapshot_first"}
        
        current_checksum = self._checksum(path)
        current_mtime = path.stat().st_mtime
        
        if current_checksum != self._checksums[user_id]:
            return {
                "alert": "UNAUTHORIZED_MODIFICATION",
                "message": "positions.json was modified outside PortfolioManager!",
                "expected_checksum": self._checksums[user_id],
                "actual_checksum": current_checksum,
                "last_known_mtime": self._last_modified[user_id],
                "current_mtime": current_mtime,
                "action_required": "Restore from backup or verify changes",
            }
        
        return {"status": "ok", "message": "No unauthorized changes detected"}
    
    def protect(self, user_id: str) -> dict:
        """Make positions.json read-only (chmod 444) to prevent direct editing."""
        path = self._positions_path(user_id)
        if not path.exists():
            return {"error": "positions.json not found"}
        
        # Make read-only
        path.chmod(0o444)
        
        return {
            "status": "protected",
            "path": str(path),
            "permissions": "444 (read-only)",
            "note": "Use PortfolioManager.buy/sell/update_prices to modify",
        }
    
    def unprotect(self, user_id: str) -> dict:
        """Temporarily make positions.json writable for PortfolioManager operations."""
        path = self._positions_path(user_id)
        if not path.exists():
            return {"error": "positions.json not found"}
        
        path.chmod(0o644)
        
        return {
            "status": "unprotected",
            "path": str(path),
            "permissions": "644 (writable)",
        }
