"""Mastery-badge showcase with shareable achievement metadata."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


@dataclass(frozen=True)
class MasteryBadge:
    badge_id: str
    title: str
    tier: str
    earned_on: str


def build_badge_showcase(user_id: str, badges: List[MasteryBadge]) -> Dict[str, object]:
    return {
        "user_id": user_id,
        "badge_count": len(badges),
        "badges": [
            {"id": b.badge_id, "title": b.title, "tier": b.tier, "earned_on": b.earned_on}
            for b in badges
        ],
        "share_text": f"{user_id} has earned {len(badges)} mastery badge(s)!",
    }
