"""Burnout and disengagement early-warning signal detection from usage patterns."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


@dataclass
class UsageWindow:
    user_id: str
    sessions_last_7d: int
    sessions_prev_7d: int
    late_night_sessions: int
    avg_session_minutes: float
    days_since_last_active: int


def assess_burnout_risk(window: UsageWindow) -> Dict[str, object]:
    signals: List[str] = []
    score = 0

    if window.days_since_last_active >= 5:
        signals.append("prolonged_inactivity")
        score += 35

    if window.sessions_prev_7d >= 3 and window.sessions_last_7d <= window.sessions_prev_7d * 0.4:
        signals.append("sharp_activity_drop")
        score += 30

    if window.late_night_sessions >= 4:
        signals.append("excessive_late_night_study")
        score += 20

    if window.avg_session_minutes >= 120:
        signals.append("overlong_sessions")
        score += 15

    level = "high" if score >= 50 else ("medium" if score >= 25 else "low")
    return {
        "user_id": window.user_id,
        "risk_score": min(100, score),
        "risk_level": level,
        "signals": signals,
    }
