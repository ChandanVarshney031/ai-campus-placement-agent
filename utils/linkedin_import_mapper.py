"""LinkedIn profile export mapper to prefill resume skills and target roles.

Normalizes exported profile dicts into structured resume library fields.
"""

from __future__ import annotations

from typing import Dict, List


def map_linkedin_profile(raw_profile: Dict[str, object]) -> Dict[str, object]:
    """Map LinkedIn profile fields into normalized resume and skills structures."""
    skills = raw_profile.get("skills", [])
    cleaned_skills: List[str] = (
        sorted({str(s).strip() for s in skills if str(s).strip()})
        if isinstance(skills, list)
        else []
    )
    return {
        "full_name": str(raw_profile.get("name", "")).strip(),
        "headline": str(raw_profile.get("headline", "")).strip(),
        "location": str(raw_profile.get("location", "")).strip(),
        "skills": cleaned_skills,
        "summary": str(raw_profile.get("summary", "")).strip(),
    }
