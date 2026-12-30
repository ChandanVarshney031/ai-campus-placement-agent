"""Staging-only chaos fault-injection scenario guard and evaluator.

Ensures fault injection can never run against production environments.
"""

from __future__ import annotations

from typing import Any, Dict


def can_inject_fault(environment: str, fault_type: str) -> Dict[str, Any]:
    """Allow fault injection strictly in non-production environments."""
    env = (environment or "").strip().lower()
    if env in ("prod", "production"):
        return {"allowed": False, "reason": "blocked_in_production", "fault_type": fault_type}
    return {"allowed": True, "reason": "ok", "fault_type": fault_type.strip().lower()}
