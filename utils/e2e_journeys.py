"""Critical E2E browser journey definitions and checklist helpers.

Lists the 5 core user journeys for Playwright verification against previews.
"""

from __future__ import annotations

from typing import Dict, List


CRITICAL_JOURNEYS: List[Dict[str, str]] = [
    {"id": "upload_analyze", "name": "Register -> Upload resume -> View ATS report"},
    {"id": "save_reanalyze", "name": "Save resume -> Re-analyze"},
    {"id": "roadmap_streak", "name": "Create roadmap -> Complete task -> Streak updates"},
    {"id": "mock_interview", "name": "Mock interview start -> Answer -> Score"},
    {"id": "tracker_export", "name": "Tracker add -> Stage change -> Export"},
]


def get_critical_journeys() -> List[Dict[str, str]]:
    """Return a copy of the 5 critical E2E journey definitions."""
    return [dict(j) for j in CRITICAL_JOURNEYS]
