"""Sleep-impact analyzer correlating rest hours with study performance."""
from __future__ import annotations

from typing import Dict, List


def summarize_sleep_impact(records: List[Dict[str, float]]) -> Dict[str, object]:
    well_rested = [r["score"] for r in records if r.get("sleep_hours", 0.0) >= 7.0]
    under_rested = [r["score"] for r in records if r.get("sleep_hours", 0.0) < 7.0]
    avg_well = round(sum(well_rested) / len(well_rested), 2) if well_rested else 0.0
    avg_under = round(sum(under_rested) / len(under_rested), 2) if under_rested else 0.0
    return {
        "avg_score_7h_plus": avg_well,
        "avg_score_under_7h": avg_under,
        "delta": round(avg_well - avg_under, 2),
    }
