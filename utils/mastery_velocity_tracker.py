"""Mastery-velocity tracker identifying fast- and slow-moving skill domains."""
from __future__ import annotations

from typing import Dict, List


def compute_mastery_velocity(domain_gains: Dict[str, tuple[float, float]]) -> List[Dict[str, object]]:
    """Input maps domain -> (score_delta, hours_spent)."""
    results: List[Dict[str, object]] = []
    for domain, (delta, hours) in domain_gains.items():
        safe_hours = max(0.1, hours)
        vel = round(delta / safe_hours, 2)
        pace = "fast" if vel >= 5.0 else ("steady" if vel >= 2.0 else "slow")
        results.append({"domain": domain, "velocity_per_hour": vel, "pace": pace})
    results.sort(key=lambda r: -float(r["velocity_per_hour"]))
    return results
