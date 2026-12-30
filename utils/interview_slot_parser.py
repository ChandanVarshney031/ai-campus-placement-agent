"""Interview-invite email parser extracting company, role, slot, and link.

Parses pasted interview invite emails into structured tracker/calendar payloads
with lightweight sender-domain trust scoring.
"""

from __future__ import annotations

import re
from typing import Any, Dict


COMPANY_RE = re.compile(r"(?:company|organization|at)\s*[:\-]\s*([A-Za-z0-9 &.,'-]{2,50})", re.IGNORECASE)
ROLE_RE = re.compile(r"(?:role|position|for)\s*[:\-]\s*([A-Za-z0-9 /&()-]{2,60})", re.IGNORECASE)
DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
TIME_RE = re.compile(r"\b(\d{1,2}:\d{2}\s*(?:AM|PM|am|pm)?)\b")
URL_RE = re.compile(r"(https?://[^\s<>]+)")


def parse_interview_invite(email_text: str, sender_email: str = "") -> Dict[str, Any]:
    """Extract interview slot entities and compute sender-domain trust level."""
    text = email_text or ""
    company_m = COMPANY_RE.search(text)
    role_m = ROLE_RE.search(text)
    date_m = DATE_RE.search(text)
    time_m = TIME_RE.search(text)
    url_m = URL_RE.search(text)

    sender = sender_email.strip().lower()
    domain = sender.rsplit("@", 1)[-1] if "@" in sender else ""
    if not domain:
        trust = "unknown"
    elif domain.endswith(("gmail.com", "yahoo.com", "outlook.com")):
        trust = "low_free_mail"
    else:
        trust = "corporate_domain"

    return {
        "company": company_m.group(1).strip() if company_m else "",
        "role": role_m.group(1).strip() if role_m else "",
        "date": date_m.group(1) if date_m else "",
        "time": time_m.group(1).strip() if time_m else "",
        "meeting_link": url_m.group(1).rstrip(".,);") if url_m else "",
        "sender_domain": domain,
        "sender_trust": trust,
    }
