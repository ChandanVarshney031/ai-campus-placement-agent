"""FSRS-inspired forgetting-curve analytics and review scheduling helpers."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import math


@dataclass
class CardMemoryState:
    card_id: str
    stability_days: float = 1.0
    difficulty: float = 5.0
    reps: int = 0


def retrievability(stability_days: float, elapsed_days: float) -> float:
    if stability_days <= 0:
        return 0.0
    if elapsed_days <= 0:
        return 1.0
    return round(math.exp(-elapsed_days / stability_days), 4)


def next_review_state(
    state: CardMemoryState,
    rating: int,
    now: datetime | None = None,
) -> tuple[CardMemoryState, str]:
    """Update card state for rating 1 (Again), 2 (Hard), 3 (Good), 4 (Easy)."""
    if rating not in (1, 2, 3, 4):
        raise ValueError("rating must be 1, 2, 3, or 4")
    base_time = now or datetime.now(timezone.utc)
    multipliers = {1: 0.4, 2: 1.2, 3: 2.2, 4: 3.2}
    new_stability = max(0.5, round(state.stability_days * multipliers[rating], 2))
    diff_delta = {1: 0.8, 2: 0.3, 3: -0.1, 4: -0.4}[rating]
    new_difficulty = max(1.0, min(10.0, round(state.difficulty + diff_delta, 2)))
    due = base_time + timedelta(days=new_stability)
    return (
        CardMemoryState(
            card_id=state.card_id,
            stability_days=new_stability,
            difficulty=new_difficulty,
            reps=state.reps + 1,
        ),
        due.isoformat(),
    )
