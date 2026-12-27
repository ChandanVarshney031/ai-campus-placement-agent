"""Spaced repetition (SM-2) scheduler for second-brain study notes (#2910)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterable, Mapping, Any


@dataclass(frozen=True)
class ReviewResult:
    interval_days: int
    ease_factor: float
    repetitions: int
    next_review_iso: str


def schedule_next_review(
    *,
    quality: int,
    repetitions: int = 0,
    interval_days: int = 1,
    ease_factor: float = 2.5,
    now: datetime | None = None,
) -> ReviewResult:
    """Computes the next review date using SM-2 scheduling (quality 0..5)."""
    q = max(0, min(5, int(quality)))
    reps = max(0, int(repetitions))
    ef = max(1.3, float(ease_factor))
    interval = max(1, int(interval_days))

    if q < 3:
        reps = 0
        interval = 1
    else:
        if reps == 0:
            interval = 1
        elif reps == 1:
            interval = 6
        else:
            interval = max(1, round(interval * ef))
        reps += 1

    ef = max(1.3, ef + (0.1 - (5 - q) * (0.08 + (5 - q) * 0.02)))
    base = now or datetime.now(timezone.utc)
    next_dt = base + timedelta(days=interval)
    return ReviewResult(interval, round(ef, 3), reps, next_dt.isoformat())


def get_due_notes(notes: Iterable[Mapping[str, Any]], *, now: datetime | None = None) -> list[dict[str, Any]]:
    """Filters notes whose `next_review_iso` timestamp is due at or before `now`."""
    current = (now or datetime.now(timezone.utc)).isoformat()
    return [dict(n) for n in notes if str(n.get("next_review_iso") or "") <= current]
