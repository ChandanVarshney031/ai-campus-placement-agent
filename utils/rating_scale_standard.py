"""Standardized 1-5 rating scale conversion and validation helpers."""
from __future__ import annotations

from typing import Dict


RATING_LABELS: Dict[int, str] = {
    1: "Poor",
    2: "Fair",
    3: "Good",
    4: "Very Good",
    5: "Excellent",
}


def normalize_rating(value: float, max_scale: float = 5.0) -> Dict[str, object]:
    if max_scale <= 0:
        raise ValueError("max_scale must be positive")
    clamped = max(0.0, min(value, max_scale))
    stars = max(1, min(5, int(round((clamped / max_scale) * 5.0))))
    return {"stars": stars, "label": RATING_LABELS[stars], "normalized_5": round((clamped / max_scale) * 5.0, 2)}
