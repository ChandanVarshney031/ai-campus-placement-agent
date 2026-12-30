"""Mentor-mentee matching engine scoring goal and domain alignment."""
from __future__ import annotations

from typing import Dict, List, Set


def match_mentor(
    mentee_goals: Set[str],
    mentors: List[Dict[str, object]],
) -> List[Dict[str, object]]:
    goals = {g.lower() for g in mentee_goals}
    ranked: List[Dict[str, object]] = []
    for mentor in mentors:
        expertise = {str(e).lower() for e in (mentor.get("expertise") or ())}
        overlap = sorted(goals & expertise)
        if overlap:
            ranked.append({
                "mentor_id": mentor.get("mentor_id"),
                "matched_goals": overlap,
                "score": len(overlap),
            })
    ranked.sort(key=lambda r: (-int(r["score"]), str(r["mentor_id"])))
    return ranked
