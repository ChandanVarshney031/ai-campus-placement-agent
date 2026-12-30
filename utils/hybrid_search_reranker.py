"""Hybrid search (keyword + vector) score fusion and re-ranking."""
from __future__ import annotations

from typing import Dict, List


def fuse_and_rerank(
    keyword_scores: Dict[str, float],
    vector_scores: Dict[str, float],
    alpha: float = 0.5,
    top_k: int = 10,
) -> List[Dict[str, object]]:
    weight = max(0.0, min(1.0, alpha))
    all_ids = set(keyword_scores) | set(vector_scores)
    fused: List[Dict[str, object]] = []
    for doc_id in all_ids:
        kw = keyword_scores.get(doc_id, 0.0)
        vec = vector_scores.get(doc_id, 0.0)
        combined = weight * kw + (1.0 - weight) * vec
        fused.append({
            "doc_id": doc_id,
            "score": round(combined, 4),
            "keyword_score": round(kw, 4),
            "vector_score": round(vec, 4),
        })
    fused.sort(key=lambda r: (-float(r["score"]), str(r["doc_id"])))
    return fused[: max(0, top_k)]
