"""Lightweight stress-indicator estimator from typing and session metrics."""
from __future__ import annotations

from typing import Dict


def estimate_stress_signal(
    backspace_rate: float,
    baseline_wpm: float,
    current_wpm: float,
) -> Dict[str, object]:
    score = 0
    if backspace_rate >= 0.2:
        score += 45
    if baseline_wpm > 0 and current_wpm < baseline_wpm * 0.7:
        score += 35
    level = "high" if score >= 60 else ("elevated" if score >= 30 else "normal")
    return {"stress_score": score, "stress_level": level}
