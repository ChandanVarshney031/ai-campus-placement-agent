"""Offline-capable drive day live mode checklist and check-in helpers.

Builds day-of campus drive timelines, document verification checklists,
and check-in token records.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List


DEFAULT_DOCUMENTS = (
    "College ID Card",
    "Updated Printed Resume (3 copies)",
    "Government Photo ID",
    "Semester Marksheets",
    "Passport Size Photographs",
)


@dataclass
class DriveDaySession:
    drive_id: str
    company: str
    venue: str
    checked_in: bool = False
    token_number: str = ""
    verified_docs: List[str] = field(default_factory=list)
    updated_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


def build_document_checklist(verified_docs: List[str]) -> List[Dict[str, object]]:
    """Return document verification checklist with completion flags."""
    done = {d.strip().lower() for d in verified_docs}
    return [
        {"document": doc, "verified": doc.lower() in done}
        for doc in DEFAULT_DOCUMENTS
    ]


def check_in_student(session: DriveDaySession, token_number: str) -> Dict[str, object]:
    """Record a student check-in for a live campus drive."""
    session.checked_in = True
    session.token_number = token_number.strip()
    session.updated_at = datetime.now(timezone.utc).isoformat()
    return {
        "drive_id": session.drive_id,
        "company": session.company,
        "venue": session.venue,
        "checked_in": session.checked_in,
        "token_number": session.token_number,
        "checklist": build_document_checklist(session.verified_docs),
    }
