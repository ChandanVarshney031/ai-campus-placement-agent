"""Institutional team/cohort seat pool licensing and assignment helpers.

Tracks purchased seat pools, student assignments, available seats, and
revocation for B2B college/training-institute plans.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Set


@dataclass
class SeatPool:
    """Represents a pool of licensed institutional seats."""

    org_id: str
    total_seats: int
    assigned_users: Set[str] = field(default_factory=set)

    @property
    def available_seats(self) -> int:
        return max(0, int(self.total_seats) - len(self.assigned_users))

    def assign(self, user_id: str) -> Dict[str, Any]:
        uid = user_id.strip()
        if not uid:
            return {"ok": False, "reason": "invalid_user"}
        if uid in self.assigned_users:
            return {"ok": True, "reason": "already_assigned"}
        if self.available_seats <= 0:
            return {"ok": False, "reason": "no_seats_available"}
        self.assigned_users.add(uid)
        return {"ok": True, "available_seats": self.available_seats}

    def revoke(self, user_id: str) -> bool:
        uid = user_id.strip()
        if uid in self.assigned_users:
            self.assigned_users.remove(uid)
            return True
        return False

    def summary(self) -> Dict[str, Any]:
        return {
            "org_id": self.org_id,
            "total_seats": self.total_seats,
            "assigned_count": len(self.assigned_users),
            "available_seats": self.available_seats,
        }
