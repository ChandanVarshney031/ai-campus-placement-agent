"""Chaos game-day drill tracking and MTTD/MTTR calculation utilities.

Provides structured records for quarterly failover exercises covering LLM
provider outages, database failovers, and storage degradation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


@dataclass(frozen=True)
class GameDayDrill:
    drill_id: str
    dependency: str
    scenario: str
    mttd_minutes: float
    mttr_minutes: float
    passed: bool
    follow_up_notes: str = ""


def summarize_game_day(drills: List[GameDayDrill]) -> Dict[str, object]:
    """Summarize average MTTD, MTTR, and pass rate for a game-day cycle."""
    if not drills:
        return {
            "total_drills": 0,
            "passed": 0,
            "pass_rate": 0.0,
            "avg_mttd_minutes": 0.0,
            "avg_mttr_minutes": 0.0,
        }
    total = len(drills)
    passed = sum(1 for d in drills if d.passed)
    avg_mttd = sum(d.mttd_minutes for d in drills) / total
    avg_mttr = sum(d.mttr_minutes for d in drills) / total
    return {
        "total_drills": total,
        "passed": passed,
        "pass_rate": round(passed / total, 2),
        "avg_mttd_minutes": round(avg_mttd, 2),
        "avg_mttr_minutes": round(avg_mttr, 2),
    }
