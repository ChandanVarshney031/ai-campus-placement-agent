"""Result-clustering helper grouping search results by shared category or keyword."""
from __future__ import annotations

from typing import Dict, Iterable, List


def cluster_results_by_field(results: Iterable[Dict[str, object]], field: str = "category") -> Dict[str, List[Dict[str, object]]]:
    clusters: Dict[str, List[Dict[str, object]]] = {}
    for item in results:
        key = str(item.get(field) or "uncategorized").strip().lower()
        clusters.setdefault(key, []).append(item)
    return clusters
