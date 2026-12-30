"""Beta-cohort framework with per-cohort feature flags and feedback capture."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Set


@dataclass
class BetaCohort:
    name: str
    flags: Set[str] = field(default_factory=set)
    members: Set[str] = field(default_factory=set)


@dataclass
class CohortFeedback:
    user_id: str
    cohort: str
    rating: int
    comment: str
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class BetaCohortManager:
    def __init__(self) -> None:
        self._cohorts: Dict[str, BetaCohort] = {}
        self._feedback: List[CohortFeedback] = []

    def register_cohort(self, name: str, flags: Set[str] | None = None) -> BetaCohort:
        cohort = BetaCohort(name=name, flags=set(flags or ()))
        self._cohorts[name] = cohort
        return cohort

    def enroll(self, cohort_name: str, user_id: str) -> None:
        if cohort_name not in self._cohorts:
            raise KeyError(f"Unknown cohort: {cohort_name}")
        self._cohorts[cohort_name].members.add(user_id)

    def is_enabled(self, user_id: str, flag: str) -> bool:
        return any(
            user_id in cohort.members and flag in cohort.flags
            for cohort in self._cohorts.values()
        )

    def record_feedback(self, user_id: str, cohort_name: str, rating: int, comment: str) -> CohortFeedback:
        if not 1 <= rating <= 5:
            raise ValueError("rating must be between 1 and 5")
        entry = CohortFeedback(user_id=user_id, cohort=cohort_name, rating=rating, comment=comment.strip())
        self._feedback.append(entry)
        return entry

    def average_rating(self, cohort_name: str) -> float:
        entries = [f.rating for f in self._feedback if f.cohort == cohort_name]
        return round(sum(entries) / len(entries), 2) if entries else 0.0
