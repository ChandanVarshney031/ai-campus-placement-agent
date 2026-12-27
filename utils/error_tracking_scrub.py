"""PII scrubbing helpers for error-tracking payloads (Sentry/GlitchTip).

Redacts emails, phone numbers, and common sensitive keys before error events
leave the application runtime.
"""

from __future__ import annotations

import re
from typing import Any, Dict


EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"\b(?:\+?\d{1,3}[-.\s]?)?\d{10}\b")
SENSITIVE_KEYS = {"password", "token", "secret", "api_key", "resume_text", "authorization"}


def scrub_text(value: str) -> str:
    """Redact emails and phone numbers from free-form text."""
    cleaned = EMAIL_RE.sub("[REDACTED_EMAIL]", value)
    return PHONE_RE.sub("[REDACTED_PHONE]", cleaned)


def scrub_event(event: Dict[str, Any]) -> Dict[str, Any]:
    """Recursively scrub PII and sensitive keys from an error-tracking event dict."""
    result: Dict[str, Any] = {}
    for key, val in event.items():
        if key.lower() in SENSITIVE_KEYS:
            result[key] = "[REDACTED]"
        elif isinstance(val, str):
            result[key] = scrub_text(val)
        elif isinstance(val, dict):
            result[key] = scrub_event(val)
        else:
            result[key] = val
    return result
