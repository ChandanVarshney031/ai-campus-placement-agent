"""Actionable error-message formatter pairing clear cause with next action.

Replaces vague 'Invalid input' or 'Error 500' messages with structured
cause + recommended action + optional fix link.
"""

from __future__ import annotations

from typing import Dict


def format_actionable_error(
    cause: str,
    action: str,
    fix_url: str = "",
    code: str = "ERROR",
) -> Dict[str, str]:
    """Build a structured actionable error payload for forms and API responses."""
    clean_cause = (cause or "An unexpected issue occurred.").strip()
    clean_action = (action or "Please retry or contact support.").strip()
    return {
        "code": code.strip().upper(),
        "message": f"{clean_cause} {clean_action}",
        "cause": clean_cause,
        "action": clean_action,
        "fix_url": fix_url.strip(),
    }
