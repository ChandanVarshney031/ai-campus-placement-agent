"""Batch application-blast queue planning and cost estimation helpers.

Deduplicates target company/JD entries and estimates token cost upfront
before queueing batch generation.
"""

from __future__ import annotations

from typing import Dict, List


def plan_application_blast(
    targets: List[Dict[str, str]],
    cost_per_company_usd: float = 0.02,
    max_batch_size: int = 15,
) -> Dict[str, object]:
    """Deduplicate target companies and compute upfront batch cost estimate."""
    seen = set()
    unique: List[Dict[str, str]] = []
    for item in targets:
        key = (item.get("company", "").strip().lower(), item.get("role", "").strip().lower())
        if not key[0] or key in seen:
            continue
        seen.add(key)
        unique.append(item)
        if len(unique) >= max_batch_size:
            break

    return {
        "requested_count": len(targets),
        "queued_count": len(unique),
        "estimated_cost_usd": round(len(unique) * max(0.0, cost_per_company_usd), 4),
        "targets": unique,
    }
