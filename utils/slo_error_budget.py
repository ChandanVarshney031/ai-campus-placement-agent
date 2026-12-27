"""SLO and error-budget burn calculation helpers for production monitoring.

Calculates remaining error budget and burn-rate status from observed uptime
or request success rates.
"""

from __future__ import annotations

from typing import Dict


def evaluate_error_budget(
    target_slo_pct: float,
    observed_pct: float,
) -> Dict[str, object]:
    """Compute remaining error budget percentage against a target SLO."""
    target = min(99.999, max(0.0, float(target_slo_pct)))
    observed = min(100.0, max(0.0, float(observed_pct)))
    budget_total = 100.0 - target
    budget_used = max(0.0, target - observed)
    remaining_pct = max(0.0, (budget_total - budget_used) / budget_total * 100.0) if budget_total > 0 else 0.0
    return {
        "target_slo_pct": target,
        "observed_pct": observed,
        "within_slo": observed >= target,
        "error_budget_remaining_pct": round(remaining_pct, 2),
    }
