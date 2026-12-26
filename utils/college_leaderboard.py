"""Opt-in college leaderboard utilities with k-anonymity floor protection.

Ranks students within their institution and batch by drill score and streak,
hiding boards when participant count is below the configured threshold.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


@dataclass(frozen=True)
class LeaderboardEntry:
    user_id: str
    display_name: str
    college: str
    drill_type: str
    score: float
    streak_days: int
    opt_in: bool = True


def build_college_leaderboard(
    entries: List[LeaderboardEntry],
    college: str,
    drill_type: str,
    min_participants: int = 5,
    limit: int = 20,
) -> Dict[str, object]:
    """Return ranked opt-in leaderboard for a college or hide if below k-floor."""
    c_key = college.strip().lower()
    d_key = drill_type.strip().lower()
    eligible = [
        e
        for e in entries
        if e.opt_in
        and e.college.strip().lower() == c_key
        and e.drill_type.strip().lower() == d_key
    ]
    if len(eligible) < max(1, min_participants):
        return {
            "college": college,
            "drill_type": drill_type,
            "visible": False,
            "participants": len(eligible),
            "min_participants": min_participants,
            "rankings": [],
        }

    eligible.sort(key=lambda e: (-e.score, -e.streak_days, e.user_id))
    rankings = [
        {
            "rank": idx + 1,
            "display_name": e.display_name,
            "score": round(float(e.score), 2),
            "streak_days": e.streak_days,
        }
        for idx, e in enumerate(eligible[: max(1, limit)])
    ]
    return {
        "college": college,
        "drill_type": drill_type,
        "visible": True,
        "participants": len(eligible),
        "rankings": rankings,
    }
