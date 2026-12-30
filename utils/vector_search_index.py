"""In-memory vector search index supporting cosine similarity lookup."""
from __future__ import annotations

import math
from typing import Dict, List


def _cosine(a: List[float], b: List[float]) -> float:
    if len(a) != len(b) or not a:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na > 0.0 and nb > 0.0 else 0.0


class VectorSearchIndex:
    def __init__(self) -> None:
        self._vectors: Dict[str, List[float]] = {}
        self._metadata: Dict[str, Dict[str, object]] = {}

    def upsert(self, doc_id: str, embedding: List[float], metadata: Dict[str, object] | None = None) -> None:
        self._vectors[doc_id] = list(embedding)
        self._metadata[doc_id] = dict(metadata or {})

    def search(self, query_embedding: List[float], top_k: int = 5) -> List[Dict[str, object]]:
        scored = [
            {"doc_id": doc_id, "score": round(_cosine(query_embedding, vec), 4), "metadata": self._metadata.get(doc_id, {})}
            for doc_id, vec in self._vectors.items()
        ]
        scored.sort(key=lambda item: (-float(item["score"]), str(item["doc_id"])))
        return scored[: max(0, top_k)]
