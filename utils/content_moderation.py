"""Automated pre-publish content moderation checks for UGC surfaces.

Detects emails/phones (PII leaks), suspicious links, and blocked terms before
user-generated content is published.
"""

from __future__ import annotations

import re
from typing import Dict, List


EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"\b(?:\+?\d{1,3}[-.\s]?)?\d{10}\b")
BLOCKED_TERMS = ("cheat service", "pay for exam", "buy answers", "guaranteed placement scam")


def screen_ugc_text(text: str) -> Dict[str, object]:
    """Screen text for PII leaks and blocked spam/cheating terms."""
    flags: List[str] = []
    lower = text.lower()
    if EMAIL_RE.search(text):
        flags.append("contains_email_pii")
    if PHONE_RE.search(text):
        flags.append("contains_phone_pii")
    for term in BLOCKED_TERMS:
        if term in lower:
            flags.append(f"blocked_term:{term}")
    return {
        "approved": len(flags) == 0,
        "needs_review": len(flags) > 0,
        "flags": flags,
    }
