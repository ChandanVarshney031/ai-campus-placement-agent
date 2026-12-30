"""Personalized formula sheet generator filtered by a student's weak topics.

Builds condensed printable formula sheets with micro-examples for quant and DSA.
"""

from __future__ import annotations

from typing import Dict, List


FORMULA_CATALOG: Dict[str, List[Dict[str, str]]] = {
    "percentages": [
        {"title": "Percentage Change", "formula": "(New - Old) / Old * 100", "example": "80 -> 100 is +25%."},
        {"title": "Successive % Change", "formula": "a + b + (ab / 100)", "example": "+10% then +10% = +21%."},
    ],
    "probability": [
        {"title": "Basic Probability", "formula": "P(E) = Favorable / Total", "example": "Rolling 6 = 1/6."},
        {"title": "Complement Rule", "formula": "P(not E) = 1 - P(E)", "example": "At least one head in 2 flips = 1 - 1/4 = 3/4."},
    ],
    "dsa": [
        {"title": "Binary Search Time", "formula": "O(log n)", "example": "1M sorted items take ~20 steps."},
        {"title": "Arithmetic Sum", "formula": "n * (n + 1) / 2", "example": "Sum 1..100 = 5050."},
    ],
}


def build_formula_sheet(weak_topics: List[str]) -> Dict[str, object]:
    """Return formula entries matching the requested weak topics."""
    selected: Dict[str, List[Dict[str, str]]] = {}
    for topic in weak_topics:
        key = topic.strip().lower()
        if key in FORMULA_CATALOG:
            selected[key] = list(FORMULA_CATALOG[key])
    return {
        "topics": sorted(selected.keys()),
        "formula_count": sum(len(v) for v in selected.values()),
        "sections": selected,
    }
