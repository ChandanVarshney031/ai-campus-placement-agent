"""Semester-aware backlog recovery planner for placement preparation.

Builds a conflict-free study schedule around backlog exam dates and upcoming
campus placement drives, reserving buffer days before each exam.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Dict, List


@dataclass(frozen=True)
class BacklogPaper:
    subject: str
    exam_date: str
    difficulty: int = 3
    estimated_hours: int = 12


def generate_recovery_plan(
    papers: List[BacklogPaper],
    drive_dates: List[str] | None = None,
    start_date: str | None = None,
    daily_hours: float = 3.0,
    buffer_days: int = 1,
) -> Dict[str, object]:
    """Generate a prioritized backlog study timetable avoiding exam conflicts."""
    start = date.fromisoformat(start_date) if start_date else date.today()
    blocked_dates = {date.fromisoformat(d) for d in (drive_dates or [])}
    sorted_papers = sorted(papers, key=lambda p: (p.exam_date, -p.difficulty))
    schedule: List[Dict[str, object]] = []
    conflicts: List[str] = []

    cursor = start
    per_day = max(0.5, float(daily_hours))
    for paper in sorted_papers:
        exam_dt = date.fromisoformat(paper.exam_date)
        deadline = exam_dt - timedelta(days=max(0, buffer_days))
        remaining = float(paper.estimated_hours)
        assigned_days: List[str] = []

        while remaining > 0 and cursor <= deadline:
            if cursor in blocked_dates:
                cursor += timedelta(days=1)
                continue
            hours = min(per_day, remaining)
            assigned_days.append(cursor.isoformat())
            schedule.append(
                {
                    "date": cursor.isoformat(),
                    "subject": paper.subject,
                    "hours": round(hours, 1),
                    "type": "backlog_study",
                }
            )
            remaining -= hours
            cursor += timedelta(days=1)

        if remaining > 0:
            conflicts.append(
                f"{paper.subject}: {round(remaining, 1)}h unscheduled before {paper.exam_date}"
            )

    return {
        "start_date": start.isoformat(),
        "total_papers": len(papers),
        "scheduled_sessions": len(schedule),
        "schedule": schedule,
        "conflicts": conflicts,
    }
