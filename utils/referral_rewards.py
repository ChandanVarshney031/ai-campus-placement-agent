"""Dual-sided referral code generation and reward eligibility helpers.

Tracks referral counts and determines when bonus mock-interview credits unlock.
"""

from __future__ import annotations

import hashlib
from typing import Dict


def generate_referral_code(user_id: str) -> str:
    """Generate a deterministic short referral code for a user ID."""
    digest = hashlib.sha256(user_id.strip().encode("utf-8")).hexdigest()[:8].upper()
    return f"REF-{digest}"


def evaluate_referral_rewards(successful_referrals: int, threshold: int = 3) -> Dict[str, object]:
    """Compute dual-sided reward unlock status for a referrer."""
    count = max(0, int(successful_referrals))
    goal = max(1, int(threshold))
    unlocked = count >= goal
    return {
        "successful_referrals": count,
        "threshold": goal,
        "remaining": max(0, goal - count),
        "reward_unlocked": unlocked,
        "reward": "advanced_mock_interviews" if unlocked else None,
    }
