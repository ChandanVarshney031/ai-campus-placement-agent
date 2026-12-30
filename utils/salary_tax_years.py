"""Financial-year-aware salary tax assumptions and take-home estimator.

Tracks explicit financial-year (FY) tax slabs, standard deductions, and cess
assumptions so users always know which tax year an estimate applies to.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Tuple


@dataclass(frozen=True)
class TaxYearAssumptions:
    """Explicit tax calculation assumptions for one Indian financial year."""

    financial_year: str
    regime: str
    standard_deduction_inr: float
    cess_rate: float
    slabs: Tuple[Tuple[float, float], ...]  # (upper_limit_inr, rate)
    notes: str = ""

    def to_dict(self) -> Dict[str, Any]:
        payload = asdict(self)
        payload["slabs"] = [
            {"up_to_inr": limit if limit != float("inf") else None, "rate": rate}
            for limit, rate in self.slabs
        ]
        return payload


SUPPORTED_TAX_YEARS: Dict[str, TaxYearAssumptions] = {
    "FY2024-25": TaxYearAssumptions(
        financial_year="FY2024-25",
        regime="new",
        standard_deduction_inr=75000.0,
        cess_rate=0.04,
        slabs=(
            (300000.0, 0.00),
            (700000.0, 0.05),
            (1000000.0, 0.10),
            (1200000.0, 0.15),
            (1500000.0, 0.20),
            (float("inf"), 0.30),
        ),
        notes="New regime slabs with Rs. 75,000 standard deduction and 4% cess.",
    ),
    "FY2025-26": TaxYearAssumptions(
        financial_year="FY2025-26",
        regime="new",
        standard_deduction_inr=75000.0,
        cess_rate=0.04,
        slabs=(
            (400000.0, 0.00),
            (800000.0, 0.05),
            (1200000.0, 0.10),
            (1600000.0, 0.15),
            (2000000.0, 0.20),
            (2400000.0, 0.25),
            (float("inf"), 0.30),
        ),
        notes="Updated FY2025-26 new regime slabs with Rs. 75,000 standard deduction and 4% cess.",
    ),
}


def list_supported_tax_years() -> List[str]:
    """Return all supported financial year keys in chronological order."""
    return sorted(SUPPORTED_TAX_YEARS.keys())


def estimate_annual_tax(
    annual_gross_inr: float,
    financial_year: str = "FY2025-26",
) -> Dict[str, Any]:
    """Estimate annual income tax and net take-home using explicit FY assumptions."""
    fy_key = financial_year.strip().upper()
    if fy_key not in SUPPORTED_TAX_YEARS:
        raise ValueError(
            f"Unsupported financial_year '{financial_year}'. "
            f"Supported: {', '.join(list_supported_tax_years())}"
        )
    assumptions = SUPPORTED_TAX_YEARS[fy_key]
    gross = max(0.0, float(annual_gross_inr))
    taxable = max(0.0, gross - assumptions.standard_deduction_inr)

    base_tax = 0.0
    prev_limit = 0.0
    for upper, rate in assumptions.slabs:
        if taxable <= prev_limit:
            break
        band_income = min(taxable, upper) - prev_limit
        base_tax += band_income * rate
        prev_limit = upper

    cess = base_tax * assumptions.cess_rate
    total_tax = round(base_tax + cess, 2)
    net_annual = round(max(0.0, gross - total_tax), 2)

    return {
        "financial_year": assumptions.financial_year,
        "regime": assumptions.regime,
        "annual_gross_inr": round(gross, 2),
        "taxable_income_inr": round(taxable, 2),
        "total_tax_inr": total_tax,
        "net_annual_inr": net_annual,
        "net_monthly_inr": round(net_annual / 12.0, 2),
        "assumptions": assumptions.to_dict(),
    }
