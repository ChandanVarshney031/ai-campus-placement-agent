"""CLS (Cumulative Layout Shift) reservation spec and budget checker.

Provides minimum height reservations for dynamic regions and evaluates
observed CLS scores against the Core Web Vitals < 0.1 threshold.
"""

from __future__ import annotations

from typing import Any, Dict


RESERVED_HEIGHTS_PX: Dict[str, int] = {
    "banner": 48,
    "navbar": 64,
    "score_card": 140,
    "chart_container": 260,
}


def check_cls_budget(cls_score: float, max_cls: float = 0.1) -> Dict[str, Any]:
    """Evaluate an observed CLS score against the Core Web Vitals threshold."""
    score = max(0.0, float(cls_score))
    limit = max(0.0, float(max_cls))
    rating = "good" if score <= 0.1 else ("needs_improvement" if score <= 0.25 else "poor")
    return {
        "cls_score": round(score, 4),
        "max_cls": limit,
        "within_budget": score <= limit,
        "rating": rating,
    }
