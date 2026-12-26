"""Shareable skill-badge and milestone certificate helpers.

Issues signed verification tokens and LinkedIn add-to-profile URLs for
completed roadmaps and practice streaks.
"""

from __future__ import annotations

import hashlib
from typing import Dict


def issue_skill_badge(
    student_name: str,
    track_name: str,
    completion_pct: float,
    min_completion: float = 80.0,
) -> Dict[str, object]:
    """Issue a verifiable skill badge if the student meets the completion threshold."""
    pct = round(min(100.0, max(0.0, float(completion_pct))), 1)
    if pct < min_completion:
        return {"issued": False, "completion_pct": pct, "min_completion": min_completion}

    digest = hashlib.sha256(f"{student_name}|{track_name}|{pct}".encode("utf-8")).hexdigest()[:12].upper()
    badge_id = f"BADGE-{digest}"
    linkedin_url = (
        "https://www.linkedin.com/profile/add?startTask=CERTIFICATION_NAME"
        f"&name={track_name.replace(' ', '+')}&certId={badge_id}"
    )
    return {
        "issued": True,
        "badge_id": badge_id,
        "student_name": student_name.strip(),
        "track_name": track_name.strip(),
        "completion_pct": pct,
        "linkedin_url": linkedin_url,
    }
