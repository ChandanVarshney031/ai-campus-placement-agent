"""Canary deployment health gate with metric-based auto-rollback decisions."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


@dataclass(frozen=True)
class CanaryMetrics:
    error_rate_pct: float
    p95_latency_ms: float
    baseline_p95_latency_ms: float
    traffic_pct: int = 10


def evaluate_canary(
    metrics: CanaryMetrics,
    max_error_rate_pct: float = 2.0,
    max_latency_ratio: float = 1.5,
) -> Dict[str, object]:
    reasons: List[str] = []
    if metrics.error_rate_pct > max_error_rate_pct:
        reasons.append("error_rate_exceeded")
    if (
        metrics.baseline_p95_latency_ms > 0
        and (metrics.p95_latency_ms / metrics.baseline_p95_latency_ms) > max_latency_ratio
    ):
        reasons.append("latency_regression")

    action = "rollback" if reasons else ("promote" if metrics.traffic_pct >= 50 else "advance")
    return {
        "action": action,
        "healthy": len(reasons) == 0,
        "reasons": reasons,
        "traffic_pct": metrics.traffic_pct,
    }
