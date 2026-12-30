"""Trusted-device registry and step-up authentication policy helpers.

Determines when high-risk actions (delete account, export data, change email)
require fresh step-up verification even on a trusted device.
"""

from __future__ import annotations

from typing import Any, Dict, Set


HIGH_RISK_ACTIONS: Set[str] = {
    "delete_account",
    "export_all_data",
    "change_email",
    "revoke_all_sessions",
}


def requires_step_up_auth(
    action: str,
    device_trusted: bool,
    minutes_since_last_auth: int,
    max_step_up_age_minutes: int = 15,
) -> Dict[str, Any]:
    """Return whether a requested action requires step-up authentication."""
    act = (action or "").strip().lower()
    is_high_risk = act in HIGH_RISK_ACTIONS
    stale_auth = int(minutes_since_last_auth) > max(1, int(max_step_up_age_minutes))

    if is_high_risk and stale_auth:
        return {"step_up_required": True, "reason": "high_risk_action"}
    if not device_trusted and stale_auth:
        return {"step_up_required": True, "reason": "untrusted_device"}
    return {"step_up_required": False, "reason": "trusted_recent_auth"}
