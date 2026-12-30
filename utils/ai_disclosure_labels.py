"""Consistent AI-generated disclosure badge and disclaimer metadata helpers.

Standardizes badge copy, limitation notes, and expandable info popovers across
all generative resume, interview, and recommendation surfaces.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Dict


DEFAULT_LIMITATIONS = (
    "AI-generated suggestions are for preparation guidance only and may contain "
    "inaccuracies. Always review outputs carefully before submitting applications."
)


@dataclass(frozen=True)
class AIDisclosureSpec:
    """Standardized AI disclosure badge payload for generative UI surfaces."""

    surface: str
    badge_label: str = "AI-generated"
    short_note: str = "Generated automatically from your inputs."
    limitations: str = DEFAULT_LIMITATIONS
    aria_label: str = "Information about AI-generated content"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


SURFACE_NOTES: Dict[str, str] = {
    "resume_analysis": "Scores and suggestions are computed from your resume text and target job description.",
    "interview_feedback": "Feedback evaluates structure and clarity against practice rubrics.",
    "roadmap": "Weekly tasks are prioritized based on detected skill gaps and timeline.",
    "rewrite": "Suggested rewrites should be verified to ensure all claims reflect your real experience.",
}


def get_ai_disclosure(surface: str) -> Dict[str, Any]:
    """Return consistent AI disclosure metadata for a given generative surface."""
    key = surface.strip().lower()
    note = SURFACE_NOTES.get(key, "Generated automatically from your inputs.")
    return AIDisclosureSpec(surface=key or "general", short_note=note).to_dict()
