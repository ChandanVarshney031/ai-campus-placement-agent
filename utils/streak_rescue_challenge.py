"""Streak-rescue mechanic allowing recovery via targeted micro-challenges."""
from __future__ import annotations

from typing import Dict


def can_rescue_streak(missed_days: int, rescues_used_this_month: int, max_rescues: int = 2) -> Dict[str, object]:
    eligible = missed_days == 1 and rescues_used_this_month < max_rescues
    return {
        "eligible": eligible,
        "missed_days": missed_days,
        "rescues_remaining": max(0, max_rescues - rescues_used_this_month),
        "requirement": "Complete 2 practice questions within 24 hours" if eligible else "Not eligible for streak rescue",
    }
