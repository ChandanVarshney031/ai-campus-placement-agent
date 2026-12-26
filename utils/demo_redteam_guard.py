"""Red-team quota and abuse-heuristic checks for anonymous demo flows.

Enforces request quotas, honeypot triggers, and suspicious-rate detection
on unauthenticated demo endpoints.
"""

from __future__ import annotations

from typing import Dict


def check_demo_abuse(
    requests_in_window: int,
    max_requests: int = 10,
    honeypot_value: str = "",
) -> Dict[str, object]:
    """Evaluate whether an anonymous demo request should be blocked."""
    if honeypot_value.strip():
        return {"blocked": True, "reason": "honeypot_triggered"}
    if int(requests_in_window) >= max(1, int(max_requests)):
        return {"blocked": True, "reason": "quota_exceeded"}
    return {"blocked": False, "reason": "allowed"}
