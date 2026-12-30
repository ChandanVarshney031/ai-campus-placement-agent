"""Auth bot and credential-stuffing progressive challenge helpers.

Calculates backoff delay and CAPTCHA escalation based on failed login count.
"""

from __future__ import annotations

from typing import Any, Dict


def evaluate_auth_challenge(failed_attempts: int) -> Dict[str, Any]:
    """Return progressive delay and CAPTCHA requirement for repeated auth failures."""
    attempts = max(0, int(failed_attempts))
    if attempts >= 10:
        return {"action": "temporary_lockout", "delay_seconds": 300, "require_captcha": True}
    if attempts >= 5:
        return {"action": "captcha_challenge", "delay_seconds": 15, "require_captcha": True}
    if attempts >= 3:
        return {"action": "delay", "delay_seconds": 3, "require_captcha": False}
    return {"action": "allow", "delay_seconds": 0, "require_captcha": False}
