"""
Offer Announcement Post Generator Service (#2432)
===============================================
Generates polished, privacy-safe offer announcement drafts in two formats:
  1. Campus Group version (concise, peer-friendly for batch/club groups)
  2. LinkedIn version (professional public announcement)

Guarantees:
- Uses fields: company, role, thanks, and lesson_learned.
- Always displays a confidentiality and tagging reminder.
- Never inserts CTC, salary, bonus, or package amounts automatically, even if
  present in extra payload keys or student offer records.
- Flags accidental CTC / compensation / NDA details in entered free text.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List

CONFIDENTIALITY_REMINDER = (
    "Confidentiality & Tagging Reminder: Never share CTC, base pay, signing bonus, or stipend "
    "amounts, offer letter screenshots, unreleased team/project codenames, or interviewer names "
    "without permission. Keep public announcements focused on gratitude and what you learned."
)

CONFIDENTIALITY_CHECKLIST: List[str] = [
    "Omit CTC, salary breakup, joining bonus, and stock/ESOP figures.",
    "Never attach offer letters, compensation tables, or internal portal screenshots.",
    "Avoid naming unreleased products, stealth teams, or unconfirmed client accounts.",
    "Tag mentors, seniors, and the T&P cell respectfully — check before tagging private individuals on LinkedIn.",
]

MAX_SHORT_LEN = 120
MAX_LONG_LEN = 360

_COMPENSATION_PATTERNS = (
    re.compile(r"\b\d+(?:\.\d+)?\s*(?:lpa|ctc|lakhs?|crores?|cr)\b", re.IGNORECASE),
    re.compile(r"(?:₹|\$|rs\.?|inr)\s*\d[\d,]*(?:\.\d+)?(?:\s*[kKmMlL])?", re.IGNORECASE),
    re.compile(r"\b(?:ctc|package|stipend|signing\s+bonus|base\s+salary)\b", re.IGNORECASE),
    re.compile(r"\b(?:nda|confidential|unreleased|stealth\s+project)\b", re.IGNORECASE),
)


class OfferAnnouncementError(Exception):
    """Raised when required announcement fields fail validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _clean_text(value: Any, max_len: int) -> str:
    cleaned = re.sub(r"\s+", " ", str(value or "").strip())
    return cleaned[:max_len]


def detect_sensitive_offer_details(*texts: str) -> List[str]:
    """Detects compensation or NDA-risk terms inside user-entered free text."""
    warnings: List[str] = []
    combined = " ".join(t for t in texts if t)
    if not combined:
        return warnings

    has_comp = any(p.search(combined) for p in _COMPENSATION_PATTERNS[:3])
    if has_comp:
        warnings.append(
            "Possible compensation or CTC figure detected in your notes. Remove package amounts before posting publicly."
        )
    if _COMPENSATION_PATTERNS[3].search(combined):
        warnings.append(
            "Confidential/unreleased cue detected in your notes. Double-check that no NDA-protected project details are included."
        )
    return warnings


def _build_hashtags(company: str, role: str) -> str:
    clean_company_tag = re.sub(r"[^a-zA-Z0-9]", "", company)
    role_lower = role.lower()
    tags = ["#CareerMilestone", "#CampusPlacements"]
    if "intern" in role_lower:
        tags.append("#Internship")
    else:
        tags.append("#NewJob")
    if clean_company_tag and len(clean_company_tag) <= 24:
        tags.append(f"#{clean_company_tag}")
    return " ".join(tags)


def generate_offer_announcement_posts(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Generates both campus group and LinkedIn offer announcement drafts.
    Compensation keys (`ctc`, `salary`, `package`, `stipend`, etc.) are
    intentionally ignored and never auto-populated.
    """
    if not isinstance(payload, dict):
        raise OfferAnnouncementError("JSON object payload is required.", status_code=400)

    company = _clean_text(payload.get("company"), MAX_SHORT_LEN)
    role = _clean_text(payload.get("role"), MAX_SHORT_LEN)
    thanks = _clean_text(payload.get("thanks"), MAX_LONG_LEN)
    lesson_learned = _clean_text(payload.get("lesson_learned"), MAX_LONG_LEN)
    raw_tags = _clean_text(payload.get("tags"), MAX_SHORT_LEN)

    if not company:
        raise OfferAnnouncementError("Company name is required.", status_code=400)
    if not role:
        raise OfferAnnouncementError("Role title is required.", status_code=400)

    # Ignore any CTC / compensation fields passed in payload; warn if detected in text.
    warnings = detect_sensitive_offer_details(company, role, thanks, lesson_learned, raw_tags)

    # Campus group draft: concise, warm, peer-supportive
    campus_lines = [
        f"Hi everyone! Happy to share that I've received an offer for the {role} role at {company}."
    ]
    if thanks:
        campus_lines.append(f"Big thanks to {thanks.rstrip('.')} for all the guidance and support.")
    else:
        campus_lines.append(
            "Big thanks to our Training & Placement cell, seniors, and peers who helped with mock interviews and prep."
        )
    if lesson_learned:
        campus_lines.append(f"One takeaway from prep: {lesson_learned.rstrip('.')}.")
    campus_lines.append("Happy to share interview round experiences or notes with anyone preparing next!")
    campus_draft = "\n\n".join(campus_lines)

    # LinkedIn draft: polished professional announcement
    linkedin_parts = [
        f"I'm excited to share that I will be joining {company} as a {role}."
    ]
    if lesson_learned:
        linkedin_parts.append(
            f"One key lesson from the preparation journey: {lesson_learned.rstrip('.')}."
        )
    if thanks:
        linkedin_parts.append(
            f"Grateful to {thanks.rstrip('.')} for their encouragement, feedback, and support along the way."
        )
    else:
        linkedin_parts.append(
            "Grateful to my mentors, faculty, seniors, and batchmates for their constant encouragement and feedback."
        )
    if raw_tags:
        linkedin_parts.append(f"Shoutout to: {raw_tags}")
    linkedin_parts.append(_build_hashtags(company, role))
    linkedin_draft = "\n\n".join(linkedin_parts)

    return {
        "company": company,
        "role": role,
        "confidentiality_reminder": CONFIDENTIALITY_REMINDER,
        "confidentiality_checklist": list(CONFIDENTIALITY_CHECKLIST),
        "warnings": warnings,
        "campus_group": {
            "title": "Campus Group Announcement",
            "draft": campus_draft,
            "char_count": len(campus_draft),
        },
        "linkedin": {
            "title": "LinkedIn Announcement",
            "draft": linkedin_draft,
            "char_count": len(linkedin_draft),
        },
    }
