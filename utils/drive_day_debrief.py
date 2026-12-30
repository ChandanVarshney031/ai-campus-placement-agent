"""Day-of quick debrief form builder for campus placement drives."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass
class DriveDebrief:
    company: str
    role: str
    rounds_completed: int
    confidence_rating: int  # 1-5
    highlights: List[str] = field(default_factory=list)
    weak_spots: List[str] = field(default_factory=list)

    def to_summary(self) -> Dict[str, object]:
        rating = max(1, min(5, self.confidence_rating))
        return {
            "company": self.company,
            "role": self.role,
            "rounds_completed": max(0, self.rounds_completed),
            "confidence_rating": rating,
            "highlights": list(self.highlights),
            "weak_spots": list(self.weak_spots),
            "recommended_next_step": "Review weak spots and practice follow-up rounds" if rating <= 3 else "Send thank-you note and prep for next stage",
        }
