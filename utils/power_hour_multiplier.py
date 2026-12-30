"""Power-hour focused-practice mode with streak multiplier XP calculation."""
from __future__ import annotations

from typing import Dict


def calculate_power_hour_xp(base_xp: int, minutes: int, streak_days: int = 0) -> Dict[str, object]:
    multiplier = 1.5 if minutes >= 60 else 1.0
    if streak_days >= 7:
        multiplier += 0.25
    total_xp = int(round(max(0, base_xp) * multiplier))
    return {
        "base_xp": max(0, base_xp),
        "minutes": max(0, minutes),
        "multiplier": round(multiplier, 2),
        "total_xp": total_xp,
    }
