"""Job search agent utilities for personalized matching and tracker auto-fill.

Scores job listings against student skills and preferences, filters out
already-applied or dismissed roles, and creates tracker-ready payloads.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Set


@dataclass(frozen=True)
class JobListing:
    job_id: str
    company: str
    title: str
    location: str
    required_skills: List[str] = field(default_factory=list)
    url: str = ""


@dataclass
class CandidateProfile:
    skills: Set[str] = field(default_factory=set)
    preferred_locations: Set[str] = field(default_factory=set)
    applied_job_ids: Set[str] = field(default_factory=set)
    dismissed_job_ids: Set[str] = field(default_factory=set)


def score_listing(listing: JobListing, profile: CandidateProfile) -> float:
    """Compute a 0-100 match score between a job listing and candidate profile."""
    profile_skills = {s.lower() for s in profile.skills}
    req_skills = {s.lower() for s in listing.required_skills}
    if req_skills:
        skill_ratio = len(profile_skills & req_skills) / len(req_skills)
    else:
        skill_ratio = 0.5

    loc_bonus = (
        15.0
        if listing.location.lower() in {l.lower() for l in profile.preferred_locations}
        else 0.0
    )
    return round(min(100.0, skill_ratio * 85.0 + loc_bonus), 2)


def build_daily_digest(
    listings: List[JobListing],
    profile: CandidateProfile,
    limit: int = 10,
) -> List[Dict[str, object]]:
    """Return top non-applied, non-dismissed job matches sorted by fit score."""
    excluded = profile.applied_job_ids | profile.dismissed_job_ids
    scored = []
    for item in listings:
        if item.job_id in excluded:
            continue
        scored.append(
            {
                "job_id": item.job_id,
                "company": item.company,
                "title": item.title,
                "location": item.location,
                "url": item.url,
                "match_score": score_listing(item, profile),
            }
        )
    scored.sort(key=lambda row: (-float(row["match_score"]), row["job_id"]))
    return scored[: max(0, limit)]


def to_tracker_entry(listing: JobListing, match_score: float) -> Dict[str, object]:
    """Convert a matched job listing into an application tracker record."""
    return {
        "job_id": listing.job_id,
        "company": listing.company,
        "role": listing.title,
        "location": listing.location,
        "url": listing.url,
        "status": "saved",
        "match_score": round(float(match_score), 2),
    }
