"""Pricing plan catalog and education-discount verification helpers.

Defines Free, Pro, and Institution plans (INR-denominated) and checks
eligible .edu / .ac.in academic email domains for student discounts.
"""

from __future__ import annotations

from typing import Any, Dict, List


PRICING_PLANS: List[Dict[str, Any]] = [
    {
        "plan_id": "free",
        "name": "Free",
        "monthly_inr": 0,
        "features": ["Resume ATS Analysis", "Basic Aptitude Drills", "Campus Job Board"],
    },
    {
        "plan_id": "pro",
        "name": "Pro",
        "monthly_inr": 299,
        "features": ["Unlimited Mock Interviews", "AI 6-Week Roadmaps", "Verified Certificates"],
    },
    {
        "plan_id": "institution",
        "name": "Institution",
        "monthly_inr": 99,
        "features": ["Cohort Dashboards", "TPO Question Studio", "Seat Pool Management"],
    },
]

EDU_DOMAIN_SUFFIXES = (".edu", ".edu.in", ".ac.in", ".ac.uk")


def is_education_email(email: str) -> bool:
    """Return True if an email address belongs to an eligible academic domain."""
    if "@" not in (email or ""):
        return False
    domain = email.rsplit("@", 1)[-1].strip().lower()
    return any(domain.endswith(suffix) for suffix in EDU_DOMAIN_SUFFIXES)


def apply_student_discount(monthly_inr: float, discount_pct: float = 50.0) -> float:
    """Return discounted monthly INR price clamped to non-negative values."""
    pct = min(100.0, max(0.0, float(discount_pct)))
    return round(max(0.0, float(monthly_inr)) * (1.0 - pct / 100.0), 2)
