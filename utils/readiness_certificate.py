"""Pre-placement readiness certificate scoring and verification helpers.

Combines resume, practice, and mock-interview scores using a documented
weighted formula to issue college co-branded readiness certificates.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
from typing import Dict, Optional


READINESS_WEIGHTS: Dict[str, float] = {
    "resume_score": 0.30,
    "practice_score": 0.35,
    "mock_interview_score": 0.35,
}

DEFAULT_PASSING_SCORE = 70.0


@dataclass(frozen=True)
class ReadinessCertificate:
    certificate_id: str
    student_name: str
    college_name: str
    composite_score: float
    tier: str
    issued_at: str
    verification_hash: str
    linkedin_url: str


def compute_composite_readiness(
    resume_score: float,
    practice_score: float,
    mock_interview_score: float,
) -> float:
    """Compute weighted pre-placement readiness score on a 0-100 scale."""
    clamped_resume = min(100.0, max(0.0, float(resume_score)))
    clamped_practice = min(100.0, max(0.0, float(practice_score)))
    clamped_mock = min(100.0, max(0.0, float(mock_interview_score)))
    score = (
        clamped_resume * READINESS_WEIGHTS["resume_score"]
        + clamped_practice * READINESS_WEIGHTS["practice_score"]
        + clamped_mock * READINESS_WEIGHTS["mock_interview_score"]
    )
    return round(score, 2)


def classify_readiness_tier(score: float) -> str:
    """Map composite readiness score to a certificate tier."""
    if score >= 85.0:
        return "Distinction"
    if score >= 75.0:
        return "Proficient"
    if score >= DEFAULT_PASSING_SCORE:
        return "Placement Ready"
    return "In Progress"


def issue_readiness_certificate(
    student_name: str,
    college_name: str,
    resume_score: float,
    practice_score: float,
    mock_interview_score: float,
    passing_score: float = DEFAULT_PASSING_SCORE,
) -> Optional[ReadinessCertificate]:
    """Issue a co-branded readiness certificate if the student meets criteria."""
    composite = compute_composite_readiness(
        resume_score, practice_score, mock_interview_score
    )
    if composite < passing_score:
        return None

    issued_at = datetime.now(timezone.utc).isoformat()
    payload = f"{student_name}|{college_name}|{composite}|{issued_at}"
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    cert_id = f"PRC-{digest[:10].upper()}"
    linkedin_url = (
        "https://www.linkedin.com/profile/add?startTask=CERTIFICATION_NAME"
        f"&name=Placement+Ready+({college_name.replace(' ', '+')})"
        f"&certId={cert_id}"
    )
    return ReadinessCertificate(
        certificate_id=cert_id,
        student_name=student_name.strip(),
        college_name=college_name.strip(),
        composite_score=composite,
        tier=classify_readiness_tier(composite),
        issued_at=issued_at,
        verification_hash=digest,
        linkedin_url=linkedin_url,
    )
