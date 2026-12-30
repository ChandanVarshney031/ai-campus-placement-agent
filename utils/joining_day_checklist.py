"""Joining-day checklist builder for new joiners."""
from __future__ import annotations

from typing import List


DEFAULT_JOINING_ITEMS: List[str] = [
    "Carry government ID proof, PAN card, and passport-size photos",
    "Bring original & photocopy of marksheets and degree certificate",
    "Submit bank account details and cancelled cheque for payroll",
    "Collect laptop, access badge, and complete IT/email setup",
    "Meet onboarding buddy and confirm first-week schedule",
]


def get_joining_checklist(remote: bool = False) -> List[str]:
    if not remote:
        return list(DEFAULT_JOINING_ITEMS)
    return [
        "Verify corporate laptop delivery and webcam/mic setup",
        "Upload signed PDF copies of ID, PAN, and academic transcripts",
        "Submit bank details via HR portal",
        "Join virtual onboarding call and complete SSO/MFA setup",
        "Book intro call with onboarding buddy and manager",
    ]
