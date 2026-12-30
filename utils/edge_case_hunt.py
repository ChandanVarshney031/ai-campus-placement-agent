"""Edge-case hunt mode checklists for coding interview practice."""
from __future__ import annotations

from typing import Dict, List


EDGE_CASE_CATEGORIES: Dict[str, List[str]] = {
    "array": ["Empty array []", "Single element [x]", "All identical elements", "Sorted & reverse-sorted", "Negative numbers / zeros"],
    "string": ["Empty string ''", "Whitespace-only string", "Single character", "Unicode / case sensitivity", "Repeated characters"],
    "graph": ["Empty graph", "Single node", "Disconnected components", "Cycles / self-loops", "Duplicate edges"],
    "tree": ["Null root", "Single node tree", "Skewed linked-list tree", "Duplicate node values"],
}


def get_edge_cases(topic: str) -> List[str]:
    return list(EDGE_CASE_CATEGORIES.get(topic.strip().lower(), EDGE_CASE_CATEGORIES["array"]))
