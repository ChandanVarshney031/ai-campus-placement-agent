"""Guidance mode for students with no formal work experience (#1395)."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional


GUIDANCE_CATEGORIES: List[Dict[str, str]] = [
    {
        "key": "projects",
        "title": "Projects",
        "advice": "Present academic and personal projects like mini-roles: state the problem, tools used, and a concrete result.",
        "example": "Campus Queue Tracker (Python, Flask, SQLite) — Built a booking app for 120 fictional test students, cutting lookup time by 35%.",
    },
    {
        "key": "coursework",
        "title": "Coursework",
        "advice": "List 3 to 5 relevant core subjects and pair them with a lab or capstone deliverable.",
        "example": "Relevant Coursework: Data Structures, DBMS, Operating Systems — Implemented a B-Tree index simulator in Python.",
    },
    {
        "key": "hackathons",
        "title": "Hackathons",
        "advice": "Highlight what you built under time constraints, your specific module, and team collaboration.",
        "example": "GreenRoute Hackathon (2025, Fictional Event) — Built REST API endpoints in 24 hours for a 3-member student team.",
    },
    {
        "key": "clubs",
        "title": "Clubs & Campus Leadership",
        "advice": "Show initiative, mentoring, or technical event coordination in student clubs or societies.",
        "example": "Campus Coding Club Coordinator — Hosted weekly algorithm practice sessions for 40 peers and maintained starter templates.",
    },
    {
        "key": "open_source",
        "title": "Open-Source Work",
        "advice": "Include merged pull requests, bug fixes, documentation updates, or test improvements.",
        "example": "Contributor, sample-cli-tool — Fixed 2 input-validation bugs and added 6 unit tests via GitHub pull requests.",
    },
    {
        "key": "certifications",
        "title": "Certifications",
        "advice": "Pair verified certificates with a small practical project showing you applied the skill.",
        "example": "Python Foundations Certificate (Example Academy, 2025) — Applied concepts in a CLI expense-tracking utility.",
    },
]

_EXPERIENCE_HEADING_RE = re.compile(
    r"(?:^|\n)\s*(?:[#*_\-~=]+\s*)?(?:work\s+experience|professional\s+experience|experience|employment\s+history|internships|work\s+history|career\s+history)(?:\s*[:\n]|\s*$)",
    re.IGNORECASE,
)


def detect_missing_experience(
    resume_text: str,
    parsed_sections: Optional[Dict[str, str]] = None,
) -> bool:
    """
    Return True when ``resume_text`` is non-empty and lacks a populated experience section.
    """
    if not resume_text or not resume_text.strip():
        return False

    if parsed_sections is not None:
        return not bool((parsed_sections.get("experience") or "").strip())

    return not bool(_EXPERIENCE_HEADING_RE.search(resume_text))


def build_no_experience_guidance(
    resume_text: str,
    *,
    enabled: Optional[bool] = None,
    parsed_sections: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """
    Build guidance for students without formal work experience.

    - Activates automatically when no experience section is detected (``enabled=None``).
    - Can be explicitly switched off (``enabled=False``) or forced on (``enabled=True``).
    - Uses strictly fictional examples across projects, coursework, hackathons,
      clubs, open-source work, and certifications.
    """
    missing_experience = detect_missing_experience(resume_text, parsed_sections=parsed_sections)
    if enabled is None:
        active = missing_experience
        auto_activated = missing_experience
    else:
        active = bool(enabled)
        auto_activated = False

    return {
        "active": active,
        "auto_activated": auto_activated,
        "missing_experience_detected": missing_experience,
        "can_toggle": True,
        "banner_message": (
            "No-Experience Guidance Mode is active: missing work experience does not lower your score. "
            "Focus on projects, coursework, hackathons, clubs, open-source work, and certifications."
            if active
            else "No-Experience Guidance Mode is turned off."
        ),
        "categories": list(GUIDANCE_CATEGORIES) if active else [],
        "freelance_guide_url": "/freelance-guide",
        "freelance_guide_label": "Freelance & Side-Project Resume Guide",
    }
