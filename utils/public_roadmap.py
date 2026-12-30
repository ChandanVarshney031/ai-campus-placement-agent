"""Public product roadmap and feature-request voting board helpers.

Manages now/next/later roadmap items, one-vote-per-user tracking, status
transitions (under_review -> planned -> shipped), and ranking by vote count.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Set


VALID_STATUSES = ("under_review", "planned", "in_progress", "shipped")


@dataclass
class RoadmapItem:
    """Single item on the public product roadmap / voting board."""

    item_id: str
    title: str
    description: str
    horizon: str = "next"  # now, next, later
    status: str = "under_review"
    voters: Set[str] = field(default_factory=set)
    changelog_url: str = ""

    def toggle_vote(self, user_id: str) -> bool:
        """Toggle a user's vote (enforcing max 1 vote per user). Returns True if added."""
        uid = user_id.strip()
        if not uid:
            return False
        if uid in self.voters:
            self.voters.remove(uid)
            return False
        self.voters.add(uid)
        return True

    def transition(self, new_status: str, changelog_url: str = "") -> None:
        status = new_status.strip().lower()
        if status not in VALID_STATUSES:
            raise ValueError(f"Invalid roadmap status: {new_status}")
        self.status = status
        if changelog_url.strip():
            self.changelog_url = changelog_url.strip()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "item_id": self.item_id,
            "title": self.title,
            "description": self.description,
            "horizon": self.horizon,
            "status": self.status,
            "vote_count": len(self.voters),
            "changelog_url": self.changelog_url,
        }


def rank_roadmap_items(items: List[RoadmapItem], horizon: str = "") -> List[Dict[str, Any]]:
    """Return roadmap items optionally filtered by horizon, sorted by votes."""
    h_filter = horizon.strip().lower()
    matched = [i for i in items if not h_filter or i.horizon.lower() == h_filter]
    matched.sort(key=lambda i: (-len(i.voters), i.title.lower()))
    return [i.to_dict() for i in matched]
