"""Consent-gated plagiarism check provider abstraction for essays and SOPs.

Validates explicit user consent and daily quota before dispatching drafts to
an external similarity-checking provider.
"""

from __future__ import annotations

from typing import Any, Dict


def evaluate_plagiarism_request(
    text: str,
    consent_granted: bool,
    checks_used_today: int,
    daily_quota: int = 5,
) -> Dict[str, Any]:
    """Gate external plagiarism API calls by consent, text length, and quota."""
    if not consent_granted:
        return {"allowed": False, "reason": "explicit_consent_required"}
    if len((text or "").strip().split()) < 20:
        return {"allowed": False, "reason": "text_too_short"}
    if int(checks_used_today) >= max(1, int(daily_quota)):
        return {"allowed": False, "reason": "daily_quota_exceeded"}
    return {"allowed": True, "reason": "ok"}
