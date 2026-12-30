"""Offer-joining logistics planner timeline generator."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Dict, List


MILESTONES = (
    (-30, "Sign offer letter and confirm joining date"),
    (-21, "Submit background verification documents"),
    (-14, "Finalize accommodation and travel bookings"),
    (-7, "Confirm laptop shipping and Day-1 reporting instructions"),
    (-1, "Pack ID proofs, bank details, and educational certificates"),
    (0, "Day 1 onboarding & IT setup"),
)


def build_joining_timeline(joining_date: date) -> List[Dict[str, object]]:
    return [
        {
            "offset_days": offset,
            "target_date": (joining_date + timedelta(days=offset)).isoformat(),
            "task": task,
        }
        for offset, task in MILESTONES
    ]
