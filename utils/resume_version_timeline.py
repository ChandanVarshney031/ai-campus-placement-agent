"""Immutable resume version timeline and linkage helper.

Tracks version numbers, ATS scores, and linked analyses/drives for a resume slot.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List


@dataclass(frozen=True)
class ResumeVersion:
    version_id: str
    slot_name: str
    ats_score: float
    linked_analysis_id: str = ""
    submitted_drive: str = ""
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


def build_version_timeline(versions: List[ResumeVersion]) -> List[Dict[str, object]]:
    """Return resume versions sorted chronologically with score deltas."""
    ordered = sorted(versions, key=lambda v: v.created_at)
    timeline: List[Dict[str, object]] = []
    prev_score: float | None = None
    for v in ordered:
        delta = round(v.ats_score - prev_score, 2) if prev_score is not None else 0.0
        timeline.append(
            {
                "version_id": v.version_id,
                "slot_name": v.slot_name,
                "ats_score": round(v.ats_score, 2),
                "score_delta": delta,
                "linked_analysis_id": v.linked_analysis_id,
                "submitted_drive": v.submitted_drive,
                "created_at": v.created_at,
            }
        )
        prev_score = v.ats_score
    return timeline
