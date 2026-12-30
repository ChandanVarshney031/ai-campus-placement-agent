"""Collaborative-filtering personalization engine using cosine similarity."""
from __future__ import annotations

import math
from typing import Dict, List


def cosine_similarity(a: Dict[str, float], b: Dict[str, float]) -> float:
    common = set(a) & set(b)
    if not common:
        return 0.0
    dot = sum(a[k] * b[k] for k in common)
    norm_a = math.sqrt(sum(v * v for v in a.values()))
    norm_b = math.sqrt(sum(v * v for v in b.values()))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def recommend_items(
    target_user: str,
    ratings_by_user: Dict[str, Dict[str, float]],
    top_k: int = 5,
) -> List[Dict[str, object]]:
    target_ratings = ratings_by_user.get(target_user, {})
    weighted_scores: Dict[str, float] = {}
    sim_sums: Dict[str, float] = {}

    for other_user, other_ratings in ratings_by_user.items():
        if other_user == target_user:
            continue
        sim = cosine_similarity(target_ratings, other_ratings)
        if sim <= 0.0:
            continue
        for item_id, score in other_ratings.items():
            if item_id in target_ratings:
                continue
            weighted_scores[item_id] = weighted_scores.get(item_id, 0.0) + sim * score
            sim_sums[item_id] = sim_sums.get(item_id, 0.0) + sim

    predictions = [
        {"item_id": item_id, "predicted_score": round(weighted_scores[item_id] / sim_sums[item_id], 4)}
        for item_id in weighted_scores
        if sim_sums[item_id] > 0.0
    ]
    predictions.sort(key=lambda r: (-float(r["predicted_score"]), str(r["item_id"])))
    return predictions[: max(0, top_k)]
