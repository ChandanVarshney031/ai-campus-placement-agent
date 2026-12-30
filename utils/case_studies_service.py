"""Student case studies and testimonials consent/verification helpers.

Ensures testimonials are only published when explicit consent is granted,
tracks before/after ATS score deltas, and emits SEO Review structured data.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from typing import Any, Dict, List


@dataclass(frozen=True)
class StudentCaseStudy:
    """Structured student success story with consent and verification state."""

    study_id: str
    student_display_name: str
    college: str
    target_role: str
    ats_before: float
    ats_after: float
    offers_count: int
    quote: str
    consent_granted: bool = False
    outcome_verified: bool = False

    @property
    def ats_improvement(self) -> float:
        return round(float(self.ats_after) - float(self.ats_before), 1)

    def to_dict(self) -> Dict[str, Any]:
        payload = asdict(self)
        payload["ats_improvement"] = self.ats_improvement
        return payload


def filter_publishable_studies(
    studies: List[StudentCaseStudy],
    verified_only: bool = False,
) -> List[Dict[str, Any]]:
    """Return only consented case studies (optionally restricted to verified)."""
    published: List[Dict[str, Any]] = []
    for study in studies:
        if not study.consent_granted:
            continue
        if verified_only and not study.outcome_verified:
            continue
        published.append(study.to_dict())
    published.sort(key=lambda s: (-float(s["ats_improvement"]), -int(s["offers_count"])))
    return published


def build_testimonial_jsonld(study: StudentCaseStudy) -> str:
    """Emit schema.org JSON-LD Review markup for a consented testimonial."""
    payload = {
        "@context": "https://schema.org",
        "@type": "Review",
        "author": {"@type": "Person", "name": study.student_display_name},
        "reviewBody": study.quote,
        "itemReviewed": {
            "@type": "SoftwareApplication",
            "name": "AI Campus Placement Agent",
        },
    }
    return json.dumps(payload, indent=2)
