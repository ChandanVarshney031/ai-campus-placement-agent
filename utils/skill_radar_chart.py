"""Multi-axis skill-proficiency radar chart data builder."""
from __future__ import annotations

from typing import Dict, List


def build_radar_series(scores_by_skill: Dict[str, float], max_score: float = 100.0) -> Dict[str, object]:
    safe_max = max(1.0, max_score)
    axes: List[str] = sorted(scores_by_skill)
    values: List[float] = [round(max(0.0, min(scores_by_skill[a], safe_max)), 2) for a in axes]
    normalized: List[float] = [round(v / safe_max, 4) for v in values]
    avg = round(sum(values) / len(values), 2) if values else 0.0
    return {"axes": axes, "values": values, "normalized": normalized, "average": avg}
