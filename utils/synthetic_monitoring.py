"""Synthetic monitoring journey runner result models and SLA checks.

Tracks end-to-end golden path checks (auth -> upload -> analyze -> render)
against production deployments.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


@dataclass(frozen=True)
class JourneyResult:
    journey_name: str
    passed: bool
    latency_ms: float
    error: str = ""


def summarize_synthetic_run(results: List[JourneyResult], max_latency_ms: float = 5000.0) -> Dict[str, object]:
    """Evaluate synthetic monitoring results and flag SLA breaches."""
    failures = [r.journey_name for r in results if not r.passed]
    slow = [r.journey_name for r in results if r.latency_ms > max_latency_ms]
    return {
        "total_journeys": len(results),
        "passed": len(results) - len(failures),
        "failed_journeys": failures,
        "slow_journeys": slow,
        "healthy": len(failures) == 0 and len(slow) == 0,
    }
