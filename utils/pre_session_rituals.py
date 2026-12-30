"""Pre-session ritual library with effectiveness rating tracking."""
from __future__ import annotations

from typing import Dict, List


def rank_rituals(ritual_ratings: Dict[str, List[int]]) -> List[Dict[str, object]]:
    summary: List[Dict[str, object]] = []
    for name, ratings in ritual_ratings.items():
        avg = round(sum(ratings) / len(ratings), 2) if ratings else 0.0
        summary.append({"ritual": name, "avg_effectiveness": avg, "uses": len(ratings)})
    summary.sort(key=lambda r: (-float(r["avg_effectiveness"]), str(r["ritual"])))
    return summary
