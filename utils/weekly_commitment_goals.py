"""Weekly-commitment generator decomposing high-level goals into daily tasks."""
from __future__ import annotations

from typing import Dict, List


def decompose_weekly_goal(goal_title: str, target_units: int, days: int = 5) -> Dict[str, object]:
    safe_days = max(1, min(7, days))
    total = max(1, target_units)
    base, rem = divmod(total, safe_days)
    schedule: List[Dict[str, object]] = [
        {"day": idx + 1, "units": base + (1 if idx < rem else 0)}
        for idx in range(safe_days)
    ]
    return {"goal": goal_title.strip(), "total_units": total, "daily_plan": schedule}
