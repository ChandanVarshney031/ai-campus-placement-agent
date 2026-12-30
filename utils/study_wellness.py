"""Study-wellness suite helpers (20-20-20 eye breaks and sleep planner).

Provides opt-in wellness reminder intervals and exam-week sleep schedules.
"""

from __future__ import annotations

from typing import Any, Dict


def build_sleep_plan(wake_hour_24: int, target_sleep_hours: float = 7.5) -> Dict[str, Any]:
    """Calculate recommended bedtime for a target wake-up hour and sleep duration."""
    wake = int(wake_hour_24) % 24
    hours = min(10.0, max(5.0, float(target_sleep_hours)))
    bedtime = (wake - int(round(hours))) % 24
    return {
        "wake_hour_24": wake,
        "target_sleep_hours": hours,
        "recommended_bedtime_hour_24": bedtime,
        "eye_break_rule": "20-20-20: Every 20 min, look 20 ft away for 20 sec.",
    }
