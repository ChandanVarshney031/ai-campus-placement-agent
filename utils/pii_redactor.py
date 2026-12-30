"""PII detection and redaction layer for logs, analytics, and LLM prompts."""
from __future__ import annotations

import re
from typing import Tuple


EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PHONE_RE = re.compile(r"\b(?:\+?\d{1,3}[-.\s]?)?\d{10}\b")
AADHAAR_RE = re.compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b")
PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")


def redact_pii(text: str) -> Tuple[str, int]:
    """Return redacted text and total number of substitutions made."""
    total = 0
    for pattern, token in (
        (EMAIL_RE, "[REDACTED_EMAIL]"),
        (AADHAAR_RE, "[REDACTED_AADHAAR]"),
        (PAN_RE, "[REDACTED_PAN]"),
        (PHONE_RE, "[REDACTED_PHONE]"),
    ):
        text, count = pattern.subn(token, text)
        total += count
    return text, total
