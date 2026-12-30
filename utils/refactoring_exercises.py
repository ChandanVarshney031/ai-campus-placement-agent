"""Refactoring exercise library with before/after code comparisons."""
from __future__ import annotations

from typing import Dict, List


EXERCISES: List[Dict[str, str]] = [
    {
        "id": "extract_guard_clause",
        "title": "Replace nested ifs with guard clause",
        "before": "if user:\n    if user.active:\n        return True\nreturn False",
        "after": "if not user or not user.active:\n    return False\nreturn True",
    },
    {
        "id": "list_comprehension",
        "title": "Use list comprehension for simple mapping",
        "before": "out = []\nfor x in nums:\n    out.append(x * 2)",
        "after": "out = [x * 2 for x in nums]",
    },
]


def get_refactoring_exercises() -> List[Dict[str, str]]:
    return [dict(e) for e in EXERCISES]
