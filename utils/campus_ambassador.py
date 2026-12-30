"""Campus ambassador program management, tiering, and leaderboard helpers.

Manages ambassador referral codes, attribution tracking, reward tier rules,
and college-level ambassador leaderboards.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
from typing import Any, Dict, List


AMBASSADOR_TIERS: List[Dict[str, Any]] = [
    {"tier": "Bronze Ambassador", "min_signups": 3, "rewards": ["Extended Mock Interview Quota"]},
    {"tier": "Silver Ambassador", "min_signups": 10, "rewards": ["Extended Mock Quota", "Verified Campus Badge"]},
    {"tier": "Gold Ambassador", "min_signups": 25, "rewards": ["Priority Features", "Certificate of Leadership"]},
]


@dataclass(frozen=True)
class AmbassadorProfile:
    """Represents a student participating in the campus ambassador program."""

    user_id: str
    display_name: str
    college: str
    referral_code: str
    signups_driven: int = 0
    active_referrals: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def generate_ambassador_code(user_id: str, college: str) -> str:
    """Generate a deterministic referral code tied to a student and college."""
    prefix = "".join(ch for ch in college.upper() if ch.isalnum())[:3] or "AMP"
    digest = hashlib.sha256(f"{user_id}:{college}".encode("utf-8")).hexdigest()[:6].upper()
    return f"{prefix}-{digest}"


def evaluate_ambassador_tier(signups_driven: int) -> Dict[str, Any]:
    """Map total attributed signups to the ambassador tier and rewards."""
    count = max(0, int(signups_driven))
    current_tier = "Starter"
    rewards: List[str] = []
    next_threshold = AMBASSADOR_TIERS[0]["min_signups"]

    for idx, spec in enumerate(AMBASSADOR_TIERS):
        if count >= int(spec["min_signups"]):
            current_tier = str(spec["tier"])
            rewards = list(spec["rewards"])
            if idx + 1 < len(AMBASSADOR_TIERS):
                next_threshold = int(AMBASSADOR_TIERS[idx + 1]["min_signups"])
            else:
                next_threshold = 0
        else:
            break

    return {
        "signups_driven": count,
        "tier": current_tier,
        "rewards": rewards,
        "signups_to_next_tier": max(0, next_threshold - count) if next_threshold else 0,
    }


def build_ambassador_leaderboard(
    ambassadors: List[AmbassadorProfile],
    college: str | None = None,
    limit: int = 10,
) -> List[Dict[str, Any]]:
    """Build a ranked ambassador leaderboard optionally filtered by college."""
    c_filter = college.strip().lower() if college else ""
    eligible = [
        a for a in ambassadors if not c_filter or a.college.strip().lower() == c_filter
    ]
    eligible.sort(key=lambda a: (-a.signups_driven, -a.active_referrals, a.user_id))
    rows: List[Dict[str, Any]] = []
    for idx, amb in enumerate(eligible[: max(1, limit)]):
        tier_info = evaluate_ambassador_tier(amb.signups_driven)
        rows.append(
            {
                "rank": idx + 1,
                "display_name": amb.display_name,
                "college": amb.college,
                "referral_code": amb.referral_code,
                "signups_driven": amb.signups_driven,
                "tier": tier_info["tier"],
            }
        )
    return rows
