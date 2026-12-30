"""Wait-for graph cycle detector for deadlock-detection practice."""
from __future__ import annotations

from typing import Dict, List, Set


def detect_deadlock_cycle(wait_for: Dict[str, List[str]]) -> List[str]:
    visited: Set[str] = set()
    stack: List[str] = []
    on_stack: Set[str] = set()

    def _dfs(node: str) -> List[str]:
        visited.add(node)
        stack.append(node)
        on_stack.add(node)
        for nxt in wait_for.get(node, []):
            if nxt not in visited:
                cycle = _dfs(nxt)
                if cycle:
                    return cycle
            elif nxt in on_stack:
                idx = stack.index(nxt)
                return stack[idx:] + [nxt]
        stack.pop()
        on_stack.remove(node)
        return []

    for node in sorted(wait_for):
        if node not in visited:
            cycle = _dfs(node)
            if cycle:
                return cycle
    return []
