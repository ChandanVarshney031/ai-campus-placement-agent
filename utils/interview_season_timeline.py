"""Interview season mode timeline aggregator for upcoming campus drives.

Sorts upcoming drives chronologically and calculates days remaining for each.
"""

from __future__ import annotations

from datetime import date
from typing import Dict, List


def build_season_timeline(
    drives: List[Dict[str, str]],
    today: date | None = None,
) -> List[Dict[str, object]]:
    """Return drives sorted by date with days_remaining annotations."""
    ref = today or date.today()
    timeline: List[Dict[str, object]] = []
    for d in drives:
        drive_date_str = str(d.get("date", "")).strip()
        try:
            dt = date.fromisoformat(drive_date_str)
            days_left = (dt - ref).days
        except ValueError:
            continue
        timeline.append(
            {
                "company": str(d.get("company", "")).strip(),
                "role": str(d.get("role", "")).strip(),
                "date": drive_date_str,
                "days_left": days_left,
            }
        )
    timeline.sort(key=lambda item: (item["date"], item["company"]))
    return timeline
