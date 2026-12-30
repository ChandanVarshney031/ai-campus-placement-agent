"""Knowledge-graph-based recommender for related prep content."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Dict, List, Set, Tuple


@dataclass
class ContentKnowledgeGraph:
    edges: Dict[str, List[Tuple[str, str, float]]] = field(default_factory=dict)

    def add_relation(self, source: str, target: str, relation: str = "related_to", weight: float = 1.0) -> None:
        self.edges.setdefault(source, []).append((target, relation, weight))
        self.edges.setdefault(target, []).append((source, f"inv_{relation}", weight))

    def recommend(self, seed_id: str, max_depth: int = 2, top_k: int = 5) -> List[Dict[str, object]]:
        scores: Dict[str, float] = {}
        visited: Set[str] = {seed_id}
        queue: deque[Tuple[str, int, float]] = deque([(seed_id, 0, 1.0)])

        while queue:
            node, depth, path_weight = queue.popleft()
            if depth >= max_depth:
                continue
            for neighbor, _rel, w in self.edges.get(node, []):
                score = path_weight * w * (0.7 ** depth)
                if neighbor != seed_id:
                    scores[neighbor] = scores.get(neighbor, 0.0) + score
                if neighbor not in visited:
                    visited.add(neighbor)
                    queue.append((neighbor, depth + 1, score))

        ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))[: max(0, top_k)]
        return [{"content_id": cid, "score": round(sc, 4)} for cid, sc in ranked]
