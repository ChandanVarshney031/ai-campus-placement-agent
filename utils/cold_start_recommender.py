"""Cold-start recommender for new users without interaction history."""
from __future__ import annotations

from typing import Dict, List


def recommend_cold_start(
    catalog: List[Dict[str, object]],
    target_role: str = "sde",
    top_k: int = 5,
) -> List[Dict[str, object]]:
    role = target_role.strip().lower()
    scored = []
    for item in catalog:
        tags = {str(t).lower() for t in (item.get("tags") or ())}
        popularity = float(item.get("popularity") or 0.0)
        bonus = 10.0 if role in tags else 0.0
        scored.append((popularity + bonus, item))
    scored.sort(key=lambda pair: -pair[0])
    return [item for _, item in scored[: max(0, top_k)]]
