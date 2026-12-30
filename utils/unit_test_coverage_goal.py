"""Unit-testing coverage goal evaluator."""
from __future__ import annotations

from typing import Dict


def evaluate_coverage(covered_lines: int, total_lines: int, goal_pct: float = 80.0) -> Dict[str, object]:
    if total_lines <= 0:
        return {"coverage_pct": 100.0, "goal_pct": goal_pct, "met_goal": True}
    pct = round((max(0, covered_lines) / total_lines) * 100.0, 2)
    return {"coverage_pct": pct, "goal_pct": goal_pct, "met_goal": pct >= goal_pct}
