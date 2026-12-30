"""GitHub-style learning-streak heatmap bucket generator."""
from __future__ import annotations

from typing import Dict, List


def activity_level(count: int) -> int:
    if count <= 0:
        return 0
    if count == 1:
        return 1
    if count <= 3:
        return 2
    if count <= 6:
        return 3
    return 4


def build_heatmap_grid(counts_by_date: Dict[str, int]) -> List[Dict[str, object]]:
    return [
        {"date": d, "count": max(0, c), "level": activity_level(c)}
        for d, c in sorted(counts_by_date.items())
    ]
