"""Time-per-question speed vs accuracy quadrant analytics helpers.

Classifies topics into four actionable quadrants:
fast_accurate, slow_accurate, fast_wrong, and slow_wrong.
"""

from __future__ import annotations

from typing import Any, Dict


def classify_speed_accuracy_quadrant(
    accuracy_pct: float,
    avg_seconds: float,
    target_accuracy_pct: float = 70.0,
    target_seconds: float = 60.0,
) -> Dict[str, Any]:
    """Classify a topic's timing and accuracy into an actionable quadrant."""
    accurate = float(accuracy_pct) >= float(target_accuracy_pct)
    fast = float(avg_seconds) <= float(target_seconds)

    if accurate and fast:
        quadrant = "fast_accurate"
        advice = "Strong mastery — maintain with occasional review."
    elif accurate and not fast:
        quadrant = "slow_accurate"
        advice = "Concepts are solid — run timed speed drills."
    elif not accurate and fast:
        quadrant = "fast_wrong"
        advice = "Slow down and reinforce core concepts before rushing."
    else:
        quadrant = "slow_wrong"
        advice = "Review fundamentals and solve untimed examples first."

    return {
        "quadrant": quadrant,
        "accuracy_pct": round(float(accuracy_pct), 1),
        "avg_seconds": round(float(avg_seconds), 1),
        "advice": advice,
    }
