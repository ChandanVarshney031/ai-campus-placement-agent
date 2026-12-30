"""Real-time leaderboard scoring with basic anti-cheat anomaly detection."""
from __future__ import annotations

from typing import Dict, List


def filter_and_rank(
    submissions: List[Dict[str, object]],
    max_score_per_minute: float = 100.0,
) -> Dict[str, object]:
    valid: List[Dict[str, object]] = []
    flagged: List[Dict[str, object]] = []

    for sub in submissions:
        score = float(sub.get("score") or 0.0)
        minutes = max(0.1, float(sub.get("duration_minutes") or 1.0))
        if (score / minutes) > max_score_per_minute:
            flagged.append({"user_id": sub.get("user_id"), "reason": "score_velocity_anomaly"})
        else:
            valid.append(sub)

    valid.sort(key=lambda s: -float(s.get("score") or 0.0))
    return {"leaderboard": valid, "flagged": flagged}
