"""Deterministic, explainable placement probability forecast helper (#2907)."""

from __future__ import annotations

from typing import Any


def _clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, float(value)))


def forecast_placement_probability(
    *,
    ats_score: float,
    skill_match_pct: float,
    mock_interview_score: float,
    dsa_consistency_pct: float,
    active_backlogs: int = 0,
) -> dict[str, Any]:
    """Computes a weighted readiness forecast (capped at 95%) with transparent drivers."""
    weighted = (
        0.25 * _clamp(ats_score)
        + 0.30 * _clamp(skill_match_pct)
        + 0.25 * _clamp(mock_interview_score)
        + 0.20 * _clamp(dsa_consistency_pct)
    )
    penalty = min(30.0, max(0, int(active_backlogs)) * 10.0)
    forecast = round(max(5.0, min(95.0, weighted - penalty)), 1)
    band = "strong" if forecast >= 75 else ("moderate" if forecast >= 50 else "early")
    return {
        "probability_pct": forecast,
        "band": band,
        "backlog_penalty_pct": penalty,
        "weights": {"ats_score": 0.25, "skill_match_pct": 0.30, "mock_interview_score": 0.25, "dsa_consistency_pct": 0.20},
    }
