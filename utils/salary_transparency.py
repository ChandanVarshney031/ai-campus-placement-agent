"""Crowdsourced salary transparency aggregation with verification badges.

Aggregates anonymized offer submissions by company and role while enforcing
privacy-preserving minimum cohort sizes.
"""

from __future__ import annotations

from dataclasses import dataclass
from statistics import median
from typing import Dict, List


@dataclass(frozen=True)
class SalarySubmission:
    company: str
    role: str
    experience_years: int
    total_ctc_lpa: float
    verified: bool = False


def aggregate_salaries(
    submissions: List[SalarySubmission],
    company: str,
    role: str,
    min_cohort: int = 3,
) -> Dict[str, object]:
    """Compute median and range CTC stats with k-anonymity floor protection."""
    c_key = company.strip().lower()
    r_key = role.strip().lower()
    matching = [
        s
        for s in submissions
        if s.company.strip().lower() == c_key and s.role.strip().lower() == r_key
    ]
    if len(matching) < max(1, min_cohort):
        return {
            "company": company,
            "role": role,
            "sufficient_data": False,
            "sample_size": len(matching),
            "min_cohort": min_cohort,
        }

    values = sorted(float(s.total_ctc_lpa) for s in matching)
    verified_count = sum(1 for s in matching if s.verified)
    return {
        "company": company,
        "role": role,
        "sufficient_data": True,
        "sample_size": len(values),
        "verified_count": verified_count,
        "min_ctc_lpa": round(values[0], 2),
        "median_ctc_lpa": round(float(median(values)), 2),
        "max_ctc_lpa": round(values[-1], 2),
    }
