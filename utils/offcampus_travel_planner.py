"""Off-campus drive travel planner and budget estimator."""
from __future__ import annotations

from typing import Dict


def estimate_travel_plan(
    origin: str,
    destination: str,
    round_trip_fare: float,
    nights: int = 0,
    hotel_per_night: float = 0.0,
    local_transit_and_meals: float = 500.0,
) -> Dict[str, object]:
    lodging = max(0, nights) * max(0.0, hotel_per_night)
    total = round(max(0.0, round_trip_fare) + lodging + max(0.0, local_transit_and_meals), 2)
    return {
        "route": f"{origin.strip()} -> {destination.strip()}",
        "round_trip_fare": round(max(0.0, round_trip_fare), 2),
        "lodging_cost": round(lodging, 2),
        "misc_cost": round(max(0.0, local_transit_and_meals), 2),
        "estimated_total": total,
    }
