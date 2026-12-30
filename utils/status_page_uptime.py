"""Public status-page component health and uptime percentage helpers.

Aggregates component uptime checks (analysis API, practice, tracker, auth).
"""

from __future__ import annotations

from typing import Any, Dict, List


def compute_component_uptime(checks: List[bool]) -> Dict[str, Any]:
    """Calculate uptime percentage and status from boolean health-check history."""
    if not checks:
        return {"total_checks": 0, "uptime_pct": 100.0, "status": "unknown"}
    up = sum(1 for ok in checks if ok)
    pct = round((up / len(checks)) * 100.0, 2)
    status = "operational" if pct >= 99.5 else ("degraded" if pct >= 95.0 else "outage")
    return {"total_checks": len(checks), "uptime_pct": pct, "status": status}
