"""Synthetic journey timing and quarantine evaluation helpers.

Evaluates step-level synthetic checks (signup -> analyze -> interview) and
skips quarantined flaky checks from paging alerts.
"""

from __future__ import annotations

from typing import Any, Dict, List, Set


def evaluate_synthetic_steps(
    steps: List[Dict[str, Any]],
    quarantined: Set[str] | None = None,
) -> Dict[str, Any]:
    """Aggregate synthetic check step results ignoring quarantined flaky steps."""
    q_set = {s.strip().lower() for s in (quarantined or set())}
    failures: List[str] = []
    total_ms = 0.0
    for step in steps:
        name = str(step.get("name", "")).strip()
        total_ms += max(0.0, float(step.get("latency_ms", 0.0)))
        if name.lower() in q_set:
            continue
        if not bool(step.get("passed", False)):
            failures.append(name)
    return {
        "ok": len(failures) == 0,
        "failed_steps": failures,
        "total_latency_ms": round(total_ms, 2),
    }
