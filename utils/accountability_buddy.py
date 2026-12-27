"""Opt-in practice accountability buddy matching and check-in utilities.

Matches students by target role and college with privacy-bounded sharing
(streak and goals only), daily check-ins, and block/unmatch controls.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional, Set


@dataclass
class BuddyProfile:
    user_id: str
    display_name: str
    target_role: str
    college: str
    streak_days: int = 0
    daily_goal: str = ""
    opt_in: bool = True
    blocked_ids: Set[str] = field(default_factory=set)


@dataclass
class CheckIn:
    user_id: str
    completed_goal: bool
    note: str = ""
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


def compute_compatibility(a: BuddyProfile, b: BuddyProfile) -> int:
    """Return a compatibility score between two opt-in buddy profiles."""
    if a.user_id == b.user_id or not (a.opt_in and b.opt_in):
        return 0
    if b.user_id in a.blocked_ids or a.user_id in b.blocked_ids:
        return 0
    score = 0
    if a.target_role.strip().lower() == b.target_role.strip().lower():
        score += 60
    if a.college.strip().lower() == b.college.strip().lower():
        score += 40
    return score


def find_best_buddy(
    seeker: BuddyProfile,
    candidates: List[BuddyProfile],
) -> Optional[BuddyProfile]:
    """Select the highest-scoring compatible buddy for the seeker."""
    scored = [
        (compute_compatibility(seeker, c), c)
        for c in candidates
        if c.user_id != seeker.user_id
    ]
    scored = [(s, c) for s, c in scored if s > 0]
    if not scored:
        return None
    scored.sort(key=lambda item: (-item[0], -item[1].streak_days, item[1].user_id))
    return scored[0][1]


def build_privacy_safe_card(profile: BuddyProfile) -> Dict[str, object]:
    """Expose only streak and goal fields for privacy-bounded buddy sharing."""
    return {
        "user_id": profile.user_id,
        "display_name": profile.display_name,
        "streak_days": profile.streak_days,
        "daily_goal": profile.daily_goal,
    }


def record_daily_checkin(
    user_id: str,
    completed_goal: bool,
    note: str = "",
) -> CheckIn:
    """Record a buddy accountability daily check-in."""
    return CheckIn(
        user_id=user_id,
        completed_goal=bool(completed_goal),
        note=note.strip(),
    )
