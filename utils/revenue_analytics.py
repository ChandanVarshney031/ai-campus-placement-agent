"""SaaS revenue analytics calculations (MRR, ARR, churn, and conversion).

Computes admin-only financial KPIs from subscription counts and revenue events.
"""

from __future__ import annotations

from typing import Dict


def compute_saas_metrics(
    monthly_recurring_revenue: float,
    active_subscribers: int,
    churned_this_month: int,
    trials_started: int,
    trials_converted: int,
) -> Dict[str, float]:
    """Calculate core SaaS revenue and retention metrics."""
    mrr = max(0.0, float(monthly_recurring_revenue))
    arr = mrr * 12.0
    active = max(0, int(active_subscribers))
    churn_rate = (max(0, int(churned_this_month)) / active * 100.0) if active > 0 else 0.0
    conv_rate = (max(0, int(trials_converted)) / max(1, int(trials_started)) * 100.0) if trials_started > 0 else 0.0
    return {
        "mrr": round(mrr, 2),
        "arr": round(arr, 2),
        "churn_rate_pct": round(churn_rate, 2),
        "trial_conversion_pct": round(conv_rate, 2),
    }
