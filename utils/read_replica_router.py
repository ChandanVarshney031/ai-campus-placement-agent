"""Multi-region read replica selector for latency-based catalog routing.

Chooses the nearest healthy read replica for a client region and falls back
to the primary region when replicas are unhealthy.
"""

from __future__ import annotations

from typing import Any, Dict, List


def select_read_replica(
    client_region: str,
    replicas: List[Dict[str, Any]],
    primary_region: str = "ap-south-1",
) -> Dict[str, Any]:
    """Select the lowest-latency healthy replica for a read-only catalog query."""
    target = (client_region or primary_region).strip().lower()
    healthy = [r for r in replicas if bool(r.get("healthy", True))]
    if not healthy:
        return {"region": primary_region, "role": "primary_fallback"}

    exact = [r for r in healthy if str(r.get("region", "")).strip().lower() == target]
    if exact:
        return {"region": str(exact[0]["region"]), "role": "replica_exact"}

    healthy.sort(key=lambda r: float(r.get("latency_ms", 9999.0)))
    return {"region": str(healthy[0]["region"]), "role": "replica_nearest"}
