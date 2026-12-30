"""Spell-corrector and fuzzy-matching helper for search queries."""
from __future__ import annotations

from typing import Iterable, List


def edit_distance(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        curr = [i]
        for j, cb in enumerate(b, start=1):
            cost = 0 if ca == cb else 1
            curr.append(min(curr[-1] + 1, prev[j] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def suggest_corrections(query: str, vocabulary: Iterable[str], max_distance: int = 2, limit: int = 5) -> List[str]:
    q = query.strip().lower()
    if not q:
        return []
    scored = []
    for term in vocabulary:
        t = term.strip().lower()
        dist = edit_distance(q, t)
        if dist <= max_distance:
            scored.append((dist, term))
    scored.sort(key=lambda item: (item[0], item[1]))
    return [term for _, term in scored[: max(0, limit)]]
