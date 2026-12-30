"""Content-based recommender targeting user skill gaps."""
from __future__ import annotations

from typing import Dict, List, Set


def recommend_for_skill_gaps(
    target_skills: Set[str],
    user_skills: Set[str],
    catalog: List[Dict[str, object]],
    top_k: int = 5,
) -> Dict[str, object]:
    gaps = {s.lower() for s in target_skills} - {s.lower() for s in user_skills}
    scored = []
    for item in catalog:
        item_skills = {str(s).lower() for s in (item.get("skills") or ())}
        overlap = sorted(gaps & item_skills)
        if overlap:
            scored.append((len(overlap), overlap, item))
    scored.sort(key=lambda t: (-t[0], str(t[2].get("id", ""))))
    return {
        "skill_gaps": sorted(gaps),
        "recommendations": [
            {"item": item, "covers": overlap}
            for _, overlap, item in scored[: max(0, top_k)]
        ],
    }
