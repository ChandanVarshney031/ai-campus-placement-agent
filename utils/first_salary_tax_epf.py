"""First-salary EPF deduction and basic annual tax estimator helpers."""
from __future__ import annotations

from typing import Dict


def estimate_monthly_epf(basic_salary_monthly: float, rate_pct: float = 12.0) -> Dict[str, float]:
    basic = max(0.0, basic_salary_monthly)
    employee = round(basic * (rate_pct / 100.0), 2)
    employer = employee
    return {
        "basic_salary_monthly": basic,
        "employee_epf": employee,
        "employer_epf": employer,
        "total_epf_contribution": round(employee + employer, 2),
    }
