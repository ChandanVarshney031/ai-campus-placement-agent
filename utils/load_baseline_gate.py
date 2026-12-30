"""Load-test baseline comparator checking p95 latency and error-rate gates.

Compares k6/locust run metrics against committed baselines for CI gating.
"""

from __future__ import annotations

from typing import Any, Dict


def compare_load_baseline(
    baseline_p95_ms: float,
    current_p95_ms: float,
    current_error_rate_pct: float,
    max_regression_pct: float = 20.0,
    max_error_rate_pct: float = 1.0,
) -> Dict[str, Any]:
    """Check whether current load-test metrics pass CI regression gates."""
    base = max(1.0, float(baseline_p95_ms))
    cur = max(0.0, float(current_p95_ms))
    err = max(0.0, float(current_error_rate_pct))
    pct_delta = ((cur - base) / base) * 100.0
    latency_ok = pct_delta <= float(max_regression_pct)
    error_ok = err <= float(max_error_rate_pct)
    return {
        "ok": latency_ok and error_ok,
        "p95_delta_pct": round(pct_delta, 1),
        "latency_ok": latency_ok,
        "error_ok": error_ok,
    }
