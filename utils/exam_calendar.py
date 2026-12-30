"""Exam-calendar aggregator for competitive and campus placement exams."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Dict, Iterable, List


@dataclass(frozen=True)
class ExamEvent:
    exam_id: str
    name: str
    category: str
    exam_date: date
    registration_deadline: date | None = None


def upcoming_exams(
    events: Iterable[ExamEvent],
    today: date | None = None,
    category: str | None = None,
    window_days: int = 90,
) -> List[Dict[str, object]]:
    ref = today or date.today()
    results: List[Dict[str, object]] = []
    for ev in events:
        if category and ev.category.lower() != category.lower():
            continue
        days_away = (ev.exam_date - ref).days
        if 0 <= days_away <= window_days:
            reg_open = ev.registration_deadline is None or ev.registration_deadline >= ref
            results.append({
                "exam_id": ev.exam_id,
                "name": ev.name,
                "category": ev.category,
                "exam_date": ev.exam_date.isoformat(),
                "days_away": days_away,
                "registration_open": reg_open,
            })
    results.sort(key=lambda r: (int(r["days_away"]), str(r["name"])))
    return results
