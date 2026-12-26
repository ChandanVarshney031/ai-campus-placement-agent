"""Offer deadline T-30 countdown and reminder schedule automation helpers.

Calculates remaining days, selects active reminder milestones (T-30/T-14/T-7/T-1),
and drafts extension request text when approaching the deadline.
"""

from __future__ import annotations

from datetime import date
from typing import Dict, List


REMINDER_MILESTONES = (30, 14, 7, 1)


def evaluate_offer_deadline(
    company: str,
    role: str,
    deadline_iso: str,
    today: date | None = None,
) -> Dict[str, object]:
    """Return countdown status, due reminder tier, and optional extension draft."""
    ref = today or date.today()
    due_dt = date.fromisoformat(deadline_iso)
    days_left = (due_dt - ref).days
    active_tier = next((m for m in sorted(REMINDER_MILESTONES) if days_left <= m), None)

    draft = ""
    if 0 <= days_left <= 7:
        draft = (
            f"Dear Hiring Team at {company}, thank you for the {role} offer. "
            f"I am very excited about the opportunity and would like to request "
            f"a short extension beyond {deadline_iso} to make a thoughtful decision."
        )

    return {
        "company": company,
        "role": role,
        "deadline": deadline_iso,
        "days_left": days_left,
        "reminder_tier": f"T-{active_tier}" if active_tier is not None else None,
        "extension_draft": draft,
    }
