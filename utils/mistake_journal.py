"""Practice mistake journal with category taxonomy and pattern analysis.

Aggregates wrong answers by error category (concept_slip, calculation_error,
misread, time_pressure) to surface the student's top loss pattern.
"""

from __future__ import annotations

from typing import Any, Dict, List


MISTAKE_CATEGORIES = ("concept_slip", "calculation_error", "misread", "time_pressure")


def summarize_mistake_patterns(mistakes: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Aggregate logged mistakes by category and topic."""
    by_category: Dict[str, int] = {}
    by_topic: Dict[str, int] = {}
    for item in mistakes:
        cat = str(item.get("category", "concept_slip")).strip().lower()
        topic = str(item.get("topic", "general")).strip().lower()
        by_category[cat] = by_category.get(cat, 0) + 1
        by_topic[topic] = by_topic.get(topic, 0) + 1

    top_category = max(by_category.items(), key=lambda kv: kv[1])[0] if by_category else None
    top_topic = max(by_topic.items(), key=lambda kv: kv[1])[0] if by_topic else None
    return {
        "total_mistakes": len(mistakes),
        "by_category": by_category,
        "by_topic": by_topic,
        "top_category": top_category,
        "top_topic": top_topic,
    }
