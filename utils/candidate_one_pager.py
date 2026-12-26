"""Opt-in recruiter-facing candidate readiness one-pager helpers.

Curates public-safe fields, tracks recruiter views, and builds share payloads
suitable for QR-code cards at campus drives.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass
class CandidateOnePager:
    slug: str
    display_name: str
    target_role: str
    opt_in: bool = False
    readiness_score: float = 0.0
    verified_skills: List[str] = field(default_factory=list)
    projects: List[Dict[str, str]] = field(default_factory=list)
    view_count: int = 0


def render_public_profile(profile: CandidateOnePager) -> Dict[str, object]:
    """Return curated public fields only when the candidate has opted in."""
    if not profile.opt_in:
        return {"visible": False, "reason": "candidate_not_opted_in"}
    return {
        "visible": True,
        "slug": profile.slug,
        "display_name": profile.display_name,
        "target_role": profile.target_role,
        "readiness_score": round(min(100.0, max(0.0, profile.readiness_score)), 1),
        "verified_skills": list(profile.verified_skills),
        "projects": list(profile.projects),
        "view_count": profile.view_count,
    }


def record_recruiter_view(profile: CandidateOnePager) -> int:
    """Increment recruiter view count for an opted-in public one-pager."""
    if profile.opt_in:
        profile.view_count += 1
    return profile.view_count
