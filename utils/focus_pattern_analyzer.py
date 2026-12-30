"""Focus-pattern analyzer identifying optimal hours of day for deep study."""
from __future__ import annotations

from typing import Dict, List


def find_optimal_study_hours(scores_by_hour: Dict[int, List[float]], top_k: int = 3) -> List[Dict[str, object]]:
    averages = []
    for hour, scores in scores_by_hour.items():
        if not scores:
            continue
        averages.append({"hour": int(hour) % 24, "avg_focus": round(sum(scores) / len(scores), 2)})
    averages.sort(key=lambda r: (-float(r["avg_focus"]), int(r["hour"])))
    return averages[: max(0, top_k)]
