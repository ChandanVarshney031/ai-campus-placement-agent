"""Usage metering aggregation and budget-alert helpers for admins.

Aggregates LLM token usage, analyses run, and storage consumption per tenant
and flags budget threshold breaches or unusual spikes.
"""

from __future__ import annotations

from typing import Any, Dict, List


def aggregate_usage_events(events: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Sum token, analysis, and storage metrics across metering events."""
    total_tokens = 0
    total_analyses = 0
    total_storage_mb = 0.0
    for ev in events:
        total_tokens += max(0, int(ev.get("llm_tokens", 0) or 0))
        total_analyses += max(0, int(ev.get("analyses_run", 0) or 0))
        total_storage_mb += max(0.0, float(ev.get("storage_mb", 0.0) or 0.0))
    return {
        "event_count": len(events),
        "total_llm_tokens": total_tokens,
        "total_analyses": total_analyses,
        "total_storage_mb": round(total_storage_mb, 2),
    }


def check_usage_budget(used: float, limit: float, warn_pct: float = 80.0) -> Dict[str, Any]:
    """Check consumption against a configured budget limit and warning threshold."""
    cap = max(0.0, float(limit))
    val = max(0.0, float(used))
    pct = (val / cap * 100.0) if cap > 0 else 0.0
    if pct >= 100.0:
        status = "exceeded"
    elif pct >= float(warn_pct):
        status = "warning"
    else:
        status = "ok"
    return {"used": round(val, 2), "limit": round(cap, 2), "pct_used": round(pct, 1), "status": status}
