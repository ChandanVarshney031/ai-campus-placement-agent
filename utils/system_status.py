"""Service status aggregation for the public status page and AI health widget.

Combines component health checks into an overall status banner level.
"""

from __future__ import annotations

from typing import Dict, List


def evaluate_system_status(components: Dict[str, str]) -> Dict[str, object]:
    """Aggregate component states ('operational', 'degraded', 'down') into overall status."""
    states = {k: v.strip().lower() for k, v in components.items()}
    down = [k for k, v in states.items() if v == "down"]
    degraded = [k for k, v in states.items() if v == "degraded"]

    if down:
        overall = "major_outage"
        banner = f"Service disruption affecting: {', '.join(sorted(down))}."
    elif degraded:
        overall = "degraded"
        banner = f"Degraded performance affecting: {', '.join(sorted(degraded))}."
    else:
        overall = "operational"
        banner = "All systems operational."

    return {
        "overall_status": overall,
        "banner_message": banner,
        "components": states,
    }
