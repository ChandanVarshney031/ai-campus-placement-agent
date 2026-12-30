"""Email deliverability bounce/complaint handler and multipart check helpers.

Processes provider bounce webhooks and verifies that outbound emails include
both plain-text and HTML parts.
"""

from __future__ import annotations

from typing import Any, Dict


def classify_deliverability_event(event_type: str) -> Dict[str, Any]:
    """Map an SES/SMTP webhook event type to a suppression recommendation."""
    ev = (event_type or "").strip().lower()
    if ev in ("hard_bounce", "permanent_bounce", "complaint", "spam_report"):
        return {"event_type": ev, "suppress": True, "severity": "high"}
    if ev in ("soft_bounce", "temporary_failure"):
        return {"event_type": ev, "suppress": False, "severity": "medium"}
    return {"event_type": ev, "suppress": False, "severity": "low"}


def check_multipart_completeness(text_body: str, html_body: str) -> Dict[str, object]:
    """Verify an outbound email includes both plain-text and HTML bodies."""
    has_text = bool((text_body or "").strip())
    has_html = bool((html_body or "").strip())
    return {
        "has_text": has_text,
        "has_html": has_html,
        "ok": has_text and has_html,
    }
