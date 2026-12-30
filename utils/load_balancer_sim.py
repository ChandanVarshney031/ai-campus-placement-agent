"""Load-balancing simulator supporting round-robin and least-connections routing."""
from __future__ import annotations

from typing import Dict, List


def simulate_round_robin(backends: List[str], num_requests: int) -> Dict[str, int]:
    if not backends:
        raise ValueError("backends cannot be empty")
    counts = {b: 0 for b in backends}
    for i in range(max(0, num_requests)):
        target = backends[i % len(backends)]
        counts[target] += 1
    return counts


def select_least_connections(active_conns: Dict[str, int]) -> str:
    if not active_conns:
        raise ValueError("active_conns cannot be empty")
    return min(active_conns, key=lambda b: (active_conns[b], b))
