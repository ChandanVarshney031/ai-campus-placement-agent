"""Session-quality predictor producing a 0-100 score with real-time feedback."""
from __future__ import annotations

from typing import Dict, List


def predict_session_quality(
    focus_ratio: float,
    tab_switches: int,
    duration_minutes: int,
) -> Dict[str, object]:
    score = int(round(max(0.0, min(1.0, focus_ratio)) * 80.0))
    score -= min(30, max(0, tab_switches) * 3)
    if 25 <= duration_minutes <= 90:
        score += 20
    score = max(0, min(100, score))
    tips: List[str] = []
    if tab_switches >= 5:
        tips.append("Reduce tab switching by enabling deep-work mode.")
    if duration_minutes < 25:
        tips.append("Aim for at least one full 25-minute focus block.")
    return {"quality_score": score, "label": "high" if score >= 75 else ("medium" if score >= 45 else "low"), "tips": tips}
