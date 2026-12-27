"""Combined placement exam simulator blueprint and scorecard helpers.

Defines multi-section timed exam blueprints (aptitude, typing, DSA) and
aggregates section scores into a unified result.
"""

from __future__ import annotations

from typing import Dict, List


DEFAULT_SECTIONS = (
    {"name": "aptitude", "duration_minutes": 30, "max_marks": 30},
    {"name": "typing", "duration_minutes": 10, "max_marks": 20},
    {"name": "dsa", "duration_minutes": 45, "max_marks": 50},
)


def score_exam_simulation(section_scores: Dict[str, float]) -> Dict[str, object]:
    """Compute total score, percentage, and weakest section across the exam blueprint."""
    total_max = sum(int(s["max_marks"]) for s in DEFAULT_SECTIONS)
    achieved = 0.0
    breakdown: List[Dict[str, object]] = []
    for sec in DEFAULT_SECTIONS:
        name = str(sec["name"])
        max_m = float(sec["max_marks"])
        val = min(max_m, max(0.0, float(section_scores.get(name, 0.0))))
        achieved += val
        breakdown.append({"section": name, "score": round(val, 2), "max_marks": max_m, "pct": round((val / max_m) * 100.0, 1)})

    weakest = min(breakdown, key=lambda item: float(item["pct"]))["section"]
    return {
        "total_score": round(achieved, 2),
        "max_score": total_max,
        "percentage": round((achieved / total_max) * 100.0, 2) if total_max else 0.0,
        "weakest_section": weakest,
        "breakdown": breakdown,
    }
