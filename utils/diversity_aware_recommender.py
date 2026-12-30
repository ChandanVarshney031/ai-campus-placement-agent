"""Diversity-aware recommender avoiding category filter bubbles."""
from __future__ import annotations

from typing import Dict, List


def diversify_recommendations(
    ranked_items: List[Dict[str, object]],
    category_key: str = "category",
    max_per_category: int = 2,
    top_k: int = 6,
) -> List[Dict[str, object]]:
    counts: Dict[str, int] = {}
    selected: List[Dict[str, object]] = []
    for item in ranked_items:
        cat = str(item.get(category_key) or "general").lower()
        if counts.get(cat, 0) >= max_per_category:
            continue
        selected.append(item)
        counts[cat] = counts.get(cat, 0) + 1
        if len(selected) >= top_k:
            break
    return selected
