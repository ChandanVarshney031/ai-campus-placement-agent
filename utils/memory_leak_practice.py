"""Memory-leak detection helper analyzing monotonic heap growth trends."""
from __future__ import annotations

from typing import Dict, List


def detect_memory_leak(samples_mb: List[float], min_growth_mb: float = 5.0) -> Dict[str, object]:
    if len(samples_mb) < 2:
        return {"leak_suspected": False, "net_growth_mb": 0.0}
    net_growth = round(samples_mb[-1] - samples_mb[0], 2)
    increases = sum(1 for i in range(1, len(samples_mb)) if samples_mb[i] > samples_mb[i - 1])
    monotonic_ratio = increases / (len(samples_mb) - 1)
    suspected = net_growth >= min_growth_mb and monotonic_ratio >= 0.75
    return {"leak_suspected": suspected, "net_growth_mb": net_growth, "monotonic_ratio": round(monotonic_ratio, 2)}
