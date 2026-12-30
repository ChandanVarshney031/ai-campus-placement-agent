"""Prerequisite/curriculum graph engine for personalized learning paths."""
from __future__ import annotations

from collections import deque
from typing import Dict, Iterable, List, Set


def topological_learning_path(
    prerequisites: Dict[str, List[str]],
    completed: Set[str] | None = None,
) -> List[str]:
    done = set(completed or ())
    indegree: Dict[str, int] = {node: 0 for node in prerequisites}
    dependents: Dict[str, List[str]] = {node: [] for node in prerequisites}

    for topic, prereqs in prerequisites.items():
        for req in prereqs:
            dependents.setdefault(req, []).append(topic)
            indegree.setdefault(req, 0)
            if req not in done:
                indegree[topic] = indegree.get(topic, 0) + 1

    queue = deque(sorted(n for n, deg in indegree.items() if deg == 0 and n not in done))
    order: List[str] = []
    while queue:
        node = queue.popleft()
        order.append(node)
        for nxt in sorted(dependents.get(node, [])):
            if nxt in done:
                continue
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                queue.append(nxt)
    return order


def next_unlocked_topics(
    prerequisites: Dict[str, Iterable[str]],
    completed: Set[str],
) -> List[str]:
    return sorted(
        topic
        for topic, reqs in prerequisites.items()
        if topic not in completed and all(r in completed for r in reqs)
    )
