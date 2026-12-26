"""Load-test latency percentile and p95 budget evaluation helpers.

Computes p50/p95 latency from sample durations and checks against budgets.
"""

from __future__ import annotations

from typing import Dict, List


def evaluate_latency_samples(samples_ms: List[float], p95_budget_ms: float = 2000.0) -> Dict[str, object]:
    """Compute p50 and p95 latency from a list of millisecond samples."""
    if not samples_ms:
        return {"count": 0, "p50_ms": 0.0, "p95_ms": 0.0, "within_budget": True}
    ordered = sorted(max(0.0, float(x)) for x in samples_ms)
    n = len(ordered)
    p50 = ordered[int(0.50 * (n - 1))]
    p95 = ordered[int(0.95 * (n - 1))]
    return {
        "count": n,
        "p50_ms": round(p50, 2),
        "p95_ms": round(p95, 2),
        "within_budget": p95 <= float(p95_budget_ms),
    }
