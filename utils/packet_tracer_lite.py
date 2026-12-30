"""Lightweight packet-tracer simulation helper for network hops."""
from __future__ import annotations

from typing import Dict, List


def simulate_packet_path(hops: List[str], ttl: int = 64, base_latency_ms: float = 12.0) -> Dict[str, object]:
    delivered = ttl >= len(hops)
    traversed = hops[:ttl] if not delivered else list(hops)
    return {
        "delivered": delivered,
        "hops_traversed": traversed,
        "hop_count": len(traversed),
        "remaining_ttl": max(0, ttl - len(traversed)),
        "estimated_rtt_ms": round(len(traversed) * base_latency_ms, 2),
    }
