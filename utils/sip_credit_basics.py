"""SIP future-value estimator and credit-score utilization helper."""
from __future__ import annotations

from typing import Dict


def estimate_sip_value(monthly_amount: float, annual_return_pct: float, years: int) -> Dict[str, float]:
    n = max(1, years * 12)
    r = max(0.0, annual_return_pct) / (12.0 * 100.0)
    invested = monthly_amount * n
    if r == 0:
        fv = invested
    else:
        fv = monthly_amount * (((1.0 + r) ** n - 1.0) / r) * (1.0 + r)
    return {
        "invested": round(invested, 2),
        "estimated_value": round(fv, 2),
        "estimated_gain": round(fv - invested, 2),
    }


def credit_utilization_pct(balance: float, limit: float) -> float:
    if limit <= 0:
        return 100.0
    return round((max(0.0, balance) / limit) * 100.0, 2)
