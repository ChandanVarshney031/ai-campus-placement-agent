"""Seasonal ranking system with soft season-reset mechanics."""
from __future__ import annotations

from typing import Dict


def tier_for_points(points: int) -> str:
    if points >= 2000:
        return "diamond"
    if points >= 1200:
        return "platinum"
    if points >= 700:
        return "gold"
    if points >= 300:
        return "silver"
    return "bronze"


def soft_reset_points(current_points: int, retain_ratio: float = 0.5) -> Dict[str, object]:
    ratio = max(0.0, min(1.0, retain_ratio))
    new_points = int(round(max(0, current_points) * ratio))
    return {
        "previous_points": current_points,
        "previous_tier": tier_for_points(current_points),
        "new_points": new_points,
        "new_tier": tier_for_points(new_points),
    }
