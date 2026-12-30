"""Big-O complexity comparison trainer helpers."""
from __future__ import annotations

from typing import Dict, List


COMPLEXITY_ORDER: List[str] = [
    "O(1)",
    "O(log n)",
    "O(n)",
    "O(n log n)",
    "O(n^2)",
    "O(n^3)",
    "O(2^n)",
    "O(n!)",
]


def compare_big_o(a: str, b: str) -> Dict[str, object]:
    if a not in COMPLEXITY_ORDER or b not in COMPLEXITY_ORDER:
        raise ValueError(f"Unsupported complexity class: {a} or {b}")
    ia, ib = COMPLEXITY_ORDER.index(a), COMPLEXITY_ORDER.index(b)
    faster = "tie" if ia == ib else (a if ia < ib else b)
    return {"a": a, "b": b, "faster": faster, "gap_steps": abs(ia - ib)}
