"""SLO burn-rate alert calculation helpers for critical user flows.

Computes fast/slow burn-rate ratios from observed vs budgeted error rates.
"""

from __future__ import annotations

from typing import Any, Dict


def compute_burn_rate(
    target_slo_pct: float,
    observed_error_rate_pct: float,
    alert_threshold: float = 2.0,
) -> Dict[str, Any]:
    """Compute error-budget burn rate and alert trigger flag."""
    budget_error_pct = max(1e-6, 100.0 - float(target_slo_pct))
    burn_rate = max(0.0, float(observed_error_rate_pct)) / budget_error_pct
    return {
        "burn_rate": round(burn_rate, 2),
        "alert_triggered": burn_rate >= float(alert_threshold),
        "threshold": float(alert_threshold),
    }
