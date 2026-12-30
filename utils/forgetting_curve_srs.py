"""Spaced-repetition scheduler with forgetting-curve calibration."""
from __future__ import annotations

import math
from typing import Dict


def retention_probability(days_elapsed: float, memory_strength: float) -> float:
    if memory_strength <= 0:
        return 0.0
    if days_elapsed <= 0:
        return 1.0
    return round(math.exp(-days_elapsed / memory_strength), 4)


def next_interval_days(current_strength: float, recalled: bool, target_retention: float = 0.85) -> Dict[str, float]:
    r_target = max(0.5, min(0.98, target_retention))
    new_strength = max(1.0, current_strength * (1.8 if recalled else 0.5))
    interval = max(0.5, -new_strength * math.log(r_target))
    return {"new_strength": round(new_strength, 2), "next_interval_days": round(interval, 2)}
