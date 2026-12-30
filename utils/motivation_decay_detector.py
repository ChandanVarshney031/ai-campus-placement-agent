"""Motivation-decay detector producing re-engagement nudges."""
from __future__ import annotations

from typing import Dict


def detect_motivation_decay(days_inactive: int, recent_completion_rate: float) -> Dict[str, object]:
    inactive = max(0, days_inactive)
    rate = max(0.0, min(1.0, recent_completion_rate))
    decaying = inactive >= 3 or rate < 0.4
    nudge = (
        "Start with one 5-minute micro-drill today to rebuild momentum."
        if decaying
        else "Great consistency — keep your current pace!"
    )
    return {"decay_detected": decaying, "days_inactive": inactive, "completion_rate": round(rate, 2), "nudge": nudge}
