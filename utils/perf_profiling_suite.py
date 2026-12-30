"""Performance-profiling helper computing latency percentiles and bottlenecks."""
from __future__ import annotations

import math
from typing import Dict, List


def summarize_latencies_ms(samples: List[float]) -> Dict[str, float]:
    if not samples:
        return {"p50": 0.0, "p95": 0.0, "p99": 0.0, "max": 0.0}
    ordered = sorted(max(0.0, s) for s in samples)

    def _pct(p: float) -> float:
        idx = min(len(ordered) - 1, max(0, int(math.ceil(p * len(ordered))) - 1))
        return round(ordered[idx], 2)

    return {"p50": _pct(0.50), "p95": _pct(0.95), "p99": _pct(0.99), "max": round(ordered[-1], 2)}
