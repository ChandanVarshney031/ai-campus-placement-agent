"""Storage quota estimation and graceful fallback policy for localStorage/IndexedDB."""
from __future__ import annotations

from typing import Dict


def check_storage_quota(used_bytes: int, limit_bytes: int = 5 * 1024 * 1024) -> Dict[str, object]:
    safe_limit = max(1, limit_bytes)
    safe_used = max(0, used_bytes)
    pct = round((safe_used / safe_limit) * 100.0, 2)
    return {
        "used_bytes": safe_used,
        "limit_bytes": safe_limit,
        "utilization_pct": pct,
        "near_limit": pct >= 85.0,
        "fallback_action": "prune_oldest_entries" if pct >= 85.0 else "none",
    }
