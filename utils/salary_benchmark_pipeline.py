"""Salary-benchmark data pipeline for validating and normalizing public comp bands.

Validates imported compensation band records, enforces source attribution,
checks freshness SLA age, and normalizes currency/LPA bands.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date
from typing import Any, Dict, List


@dataclass(frozen=True)
class SalaryBandRecord:
    """Single imported public compensation band with provenance metadata."""

    company: str
    role: str
    location: str
    min_lpa: float
    max_lpa: float
    source: str
    as_of_date: str  # YYYY-MM-DD

    def validate(self) -> List[str]:
        errors: List[str] = []
        if not self.company.strip():
            errors.append("company is required.")
        if not self.role.strip():
            errors.append("role is required.")
        if not self.source.strip():
            errors.append("source attribution is required.")
        if self.min_lpa < 0 or self.max_lpa < self.min_lpa:
            errors.append("max_lpa must be >= min_lpa >= 0.")
        try:
            date.fromisoformat(self.as_of_date.strip())
        except ValueError:
            errors.append("as_of_date must be a valid YYYY-MM-DD date.")
        return errors

    def to_dict(self) -> Dict[str, Any]:
        payload = asdict(self)
        payload["midpoint_lpa"] = round((self.min_lpa + self.max_lpa) / 2.0, 2)
        return payload


def check_freshness_sla(
    records: List[SalaryBandRecord],
    max_age_days: int = 180,
    today: date | None = None,
) -> Dict[str, Any]:
    """Identify salary band records exceeding the configured freshness SLA."""
    ref = today or date.today()
    stale: List[Dict[str, Any]] = []
    for rec in records:
        try:
            age = (ref - date.fromisoformat(rec.as_of_date.strip())).days
        except ValueError:
            age = 9999
        if age > int(max_age_days):
            stale.append({"company": rec.company, "role": rec.role, "age_days": age})
    return {
        "total_records": len(records),
        "stale_count": len(stale),
        "within_sla": len(stale) == 0,
        "stale_records": stale,
    }
