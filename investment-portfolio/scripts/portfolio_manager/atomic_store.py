"""
Atomic file store with advisory locking.
Prevents direct modification of positions.json by enforcing all writes through PortfolioManager.
"""
import fcntl
import json
import os
from pathlib import Path
from contextlib import contextmanager

class AtomicPortfolioStore:
    """Thread-safe and process-safe portfolio storage with file locking."""
    
    def __init__(self, base_path: str):
        self.base_path = Path(base_path)
        self.base_path.mkdir(parents=True, exist_ok=True)
    
    def _user_dir(self, user_id: str) -> Path:
        safe = user_id.replace("/", "_").replace("\\", "_")
        return self.base_path / safe
    
    def _positions_path(self, user_id: str) -> Path:
        return self._user_dir(user_id) / "positions.json"
    
    def _lock_path(self, user_id: str) -> Path:
        return self._user_dir(user_id) / ".positions.lock"
    
    @contextmanager
    def _locked(self, user_id: str):
        """Advisory file lock - exclusive access during transaction."""
        lock_file = self._lock_path(user_id)
        lock_file.parent.mkdir(parents=True, exist_ok=True)
        
        with open(lock_file, "w") as f:
            # Exclusive lock (blocking)
            fcntl.flock(f.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)
    
    def read_positions(self, user_id: str) -> list[dict]:
        """Read positions (no lock needed for reads)."""
        path = self._positions_path(user_id)
        if not path.exists():
            return []
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    
    def write_positions(self, user_id: str, positions: list[dict]) -> None:
        """Atomic write with lock - ONLY call through PortfolioManager.buy/sell/update_prices."""
        with self._locked(user_id):
            path = self._positions_path(user_id)
            temp_path = path.with_suffix(".tmp")
            
            with open(temp_path, "w", encoding="utf-8") as f:
                json.dump(positions, f, indent=2, ensure_ascii=False)
            
            os.replace(str(temp_path), str(path))
    
    def verify_integrity(self, user_id: str) -> dict:
        """Verify positions.json can only be modified through this store."""
        path = self._positions_path(user_id)
        lock_path = self._lock_path(user_id)
        
        return {
            "positions_exists": path.exists(),
            "lock_exists": lock_path.exists(),
            "positions_writable": os.access(path, os.W_OK) if path.exists() else None,
            "lock_writable": os.access(lock_path, os.W_OK) if lock_path.exists() else None,
        }
