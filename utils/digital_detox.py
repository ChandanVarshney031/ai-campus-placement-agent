"""Digital detox challenge tracker paired with study goals.

Tracks duration, daily self-reported completion, and badge reward unlocks.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List


@dataclass
class DetoxChallenge:
    """Represents an opt-in digital detox challenge."""

    challenge_id: str
    title: str
    target_days: int
    completed_days: List[str] = field(default_factory=list)
    partner_id: str = ""

    @property
    def progress_pct(self) -> float:
        goal = max(1, int(self.target_days))
        return round(min(100.0, (len(set(self.completed_days)) / goal) * 100.0), 1)

    @property
    def badge_unlocked(self) -> bool:
        return len(set(self.completed_days)) >= max(1, int(self.target_days))

    def log_day(self, iso_date: str) -> None:
        clean = iso_date.strip()
        if clean and clean not in self.completed_days:
            self.completed_days.append(clean)

    def to_dict(self) -> Dict[str, Any]:
        payload = asdict(self)
        payload["progress_pct"] = self.progress_pct
        payload["badge_unlocked"] = self.badge_unlocked
        return payload
