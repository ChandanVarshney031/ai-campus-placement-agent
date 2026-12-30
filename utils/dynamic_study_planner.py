"""Dynamic AI study planner that detects drift and reschedules missed sessions.

Tracks scheduled study tasks, calculates plan health, detects overdue items,
and generates user-approvable rescheduled timetables avoiding blocked dates.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Set


@dataclass
class StudyTask:
    """Single scheduled study item inside a student's preparation roadmap."""

    task_id: str
    title: str
    topic: str
    scheduled_date: str  # YYYY-MM-DD
    duration_hours: float = 1.5
    completed: bool = False
    priority: int = 2  # 1=high, 2=medium, 3=low

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ReplanResult:
    """Output of a dynamic replanning pass with drift metrics and shifted tasks."""

    plan_health: str
    missed_count: int
    rescheduled_tasks: List[Dict[str, Any]]
    notification_message: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def detect_missed_tasks(
    tasks: List[StudyTask],
    today: Optional[date] = None,
) -> List[StudyTask]:
    """Return all incomplete tasks scheduled strictly before today."""
    ref = today or date.today()
    missed: List[StudyTask] = []
    for task in tasks:
        if task.completed:
            continue
        try:
            sched = date.fromisoformat(task.scheduled_date.strip())
        except ValueError:
            continue
        if sched < ref:
            missed.append(task)
    missed.sort(key=lambda t: (t.priority, t.scheduled_date, t.task_id))
    return missed


def evaluate_plan_health(tasks: List[StudyTask], today: Optional[date] = None) -> Dict[str, Any]:
    """Compute completion percentage, missed count, and plan health label."""
    if not tasks:
        return {"total": 0, "completed": 0, "missed": 0, "completion_pct": 100.0, "health": "on_track"}
    completed = sum(1 for t in tasks if t.completed)
    missed = len(detect_missed_tasks(tasks, today=today))
    pct = round((completed / len(tasks)) * 100.0, 1)
    if missed == 0:
        health = "on_track"
    elif missed <= 2:
        health = "slightly_behind"
    else:
        health = "needs_replan"
    return {
        "total": len(tasks),
        "completed": completed,
        "missed": missed,
        "completion_pct": pct,
        "health": health,
    }


def reschedule_missed_tasks(
    tasks: List[StudyTask],
    today: Optional[date] = None,
    blocked_dates: Optional[Set[str]] = None,
    max_hours_per_day: float = 4.0,
) -> ReplanResult:
    """Propose new dates for missed tasks respecting daily hour caps and blocks."""
    ref = today or date.today()
    blocked = {d.strip() for d in (blocked_dates or set())}
    missed = detect_missed_tasks(tasks, today=ref)
    if not missed:
        return ReplanResult(
            plan_health="on_track",
            missed_count=0,
            rescheduled_tasks=[],
            notification_message="Your study plan is on track — no rescheduling needed.",
        )

    day_load: Dict[str, float] = {}
    for task in tasks:
        if not task.completed and task.scheduled_date >= ref.isoformat():
            day_load[task.scheduled_date] = day_load.get(task.scheduled_date, 0.0) + task.duration_hours

    cap = max(1.0, float(max_hours_per_day))
    shifted: List[Dict[str, Any]] = []
    cursor = ref

    for task in missed:
        while True:
            iso = cursor.isoformat()
            if iso in blocked or (day_load.get(iso, 0.0) + task.duration_hours > cap):
                cursor += timedelta(days=1)
                continue
            day_load[iso] = day_load.get(iso, 0.0) + task.duration_hours
            shifted.append(
                {
                    "task_id": task.task_id,
                    "title": task.title,
                    "old_date": task.scheduled_date,
                    "new_date": iso,
                    "duration_hours": task.duration_hours,
                }
            )
            break

    msg = f"Your plan shifted: {len(shifted)} missed session(s) rescheduled starting {shifted[0]['new_date']}."
    health = "slightly_behind" if len(missed) <= 2 else "needs_replan"
    return ReplanResult(
        plan_health=health,
        missed_count=len(missed),
        rescheduled_tasks=shifted,
        notification_message=msg,
    )
