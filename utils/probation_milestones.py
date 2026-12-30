"""Probation-period milestone tracker (30/60/90 day checkpoints)."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Dict, List


def build_probation_milestones(start_date: date, probation_days: int = 90) -> List[Dict[str, object]]:
    checkpoints = (
        (30, "Complete onboarding, dev setup, and first starter tasks"),
        (60, "Deliver a feature independently and gather mid-probation feedback"),
        (probation_days, "Probation review and confirmation milestone"),
    )
    return [
        {
            "day": day,
            "target_date": (start_date + timedelta(days=day)).isoformat(),
            "goal": goal,
        }
        for day, goal in checkpoints
    ]
