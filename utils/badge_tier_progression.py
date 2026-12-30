"""Badge-tier progression system with unlock requirement evaluation."""
from __future__ import annotations

from typing import Dict, List


TIER_THRESHOLDS: List[tuple[str, int]] = [
    ("bronze", 10),
    ("silver", 30),
    ("gold", 75),
    ("platinum", 150),
]


def evaluate_badge_tier(progress: int) -> Dict[str, object]:
    current_tier = "none"
    next_tier = "bronze"
    next_target = 10
    for idx, (tier, threshold) in enumerate(TIER_THRESHOLDS):
        if progress >= threshold:
            current_tier = tier
            if idx + 1 < len(TIER_THRESHOLDS):
                next_tier, next_target = TIER_THRESHOLDS[idx + 1]
            else:
                next_tier, next_target = "max", threshold
    return {
        "progress": progress,
        "current_tier": current_tier,
        "next_tier": next_tier,
        "remaining": max(0, next_target - progress),
    }
