"""Onboarding diagnostic segmenter for personalized dashboard surfaces.

Classifies students into fresher, lateral, or higher_studies segments and
returns recommended starter tools.
"""

from __future__ import annotations

from typing import Dict, List


SEGMENT_TOOLS: Dict[str, List[str]] = {
    "fresher": ["Resume Analyzer", "Aptitude Drills", "6-Week Roadmap", "Mock Interview"],
    "lateral": ["JD Tailoring", "Offer War Room", "System Design Prep", "Application Tracker"],
    "higher_studies": ["Higher Studies Paths", "SOP / Profile Review", "Research Portfolio"],
}


def classify_onboarding_segment(goal: str) -> Dict[str, object]:
    """Map an onboarding goal string to a user segment and recommended tools."""
    lower = goal.strip().lower()
    if any(k in lower for k in ("ms", "abroad", "mtech", "gate", "higher")):
        segment = "higher_studies"
    elif any(k in lower for k in ("switch", "lateral", "experienced")):
        segment = "lateral"
    else:
        segment = "fresher"
    return {
        "segment": segment,
        "recommended_tools": list(SEGMENT_TOOLS[segment]),
        "first_task": SEGMENT_TOOLS[segment][0],
    }
