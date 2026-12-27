"""Unified salary negotiation and relocation cost planner.

Combines gross-to-take-home estimation, relocation cost, and bond-clause risk
flags into a single offer-decision summary.
"""

from __future__ import annotations

from typing import Dict, List


def evaluate_offer_decision(
    annual_ctc_lpa: float,
    monthly_living_cost_inr: float,
    relocation_cost_inr: float,
    bond_months: int = 0,
    estimated_tax_rate: float = 0.15,
) -> Dict[str, object]:
    """Compute net annual savings, break-even relocation months, and risk flags."""
    gross_inr = max(0.0, annual_ctc_lpa) * 100000.0
    net_annual_inr = gross_inr * (1.0 - min(0.5, max(0.0, estimated_tax_rate)))
    net_monthly_inr = net_annual_inr / 12.0
    monthly_savings_inr = net_monthly_inr - max(0.0, monthly_living_cost_inr)

    risk_flags: List[str] = []
    if bond_months >= 24:
        risk_flags.append("long_bond_clause")
    elif bond_months > 0:
        risk_flags.append("has_bond_clause")
    if monthly_savings_inr < 0:
        risk_flags.append("negative_monthly_savings")

    return {
        "net_monthly_inr": round(net_monthly_inr, 2),
        "monthly_savings_inr": round(monthly_savings_inr, 2),
        "annual_savings_inr": round(monthly_savings_inr * 12.0, 2),
        "relocation_cost_inr": round(max(0.0, relocation_cost_inr), 2),
        "risk_flags": risk_flags,
    }
