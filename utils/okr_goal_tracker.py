"""OKR-lite placement goal and key-result progress tracker helpers.

Models outcome goals with measurable key results (KRs), computes completion
percentages, and flags completed milestones.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List


@dataclass
class KeyResult:
    """Single measurable key result attached to a placement goal."""

    kr_id: str
    title: str
    target_value: float
    current_value: float = 0.0

    @property
    def progress_pct(self) -> float:
        target = max(1e-9, float(self.target_value))
        return round(min(100.0, max(0.0, (float(self.current_value) / target) * 100.0)), 1)

    @property
    def completed(self) -> bool:
        return self.current_value >= self.target_value

    def to_dict(self) -> Dict[str, Any]:
        payload = asdict(self)
        payload["progress_pct"] = self.progress_pct
        payload["completed"] = self.completed
        return payload


@dataclass
class PlacementGoal:
    """High-level placement objective containing one or more key results."""

    goal_id: str
    title: str
    key_results: List[KeyResult] = field(default_factory=list)

    def overall_progress_pct(self) -> float:
        if not self.key_results:
            return 0.0
        return round(sum(kr.progress_pct for kr in self.key_results) / len(self.key_results), 1)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "goal_id": self.goal_id,
            "title": self.title,
            "overall_progress_pct": self.overall_progress_pct(),
            "key_results": [kr.to_dict() for kr in self.key_results],
        }
