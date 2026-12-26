"""Degradation policy helpers for dependency fault-injection testing.

Maps dependency failures (LLM timeout, DB lock, SMTP down) to user-facing
fallback messages and retry recommendations.
"""

from __future__ import annotations

from typing import Dict


FALLBACK_RESPONSES: Dict[str, Dict[str, object]] = {
    "llm_timeout": {
        "retryable": True,
        "user_message": "AI analysis is temporarily slow — showing cached results where available.",
    },
    "db_lock": {
        "retryable": True,
        "user_message": "Storage is busy — please retry in a moment.",
    },
    "smtp_down": {
        "retryable": True,
        "user_message": "Email delivery is delayed; your changes have been saved.",
    },
}


def get_degradation_policy(fault_type: str) -> Dict[str, object]:
    """Return retry and user-message fallback policy for a fault type."""
    return dict(
        FALLBACK_RESPONSES.get(
            fault_type.strip().lower(),
            {
                "retryable": False,
                "user_message": "An unexpected error occurred. Please try again later.",
            },
        )
    )
