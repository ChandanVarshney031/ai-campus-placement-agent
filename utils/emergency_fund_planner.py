"""Emergency-fund and monthly stipend-budget planner (50/30/20 rule)."""
from __future__ import annotations

from typing import Dict


def plan_stipend_budget(monthly_stipend: float, months_emergency_target: int = 6) -> Dict[str, float]:
    income = max(0.0, monthly_stipend)
    needs = round(income * 0.50, 2)
    wants = round(income * 0.30, 2)
    savings = round(income * 0.20, 2)
    emergency_target = round(needs * max(1, months_emergency_target), 2)
    return {
        "monthly_stipend": income,
        "needs_50": needs,
        "wants_30": wants,
        "savings_20": savings,
        "emergency_fund_target": emergency_target,
    }
