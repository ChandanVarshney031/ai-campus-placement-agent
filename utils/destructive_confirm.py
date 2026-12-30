"""Graduated destructive-action confirmation helper (simple vs typed DELETE).

Enforces typed confirmation strings for high-impact actions such as bulk
deletions or account removal.
"""

from __future__ import annotations

from typing import Dict


def require_confirmation(action_severity: str = "low") -> Dict[str, object]:
    """Return the required confirmation level for a destructive action."""
    sev = action_severity.strip().lower()
    if sev in ("critical", "high", "bulk"):
        return {"requires_typed_confirm": True, "confirm_phrase": "DELETE"}
    return {"requires_typed_confirm": False, "confirm_phrase": ""}


def verify_typed_confirmation(user_input: str, expected_phrase: str = "DELETE") -> bool:
    """Return True if the user typed the exact required confirmation phrase."""
    return (user_input or "").strip() == expected_phrase.strip()
