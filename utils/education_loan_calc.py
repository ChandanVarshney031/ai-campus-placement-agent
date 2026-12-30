"""Education-loan EMI and total-interest calculator."""
from __future__ import annotations

from typing import Dict


def calculate_education_loan_emi(principal: float, annual_rate_pct: float, tenure_months: int) -> Dict[str, float]:
    n = max(1, tenure_months)
    r = max(0.0, annual_rate_pct) / (12.0 * 100.0)
    if r == 0:
        emi = principal / n
    else:
        factor = (1.0 + r) ** n
        emi = principal * r * factor / (factor - 1.0)
    total_payment = emi * n
    return {
        "principal": round(principal, 2),
        "emi": round(emi, 2),
        "total_payment": round(total_payment, 2),
        "total_interest": round(total_payment - principal, 2),
    }
