"""Accountability-pair matching and structured weekly check-in helpers."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Set, Tuple


@dataclass
class PartnerProfile:
    user_id: str
    target_role: str
    timezone_offset: int
    skills: Set[str] = field(default_factory=set)


@dataclass
class WeeklyCheckIn:
    pair_id: str
    week: str
    completed_goals: int
    planned_goals: int
    blockers: str = ""


def compatibility_score(a: PartnerProfile, b: PartnerProfile) -> float:
    score = 0.0
    if a.target_role.lower() == b.target_role.lower():
        score += 50.0
    tz_diff = abs(a.timezone_offset - b.timezone_offset)
    score += max(0.0, 25.0 - tz_diff * 5.0)
    union = a.skills | b.skills
    if union:
        score += 25.0 * (len(a.skills & b.skills) / len(union))
    return round(score, 2)


def match_pairs(profiles: List[PartnerProfile]) -> List[Tuple[str, str, float]]:
    unmatched = list(profiles)
    pairs: List[Tuple[str, str, float]] = []
    while len(unmatched) >= 2:
        current = unmatched.pop(0)
        best_idx = max(
            range(len(unmatched)),
            key=lambda i: compatibility_score(current, unmatched[i]),
        )
        partner = unmatched.pop(best_idx)
        pairs.append((current.user_id, partner.user_id, compatibility_score(current, partner)))
    return pairs


def summarize_checkin(checkin: WeeklyCheckIn) -> Dict[str, object]:
    rate = (
        round((checkin.completed_goals / checkin.planned_goals) * 100.0, 1)
        if checkin.planned_goals > 0
        else 0.0
    )
    return {
        "pair_id": checkin.pair_id,
        "week": checkin.week,
        "completion_rate_pct": rate,
        "has_blockers": bool(checkin.blockers.strip()),
    }
