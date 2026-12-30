"""Annual 'year-in-review' summary generator with milestone highlights."""
from __future__ import annotations

from typing import Dict, List


def build_year_in_review(
    year: int,
    sessions_completed: int,
    longest_streak: int,
    problems_solved: int,
    milestones: List[str] | None = None,
) -> Dict[str, object]:
    return {
        "year": year,
        "sessions_completed": max(0, sessions_completed),
        "longest_streak_days": max(0, longest_streak),
        "problems_solved": max(0, problems_solved),
        "milestones": list(milestones or ()),
        "headline": f"In {year}, you completed {sessions_completed} sessions and solved {problems_solved} problems!",
    }
