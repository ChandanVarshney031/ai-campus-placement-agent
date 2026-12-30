"""Exam-day energy, hydration target, and caffeine cutoff calculator.

Uses a simple 5-hour caffeine half-life model to suggest cutoff times before
sleep, paired with general wellness disclaimers.
"""

from __future__ import annotations

from typing import Any, Dict


DISCLAIMER = (
    "General wellness information only — not medical advice. "
    "Adjust based on your personal health and consult a professional if needed."
)


def calculate_caffeine_cutoff(bedtime_hour_24: int, half_life_hours: float = 5.0) -> Dict[str, Any]:
    """Suggest the latest hour to consume caffeine before target bedtime."""
    bed = int(bedtime_hour_24) % 24
    offset = int(round(max(1.0, float(half_life_hours)) * 1.6))
    cutoff = (bed - offset) % 24
    return {
        "bedtime_hour_24": bed,
        "recommended_cutoff_hour_24": cutoff,
        "disclaimer": DISCLAIMER,
    }


def compute_hydration_target_liters(weight_kg: float) -> Dict[str, Any]:
    """Estimate daily water intake target (liters) from body weight."""
    kg = max(30.0, float(weight_kg))
    liters = round(kg * 0.033, 2)
    return {"weight_kg": kg, "target_liters": liters, "disclaimer": DISCLAIMER}
