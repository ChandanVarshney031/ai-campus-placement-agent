"""Consent-scoped mentor view filtering helpers.

Exposes only explicitly consented progress fields (roadmap, streaks, weak topics)
to linked mentors or faculty advisors.
"""

from __future__ import annotations

from typing import Dict, Set


ALLOWED_MENTOR_SCOPES: Set[str] = {"roadmap", "streaks", "weak_topics", "upcoming_drives"}


def build_mentor_view(
    student_data: Dict[str, object],
    granted_scopes: Set[str],
) -> Dict[str, object]:
    """Return a filtered student progress payload limited to granted mentor scopes."""
    active_scopes = {s.lower() for s in granted_scopes} & ALLOWED_MENTOR_SCOPES
    return {
        scope: student_data.get(scope)
        for scope in sorted(active_scopes)
        if scope in student_data
    }
